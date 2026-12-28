"""Copernicus Data Space Ecosystem (Sentinel Hub) live client.

Supports:
- OAuth2 Client Credentials token acquisition with in-memory caching & renewal
- Catalog API search for Sentinel-1 GRD (SAR) and Sentinel-2 L2A (optical)
- Process API imagery retrieval for a user-drawn polygon / bounding box
  - Sentinel-1 VV dB calibrated 3-channel grayscale PNG (U-Net ready)
  - Sentinel-2 L2A true-color PNG (multi-satellite comparison)
"""
from __future__ import annotations

import base64
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from .config import get_config
from .errors import RealtimeAPIError, extract_http_detail

_token_lock = threading.Lock()
_cached_token: dict[str, Any] = {"access_token": None, "expires_at": 0.0}

# Convert Sentinel-1 linear VV backscatter to dB and stretch [-30 dB, -2 dB] -> [0, 1]
# so dark oil slicks and ocean clutter align closely with U-Net training imagery.
S1_VV_DB_EVALSCRIPT = """//VERSION=3
function setup() {
  return {
    input: ["VV", "dataMask"],
    output: { bands: 3, sampleType: "AUTO" }
  };
}

function evaluatePixel(sample) {
  if (sample.dataMask === 0 || sample.VV <= 0) {
    return [0, 0, 0];
  }
  const db = 10.0 * Math.log10(Math.max(sample.VV, 1e-6));
  const minDb = -30.0;
  const maxDb = -2.0;
  const norm = Math.max(0.0, Math.min(1.0, (db - minDb) / (maxDb - minDb)));
  return [norm, norm, norm];
}
"""

# Optional VV+VH false color visualization for analysts inspecting look-alikes.
S1_DUAL_POL_EVALSCRIPT = """//VERSION=3
function setup() {
  return {
    input: ["VV", "VH", "dataMask"],
    output: { bands: 3, sampleType: "AUTO" }
  };
}

function toDbNorm(val, minDb, maxDb) {
  const db = 10.0 * Math.log10(Math.max(val, 1e-6));
  return Math.max(0.0, Math.min(1.0, (db - minDb) / (maxDb - minDb)));
}

function evaluatePixel(sample) {
  if (sample.dataMask === 0 || sample.VV <= 0) {
    return [0, 0, 0];
  }
  const vv = toDbNorm(sample.VV, -30.0, -2.0);
  const vh = sample.VH > 0 ? toDbNorm(sample.VH, -36.0, -8.0) : vv * 0.5;
  const ratio = Math.max(0.0, Math.min(1.0, (vv - vh) * 1.6 + 0.35));
  return [vv, ratio, vh];
}
"""

S2_TRUE_COLOR_EVALSCRIPT = """//VERSION=3
function setup() {
  return {
    input: ["B04", "B03", "B02", "dataMask"],
    output: { bands: 3, sampleType: "AUTO" }
  };
}

function evaluatePixel(sample) {
  if (sample.dataMask === 0) {
    return [0, 0, 0];
  }
  const gain = 2.5;
  return [
    Math.min(1.0, sample.B04 * gain),
    Math.min(1.0, sample.B03 * gain),
    Math.min(1.0, sample.B02 * gain)
  ];
}
"""


def _require_credentials() -> tuple[str, str]:
    cfg = get_config()
    if not cfg.cdse_client_id or not cfg.cdse_client_secret:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="auth",
            status_code=503,
            message="Sentinel Hub credentials missing. Set CDSE_CLIENT_ID and CDSE_CLIENT_SECRET in .env.",
        )
    return cfg.cdse_client_id, cfg.cdse_client_secret


