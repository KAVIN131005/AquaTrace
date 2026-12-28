"""SkyTruth Cerulean public OGC API - Features client (NO API key required).

Provides REAL, live global Sentinel-1 detected oil slicks for today, this week,
this month, or any historical date range — powering the global yellow map dots!
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from .errors import RealtimeAPIError, extract_http_detail

CERULEAN_ITEMS_URL = "https://api.cerulean.skytruth.org/collections/public.slick_plus/items"


def _geometry_centroid(geom: Optional[dict[str, Any]]) -> Optional[tuple[float, float]]:
    if not geom:
        return None
    coords: list[tuple[float, float]] = []

    def walk(node: Any) -> None:
        if isinstance(node, (list, tuple)) and node:
            if isinstance(node[0], (int, float)) and len(node) >= 2:
                coords.append((float(node[0]), float(node[1])))
            else:
                for item in node:
                    walk(item)

    walk(geom.get("coordinates", []))
    if not coords:
        return None
    # Sample evenly if huge multipolygon
    lon = sum(c[0] for c in coords) / len(coords)
    lat = sum(c[1] for c in coords) / len(coords)
    return round(lon, 5), round(lat, 5)


def _geometry_bbox(geom: Optional[dict[str, Any]], pad: float = 0.35) -> Optional[list[float]]:
    if not geom:
        return None
    coords: list[tuple[float, float]] = []

    def walk(node: Any) -> None:
        if isinstance(node, (list, tuple)) and node:
            if isinstance(node[0], (int, float)) and len(node) >= 2:
                coords.append((float(node[0]), float(node[1])))
            else:
                for item in node:
                    walk(item)

    walk(geom.get("coordinates", []))
    if not coords:
        return None
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    return [
        round(max(-180.0, min(lons) - pad), 4),
        round(max(-85.0, min(lats) - pad), 4),
        round(min(180.0, max(lons) + pad), 4),
        round(min(85.0, max(lats) + pad), 4),
    ]


def _normalize_iso_range(start_date: Optional[str], end_date: Optional[str]) -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    if end_date:
        e = end_date.strip()
        if "T" not in e:
            e = f"{e}T23:59:59Z"
        elif not e.endswith("Z"):
            e += "Z"
    else:
        e = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    if start_date:
        s = start_date.strip()
        if "T" not in s:
            s = f"{s}T00:00:00Z"
        elif not s.endswith("Z"):
            s += "Z"
    else:
        s = (now - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return s, e


def fetch_global_slicks(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    min_confidence: float = 0.65,
    min_area_km2: float = 0.0,
    bbox: Optional[list[float]] = None,
    limit: int = 300,
) -> dict[str, Any]:
    """Query SkyTruth Cerulean global Sentinel-1 oil slick detections."""
    start_iso, end_iso = _normalize_iso_range(start_date, end_date)
    filters = [f"machine_confidence>={max(0.0, min(float(min_confidence), 0.99)):.2f}"]
    if min_area_km2 > 0:
        filters.append(f"area>={int(min_area_km2 * 1_000_000)}")

    params: dict[str, Any] = {
        "limit": max(1, min(int(limit), 500)),
        "datetime": f"{start_iso}/{end_iso}",
        "filter": " AND ".join(filters),
        "sortby": "-slick_timestamp",
    }
    if bbox and len(bbox) == 4:
        params["bbox"] = f"{bbox[0]:.4f},{bbox[1]:.4f},{bbox[2]:.4f},{bbox[3]:.4f}"

    try:
        resp = httpx.get(CERULEAN_ITEMS_URL, params=params, timeout=30.0)
    except httpx.TimeoutException as exc:
        raise RealtimeAPIError(
            service="skytruth_cerulean",
            stage="global_slicks",
            status_code=504,
            message=f"Timed out querying SkyTruth Cerulean global oil-spill API: {exc}",
        ) from exc
    except httpx.HTTPError as exc:
        raise RealtimeAPIError(
            service="skytruth_cerulean",
            stage="global_slicks",
            status_code=502,
            message=f"Network error querying SkyTruth Cerulean API: {exc}",
        ) from exc

    if resp.status_code != 200:
        detail = extract_http_detail(resp)
        raise RealtimeAPIError(
            service="skytruth_cerulean",
            stage="global_slicks",
            status_code=502,
            upstream_status=resp.status_code,
            message=f"SkyTruth Cerulean API failed (HTTP {resp.status_code}): {detail}",
        )

    body = resp.json()
    raw_features = body.get("features") or []
    features: list[dict[str, Any]] = []
    total_area_km2 = 0.0

    for feat in raw_features:
        props = feat.get("properties") or {}
        geom = feat.get("geometry")
        cent = _geometry_centroid(geom)
        if not cent:
            continue
        area_m2 = float(props.get("area") or 0.0)
        area_km2 = round(area_m2 / 1_000_000.0, 2)
        total_area_km2 += area_km2
        ts = str(props.get("slick_timestamp") or "")
        if ts and not ts.endswith("Z"):
            ts += "Z"
        features.append({
            "type": "Feature",
            "properties": {
                "id": f"cerulean-{props.get('id')}",
                "cerulean_id": props.get("id"),
                "title": f"Slick #{props.get('id')}",
                "source": "skytruth_cerulean",
                "datetime": ts,
                "date": ts[:10],
                "area_km2": area_km2,
                "machine_confidence": round(float(props.get("machine_confidence") or 0.0), 3),
                "slick_confidence": round(float(props.get("slick_confidence") or 0.0), 3),
                "hitl_cls_name": props.get("hitl_cls_name"),
                "s1_scene_id": props.get("s1_scene_id"),
                "slick_url": props.get("slick_url"),
                "bbox": _geometry_bbox(geom, pad=0.35),
                "lat": cent[1],
                "lon": cent[0],
            },
            "geometry": {
                "type": "Point",
                "coordinates": [cent[0], cent[1]],
            },
        })

    return {
        "source": "skytruth_cerulean",
        "date_range": {"start": start_iso, "end": end_iso},
        "total_matched": body.get("numberMatched", len(features)),
        "count": len(features),
        "total_area_km2": round(total_area_km2, 2),
        "geojson": {"type": "FeatureCollection", "features": features},
    }
