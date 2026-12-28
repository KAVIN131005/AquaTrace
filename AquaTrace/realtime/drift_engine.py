"""Multi-particle Lagrangian forward & backward oil-spill drift engine.

Uses REAL environmental forcing vectors:
- Wind (u, v in m/s) from Open-Meteo Weather/Archive API
- Ocean currents (u, v in m/s) from Copernicus Marine (preferred)
  or Open-Meteo Marine API (explicitly labeled)

Outputs OpenDrift-style outputs matching PDF Screens 8 & 9:
- 5 deterministic forcing scenarios (nominal, wind ±25%, current ±25%)
- 80-particle Lagrangian oil plume ensemble with turbulent horizontal diffusion
  and wind_drift_factor spread (0.015 → 0.055) for BOTH backward & forward runs
- Per-hour particle cloud snapshots so the UI slider smoothly animates the
  ENTIRE spreading oil-spill patch forward and backward in time
- Convex-hull plume polygons for every horizon (0h, +6h, +12h, +24h, +48h, -24h)
"""
from __future__ import annotations

import math
import random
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


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin(math.radians(lat2 - lat1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _convex_hull_ring(pts: list[tuple[float, float]]) -> Optional[list[list[float]]]:
    uniq = sorted(set((round(p[0], 5), round(p[1], 5)) for p in pts))
    if len(uniq) < 3:
        return None

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in uniq:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(uniq):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    if len(hull) < 3:
        return None
    ring = [[lon_v, lat_v] for lon_v, lat_v in hull]
    ring.append(ring[0])
    return ring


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
        d_east_km = step * 3.6 * east_ms
        d_north_km = step * 3.6 * north_ms
        lon += d_east_km / (111.32 * max(math.cos(math.radians(lat)), 0.05))
        lat += d_north_km / 111.32

    return points


def _simulate_particle_plume(
    start_lat: float,
    start_lon: float,
    origin_time: datetime,
    hours: int,
    wind_series: list[dict[str, Any]],
    current_series: list[dict[str, Any]],
    n_particles: int = 80,
    seed: int = 42,
    initial_spread_km: float = 1.6,
    diffusivity_km_sqrt_h: float = 0.55,
) -> tuple[list[dict[str, Any]], dict[str, list[list[float]]]]:
    """Run an OpenDrift-style Lagrangian particle plume cloud using REAL wind & current vectors.

    Returns (spaghetti_line_features, hourly_particle_positions_dict).
    """
    rng = random.Random(seed)
    step = 1 if hours >= 0 else -1
    abs_h = abs(hours)

    # Pre-sample forcing at each half-hour step for speed & consistency
    forcing = []
    for h in range(abs_h):
        mid_t = origin_time + timedelta(hours=step * h, minutes=30 * step)
        wu, wv = _nearest_vector(wind_series, mid_t, "wind_u_ms", "wind_v_ms")
        cu, cv = _nearest_vector(current_series, mid_t, "current_u_ms", "current_v_ms")
        forcing.append((wu, wv, cu, cv))

    # Initialize circular oil patch around detected spill centroid
    particles: list[dict[str, Any]] = []
    for i in range(n_particles):
        ang = rng.uniform(0.0, 2.0 * math.pi)
        rad = initial_spread_km * math.sqrt(rng.random())
        d_lat = (rad * math.sin(ang)) / 111.32
        d_lon = (rad * math.cos(ang)) / (111.32 * max(math.cos(math.radians(start_lat)), 0.05))
        # Vary wind_drift_factor realistically from 0.015 to 0.055 (matches OpenDrift rainbow plot!)
        wdf = round(0.015 + (0.040 * i / max(n_particles - 1, 1)), 4)
        cur_jitter = rng.uniform(0.88, 1.12)
        deflect_rad = math.radians(rng.gauss(0.0, 6.0))
        particles.append({
            "lat": start_lat + d_lat,
            "lon": start_lon + d_lon,
            "wdf": wdf,
            "cur_scale": cur_jitter,
            "deflect": deflect_rad,
            "coords": [[round(start_lon + d_lon, 5), round(start_lat + d_lat, 5)]],
        })

    hourly_cloud: dict[str, list[list[float]]] = {
        "0": [[round(p["lon"], 5), round(p["lat"], 5), p["wdf"]] for p in particles]
    }

    for h in range(abs_h):
        wu, wv, cu, cv = forcing[h]
        h_key = str(step * (h + 1))
        snapshot: list[list[float]] = []
        for p in particles:
            # Rotate wind vector slightly (Ekman / Coriolis & sub-grid variability)
            cos_d, sin_d = math.cos(p["deflect"]), math.sin(p["deflect"])
            rwu = wu * cos_d - wv * sin_d
            rwv = wu * sin_d + wv * cos_d
            east_ms = cu * p["cur_scale"] + rwu * p["wdf"]
            north_ms = cv * p["cur_scale"] + rwv * p["wdf"]
            # Turbulent horizontal eddy diffusion (km)
            diff_e = rng.gauss(0.0, diffusivity_km_sqrt_h)
            diff_n = rng.gauss(0.0, diffusivity_km_sqrt_h)
            d_east_km = step * 3.6 * east_ms + diff_e
            d_north_km = step * 3.6 * north_ms + diff_n
            p["lon"] += d_east_km / (111.32 * max(math.cos(math.radians(p["lat"])), 0.05))
            p["lat"] += d_north_km / 111.32
            lon_r = round(p["lon"], 5)
            lat_r = round(p["lat"], 5)
            p["coords"].append([lon_r, lat_r])
            snapshot.append([lon_r, lat_r, p["wdf"]])
        hourly_cloud[h_key] = snapshot

    kind = "particle_forward" if step > 0 else "particle_backward"
    line_features = [
        {
            "type": "Feature",
            "properties": {
                "kind": kind,
                "wind_drift_factor": p["wdf"],
            },
            "geometry": {
                "type": "LineString",
                "coordinates": p["coords"],
            },
        }
        for p in particles
    ]
    return line_features, hourly_cloud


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
    """Run nominal + perturbed ensemble + 80-particle Lagrangian oil plume (backward & forward)."""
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

    # Real multi-particle Lagrangian oil-spill plumes (rainbow spaghetti tracks + hourly clouds!)
    fwd_lines, fwd_cloud = _simulate_particle_plume(
        lat, lon, origin_dt, abs(forward_hours), wind_series, current_series, n_particles=80, seed=101
    )
    bwd_lines, bwd_cloud = _simulate_particle_plume(
        lat, lon, origin_dt, -abs(backward_hours), wind_series, current_series, n_particles=60, seed=202
    )
    hourly_particles: dict[str, list[list[float]]] = {**bwd_cloud, **fwd_cloud}

    # Build growing plume hull polygons at key hours for slick-spread shading
    plume_hulls: dict[str, Optional[list[list[float]]]] = {}
    for h_key, pts in hourly_particles.items():
        if len(pts) >= 3:
            plume_hulls[h_key] = _convex_hull_ring([(p[0], p[1]) for p in pts])

    # Extract 6h, 12h, 24h, 48h milestone positions from nominal track
    nominal_fwd = forward_scenarios[0]["track"]
    horizons = {}
    for h in (6, 12, 24, 48):
        match = next((p for p in nominal_fwd if p["hour_offset"] == h), None)
        if match:
            horizons[f"{h}h"] = match

    nominal_bwd = backward_scenarios[0]["track"]
    origin_estimate = nominal_bwd[-1] if nominal_bwd else None

    bwd_end_pts = [sc["track"][-1] for sc in backward_scenarios if sc["track"]]
    uncertainty_bbox = None
    if bwd_end_pts:
        lats = [p["lat"] for p in bwd_end_pts]
        lons = [p["lon"] for p in bwd_end_pts]
        pad = 0.025
        uncertainty_bbox = [
            round(min(lons) - pad, 5),
            round(min(lats) - pad, 5),
            round(max(lons) + pad, 5),
            round(max(lats) + pad, 5),
        ]

    scenario_summaries: list[dict[str, Any]] = []
    for sc in forward_scenarios:
        tr = sc["track"]
        if len(tr) >= 2:
            dist = _haversine_km(tr[0]["lat"], tr[0]["lon"], tr[-1]["lat"], tr[-1]["lon"])
            brg = _bearing_deg(tr[0]["lat"], tr[0]["lon"], tr[-1]["lat"], tr[-1]["lon"])
        else:
            dist, brg = 0.0, 0.0
        sc["distance_km"] = round(dist, 2)
        sc["bearing_deg"] = round(brg, 1)
        scenario_summaries.append({
            "id": sc["id"],
            "label": sc["label"],
            "distance_km": sc["distance_km"],
            "bearing_deg": sc["bearing_deg"],
            "end_lat": tr[-1]["lat"] if tr else lat,
            "end_lon": tr[-1]["lon"] if tr else lon,
        })

    fwd_all_pts = [(p[0], p[1]) for p in fwd_cloud.get(str(abs(forward_hours)), [])] + [(p["lon"], p["lat"]) for sc in forward_scenarios for p in sc["track"]]
    bwd_all_pts = [(p[0], p[1]) for p in bwd_cloud.get(str(-abs(backward_hours)), [])] + [(p["lon"], p["lat"]) for sc in backward_scenarios for p in sc["track"]]
    fwd_hull = _convex_hull_ring(fwd_all_pts)
    bwd_hull = _convex_hull_ring(bwd_all_pts)

    features: list[dict[str, Any]] = []
    if fwd_hull:
        features.append({
            "type": "Feature",
            "properties": {"kind": "spread_forward", "label": "Forward Oil Spread Area"},
            "geometry": {"type": "Polygon", "coordinates": [fwd_hull]},
        })
    if bwd_hull:
        features.append({
            "type": "Feature",
            "properties": {"kind": "spread_backward", "label": "Probable Origin Region"},
            "geometry": {"type": "Polygon", "coordinates": [bwd_hull]},
        })
    # Rainbow spaghetti particle tracks (OpenDrift-style)
    features.extend(fwd_lines)
    features.extend(bwd_lines)

    for sc in forward_scenarios:
        features.append({
            "type": "Feature",
            "properties": {"kind": "forward", "scenario": sc["id"], "label": sc["label"], "distance_km": sc.get("distance_km"), "bearing_deg": sc.get("bearing_deg")},
            "geometry": {"type": "LineString", "coordinates": [[p["lon"], p["lat"]] for p in sc["track"]]},
        })
    for sc in backward_scenarios:
        features.append({
            "type": "Feature",
            "properties": {"kind": "backward", "scenario": sc["id"], "label": sc["label"]},
            "geometry": {"type": "LineString", "coordinates": [[p["lon"], p["lat"]] for p in sc["track"]]},
        })

    nom_summary = scenario_summaries[0] if scenario_summaries else {}

    return {
        "origin": {"lat": lat, "lon": lon, "time": origin_dt.strftime("%Y-%m-%dT%H:%M:%SZ")},
        "sources": {"wind": wind_source, "current": current_source},
        "windage_factor": windage,
        "particle_count": 80,
        "forward_hours": forward_hours,
        "backward_hours": backward_hours,
        "nominal_distance_km": nom_summary.get("distance_km", 0.0),
        "nominal_bearing_deg": nom_summary.get("bearing_deg", 0.0),
        "scenario_summaries": scenario_summaries,
        "horizons": horizons,
        "estimated_origin": origin_estimate,
        "origin_uncertainty_bbox": uncertainty_bbox,
        "forward_scenarios": forward_scenarios,
        "backward_scenarios": backward_scenarios,
        "hourly_particles": hourly_particles,
        "plume_hulls": plume_hulls,
        "geojson": {"type": "FeatureCollection", "features": features},
    }
