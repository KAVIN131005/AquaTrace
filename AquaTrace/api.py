import base64
import io
import os
import uuid
import logging
import warnings
import json
import mimetypes
from threading import Lock

mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("application/javascript", ".js")

import numpy as np
import torch
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageFile, UnidentifiedImageError
from torchvision import transforms

from oil_spill_sar_dataset.train_full_unet import UNet
from cantarell import analyze_chip
from chip_geo import lookup, locate, compare_label
from accounts import router as workspace_router, database, current, case_access, log, require_user
from fastapi import Request, Response
from investigation_pdf import generate, image_report


ROOT = os.path.dirname(os.path.abspath(__file__))
WEB_DIST = os.path.join(ROOT, "ocean-trace-web", "dist")
WEIGHTS = os.environ.get(
    "OIL_SPILL_WEIGHTS",
    os.path.join(ROOT, "artifacts", "sentinel1_public_unet", "best_unet.pth"),
)
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
ALLOWED_FORMATS = {"JPEG", "PNG"}
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("ocean_trace.inference")
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
ImageFile.LOAD_TRUNCATED_IMAGES = False
app = FastAPI(title="AquaTrace Inference API")
app.include_router(workspace_router)
from realtime.router import router as realtime_router, configure_unet
app.include_router(realtime_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5187", "http://localhost:5187"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
model = None
model_lock = Lock()
inference_lock = Lock()
try:
    with open(os.path.join(ROOT, "artifacts", "sentinel1_public_unet", "evaluation.json"), encoding="utf-8") as handle:
        DEFAULT_THRESHOLD = float(json.load(handle)["selected_threshold"])
except (OSError, KeyError, ValueError, json.JSONDecodeError):
    DEFAULT_THRESHOLD = 0.5
preprocess = transforms.Compose([
    transforms.Resize((192, 256)),
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
])


def held_out_metrics():
    try:
        with open(os.path.join(ROOT, "artifacts", "sentinel1_public_unet", "evaluation.json"), encoding="utf-8") as handle:
            report = json.load(handle)
            metrics = report.get("held_out_test", {})
            metrics["test_tiles"] = report.get("split_counts", {}).get("test")
            return metrics
    except (OSError, json.JSONDecodeError):
        return {}


@app.middleware("http")
async def local_app_safety_headers(request, call_next):
    if request.url.path == "/api/investigate":
        declared_length = request.headers.get("content-length")
        if declared_length:
            try:
                if int(declared_length) > MAX_UPLOAD_BYTES + 1_000_000:
                    return JSONResponse({"detail": "Upload exceeds the request size limit"}, status_code=413)
            except ValueError:
                return JSONResponse({"detail": "Invalid request size"}, status_code=400)
    response = await call_next(request)
    if request.url.path.startswith('/api/workspace'):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


def load_model():
    global model
    if model is None:
        with model_lock:
            if model is None:
                if not os.path.isfile(WEIGHTS):
                    raise RuntimeError(f"Model checkpoint not found: {WEIGHTS}")
                loaded = UNet().to(DEVICE)
                loaded.load_state_dict(torch.load(WEIGHTS, map_location=DEVICE, weights_only=True))
                loaded.eval()
                model = loaded
    return model


configure_unet(load_model, DEVICE, inference_lock, DEFAULT_THRESHOLD)


@app.get("/api/health")
def health():
    try:
        load_model()
        return {
            "status": "ready",
            "device": str(DEVICE),
            "checkpoint": os.path.basename(WEIGHTS),
            "release_status": "research_only",
            "source_validation": "not_available",
            "held_out_test": held_out_metrics(),
            "input_formats": ["JPEG", "PNG"],
            "input_limit_bytes": MAX_UPLOAD_BYTES,
        }
    except Exception as exc:
        logger.exception("Inference service health check failed")
        raise HTTPException(status_code=503, detail="Inference service unavailable") from exc


@app.post("/api/investigate")
async def investigate(
    request: Request,
    file: UploadFile = File(...),
    case_name: str = Form("Oil Spill Investigation"),
    region: str = Form("Unspecified"),
    incident_date: str = Form(""),
    incident_time: str = Form(""),
):
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds the 25 MB upload limit")
    try:
        with Image.open(io.BytesIO(raw)) as uploaded:
            if uploaded.format not in ALLOWED_FORMATS:
                raise HTTPException(status_code=415, detail="Only JPEG and PNG images are supported")
            if getattr(uploaded, "n_frames", 1) != 1:
                raise HTTPException(status_code=415, detail="Animated or multi-frame images are not supported")
            if uploaded.width * uploaded.height > MAX_IMAGE_PIXELS:
                raise HTTPException(status_code=413, detail="Image dimensions exceed the supported pixel limit")
            uploaded.verify()
        with Image.open(io.BytesIO(raw)) as uploaded:
            image = uploaded.convert("RGB")
    except Image.DecompressionBombError:
        raise HTTPException(status_code=413, detail="Image dimensions exceed the supported pixel limit")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise HTTPException(status_code=415, detail="Upload a valid JPEG or PNG image")
    if image.width < 64 or image.height < 64:
        raise HTTPException(status_code=422, detail="Image must be at least 64 by 64 pixels")
    case_name = case_name.strip()[:120] or "Oil Spill Investigation"
    region = region.strip()[:80] or "Unspecified"
    incident_date = incident_date.strip()[:32]
    incident_time = incident_time.strip()[:32]
    preview = image.copy()
    preview.thumbnail((1024, 1024))
    rgb_input = np.asarray(preview, dtype=np.float32)
    mean_chroma = float((np.abs(rgb_input[:, :, 0] - rgb_input[:, :, 1]).mean()
                         + np.abs(rgb_input[:, :, 1] - rgb_input[:, :, 2]).mean()) / 2.0)
    # White-background scans often contain many dark text pixels.
    known_chip = lookup(raw) is not None
    if not known_chip and float((rgb_input.mean(axis=2) > 230).mean()) > 0.60:
        raise HTTPException(422, 'This looks like a document. Choose a grayscale satellite radar image (JPEG or PNG) instead.')
    if not known_chip and mean_chroma > 3.0:
        raise HTTPException(422, 'This doesn’t look like a SAR image. Please upload a grayscale SAR image (JPEG or PNG).')
    if not known_chip and float(rgb_input.std()) < 0.5:
        raise HTTPException(422, 'This image appears blank. Choose a radar image with visible surface texture.')

    try:
        detector = load_model()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Unable to load the segmentation model.")

    try:
        with inference_lock, torch.inference_mode():
            probabilities = torch.sigmoid(detector(preprocess(image).unsqueeze(0).to(DEVICE)))[0, 0].cpu().numpy()
    except Exception:
        logger.exception("Inference failed for upload %s", file.filename)
        raise HTTPException(status_code=500, detail="Inference failed; no result was produced")
    mask = probabilities >= DEFAULT_THRESHOLD
    geo = locate(raw, mask)
    tile_iou, comparison = compare_label(geo, mask)
    comparison_url = None
    if comparison is not None:
        buffer = io.BytesIO()
        comparison.save(buffer, format='PNG')
        comparison_url = 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')
    resized = image.resize((256, 192))
    rgb = np.asarray(resized).copy()
    boundary = np.zeros(mask.shape, dtype=bool)
    boundary[1:, :] |= mask[1:, :] != mask[:-1, :]
    boundary[:, 1:] |= mask[:, 1:] != mask[:, :-1]
    rgb[boundary] = (255, 220, 0)
    output = Image.fromarray(rgb)
    encoded = io.BytesIO()
    output.save(encoded, format="JPEG", quality=90)
    original = io.BytesIO()
    resized.save(original, format="JPEG", quality=90)

    result = {
        "case_id": f"INC-{uuid.uuid4().hex[:8].upper()}",
        "case_name": case_name,
        "region": "Cantarell" if geo else region,
        "incident_date": geo["date"] if geo else incident_date,
        "incident_time": geo["acquired"][11:19] if geo else incident_time,
        "source_filename": os.path.basename((file.filename or "upload").replace("\\", "/"))[:255],
        "source_dimensions": {"width": image.width, "height": image.height},
        "model": {
            "checkpoint": os.path.basename(WEIGHTS),
            "architecture": "U-Net",
            "training_dataset": "Sentinel-1 Oil Spill Segmentation Dataset, Cantarell 2020",
            "threshold": DEFAULT_THRESHOLD,
            "input_size": [256, 192],
            "benchmark": held_out_metrics(),
        },
        "release_status": "research_only",
        "source_validation": "unverified_by_model",
        "detection": {
            "spill_detected": bool(mask.any()),
            "positive_pixels": int(mask.sum()),
            "mask_pixels": int(mask.size),
            "positive_pixel_fraction": float(mask.mean()),
            "mean_positive_probability": float(probabilities[mask].mean()) if mask.any() else 0.0,
            "iou": tile_iou,
            "comparison": comparison_url,
            "area_sq_km": geo["area"] if geo else None,
            "geolocation": geo,
        },
        "original_img_base64": "data:image/jpeg;base64," + base64.b64encode(original.getvalue()).decode("ascii"),
        "segmented_img_base64": "data:image/jpeg;base64," + base64.b64encode(encoded.getvalue()).decode("ascii"),
        "drift": None,
        "candidates": [],
        "top_suspect_track": [],
    }
    if geo:
        try:
            result['context'] = analyze_chip(geo)
        except (OSError, ValueError, KeyError, TypeError):
            logger.exception('Invalid Cantarell input files')
            result['context_error'] = 'Check the imported weather or vessel files for this tile.'
    with database() as conn:
        actor = current(conn,request)
        if actor:
            row = conn.execute("INSERT INTO archive(owner,title,kind,result,pdf) VALUES (?,?,?,?,?)",
                (actor['name'],result['source_filename'],'Image',json.dumps(result),image_report(result,output)))
            result['archive_id'] = row.lastrowid
            log(conn,actor['name'],'Analyzed image',result['case_id'])
    return result


# The historical scene has known coordinates. Uploaded photographs stay pixel-only.
from investigation import ARCHIVE, AGES, ENV, investigate as reconstruct, read_local_tracks

app.mount("/api/cases", StaticFiles(directory=ARCHIVE), name="case-files")


@app.post("/api/recalculate/{patch_id}/{hours}")
def recalculate(patch_id: str, hours: int, radius: int = 15):
    if not 1 <= radius <= 25:
        raise HTTPException(422, "Search radius must be 1–25 km.")
    import pandas as pd
    from radar import detect
    if patch_id not in tuple('ABCDEFGHIJKL') or hours not in AGES:
        raise HTTPException(400, 'Select a Gulf tile and a supported age.')
    with inference_lock:
        try:
            patch = detect(patch_id)
            env = pd.read_csv(ENV, index_col=0, parse_dates=True)
            return reconstruct(patch, hours, read_local_tracks(), env, radius)
        except (ValueError, KeyError, OSError) as error:
            logger.exception("Gulf case failed")
            raise HTTPException(422, 'Check the radar tile, checkpoint and observation files.') from error


def pdf_download(content, name):
    return Response(content, media_type='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="AquaTrace-{name}.pdf"',
        'Cache-Control': 'private, no-store',
    })


