"""Environmental & Coastal Impact Assessment engine (PDF Enhancement #6).

Queries REAL geographic features via the public OpenStreetMap Overpass API
(coastlines, marine protected areas, nature reserves, ports/harbours, wetlands,
beaches, estuaries, fishing/aquaculture sites) around the detected spill and its
predicted forward drift horizons.

ZERO mock zones: if Overpass returns no mapped features in open ocean or is
temporarily unavailable, the API explicitly reports the real status.
"""
from __future__ import annotations

import math
from typing import Any, Optional

import httpx

from .errors import RealtimeAPIError, extract_http_detail

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _compass(deg: float) -> str:
    dirs = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return dirs[int((deg + 22.5) // 45) % 8]


def _classify_zone(tags: dict[str, str]) -> Optional[tuple[str, int]]:
    """Return (category_label, base_sensitivity_weight) for an OSM element."""
    if tags.get("boundary") == "protected_area" or tags.get("leisure") == "nature_reserve":
        return ("Marine Protected Area / Reserve", 4)
    if tags.get("natural") in ("wetland", "reef", "mangrove"):
        return ("Sensitive Ecosystem", 4)
    if tags.get("landuse") == "aquaculture" or tags.get("man_made") == "fish_trap":
        return ("Fishing / Aquaculture Zone", 3)
    if tags.get("harbour") or tags.get("industrial") == "port" or tags.get("landuse") == "port" or tags.get("amenity") == "ferry_terminal":
        return ("Port / Maritime Infrastructure", 2)
    if tags.get("natural") in ("beach", "bay", "coastline"):
        return ("Coastal Zone / Shoreline", 2)
    return None


def _element_coord(el: dict[str, Any]) -> Optional[tuple[float, float]]:
    if el.get("lat") is not None and el.get("lon") is not None:
        return float(el["lat"]), float(el["lon"])
    c = el.get("center")
    if isinstance(c, dict) and c.get("lat") is not None and c.get("lon") is not None:
        return float(c["lat"]), float(c["lon"])
    return None


def assess_environmental_impact(
    lat: float,
    lon: float,
    radius_km: float = 65.0,
    drift_horizons: Optional[dict[str, dict[str, Any]]] = None,
    drift_track: Optional[list[dict[str, Any]]] = None,
    spill_area_km2: Optional[float] = None,
) -> dict[str, Any]:
    """Assess nearby coastal & marine protected assets using real OSM Overpass data."""
    r_m = int(max(10.0, min(radius_km, 150.0)) * 1000)
    query = f"""
    [out:json][timeout:18];
    (
      nwr["boundary"="protected_area"](around:{r_m},{lat:.5f},{lon:.5f});
      nwr["leisure"="nature_reserve"](around:{r_m},{lat:.5f},{lon:.5f});
      nwr["natural"="wetland"](around:{r_m},{lat:.5f},{lon:.5f});
      nwr["natural"="reef"](around:{r_m},{lat:.5f},{lon:.5f});
      nwr["natural"="beach"](around:{r_m},{lat:.5f},{lon:.5f});
      nwr["landuse"="aquaculture"](around:{r_m},{lat:.5f},{lon:.5f});
      nwr["harbour"](around:{r_m},{lat:.5f},{lon:.5f});
      nwr["landuse"="port"](around:{r_m},{lat:.5f},{lon:.5f});
      way["natural"="coastline"](around:{r_m},{lat:.5f},{lon:.5f});
    );
    out center 180;
    """

    last_err = None
    body = None
    used_url = None
    for url in OVERPASS_URLS:
        try:
            resp = httpx.post(
                url,
                data={"data": query},
                headers={"User-Agent": "AquaTrace-OceanTrace/1.0 (marine-oil-spill-research)"},
                timeout=22.0,
            )
            if resp.status_code == 200:
                body = resp.json()
                used_url = url
                break
            last_err = f"HTTP {resp.status_code}: {extract_http_detail(resp)}"
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"

    if body is None:
        raise RealtimeAPIError(
            service="environmental_impact",
            stage="overpass_query",
            status_code=502,
            message=f"Could not query OpenStreetMap Overpass marine/coastal zones: {last_err}",
        )

    elements = body.get("elements") or []
    seen_keys: set[str] = set()
    zones: list[dict[str, Any]] = []

    # Check forward trajectory ETA if provided
    track_pts = drift_track or []
    if not track_pts and drift_horizons:
        track_pts = [pt for pt in drift_horizons.values() if pt.get("lat") is not None and pt.get("lon") is not None]

    for el in elements:
        tags = el.get("tags") or {}
        cls = _classify_zone(tags)
        if not cls:
            continue
        coord = _element_coord(el)
        if not coord:
            continue
        category, weight = cls
        z_lat, z_lon = coord
        name = tags.get("name") or tags.get("name:en") or tags.get("official_name") or category
        dedupe = f"{category}:{name.lower()}"
        if dedupe in seen_keys:
            continue
        seen_keys.add(dedupe)

        dist_km = _haversine_km(lat, lon, z_lat, z_lon)
        brg = _bearing_deg(lat, lon, z_lat, z_lon)

        # Estimate closest approach along the predicted forward trajectory
        min_track_dist = dist_km
        eta_hours = None
        for pt in track_pts:
            if pt.get("lat") is None or pt.get("lon") is None:
                continue
            d_pt = _haversine_km(float(pt["lat"]), float(pt["lon"]), z_lat, z_lon)
            if d_pt < min_track_dist:
                min_track_dist = d_pt
                if pt.get("hour_offset") is not None:
                    eta_hours = int(pt["hour_offset"])

        in_drift_path = bool(track_pts) and (min_track_dist <= 15.0 or min_track_dist < dist_km * 0.72)
        if min_track_dist <= 10.0 and weight >= 3:
            risk = "critical"
        elif min_track_dist <= 20.0 or (in_drift_path and weight >= 3):
            risk = "high"
        elif dist_km <= 35.0 or in_drift_path:
            risk = "moderate"
        else:
            risk = "low"

        zones.append({
            "id": f"osm-{el.get('type', 'n')}-{el.get('id')}",
            "name": name,
            "category": category,
            "sensitivity_weight": weight,
            "lat": round(z_lat, 5),
            "lon": round(z_lon, 5),
            "distance_km": round(dist_km, 2),
            "bearing_deg": round(brg, 1),
            "direction": _compass(brg),
            "closest_forecast_km": round(min_track_dist, 2),
            "estimated_approach_hours": eta_hours if in_drift_path else None,
            "in_drift_path": in_drift_path,
            "risk_level": risk,
        })

    risk_order = {"critical": 0, "high": 1, "moderate": 2, "low": 3}
    zones.sort(key=lambda z: (risk_order.get(z["risk_level"], 9), z["closest_forecast_km"], -z["sensitivity_weight"]))
    zones = zones[:35]

    nearest_coast = next((z for z in zones if "Coast" in z["category"] or "Port" in z["category"]), zones[0] if zones else None)
    protected_hits = [z for z in zones if "Protected" in z["category"] or "Ecosystem" in z["category"]]
    fishing_hits = [z for z in zones if "Fishing" in z["category"]]
    high_risk_count = sum(1 for z in zones if z["risk_level"] in ("critical", "high"))

    if any(z["risk_level"] == "critical" for z in zones):
        overall_risk = "critical"
    elif high_risk_count > 0:
        overall_risk = "high"
    elif any(z["risk_level"] == "moderate" for z in zones):
        overall_risk = "moderate"
    else:
        overall_risk = "low"

    features = [
        {
            "type": "Feature",
            "properties": {
                "id": z["id"],
                "name": z["name"],
                "category": z["category"],
                "risk_level": z["risk_level"],
                "distance_km": z["distance_km"],
                "eta_hours": z["estimated_approach_hours"],
                "in_drift_path": z["in_drift_path"],
            },
            "geometry": {"type": "Point", "coordinates": [z["lon"], z["lat"]]},
        }
        for z in zones
    ]

    return {
        "source": "OpenStreetMap Overpass API",
        "endpoint": used_url,
        "query_center": {"lat": lat, "lon": lon},
        "search_radius_km": radius_km,
        "spill_area_km2": spill_area_km2,
        "overall_risk": overall_risk,
        "total_sensitive_zones": len(zones),
        "high_risk_zones": high_risk_count,
        "protected_area_count": len(protected_hits),
        "fishing_zone_count": len(fishing_hits),
        "nearest_shore_or_asset": nearest_coast,
        "zones": zones,
        "geojson": {"type": "FeatureCollection", "features": features},
    }
