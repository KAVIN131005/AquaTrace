"""Open-Meteo Weather & Marine API client (no API key required).

Provides:
- Current and hourly wind speed/direction (10m) in m/s
- Historical weather via Open-Meteo Archive API for past observation dates
- Wave height, direction, period & surface currents via Open-Meteo Marine API
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from .config import get_config
from .errors import RealtimeAPIError, extract_http_detail


def _wind_to_uv(speed_ms: float, from_deg: float) -> tuple[float, float]:
    """Convert meteorological wind speed (m/s) + direction-from (deg) to toward (u, v)."""
    toward_rad = math.radians((from_deg + 180.0) % 360.0)
    u_east = speed_ms * math.sin(toward_rad)
    v_north = speed_ms * math.cos(toward_rad)
    return round(u_east, 4), round(v_north, 4)


def _current_to_uv(speed_ms: float, toward_deg: float) -> tuple[float, float]:
    """Convert oceanographic current speed (m/s) + direction-toward (deg) to (u, v)."""
    rad = math.radians(toward_deg % 360.0)
    return round(speed_ms * math.sin(rad), 4), round(speed_ms * math.cos(rad), 4)


def _parse_date(date_str: Optional[str]) -> Optional[datetime]:
    if not date_str:
        return None
    s = date_str.strip()
    try:
        if "T" in s:
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        return datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def fetch_weather_wind(
    lat: float,
    lon: float,
    target_date: Optional[str] = None,
    hours_before: int = 24,
    hours_after: int = 48,
) -> dict[str, Any]:
    """Fetch wind, temperature, pressure & precipitation from Open-Meteo."""
    cfg = get_config()
    now = datetime.now(timezone.utc)
    target_dt = _parse_date(target_date) or now
    is_archive = (now - target_dt).days > 5

    start_dt = target_dt - timedelta(hours=hours_before)
    end_dt = target_dt + timedelta(hours=hours_after)
    if is_archive:
        url = cfg.open_meteo_archive_url
        max_end = now - timedelta(days=2)
        if end_dt > max_end:
            end_dt = max_end
    else:
        url = cfg.open_meteo_forecast_url

    params: dict[str, Any] = {
        "latitude": round(float(lat), 5),
        "longitude": round(float(lon), 5),
        "hourly": "wind_speed_10m,wind_direction_10m,temperature_2m,surface_pressure,precipitation",
        "wind_speed_unit": "ms",
        "timezone": "UTC",
        "start_date": start_dt.strftime("%Y-%m-%d"),
        "end_date": end_dt.strftime("%Y-%m-%d"),
    }
    if not is_archive:
        params["current"] = "wind_speed_10m,wind_direction_10m,temperature_2m,surface_pressure"

    try:
        response = httpx.get(url, params=params, timeout=cfg.http_timeout)
    except httpx.TimeoutException as exc:
        raise RealtimeAPIError(
            service="open_meteo",
            stage="weather_fetch",
            status_code=504,
            message=f"Timed out fetching wind/weather from Open-Meteo ({url}): {exc}",
        ) from exc
    except httpx.HTTPError as exc:
        raise RealtimeAPIError(
            service="open_meteo",
            stage="weather_fetch",
            status_code=502,
            message=f"Network error fetching wind/weather from Open-Meteo: {exc}",
        ) from exc

    if response.status_code != 200:
        detail = extract_http_detail(response)
        raise RealtimeAPIError(
            service="open_meteo",
            stage="weather_fetch",
            status_code=502,
            upstream_status=response.status_code,
            message=f"Open-Meteo weather API failed (HTTP {response.status_code}): {detail}",
        )

    body = response.json()
    hourly = body.get("hourly") or {}
    times = hourly.get("time") or []
    speeds = hourly.get("wind_speed_10m") or []
    dirs = hourly.get("wind_direction_10m") or []
    temps = hourly.get("temperature_2m") or []
    pressures = hourly.get("surface_pressure") or []
    precips = hourly.get("precipitation") or []

    series: list[dict[str, Any]] = []
    for idx, t in enumerate(times):
        spd = speeds[idx] if idx < len(speeds) else None
        dr = dirs[idx] if idx < len(dirs) else None
        if spd is None or dr is None:
            continue
        u, v = _wind_to_uv(float(spd), float(dr))
        series.append({
            "time": f"{t}:00Z" if len(t) == 16 else t,
            "wind_speed_ms": round(float(spd), 3),
            "wind_direction_from_deg": round(float(dr), 1),
            "wind_u_ms": u,
            "wind_v_ms": v,
            "temperature_c": temps[idx] if idx < len(temps) else None,
            "pressure_hpa": pressures[idx] if idx < len(pressures) else None,
            "precipitation_mm": precips[idx] if idx < len(precips) else None,
        })

    current = body.get("current") or {}
    current_summary = None
    if current.get("wind_speed_10m") is not None and current.get("wind_direction_10m") is not None:
        cu, cv = _wind_to_uv(float(current["wind_speed_10m"]), float(current["wind_direction_10m"]))
        current_summary = {
            "time": current.get("time"),
            "wind_speed_ms": round(float(current["wind_speed_10m"]), 3),
            "wind_direction_from_deg": round(float(current["wind_direction_10m"]), 1),
            "wind_u_ms": cu,
            "wind_v_ms": cv,
            "temperature_c": current.get("temperature_2m"),
            "pressure_hpa": current.get("surface_pressure"),
        }

    return {
        "source": "open_meteo_archive" if is_archive else "open_meteo_forecast",
        "lat": lat,
        "lon": lon,
        "target_date": target_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "current": current_summary,
        "hourly_count": len(series),
        "hourly": series,
    }


def fetch_marine_waves(
    lat: float,
    lon: float,
    target_date: Optional[str] = None,
    hours_before: int = 24,
    hours_after: int = 48,
) -> dict[str, Any]:
    """Fetch wave height, direction, period & ocean current from Open-Meteo Marine API."""
    cfg = get_config()
    now = datetime.now(timezone.utc)
    target_dt = _parse_date(target_date) or now
    start_dt = target_dt - timedelta(hours=hours_before)
    end_dt = target_dt + timedelta(hours=hours_after)

    params: dict[str, Any] = {
        "latitude": round(float(lat), 5),
        "longitude": round(float(lon), 5),
        "hourly": "wave_height,wave_direction,wave_period,ocean_current_velocity,ocean_current_direction",
        "timezone": "UTC",
        "start_date": start_dt.strftime("%Y-%m-%d"),
        "end_date": end_dt.strftime("%Y-%m-%d"),
    }

    try:
        response = httpx.get(cfg.open_meteo_marine_url, params=params, timeout=cfg.http_timeout)
    except httpx.TimeoutException as exc:
        raise RealtimeAPIError(
            service="open_meteo_marine",
            stage="marine_fetch",
            status_code=504,
            message=f"Timed out fetching marine data from Open-Meteo Marine API: {exc}",
        ) from exc
    except httpx.HTTPError as exc:
        raise RealtimeAPIError(
            service="open_meteo_marine",
            stage="marine_fetch",
            status_code=502,
            message=f"Network error fetching marine data from Open-Meteo Marine API: {exc}",
        ) from exc

    if response.status_code != 200:
        detail = extract_http_detail(response)
        raise RealtimeAPIError(
            service="open_meteo_marine",
            stage="marine_fetch",
            status_code=502,
            upstream_status=response.status_code,
            message=f"Open-Meteo Marine API failed (HTTP {response.status_code}): {detail}",
        )

    body = response.json()
    hourly = body.get("hourly") or {}
    times = hourly.get("time") or []
    w_h = hourly.get("wave_height") or []
    w_d = hourly.get("wave_direction") or []
    w_p = hourly.get("wave_period") or []
    c_v = hourly.get("ocean_current_velocity") or []
    c_d = hourly.get("ocean_current_direction") or []

    series: list[dict[str, Any]] = []
    for idx, t in enumerate(times):
        cv = c_v[idx] if idx < len(c_v) else None
        cd = c_d[idx] if idx < len(c_d) else None
        u, v = (None, None)
        if cv is not None and cd is not None:
            # Open-Meteo marine current velocity is in km/h -> convert to m/s
            spd_ms = float(cv) / 3.6
            u, v = _current_to_uv(spd_ms, float(cd))
        series.append({
            "time": f"{t}:00Z" if len(t) == 16 else t,
            "wave_height_m": w_h[idx] if idx < len(w_h) else None,
            "wave_direction_deg": w_d[idx] if idx < len(w_d) else None,
            "wave_period_s": w_p[idx] if idx < len(w_p) else None,
            "current_speed_ms": round(float(cv) / 3.6, 4) if cv is not None else None,
            "current_direction_deg": cd,
            "current_u_ms": u,
            "current_v_ms": v,
        })

    return {
        "source": "open_meteo_marine",
        "lat": lat,
        "lon": lon,
        "hourly_count": len(series),
        "hourly": series,
    }
