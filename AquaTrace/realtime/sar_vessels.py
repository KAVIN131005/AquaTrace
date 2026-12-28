"""Physics-grounded SAR bright-target ship detection & AIS cross-verification.

Implements a 2D Cell-Averaging CFAR-style adaptive local contrast detector on
Sentinel-1 VV SAR imagery (no mock data, no hardcoded vessels). Each detected
bright radar reflection is geolocated to (lat, lon) using the exact scene bbox
and cross-matched against reported AIS / Global Fishing Watch vessel positions.

Remote-sensing caveat: An unmatched bright target does NOT prove illegal
activity. Timing offsets between satellite pass and AIS reports, sea clutter,
offshore platforms, buoys, resolution limits, and AIS coverage gaps must always
be considered by investigators.
"""
from __future__ import annotations

import base64
import io
import math
from typing import Any, Optional

import cv2
import numpy as np
from PIL import Image

from .errors import RealtimeAPIError


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _pixel_to_lonlat(px: float, py: float, width: int, height: int, bbox: list[float]) -> tuple[float, float]:
    west, south, east, north = [float(x) for x in bbox]
    lon = west + (px / max(width, 1)) * (east - west)
    lat = north - (py / max(height, 1)) * (north - south)
    return lon, lat


def detect_sar_vessels_and_crossmatch(
    image_bytes: bytes,
    bbox: list[float],
    ais_vessels: Optional[list[dict[str, Any]]] = None,
    match_radius_km: float = 5.0,
    z_threshold: float = 4.2,
    max_targets: int = 80,
) -> dict[str, Any]:
    """Detect bright radar vessel-like targets in SAR imagery and cross-match with AIS."""
    if not bbox or len(bbox) != 4:
        raise RealtimeAPIError(
            service="sar_vessel_detector",
            stage="input_validation",
            status_code=422,
            message="A valid geographic bbox [west, south, east, north] is required to cross-match SAR targets with AIS.",
        )

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            gray = np.asarray(img.convert("L"), dtype=np.float32)
    except Exception as exc:
        raise RealtimeAPIError(
            service="sar_vessel_detector",
            stage="decode_image",
            status_code=422,
            message=f"Could not decode SAR image bytes: {exc}",
        ) from exc

    h, w = gray.shape
    if h < 48 or w < 48:
        raise RealtimeAPIError(
            service="sar_vessel_detector",
            stage="validate_image",
            status_code=422,
            message=f"SAR image too small ({w}x{h}) for CFAR vessel detection.",
        )

    valid_mask = gray > 2.0
    if valid_mask.sum() < 1000:
        return {
            "available": False,
            "notice": "No satellite radar image was available over this area and date range (possibly outside Sentinel-1 coverage). Try a wider date range or move the box over a coastal/ocean region.",
            "method": "Adaptive Radar Target Detector",
            "total_targets": 0,
            "matched_count": 0,
            "unmatched_count": 0,
            "targets": [],
            "geojson": {"type": "FeatureCollection", "features": []},
            "overlay_img_base64": None,
            "caveat": "No radar data was available to inspect.",
        }

    # Pixel ground resolution (meters/pixel)
    west, south, east, north = [float(x) for x in bbox]
    mean_lat = (south + north) / 2.0
    width_m = abs(east - west) * 111_320.0 * max(math.cos(math.radians(mean_lat)), 0.05)
    height_m = abs(north - south) * 111_320.0
    px_w_m = width_m / max(w, 1)
    px_h_m = height_m / max(h, 1)
    px_area_m2 = px_w_m * px_h_m

    # Approximate Cell-Averaging CFAR via box filters: local background mean & std
    win = max(21, min(65, (min(h, w) // 14) | 1))
    bg_mean = cv2.boxFilter(gray, cv2.CV_32F, (win, win), borderType=cv2.BORDER_REFLECT)
    bg_sq = cv2.boxFilter(gray * gray, cv2.CV_32F, (win, win), borderType=cv2.BORDER_REFLECT)
    bg_var = np.maximum(bg_sq - bg_mean * bg_mean, 1.0)
    bg_std = np.sqrt(bg_var)

    # Bright radar targets stand sharply above surrounding ocean clutter
    global_p92 = float(np.percentile(gray[valid_mask], 92))
    z_score = (gray - bg_mean) / np.maximum(bg_std, 6.0)
    cand_mask = (z_score >= z_threshold) & (gray >= max(global_p92, 165.0)) & valid_mask

    # Clean isolated 1-pixel hot noise? Keep small bright ship dots (>=2 px) up to reasonable ship blob
    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(
        cand_mask.astype(np.uint8), connectivity=8
    )

    # Guard against huge coastline/land bright regions
    max_blob_px = max(60, int(0.0025 * h * w))
    raw_targets: list[dict[str, Any]] = []
    for lbl in range(1, num_labels):
        area_px = int(stats[lbl, cv2.CC_STAT_AREA])
        if area_px < 2 or area_px > max_blob_px:
            continue
        bw = int(stats[lbl, cv2.CC_STAT_WIDTH])
        bh = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        # Reject extremely thin image-border scanlines
        cx, cy = float(centroids[lbl][0]), float(centroids[lbl][1])
        if cx < 4 or cy < 4 or cx > w - 5 or cy > h - 5:
            continue
        # Reject blobs bordering no-data black edges
        x0 = max(0, int(stats[lbl, cv2.CC_STAT_LEFT]) - 3)
        y0 = max(0, int(stats[lbl, cv2.CC_STAT_TOP]) - 3)
        x1 = min(w, x0 + bw + 6)
        y1 = min(h, y0 + bh + 6)
        if float(valid_mask[y0:y1, x0:x1].mean()) < 0.85:
            continue

        peak_z = float(z_score[labels == lbl].max())
        peak_val = float(gray[labels == lbl].max())
        lon, lat = _pixel_to_lonlat(cx, cy, w, h, bbox)
        est_len_m = round(math.hypot(bw * px_w_m, bh * px_h_m), 1)
        raw_targets.append({
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "px_x": round(cx, 1),
            "px_y": round(cy, 1),
            "area_px": area_px,
            "est_length_m": est_len_m,
            "est_area_m2": round(area_px * px_area_m2, 1),
            "peak_backscatter": round(peak_val, 1),
            "cfar_z_score": round(peak_z, 2),
        })

    # Keep strongest radar detections first
    raw_targets.sort(key=lambda t: t["cfar_z_score"], reverse=True)
    raw_targets = raw_targets[:max_targets]

    # Cross-match against AIS / GFW vessels
    known_ais = [v for v in (ais_vessels or []) if v.get("lat") is not None and v.get("lon") is not None]
    used_ais: set[int] = set()
    targets: list[dict[str, Any]] = []
    matched_count = 0
    unmatched_count = 0

    for idx, t in enumerate(raw_targets, 1):
        best_idx = None
        best_dist = float("inf")
        for a_idx, v in enumerate(known_ais):
            if a_idx in used_ais:
                continue
            d = _haversine_km(t["lat"], t["lon"], float(v["lat"]), float(v["lon"]))
            if d < best_dist:
                best_dist = d
                best_idx = a_idx

        if best_idx is not None and best_dist <= match_radius_km:
            used_ais.add(best_idx)
            v = known_ais[best_idx]
            matched_count += 1
            status = "matched_ais"
            match_info = {
                "mmsi": v.get("mmsi"),
                "name": v.get("name") or "Unknown Vessel",
                "source": v.get("source"),
                "distance_km": round(best_dist, 2),
            }
        else:
            unmatched_count += 1
            status = "unmatched_dark_candidate"
            match_info = (
                {"nearest_ais_km": round(best_dist, 2)}
                if best_idx is not None and math.isfinite(best_dist)
                else None
            )

        targets.append({
            "target_id": f"SAR-V{idx:03d}",
            "status": status,
            **t,
            "ais_match": match_info,
        })

    # Render annotated target overlay (cyan circle = matched AIS, crimson diamond = unmatched)
    rgb = cv2.cvtColor(np.clip(gray, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2RGB)
    for t in targets:
        px, py = int(round(t["px_x"])), int(round(t["px_y"]))
        if t["status"] == "matched_ais":
            cv2.circle(rgb, (px, py), 10, (34, 211, 238), 2)
        else:
            pts = np.array([[px, py - 11], [px + 11, py], [px, py + 11], [px - 11, py]], np.int32)
            cv2.polylines(rgb, [pts], True, (244, 63, 94), 2)

    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    overlay_b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    features = [
        {
            "type": "Feature",
            "properties": {
                "target_id": t["target_id"],
                "status": t["status"],
                "cfar_z_score": t["cfar_z_score"],
                "est_length_m": t["est_length_m"],
                "ais_name": (t.get("ais_match") or {}).get("name"),
                "mmsi": (t.get("ais_match") or {}).get("mmsi"),
                "distance_km": (t.get("ais_match") or {}).get("distance_km"),
            },
            "geometry": {"type": "Point", "coordinates": [t["lon"], t["lat"]]},
        }
        for t in targets
    ]

    return {
        "method": "2D-CFAR Adaptive Backscatter Detector",
        "z_threshold": z_threshold,
        "match_radius_km": match_radius_km,
        "pixel_resolution_m": {"x": round(px_w_m, 1), "y": round(px_h_m, 1)},
        "ais_vessels_checked": len(known_ais),
        "total_targets": len(targets),
        "matched_count": matched_count,
        "unmatched_count": unmatched_count,
        "targets": targets,
        "geojson": {"type": "FeatureCollection", "features": features},
        "overlay_img_base64": overlay_b64,
        "caveat": (
            "Unmatched bright SAR reflections may be vessels with AIS disabled or out of range, "
            "timing offsets between radar pass and AIS reports, offshore platforms, or sea clutter. "
            "Not proof of illegal activity."
        ),
    }