def get_access_token(force_refresh: bool = False) -> str:
    """Fetch or reuse a cached CDSE OAuth2 access token."""
    client_id, client_secret = _require_credentials()
    cfg = get_config()
    now = time.time()

    with _token_lock:
        if (
            not force_refresh
            and _cached_token["access_token"]
            and now < _cached_token["expires_at"] - 60
        ):
            return _cached_token["access_token"]

        try:
            response = httpx.post(
                cfg.cdse_token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": client_id,
                    "client_secret": client_secret,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=cfg.http_timeout,
            )
        except httpx.TimeoutException as exc:
            raise RealtimeAPIError(
                service="sentinel_hub",
                stage="oauth_token",
                status_code=504,
                message=f"Timed out requesting CDSE OAuth2 token from {cfg.cdse_token_url}: {exc}",
            ) from exc
        except httpx.HTTPError as exc:
            raise RealtimeAPIError(
                service="sentinel_hub",
                stage="oauth_token",
                status_code=502,
                message=f"Network error requesting CDSE OAuth2 token: {exc}",
            ) from exc

        if response.status_code != 200:
            detail = extract_http_detail(response)
            raise RealtimeAPIError(
                service="sentinel_hub",
                stage="oauth_token",
                status_code=502,
                upstream_status=response.status_code,
                message=f"CDSE OAuth2 token rejected (HTTP {response.status_code}): {detail}",
            )

        try:
            body = response.json()
            token = body["access_token"]
            expires_in = float(body.get("expires_in", 600))
        except Exception as exc:
            raise RealtimeAPIError(
                service="sentinel_hub",
                stage="oauth_token",
                status_code=502,
                message=f"Unexpected OAuth2 token JSON from CDSE: {exc}",
            ) from exc

        _cached_token["access_token"] = token
        _cached_token["expires_at"] = now + expires_in
        return token


def _bbox_from_geometry(geometry: dict[str, Any]) -> list[float]:
    coords: list[tuple[float, float]] = []

    def walk(node: Any) -> None:
        if isinstance(node, (list, tuple)) and node:
            if isinstance(node[0], (int, float)) and len(node) >= 2:
                coords.append((float(node[0]), float(node[1])))
            else:
                for item in node:
                    walk(item)

    walk(geometry.get("coordinates", []))
    if not coords:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="geometry_validation",
            status_code=422,
            message="Drawn region contains no valid coordinates.",
        )
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    return [min(lons), min(lats), max(lons), max(lats)]


def _normalize_datetime_range(start_date: Optional[str], end_date: Optional[str]) -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    if end_date:
        end_str = end_date.strip()
        if "T" not in end_str:
            end_str = f"{end_str}T23:59:59Z"
        elif not end_str.endswith("Z"):
            end_str += "Z"
    else:
        end_str = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    if start_date:
        start_str = start_date.strip()
        if "T" not in start_str:
            start_str = f"{start_str}T00:00:00Z"
        elif not start_str.endswith("Z"):
            start_str += "Z"
    else:
        start_str = (now - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")

    return start_str, end_str


def search_catalog(
    bbox: Optional[list[float]] = None,
    geometry: Optional[dict[str, Any]] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    collection: str = "sentinel-1-grd",
    limit: int = 20,
) -> dict[str, Any]:
    """Search Copernicus Data Space Sentinel Hub Catalog API."""
    cfg = get_config()
    if collection not in ("sentinel-1-grd", "sentinel-2-l2a"):
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="catalog_search",
            status_code=422,
            message=f"Unsupported collection '{collection}'. Use 'sentinel-1-grd' or 'sentinel-2-l2a'.",
        )

    if not bbox and not geometry:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="catalog_search",
            status_code=422,
            message="Provide either a bounding box [west, south, east, north] or a GeoJSON polygon.",
        )

    if geometry and not bbox:
        bbox = _bbox_from_geometry(geometry)

    start_iso, end_iso = _normalize_datetime_range(start_date, end_date)
    payload: dict[str, Any] = {
        "collections": [collection],
        "datetime": f"{start_iso}/{end_iso}",
        "limit": max(1, min(int(limit), 50)),
    }
    if geometry:
        payload["intersects"] = geometry
    else:
        payload["bbox"] = [float(x) for x in bbox]  # type: ignore[union-attr]

    token = get_access_token()
    try:
        response = httpx.post(
            cfg.cdse_catalog_url,
            json=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            timeout=cfg.http_timeout,
        )
        if response.status_code == 401:
            token = get_access_token(force_refresh=True)
            response = httpx.post(
                cfg.cdse_catalog_url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                timeout=cfg.http_timeout,
            )
    except httpx.TimeoutException as exc:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="catalog_search",
            status_code=504,
            message=f"Timed out searching Sentinel Hub Catalog API: {exc}",
        ) from exc
    except httpx.HTTPError as exc:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="catalog_search",
            status_code=502,
            message=f"Network error searching Sentinel Hub Catalog API: {exc}",
        ) from exc

    if response.status_code != 200:
        detail = extract_http_detail(response)
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="catalog_search",
            status_code=502,
            upstream_status=response.status_code,
            message=f"Sentinel Hub Catalog API failed (HTTP {response.status_code}): {detail}",
        )

    try:
        data = response.json()
        features = data.get("features", [])
    except Exception as exc:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="catalog_search",
            status_code=502,
            message=f"Malformed JSON from Sentinel Hub Catalog API: {exc}",
        ) from exc

    items: list[dict[str, Any]] = []
    for feat in features:
        props = feat.get("properties") or {}
        items.append({
            "id": feat.get("id"),
            "collection": collection,
            "datetime": props.get("datetime"),
            "bbox": feat.get("bbox"),
            "geometry": feat.get("geometry"),
            "cloud_cover": props.get("eo:cloud_cover"),
            "platform": props.get("platform"),
            "orbit_state": props.get("sat:orbit_state"),
            "acquisition_mode": props.get("sar:instrument_mode"),
            "polarizations": props.get("sar:polarizations"),
            "resolution": props.get("gsd"),
        })

    items.sort(key=lambda item: item.get("datetime") or "", reverse=True)
    return {
        "collection": collection,
        "bbox": bbox,
        "date_range": {"start": start_iso, "end": end_iso},
        "count": len(items),
        "scenes": items,
    }


