#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -f ocean-trace-web/dist/index.html ]; then
  npm --prefix ocean-trace-web run build
fi
if python3 -c 'import pandas, rasterio, cv2, fastapi, uvicorn, torch, torchvision, PIL, multipart, httpx' >/dev/null 2>&1; then
  exec python3 launch_local.py
fi
exec python3 run_project.py
