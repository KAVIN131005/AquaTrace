"""Global Fishing Watch (GFW) v3 API client.

Provides:
- Vessel identity lookup by MMSI / IMO / name
- Historical vessel events (fishing, loitering, encounters, port visits)
  around a target region and time window
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from .config import get_config
from .errors import RealtimeAPIError, extract_http_detail

EVENT_DATASETS = [
    "public-global-fishing-events:latest",
    "public-global-loitering-events:latest",
    "public-global-encounters-events:latest",
    "public-global-port-visits-events:latest",
]


def _headers() -> dict[str, str]:
    cfg = get_config()
    if not cfg.gfw_api_token:
        raise RealtimeAPIError(
            service="global_fishing_watch",
            stage="auth",
            status_code=503,
            message="Global Fishing Watch token missing. Set GFW_API_TOKEN in .env.",
        )
    return {
        "Authorization": f"Bearer {cfg.gfw_api_token}",
        "Accept": "application/json",
    }


def search_vessel(query: str, limit: int = 10) -> dict[str, Any]:
    """Search GFW Vessel Identity API by MMSI, IMO, or vessel name."""
    cfg = get_config()
    q = (query or "").strip()
    if not q:
        raise RealtimeAPIError(
            service="global_fishing_watch",
            stage="vessel_search",
            status_code=422,
            message="Provide a vessel name, MMSI, or IMO to search.",
        )

    url = f"{cfg.gfw_base_url}/vessels/search"
    params = [
        ("query", q),
        ("datasets[0]", "public-global-vessel-identity:latest"),
        ("limit", str(max(1, min(limit, 25)))),
    ]
    try:
        response = httpx.get(url, params=params, headers=_headers(), timeout=cfg.http_timeout)
    except httpx.TimeoutException as exc:
        raise RealtimeAPIError(
            service="global_fishing_watch",
            stage="vessel_search",
            status_code=504,
            message=f"Timed out searching Global Fishing Watch vessels: {exc}",
        ) from exc
    except httpx.HTTPError as exc:
        raise RealtimeAPIError(
            service="global_fishing_watch",
            stage="vessel_search",
            status_code=502,
            message=f"Network error searching Global Fishing Watch vessels: {exc}",
        ) from exc

    if response.status_code != 200:
        detail = extract_http_detail(response)
        raise RealtimeAPIError(
            service="global_fishing_watch",
            stage="vessel_search",
            status_code=502,
            upstream_status=response.status_code,
            message=f"GFW vessel search failed (HTTP {response.status_code}): {detail}",
        )

    body = response.json()
    entries = body.get("entries") or []
    vessels: list[dict[str, Any]] = []
    for entry in entries:
        reg_info = (entry.get("registryInfo") or [{}])[0] if entry.get("registryInfo") else {}
        self_rep = (entry.get("selfReportedInfo") or [{}])[0] if entry.get("selfReportedInfo") else {}
        vessels.append({
            "id": entry.get("id") or self_rep.get("id"),
            "name": reg_info.get("shipname") or self_rep.get("shipname"),
            "mmsi": self_rep.get("ssvid") or reg_info.get("ssvid"),
            "imo": reg_info.get("imo") or self_rep.get("imo"),
            "flag": reg_info.get("flag") or self_rep.get("flag"),
            "callsign": reg_info.get("callsign") or self_rep.get("callsign"),
            "vessel_type": reg_info.get("vesselInfo", {}).get("geartypes") if isinstance(reg_info.get("vesselInfo"), dict) else self_rep.get("geartypes"),
            "source_dataset": entry.get("dataset"),
        })

    return {"query": q, "count": len(vessels), "vessels": vessels}


def fetch_historical_events(
    west: float,
    south: float,
    east: float,
    north: float,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Query GFW Events API for historical vessel events within a bounding box."""
    cfg = get_config()
    now = datetime.now(timezone.utc)
    if end_date:
        end_str = end_date[:10]
    else:
        end_str = now.strftime("%Y-%m-%d")
    if start_date:
        start_str = start_date[:10]
    else:
        start_str = (now - timedelta(days=30)).strftime("%Y-%m-%d")

    url = f"{cfg.gfw_base_url}/events"
    params = {"limit": str(max(1, min(limit, 100))), "offset": "0"}
    payload = {
        "datasets": EVENT_DATASETS,
        "startDate": start_str,
        "endDate": end_str,
        "geometry": {
            "type": "Polygon",
            "coordinates": [[
                [float(west), float(south)],
                [float(east), float(south)],
                [float(east), float(north)],
                [float(west), float(north)],
                [float(west), float(south)],
            ]],
        },
    }

    try:
        response = httpx.post(url, params=params, json=payload, headers=_headers(), timeout=cfg.http_timeout)
    except httpx.TimeoutException as exc:
        raise RealtimeAPIError(
            service="global_fishing_watch",
            stage="events_query",
            status_code=504,
            message=f"Timed out querying Global Fishing Watch events: {exc}",
        ) from exc
    except httpx.HTTPError as exc:
        raise RealtimeAPIError(
            service="global_fishing_watch",
            stage="events_query",
            status_code=502,
            message=f"Network error querying Global Fishing Watch events: {exc}",
        ) from exc

    if response.status_code not in (200, 201):
        detail = extract_http_detail(response)
        raise RealtimeAPIError(
            service="global_fishing_watch",
            stage="events_query",
            status_code=502,
            upstream_status=response.status_code,
            message=f"GFW events query failed (HTTP {response.status_code}): {detail}",
        )

    body = response.json()
    entries = body.get("entries") or []
    events: list[dict[str, Any]] = []
    # Strict spatial filter: GFW v3 /events can occasionally return out-of-region port visits
    pad = 0.75
    min_lon, max_lon = min(west, east) - pad, max(west, east) + pad
    min_lat, max_lat = min(south, north) - pad, max(south, north) + pad
    for entry in entries:
        pos = entry.get("position") or {}
        lat = pos.get("lat")
        lon = pos.get("lon")
        if lat is None or lon is None:
            continue
        if not (min_lat <= float(lat) <= max_lat and min_lon <= float(lon) <= max_lon):
            continue
        vessel = entry.get("vessel") or {}
        events.append({
            "event_id": entry.get("id"),
            "type": entry.get("type"),
            "start": entry.get("start"),
            "end": entry.get("end"),
            "lat": lat,
            "lon": lon,
            "vessel_id": vessel.get("id"),
            "vessel_name": vessel.get("name"),
            "mmsi": vessel.get("ssvid"),
            "imo": vessel.get("imo"),
            "flag": vessel.get("flag"),
            "vessel_type": vessel.get("type"),
            "distances": entry.get("distances"),
            "source": "global_fishing_watch",
        })

    return {
        "bbox": [west, south, east, north],
        "date_range": {"start": start_str, "end": end_str},
        "total": body.get("total", len(events)),
        "count": len(events),
        "events": events,
    }
