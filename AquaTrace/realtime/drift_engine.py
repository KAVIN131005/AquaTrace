"""Multi-scenario forward & backward oil-spill drift engine.

Uses REAL environmental forcing vectors:
- Wind (u, v in m/s) from Open-Meteo Weather/Archive API
- Ocean currents (u, v in m/s) from Copernicus Marine (preferred)
  or Open-Meteo Marine API (explicitly labeled as fallback source)

Computes:
- Forward forecast trajectory for 6h, 12h, 24h, 48h horizons
- Backward source-origin estimate (default -24h)
- Multi-scenario ensemble (nominal, wind+25%, wind-25%, current+25%, current-25%)
  matching PDF Enhancement #3.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any, Optional


def _parse_iso(ts: str) -> datetime:
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    elif "T" in s and "+" not in s[10:] and "-" not in s[10:]:
        s += "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _nearest_vector(series: list[dict[str, Any]], target: datetime, u_key: str, v_key: str) -> tuple[float, float]:
    best_u, best_v = 0.0, 0.0
    best_diff = float("inf")
    for item in series:
        u = item.get(u_key)
        v = item.get(v_key)
        t_str = item.get("time")
        if u is None or v is None or not t_str:
            continue
        try:
            dt = _parse_iso(t_str)
        except ValueError:
            continue
        diff = abs((dt - target).total_seconds())
        if diff < best_diff:
            best_diff = diff
            best_u = float(u)
            best_v = float(v)
    return best_u, best_v


def _integrate_track(
    start_lat: float,
    start_lon: float,
    origin_time: datetime,
    hours: int,
    wind_series: list[dict[str, Any]],
    current_series: list[dict[str, Any]],
    windage: float = 0.03,
    wind_scale: float = 1.0,
    current_scale: float = 1.0,
) -> list[dict[str, Any]]:
    step = 1 if hours >= 0 else -1
    lat, lon = float(start_lat), float(start_lon)
    points: list[dict[str, Any]] = []

    for h in range(0, hours + step, step):
        t = origin_time + timedelta(hours=h)
        wu, wv = _nearest_vector(wind_series, t, "wind_u_ms", "wind_v_ms")
        cu, cv = _nearest_vector(current_series, t, "current_u_ms", "current_v_ms")
        points.append({
            "hour_offset": h,
            "time": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "wind_speed_ms": round(math.hypot(wu, wv), 3),
            "current_speed_ms": round(math.hypot(cu, cv), 3),
        })
        if h == hours:
            break
        mid_t = t + timedelta(minutes=30 * step)
        mwu, mwv = _nearest_vector(wind_series, mid_t, "wind_u_ms", "wind_v_ms")
        mcu, mcv = _nearest_vector(current_series, mid_t, "current_u_ms", "current_v_ms")
        east_ms = mcu * current_scale + (mwu * wind_scale * windage)
        north_ms = mcv * current_scale + (mwv * wind_scale * windage)
        # 1 hour = 3600 s => 3.6 km per (m/s)
        d_east_km = step * 3.6 * east_ms
        d_north_km = step * 3.6 * north_ms
        lon += d_east_km / (111.32 * max(math.cos(math.radians(lat)), 0.05))
        lat += d_north_km / 111.32

    return points


def simulate_multi_scenario(
    lat: float,
    lon: float,
    origin_time_iso: Optional[str],
    wind_series: list[dict[str, Any]],
    current_series: list[dict[str, Any]],
    current_source: str,
    wind_source: str,
    forward_hours: int = 48,
    backward_hours: int = 24,
    windage: float = 0.03,
) -> dict[str, Any]:
    """Run nominal + perturbed ensemble forward & backward drift simulations."""
    if origin_time_iso:
        try:
            origin_dt = _parse_iso(origin_time_iso)
        except ValueError:
            origin_dt = datetime.now(timezone.utc)
    else:
        origin_dt = datetime.now(timezone.utc)

    scenarios_cfg = [
        ("nominal", "Nominal Forecast", 1.0, 1.0),
        ("wind_high", "Strong Wind (+25%)", 1.25, 1.0),
        ("wind_low", "Weak Wind (-25%)", 0.75, 1.0),
        ("current_high", "Strong Current (+25%)", 1.0, 1.25),
        ("current_low", "Weak Current (-25%)", 1.0, 0.75),
    ]

    forward_scenarios: list[dict[str, Any]] = []
    backward_scenarios: list[dict[str, Any]] = []

    for key, label, ws, cs in scenarios_cfg:
        fwd = _integrate_track(lat, lon, origin_dt, abs(forward_hours), wind_series, current_series, windage, ws, cs)
        bwd = _integrate_track(lat, lon, origin_dt, -abs(backward_hours), wind_series, current_series, windage, ws, cs)
        forward_scenarios.append({"id": key, "label": label, "wind_scale": ws, "current_scale": cs, "track": fwd})
        backward_scenarios.append({"id": key, "label": label, "wind_scale": ws, "current_scale": cs, "track": bwd})

    # Extract 6h, 12h, 24h, 48h milestone positions from the nominal track
    nominal_fwd = forward_scenarios[0]["track"]
    horizons = {}
    for h in (6, 12, 24, 48):
        match = next((p for p in nominal_fwd if p["hour_offset"] == h), None)
        if match:
            horizons[f"{h}h"] = match

    nominal_bwd = backward_scenarios[0]["track"]
    origin_estimate = nominal_bwd[-1] if nominal_bwd else None

    # Uncertainty polygon bounding the backward origin cloud
    bwd_end_pts = [sc["track"][-1] for sc in backward_scenarios if sc["track"]]
    uncertainty_bbox = None
    if bwd_end_pts:
        lats = [p["lat"] for p in bwd_end_pts]
        lons = [p["lon"] for p in bwd_end_pts]
        pad = 0.02
        uncertainty_bbox = [
            round(min(lons) - pad, 5),
            round(min(lats) - pad, 5),
            round(max(lons) + pad, 5),
            round(max(lats) + pad, 5),
        ]

    # Build GeoJSON FeatureCollection for MapLibre rendering
    features: list[dict[str, Any]] = []
    for sc in forward_scenarios:
        features.append({
            "type": "Feature",
            "properties": {"kind": "forward", "scenario": sc["id"], "label": sc["label"]},
            "geometry": {
                "type": "LineString",
                "coordinates": [[p["lon"], p["lat"]] for p in sc["track"]],
            },
        })
    for sc in backward_scenarios:
        features.append({
            "type": "Feature",
            "properties": {"kind": "backward", "scenario": sc["id"], "label": sc["label"]},
            "geometry": {
                "type": "LineString",
                "coordinates": [[p["lon"], p["lat"]] for p in sc["track"]],
            },
        })

    return {
        "origin": {"lat": lat, "lon": lon, "time": origin_dt.strftime("%Y-%m-%dT%H:%M:%SZ")},
        "sources": {"wind": wind_source, "current": current_source},
        "windage_factor": windage,
        "forward_hours": forward_hours,
        "backward_hours": backward_hours,
        "horizons": horizons,
        "estimated_origin": origin_estimate,
        "origin_uncertainty_bbox": uncertainty_bbox,
        "forward_scenarios": forward_scenarios,
        "backward_scenarios": backward_scenarios,
        "geojson": {"type": "FeatureCollection", "features": features},
    }
