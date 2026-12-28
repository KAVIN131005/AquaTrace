# AquaTrace

Marine oil spill detection and vessel attribution using Sentinel-1 SAR imagery, surface drift estimation, and AIS vessel data.

## Project Contents

```text
AquaTrace/
├── api.py                          # FastAPI backend & static frontend server
├── accounts.py                     # Local user accounts, roles, SQLite persistence
├── radar.py                        # SAR dark-feature extraction
├── scene_model.py                  # Scene-level U-Net inference helpers
├── chip_geo.py                     # Georeferencing & SHA-256 tile matching
├── cantarell.py                    # Cantarell SAR chip analysis
├── fetch_cantarell.py              # Dataset fetch utility
├── investigation.py                # Drift estimation & vessel track scoring
├── investigation_pdf.py            # Investigation PDF report generation
├── report.py                       # Standalone report generator
├── train_public_sar.py             # Public SAR U-Net training script
├── run_project.py                  # Virtualenv setup & launcher
├── launch_local.py                 # Local HTTP server launcher
├── requirements-api.txt            # Python API & ML dependencies
├── .env.example                    # Environment variable template
├── Start AquaTrace.bat             # Windows launcher
├── Start AquaTrace.command         # macOS launcher
├── start_local.sh                  # Linux/macOS shell launcher
├── test_full_project.py            # Model & investigation tests
├── test_accounts.py                # Account & report tests
├── test_cantarell.py               # Cantarell analysis tests
├── realtime/                       # Live API integrations
│   ├── router.py                   # Realtime FastAPI routes
│   ├── config.py                   # Environment config loader (.env)
│   ├── sentinel_hub.py             # Copernicus Data Space / Sentinel Hub
│   ├── satellite_compare.py        # Multi-epoch S1 pixel-diff comparison
│   ├── sar_vessels.py              # 2D-CFAR SAR ship detection & AIS cross-match
│   ├── impact.py                   # OSM Overpass coastal/MPA impact assessment
│   ├── alerts_notifier.py          # Optional SMTP incident email dispatcher
│   ├── cerulean.py                 # Cerulean slick feed
│   ├── openwaters.py               # OpenWaters live AIS
│   ├── gfw.py                      # Global Fishing Watch API
│   ├── copernicus_marine.py        # Copernicus Marine ocean currents
│   ├── open_meteo.py               # Open-Meteo wind & marine weather
│   ├── drift_engine.py             # Multi-scenario RK2 drift & spread cone
│   ├── attribution.py              # Isolation Forest & behaviour profiling
│   ├── unet_tiler.py               # Tiled U-Net inference & shape metrics
│   ├── live_pdf.py                 # Multi-page investigation PDF export
│   └── errors.py                   # Shared error handling
├── ocean-trace-web/                # Vue 3 + Vite + MapLibre/Leaflet frontend
│   ├── src/                        # Application source & views
│   ├── public/                     # Static assets & MapLibre worker
│   ├── observations/               # Sample case assets & tracks
│   ├── dist/                       # Prebuilt production bundle
│   ├── package.json
│   └── vite.config.js
├── artifacts/
│   └── sentinel1_public_unet/      # Public SAR U-Net weights & evaluation
└── oil_unet_bucket/                # Gulf U-Net model weights & notes
```

> **Local-only (ignored by Git):** `.env`, `.venv/`, `node_modules/`, `AquaTrace.html` (standalone offline bundle), `data/workspace.sqlite3`, `oilspill-detection-dataset-main/` (raw PNG/CSV/splits), `data/cases/`, `data/tiles/`, and spreadsheet/image files.

## Prerequisites

- **Python 3.11** (64-bit) with `venv`
- **Node.js & npm** (optional — only needed to modify or rebuild `ocean-trace-web/`)

## How to Start

### 1. Configure Environment (optional, for live APIs & AI chat)

Copy the template inside `AquaTrace/` and fill in the keys you need:

```powershell
cd AquaTrace
copy .env.example .env
```

Supported environment variables:

- `OPENROUTER_API_KEY` — AI investigation assistant
- `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET` — Copernicus Data Space / Sentinel Hub
- `OPENWATERS_API_KEY` — OpenWaters live AIS
- `GFW_API_TOKEN` — Global Fishing Watch
- `COPERNICUSMARINE_SERVICE_USERNAME`, `COPERNICUSMARINE_SERVICE_PASSWORD` — Copernicus Marine

*(Open-Meteo requires no API key.)*

### 2. Run the Application

**Windows:**

Double-click `AquaTrace\Start AquaTrace.bat`, or run:

```powershell
cd AquaTrace
py -3 run_project.py
```

**macOS / Linux:**

```bash
cd AquaTrace
python3 run_project.py
```

The first run creates `.venv`, installs dependencies from `requirements-api.txt`, starts the FastAPI server, and opens the dashboard at `http://127.0.0.1:8001/` (or the next free port printed in the terminal). Press `Ctrl+C` to stop.

*(If you have a local-only offline `AquaTrace.html` bundle, you can also open it directly in a browser without a server or account.)*

### 3. Rebuild Frontend (optional)

```powershell
cd AquaTrace\ocean-trace-web
npm ci
npm run build
```

For development mode with hot reload:

```powershell
npm run dev
```

### 4. Run Tests

```powershell
cd AquaTrace
python3 run_project.py --test
```

Or with `.venv` already installed:

```powershell
python test_full_project.py
python test_accounts.py
python test_cantarell.py
```

## License

Copyright (c) 2026 KAVIN131005. All rights reserved.

This software and its associated files are proprietary and confidential. No permission is granted to use, copy, modify, merge, publish, distribute, sublicense, or sell any part of this project without prior written permission from the copyright holder. See [LICENSE](LICENSE) for details.
