"""Copernicus Marine Service (CMEMS) live ocean current client.

Uses `copernicusmarine.open_dataset` against dataset:
  cmems_mod_glo_phy_anfc_0.083deg_PT1H-m (variables: uo, vo)
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import numpy as np

from .config import get_config
from .errors import RealtimeAPIError


def fetch_ocean_currents(
    lat: float,
    lon: float,
    target_date: Optional[str] = None,
    hours_before: int = 24,
    hours_after: int = 48,
    radius_deg: float = 0.25,
) -> dict[str, Any]:
    """Fetch hourly surface ocean currents (uo, vo in m/s) from Copernicus Marine."""
    cfg = get_config()
    if not cfg.cmems_username or not cfg.cmems_password:
        raise RealtimeAPIError(
            service="copernicus_marine",
            stage="auth",
            status_code=503,
            message=(
                "Copernicus Marine credentials missing. Set "
                "COPERNICUSMARINE_SERVICE_USERNAME and COPERNICUSMARINE_SERVICE_PASSWORD in .env."
            ),
        )

    now = datetime.now(timezone.utc)
    if target_date:
        try:
            s = target_date.strip()
            target_dt = (
                datetime.fromisoformat(s.replace("Z", "+00:00"))
                if "T" in s
                else datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            )
        except ValueError as exc:
            raise RealtimeAPIError(
                service="copernicus_marine",
                stage="input_validation",
                status_code=422,
                message=f"Invalid target_date '{target_date}': {exc}",
            ) from exc
    else:
        target_dt = now

    start_dt = target_dt - timedelta(hours=hours_before)
    end_dt = target_dt + timedelta(hours=hours_after)

    try:
        import copernicusmarine
    except ImportError as exc:
        raise RealtimeAPIError(
            service="copernicus_marine",
            stage="dependency",
            status_code=503,
            message=f"Python package 'copernicusmarine' is not installed: {exc}",
        ) from exc

    min_lon = max(-180.0, float(lon) - radius_deg)
    max_lon = min(180.0, float(lon) + radius_deg)
    min_lat = max(-89.0, float(lat) - radius_deg)
    max_lat = min(89.0, float(lat) + radius_deg)

    try:
        ds = copernicusmarine.open_dataset(
            dataset_id=cfg.cmems_current_dataset,
            username=cfg.cmems_username,
            password=cfg.cmems_password,
            variables=["uo", "vo"],
            minimum_longitude=min_lon,
            maximum_longitude=max_lon,
            minimum_latitude=min_lat,
            maximum_latitude=max_lat,
            start_datetime=start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
            end_datetime=end_dt.strftime("%Y-%m-%dT%H:%M:%S"),
            minimum_depth=0.4,
            maximum_depth=1.5,
        )
    except Exception as exc:
        raise RealtimeAPIError(
            service="copernicus_marine",
            stage="open_dataset",
            status_code=502,
            message=f"Copernicus Marine open_dataset failed for {cfg.cmems_current_dataset}: {exc}",
        ) from exc

    try:
        if "depth" in ds.dims:
            ds_surface = ds.isel(depth=0)
        else:
            ds_surface = ds

        # Select nearest ocean cell or spatial mean across the small box.
        uo = ds_surface["uo"].mean(dim=["latitude", "longitude"], skipna=True).load()
        vo = ds_surface["vo"].mean(dim=["latitude", "longitude"], skipna=True).load()
        times = ds_surface["time"].values

        series: list[dict[str, Any]] = []
        for idx in range(len(times)):
            u_val = float(uo.values[idx])
            v_val = float(vo.values[idx])
            if np.isnan(u_val) or np.isnan(v_val):
                continue
            spd = math.hypot(u_val, v_val)
            direction = (math.degrees(math.atan2(u_val, v_val)) + 360.0) % 360.0
            ts = str(np.datetime_as_string(times[idx], unit="s"))
            if not ts.endswith("Z"):
                ts += "Z"
            series.append({
                "time": ts,
                "current_u_ms": round(u_val, 4),
                "current_v_ms": round(v_val, 4),
                "current_speed_ms": round(spd, 4),
                "current_direction_deg": round(direction, 1),
            })
        ds.close()
    except Exception as exc:
        try:
            ds.close()
        except Exception:
            pass
        raise RealtimeAPIError(
            service="copernicus_marine",
            stage="parse_currents",
            status_code=502,
            message=f"Failed parsing Copernicus Marine current velocities (uo/vo): {exc}",
        ) from exc

    if not series:
        raise RealtimeAPIError(
            service="copernicus_marine",
            stage="parse_currents",
            status_code=404,
            message=(
                f"No valid ocean current values returned by {cfg.cmems_current_dataset} "
                f"at ({lat:.3f}, {lon:.3f}) for {start_dt:%Y-%m-%d} to {end_dt:%Y-%m-%d} "
                "(coordinates may fall on land or outside dataset time coverage)."
            ),
        )

    return {
        "source": "copernicus_marine",
        "dataset_id": cfg.cmems_current_dataset,
        "lat": lat,
        "lon": lon,
        "bbox": [min_lon, min_lat, max_lon, max_lat],
        "hourly_count": len(series),
        "hourly": series,
    }
