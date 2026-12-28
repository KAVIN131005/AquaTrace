"""Global sliding-window tiled U-Net SAR oil-spill segmentation engine.

Works on BOTH:
1. Live Sentinel-1 VV dB imagery fetched from Copernicus Data Space Process API
2. Manually uploaded SAR JPEG/PNG images

Outputs:
- Stitched full-resolution probability map (no shrinking large ocean polygons!)
- Confidence bands: High-Confidence (>= 0.75) vs Uncertain ([threshold, 0.75))
- Overlay image highlighting high-confidence (cyan/yellow) and uncertain (amber) contours
- Real-world GeoJSON polygons (area in km^2, perimeter in km, centroid lat/lon)
  when a geographic bounding box [west, south, east, north] is provided.
"""
from __future__ import annotations

import base64
import io
import math
from threading import Lock
from typing import Any, Callable, Optional

import cv2
import numpy as np
import torch
from PIL import Image
from torchvision import transforms

from .errors import RealtimeAPIError

TILE_W = 256
TILE_H = 192
HIGH_CONF_THRESHOLD = 0.75

_tile_transform = transforms.Compose([
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
])


def _pixel_to_lonlat(px: float, py: float, width: int, height: int, bbox: list[float]) -> tuple[float, float]:
    west, south, east, north = bbox
    lon = west + (px / max(width, 1)) * (east - west)
    lat = north - (py / max(height, 1)) * (north - south)
    return lon, lat


def _approx_polygon_metrics(ring_lonlat: list[list[float]]) -> tuple[float, float]:
    """Compute approximate geodesic area (km^2) and perimeter (km) using local equirectangular projection."""
    if len(ring_lonlat) < 4:
        return 0.0, 0.0
    mean_lat = sum(pt[1] for pt in ring_lonlat) / len(ring_lonlat)
    km_per_deg_lat = 111.32
    km_per_deg_lon = 111.32 * max(math.cos(math.radians(mean_lat)), 0.05)

    pts_km = [((lon - ring_lonlat[0][0]) * km_per_deg_lon, (lat - ring_lonlat[0][1]) * km_per_deg_lat) for lon, lat in ring_lonlat]
    area2 = 0.0
    perim = 0.0
    for i in range(len(pts_km) - 1):
        x1, y1 = pts_km[i]
        x2, y2 = pts_km[i + 1]
        area2 += x1 * y2 - x2 * y1
        perim += math.hypot(x2 - x1, y2 - y1)
    return abs(area2) / 2.0, perim


def _shape_descriptors(cnt: np.ndarray, px_w_m: float, px_h_m: float, area_km2: float, perim_km: float, mean_p: float) -> dict[str, Any]:
    """Compute real geometric shape descriptors and a remote-sensing slick classification hint."""
    compactness = (4.0 * math.pi * area_km2 / (perim_km * perim_km)) if perim_km > 1e-5 else 0.0
    compactness = max(0.0, min(1.0, compactness))
    rect = cv2.minAreaRect(cnt)
    rw, rh = rect[1]
    angle = float(rect[2])
    # Convert box dims to km using local pixel resolution
    d1 = max(rw * px_w_m, rh * px_h_m) / 1000.0
    d2 = max(min(rw * px_w_m, rh * px_h_m) / 1000.0, 0.001)
    elongation = d1 / d2

    if rh > rw:
        bearing = (angle + 90.0) % 180.0
    else:
        bearing = angle % 180.0

    # Honest remote-sensing morphology hint (not proof of oil!)
    if mean_p < HIGH_CONF_THRESHOLD:
        shape_class = "Uncertain / Verify Look-alike"
    elif elongation >= 5.0:
        shape_class = "Linear Filament (Possible Bilge Wake)"
    elif elongation >= 2.2:
        shape_class = "Elongated Slick Plume"
    elif compactness >= 0.45:
        shape_class = "Compact Patch (Check Biogenic Film)"
    else:
        shape_class = "Irregular Spreading Slick"

    return {
        "elongation_ratio": round(elongation, 2),
        "compactness": round(compactness, 3),
        "major_axis_km": round(d1, 3),
        "minor_axis_km": round(d2, 3),
        "orientation_deg": round(bearing, 1),
        "shape_class": shape_class,
    }


