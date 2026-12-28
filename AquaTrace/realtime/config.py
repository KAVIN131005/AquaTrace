"""Centralized environment configuration for real-time AquaTrace services.

All secrets are loaded from AquaTrace/.env and never returned in API responses.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"

# Load .env without overriding explicitly set environment variables.
if ENV_PATH.is_file():
    load_dotenv(ENV_PATH, override=False)


@dataclass(frozen=True)
class RealtimeConfig:
    # Copernicus Data Space Ecosystem (Sentinel Hub)
    cdse_client_id: str
    cdse_client_secret: str
    cdse_token_url: str
    cdse_catalog_url: str
    cdse_process_url: str

    # OpenWaters Live AIS
    openwaters_api_key: str
    openwaters_rest_url: str
    openwaters_ws_url: str
    openwaters_user_agent: str

    # Global Fishing Watch
    gfw_api_token: str
    gfw_base_url: str

    # Copernicus Marine
    cmems_username: str
    cmems_password: str
    cmems_current_dataset: str

    # Open-Meteo (no key required)
    open_meteo_forecast_url: str
    open_meteo_archive_url: str
    open_meteo_marine_url: str

    # HTTP timeouts
    http_timeout: float


def get_config() -> RealtimeConfig:
    return RealtimeConfig(
        cdse_client_id=os.environ.get("CDSE_CLIENT_ID", "").strip(),
        cdse_client_secret=os.environ.get("CDSE_CLIENT_SECRET", "").strip(),
        cdse_token_url=os.environ.get(
            "CDSE_TOKEN_URL",
            "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",
        ).strip(),
        cdse_catalog_url=os.environ.get(
            "CDSE_CATALOG_URL",
            "https://sh.dataspace.copernicus.eu/api/v1/catalog/1.0.0/search",
        ).strip(),
        cdse_process_url=os.environ.get(
            "CDSE_PROCESS_URL",
            "https://sh.dataspace.copernicus.eu/api/v1/process",
        ).strip(),
        openwaters_api_key=os.environ.get("OPENWATERS_API_KEY", "").strip(),
        openwaters_rest_url=os.environ.get(
            "OPENWATERS_REST_URL",
            "https://ais.openwaters.io",
        ).strip().rstrip("/"),
        openwaters_ws_url=os.environ.get(
            "OPENWATERS_WS_URL",
            "wss://ais.openwaters.io/v1/stream",
        ).strip(),
        openwaters_user_agent=os.environ.get(
            "OPENWATERS_USER_AGENT",
            "AquaTrace-OceanTrace/1.0 (marine-oil-spill-research)",
        ).strip(),
        gfw_api_token=os.environ.get("GFW_API_TOKEN", "").strip(),
        gfw_base_url=os.environ.get(
            "GFW_BASE_URL",
            "https://gateway.api.globalfishingwatch.org/v3",
        ).strip().rstrip("/"),
        cmems_username=os.environ.get("COPERNICUSMARINE_SERVICE_USERNAME", "").strip(),
        cmems_password=os.environ.get("COPERNICUSMARINE_SERVICE_PASSWORD", "").strip(),
        cmems_current_dataset=os.environ.get(
            "COPERNICUSMARINE_CURRENT_DATASET",
            "cmems_mod_glo_phy_anfc_0.083deg_PT1H-m",
        ).strip(),
        open_meteo_forecast_url="https://api.open-meteo.com/v1/forecast",
        open_meteo_archive_url="https://archive-api.open-meteo.com/v1/archive",
        open_meteo_marine_url="https://marine-api.open-meteo.com/v1/marine",
        http_timeout=float(os.environ.get("REALTIME_HTTP_TIMEOUT", "45")),
    )


def credential_status() -> dict[str, dict]:
    """Return non-secret presence flags for every configured external service."""
    cfg = get_config()
    return {
        "sentinel_hub": {
            "configured": bool(cfg.cdse_client_id and cfg.cdse_client_secret),
            "requires_key": True,
            "missing": [
                name
                for name, val in (
                    ("CDSE_CLIENT_ID", cfg.cdse_client_id),
                    ("CDSE_CLIENT_SECRET", cfg.cdse_client_secret),
                )
                if not val
            ],
        },
        "openwaters_ais": {
            "configured": bool(cfg.openwaters_api_key),
            "requires_key": True,
            "base_url": cfg.openwaters_rest_url,
            "ws_url": cfg.openwaters_ws_url,
            "missing": [] if cfg.openwaters_api_key else ["OPENWATERS_API_KEY"],
        },
        "global_fishing_watch": {
            "configured": bool(cfg.gfw_api_token),
            "requires_key": True,
            "base_url": cfg.gfw_base_url,
            "missing": [] if cfg.gfw_api_token else ["GFW_API_TOKEN"],
        },
        "copernicus_marine": {
            "configured": bool(cfg.cmems_username and cfg.cmems_password),
            "requires_key": True,
            "dataset_id": cfg.cmems_current_dataset,
            "missing": [
                name
                for name, val in (
                    ("COPERNICUSMARINE_SERVICE_USERNAME", cfg.cmems_username),
                    ("COPERNICUSMARINE_SERVICE_PASSWORD", cfg.cmems_password),
                )
                if not val
            ],
        },
        "open_meteo": {
            "configured": True,
            "requires_key": False,
            "missing": [],
        },
        "nasa_gibs": {
            "configured": True,
            "requires_key": False,
            "wmts_template": "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/{date}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg",
            "missing": [],
        },
    }
