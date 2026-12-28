"""OpenWaters live AIS integration (REST snapshot + WebSocket stream).

Keeps the OpenWaters API token strictly on the backend and requires a descriptive
User-Agent header per OpenWaters API specification.
"""
from __future__ import annotations

import json
from typing import Any, Optional

import httpx

from .config import get_config
from .errors import RealtimeAPIError, extract_http_detail


def _headers() -> dict[str, str]:
    cfg = get_config()
    if not cfg.openwaters_api_key:
        raise RealtimeAPIError(
            service="openwaters_ais",
            stage="auth",
            status_code=503,
            message="OpenWaters API key missing. Set OPENWATERS_API_KEY in .env.",
        )
    return {
        "Authorization": f"Bearer {cfg.openwaters_api_key}",
        "User-Agent": cfg.openwaters_user_agent,
        "Accept": "application/json",
    }


def _normalize_feature(feat: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Normalize an OpenWaters GeoJSON Feature or plain vessel dict."""
    if not isinstance(feat, dict):
        return None
    if feat.get("type") == "Feature":
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates") or []
        if len(coords) < 2:
            return None
        lon, lat = coords[0], coords[1]
        props = feat.get("properties") or {}
    else:
        lat = feat.get("lat") or feat.get("latitude") or feat.get("LAT")
        lon = feat.get("lon") or feat.get("lng") or feat.get("longitude") or feat.get("LON")
        if lat is None or lon is None:
            return None
        props = feat

    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return None

    mmsi = props.get("mmsi") or props.get("MMSI") or props.get("UserID") or feat.get("mmsi")
    raw_type = props.get("ship_type") or props.get("vessel_type") or props.get("Type") or props.get("type")
    if isinstance(raw_type, str) and raw_type.lower() in ("event", "feature"):
        raw_type = None

    return {
        "mmsi": str(mmsi) if mmsi is not None else "",
        "imo": str(props.get("imo") or props.get("ImoNumber")) if (props.get("imo") or props.get("ImoNumber")) else None,
        "name": (
            props.get("name")
            or props.get("ship_name")
            or props.get("vessel_name")
            or props.get("Name")
            or ""
        ).strip() or None,
        "callsign": (
            props.get("callsign")
            or props.get("call_sign")
            or props.get("CallSign")
            or ""
        ).strip() or None,
        "ship_type": raw_type,
        "flag": props.get("flag") or props.get("country"),
        "lat": round(lat_f, 6),
        "lon": round(lon_f, 6),
        "sog": props.get("sog") if props.get("sog") is not None else (props.get("Sog") if props.get("Sog") is not None else props.get("speed")),
        "cog": props.get("cog") if props.get("cog") is not None else (props.get("Cog") if props.get("Cog") is not None else props.get("course")),
        "heading": props.get("heading") if props.get("heading") is not None else (props.get("TrueHeading") if props.get("TrueHeading") is not None else props.get("hdg")),
        "nav_status": props.get("nav_status") if props.get("nav_status") is not None else (props.get("NavigationalStatus") if props.get("NavigationalStatus") is not None else props.get("status")),
        "timestamp": props.get("timestamp") or props.get("time") or props.get("last_updated"),
        "source": "openwaters_live",
    }


def fetch_vessels_snapshot(
    west: float,
    south: float,
    east: float,
    north: float,
    mmsi: Optional[str] = None,
) -> dict[str, Any]:
    """Query OpenWaters REST /v1/vessels for vessels currently in the bounding box."""
    cfg = get_config()
    # Normalize & clamp bbox to valid WGS-84 range and safe span so OpenWaters never rejects "bbox out of range"
    west, east = min(float(west), float(east)), max(float(west), float(east))
    south, north = min(float(south), float(north)), max(float(south), float(north))
    west = max(-180.0, min(180.0, west))
    east = max(-180.0, min(180.0, east))
    south = max(-85.0, min(85.0, south))
    north = max(-85.0, min(85.0, north))
    if west >= east or south >= north:
        return {"bbox": [west, south, east, north], "count": 0, "vessels": []}
    # OpenWaters rejects overly wide bounding boxes; cap span cleanly around the center
    max_span = 8.0
    if (east - west) > max_span:
        cx = (west + east) / 2.0
        west, east = max(-180.0, cx - max_span / 2.0), min(180.0, cx + max_span / 2.0)
    if (north - south) > max_span:
        cy = (south + north) / 2.0
        south, north = max(-85.0, cy - max_span / 2.0), min(85.0, cy + max_span / 2.0)

    # OpenWaters expects minLat,minLon,maxLat,maxLon
    params: dict[str, str] = {
        "bbox": f"{south:.5f},{west:.5f},{north:.5f},{east:.5f}",
    }
    if mmsi:
        params["mmsi"] = mmsi.strip()

    url = f"{cfg.openwaters_rest_url}/v1/vessels"
    headers = _headers()

    try:
        response = httpx.get(url, params=params, headers=headers, timeout=cfg.http_timeout)
    except httpx.TimeoutException as exc:
        raise RealtimeAPIError(
            service="openwaters_ais",
            stage="vessels_snapshot",
            status_code=504,
            message=f"Timed out querying OpenWaters REST API ({url}): {exc}",
        ) from exc
    except httpx.HTTPError as exc:
        raise RealtimeAPIError(
            service="openwaters_ais",
            stage="vessels_snapshot",
            status_code=502,
            message=f"Network error querying OpenWaters REST API ({url}): {exc}",
        ) from exc

    if response.status_code != 200:
        detail = extract_http_detail(response)
        raise RealtimeAPIError(
            service="openwaters_ais",
            stage="vessels_snapshot",
            status_code=502,
            upstream_status=response.status_code,
            message=f"OpenWaters REST /v1/vessels failed (HTTP {response.status_code}): {detail}",
        )

    try:
        body = response.json()
    except Exception as exc:
        raise RealtimeAPIError(
            service="openwaters_ais",
            stage="vessels_snapshot",
            status_code=502,
            message=f"Malformed JSON from OpenWaters /v1/vessels: {exc}",
        ) from exc

    raw_items: list[Any]
    if isinstance(body, dict) and body.get("type") == "FeatureCollection":
        raw_items = body.get("features") or []
    elif isinstance(body, dict) and isinstance(body.get("vessels"), list):
        raw_items = body["vessels"]
    elif isinstance(body, list):
        raw_items = body
    else:
        raw_items = []

    vessels: list[dict[str, Any]] = []
    for item in raw_items:
        norm = _normalize_feature(item)
        if norm is not None:
            vessels.append(norm)

    return {
        "bbox": [west, south, east, north],
        "count": len(vessels),
        "vessels": vessels,
    }


def build_ws_subscribe_frame(west: float, south: float, east: float, north: float) -> str:
    """Build subscription JSON frame for OpenWaters WebSocket /v1/stream.

    OpenWaters /v1/stream expects a 2D array: [[south, west, north, east]].
    """
    return json.dumps({
        "type": "subscribe",
        "bbox": [[round(float(south), 5), round(float(west), 5), round(float(north), 5), round(float(east), 5)]],
    })


def normalize_stream_message(raw_text: str) -> Optional[dict[str, Any]]:
    """Parse and normalize a single OpenWaters WebSocket AIS frame."""
    try:
        msg = json.loads(raw_text)
    except Exception:
        return None
    if not isinstance(msg, dict):
        return None
    # Skip heartbeat / welcome / ack frames
    msg_type = str(msg.get("type") or msg.get("MessageType") or "").lower()
    if msg_type in ("ping", "pong", "heartbeat", "subscribed", "ack", "welcome", "error"):
        return {"_control": msg_type, "raw": msg}

    # Handle nested GeoJSON or AIS payloads (including OpenWaters {"type": "event", "message": {...}})
    candidate = msg.get("data") if isinstance(msg.get("data"), dict) else msg
    if isinstance(candidate.get("message"), dict):
        merged = {**candidate, **candidate["message"]}
        # Preserve top-level timestamp & mmsi if inner message uses different names
        if candidate.get("time") and not merged.get("timestamp"):
            merged["timestamp"] = candidate["time"]
        return _normalize_feature(merged)
    if isinstance(candidate.get("position"), dict):
        merged = {**candidate, **candidate["position"]}
        return _normalize_feature(merged)
    return _normalize_feature(candidate)