def _sliding_starts(length: int, tile: int, stride: int) -> list[int]:
    if length <= tile:
        return [0]
    starts = list(range(0, length - tile, stride))
    if not starts or starts[-1] != length - tile:
        starts.append(length - tile)
    return starts


def run_tiled_unet(
    image_bytes: bytes,
    load_model_fn: Callable[[], torch.nn.Module],
    device: torch.device,
    inference_lock: Lock,
    threshold: float = 0.5,
    bbox: Optional[list[float]] = None,
    overlap: float = 0.25,
    min_contour_pixels: int = 36,
) -> dict[str, Any]:
    """Run tiled U-Net inference on arbitrary-resolution SAR imagery."""
    try:
        with Image.open(io.BytesIO(image_bytes)) as opened:
            image = opened.convert("RGB")
    except Exception as exc:
        raise RealtimeAPIError(
            service="unet_model",
            stage="decode_image",
            status_code=422,
            message=f"Could not decode SAR image bytes for U-Net inference: {exc}",
        ) from exc

    orig_w, orig_h = image.size
    if orig_w < 32 or orig_h < 32:
        raise RealtimeAPIError(
            service="unet_model",
            stage="validate_image",
            status_code=422,
            message=f"Image is too small ({orig_w}x{orig_h}). Minimum 32x32 pixels required.",
        )

    try:
        detector = load_model_fn()
    except Exception as exc:
        raise RealtimeAPIError(
            service="unet_model",
            stage="load_model",
            status_code=503,
            message=f"Failed to load U-Net model checkpoint: {exc}",
        ) from exc

    # Pad small images up to tile size if needed
    pad_w = max(0, TILE_W - orig_w)
    pad_h = max(0, TILE_H - orig_h)
    if pad_w or pad_h:
        canvas = Image.new("RGB", (orig_w + pad_w, orig_h + pad_h), (0, 0, 0))
        canvas.paste(image, (0, 0))
        work_img = canvas
    else:
        work_img = image

    work_w, work_h = work_img.size
    stride_x = max(64, int(TILE_W * (1.0 - overlap)))
    stride_y = max(48, int(TILE_H * (1.0 - overlap)))
    xs = _sliding_starts(work_w, TILE_W, stride_x)
    ys = _sliding_starts(work_h, TILE_H, stride_y)

    prob_sum = np.zeros((work_h, work_w), dtype=np.float32)
    weight_sum = np.zeros((work_h, work_w), dtype=np.float32)

    # Smooth cosine-ish window to reduce seam artifacts between tiles
    wy = np.hanning(TILE_H).astype(np.float32)
    wx = np.hanning(TILE_W).astype(np.float32)
    tile_weight = np.outer(np.maximum(wy, 0.15), np.maximum(wx, 0.15))

    coords = [(x, y) for y in ys for x in xs]
    batch_size = 8

    try:
        with inference_lock, torch.inference_mode():
            for i in range(0, len(coords), batch_size):
                batch_coords = coords[i : i + batch_size]
                tensors = []
                for x, y in batch_coords:
                    crop = work_img.crop((x, y, x + TILE_W, y + TILE_H))
                    tensors.append(_tile_transform(crop))
                batch_tensor = torch.stack(tensors, dim=0).to(device)
                logits = detector(batch_tensor)
                probs = torch.sigmoid(logits)[:, 0].cpu().numpy()
                for (x, y), prob in zip(batch_coords, probs):
                    prob_sum[y : y + TILE_H, x : x + TILE_W] += prob * tile_weight
                    weight_sum[y : y + TILE_H, x : x + TILE_W] += tile_weight
    except Exception as exc:
        raise RealtimeAPIError(
            service="unet_model",
            stage="tiled_inference",
            status_code=500,
            message=f"U-Net tiled inference failed across {len(coords)} tiles: {exc}",
        ) from exc

    full_prob = (prob_sum / np.maximum(weight_sum, 1e-6))[:orig_h, :orig_w]

    # Mask valid SAR pixels (avoid black no-data borders produced outside drawn polygons)
    img_np = np.asarray(image)
    gray_np = img_np.mean(axis=2)
    valid_mask = gray_np > 1.0

    positive_mask = (full_prob >= float(threshold)) & valid_mask
    high_conf_mask = (full_prob >= HIGH_CONF_THRESHOLD) & valid_mask
    uncertain_mask = positive_mask & (~high_conf_mask)

    # Morphological opening to drop tiny speckle noise
    kernel = np.ones((3, 3), np.uint8)
    clean_mask = cv2.morphologyEx(positive_mask.astype(np.uint8), cv2.MORPH_OPEN, kernel)

    contours, _ = cv2.findContours(clean_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    valid_contours = [c for c in contours if cv2.contourArea(c) >= min_contour_pixels]

    features: list[dict[str, Any]] = []
    total_area_km2 = 0.0
    total_perim_km = 0.0
    high_conf_area_km2 = 0.0
    uncertain_area_km2 = 0.0

    px_w_m = 0.0
    px_h_m = 0.0
    if bbox and len(bbox) == 4:
        west, south, east, north = [float(x) for x in bbox]
        mean_lat = (south + north) / 2.0
        width_km = abs(east - west) * 111.32 * max(math.cos(math.radians(mean_lat)), 0.05)
        height_km = abs(north - south) * 111.32
        px_w_m = (width_km * 1000.0) / max(orig_w, 1)
        px_h_m = (height_km * 1000.0) / max(orig_h, 1)
        total_box_km2 = width_km * height_km
        px_area_km2 = total_box_km2 / max(orig_w * orig_h, 1)
        high_conf_area_km2 = round(float(high_conf_mask.sum()) * px_area_km2, 4)
        uncertain_area_km2 = round(float(uncertain_mask.sum()) * px_area_km2, 4)

    for idx, cnt in enumerate(valid_contours):
        # Simplify polygon slightly so GeoJSON stays crisp & lightweight
        epsilon = max(1.2, 0.005 * cv2.arcLength(cnt, True))
        approx = cv2.approxPolyDP(cnt, epsilon, True)
        if len(approx) < 3:
            continue

        cnt_mask = np.zeros((orig_h, orig_w), dtype=np.uint8)
        cv2.drawContours(cnt_mask, [cnt], -1, 1, -1)
        cnt_probs = full_prob[cnt_mask == 1]
        mean_p = float(cnt_probs.mean()) if cnt_probs.size else 0.0
        max_p = float(cnt_probs.max()) if cnt_probs.size else 0.0
        conf_label = "high" if mean_p >= HIGH_CONF_THRESHOLD else "uncertain"

        m = cv2.moments(cnt)
        cx = (m["m10"] / m["m00"]) if m["m00"] else float(approx[0][0][0])
        cy = (m["m01"] / m["m00"]) if m["m00"] else float(approx[0][0][1])

        if bbox and len(bbox) == 4:
            ring = [
                [round(lon, 6), round(lat, 6)]
                for lon, lat in (
                    _pixel_to_lonlat(float(pt[0][0]), float(pt[0][1]), orig_w, orig_h, bbox)
                    for pt in approx
                )
            ]
            ring.append(ring[0])
            area_km2, perim_km = _approx_polygon_metrics(ring)
            c_lon, c_lat = _pixel_to_lonlat(cx, cy, orig_w, orig_h, bbox)
            shape = _shape_descriptors(cnt, px_w_m, px_h_m, area_km2, perim_km, mean_p)
            total_area_km2 += area_km2
            total_perim_km += perim_km
            features.append({
                "type": "Feature",
                "properties": {
                    "slick_id": f"SLK-{idx + 1:03d}",
                    "confidence_label": conf_label,
                    "mean_probability": round(mean_p, 4),
                    "max_probability": round(max_p, 4),
                    "area_km2": round(area_km2, 4),
                    "perimeter_km": round(perim_km, 4),
                    "centroid_lat": round(c_lat, 6),
                    "centroid_lon": round(c_lon, 6),
                    "pixel_area": int(cv2.contourArea(cnt)),
                    "review_status": "pending",
                    **shape,
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [ring],
                },
            })

    # Render overlay visualization: translucent amber for uncertain, bright yellow/red for high-confidence
    overlay = img_np.copy().astype(np.float32)
    # Tint uncertain pixels warm amber
    overlay[uncertain_mask] = overlay[uncertain_mask] * 0.55 + np.array([255, 165, 0], dtype=np.float32) * 0.45
    # Tint high-confidence pixels bright yellow-gold
    overlay[high_conf_mask] = overlay[high_conf_mask] * 0.45 + np.array([255, 224, 30], dtype=np.float32) * 0.55
    overlay_u8 = np.clip(overlay, 0, 255).astype(np.uint8)
    # Draw crisp outlines
    cv2.drawContours(overlay_u8, valid_contours, -1, (255, 240, 0), 2)

    # Also build a transparent RGBA mask PNG so MapLibre can drape detections directly onto the map!
    rgba_mask = np.zeros((orig_h, orig_w, 4), dtype=np.uint8)
    rgba_mask[uncertain_mask] = [245, 158, 11, 150]      # amber
    rgba_mask[high_conf_mask] = [250, 204, 21, 210]      # yellow
    border_img = np.zeros((orig_h, orig_w), dtype=np.uint8)
    cv2.drawContours(border_img, valid_contours, -1, 255, 2)
    rgba_mask[border_img > 0] = [255, 59, 48, 255]       # crisp red border

    orig_buf = io.BytesIO()
    image.save(orig_buf, format="PNG")
    ov_buf = io.BytesIO()
    Image.fromarray(overlay_u8).save(ov_buf, format="PNG")
    mask_buf = io.BytesIO()
    Image.fromarray(rgba_mask, mode="RGBA").save(mask_buf, format="PNG")

    centroid = None
    if features:
        largest = max(features, key=lambda f: f["properties"]["area_km2"])
        centroid = {
            "lat": largest["properties"]["centroid_lat"],
            "lon": largest["properties"]["centroid_lon"],
        }
    elif bbox and len(bbox) == 4:
        centroid = {
            "lat": round((bbox[1] + bbox[3]) / 2.0, 6),
            "lon": round((bbox[0] + bbox[2]) / 2.0, 6),
        }

    return {
        "image_size": {"width": orig_w, "height": orig_h},
        "tiles_processed": len(coords),
        "tile_size": [TILE_W, TILE_H],
        "threshold": float(threshold),
        "high_conf_threshold": HIGH_CONF_THRESHOLD,
        "spill_detected": bool(len(valid_contours) > 0),
        "slick_count": len(valid_contours),
        "positive_pixels": int(clean_mask.sum()),
        "high_conf_pixels": int(high_conf_mask.sum()),
        "uncertain_pixels": int(uncertain_mask.sum()),
        "uncertainty_pct": round(100.0 * float(uncertain_mask.sum()) / max(int(high_conf_mask.sum() + uncertain_mask.sum()), 1), 1) if (high_conf_mask.any() or uncertain_mask.any()) else 0.0,
        "valid_pixels": int(valid_mask.sum()),
        "positive_fraction": round(float(clean_mask.sum()) / max(int(valid_mask.sum()), 1), 6),
        "mean_positive_probability": round(float(full_prob[clean_mask == 1].mean()), 4) if clean_mask.any() else 0.0,
        "max_probability": round(float(full_prob[valid_mask].max()), 4) if valid_mask.any() else 0.0,
        "area_km2": round(total_area_km2, 4) if bbox else None,
        "high_conf_area_km2": high_conf_area_km2 if bbox else None,
        "uncertain_area_km2": uncertain_area_km2 if bbox else None,
        "perimeter_km": round(total_perim_km, 4) if bbox else None,
        "centroid": centroid,
        "geojson": {"type": "FeatureCollection", "features": features},
        "original_img_base64": "data:image/png;base64," + base64.b64encode(orig_buf.getvalue()).decode("ascii"),
        "overlay_img_base64": "data:image/png;base64," + base64.b64encode(ov_buf.getvalue()).decode("ascii"),
        "mask_rgba_base64": "data:image/png;base64," + base64.b64encode(mask_buf.getvalue()).decode("ascii"),
    }