@app.get('/api/workspace/cases/{case_id}/report')
def saved_report(case_id: int, request: Request):
    with database() as conn:
        user = case_access(conn,request,case_id)
        record = conn.execute('SELECT * FROM cases WHERE id=?',(case_id,)).fetchone()
        stored = conn.execute('SELECT pdf FROM reports WHERE case_id=?', (case_id,)).fetchone()
        if not stored:
            result = recalculate(record['patch'], record['age'], record['radius'])
            content = generate(result, record)
            conn.execute('INSERT OR IGNORE INTO reports(case_id,pdf) VALUES (?,?)', (case_id,content))
            stored = conn.execute('SELECT pdf FROM reports WHERE case_id=?', (case_id,)).fetchone()
        log(conn,user['name'],'Downloaded report',f'Case #{case_id}')
    return pdf_download(stored['pdf'], f'case-{case_id}')


@app.get('/api/report/{patch_id}/{hours}')
def preview_report(request: Request, patch_id: str, hours: int, radius: int = 15):
    with database() as conn:
        actor = require_user(conn,request)
    result = recalculate(patch_id, hours, radius)
    pdf = generate(result)
    with database() as conn:
        require_user(conn,request)
        conn.execute('INSERT INTO archive(owner,title,kind,pdf) VALUES (?,?,?,?)',
                     (actor['name'],result['case_id'],'Gulf',pdf))
        log(conn,actor['name'],'Downloaded report',result['case_id'])
    return pdf_download(pdf, result['case_id'])


