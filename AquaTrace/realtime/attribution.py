"""AIS anomaly detection (Isolation Forest) & vessel attribution ranking.

Combines real vessel observations from OpenWaters (live AIS) and Global Fishing Watch
(historical events/identity) with:
- Proximity correlation (distance to detected spill or estimated origin)
- Temporal correlation (overlap with spill observation / origin window)
- Trajectory correlation (heading / course alignment relative to spill origin)
- Isolation Forest anomaly score (speed anomalies, loitering, AIS gaps, event flags)

Always frames outputs as investigation indicators, never proof of guilt.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Optional

import numpy as np
from sklearn.ensemble import IsolationForest


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    s = str(ts).strip()
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _angle_diff(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def rank_and_detect_anomalies(
    spill_lat: float,
    spill_lon: float,
    origin_time_iso: Optional[str],
    live_vessels: list[dict[str, Any]],
    gfw_events: list[dict[str, Any]],
    search_radius_km: float = 100.0,
) -> dict[str, Any]:
    """Run Isolation Forest anomaly detection and rank candidate vessels."""
    origin_dt = _parse_iso(origin_time_iso) or datetime.now(timezone.utc)
    records: list[dict[str, Any]] = []

    # Merge live OpenWaters vessels (strictly within search_radius_km)
    for v in live_vessels:
        if v.get("lat") is None or v.get("lon") is None:
            continue
        dist_km = _haversine_km(spill_lat, spill_lon, float(v["lat"]), float(v["lon"]))
        if dist_km > search_radius_km:
            continue
        sog = float(v["sog"]) if v.get("sog") is not None else -1.0
        cog = float(v["cog"]) if v.get("cog") is not None else None
        vt = _parse_iso(v.get("timestamp"))
        time_diff_h = abs((vt - origin_dt).total_seconds()) / 3600.0 if vt else 0.5
        loiter_flag = 1.0 if (0.0 <= sog <= 2.5 and dist_km <= 40.0) else 0.0
        bearing_to_spill = _bearing_deg(float(v["lat"]), float(v["lon"]), spill_lat, spill_lon)
        heading_align = 1.0 - (_angle_diff(cog, bearing_to_spill) / 180.0) if cog is not None else 0.5

        records.append({
            "key": f"live:{v.get('mmsi') or v.get('name') or id(v)}",
            "source": "openwaters_live",
            "mmsi": v.get("mmsi") or None,
            "imo": v.get("imo") or None,
            "name": v.get("name") or "Unknown Vessel",
            "flag": v.get("flag"),
            "vessel_type": v.get("ship_type"),
            "lat": round(float(v["lat"]), 6),
            "lon": round(float(v["lon"]), 6),
            "sog": None if sog < 0 else round(sog, 2),
            "cog": None if cog is None else round(cog, 1),
            "timestamp": v.get("timestamp"),
            "event_type": "live_ais",
            "distance_km": round(dist_km, 2),
            "time_diff_hours": round(time_diff_h, 2),
            "loiter_indicator": bool(loiter_flag),
            "heading_alignment": round(heading_align, 3),
            "_features": [dist_km, max(sog, 0.0), time_diff_h, loiter_flag, heading_align],
        })

    # Merge Global Fishing Watch historical events (strictly within search_radius_km & skip ancient multi-year port visits)
    for ev in gfw_events:
        if ev.get("lat") is None or ev.get("lon") is None:
            continue
        dist_km = _haversine_km(spill_lat, spill_lon, float(ev["lat"]), float(ev["lon"]))
        if dist_km > search_radius_km:
            continue
        ev_start = _parse_iso(ev.get("start"))
        ev_end = _parse_iso(ev.get("end"))
        if ev_start and ev_end:
            mid = ev_start + (ev_end - ev_start) / 2
            time_diff_h = abs((mid - origin_dt).total_seconds()) / 3600.0
            duration_h = max(0.0, (ev_end - ev_start).total_seconds() / 3600.0)
        else:
            time_diff_h = 24.0
            duration_h = 0.0
        ev_type = str(ev.get("type") or "event").lower()
        # Ignore moored vessels stuck in port for >30 days (not spill transit candidates)
        if ev_type == "port_visit" and duration_h > 720.0:
            continue
        loiter_flag = 1.0 if ("loiter" in ev_type or "encounter" in ev_type) else 0.0

        records.append({
            "key": f"gfw:{ev.get('event_id') or ev.get('mmsi') or id(ev)}",
            "source": "global_fishing_watch",
            "mmsi": ev.get("mmsi") or None,
            "imo": ev.get("imo") or None,
            "name": ev.get("vessel_name") or "Unknown Vessel",
            "flag": ev.get("flag"),
            "vessel_type": ev.get("vessel_type"),
            "lat": round(float(ev["lat"]), 6),
            "lon": round(float(ev["lon"]), 6),
            "sog": None,
            "cog": None,
            "timestamp": ev.get("start"),
            "event_type": ev_type,
            "duration_hours": round(duration_h, 2),
            "distance_km": round(dist_km, 2),
            "time_diff_hours": round(time_diff_h, 2),
            "loiter_indicator": bool(loiter_flag),
            "heading_alignment": 0.5,
            "_features": [dist_km, min(duration_h, 48.0), time_diff_h, loiter_flag, 0.5],
        })

    if not records:
        return {
            "spill_origin": {"lat": spill_lat, "lon": spill_lon, "time": origin_dt.strftime("%Y-%m-%dT%H:%M:%SZ")},
            "model": "Behaviour Analysis",
            "candidate_count": 0,
            "candidates": [],
            "disclaimer": "Investigation indicators only — not proof of illegal activity.",
        }

    # Run unsupervised anomaly detection when we have enough points (>= 5); otherwise compute heuristic anomaly score
    X = np.array([r["_features"] for r in records], dtype=np.float64)
    if len(records) >= 5:
        iso = IsolationForest(n_estimators=100, contamination=0.2, random_state=42)
        iso.fit(X)
        raw_scores = -iso.score_samples(X)  # higher => more anomalous
        s_min, s_max = float(raw_scores.min()), float(raw_scores.max())
        norm_scores = (
            (raw_scores - s_min) / (s_max - s_min)
            if (s_max - s_min) > 1e-6
            else np.full(len(records), 0.5)
        )
        method = "Behaviour Analysis"
    else:
        norm_scores = np.array(
            [min(1.0, 0.4 * r["_features"][3] + 0.4 * max(0.0, 1.0 - r["_features"][0] / max(search_radius_km, 1.0)) + 0.2) for r in records],
            dtype=np.float64,
        )
        method = "Proximity & Pattern Check"

    # Build per-vessel Historical Behaviour Profiles (Enhancement #5)
    # Aggregates all observed speeds/events/positions per MMSI across live + GFW records
    # and compares each vessel against BOTH its own history and the regional fleet baseline.
    fleet_speeds = [r["_features"][1] for r in records if r.get("sog") is not None and r["_features"][1] >= 0]
    fleet_mean_sog = float(np.mean(fleet_speeds)) if fleet_speeds else None
    fleet_std_sog = float(np.std(fleet_speeds)) if len(fleet_speeds) >= 2 else None

    mmsi_history: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        mid = r.get("mmsi")
        if mid:
            mmsi_history.setdefault(str(mid), []).append(r)

    ranked: list[dict[str, Any]] = []
    for rec, anom in zip(records, norm_scores):
        prox = max(0.0, 1.0 - rec["distance_km"] / max(search_radius_km, 1.0))
        temp = math.exp(-rec["time_diff_hours"] / 24.0)
        traj = float(rec["heading_alignment"])
        anom_f = float(anom)

        combined = 100.0 * (0.35 * prox + 0.25 * temp + 0.15 * traj + 0.25 * anom_f)

        # Compute Historical Behaviour Profile deviation
        profile_notes: list[str] = []
        hist_events = mmsi_history.get(str(rec.get("mmsi") or ""), [])
        sog = rec.get("sog")
        sog_deviation_pct = None
        if sog is not None and fleet_mean_sog and fleet_mean_sog > 0.5:
            sog_deviation_pct = round(100.0 * (sog - fleet_mean_sog) / fleet_mean_sog, 1)
            if sog <= 2.0 and fleet_mean_sog >= 6.0:
                profile_notes.append(f"Speed {sog:.1f} kn is {abs(sog_deviation_pct):.0f}% below regional baseline ({fleet_mean_sog:.1f} kn)")
            elif fleet_std_sog and abs(sog - fleet_mean_sog) > 1.8 * max(fleet_std_sog, 1.0):
                profile_notes.append(f"Unusual speed {sog:.1f} kn vs fleet mean {fleet_mean_sog:.1f} kn")
        if len(hist_events) > 1:
            types = sorted({e.get("event_type") for e in hist_events if e.get("event_type")})
            profile_notes.append(f"{len(hist_events)} historical/live observations ({', '.join(types)})")
        if rec.get("source") == "global_fishing_watch" and rec.get("duration_hours", 0) >= 6:
            profile_notes.append(f"Extended {rec['event_type']} duration ({rec['duration_hours']:.1f} h)")

        reasons: list[str] = []
        if rec["distance_km"] <= 15:
            reasons.append(f"Very close to spill/origin ({rec['distance_km']:.1f} km)")
        elif rec["distance_km"] <= 50:
            reasons.append(f"Within {rec['distance_km']:.1f} km of spill/origin")
        if rec["time_diff_hours"] <= 6:
            reasons.append(f"Timestamp aligns closely (Δt = {rec['time_diff_hours']:.1f} h)")
        if rec["loiter_indicator"]:
            reasons.append(f"Loitering / low-speed / encounter indicator ({rec['event_type']})")
        if anom_f >= 0.65:
            reasons.append("Flagged as behavioural outlier by anomaly model")
        reasons.extend(profile_notes[:2])
        if not reasons:
            reasons.append("Included as regional maritime background candidate")

        clean = {k: v for k, v in rec.items() if k not in ("_features", "key")}
        clean["scores"] = {
            "proximity": round(prox * 100.0, 1),
            "temporal": round(temp * 100.0, 1),
            "trajectory": round(traj * 100.0, 1),
            "anomaly": round(anom_f * 100.0, 1),
            "combined": round(combined, 1),
        }
        clean["behaviour_profile"] = {
            "observation_count": len(hist_events) or 1,
            "fleet_baseline_sog_kn": round(fleet_mean_sog, 2) if fleet_mean_sog is not None else None,
            "speed_deviation_pct": sog_deviation_pct,
            "deviations": profile_notes,
        }
        clean["evidence_reasons"] = reasons
        ranked.append(clean)

    ranked.sort(key=lambda item: item["scores"]["combined"], reverse=True)
    for i, item in enumerate(ranked, 1):
        item["rank"] = i

    return {
        "spill_origin": {"lat": spill_lat, "lon": spill_lon, "time": origin_dt.strftime("%Y-%m-%dT%H:%M:%SZ")},
        "model": method,
        "fleet_baseline_sog_kn": round(fleet_mean_sog, 2) if fleet_mean_sog is not None else None,
        "candidate_count": len(ranked),
        "candidates": ranked[:50],
        "disclaimer": "Investigation indicators only — not proof of illegal activity.",
    }
