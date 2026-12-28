"""Generate printable A4 PDF reports for live real-time AquaTrace investigations.

Uses Pillow (already installed) matching the visual design of investigation_pdf.py.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

NAVY = "#102b43"
TEAL = "#006e70"
MUTED = "#435c70"
AMBER = "#b45309"


@lru_cache(maxsize=32)
def _font(size: int, bold: bool = False):
    names = ("Arial Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("Arial.ttf", "arial.ttf", "DejaVuSans.ttf")
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def _decode_data_url(data_url: Optional[str]) -> Optional[Image.Image]:
    if not data_url or not isinstance(data_url, str):
        return None
    try:
        payload = data_url.split(",", 1)[1] if "," in data_url else data_url
        return Image.open(BytesIO(base64.b64decode(payload))).convert("RGB")
    except Exception:
        return None


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, max_w: int, fnt) -> list[str]:
    lines: list[str] = []
    for raw_line in str(text).splitlines() or [""]:
        words = raw_line.split(" ")
        cur = ""
        for w in words:
            cand = f"{cur} {w}".strip()
            if draw.textlength(cand, font=fnt) <= max_w:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return lines


def generate_live_pdf(payload: dict[str, Any], case_id: str, owner: str) -> bytes:
    """Build a multi-page A4 PDF from a live investigation payload."""
    pages: list[Image.Image] = []
    draw: Optional[ImageDraw.ImageDraw] = None
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    def new_page(title: str) -> int:
        nonlocal draw
        img = Image.new("RGB", (1240, 1754), "white")
        pages.append(img)
        draw = ImageDraw.Draw(img)
        draw.rectangle((0, 0, 1240, 160), fill=NAVY)
        draw.text((70, 32), f"AquaTrace Live Report   /   {case_id}", font=_font(22, True), fill="#83ecdc")
        draw.text((70, 74), title, font=_font(42, True), fill="white")
        draw.line((70, 1645, 1170, 1645), fill="#c4d8df", width=2)
        draw.text((70, 1666), f"Sentinel-1/2 · OpenWaters AIS · GFW · CMEMS · Open-Meteo   |   {now_iso}", font=_font(20), fill=MUTED)
        draw.text((1115, 1666), f"{len(pages):02d}", font=_font(22, True), fill=TEAL)
        return 200

    def section(y: int, heading: str) -> int:
        assert draw is not None
        draw.text((70, y), heading, font=_font(28, True), fill=TEAL)
        draw.line((70, y + 36, 1170, y + 36), fill="#cbd5e1", width=2)
        return y + 52

    def write_lines(y: int, text: str, size: int = 22, bold: bool = False, color: str = NAVY) -> int:
        assert draw is not None
        fnt = _font(size, bold)
        for line in _wrap_text(draw, text, 1090, fnt):
            draw.text((70, y), line, font=fnt, fill=color)
            y += size + 10
        return y + 4

    det = payload.get("detection") or {}
    bbox = payload.get("bbox")
    env = payload.get("environment") or {}
    drift = payload.get("drift") or {}
    attr = payload.get("attribution") or {}
    optical = payload.get("optical_comparison") or {}
    title = (payload.get("title") or "Live Ocean Investigation").strip()

    # ── Page 1: Summary & Imagery ─────────────────────────────────────────────
    y = new_page("Investigation Summary")
    y = section(y, "1. Case Overview")
    y = write_lines(y, f"Title: {title}", 24, True)
    y = write_lines(y, f"Case ID: {case_id}   |   Analyst: {owner}   |   Generated: {now_iso}", 21, False, MUTED)
    if bbox and len(bbox) == 4:
        y = write_lines(y, f"AOI Bounding Box: W {bbox[0]:.4f}, S {bbox[1]:.4f}, E {bbox[2]:.4f}, N {bbox[3]:.4f}", 21)
    if payload.get("acquired_datetime"):
        y = write_lines(y, f"Satellite Observation: {payload['acquired_datetime']}", 21)
    y += 14

    y = section(y, "2. U-Net Oil-Spill Detection")
    if det:
        detected_str = "SPILL DETECTED" if det.get("spill_detected") else "NO SLICK DETECTED"
        y = write_lines(y, f"Status: {detected_str}   |   Slicks: {det.get('slick_count', 0)}", 24, True, "#b91c1c" if det.get("spill_detected") else TEAL)
        area = det.get("area_km2")
        hc = det.get("high_conf_area_km2")
        unc = det.get("uncertain_area_km2")
        perim = det.get("perimeter_km")
        y = write_lines(
            y,
            f"Total Area: {f'{area:.3f} km²' if area is not None else 'Pixel-only'}   |   "
            f"High-Conf: {f'{hc:.3f} km²' if hc is not None else str(det.get('high_conf_pixels', 0)) + ' px'}   |   "
            f"Uncertain: {f'{unc:.3f} km²' if unc is not None else str(det.get('uncertain_pixels', 0)) + ' px'}",
            21,
        )
        y = write_lines(
            y,
            f"Mean Prob: {(det.get('mean_positive_probability', 0) * 100):.1f}%   |   "
            f"Perimeter: {f'{perim:.2f} km' if perim is not None else 'N/A'}   |   "
            f"Tiles Processed: {det.get('tiles_processed', 'N/A')}",
            21,
        )
        cent = det.get("centroid")
        if cent:
            y = write_lines(y, f"Primary Centroid: {cent.get('lat', 0):.5f}°, {cent.get('lon', 0):.5f}°", 21)

        orig_img = _decode_data_url(det.get("original_img_base64"))
        ov_img = _decode_data_url(det.get("overlay_img_base64"))
        if orig_img and ov_img:
            y += 12
            target_w, target_h = 530, 390
            o_fit = orig_img.copy()
            o_fit.thumbnail((target_w, target_h))
            v_fit = ov_img.copy()
            v_fit.thumbnail((target_w, target_h))
            pages[-1].paste(o_fit, (70, y))
            pages[-1].paste(v_fit, (640, y))
            assert draw is not None
            draw.text((70, y + max(o_fit.height, v_fit.height) + 8), "Calibrated SAR Input", font=_font(18), fill=MUTED)
            draw.text((640, y + max(o_fit.height, v_fit.height) + 8), "U-Net Confidence Overlay (Yellow=High, Amber=Uncertain)", font=_font(18), fill=MUTED)
            y += max(o_fit.height, v_fit.height) + 46

        opt_img = _decode_data_url(optical.get("image_base64"))
        if opt_img and y < 1260:
            y = section(y, "3. Sentinel-2 Optical Comparison")
            opt_fit = opt_img.copy()
            opt_fit.thumbnail((600, 310))
            pages[-1].paste(opt_fit, (70, y))
            y += opt_fit.height + 24
    else:
        y = write_lines(y, "No detection output attached to this snapshot.", 21, False, MUTED)

    # ── Page 2: Environment, Drift & Attribution ──────────────────────────────
    y = new_page("Environment, Drift & Attribution")
    y = section(y, "4. Environmental Conditions")
    wind = (env.get("wind") or {}).get("current") or ((env.get("wind") or {}).get("hourly") or [None])[0]
    if wind:
        y = write_lines(
            y,
            f"Wind (Open-Meteo): {wind.get('wind_speed_ms')} m/s from {wind.get('wind_direction_from_deg')}°  "
            f"| Temp: {wind.get('temperature_c', '—')} °C  | Source: {(env.get('wind') or {}).get('source')}",
            21,
        )
    else:
        y = write_lines(y, "Wind data: Not fetched.", 21, False, MUTED)

    marine_rows = (env.get("marine") or {}).get("hourly") or []
    wave_row = next((r for r in marine_rows if r.get("wave_height_m") is not None), None)
    if wave_row:
        y = write_lines(
            y,
            f"Waves (Open-Meteo Marine): {wave_row.get('wave_height_m')} m  |  Dir: {wave_row.get('wave_direction_deg')}°  |  Period: {wave_row.get('wave_period_s')} s",
            21,
        )

    cmems_rows = (env.get("copernicus_marine") or {}).get("hourly") or []
    if cmems_rows:
        c0 = cmems_rows[0]
        y = write_lines(
            y,
            f"Ocean Currents (Copernicus Marine): {c0.get('current_speed_ms')} m/s toward {c0.get('current_direction_deg')}°  "
            f"(Dataset: {(env.get('copernicus_marine') or {}).get('dataset_id')})",
            21,
        )
    y += 14

    y = section(y, "5. Multi-Scenario Drift Trajectory")
    if drift:
        srcs = drift.get("sources") or {}
        y = write_lines(y, f"Forcing — Wind: {srcs.get('wind', '—')}  |  Currents: {srcs.get('current', '—')}", 20, False, MUTED)
        est = drift.get("estimated_origin")
        if est:
            y = write_lines(y, f"Estimated Origin (-{drift.get('backward_hours', 24)}h): {est.get('lat', 0):.5f}°, {est.get('lon', 0):.5f}° ({est.get('time', '')})", 21, True)
        horizons = drift.get("horizons") or {}
        for label, pt in horizons.items():
            y = write_lines(y, f"  +{label}: {pt.get('lat', 0):.5f}°, {pt.get('lon', 0):.5f}°  (wind {pt.get('wind_speed_ms')} m/s, current {pt.get('current_speed_ms')} m/s)", 20)
    else:
        y = write_lines(y, "Drift simulation: Not run.", 21, False, MUTED)
    y += 14

    y = section(y, "6. Environmental Impact Assessment")
    impact = payload.get("impact") or {}
    if impact:
        risk_lbl = str(impact.get("overall_risk", "low")).upper()
        risk_col = "#b91c1c" if risk_lbl in ("CRITICAL", "HIGH") else AMBER if risk_lbl == "MODERATE" else TEAL
        y = write_lines(
            y,
            f"Overall Risk: {risk_lbl}  |  Sensitive Zones: {impact.get('total_sensitive_zones', 0)}  |  "
            f"Protected Areas: {impact.get('protected_area_count', 0)}  |  Fishing/Aquaculture: {impact.get('fishing_zone_count', 0)}",
            20,
            True,
            risk_col,
        )
        for z in (impact.get("zones") or [])[:6]:
            eta = f"ETA ~{z['estimated_approach_hours']}h" if z.get("estimated_approach_hours") is not None else "outside track"
            y = write_lines(y, f"  • [{z.get('risk_level','').upper()}] {z.get('name')} ({z.get('category')}) — {z.get('distance_km')} km {z.get('direction')} ({eta})", 18)
    else:
        y = write_lines(y, "Environmental impact assessment: Not run for this snapshot.", 20, False, MUTED)
    y += 12

    y = section(y, "7. SAR Ship Cross-Verification (Dark Targets)")
    sar_v = payload.get("sar_vessels") or {}
    if sar_v:
        y = write_lines(
            y,
            f"Method: {sar_v.get('method', '2D-CFAR')}  |  Targets: {sar_v.get('total_targets', 0)}  |  "
            f"Matched AIS: {sar_v.get('matched_count', 0)}  |  Unmatched Dark Candidates: {sar_v.get('unmatched_count', 0)}",
            20,
            True,
        )
        y = write_lines(y, sar_v.get("caveat", ""), 17, False, MUTED)
        sv_img = _decode_data_url(sar_v.get("overlay_img_base64"))
        if sv_img and y < 1200:
            sv_fit = sv_img.copy()
            sv_fit.thumbnail((560, 280))
            pages[-1].paste(sv_fit, (70, y))
            y += sv_fit.height + 20
    else:
        y = write_lines(y, "SAR vessel cross-verification: Not run for this snapshot.", 20, False, MUTED)
    y += 12

    # Page 3 if needed for full Attribution, Uncertainty & Officer Verification
    if y > 1120:
        y = new_page("Vessel Attribution & Verification")

    y = section(y, "8. Vessel Attribution, Anomaly & Behaviour Profile")
    if attr and attr.get("candidates"):
        y = write_lines(y, f"Model: {attr.get('model')}   |   Total Candidates: {attr.get('candidate_count')}   |   Fleet Baseline SOG: {attr.get('fleet_baseline_sog_kn') or 'N/A'} kn", 19, False, MUTED)
        y = write_lines(y, "DISCLAIMER: Investigation indicators only — not proof of illegal activity.", 19, True, AMBER)
        y += 6
        for cand in attr["candidates"][:10]:
            if y > 1480:
                y = new_page("Vessel Attribution (Continued)")
            sc = cand.get("scores") or {}
            y = write_lines(
                y,
                f"#{cand.get('rank')}  {cand.get('name')}  (MMSI: {cand.get('mmsi') or 'N/A'})  —  Score: {sc.get('combined')} / 100",
                20,
                True,
            )
            y = write_lines(
                y,
                f"     Source: {cand.get('source')} | Dist: {cand.get('distance_km')} km | "
                f"Prox {sc.get('proximity')} · Temp {sc.get('temporal')} · Traj {sc.get('trajectory')} · Anom {sc.get('anomaly')}",
                18,
                False,
                MUTED,
            )
            reasons = "; ".join(cand.get("evidence_reasons") or [])
            if reasons:
                y = write_lines(y, f"     Evidence: {reasons}", 17)
            y += 4
    else:
        y = write_lines(y, "Vessel attribution: No candidates ranked in this snapshot.", 20, False, MUTED)
    y += 12

    if y > 1320:
        y = new_page("Uncertainty & Officer Verification")

    y = section(y, "9. Spill Shape, Confidence & Uncertainty Summary")
    feats = ((det.get("geojson") or {}).get("features") or [])
    if feats:
        y = write_lines(y, f"Uncertainty Pixel Share: {det.get('uncertainty_pct', 0)}%   |   High-Confidence Threshold: {det.get('high_conf_threshold', 0.75)}", 19)
        for ft in feats[:8]:
            p = ft.get("properties") or {}
            y = write_lines(
                y,
                f"  • {p.get('slick_id')} [{p.get('review_status','pending').upper()}]: {p.get('area_km2')} km² · {p.get('shape_class','')} · "
                f"elong {p.get('elongation_ratio','—')} · conf {(float(p.get('mean_probability',0))*100):.0f}%",
                17,
            )
    else:
        y = write_lines(y, "No geolocated slick polygons recorded.", 19, False, MUTED)
    y += 12

    y = section(y, "10. Officer Verification & Comments")
    v_status = (payload.get("verification_status") or "Pending Officer Review").strip()
    v_comments = (payload.get("officer_comments") or "No officer comments recorded at export time.").strip()
    y = write_lines(y, f"Verification Status: {v_status}", 21, True, TEAL)
    y = write_lines(y, f"Comments: {v_comments}", 19)
    y = write_lines(y, f"Submitted by: {owner}   |   UTC Timestamp: {now_iso}", 18, False, MUTED)

    buf = BytesIO()
    pages[0].save(buf, format="PDF", resolution=150, save_all=True, append_images=pages[1:])
    return buf.getvalue()