from typing import Literal, Optional
from pydantic import BaseModel, Field
import httpx


@app.get('/api/workspace/archive/{item_id}/{kind}')
def archive_item(item_id: int, kind: Literal['image','pdf'], request: Request):
    with database() as conn:
        user = require_user(conn,request)
        row = conn.execute("""SELECT result,pdf FROM archive WHERE id=:id AND (owner=:name OR :role='admin')""",
                           dict(user,id=item_id)).fetchone()
        if not row:
            raise HTTPException(404,'Report unavailable.')
        if kind=='pdf':
            log(conn,user['name'],'Downloaded report',f'Archive #{item_id}')
            return pdf_download(row['pdf'],f'archive-{item_id}')
        if not row['result']:
            raise HTTPException(404,'Image unavailable.')
        return JSONResponse(dict(json.loads(row['result']),archive_id=item_id),headers={'Cache-Control':'no-store'})


class Question(BaseModel):
    case_id: Optional[int] = None
    archive_id: Optional[int] = None
    chat_id: Optional[int] = None
    question: str = Field(min_length=1,max_length=1500)


def get_chat(conn,request,chat_id):
    user = require_user(conn,request)
    row = conn.execute('SELECT * FROM chats WHERE id=? AND owner=?',(chat_id,user['name'])).fetchone()
    if not row:
        raise HTTPException(404,'Conversation unavailable.')
    if row['case_id'] is not None:
        case_access(conn,request,row['case_id'])
    return row