def _compute_dimensions(bbox: list[float], max_dim: int = 1024) -> tuple[int, int, float]:
    """Keep aspect ratio in approximate ground meters and enforce Sentinel Hub's 1500 m/px limit."""
    import math

    west, south, east, north = [float(x) for x in bbox]
    dx = max(abs(east - west), 1e-4)
    dy = max(abs(north - south), 1e-4)
    mean_lat = (south + north) / 2.0
    width_m = dx * 111320.0 * max(math.cos(math.radians(mean_lat)), 0.1)
    height_m = dy * 111320.0
    aspect = width_m / max(height_m, 1.0)

    def dims_for(cap: int) -> tuple[int, int, float]:
        if aspect >= 1.0:
            w = cap
            h = max(256, int(round(cap / aspect)))
        else:
            h = cap
            w = max(256, int(round(cap * aspect)))
        px_m = max(width_m / w, height_m / h)
        return w, h, px_m

    width, height, px_m = dims_for(max_dim)
    # Automatically raise resolution up to Sentinel Hub's 2048px cap if region is large
    if px_m > 1400.0 and max_dim < 2048:
        width, height, px_m = dims_for(2048)

    if px_m > 1480.0:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="geometry_validation",
            status_code=422,
            message=(
                f"Selected region is too large ({width_m/1000:.0f} km × {height_m/1000:.0f} km, "
                f"{px_m:.0f} m/px). Sentinel-1 limit is 1500 m/px — please draw a smaller region "
                "(under ~2,500 km wide) and try again."
            ),
        )
    return width, height, px_m


