"""Render animal pose sheets and interactive HTML animation gallery for Panchatantra."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from storytoon.animal_animation import apply_animal_state, get_animal_animation_state
from storytoon.animal_expressions import _mouth_svg_elements
from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import STANDARD_ANIMAL_EMOTIONS, STANDARD_MOUTH_SHAPES

ROOT = Path(__file__).resolve().parent.parent
THEME_DIR = ROOT / "assets" / "themes" / "panchatantra"
CHARS_DIR = THEME_DIR / "characters"
PREVIEWS_DIR = THEME_DIR / "previews"
VOICE_CANDIDATES_PATH = THEME_DIR / "metadata" / "voice_candidates.json"


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def _load_font(size: int = 13) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def render_pose_sheets() -> dict[str, str]:
    """Render Chromium PNG pose inspection sheets for Gajju and Chikki."""
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    configs = [
        (
            "gajju_elephant",
            "GAJJU — MULTI-FRAME POSE & ARTICULATION SHEET",
            "gajju_pose_sheet.png",
            [
                ("idle @ t=0.4s", "idle", 0.4, "neutral"),
                ("walking (stride A)", "walking", 0.3, "happy"),
                ("trunk wave (curious)", "trunk_movement", 1.35, "curious"),
                ("ear flap", "ear_movement", 0.28, "happy"),
                ("head nodding", "head_nodding", 0.35, "neutral"),
                ("happy reaction", "happy_reaction", 0.26, "excited"),
            ],
        ),
        (
            "chikki_squirrel",
            "CHIKKI — MULTI-FRAME POSE & ARTICULATION SHEET",
            "chikki_pose_sheet.png",
            [
                ("idle @ t=0.4s", "idle", 0.4, "neutral"),
                ("walking (stride A)", "walking", 0.3, "happy"),
                ("jumping (airborne)", "jumping", 0.38, "excited"),
                ("thinking pose", "thinking", 0.5, "curious"),
                ("paw gestures", "paw_gestures", 0.35, "happy"),
                ("happy reaction", "happy_reaction", 0.26, "excited"),
            ],
        ),
    ]

    results: dict[str, str] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 320, "height": 300}, device_scale_factor=1)

        font_t = _load_font(15)
        font_l = _load_font(12)

        for cid, title, filename, poses in configs:
            rig = AnimalCharacterRig(CHARS_DIR / cid)
            cw = int(rig.metadata["canvas_size"]["width"])
            ch = int(rig.metadata["canvas_size"]["height"])
            cell_h = 270
            cell_w = max(220, int(round(cw * (cell_h / max(1, ch)))))
            cols, pad, gap, hdr, lbl_h = 3, 20, 16, 54, 28
            rows = (len(poses) + cols - 1) // cols
            sheet_w = pad * 2 + cols * cell_w + (cols - 1) * gap
            sheet_h = hdr + rows * (cell_h + lbl_h) + (rows - 1) * gap + pad
            sheet = Image.new("RGBA", (sheet_w, sheet_h), (241, 245, 249, 255))
            draw = ImageDraw.Draw(sheet)
            draw.text((pad, 14), title, fill=(15, 23, 42, 255), font=font_t)

            page.set_viewport_size({"width": cell_w, "height": cell_h})
            tmp_png = PREVIEWS_DIR / f"_tmp_{cid}_pose.png"
            for idx, (lbl, anim_name, t_sec, emotion) in enumerate(poses):
                state = apply_animal_state(
                    rig,
                    get_animal_animation_state(rig.metadata, anim_name, t_sec),
                    emotion=emotion,
                )
                svg_markup = _strip_xml_decl(state.to_unicode())
                html = f"""<!DOCTYPE html><html><body style="margin:0;background:#FFFFFF;">
                <div id="box" style="width:{cell_w}px;height:{cell_h}px;">{svg_markup}</div>
                <style>#box svg{{width:100%;height:100%;display:block;}}</style>
                </body></html>"""
                page.set_content(html, wait_until="load")
                page.locator("#box").screenshot(path=str(tmp_png))
                with Image.open(tmp_png) as cim:
                    rgba = cim.convert("RGBA")
                r, c = divmod(idx, cols)
                x = pad + c * (cell_w + gap)
                y = hdr + r * (cell_h + lbl_h + gap)
                sheet.alpha_composite(rgba, (x, y))
                draw.rectangle([x, y, x + cell_w - 1, y + cell_h - 1], outline=(148, 163, 184, 255), width=1)
                draw.text((x + 6, y + cell_h + 6), f"{lbl} ({emotion})", fill=(30, 41, 59, 255), font=font_l)

            tmp_png.unlink(missing_ok=True)
            out_path = PREVIEWS_DIR / filename
            sheet.save(out_path, format="PNG")
            results[filename.replace(".png", "")] = out_path.relative_to(ROOT).as_posix()

        browser.close()
    return results


def build_character_animation_gallery() -> Path:
    """Create the interactive HTML character animation & expression inspection gallery."""
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)

    characters_payload: dict[str, Any] = {}
    for cid in ("gajju_elephant", "chikki_squirrel"):
        rig = AnimalCharacterRig(CHARS_DIR / cid)
        emotion_svgs: dict[str, str] = {}
        for emo in STANDARD_ANIMAL_EMOTIONS:
            epath = CHARS_DIR / cid / "expressions" / f"{emo}.svg"
            if epath.is_file():
                emotion_svgs[emo] = _strip_xml_decl(epath.read_text(encoding="utf-8"))
        viseme_markups: dict[str, list[dict[str, Any]]] = {}
        for vis in STANDARD_MOUTH_SHAPES:
            viseme_markups[vis] = [
                {"tag": tag, "attrs": attrs}
                for tag, attrs in _mouth_svg_elements(rig.metadata["mouth_config"], vis)
            ]
        characters_payload[cid] = {
            "metadata": rig.metadata,
            "base_svg": _strip_xml_decl(rig.source_svg.read_text(encoding="utf-8")),
            "emotion_svgs": emotion_svgs,
            "visemes": viseme_markups,
        }

    voices_data: dict[str, Any] = {"candidates": [], "edge_tts_online_reachable": False, "notes": ""}
    if VOICE_CANDIDATES_PATH.is_file():
        voices_data = json.loads(VOICE_CANDIDATES_PATH.read_text(encoding="utf-8"))

    # Make valid relative paths from PREVIEWS_DIR (../audio/voice_audition/...)
    voice_cards_data = []
    for c in voices_data.get("candidates", []):
        item = dict(c)
        ap = c.get("preview_audio_path")
        item["audio_rel"] = (
            os.path.relpath(ROOT / ap, PREVIEWS_DIR).replace(os.sep, "/") if ap else None
        )
        voice_cards_data.append(item)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Panchatantra Character Animation &amp; Voice Review Gallery</title>
  <style>
    :root {{
      --bg: #0f172a; --card: #1e293b; --border: #334155; --text: #f8fafc; --muted: #94a3b8;
      --accent: #38bdf8; --ok: #4ade80; --warn: #fbbf24;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: system-ui, -apple-system, Segoe UI, sans-serif; background: var(--bg); color: var(--text); padding: 20px; }}
    .wrap {{ max-width: 1360px; margin: 0 auto; }}
    h1 {{ margin: 0 0 6px; font-size: 22px; }}
    .sub {{ color: var(--muted); font-size: 13px; margin-bottom: 16px; }}
    .pill {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 11px; font-weight: 700;
             background: rgba(251, 191, 36, 0.16); color: var(--warn); border: 1px solid rgba(251, 191, 36, 0.35); margin-right: 8px; }}
    .layout {{ display: grid; grid-template-columns: 340px 1fr; gap: 18px; align-items: start; }}
    @media (max-width: 960px) {{ .layout {{ grid-template-columns: 1fr; }} }}
    .panel {{ background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 16px; }}
    label {{ display: block; font-size: 12px; color: var(--muted); margin: 10px 0 4px; }}
    select, input[type="range"] {{ width: 100%; padding: 8px; border-radius: 8px; border: 1px solid var(--border); background: #0b1220; color: var(--text); font-size: 13px; }}
    .btns {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; margin-top: 12px; }}
    button {{ padding: 9px 12px; border-radius: 8px; border: 1px solid var(--border); background: #26354d; color: var(--text); font-weight: 600; cursor: pointer; font-size: 13px; }}
    button:hover {{ background: #334869; }}
    button.primary {{ background: #0284c7; border-color: #38bdf8; }}
    .stage-wrap {{ position: relative; min-height: 560px; border-radius: 12px; border: 1px solid var(--border); overflow: hidden; display: flex; flex-direction: column; align-items: center; justify-content: flex-end; padding-bottom: 34px; }}
    .bg-checker {{ background-image: linear-gradient(45deg, #cbd5e1 25%, transparent 25%), linear-gradient(-45deg, #cbd5e1 25%, transparent 25%), linear-gradient(45deg, transparent 75%, #cbd5e1 75%), linear-gradient(-45deg, transparent 75%, #cbd5e1 75%); background-size: 24px 24px; background-position: 0 0, 0 12px, 12px -12px, -12px 0; background-color: #f1f5f9; }}
    .bg-white {{ background: #ffffff; }}
    .bg-dark {{ background: #1e293b; }}
    .bg-forest {{ background: linear-gradient(180deg, #dff3e4 0%, #c9e8d0 74%, #6a9b5e 74%, #527e49 100%); }}
    .stage-svg-holder {{ display: flex; align-items: flex-end; justify-content: center; transform-origin: bottom center; transition: transform 0.12s ease-out; }}
    .ground-guide {{ position: absolute; left: 0; right: 0; bottom: 34px; height: 2px; background: rgba(16, 185, 129, 0.55); pointer-events: none; }}
    .stage-hud {{ position: absolute; top: 10px; left: 12px; right: 12px; display: flex; justify-content: space-between; font-size: 12px; background: rgba(15, 23, 42, 0.78); padding: 6px 10px; border-radius: 8px; color: #e2e8f0; }}
    .voices {{ margin-top: 18px; display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 12px; }}
    .vcard {{ background: #0f172a; border: 1px solid var(--border); border-radius: 10px; padding: 12px; font-size: 12px; }}
    .vcard h4 {{ margin: 0 0 6px; font-size: 13px; color: var(--accent); }}
    audio {{ width: 100%; margin-top: 8px; height: 32px; }}
  </style>
</head>
<body>
<div class="wrap">
  <h1>Panchatantra Phase 2A — Animation, Expression &amp; Voice Review Gallery</h1>
  <div class="sub">
    <span class="pill">STATUS: PENDING VISUAL &amp; VOICE REVIEW</span>
    Inspect hierarchical joint motion, ground alignment, 8 facial expressions, 6 mouth visemes, relative 1080p scale, and candidate voices before Phase 2B approval.
  </div>

  <div class="layout">
    <div class="panel">
      <label for="charSel">Character</label>
      <select id="charSel">
        <option value="gajju_elephant">Gajju the Young Indian Elephant (quadruped)</option>
        <option value="chikki_squirrel">Chikki the Indian Palm Squirrel (small mammal)</option>
      </select>

      <label for="emoSel">Facial Expression (8 standard)</label>
      <select id="emoSel"></select>

      <label for="animSel">Animation Movement</label>
      <select id="animSel"></select>

      <label for="bgSel">Stage Background</label>
      <select id="bgSel">
        <option value="bg-checker">Transparent Checkerboard</option>
        <option value="bg-white">Pure White (#FFFFFF)</option>
        <option value="bg-dark">Dark Slate (#1E293B)</option>
        <option value="bg-forest">Forest Ground Stage (1080p Ground Guide)</option>
      </select>

      <label for="speedSel">Playback Speed</label>
      <select id="speedSel">
        <option value="0.5">0.5x (Slow Inspect)</option>
        <option value="1" selected>1.0x (Normal)</option>
        <option value="1.5">1.5x (Fast)</option>
        <option value="2">2.0x (Double)</option>
      </select>

      <label for="scaleSlider">Character Scale Multiplier: <span id="scaleVal">1.00x</span></label>
      <input id="scaleSlider" type="range" min="0.45" max="1.45" step="0.05" value="1.00" />

      <div class="btns">
        <button id="playBtn" class="primary">Pause</button>
        <button id="restartBtn">Restart</button>
      </div>

      <div style="margin-top:12px; font-size:12px; color:var(--muted); line-height:1.5;">
        <div>Stage height @ 1080p: <strong id="stageHInfo">700 px</strong></div>
        <div>Current viseme: <strong id="visemeInfo">—</strong></div>
        <div>Sim time: <strong id="timeInfo">0.00 s</strong></div>
      </div>
    </div>

    <div>
      <div id="stageWrap" class="stage-wrap bg-checker">
        <div class="stage-hud">
          <span id="hudLeft">gajju_elephant | idle | neutral</span>
          <span id="hudRight">Ground anchored</span>
        </div>
        <div class="ground-guide" title="Stage ground plane"></div>
        <div id="svgHolder" class="stage-svg-holder"></div>
      </div>

      <div class="panel" style="margin-top:16px;">
        <h3 style="margin:0 0 6px; font-size:15px;">Candidate Voice Profiles (English &amp; Telugu — Pending Approval)</h3>
        <div class="sub" style="margin-bottom:10px;" id="voiceStatusNote"></div>
        <div class="voices" id="voiceCards"></div>
      </div>
    </div>
  </div>
</div>

<script>
const CHARACTERS = {json.dumps(characters_payload)};
const VOICE_DATA = {json.dumps({"candidates": voice_cards_data, "notes": voices_data.get("notes", ""), "online": voices_data.get("edge_tts_online_reachable", False)})};
const EMOTIONS = {json.dumps(list(STANDARD_ANIMAL_EMOTIONS))};
const SVG_NS = "http://www.w3.org/2000/svg";

const charSel = document.getElementById("charSel");
const emoSel = document.getElementById("emoSel");
const animSel = document.getElementById("animSel");
const bgSel = document.getElementById("bgSel");
const speedSel = document.getElementById("speedSel");
const scaleSlider = document.getElementById("scaleSlider");
const scaleVal = document.getElementById("scaleVal");
const playBtn = document.getElementById("playBtn");
const restartBtn = document.getElementById("restartBtn");
const stageWrap = document.getElementById("stageWrap");
const svgHolder = document.getElementById("svgHolder");
const hudLeft = document.getElementById("hudLeft");
const stageHInfo = document.getElementById("stageHInfo");
const visemeInfo = document.getElementById("visemeInfo");
const timeInfo = document.getElementById("timeInfo");

EMOTIONS.forEach(e => {{
  const opt = document.createElement("option");
  opt.value = e;
  opt.textContent = e;
  emoSel.appendChild(opt);
}});

let playing = true;
let simTime = 0;
let lastTs = null;

function clampRot(meta, partId, angle) {{
  const lim = (meta.rotation_limits || {{}})[partId];
  if (!lim) return angle;
  return Math.max(lim.min_deg, Math.min(lim.max_deg, angle));
}}

function setPartTransform(svgEl, meta, partId, tr) {{
  const el = svgEl.querySelector("#" + CSS.escape(partId));
  if (!el) return;
  const rot = clampRot(meta, partId, tr.rotation || 0);
  const tx = tr.translate_x || 0;
  const ty = Math.min(0, tr.translate_y || 0);
  const sx = tr.scale_x ?? 1;
  const sy = tr.scale_y ?? 1;
  const pv = (meta.joint_pivots || {{}})[partId] || meta.ground_alignment;
  const px = pv.x !== undefined ? pv.x : pv.anchor_x;
  const py = pv.y !== undefined ? pv.y : pv.ground_y;
  el.setAttribute("transform", `translate(${{tx}} ${{ty}}) rotate(${{rot}} ${{px}} ${{py}}) translate(${{px}} ${{py}}) scale(${{sx}} ${{sy}}) translate(${{-px}} ${{-py}})`);
}}

function applyViseme(svgEl, charObj, viseme) {{
  const mouth = svgEl.querySelector("#mouth");
  if (!mouth || !viseme) return;
  mouth.innerHTML = "";
  const items = (charObj.visemes || {{}})[viseme] || [];
  for (const item of items) {{
    const node = document.createElementNS(SVG_NS, item.tag);
    for (const [k, v] of Object.entries(item.attrs || {{}})) node.setAttribute(k, v);
    mouth.appendChild(node);
  }}
}}

function computeState(meta, anim, t) {{
  const cat = meta.character_category;
  const wrap = meta.body_wrapper_id;
  const parts = {{}};
  const set = (p, o) => parts[p] = o;
  const breath = Math.sin(t * 2.2) * 0.015;
  let eyeOpen = 1.0;
  const period = anim === "blinking" ? 1.6 : 3.2;
  const ph = t % period;
  if (ph < 0.08) eyeOpen = Math.max(0.08, 1 - (ph / 0.08) * 0.92);
  else if (ph < 0.16) eyeOpen = 0.08 + ((ph - 0.08) / 0.08) * 0.92;

  const visSeq = ["closed", "open", "wide", "rounded", "narrow", "open", "neutral", "wide"];
  let viseme = anim === "talking" ? visSeq[Math.floor(t * 6.5) % visSeq.length] : null;
  let shadowSx = 1.0;

  if (anim === "idle") {{
    set("body", {{scale_y: 1 + breath}});
    set("head", {{rotation: Math.sin(t * 1.4) * 2.2}});
    set("tail", {{rotation: Math.sin(t * 2.0) * 6.0}});
    if (cat === "quadruped") {{
      set("left_ear", {{rotation: Math.sin(t * 1.6) * 3.5}});
      set("right_ear", {{rotation: -Math.sin(t * 1.6) * 2.5}});
      set("trunk_base", {{rotation: Math.sin(t * 1.5) * 4.5}});
      set("trunk_mid", {{rotation: Math.sin(t * 1.5 - 0.5) * 5.0}});
      set("trunk_tip", {{rotation: Math.sin(t * 1.5 - 1.0) * 6.0}});
    }} else {{
      set("tail_tip", {{rotation: Math.sin(t * 2.2 - 0.5) * 6.5}});
      set("right_foreleg", {{rotation: Math.sin(t * 1.8) * 3.0}});
      set("left_foreleg", {{rotation: -Math.sin(t * 1.8) * 2.5}});
    }}
  }} else if (anim === "blinking") {{
    set("body", {{scale_y: 1 + breath * 0.8}});
    set("head", {{rotation: Math.sin(t * 1.2) * 1.5}});
  }} else if (anim === "talking") {{
    set("body", {{scale_y: 1 + breath}});
    set("head", {{rotation: Math.sin(t * 4.2) * 4.2}});
    set("tail", {{rotation: Math.sin(t * 2.8) * 6.0}});
    if (cat === "quadruped") {{
      set("left_ear", {{rotation: Math.sin(t * 3.2) * 5.5}});
      set("trunk_base", {{rotation: -5 + Math.sin(t * 3.6) * 5.5}});
      set("trunk_mid", {{rotation: Math.sin(t * 3.6 - 0.4) * 6.0}});
      set("trunk_tip", {{rotation: Math.sin(t * 3.6 - 0.8) * 7.0}});
    }} else {{
      set("tail_tip", {{rotation: Math.sin(t * 3.2 - 0.5) * 8.0}});
      set("right_foreleg", {{rotation: -14 + Math.sin(t * 5.2) * 10.0}});
      set("right_paw", {{rotation: Math.sin(t * 5.2 - 0.4) * 12.0}});
      set("left_foreleg", {{rotation: -8 + Math.cos(t * 4.6) * 7.0}});
    }}
  }} else if (anim === "walking" || anim === "running") {{
    const isRun = anim === "running";
    const freq = isRun ? 9.5 : 5.2;
    const amp = isRun ? 22 : 14;
    const bob = isRun ? 10 : 4.5;
    const s = Math.sin(t * freq);
    const by = -Math.abs(Math.cos(t * freq)) * bob;
    shadowSx = Math.max(0.84, 1 - Math.abs(by) * 0.012);
    set(wrap, {{translate_y: by}});
    set("head", {{rotation: s * (isRun ? 4.5 : 2.5)}});
    set("tail", {{rotation: s * (isRun ? 14 : 8)}});
    if (cat === "quadruped") {{
      set("front_right_leg", {{rotation: s * amp}});
      set("back_left_leg", {{rotation: s * amp}});
      set("front_left_leg", {{rotation: -s * amp}});
      set("back_right_leg", {{rotation: -s * amp}});
      set("left_ear", {{rotation: Math.abs(s) * (isRun ? 10 : 5.5)}});
      set("trunk_base", {{rotation: s * 7}});
      set("trunk_mid", {{rotation: Math.sin(t * freq - 0.5) * 8}});
      set("trunk_tip", {{rotation: Math.sin(t * freq - 1.0) * 10}});
    }} else {{
      set("right_hindleg", {{rotation: s * amp}});
      set("left_hindleg", {{rotation: -s * amp}});
      set("right_foreleg", {{rotation: -s * amp * 0.9}});
      set("left_foreleg", {{rotation: s * amp * 0.85}});
      set("tail_tip", {{rotation: Math.sin(t * freq - 0.6) * 12}});
    }}
  }} else if (anim === "head_nodding") {{
    set("head", {{rotation: -3 + Math.sin(t * 4.4) * 9}});
    set("left_ear", {{rotation: Math.sin(t * 4.4 - 0.3) * 6}});
    set("trunk_base", {{rotation: Math.sin(t * 4.4 - 0.4) * 6.5}});
  }} else if (anim === "ear_movement") {{
    const fl = Math.sin(t * 5.5);
    set("left_ear", {{rotation: 4 + fl * 15}});
    set("right_ear", {{rotation: -4 - fl * 12}});
    set("head", {{rotation: fl * 2.5}});
  }} else if (anim === "trunk_movement") {{
    set("head", {{rotation: -4 + Math.sin(t * 2.4) * 3.5}});
    set("trunk_base", {{rotation: -14 + Math.sin(t * 3.2) * 16}});
    set("trunk_mid", {{rotation: -10 + Math.sin(t * 3.2 - 0.55) * 18}});
    set("trunk_tip", {{rotation: -8 + Math.sin(t * 3.2 - 1.1) * 20}});
  }} else if (anim === "tail_movement") {{
    if (cat === "quadruped") set("tail", {{rotation: Math.sin(t * 5.0) * 18}});
    else {{
      set("tail", {{rotation: Math.sin(t * 4.6) * 13}});
      set("tail_tip", {{rotation: Math.sin(t * 4.6 - 0.7) * 15}});
    }}
  }} else if (anim === "happy_reaction") {{
    const bounce = -Math.abs(Math.sin(t * 6)) * (cat === "small_mammal" ? 20 : 12);
    shadowSx = Math.max(0.76, 1 + bounce * 0.008);
    set(wrap, {{translate_y: bounce}});
    set("head", {{rotation: Math.sin(t * 6) * 6.5}});
    set("tail", {{rotation: Math.sin(t * 7.5) * 14}});
    if (cat === "quadruped") {{
      set("left_ear", {{rotation: 6 + Math.sin(t * 7) * 11}});
      set("trunk_base", {{rotation: -18 + Math.sin(t * 6) * 9}});
      set("trunk_mid", {{rotation: -14 + Math.sin(t * 6 - 0.4) * 10}});
    }} else {{
      set("right_foreleg", {{rotation: -26 + Math.sin(t * 7) * 10}});
      set("left_foreleg", {{rotation: -20 - Math.sin(t * 7) * 10}});
    }}
  }} else if (anim === "jumping") {{
    const arc = Math.max(0, Math.sin(t * 4.2));
    const ty = -Math.pow(arc, 0.85) * 64;
    shadowSx = Math.max(0.65, 1 - (Math.abs(ty) / 64) * 0.32);
    set(wrap, {{translate_y: ty}});
    set("right_hindleg", {{rotation: 18 * arc - 6}});
    set("left_hindleg", {{rotation: 14 * arc - 6}});
    set("right_foreleg", {{rotation: -32 * arc}});
    set("left_foreleg", {{rotation: -24 * arc}});
    set("tail", {{rotation: -10 + arc * 18}});
  }} else if (anim === "thinking") {{
    const sw = Math.sin(t * 2.2);
    set("head", {{rotation: -10 + sw * 3}});
    set("right_foreleg", {{rotation: -34 + sw * 3}});
    set("right_paw", {{rotation: -20 + sw * 5}});
    set("tail", {{rotation: 6 + sw * 5}});
  }} else if (anim === "paw_gestures") {{
    const g = Math.sin(t * 4.6);
    set("head", {{rotation: g * 4.5}});
    set("right_foreleg", {{rotation: -18 + g * 18}});
    set("right_paw", {{rotation: -8 + Math.sin(t * 4.6 - 0.4) * 16}});
    set("left_foreleg", {{rotation: -10 - g * 12}});
  }}
  return {{parts, eyeOpen, viseme, shadowSx}};
}}

function refreshCharacterSetup() {{
  const cid = charSel.value;
  const ch = CHARACTERS[cid];
  const prevAnim = animSel.value;
  animSel.innerHTML = "";
  ch.metadata.supported_movements.forEach(m => {{
    const opt = document.createElement("option");
    opt.value = m;
    opt.textContent = m;
    animSel.appendChild(opt);
  }});
  if (ch.metadata.supported_movements.includes(prevAnim)) animSel.value = prevAnim;
  rebuildSvgDom();
  updateScaleDisplay();
}}

function rebuildSvgDom() {{
  const cid = charSel.value;
  const emo = emoSel.value;
  const ch = CHARACTERS[cid];
  svgHolder.innerHTML = ch.emotion_svgs[emo] || ch.base_svg;
  const svgEl = svgHolder.querySelector("svg");
  if (svgEl) {{
    const targetH = ch.metadata.target_stage_height_px || 480;
    const displayH = Math.round(targetH * 0.56);
    svgEl.style.height = displayH + "px";
    svgEl.style.width = "auto";
  }}
}}

function updateScaleDisplay() {{
  const ch = CHARACTERS[charSel.value];
  const sc = parseFloat(scaleSlider.value);
  scaleVal.textContent = sc.toFixed(2) + "x";
  svgHolder.style.transform = `scale(${{sc}})`;
  const targetH = Math.round((ch.metadata.target_stage_height_px || 480) * sc);
  stageHInfo.textContent = targetH + " px";
}}

function renderFrame(t) {{
  const cid = charSel.value;
  const emo = emoSel.value;
  const anim = animSel.value;
  const ch = CHARACTERS[cid];
  const svgEl = svgHolder.querySelector("svg");
  if (!svgEl) return;

  // Reset all movable ids
  Object.keys(ch.metadata.joint_pivots || {{}}).forEach(pid => {{
    const el = svgEl.querySelector("#" + CSS.escape(pid));
    if (el) el.removeAttribute("transform");
  }});
  const wrapEl = svgEl.querySelector("#" + CSS.escape(ch.metadata.body_wrapper_id));
  if (wrapEl) wrapEl.removeAttribute("transform");
  const shEl = svgEl.querySelector("#ground_shadow");
  if (shEl) shEl.removeAttribute("transform");

  const st = computeState(ch.metadata, anim, t);
  for (const [pid, tr] of Object.entries(st.parts)) {{
    setPartTransform(svgEl, ch.metadata, pid, tr);
  }}
  if (shEl && Math.abs(st.shadowSx - 1) > 1e-3) {{
    const ga = ch.metadata.ground_alignment;
    shEl.setAttribute("transform", `translate(${{ga.anchor_x}} ${{ga.ground_y}}) scale(${{st.shadowSx}} ${{st.shadowSx}}) translate(${{-ga.anchor_x}} ${{-ga.ground_y}})`);
  }}
  if (Math.abs(st.eyeOpen - 1) > 1e-3) {{
    const by = ch.metadata.eye_config.blink_pivot_y;
    ["left_eye", "right_eye"].forEach(eid => {{
      const ee = svgEl.querySelector("#" + eid);
      if (ee) ee.setAttribute("transform", `translate(0 ${{by}}) scale(1 ${{st.eyeOpen.toFixed(3)}}) translate(0 ${{-by}})`);
    }});
  }}
  if (st.viseme) applyViseme(svgEl, ch, st.viseme);

  hudLeft.textContent = `${{cid}} | ${{anim}} | ${{emo}}`;
  visemeInfo.textContent = st.viseme || "(expression)";
  timeInfo.textContent = t.toFixed(2) + " s";
}}

function tick(ts) {{
  if (lastTs === null) lastTs = ts;
  const dt = Math.min(0.05, (ts - lastTs) / 1000);
  lastTs = ts;
  if (playing) simTime += dt * parseFloat(speedSel.value);
  renderFrame(simTime);
  requestAnimationFrame(tick);
}}

charSel.addEventListener("change", refreshCharacterSetup);
emoSel.addEventListener("change", rebuildSvgDom);
animSel.addEventListener("change", () => {{ simTime = 0; }});
bgSel.addEventListener("change", () => {{
  stageWrap.className = "stage-wrap " + bgSel.value;
}});
scaleSlider.addEventListener("input", updateScaleDisplay);
playBtn.addEventListener("click", () => {{
  playing = !playing;
  playBtn.textContent = playing ? "Pause" : "Play";
}});
restartBtn.addEventListener("click", () => {{ simTime = 0; renderFrame(0); }});

// Populate candidate voice section
document.getElementById("voiceStatusNote").textContent = VOICE_DATA.notes || "";
const vGrid = document.getElementById("voiceCards");
VOICE_DATA.candidates.forEach(v => {{
  const d = document.createElement("div");
  d.className = "vcard";
  const audioHtml = v.audio_rel
    ? `<audio controls preload="metadata" data-profile="${{v.voice_profile_id}}">
         <source src="${{v.audio_rel}}" type="audio/mpeg" />
         Audio playback not supported.
       </audio>
       <div class="audio-status" style="margin-top:4px;font-size:11px;color:#94a3b8;">Loading audio metadata...</div>`
    : `<div style="margin-top:8px;color:#fbbf24;">Audio sample unavailable offline — configured candidate ready for online synthesis.</div>`;
  d.innerHTML = `<h4>${{v.voice_profile_id}} (${{v.language.toUpperCase()}})</h4>
    <div><strong>Voice:</strong> ${{v.voice_id}} | <strong>Rate:</strong> ${{v.speaking_rate}} | <strong>Pitch:</strong> ${{v.pitch}}</div>
    <div style="color:#94a3b8;margin-top:3px;">${{v.voice_personality}}</div>
    <div style="margin-top:4px;font-style:italic;">"${{v.sample_text}}"</div>
    ${{audioHtml}}`;
  vGrid.appendChild(d);
  const ae = d.querySelector("audio");
  const se = d.querySelector("source");
  const st = d.querySelector(".audio-status");
  if (ae && st) {{
    ae.addEventListener("loadedmetadata", () => {{
      if (ae.duration > 0) {{ st.style.color = "#4ade80"; st.textContent = `Ready (${{ae.duration.toFixed(2)}} s)`; }}
    }});
    ae.addEventListener("error", () => {{
      const code = ae.error ? ae.error.code : "unknown";
      st.style.color = "#fca5a5";
      st.textContent = `Audio error (${{code}}): failed to load ${{v.audio_rel}}`;
    }});
    if (se) {{
      se.addEventListener("error", () => {{
        st.style.color = "#fca5a5";
        st.textContent = `Audio source not found: ${{v.audio_rel}}`;
      }});
    }}
  }}
}});

refreshCharacterSetup();
requestAnimationFrame(tick);
</script>
</body>
</html>"""

    out_html = PREVIEWS_DIR / "character_animation_gallery.html"
    out_html.write_text(html, encoding="utf-8")
    return out_html


if __name__ == "__main__":
    pose_info = render_pose_sheets()
    gallery_path = build_character_animation_gallery()
    print(json.dumps({**pose_info, "character_animation_gallery": gallery_path.relative_to(ROOT).as_posix()}, indent=2))
