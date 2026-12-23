# AquaTrace

**AI-Powered Marine Oil Spill Detection and Vessel Attribution Using Satellite SAR Imagery and AIS Data**

A local college project for studying radar image segmentation, surface drift and historical vessel traffic. Start with **START HERE.txt**. The offline viewer works without an account. The full app uses local accounts.

## Quick start

Extract the entire ZIP into a writable folder. Keeping files together matters because the server reads the included models and observations.

- **Offline investigation** — open `AquaTrace.html` in a modern browser. The browser calculates drift and rankings from embedded historical data. Radar masks are preprocessed. Use the full app for new image uploads and neural inference.
- **Windows** — install 64-bit Python 3.11 with the Python launcher, then double-click `Start AquaTrace.bat`. Alternatively run `py -3.11 run_project.py` from this folder.
- **macOS** — install Python 3.11, open Terminal in this folder and run `python3 run_project.py`. A Finder launcher, `Start AquaTrace.command`, is included for compatible Macs.
- **Linux** — run `python3 run_project.py` with Python 3.11 and its venv module.

The first full start uses pip to install dependencies into .venv and requires internet and disk space for PyTorch. Keep the terminal open. The browser opens after startup. Use the URL printed by the launcher, normally http://127.0.0.1:8001/ or port 8002 if occupied. Stop with Ctrl+C. The launcher uses a loopback address. Keep the service local.

## Draft recovery

In the signed-in app, the dashboard and Image lab each keep a draft for the current tab, account and page URL. Wait for “Draft saved in this tab” before refreshing. The browser stores form fields in session storage and pending images in the local Cache API. This requires localhost or HTTPS and available browser storage. Old cached files are eligible for cleanup after seven days. Closing a tab can lose the draft. Use Save new investigation for a permanent Gulf record. Saving clears the current investigation draft. Discard draft clears the current draft, while signing out or confirming Clear uploaded image clears drafts for the tab.

## Dashboard and accounts

The dashboard opens with three tabs. Upload an image at step 02 or reopen a case to see the available analysis tabs. Each selection scrolls to one highlighted section. On narrow screens swipe the tab strip horizontally. The trajectory map, track selection, vessel rankings and results share one selection.

The full app opens on a login page. Use Create an account to sign up. Sign out from the sidebar. On a fresh installation set up the first Administrator yourself before inviting other users. Later signups are Normal Users and can view their own and assigned investigations. Administrators can review all saved investigation records. These are local accounts. Do not expose this classroom service to the public internet.

Sign in, upload a matching SAR image in step 02 (Upload SAR image), click **Analyze image**, then open New investigation to save the incident record and settings. Reopen records from Dashboard. Incident fields are notes and do not change the source scene. Unsupported dates and regions have no automatic satellite or vessel retrieval. Standalone uploads are separate from Gulf data. Accounts and records are in data/workspace.sqlite3 and excluded from the ZIP. Do not redistribute a folder after creating accounts. Keep the server terminal open and sign out when finished.

AquaTrace.html supports the tabbed review with embedded data. Use the Python launcher for accounts, persistent records, file uploads and fresh model runs.

## Three checks for a presentation

1. Upload data/tiles/C.tif or data/cases/C-raw.jpg. Only the original A.tif through L.tif tiles are supported for TIFF input. Click **Analyze image** to run the analysis with a 2 h assumed age and 15 km radius. Expect 10 tracks with AIS names, 557 dark-feature pixels and about 124 overlapping model pixels. Move the slider and select a track. Export the case JSON, GeoJSON or print a PDF.
2. Open Image lab, then Try a held-out image. The original IMG_07_TILE_004.png should give approximately 74.75% tile IoU. Compare the colored disagreements against the reference. The 22-tile aggregate is 64.84%. The two values measure different things.
3. Upload data/cases/C-raw.jpg. Its exact file hash opens the corresponding January 2024 investigation, which uses the paired dual-band GeoTIFF. Other JPEG or PNG uploads run the chip model. A filename alone never assigns a location. The app caches the latest upload in the browser. Clearing the browser selection does not delete the local database archive.

## Reproduction and source