def fetch_imagery(
    bbox: list[float],
    acquired_datetime: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    collection: str = "sentinel-1-grd",
    geometry: Optional[dict[str, Any]] = None,
    mode: str = "vv_db",
    max_dim: int = 1024,
) -> dict[str, Any]:
    """Fetch Sentinel-1 SAR or Sentinel-2 optical PNG via Process API."""
    cfg = get_config()
    if len(bbox) != 4:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="process_fetch",
            status_code=422,
            message="bbox must be [west, south, east, north].",
        )

    west, south, east, north = [float(x) for x in bbox]
    if west >= east or south >= north:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="process_fetch",
            status_code=422,
            message="Invalid bounding box: ensure west < east and south < north.",
        )

    if acquired_datetime:
        try:
            dt = datetime.fromisoformat(acquired_datetime.replace("Z", "+00:00"))
        except ValueError as exc:
            raise RealtimeAPIError(
                service="sentinel_hub",
                stage="process_fetch",
                status_code=422,
                message=f"Invalid acquired_datetime '{acquired_datetime}': {exc}",
            ) from exc
        time_from = (dt - timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%SZ")
        time_to = (dt + timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        time_from, time_to = _normalize_datetime_range(start_date, end_date)

    width, height, px_m = _compute_dimensions([west, south, east, north], max_dim=max(256, min(max_dim, 1536)))

    bounds: dict[str, Any] = {
        "bbox": [west, south, east, north],
        "properties": {"crs": "http://www.opengis.net/def/crs/EPSG/0/4326"},
    }
    if geometry:
        bounds["geometry"] = geometry

    if collection == "sentinel-1-grd":
        evalscript = S1_DUAL_POL_EVALSCRIPT if mode == "dual_pol" else S1_VV_DB_EVALSCRIPT
        data_block: dict[str, Any] = {
            "type": "sentinel-1-grd",
            "dataFilter": {
                "timeRange": {"from": time_from, "to": time_to},
                "acquisitionMode": "IW",
                "mosaickingOrder": "mostRecent",
            },
            "processing": {
                "backCoeff": "SIGMA0_ELLIPSOID",
                "orthorectify": False,
            },
        }
    elif collection == "sentinel-2-l2a":
        evalscript = S2_TRUE_COLOR_EVALSCRIPT
        data_block = {
            "type": "sentinel-2-l2a",
            "dataFilter": {
                "timeRange": {"from": time_from, "to": time_to},
                "mosaickingOrder": "leastCC",
            },
        }
    else:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="process_fetch",
            status_code=422,
            message=f"Unsupported collection '{collection}'.",
        )

    body = {
        "input": {
            "bounds": bounds,
            "data": [data_block],
        },
        "output": {
            "width": width,
            "height": height,
            "responses": [
                {
                    "identifier": "default",
                    "format": {"type": "image/png"},
                }
            ],
        },
        "evalscript": evalscript,
    }

    token = get_access_token()
    try:
        response = httpx.post(
            cfg.cdse_process_url,
            json=body,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "image/png",
            },
            timeout=max(cfg.http_timeout, 60.0),
        )
        if response.status_code == 401:
            token = get_access_token(force_refresh=True)
            response = httpx.post(
                cfg.cdse_process_url,
                json=body,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "Accept": "image/png",
                },
                timeout=max(cfg.http_timeout, 60.0),
            )
    except httpx.TimeoutException as exc:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="process_fetch",
            status_code=504,
            message=f"Timed out fetching imagery from Sentinel Hub Process API: {exc}",
        ) from exc
    except httpx.HTTPError as exc:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="process_fetch",
            status_code=502,
            message=f"Network error fetching imagery from Sentinel Hub Process API: {exc}",
        ) from exc

    if response.status_code != 200:
        detail = extract_http_detail(response)
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="process_fetch",
            status_code=502,
            upstream_status=response.status_code,
            message=f"Sentinel Hub Process API failed (HTTP {response.status_code}): {detail}",
        )

    img_bytes = response.content
    if not img_bytes or len(img_bytes) < 100:
        raise RealtimeAPIError(
            service="sentinel_hub",
            stage="process_fetch",
            status_code=502,
            message="Sentinel Hub Process API returned empty image bytes.",
        )

    return {
        "collection": collection,
        "mode": mode,
        "bbox": [west, south, east, north],
        "width": width,
        "height": height,
        "time_range": {"from": time_from, "to": time_to},
        "image_bytes": img_bytes,
        "image_base64": "data:image/png;base64," + base64.b64encode(img_bytes).decode("ascii"),
    }
