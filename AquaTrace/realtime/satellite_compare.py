"""Multi-Epoch Sentinel-1 SAR comparison & automated two-date pixel-diff overlay.

Implements PDF Enhancement #1 (Multi-Satellite / Multi-Observation Image Comparison):
- Fetches two REAL Sentinel-1 SAR scenes over the same AOI bounding box
- Runs tiled U-Net segmentation on BOTH observations
- Aligns both masks to a common grid and computes:
  * Persistent slick region (yellow — present on both Date A and Date B)
  * New / expanded slick region (crimson — present on Date B only)
  * Cleared / drifted-away region (cyan — present on Date A only)
  * Geodesic area delta (km^2), % change, and persistence IoU
"""
from __future__ import annotations

import base64
import io
from threading import Lock
from typing import Any, Callable

import cv2
import numpy as np
import torch
from PIL import Image

from .errors import RealtimeAPIError
from .sentinel_hub import fetch_imagery
from .unet_tiler import run_tiled_unet


def _decode_mask_alpha(mask_rgba_data_url: str, target_hw: tuple[int, int]) -> np.ndarray:
    """Decode RGBA mask data URL into binary boolean mask resized to (H, W)."""
    payload = mask_rgba_data_url.split(",", 1)[1] if "," in mask_rgba_data_url else mask_rgba_data_url
    with Image.open(io.BytesIO(base64.b64decode(payload))) as img:
        rgba = np.asarray(img.convert("RGBA"))
    alpha = rgba[:, :, 3]
    th, tw = target_hw
    if alpha.shape[:2] != (th, tw):
        alpha = cv2.resize(alpha, (tw, th), interpolation=cv2.INTER_NEAREST)
    return alpha > 20


def _decode_rgb(data_url: str, target_hw: tuple[int, int]) -> np.ndarray:
    payload = data_url.split(",", 1)[1] if "," in data_url else data_url
    with Image.open(io.BytesIO(base64.b64decode(payload))) as img:
        rgb = np.asarray(img.convert("RGB"))
    th, tw = target_hw
    if rgb.shape[:2] != (th, tw):
        rgb = cv2.resize(rgb, (tw, th), interpolation=cv2.INTER_LINEAR)
    return rgb


def compare_two_epochs(
    bbox: list[float],
    datetime_a: str,
    datetime_b: str,
    load_model_fn: Callable[[], torch.nn.Module],
    device: torch.device,
    inference_lock: Lock,
    threshold: float = 0.65,
    mode: str = "vv_db",
    max_dim: int = 768,
) -> dict[str, Any]:
    """Compare two real Sentinel-1 SAR scenes over the same AOI and compute pixel diff."""
    if not bbox or len(bbox) != 4:
        raise RealtimeAPIError("satellite_compare", "input", "bbox must be [west, south, east, north].", 422)
    if not datetime_a or not datetime_b:
        raise RealtimeAPIError("satellite_compare", "input", "Select two distinct observation timestamps.", 422)

    sat_a = fetch_imagery(
        bbox=bbox,
        acquired_datetime=datetime_a,
        collection="sentinel-1-grd",
        mode=mode,
        max_dim=max_dim,
    )
    sat_b = fetch_imagery(
        bbox=bbox,
        acquired_datetime=datetime_b,
        collection="sentinel-1-grd",
        mode=mode,
        max_dim=max_dim,
    )

    det_a = run_tiled_unet(
        image_bytes=sat_a["image_bytes"],
        load_model_fn=load_model_fn,
        device=device,
        inference_lock=inference_lock,
        threshold=threshold,
        bbox=sat_a["bbox"],
    )
    det_b = run_tiled_unet(
        image_bytes=sat_b["image_bytes"],
        load_model_fn=load_model_fn,
        device=device,
        inference_lock=inference_lock,
        threshold=threshold,
        bbox=sat_b["bbox"],
    )

    h = det_b["image_size"]["height"]
    w = det_b["image_size"]["width"]
    mask_a = _decode_mask_alpha(det_a["mask_rgba_base64"], (h, w))
    mask_b = _decode_mask_alpha(det_b["mask_rgba_base64"], (h, w))
    base_b = _decode_rgb(det_b["original_img_base64"], (h, w)).astype(np.float32)

    persistent = mask_a & mask_b
    new_only = mask_b & (~mask_a)
    cleared_only = mask_a & (~mask_b)
    union = mask_a | mask_b

    persist_px = int(persistent.sum())
    new_px = int(new_only.sum())
    cleared_px = int(cleared_only.sum())
    union_px = int(union.sum())
    persistence_iou = round(persist_px / union_px, 4) if union_px else 0.0

    # Render colour-coded change-detection diff overlay on top of Scene B SAR
    diff_vis = base_b.copy()
    diff_vis[persistent] = diff_vis[persistent] * 0.35 + np.array([250, 204, 21], dtype=np.float32) * 0.65   # Yellow: persistent
    diff_vis[new_only] = diff_vis[new_only] * 0.30 + np.array([244, 63, 94], dtype=np.float32) * 0.70       # Crimson: new on B
    diff_vis[cleared_only] = diff_vis[cleared_only] * 0.35 + np.array([34, 211, 238], dtype=np.float32) * 0.65  # Cyan: cleared since A

    buf = io.BytesIO()
    Image.fromarray(np.clip(diff_vis, 0, 255).astype(np.uint8)).save(buf, format="PNG")
    diff_b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    area_a = float(det_a.get("area_km2") or 0.0)
    area_b = float(det_b.get("area_km2") or 0.0)
    area_delta = round(area_b - area_a, 3)
    pct_change = round(((area_b - area_a) / area_a) * 100.0, 1) if area_a > 0.001 else None

    if union_px == 0:
        summary = "No slick pixels detected in either observation."
    elif persist_px > max(new_px, cleared_px) * 0.5:
        summary = "Persistent slick signature corroborated across both Sentinel-1 dates."
    elif new_px > cleared_px:
        summary = "New or expanding dark-slick signature appeared in the later observation."
    else:
        summary = "Earlier slick appears reduced, drifted, or dispersed in the later observation."

    return {
        "bbox": sat_b["bbox"],
        "threshold": threshold,
        "scene_a": {
            "datetime": datetime_a,
            "area_km2": det_a.get("area_km2"),
            "slick_count": det_a.get("slick_count"),
            "mean_probability": det_a.get("mean_positive_probability"),
            "original_img_base64": det_a["original_img_base64"],
            "overlay_img_base64": det_a["overlay_img_base64"],
        },
        "scene_b": {
            "datetime": datetime_b,
            "area_km2": det_b.get("area_km2"),
            "slick_count": det_b.get("slick_count"),
            "mean_probability": det_b.get("mean_positive_probability"),
            "original_img_base64": det_b["original_img_base64"],
            "overlay_img_base64": det_b["overlay_img_base64"],
        },
        "change_metrics": {
            "persistent_pixels": persist_px,
            "new_pixels": new_px,
            "cleared_pixels": cleared_px,
            "persistence_iou": persistence_iou,
            "area_delta_km2": area_delta,
            "area_change_pct": pct_change,
            "summary": summary,
        },
        "diff_overlay_base64": diff_b64,
        "legend": {
            "yellow": "Persistent (Both Dates)",
            "crimson": "New / Expanded (Date B)",
            "cyan": "Cleared / Shifted (Date A Only)",
        },
    }