@app.get('/api/workspace/chats')
def chat_list(request: Request):
    with database() as conn:
        user = require_user(conn,request)
        return [dict(row) for row in conn.execute("""SELECT h.id,h.case_id,h.title,h.updated
            FROM chats h LEFT JOIN cases c ON c.id=h.case_id LEFT JOIN assignments a ON a.case_id=c.id
            WHERE h.owner=:name AND (h.case_id IS NULL OR c.owner=:name OR a.investigator=:name OR :role='admin')
            ORDER BY h.updated DESC,h.id DESC""",user)]


@app.get('/api/workspace/chats/{chat_id}')
def chat_messages(chat_id: int, request: Request):
    with database() as conn:
        get_chat(conn,request,chat_id)
        return [dict(row) for row in conn.execute(
            'SELECT question,answer FROM turns WHERE chat_id=? ORDER BY id',(chat_id,))]


def openrouter_key():
    # An explicitly empty environment variable disables chat, including in tests.
    if 'OPENROUTER_API_KEY' in os.environ:
        return os.environ['OPENROUTER_API_KEY'].strip()
    env_path = os.path.join(ROOT, '.env')
    if os.path.isfile(env_path):
        try:
            with open(env_path, encoding='utf-8') as env_file:
                for line in env_file:
                    line = line.strip()
                    if not line or line.startswith('#') or '=' not in line:
                        continue
                    k, v = line.split('=', 1)
                    if k.strip() == 'OPENROUTER_API_KEY':
                        return v.strip().strip('"').strip("'")
        except (OSError, UnicodeError):
            pass
    try:
        with open(os.path.join(ROOT, '.openrouter.local'), encoding='ascii') as secret:
            return secret.read().strip()
    except (OSError, UnicodeError):
        return ''


