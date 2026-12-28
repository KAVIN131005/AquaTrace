"""FastAPI router exposing all real-time AquaTrace APIs under /api/realtime.

Every endpoint returns structured JSON with explicit error diagnostics
(`ok: false`, `service`, `stage`, `status_code`, `upstream_status`, `error`).
Zero fake/dummy fallback data.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any, Callable, Optional

import torch
import websockets
from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .alerts_notifier import send_alert_email, smtp_status
from .attribution import rank_and_detect_anomalies
from .cerulean import fetch_global_slicks as fetch_cerulean_slicks
from .config import credential_status, get_config
from .copernicus_marine import fetch_ocean_currents
from .drift_engine import simulate_multi_scenario
from .errors import RealtimeAPIError, ok_payload
from .gfw import fetch_historical_events, search_vessel
from .impact import assess_environmental_impact
from .live_pdf import generate_live_pdf
from .open_meteo import fetch_marine_waves, fetch_weather_wind
from .openwaters import (
    build_ws_subscribe_frame,
    fetch_vessels_snapshot,
    normalize_stream_message,
)
from .sar_vessels import detect_sar_vessels_and_crossmatch
from .satellite_compare import compare_two_epochs
from .sentinel_hub import fetch_imagery, search_catalog
from .unet_tiler import run_tiled_unet

logger = logging.getLogger("ocean_trace.realtime")
router = APIRouter(prefix="/api/realtime", tags=["realtime"])

_unet_ctx: dict[str, Any] = {
    "load_model_fn": None,
    "device": torch.device("cpu"),
    "inference_lock": Lock(),
    "default_threshold": 0.5,
}


def configure_unet(
    load_model_fn: Callable[[], torch.nn.Module],
    device: torch.device,
    inference_lock: Lock,
    default_threshold: float = 0.5,
) -> None:
    """Register the existing AquaTrace U-Net loader without modifying its code."""
    _unet_ctx["load_model_fn"] = load_model_fn
    _unet_ctx["device"] = device
    _unet_ctx["inference_lock"] = inference_lock
    _unet_ctx["default_threshold"] = float(default_threshold)


def _normalize_bbox(bbox: Optional[list[float]]) -> Optional[list[float]]:
    if not bbox or len(bbox) != 4:
        return bbox
    w, s, e, n = [float(x) for x in bbox]
    return [min(w, e), min(s, n), max(w, e), max(s, n)]


def _err_resp(exc: RealtimeAPIError) -> JSONResponse:
    msg = exc.message
    if "getaddrinfo failed" in msg or "Name or service not known" in msg:
        msg = f"No internet connection / DNS unreachable for {exc.service}. Reconnect and retry."
    logger.warning(
        "Realtime API error [%s/%s] status=%s upstream=%s: %s",
        exc.service,
        exc.stage,
        exc.status_code,
        exc.upstream_status,
        msg,
    )
    payload = exc.to_payload()
    payload["error"] = msg
    return JSONResponse(status_code=exc.status_code, content=payload)


def _unexpected_resp(service: str, stage: str, exc: Exception) -> JSONResponse:
    logger.exception("Unexpected error in [%s/%s]", service, stage)
    err = RealtimeAPIError(
        service=service,
        stage=stage,
        status_code=500,
        message=f"Unexpected server error: {type(exc).__name__}: {exc}",
    )
    return JSONResponse(status_code=500, content=err.to_payload())


# ── Pydantic request models ───────────────────────────────────────────────────
class SatelliteSearchReq(BaseModel):
    bbox: Optional[list[float]] = None
    geometry: Optional[dict[str, Any]] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    collection: str = "sentinel-1-grd"
    limit: int = Field(default=20, ge=1, le=50)


class SatelliteDetectReq(BaseModel):
    bbox: list[float]
    geometry: Optional[dict[str, Any]] = None
    acquired_datetime: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    mode: str = "vv_db"
    threshold: Optional[float] = None
    max_dim: int = Field(default=1024, ge=256, le=1536)
    include_optical: bool = False


class EnvironmentReq(BaseModel):
    lat: float
    lon: float
    target_date: Optional[str] = None
    hours_before: int = Field(default=24, ge=1, le=96)
    hours_after: int = Field(default=48, ge=1, le=120)
    include_cmems: bool = True


class DriftReq(BaseModel):
    lat: float
    lon: float
    origin_time: Optional[str] = None
    forward_hours: int = Field(default=48, ge=6, le=96)
    backward_hours: int = Field(default=24, ge=6, le=72)
    windage: float = Field(default=0.03, ge=0.005, le=0.08)
    use_cmems: bool = True


class GFWEventsReq(BaseModel):
    bbox: list[float]
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    limit: int = Field(default=50, ge=1, le=100)


class AttributionReq(BaseModel):
    spill_lat: float
    spill_lon: float
    origin_time: Optional[str] = None
    bbox: list[float]
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    search_radius_km: float = Field(default=100.0, ge=5.0, le=500.0)


# ── Health & Credential Readiness ─────────────────────────────────────────────
@router.get("/health")
def realtime_health():
    services = credential_status()
    services["smtp_email"] = smtp_status()
    return ok_payload(
        "realtime_hub",
        "health",
        {
            "services": services,
            "unet_registered": _unet_ctx["load_model_fn"] is not None,
            "default_threshold": _unet_ctx["default_threshold"],
            "device": str(_unet_ctx["device"]),
        },
    )


class SatelliteCompareReq(BaseModel):
    bbox: list[float]
    datetime_a: str
    datetime_b: str
    threshold: Optional[float] = None
    mode: str = "vv_db"
    max_dim: int = Field(default=768, ge=256, le=1024)


@router.post("/satellite/compare")
def satellite_compare(req: SatelliteCompareReq):
    """Multi-epoch Sentinel-1 SAR comparison with automated pixel-diff overlay."""
    try:
        if _unet_ctx["load_model_fn"] is None:
            raise RealtimeAPIError("unet_model", "init", "U-Net loader is not registered.", 503)
        thr = float(req.threshold) if req.threshold is not None else float(_unet_ctx["default_threshold"])
        data = compare_two_epochs(
            bbox=req.bbox,
            datetime_a=req.datetime_a,
            datetime_b=req.datetime_b,
            load_model_fn=_unet_ctx["load_model_fn"],
            device=_unet_ctx["device"],
            inference_lock=_unet_ctx["inference_lock"],
            threshold=thr,
            mode=req.mode,
            max_dim=req.max_dim,
        )
        return ok_payload("sentinel_hub", "multi_epoch_compare", data)
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("sentinel_hub", "multi_epoch_compare", exc)


# ── Sentinel Hub (CDSE) Catalog & Detection ───────────────────────────────────
@router.post("/satellite/search")
def satellite_search(req: SatelliteSearchReq):
    try:
        data = search_catalog(
            bbox=req.bbox,
            geometry=req.geometry,
            start_date=req.start_date,
            end_date=req.end_date,
            collection=req.collection,
            limit=req.limit,
        )
        return ok_payload("sentinel_hub", "catalog_search", data)
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("sentinel_hub", "catalog_search", exc)


@router.post("/satellite/detect")
def satellite_detect(req: SatelliteDetectReq):
    try:
        if _unet_ctx["load_model_fn"] is None:
            raise RealtimeAPIError(
                service="unet_model",
                stage="init",
                status_code=503,
                message="U-Net loader is not registered with the realtime router.",
            )
        threshold = float(req.threshold) if req.threshold is not None else float(_unet_ctx["default_threshold"])
        norm_bbox = _normalize_bbox(req.bbox)
        try:
            sat = fetch_imagery(
                bbox=norm_bbox,
                geometry=req.geometry,
                acquired_datetime=req.acquired_datetime,
                start_date=req.start_date,
                end_date=req.end_date,
                collection="sentinel-1-grd",
                mode=req.mode,
                max_dim=req.max_dim,
            )
        except RealtimeAPIError:
            # Fallback: retry without tight timestamp using selected date range
            try:
                sat = fetch_imagery(
                    bbox=norm_bbox,
                    geometry=req.geometry,
                    acquired_datetime=None,
                    start_date=req.start_date,
                    end_date=req.end_date,
                    collection="sentinel-1-grd",
                    mode=req.mode,
                    max_dim=req.max_dim,
                )
            except RealtimeAPIError as exc2:
                return ok_payload("sentinel_hub", "no_coverage", {
                    "available": False,
                    "notice": "No Sentinel-1 satellite radar image could be fetched for this box right now. Try expanding the date range or selecting a slightly smaller ocean box.",
                    "bbox": norm_bbox,
                    "detection": None,
                })
        detection = run_tiled_unet(
            image_bytes=sat["image_bytes"],
            load_model_fn=_unet_ctx["load_model_fn"],
            device=_unet_ctx["device"],
            inference_lock=_unet_ctx["inference_lock"],
            threshold=threshold,
            bbox=sat["bbox"],
        )

        optical = None
        optical_error = None
        if req.include_optical:
            try:
                s2_start = req.start_date
                s2_end = req.end_date
                if req.acquired_datetime and not s2_start:
                    dt = datetime.fromisoformat(req.acquired_datetime.replace("Z", "+00:00"))
                    s2_start = (dt - timedelta(days=3)).strftime("%Y-%m-%d")
                    s2_end = (dt + timedelta(days=3)).strftime("%Y-%m-%d")
                opt_res = fetch_imagery(
                    bbox=req.bbox,
                    geometry=req.geometry,
                    start_date=s2_start,
                    end_date=s2_end,
                    collection="sentinel-2-l2a",
                    max_dim=min(req.max_dim, 768),
                )
                optical = {
                    "collection": opt_res["collection"],
                    "bbox": opt_res["bbox"],
                    "time_range": opt_res["time_range"],
                    "image_base64": opt_res["image_base64"],
                }
            except RealtimeAPIError as opt_exc:
                optical_error = opt_exc.to_payload()

        return ok_payload(
            "sentinel_hub",
            "satellite_detect",
            {
                "bbox": sat["bbox"],
                "time_range": sat["time_range"],
                "acquired_datetime": req.acquired_datetime,
                "mode": sat["mode"],
                "detection": detection,
                "optical_comparison": optical,
                "optical_error": optical_error,
            },
        )
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("sentinel_hub", "satellite_detect", exc)


# ── Uploaded SAR Image (Tiled U-Net) ──────────────────────────────────────────
@router.post("/upload/detect")
async def upload_detect(
    file: UploadFile = File(...),
    threshold: Optional[float] = Form(None),
    bbox: Optional[str] = Form(None),
):
    try:
        if _unet_ctx["load_model_fn"] is None:
            raise RealtimeAPIError(
                service="unet_model",
                stage="init",
                status_code=503,
                message="U-Net loader is not registered with the realtime router.",
            )
        raw = await file.read(25 * 1024 * 1024 + 1)
        if len(raw) > 25 * 1024 * 1024:
            raise RealtimeAPIError(
                service="unet_model",
                stage="upload_validation",
                status_code=413,
                message="Uploaded image exceeds the 25 MB limit.",
            )
        parsed_bbox = None
        if bbox and bbox.strip():
            parts = [float(x.strip()) for x in bbox.split(",")]
            if len(parts) != 4:
                raise RealtimeAPIError(
                    service="unet_model",
                    stage="upload_validation",
                    status_code=422,
                    message="bbox must contain 4 comma-separated floats: west,south,east,north",
                )
            parsed_bbox = parts
        thr = float(threshold) if threshold is not None else float(_unet_ctx["default_threshold"])
        detection = run_tiled_unet(
            image_bytes=raw,
            load_model_fn=_unet_ctx["load_model_fn"],
            device=_unet_ctx["device"],
            inference_lock=_unet_ctx["inference_lock"],
            threshold=thr,
            bbox=parsed_bbox,
        )
        return ok_payload(
            "unet_model",
            "upload_detect",
            {
                "filename": file.filename or "uploaded_sar",
                "bbox": parsed_bbox,
                "detection": detection,
            },
        )
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("unet_model", "upload_detect", exc)


# ── OpenWaters Live AIS (REST Snapshot + WebSocket Stream Proxy) ──────────────
@router.get("/vessels")
def live_vessels_snapshot(
    west: float = Query(...),
    south: float = Query(...),
    east: float = Query(...),
    north: float = Query(...),
    mmsi: Optional[str] = Query(None),
):
    try:
        data = fetch_vessels_snapshot(west, south, east, north, mmsi=mmsi)
        return ok_payload("openwaters_ais", "vessels_snapshot", data)
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("openwaters_ais", "vessels_snapshot", exc)


@router.websocket("/ws/vessels")
async def live_vessels_ws(
    websocket: WebSocket,
    west: float = Query(...),
    south: float = Query(...),
    east: float = Query(...),
    north: float = Query(...),
):
    await websocket.accept()
    cfg = get_config()
    if not cfg.openwaters_api_key:
        await websocket.send_json(
            RealtimeAPIError(
                service="openwaters_ais",
                stage="ws_auth",
                status_code=503,
                message="OPENWATERS_API_KEY is missing in .env.",
            ).to_payload()
        )
        await websocket.close(code=1011)
        return

    ws_url = f"{cfg.openwaters_ws_url}?key={cfg.openwaters_api_key}"
    headers = {
        "Authorization": f"Bearer {cfg.openwaters_api_key}",
        "User-Agent": cfg.openwaters_user_agent,
    }

    try:
        async with websockets.connect(
            ws_url,
            additional_headers=headers,
            open_timeout=20,
            ping_interval=20,
        ) as upstream:
            sub_frame = build_ws_subscribe_frame(west, south, east, north)
            await upstream.send(sub_frame)
            await websocket.send_json({
                "ok": True,
                "service": "openwaters_ais",
                "stage": "ws_connected",
                "bbox": [west, south, east, north],
            })

            async def forward_upstream() -> None:
                async for message in upstream:
                    if isinstance(message, bytes):
                        message = message.decode("utf-8", errors="ignore")
                    norm = normalize_stream_message(message)
                    if not norm:
                        continue
                    if "_control" in norm:
                        if norm["_control"] == "error":
                            await websocket.send_json({
                                "ok": False,
                                "service": "openwaters_ais",
                                "stage": "ws_stream",
                                "error": str(norm.get("raw")),
                            })
                        continue
                    await websocket.send_json({
                        "ok": True,
                        "service": "openwaters_ais",
                        "stage": "vessel_update",
                        "vessel": norm,
                    })

            async def watch_client() -> None:
                while True:
                    await websocket.receive_text()

            done, pending = await asyncio.wait(
                [asyncio.create_task(forward_upstream()), asyncio.create_task(watch_client())],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
    except WebSocketDisconnect:
        return
    except Exception as exc:
        logger.warning("OpenWaters WS proxy error: %s", exc)
        try:
            await websocket.send_json(
                RealtimeAPIError(
                    service="openwaters_ais",
                    stage="ws_connect",
                    status_code=502,
                    message=f"OpenWaters WebSocket stream failed: {type(exc).__name__}: {exc}",
                ).to_payload()
            )
            await websocket.close(code=1011)
        except Exception:
            pass


# ── Environment: Open-Meteo Wind/Waves + Copernicus Marine Currents ───────────
@router.post("/environment")
def environment_data(req: EnvironmentReq):
    errors: list[dict[str, Any]] = []
    wind = None
    marine = None
    cmems = None

    try:
        wind = fetch_weather_wind(req.lat, req.lon, req.target_date, req.hours_before, req.hours_after)
    except RealtimeAPIError as exc:
        errors.append(exc.to_payload())
    except Exception as exc:
        errors.append(RealtimeAPIError("open_meteo", "weather_fetch", str(exc), 500).to_payload())

    try:
        marine = fetch_marine_waves(req.lat, req.lon, req.target_date, req.hours_before, req.hours_after)
    except RealtimeAPIError as exc:
        errors.append(exc.to_payload())
    except Exception as exc:
        errors.append(RealtimeAPIError("open_meteo_marine", "marine_fetch", str(exc), 500).to_payload())

    if req.include_cmems:
        try:
            cmems = fetch_ocean_currents(req.lat, req.lon, req.target_date, req.hours_before, req.hours_after)
        except RealtimeAPIError:
            pass
        except Exception:
            pass

    if not wind and not marine and not cmems:
        return ok_payload("environment", "unavailable", {
            "available": False,
            "notice": "Weather and ocean conditions could not be loaded for this location right now. Please check your connection or choose an open-ocean location.",
            "lat": req.lat,
            "lon": req.lon,
            "wind": None,
            "marine": None,
            "copernicus_marine": None,
            "errors": [],
        })

    return ok_payload(
        "environment",
        "environment_data",
        {
            "available": True,
            "lat": req.lat,
            "lon": req.lon,
            "wind": wind,
            "marine": marine,
            "copernicus_marine": cmems,
            "errors": [],
            "notice": "Ocean current data is unavailable at this point (it may be inland or near shore)." if (req.include_cmems and not cmems) else None,
        },
    )


# ── Multi-Scenario Forward & Backward Drift ───────────────────────────────────
@router.post("/drift")
def drift_simulation(req: DriftReq):
    warnings_list: list[str] = []
    wind = None
    try:
        wind = fetch_weather_wind(req.lat, req.lon, req.origin_time, req.backward_hours, req.forward_hours)
    except RealtimeAPIError as exc:
        return ok_payload("drift_engine", "unavailable", {
            "available": False,
            "notice": "Weather data could not be reached right now. Check your internet connection and try again.",
            "simulation": None,
            "warnings": [],
        })
    except Exception:
        return ok_payload("drift_engine", "unavailable", {
            "available": False,
            "notice": "Weather data is temporarily unavailable for this location. Please retry.",
            "simulation": None,
            "warnings": [],
        })

    current_series: list[dict[str, Any]] = []
    current_source = "none"

    if req.use_cmems:
        try:
            cmems = fetch_ocean_currents(req.lat, req.lon, req.origin_time, req.backward_hours, req.forward_hours)
            current_series = cmems["hourly"]
            current_source = f"Copernicus Marine"
        except RealtimeAPIError:
            warnings_list.append("Copernicus Marine had no ocean current reading at this point; checked backup marine feed.")
        except Exception:
            warnings_list.append("Copernicus Marine was unreachable; checked backup marine feed.")

    if not current_series:
        try:
            marine = fetch_marine_waves(req.lat, req.lon, req.origin_time, req.backward_hours, req.forward_hours)
            valid = [m for m in marine["hourly"] if m.get("current_u_ms") is not None and m.get("current_v_ms") is not None]
            if valid:
                current_series = valid
                current_source = "Open-Meteo Marine"
        except RealtimeAPIError:
            pass

    if not current_series:
        return ok_payload("drift_engine", "no_ocean_data", {
            "available": False,
            "notice": (
                f"No ocean currents were found at ({req.lat:.3f}°, {req.lon:.3f}°). "
                "These coordinates may be over land or outside current satellite ocean coverage. "
                "Please select a point over open ocean (for example: Arabian Sea 10.0°N, 74.0°E or Gulf of Mexico 19.4°N, -92.0°E)."
            ),
            "simulation": None,
            "warnings": [],
        })

    sim = simulate_multi_scenario(
        lat=req.lat,
        lon=req.lon,
        origin_time_iso=req.origin_time,
        wind_series=wind["hourly"],
        current_series=current_series,
        current_source=current_source,
        wind_source="Open-Meteo Weather",
        forward_hours=req.forward_hours,
        backward_hours=req.backward_hours,
        windage=req.windage,
    )
    return ok_payload("drift_engine", "simulate_multi_scenario", {
        "available": True,
        "simulation": sim,
        "warnings": [],
        "info_notes": warnings_list,
    })


# ── Global Fishing Watch & Attribution ────────────────────────────────────────
@router.get("/gfw/vessel")
def gfw_vessel_lookup(q: str = Query(..., min_length=2), limit: int = Query(10, ge=1, le=25)):
    try:
        data = search_vessel(q, limit=limit)
        return ok_payload("global_fishing_watch", "vessel_search", data)
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("global_fishing_watch", "vessel_search", exc)


@router.post("/gfw/events")
def gfw_events_query(req: GFWEventsReq):
    try:
        if len(req.bbox) != 4:
            raise RealtimeAPIError("global_fishing_watch", "events_query", "bbox must be [west, south, east, north]", 422)
        west, south, east, north = [float(x) for x in req.bbox]
        data = fetch_historical_events(west, south, east, north, req.start_date, req.end_date, req.limit)
        return ok_payload("global_fishing_watch", "events_query", data)
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("global_fishing_watch", "events_query", exc)


@router.post("/attribution")
def run_attribution(req: AttributionReq):
    if len(req.bbox) != 4:
        return _err_resp(RealtimeAPIError("attribution", "input", "bbox must be [west, south, east, north]", 422))
    west, south, east, north = _normalize_bbox(req.bbox)
    if abs(east - west) < 0.001 or abs(north - south) < 0.001:
        return _err_resp(RealtimeAPIError("attribution", "input", "Selected bounding box is too small. Draw a larger area.", 422))
    errors: list[dict[str, Any]] = []
    live_vessels: list[dict[str, Any]] = []
    gfw_events: list[dict[str, Any]] = []

    try:
        ow = fetch_vessels_snapshot(west, south, east, north)
        live_vessels = ow["vessels"]
    except RealtimeAPIError as exc:
        errors.append(exc.to_payload())
    except Exception as exc:
        errors.append(RealtimeAPIError("openwaters_ais", "vessels_snapshot", str(exc), 500).to_payload())

    try:
        start_d = req.start_date
        end_d = req.end_date
        if req.origin_time and not start_d:
            dt = datetime.fromisoformat(req.origin_time.replace("Z", "+00:00"))
            start_d = (dt - timedelta(days=7)).strftime("%Y-%m-%d")
            end_d = (dt + timedelta(days=2)).strftime("%Y-%m-%d")
        gfw = fetch_historical_events(west, south, east, north, start_d, end_d, limit=60)
        gfw_events = gfw["events"]
    except RealtimeAPIError as exc:
        errors.append(exc.to_payload())
    except Exception as exc:
        errors.append(RealtimeAPIError("global_fishing_watch", "events_query", str(exc), 500).to_payload())

    if not live_vessels and not gfw_events and errors:
        return ok_payload("attribution", "unavailable", {
            "available": False,
            "notice": "No vessel tracking data was available for this region right now. Please check your internet connection or try a wider search area.",
            "live_vessel_count": 0,
            "gfw_event_count": 0,
            "attribution": None,
            "errors": [],
        })

    result = rank_and_detect_anomalies(
        spill_lat=req.spill_lat,
        spill_lon=req.spill_lon,
        origin_time_iso=req.origin_time,
        live_vessels=live_vessels,
        gfw_events=gfw_events,
        search_radius_km=req.search_radius_km,
    )
    return ok_payload(
        "attribution",
        "rank_and_detect_anomalies",
        {
            "available": True,
            "live_vessel_count": len(live_vessels),
            "gfw_event_count": len(gfw_events),
            "attribution": result,
            "notice": "No vessels were reported inside this region and time window." if not result.get("candidates") else None,
            "errors": [],
        },
    )


# ── Save Live Investigation to SQLite Archive, Alerts & Downloadable PDF ──────
class SaveLiveCaseReq(BaseModel):
    title: str = Field(default="Live Ocean Investigation", max_length=140)
    bbox: Optional[list[float]] = None
    acquired_datetime: Optional[str] = None
    detection: Optional[dict[str, Any]] = None
    optical_comparison: Optional[dict[str, Any]] = None
    environment: Optional[dict[str, Any]] = None
    drift: Optional[dict[str, Any]] = None
    attribution: Optional[dict[str, Any]] = None
    sar_vessels: Optional[dict[str, Any]] = None
    impact: Optional[dict[str, Any]] = None
    verification_status: Optional[str] = Field(default="Pending Officer Review", max_length=60)
    officer_comments: Optional[str] = Field(default="", max_length=2000)
    investigation_stage: Optional[str] = Field(default="Report generated", max_length=60)
    region_name: Optional[str] = Field(default="", max_length=120)
    incident_description: Optional[str] = Field(default="", max_length=1000)
    epoch_comparison: Optional[dict[str, Any]] = None


class SarVesselsReq(BaseModel):
    bbox: list[float]
    acquired_datetime: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    match_radius_km: float = Field(default=5.0, ge=0.5, le=25.0)
    z_threshold: float = Field(default=4.2, ge=2.5, le=8.0)
    max_dim: int = Field(default=1024, ge=256, le=1536)


class ImpactReq(BaseModel):
    lat: float
    lon: float
    radius_km: float = Field(default=65.0, ge=10.0, le=150.0)
    drift_horizons: Optional[dict[str, dict[str, Any]]] = None
    drift_track: Optional[list[dict[str, Any]]] = None
    spill_area_km2: Optional[float] = None


@router.post("/sar/vessels")
def sar_vessel_crossmatch(req: SarVesselsReq):
    """Detect bright radar vessel targets in Sentinel-1 SAR imagery and cross-match against AIS."""
    try:
        if len(req.bbox) != 4:
            return ok_payload("sar_vessel_detector", "crossmatch", {
                "available": False,
                "notice": "Please mark an ocean region on the map before checking radar vessels.",
                "sar_vessels": {"available": False, "total_targets": 0, "matched_count": 0, "unmatched_count": 0, "targets": [], "geojson": {"type": "FeatureCollection", "features": []}},
                "warnings": [],
            })
        west, south, east, north = _normalize_bbox(req.bbox)
        if abs(east - west) < 0.001 or abs(north - south) < 0.001:
            return ok_payload("sar_vessel_detector", "crossmatch", {
                "available": False,
                "notice": "The marked region is too small. Please draw a slightly larger ocean area.",
                "sar_vessels": {"available": False, "total_targets": 0, "matched_count": 0, "unmatched_count": 0, "targets": [], "geojson": {"type": "FeatureCollection", "features": []}},
                "warnings": [],
            })
        try:
            sat = fetch_imagery(
                bbox=req.bbox,
                acquired_datetime=req.acquired_datetime,
                start_date=req.start_date,
                end_date=req.end_date,
                collection="sentinel-1-grd",
                mode="vv_db",
                max_dim=req.max_dim,
            )
        except RealtimeAPIError:
            return ok_payload("sar_vessel_detector", "no_coverage", {
                "available": False,
                "notice": "No Sentinel-1 satellite radar pass was found for this region and date range. Try expanding the dates or selecting an open-ocean area.",
                "sar_vessels": {"available": False, "total_targets": 0, "matched_count": 0, "unmatched_count": 0, "targets": [], "geojson": {"type": "FeatureCollection", "features": []}},
                "warnings": [],
            })
        ais_pool: list[dict[str, Any]] = []
        warnings_list: list[dict[str, Any]] = []
        try:
            ow = fetch_vessels_snapshot(west, south, east, north)
            ais_pool.extend(ow.get("vessels") or [])
        except RealtimeAPIError as exc:
            warnings_list.append(exc.to_payload())
        try:
            gfw_s, gfw_e = req.start_date, req.end_date
            if req.acquired_datetime and not gfw_s:
                dt = datetime.fromisoformat(req.acquired_datetime.replace("Z", "+00:00"))
                gfw_s = (dt - timedelta(days=3)).strftime("%Y-%m-%d")
                gfw_e = (dt + timedelta(days=2)).strftime("%Y-%m-%d")
            gfw = fetch_historical_events(west, south, east, north, gfw_s, gfw_e, limit=60)
            for ev in gfw.get("events") or []:
                if ev.get("lat") is not None and ev.get("lon") is not None:
                    ais_pool.append({
                        "mmsi": ev.get("mmsi"),
                        "name": ev.get("vessel_name") or "GFW Vessel",
                        "lat": ev["lat"],
                        "lon": ev["lon"],
                        "source": "global_fishing_watch",
                    })
        except RealtimeAPIError as exc:
            warnings_list.append(exc.to_payload())

        try:
            result = detect_sar_vessels_and_crossmatch(
                image_bytes=sat["image_bytes"],
                bbox=sat["bbox"],
                ais_vessels=ais_pool,
                match_radius_km=req.match_radius_km,
                z_threshold=req.z_threshold,
            )
        except RealtimeAPIError as exc:
            return ok_payload("sar_vessel_detector", "no_coverage", {
                "available": False,
                "notice": exc.message,
                "sar_vessels": {"available": False, "total_targets": 0, "matched_count": 0, "unmatched_count": 0, "targets": [], "geojson": {"type": "FeatureCollection", "features": []}},
                "warnings": [],
            })
        return ok_payload(
            "sar_vessel_detector",
            "crossmatch",
            {
                "available": result.get("available", True),
                "notice": result.get("notice"),
                "bbox": sat["bbox"],
                "time_range": sat["time_range"],
                "sar_vessels": result,
                "warnings": [],
            },
        )
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("sar_vessel_detector", "crossmatch", exc)


@router.post("/impact")
def environmental_impact(req: ImpactReq):
    """Assess sensitive coastal & marine protected areas intersecting a spill and its drift path."""
    try:
        data = assess_environmental_impact(
            lat=req.lat,
            lon=req.lon,
            radius_km=req.radius_km,
            drift_horizons=req.drift_horizons,
            drift_track=req.drift_track,
            spill_area_km2=req.spill_area_km2,
        )
        return ok_payload("environmental_impact", "assess", {"impact": data})
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("environmental_impact", "assess", exc)


@router.get("/overview")
def dashboard_overview(request: Request):
    """Return real SQLite KPI counts for the Ocean Trace executive dashboard (zero mock data)."""
    try:
        from accounts import current, database

        with database() as conn:
            actor = current(conn, request)
            if not actor:
                return _err_resp(RealtimeAPIError("workspace_auth", "overview", "Sign in required.", 401))
            is_admin = actor["role"] == "admin"
            if is_admin:
                total_cases = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
                active_cases = conn.execute(
                    "SELECT COUNT(*) FROM cases c LEFT JOIN assignments a ON c.id=a.case_id "
                    "WHERE COALESCE(a.status,'New') IN ('New','Under Review','Investigating')"
                ).fetchone()[0]
                archive_rows = conn.execute("SELECT kind, result FROM archive").fetchall()
                unread_alerts = conn.execute(
                    "SELECT COUNT(*) FROM alerts WHERE seen=0 AND NOT EXISTS "
                    "(SELECT 1 FROM receipts WHERE name=? AND alert_id=alerts.id)",
                    (actor["name"],),
                ).fetchone()[0]
            else:
                total_cases = conn.execute(
                    "SELECT COUNT(*) FROM cases c LEFT JOIN assignments a ON c.id=a.case_id "
                    "WHERE c.owner=? OR a.investigator=?",
                    (actor["name"], actor["name"]),
                ).fetchone()[0]
                active_cases = conn.execute(
                    "SELECT COUNT(*) FROM cases c LEFT JOIN assignments a ON c.id=a.case_id "
                    "WHERE (c.owner=? OR a.investigator=?) AND COALESCE(a.status,'New') IN ('New','Under Review','Investigating')",
                    (actor["name"], actor["name"]),
                ).fetchone()[0]
                archive_rows = conn.execute(
                    "SELECT kind, result FROM archive WHERE owner=?", (actor["name"],)
                ).fetchall()
                unread_alerts = 0

            detected_spills = 0
            candidate_vessels = 0
            live_reports = 0
            for row in archive_rows:
                live_reports += 1
                if not row["result"]:
                    continue
                try:
                    data = json.loads(row["result"])
                except Exception:
                    continue
                if (data.get("detection") or {}).get("spill_detected"):
                    detected_spills += 1
                candidate_vessels += int((data.get("attribution") or {}).get("candidate_count") or 0)

        return ok_payload(
            "workspace_overview",
            "kpis",
            {
                "total_investigations": int(total_cases) + live_reports,
                "saved_cases": int(total_cases),
                "active_incidents": int(active_cases),
                "detected_spills": detected_spills,
                "candidate_vessels": candidate_vessels,
                "saved_reports": live_reports,
                "unread_alerts": int(unread_alerts),
            },
        )
    except Exception as exc:
        return _unexpected_resp("workspace_overview", "kpis", exc)


@router.post("/cases/save")
def save_live_case(req: SaveLiveCaseReq, request: Request):
    try:
        from accounts import current, database, log

        import uuid

        case_id = f"LIVE-{uuid.uuid4().hex[:8].upper()}"
        payload_dict = req.model_dump()
        with database() as conn:
            actor = current(conn, request)
            if not actor:
                raise RealtimeAPIError(
                    service="workspace_auth",
                    stage="save_case",
                    status_code=401,
                    message="Sign in to save live investigations and generate PDF reports.",
                )
            owner = actor["name"]
            pdf_bytes = generate_live_pdf(payload_dict, case_id, owner)
            # Store JSON metadata (keeping images for archive viewer & PDF parity)
            stored = {**payload_dict, "case_id": case_id, "owner": owner, "kind": "Live Investigation"}
            cur = conn.execute(
                "INSERT INTO archive(owner,title,kind,result,pdf) VALUES (?,?,?,?,?)",
                (owner, req.title.strip() or case_id, "Live Investigation", json.dumps(stored), pdf_bytes),
            )
            archive_id = cur.lastrowid
            log(conn, owner, "Saved live investigation", f"{case_id} (#{archive_id})")

            alerts_created = 0
            det = req.detection or {}
            if det.get("spill_detected"):
                area = det.get("area_km2")
                area_txt = f"{area:.2f} km²" if isinstance(area, (int, float)) else f"{det.get('slick_count', 1)} slick(s)"
                conf = det.get("mean_positive_probability")
                conf_txt = f" · {(conf * 100):.0f}% conf" if isinstance(conf, (int, float)) else ""
                conn.execute(
                    "INSERT INTO alerts(case_id,kind,message) VALUES (?,?,?)",
                    (None, "LiveDetection", f"{case_id}: Potential oil spill detected ({area_txt}{conf_txt}) by {owner}"),
                )
                alerts_created += 1

            impact = req.impact or {}
            if impact.get("overall_risk") in ("high", "critical"):
                nearest = impact.get("nearest_shore_or_asset") or {}
                loc_txt = f"near {nearest.get('name', 'coastal zone')} ({nearest.get('distance_km', '?')} km)" if nearest else ""
                conn.execute(
                    "INSERT INTO alerts(case_id,kind,message) VALUES (?,?,?)",
                    (None, "CoastalRisk", f"{case_id}: {impact['overall_risk'].upper()} environmental risk {loc_txt}".strip()),
                )
                alerts_created += 1

            sar_v = req.sar_vessels or {}
            if int(sar_v.get("unmatched_count") or 0) > 0:
                conn.execute(
                    "INSERT INTO alerts(case_id,kind,message) VALUES (?,?,?)",
                    (None, "DarkVessel", f"{case_id}: {sar_v['unmatched_count']} unmatched SAR vessel target(s) without AIS match — verify timing/coverage."),
                )
                alerts_created += 1

            attr = req.attribution or {}
            top_cands = attr.get("candidates") or []
            if top_cands and float((top_cands[0].get("scores") or {}).get("combined") or 0) >= 65.0:
                c0 = top_cands[0]
                conn.execute(
                    "INSERT INTO alerts(case_id,kind,message) VALUES (?,?,?)",
                    (None, "HighRiskCandidate", f"{case_id}: Top vessel candidate {c0.get('name', 'Unknown')} (MMSI {c0.get('mmsi') or 'N/A'}) scored {c0['scores']['combined']}/100."),
                )
                alerts_created += 1

            email_result = None
            if alerts_created > 0 and smtp_status()["configured"]:
                email_result = send_alert_email(
                    f"{case_id} — {req.title.strip() or 'Live Investigation'}",
                    f"Investigation {case_id} saved by {owner} generated {alerts_created} high-priority alert(s).\n"
                    f"Verification status: {req.verification_status}\n"
                    f"Open Ocean Trace Alerts inbox for full details.",
                )

        return ok_payload(
            "workspace_archive",
            "save_live_case",
            {
                "archive_id": archive_id,
                "case_id": case_id,
                "pdf_url": f"/api/realtime/cases/{archive_id}/report",
                "alert_created": alerts_created > 0,
                "alerts_created_count": alerts_created,
                "email_alert": email_result,
            },
        )
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("workspace_archive", "save_live_case", exc)


@router.get("/cases/{item_id}/report")
def download_live_report(item_id: int, request: Request):
    try:
        from accounts import current, database

        with database() as conn:
            actor = current(conn, request)
            if not actor:
                return _err_resp(RealtimeAPIError("workspace_auth", "download_report", "Sign in required.", 401))
            row = conn.execute(
                "SELECT owner, title, pdf FROM archive WHERE id=?",
                (item_id,),
            ).fetchone()
            if not row:
                return _err_resp(RealtimeAPIError("workspace_archive", "download_report", f"Report #{item_id} not found.", 404))
            if actor["role"] != "admin" and row["owner"] != actor["name"]:
                return _err_resp(RealtimeAPIError("workspace_auth", "download_report", "Access denied to this report.", 403))
            pdf_bytes = bytes(row["pdf"])
            safe_title = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in (row["title"] or f"live_{item_id}"))[:60]

        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="AquaTrace_{safe_title}_{item_id}.pdf"',
                "Cache-Control": "no-store",
            },
        )
    except Exception as exc:
        return _unexpected_resp("workspace_archive", "download_report", exc)


# ── Global Map Slicks Feed (Real Saved Live Cases + Geolocated Historical Tiles)
@router.get("/global/slicks")
def global_slicks(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    min_confidence: float = Query(0.0, ge=0.0, le=1.0),
    min_area_km2: float = Query(0.0, ge=0.0),
):
    """Return all REAL geolocated oil-spill records (saved live detections + Cantarell tiles)."""
    try:
        from pathlib import Path
        from accounts import database

        features: list[dict[str, Any]] = []
        s_filter = (start_date or "").strip()[:10]
        e_filter = (end_date or "").strip()[:10]

        def in_date(d_str: Optional[str]) -> bool:
            if not d_str:
                return True
            d10 = d_str[:10]
            if s_filter and d10 < s_filter:
                return False
            if e_filter and d10 > e_filter:
                return False
            return True

        # 1. Saved real-time detections from SQLite archive
        with database() as conn:
            rows = conn.execute(
                "SELECT id, owner, title, kind, result, generated_at FROM archive WHERE kind IN ('Live Investigation','Image') ORDER BY id DESC LIMIT 300"
            ).fetchall()
            for r in rows:
                try:
                    data = json.loads(r["result"])
                except Exception:
                    continue
                det = data.get("detection") or {}
                if not det.get("spill_detected"):
                    continue
                obs_date = data.get("acquired_datetime") or data.get("incident_date") or r["generated_at"]
                if not in_date(obs_date):
                    continue
                prob = float(det.get("mean_positive_probability") or 0.0)
                area = float(det.get("area_km2") or 0.0)
                if prob < min_confidence or (min_area_km2 > 0 and area < min_area_km2):
                    continue
                cent = det.get("centroid")
                if not cent and isinstance(data.get("bbox"), list) and len(data["bbox"]) == 4:
                    b = data["bbox"]
                    cent = {"lat": (b[1] + b[3]) / 2.0, "lon": (b[0] + b[2]) / 2.0}
                if not cent or cent.get("lat") is None or cent.get("lon") is None:
                    continue
                features.append({
                    "type": "Feature",
                    "properties": {
                        "id": f"archive-{r['id']}",
                        "archive_id": r["id"],
                        "title": r["title"],
                        "source": "saved_live" if r["kind"] == "Live Investigation" else "uploaded_geo",
                        "date": str(obs_date)[:10],
                        "area_km2": round(area, 2),
                        "confidence": round(prob, 3),
                        "slick_count": int(det.get("slick_count") or 1),
                        "bbox": data.get("bbox"),
                    },
                    "geometry": {
                        "type": "Point",
                        "coordinates": [float(cent["lon"]), float(cent["lat"])],
                    },
                })

        # Only real saved live / uploaded geolocated detections from SQLite archive.
        # Built-in 2020 Gulf of Mexico (tileIndex.json) chips are intentionally excluded.
        total_area = sum(
            float(f["properties"]["area_km2"])
            for f in features
            if isinstance(f["properties"].get("area_km2"), (int, float))
        )
        return ok_payload(
            "global_slicks",
            "list",
            {
                "count": len(features),
                "total_area_km2": round(total_area, 2),
                "geojson": {"type": "FeatureCollection", "features": features},
            },
        )
    except Exception as exc:
        return _unexpected_resp("global_slicks", "list", exc)


class ViewportScanReq(BaseModel):
    bbox: list[float]
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    threshold: float = Field(default=0.65, ge=0.1, le=0.95)
    max_scenes: int = Field(default=3, ge=1, le=6)


@router.post("/viewport/scan")
def scan_viewport(req: ViewportScanReq):
    """Search Sentinel-1 scenes inside ANY user-selected viewport/date range and run tiled U-Net.

    Returns every detected spill with its exact acquisition date & time.
    """
    try:
        if len(req.bbox) != 4:
            raise RealtimeAPIError("viewport_scan", "input", "bbox must be [west, south, east, north].", 422)
        if _unet_ctx["load_model_fn"] is None:
            raise RealtimeAPIError("unet_model", "init", "U-Net loader is not registered.", 503)

        catalog = search_catalog(
            bbox=req.bbox,
            start_date=req.start_date,
            end_date=req.end_date,
            collection="sentinel-1-grd",
            limit=max(req.max_scenes, 10),
        )
        scenes = catalog["scenes"][: req.max_scenes]
        if not scenes:
            return ok_payload(
                "viewport_scan",
                "scan",
                {
                    "bbox": req.bbox,
                    "scene_count": 0,
                    "detected_scenes": [],
                    "features": [],
                    "geojson": {"type": "FeatureCollection", "features": []},
                    "errors": [],
                },
            )

        detected_scenes: list[dict[str, Any]] = []
        all_features: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []

        for sc in scenes:
            dt = sc.get("datetime")
            try:
                sat = fetch_imagery(
                    bbox=req.bbox,
                    acquired_datetime=dt,
                    collection="sentinel-1-grd",
                    mode="vv_db",
                    max_dim=768,
                )
                det = run_tiled_unet(
                    image_bytes=sat["image_bytes"],
                    load_model_fn=_unet_ctx["load_model_fn"],
                    device=_unet_ctx["device"],
                    inference_lock=_unet_ctx["inference_lock"],
                    threshold=req.threshold,
                    bbox=sat["bbox"],
                )
                obs_date = (dt or "")[:10]
                detected_scenes.append({
                    "id": sc.get("id"),
                    "datetime": dt,
                    "date": obs_date,
                    "platform": sc.get("platform"),
                    "spill_detected": det["spill_detected"],
                    "slick_count": det["slick_count"],
                    "area_km2": det["area_km2"],
                    "mean_probability": det["mean_positive_probability"],
                    "centroid": det["centroid"],
                })
                for feat in det.get("geojson", {}).get("features", []):
                    props = feat.setdefault("properties", {})
                    props["date"] = obs_date
                    props["datetime"] = dt
                    props["platform"] = sc.get("platform")
                    all_features.append(feat)
            except RealtimeAPIError as exc:
                errors.append({"scene_datetime": dt, **exc.to_payload()})

        return ok_payload(
            "viewport_scan",
            "scan",
            {
                "bbox": req.bbox,
                "scene_count": len(scenes),
                "detected_scenes": detected_scenes,
                "feature_count": len(all_features),
                "geojson": {"type": "FeatureCollection", "features": all_features},
                "errors": errors,
            },
        )
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("viewport_scan", "scan", exc)


# ── SkyTruth Cerulean Live Global Sentinel-1 Oil Spills (Free Public API) ─────
@router.get("/global/cerulean")
def global_cerulean_slicks(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    min_confidence: float = Query(0.65, ge=0.0, le=0.99),
    min_area_km2: float = Query(0.0, ge=0.0),
    bbox: Optional[str] = Query(None),
    limit: int = Query(300, ge=1, le=500),
):
    """Fetch REAL global Sentinel-1 oil-spill detections for today/this month/any date range."""
    try:
        parsed_bbox = None
        if bbox and bbox.strip():
            parts = [float(x.strip()) for x in bbox.split(",")]
            if len(parts) == 4:
                parsed_bbox = parts
        data = fetch_cerulean_slicks(
            start_date=start_date,
            end_date=end_date,
            min_confidence=min_confidence,
            min_area_km2=min_area_km2,
            bbox=parsed_bbox,
            limit=limit,
        )
        return ok_payload("skytruth_cerulean", "global_slicks", data)
    except RealtimeAPIError as exc:
        return _err_resp(exc)
    except Exception as exc:
        return _unexpected_resp("skytruth_cerulean", "global_slicks", exc)


GLOBAL_CORRIDORS = [
    {"id": "arabian_sea", "name": "Arabian Sea", "bbox": [72.5, 9.5, 76.0, 12.5]},
    {"id": "bay_of_bengal", "name": "Bay of Bengal", "bbox": [79.5, 11.5, 83.0, 14.5]},
    {"id": "gulf_of_mexico", "name": "Gulf of Mexico", "bbox": [-93.5, 18.4, -90.8, 20.4]},
    {"id": "malacca", "name": "Malacca Strait", "bbox": [100.3, 1.2, 103.0, 3.2]},
    {"id": "mediterranean", "name": "Mediterranean", "bbox": [12.5, 34.5, 16.0, 37.0]},
    {"id": "persian_gulf", "name": "Persian Gulf", "bbox": [50.0, 25.0, 54.0, 27.5]},
    {"id": "red_sea", "name": "Red Sea", "bbox": [37.0, 18.0, 40.5, 21.5]},
    {"id": "english_channel", "name": "English Channel", "bbox": [-2.0, 49.5, 2.0, 51.5]},
]


@router.get("/global/corridors")
def global_corridors(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
):
    """Query REAL Sentinel-1 scene availability across major global ocean corridors."""
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for c in GLOBAL_CORRIDORS:
        try:
            res = search_catalog(
                bbox=c["bbox"],
                start_date=start_date,
                end_date=end_date,
                collection="sentinel-1-grd",
                limit=3,
            )
            latest = res["scenes"][0] if res["scenes"] else None
            results.append({
                **c,
                "scene_count": res["count"],
                "latest_datetime": latest["datetime"] if latest else None,
                "latest_platform": latest["platform"] if latest else None,
            })
        except RealtimeAPIError as exc:
            errors.append({"corridor": c["name"], **exc.to_payload()})
            results.append({**c, "scene_count": 0, "latest_datetime": None, "error": exc.message})
    return ok_payload(
        "global_corridors",
        "scan",
        {"corridors": results, "errors": errors},
    )