- Run `python3 run_project.py --test` or `py -3.11 run_project.py --test` for the API, upload, scenario and benchmark checks. With dependencies already installed, `python3 test_full_project.py` runs them directly.
- `api.py` serves Vue and FastAPI. `radar.py` and `scene_model.py` compute the Gulf feature and overlap. `investigation.py` reads numbered AIS observations and estimates drift and scores. `chip_geo.py` links identical Cantarell uploads to grids by SHA-256 and compares masks after inference.
- `ocean-trace-web/src` contains the Vue source. To rebuild with Node 22 and npm, run `npm ci`, `npm run build`, `node check-analysis.mjs` and `node offline.mjs` inside ocean-trace-web. The prebuilt frontend is included. Development mode uses the browser calculation for Gulf cases and proxies image uploads to the local API.
- The 173 Cantarell image and label pairs, split lists, evaluation report and U-Net weights are included. `train_public_sar.py` trains this model. Run training in a copy because it writes the checkpoint and evaluation. Original rasters used to prepare the tile index are available from the dataset source. The Gulf checkpoint was supplied separately.
- The packaged study uses lossless 512 × 512 subsets of a larger Sentinel-1 product. The complete 4.6 GB scene, ESA SNAP, raw national AIS files and unrelated demonstration scripts are unnecessary for the included cases and are omitted. The prebuilt maps provide context. Paths on the map connect sampled points.
- Run `python3 report.py GULF-C-02H` to regenerate the one-page example from a saved 15 km case with optional reportlab installed. For changed settings use Print / Save PDF in the dashboard.

## Scope and limitations

Cantarell 2020 and the January 2024 Gulf study cover different areas and periods. No 2020 vessel evidence is inferred. Radar darkness has several possible causes. The Gulf model and the hand-weighted rankings have no independent incident-level validation. Drift uses one hourly series per variable. Release age is assumed. The model excludes coastlines, waves, weathering and spreading. Track scores prioritize review and cannot establish liability. See SOURCES.md for provenance and limitations.

## Map controls

In Trajectory and Results, switch between Track contrast and Radar to adjust the local Sentinel-1 background. Select a vessel dot to link the map, timeline and rankings. Zoom to patch shows the measured polygon and Fit case returns to the search area. Maps use local radar imagery. For matched Cantarell PNGs, use Results to inspect model boundaries and download GeoJSON when pixels are detected. The AIS positions are historical.

## Local reports

Use Results → Download PDF for the current Gulf analysis. Reports lists saved investigations and shows whether each PDF has been generated. The first download for a saved investigation generates a PDF using its stored settings and stores the bytes in the reports table in data/workspace.sqlite3. Later downloads return the same file. PDFs generated from dashboard settings outside saved cases are archived under Reports. Signed-in image analyses automatically save a result and PDF. Open them in History or Reports. The offline HTML has print support only. Back up the database with the server stopped and keep it private.

## Evidence and notifications

Open Evidence management and select a saved investigation. Add a note, a supporting file up to 10 MB, or both. Entries retain their author, UTC time and file checksum. Administrators can mark entries reviewed. Users can access their own and assigned cases. Attachments are stored separately from the PDF and do not change the analysis.

Administrators can open Alerts & notifications to filter events and mark them read. Saving a new case checks historical AIS observations against the selected Gulf patch, assumed age and radius. Flags are prompts for review. New cases, evidence and newly generated saved PDFs also create inbox entries. Notifications start after the update and remain in the local app. The inbox refreshes every 30 seconds.

Restart the Python server after installing the update. The database creates any missing tables automatically and keeps existing records.


## Administration

Administrators land on the admin overview after login. Dashboard still opens the original Gulf analysis. Investigations lets an administrator assign an active investigator and track New, Under Review, Investigating, Resolved and Closed cases. Status is a tracking label. The owner retains access. Unassigning a case removes the previous investigator’s additional access to that case, evidence and reports.

User management supports role changes and activation. Changes sign out the affected account. Deactivating a user clears their assignments and retains their records. Administrators cannot disable or demote themselves. Activity logs show account events, case updates, image analyses, evidence actions and downloaded reports from this version onward.

Inbox read states are personal.

## AI Investigation Assistant

Both roles can use the assistant in the full app. The server reads OPENROUTER_API_KEY from its environment first. If unset, it reads a single key from .openrouter.local beside api.py. Keep that private file out of shared folders and ZIPs. An empty environment variable disables chat. On macOS, stop the existing server and run these lines in zsh from the project folder. Paste the key at the hidden prompt.

```zsh
read -rs 'OPENROUTER_API_KEY?OpenRouter key: '
echo
export OPENROUTER_API_KEY
python3 -m uvicorn api:app --host 127.0.0.1 --port 8001
```

Open AI Investigation Assistant and choose general questions or a saved case. Sending a question uses openrouter/free. OpenRouter and a provider receive the question, up to four previous chat messages and, if selected, the recalculated historical Gulf summary with positions and up to ten numbered tracks. Uploaded files, evidence notes, case titles, vessel names and account names are excluded from the automatic summary. Do not type private information into the chat. Successful conversations are saved in SQLite. Use History inside the assistant to resume a conversation. New chat starts a separate thread. Each account can only read its own chats and access to case chats follows current case permissions. Free model availability and limits vary. Verify responses against the evidence.

Run `python3 test_accounts.py` for permission, reporting and mocked AI checks. Run `python3 test_full_project.py` for model and investigation checks.