@app.get('/api/workspace/assistant')
def assistant_status(request: Request):
    with database() as conn:
        require_user(conn,request)
    return {'configured':bool(openrouter_key())}


@app.post('/api/workspace/assistant')
def ask_assistant(data: Question, request: Request):
    with database() as conn:
        user = require_user(conn,request)
        history = []
        if data.chat_id is not None:
            chat = get_chat(conn,request,data.chat_id)
            if chat['case_id'] != data.case_id:
                raise HTTPException(409,'Start a new chat to switch investigations.')
            last = conn.execute('SELECT question,answer FROM turns WHERE chat_id=? ORDER BY id DESC LIMIT 2',
                                (data.chat_id,)).fetchall()
            for turn in reversed(last):
                history.extend([{'role':'user','content':turn['question']},
                                {'role':'assistant','content':turn['answer'][:4000]}])
        record = None
        live_record = None
        if data.case_id is not None:
            case_access(conn,request,data.case_id)
            record = conn.execute('SELECT patch,age,radius FROM cases WHERE id=?',(data.case_id,)).fetchone()
        elif data.archive_id is not None:
            ar = conn.execute(
                "SELECT title,kind,result,generated_at FROM archive WHERE id=:id AND (owner=:name OR :role='admin')",
                dict(user, id=data.archive_id),
            ).fetchone()
            if not ar or not ar['result']:
                raise HTTPException(404,'Saved live investigation unavailable.')
            live_record = dict(ar)
    key = openrouter_key()
    if not key:
        raise HTTPException(503,'OpenRouter is not configured on this server.')
    system = ("You are the AquaTrace / Ocean Trace AI investigation assistant. Explain radar analysis, "
              "drift modelling, environmental impact, SAR vessel cross-verification, AIS anomalies, "
              "uncertainty and evidence review in plain language. Stay strictly grounded in supplied records. "
              "A dark feature does not confirm oil, and vessel indicators never establish legal blame. "
              "Never invent vessel identities, coordinates, timestamps, or evidence. Keep answers concise and cite exact numbers/IDs from the supplied data.")
    if record:
        c = recalculate(record['patch'],record['age'],record['radius'])
        summary = {k:c[k] for k in ('time','age','radius','source','spread','start','end')}
        summary['radar'] = {k:c['detection'][k] for k in ('area','lat','lon','pixels','positive')}
        summary['forecast_24h'] = c['forward'][-1]
        summary['track_count'] = len(c['candidates'])
        summary['top_tracks'] = [{k:t[k] for k in ('id','km','time','score','flags','parts')}
                                 for t in c['candidates'][:10]]
        system += " Historical Gulf Case data (km, square km, hours, UTC): "+json.dumps(summary)
    elif live_record:
        parsed = json.loads(live_record['result'])
        det = parsed.get('detection') or {}
        dr = parsed.get('drift') or {}
        at = parsed.get('attribution') or {}
        im = parsed.get('impact') or {}
        sv = parsed.get('sar_vessels') or {}
        env = parsed.get('environment') or {}
        live_summary = {
            'title': live_record['title'],
            'case_id': parsed.get('case_id'),
            'acquired_datetime': parsed.get('acquired_datetime'),
            'bbox': parsed.get('bbox'),
            'verification_status': parsed.get('verification_status'),
            'detection': {
                k: det.get(k) for k in ('spill_detected','slick_count','area_km2','high_conf_area_km2','uncertain_area_km2','uncertainty_pct','perimeter_km','mean_positive_probability','centroid')
            },
            'slicks': [f.get('properties') for f in ((det.get('geojson') or {}).get('features') or [])[:8]],
            'environment': {
                'wind_current': (env.get('wind') or {}).get('current'),
                'cmems_dataset': (env.get('copernicus_marine') or {}).get('dataset_id'),
                'cmems_sample': ((env.get('copernicus_marine') or {}).get('hourly') or [None])[0],
                'wave_sample': next((r for r in ((env.get('marine') or {}).get('hourly') or []) if r.get('wave_height_m') is not None), None),
            },
            'drift': {
                k: dr.get(k) for k in ('sources','estimated_origin','horizons','nominal_distance_km','nominal_bearing_deg','forward_hours','backward_hours')
            } if dr else None,
            'impact': {
                'overall_risk': im.get('overall_risk'),
                'high_risk_zones': im.get('high_risk_zones'),
                'protected_area_count': im.get('protected_area_count'),
                'nearest_shore_or_asset': im.get('nearest_shore_or_asset'),
                'top_zones': (im.get('zones') or [])[:6],
            } if im else None,
            'sar_vessels': {
                k: sv.get(k) for k in ('total_targets','matched_count','unmatched_count','match_radius_km','caveat')
            } if sv else None,
            'attribution': {
                'model': at.get('model'),
                'candidate_count': at.get('candidate_count'),
                'fleet_baseline_sog_kn': at.get('fleet_baseline_sog_kn'),
                'top_candidates': (at.get('candidates') or [])[:10],
            } if at else None,
        }
        system += " Saved Live Investigation data: "+json.dumps(live_summary)
    messages = [{'role':'system','content':system}]
    messages.extend(history)
    messages.append({'role':'user','content':data.question})
    try:
        result = httpx.post('https://openrouter.ai/api/v1/chat/completions',
            headers={'Authorization':'Bearer '+key},
            json={'model':'openrouter/free','messages':messages,'max_tokens':700},timeout=45)
        if result.status_code==429:
            raise HTTPException(429,'Free model rate limit reached. Try again later.')
        if result.status_code in (401,403):
            raise HTTPException(502,'OpenRouter denied access. Check the server key and provider settings.')
        result.raise_for_status()
        answer = result.json()['choices'][0]['message']['content']
        if not isinstance(answer,str) or not answer.strip():
            raise ValueError()
    except (httpx.HTTPError,ValueError,KeyError,IndexError,TypeError):
        raise HTTPException(502,'The free model did not return an answer. Please try again.')
    with database() as conn:
        conn.execute('BEGIN IMMEDIATE')
        require_user(conn,request)
        chat_id = data.chat_id
        if chat_id is None:
            if data.case_id is not None:
                case_access(conn,request,data.case_id)
            chat_id = conn.execute('INSERT INTO chats(owner,case_id,title) VALUES (?,?,?)',
                (user['name'],data.case_id,data.question[:85])).lastrowid
        else:
            get_chat(conn,request,chat_id)
            conn.execute('UPDATE chats SET updated=CURRENT_TIMESTAMP WHERE id=?',(chat_id,))
        conn.execute('INSERT INTO turns(chat_id,question,answer) VALUES (?,?,?)',
                     (chat_id,data.question,answer.strip()))
    return {'answer':answer.strip(),'chat_id':chat_id}


# Serve the compiled Vue application from the same origin as the API. The Vite
# development server remains available on port 5187 and proxies /api to 8001.
if os.path.isdir(WEB_DIST):
    assets_dir = os.path.join(WEB_DIST, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="web-assets")

    @app.get("/", include_in_schema=False)
    def web_index():
        return FileResponse(os.path.join(WEB_DIST, "index.html"), headers={"Cache-Control": "no-cache"})

    @app.get("/{frontend_path:path}", include_in_schema=False)
    def web_routes(frontend_path: str):
        if frontend_path == "api" or frontend_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = os.path.realpath(os.path.join(WEB_DIST, frontend_path))
        if candidate.startswith(os.path.realpath(WEB_DIST) + os.sep) and os.path.isfile(candidate):
            return FileResponse(candidate)
        if os.path.splitext(frontend_path)[1]:
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(os.path.join(WEB_DIST, "index.html"), headers={"Cache-Control": "no-cache"})
