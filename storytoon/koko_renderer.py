"""Resumable Full HD 1920x1080 30 FPS Studio & MP4 Renderer for 'Koko and the Mango Promise'."""

from __future__ import annotations

import base64
import http.server
import json
import os
import re
import socketserver
import subprocess
import tempfile
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat
from playwright.sync_api import sync_playwright

from storytoon.animal_expressions import _mouth_svg_elements
from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import STANDARD_ANIMAL_EMOTIONS, STANDARD_MOUTH_SHAPES
from storytoon.background_animation import load_background
from storytoon.frame_renderer import validate_png
from storytoon.koko_story_builder import KOKO_OUT_DIR
from storytoon.panchatantra_phase5_validator import RENDER_CONFIG, inspect_mp4_comprehensive
from storytoon.panchatantra_prop_assets import PROP_DEFINITIONS, load_prop_svg
from storytoon.scene_video_encoder import validate_video
from storytoon.video_config import get_ffmpeg

ROOT_DIR = Path(__file__).resolve().parent.parent
CHARS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "characters"
PROPS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "props"


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def generate_koko_studio_html(timelines: dict[str, dict[str, Any]]) -> Path:
    """Build standalone interactive + Playwright 30 FPS studio HTML for all 4 roles & 8 scenes."""
    out_html = KOKO_OUT_DIR / "koko_studio.html"

    chars_payload: dict[str, Any] = {}
    for cid in ("gajju_elephant", "chikki_squirrel", "koko_monkey"):
        rig = AnimalCharacterRig(CHARS_DIR / cid)
        expr_svgs: dict[str, str] = {}
        for emo in list(STANDARD_ANIMAL_EMOTIONS) + ["selfish"]:
            ep = CHARS_DIR / cid / "expressions" / f"{emo}.svg"
            if ep.is_file():
                expr_svgs[emo] = _strip_xml_decl(ep.read_text(encoding="utf-8"))
        visemes = {
            vis: [{"tag": tag, "attrs": attrs} for tag, attrs in _mouth_svg_elements(rig.metadata["mouth_config"], vis)]
            for vis in STANDARD_MOUTH_SHAPES
        }
        chars_payload[cid] = {
            "metadata": rig.metadata,
            "base_svg": _strip_xml_decl(rig.source_svg.read_text(encoding="utf-8")),
            "emotion_svgs": expr_svgs,
            "visemes": visemes,
        }

    bg_payload: dict[str, str] = {}
    for bid in ("forest_pathway", "enchanted_forest_clearing"):
        bg_root, _ = load_background(bid)
        bg_payload[bid] = _strip_xml_decl(ET.tostring(bg_root, encoding="unicode"))

    tree_meta = json.loads((PROPS_DIR / "mango_tree" / "prop.json").read_text(encoding="utf-8"))
    tree_states = {
        st: _strip_xml_decl((PROPS_DIR / "mango_tree" / f"{st}.svg").read_text(encoding="utf-8"))
        for st in tree_meta["states"]
    }
    mango_meta = next(p for p in PROP_DEFINITIONS if p["prop_id"] == "mango_fruit")
    mango_svg = _strip_xml_decl(load_prop_svg("mango_fruit", "normal"))

    props_payload = {
        "mango_tree": {"ground_anchor": tree_meta["ground_anchor"], "states": tree_states},
        "mango_fruit": {"ground_anchor": mango_meta["ground_anchor"], "svg": mango_svg},
    }

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Koko and the Mango Promise — Studio</title>
<style>
  html, body {{
    margin: 0; padding: 0; width: 1920px; height: 1080px;
    background: #0b1220; overflow: hidden;
    font-family: "Noto Sans Telugu", "Nirmala UI", "Segoe UI", Arial, sans-serif;
  }}
  #storyStageContainer {{
    position: relative; width: 1920px; height: 1080px; overflow: hidden;
  }}
  #stageRootSvg {{ width: 1920px; height: 1080px; display: block; }}
  #titleBanner {{
    position: absolute; top: 44px; left: 50%; transform: translateX(-50%);
    background: rgba(15, 23, 42, 0.80); border: 2px solid rgba(251, 191, 36, 0.72);
    border-radius: 22px; padding: 16px 42px; text-align: center;
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.35); pointer-events: none;
  }}
  #titleBanner h1 {{ margin: 0; font-size: 46px; color: #fde68a; }}
  #titleBanner p {{ margin: 6px 0 0; font-size: 22px; color: #e2e8f0; }}
  #moralBanner {{
    position: absolute; top: 38px; left: 50%; transform: translateX(-50%);
    background: rgba(20, 83, 45, 0.88); border: 2px solid #fbbf24;
    border-radius: 999px; padding: 12px 36px; font-size: 28px; font-weight: 700;
    color: #fef3c7; display: none; pointer-events: none;
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.32);
  }}
  #subtitleBox {{
    position: absolute; left: 50%; bottom: 32px; transform: translateX(-50%);
    max-width: 1520px; padding: 16px 34px; border-radius: 18px;
    background: rgba(12, 18, 30, 0.85); border: 1.5px solid rgba(255, 255, 255, 0.18);
    color: #ffffff; font-size: 35px; line-height: 1.42; font-weight: 600;
    text-align: center; text-shadow: 0 2px 6px rgba(0, 0, 0, 0.65);
    pointer-events: none; display: none;
  }}
  .spk-badge {{
    display: inline-block; font-size: 21px; font-weight: 700;
    padding: 3px 13px; border-radius: 999px; margin-right: 12px; vertical-align: middle;
  }}
</style>
</head>
<body>
<div id="storyStageContainer">
  <svg id="stageRootSvg" viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg"></svg>
  <div id="titleBanner"><h1 id="titleText"></h1><p id="titleSub"></p></div>
  <div id="moralBanner"></div>
  <div id="subtitleBox"><span id="spkBadge" class="spk-badge"></span><span id="subText"></span></div>
</div>

<script>
const SVG_NS = "http://www.w3.org/2000/svg";
const CHARS = {json.dumps(chars_payload, ensure_ascii=False)};
const BGS = {json.dumps(bg_payload, ensure_ascii=False)};
const PROPS = {json.dumps(props_payload, ensure_ascii=False)};
const TIMELINES = {json.dumps(timelines, ensure_ascii=False)};

let curBg = null;
let curLang = null;
let curExpr = {{ gajju_elephant: null, chikki_squirrel: null, koko_monkey: null }};
let curTreeState = null;

function prefixIds(node, prefix) {{
  if (node.nodeType !== 1) return;
  if (node.hasAttribute('id')) node.setAttribute('id', prefix + node.getAttribute('id'));
  for (const attr of ['clip-path', 'fill', 'stroke']) {{
    const val = node.getAttribute(attr);
    if (val && val.includes('url(#')) {{
      node.setAttribute(attr, val.replace(/url\\(#([^)]+)\\)/g, (_, id) => `url(#${{prefix}}${{id}})`));
    }}
  }}
  if (node.hasAttribute('href')) {{
    const href = node.getAttribute('href');
    if (href && href.startsWith('#')) node.setAttribute('href', '#' + prefix + href.slice(1));
  }}
  Array.from(node.children).forEach(ch => prefixIds(ch, prefix));
}}

function ensureBackgroundMounted(bgId, lang) {{
  if (curBg === bgId && curLang === lang) return;
  const root = document.getElementById('stageRootSvg');
  const raw = BGS[bgId] || BGS['enchanted_forest_clearing'];
  const doc = new DOMParser().parseFromString(raw, 'image/svg+xml');
  root.innerHTML = '';
  Array.from(doc.documentElement.children).forEach(ch => root.appendChild(document.importNode(ch, true)));

  const camRig = root.querySelector('#camera_rig') || root;
  const treeLayer = document.createElementNS(SVG_NS, 'g');
  treeLayer.setAttribute('id', 'koko_tree_layer');
  const charLayer = document.createElementNS(SVG_NS, 'g');
  charLayer.setAttribute('id', 'koko_char_layer');
  const mangoLayer = document.createElementNS(SVG_NS, 'g');
  mangoLayer.setAttribute('id', 'koko_mango_layer');

  const anchorBefore = camRig.querySelector('#lighting') || camRig.querySelector('#foreground');
  if (anchorBefore) {{
    camRig.insertBefore(treeLayer, anchorBefore);
    camRig.insertBefore(charLayer, anchorBefore);
    camRig.insertBefore(mangoLayer, anchorBefore);
  }} else {{
    camRig.appendChild(treeLayer);
    camRig.appendChild(charLayer);
    camRig.appendChild(mangoLayer);
  }}

  // Order ensures Koko sits nicely near/on tree while Gajju & Chikki sit clearly in foreground
  for (const cid of ['gajju_elephant', 'koko_monkey', 'chikki_squirrel']) {{
    const g = document.createElementNS(SVG_NS, 'g');
    g.setAttribute('id', 'placed_' + cid);
    charLayer.appendChild(g);
    curExpr[cid] = null;
    mountChar(cid, 'neutral');
  }}

  // Pool of 6 reusable ripe mango_fruit nodes
  const mDoc = new DOMParser().parseFromString(PROPS['mango_fruit'].svg, 'image/svg+xml');
  for (let i = 0; i < 6; i++) {{
    const mg = document.createElementNS(SVG_NS, 'g');
    mg.setAttribute('id', 'koko_mango_' + i);
    mg.style.display = 'none';
    Array.from(mDoc.documentElement.children).forEach(ch => {{
      const imp = document.importNode(ch, true);
      prefixIds(imp, 'mf' + i + '_');
      mg.appendChild(imp);
    }});
    mangoLayer.appendChild(mg);
  }}

  curTreeState = null;
  curBg = bgId;
  curLang = lang;

  const tl = TIMELINES[lang];
  document.getElementById('titleText').textContent = tl.title;
  document.getElementById('titleSub').textContent = tl.moral;
  document.getElementById('moralBanner').textContent = tl.moral;
}}

function mountChar(cid, expr) {{
  if (curExpr[cid] === expr) return;
  const box = document.getElementById('placed_' + cid);
  if (!box) return;
  const ch = CHARS[cid];
  const xmlTxt = (ch.emotion_svgs && ch.emotion_svgs[expr]) || (ch.emotion_svgs && ch.emotion_svgs['neutral']) || ch.base_svg;
  const doc = new DOMParser().parseFromString(xmlTxt, 'image/svg+xml');
  box.innerHTML = '';
  Array.from(doc.documentElement.children).forEach(node => {{
    const imp = document.importNode(node, true);
    prefixIds(imp, cid + '_');
    box.appendChild(imp);
  }});
  curExpr[cid] = expr;
}}

function qJoint(box, cid, pid) {{
  return box.querySelector('#' + CSS.escape(cid + '_' + pid));
}}

function applyCharPose(cid, fChar) {{
  const box = document.getElementById('placed_' + cid);
  if (!box) return;
  if (!fChar || !fChar.visible) {{
    box.style.display = 'none';
    return;
  }}
  box.style.display = '';
  const meta = CHARS[cid].metadata;
  const ga = meta.ground_alignment;
  mountChar(cid, fChar.emotion);

  const sign = fChar.facing === 'left' ? -1 : 1;
  const wx = fChar.x + fChar.body_dx;
  const wy = fChar.y + fChar.body_dy;
  const sx = sign * fChar.scale;
  const sy = fChar.scale;
  const rotPart = Math.abs(fChar.tilt_deg) > 0.01 ? ` rotate(${{fChar.tilt_deg.toFixed(2)}})` : '';
  box.setAttribute('transform', `translate(${{wx.toFixed(2)}} ${{wy.toFixed(2)}})${{rotPart}} scale(${{sx.toFixed(4)}} ${{sy.toFixed(4)}}) translate(${{-ga.anchor_x}} ${{-ga.ground_y}})`);

  const pivots = meta.joint_pivots || {{}};
  for (const [pid, deg] of Object.entries(fChar.joint_rotations || {{}})) {{
    const el = qJoint(box, cid, pid);
    if (!el) continue;
    const pv = pivots[pid] || ga;
    const px = pv.x !== undefined ? pv.x : pv.anchor_x;
    const py = pv.y !== undefined ? pv.y : pv.ground_y;
    el.setAttribute('transform', `rotate(${{Number(deg).toFixed(2)}} ${{px}} ${{py}})`);
  }}

  const eyesEl = qJoint(box, cid, 'eyes');
  if (eyesEl) {{
    const ep = pivots['eyes'] || {{ x: ga.anchor_x, y: ga.ground_y - 250 }};
    const gx = (fChar.gaze && fChar.gaze[0]) || 0;
    const gy = (fChar.gaze && fChar.gaze[1]) || 0;
    if (fChar.blink) {{
      eyesEl.setAttribute('transform', `translate(${{ep.x}} ${{ep.y}}) scale(1 0.14) translate(${{-ep.x}} ${{-ep.y}})`);
    }} else {{
      eyesEl.setAttribute('transform', `translate(${{gx.toFixed(2)}} ${{gy.toFixed(2)}})`);
    }}
  }}

  const mouthEl = qJoint(box, cid, 'mouth');
  if (mouthEl) {{
    mouthEl.innerHTML = '';
    const vEls = (CHARS[cid].visemes || {{}})[fChar.viseme] || (CHARS[cid].visemes || {{}})['closed'] || [];
    vEls.forEach(item => {{
      const node = document.createElementNS(SVG_NS, item.tag);
      Object.entries(item.attrs || {{}}).forEach(([k, v]) => node.setAttribute(k, v));
      mouthEl.appendChild(node);
    }});
  }}
}}

function renderFrameObj(lang, f) {{
  ensureBackgroundMounted(f.background_id, lang);
  const root = document.getElementById('stageRootSvg');
  const camRig = root.querySelector('#camera_rig');
  if (camRig) {{
    const z = f.camera.zoom || 1.0;
    const px = f.camera.pan_x || 0;
    const py = f.camera.pan_y || 0;
    camRig.setAttribute('transform', `translate(960 540) scale(${{z.toFixed(4)}}) translate(${{(-960 + px).toFixed(2)}} ${{(-540 + py).toFixed(2)}})`);
  }}

  // Mango Tree mount/state update
  const treeLayer = document.getElementById('koko_tree_layer');
  if (!f.tree || !f.tree.visible) {{
    treeLayer.style.display = 'none';
  }} else {{
    treeLayer.style.display = '';
    if (curTreeState !== f.tree.state) {{
      const rawT = PROPS['mango_tree'].states[f.tree.state] || PROPS['mango_tree'].states['full_of_mangoes'];
      const tDoc = new DOMParser().parseFromString(rawT, 'image/svg+xml');
      treeLayer.innerHTML = '';
      Array.from(tDoc.documentElement.children).forEach(ch => {{
        const imp = document.importNode(ch, true);
        prefixIds(imp, 'mt_');
        treeLayer.appendChild(imp);
      }});
      curTreeState = f.tree.state;
    }}
    const ta = PROPS['mango_tree'].ground_anchor;
    treeLayer.setAttribute('transform', `translate(${{f.tree.x}} ${{f.tree.y}}) scale(1.06) translate(${{-ta.x}} ${{-ta.y}})`);
  }}

  for (const cid of ['gajju_elephant', 'chikki_squirrel', 'koko_monkey']) {{
    applyCharPose(cid, f.characters[cid]);
  }}

  // Loose/held mangoes
  const ma = PROPS['mango_fruit'].ground_anchor;
  const list = f.mangoes || [];
  for (let i = 0; i < 6; i++) {{
    const mg = document.getElementById('koko_mango_' + i);
    if (i < list.length) {{
      const m = list[i];
      mg.style.display = '';
      mg.setAttribute('transform', `translate(${{m.x}} ${{m.y}}) rotate(${{m.rot || 0}}) scale(${{m.scale || 0.6}}) translate(${{-ma.x}} ${{-ma.y}})`);
    }} else {{
      mg.style.display = 'none';
    }}
  }}

  const titleEl = document.getElementById('titleBanner');
  titleEl.style.opacity = f.title_alpha;
  titleEl.style.display = f.title_alpha > 0.02 ? 'block' : 'none';

  const moralEl = document.getElementById('moralBanner');
  moralEl.style.display = f.moral_card ? 'block' : 'none';

  const subBox = document.getElementById('subtitleBox');
  const badge = document.getElementById('spkBadge');
  const subTxt = document.getElementById('subText');
  if (f.subtitle && f.subtitle.trim()) {{
    subBox.style.display = 'block';
    const isTe = lang === 'te';
    const names = {{
      narrator: isTe ? 'కథకుడు' : 'Narrator',
      gajju_elephant: isTe ? 'గజ్జు' : 'Gajju',
      chikki_squirrel: isTe ? 'చిక్కీ' : 'Chikki',
      koko_monkey: isTe ? 'కోకో' : 'Koko',
    }};
    const colors = {{
      narrator: '#475569',
      gajju_elephant: '#2563eb',
      chikki_squirrel: '#d97706',
      koko_monkey: '#b45309',
    }};
    badge.textContent = names[f.speaker_id] || '';
    badge.style.background = colors[f.speaker_id] || '#334155';
    subTxt.textContent = f.subtitle;
  }} else {{
    subBox.style.display = 'none';
  }}
}}

window.__storyRenderFrame = function(frameIdx, lang) {{
  const tl = TIMELINES[lang || 'en'];
  if (!tl) return;
  const idx = Math.max(0, Math.min(tl.frames.length - 1, Number(frameIdx)));
  renderFrameObj(lang || 'en', tl.frames[idx]);
}};

window.addEventListener('DOMContentLoaded', () => window.__storyRenderFrame(0, 'en'));
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html, encoding="utf-8")
    return out_html


def _start_root_http():
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT_DIR), **kwargs)

        def log_message(self, format, *args):  # noqa: A002
            pass

    httpd = socketserver.TCPServer(("127.0.0.1", 0), QuietHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def render_koko_mp4(language: str, timeline: dict[str, Any], studio_html: Path) -> dict[str, Any]:
    """Render resumable scene-chunked 1920x1080 30 FPS MP4 with 48kHz AAC audio."""
    lang = timeline["language"]
    n_frames = int(timeline["total_frames"])
    fps = int(RENDER_CONFIG["fps"])
    seg_dir = KOKO_OUT_DIR / "segments" / lang
    seg_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = KOKO_OUT_DIR / f"koko_and_the_mango_promise_{lang}.mp4"
    ffmpeg = get_ffmpeg()

    # Partition frames cleanly into 8 scene segments for checkpointed resumable rendering
    frames = timeline["frames"]
    spans: list[tuple[str, int, int]] = []
    cur_sc = frames[0]["scene_id"]
    s_i = 0
    for idx, f in enumerate(frames):
        if f["scene_id"] != cur_sc:
            spans.append((cur_sc, s_i, idx))
            cur_sc = f["scene_id"]
            s_i = idx
    spans.append((cur_sc, s_i, len(frames)))

    rel_html = str(studio_html.relative_to(ROOT_DIR)).replace("\\", "/")
    seg_mp4s: list[Path] = []
    tmp_root = Path(tempfile.gettempdir()) / f"storytoon_koko_frames_{lang}"
    tmp_root.mkdir(parents=True, exist_ok=True)

    # Check which segments still need capture/encode
    pending = [
        (sc_id, f0, f1, seg_dir / f"{idx:02d}_{sc_id}.mp4")
        for idx, (sc_id, f0, f1) in enumerate(spans, start=1)
    ]
    need_browser = [item for item in pending if not (item[3].is_file() and item[3].stat().st_size > 10_000)]

    if need_browser:
        httpd, port = _start_root_http()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
                page = ctx.new_page()
                cdp = ctx.new_cdp_session(page)
                page.goto(f"http://127.0.0.1:{port}/{rel_html}", wait_until="networkidle")
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")

                for sc_id, f0, f1, seg_mp4 in need_browser:
                    sc_frames_dir = tmp_root / sc_id
                    sc_frames_dir.mkdir(parents=True, exist_ok=True)
                    for old in list(sc_frames_dir.glob("*.jpg")) + list(sc_frames_dir.glob("*.png")):
                        old.unlink(missing_ok=True)

                    seg_n = f1 - f0
                    for local_i, global_i in enumerate(range(f0, f1)):
                        page.evaluate(f"window.__storyRenderFrame({global_i}, '{lang}')")
                        if local_i == 0 and f0 == 0:
                            shot_png = cdp.send("Page.captureScreenshot", {"format": "png"})
                            p0 = sc_frames_dir / "frame_000000.png"
                            p0.write_bytes(base64.b64decode(shot_png["data"]))
                            validate_png(p0, 1920, 1080)
                        shot = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 98})
                        (sc_frames_dir / f"frame_{local_i:06d}.jpg").write_bytes(base64.b64decode(shot["data"]))

                    tmp_seg = seg_mp4.with_suffix(".tmp.mp4")
                    subprocess.run(
                        [
                            ffmpeg, "-y", "-v", "error", "-framerate", str(fps),
                            "-i", str(sc_frames_dir / "frame_%06d.jpg"),
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium",
                            str(tmp_seg),
                        ],
                        check=True,
                    )
                    validate_video(tmp_seg, seg_n)
                    tmp_seg.replace(seg_mp4)
                    for img in list(sc_frames_dir.glob("*.jpg")) + list(sc_frames_dir.glob("*.png")):
                        img.unlink(missing_ok=True)
                ctx.close()
                browser.close()
        finally:
            httpd.shutdown()
            httpd.server_close()

    for _, _, _, seg_mp4 in pending:
        seg_mp4s.append(seg_mp4)

    # Concatenate silent segments and mux 48kHz audio cleanly
    concat_txt = seg_dir / f"_concat_{lang}.txt"
    concat_txt.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in seg_mp4s), encoding="utf-8"
    )
    silent_joined = seg_dir / f"_joined_silent_{lang}.mp4"
    muxed_tmp = out_mp4.with_suffix(".tmp.mp4")
    mixed_wav = ROOT_DIR / timeline["audio"]["mixed_wav"]

    try:
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(silent_joined)],
            check=True,
        )
        subprocess.run(
            [
                ffmpeg, "-y", "-v", "error",
                "-i", str(silent_joined), "-i", str(mixed_wav),
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "1",
                "-movflags", "+faststart", "-t", f"{n_frames / float(fps):.4f}",
                str(muxed_tmp),
            ],
            check=True,
        )
        muxed_tmp.replace(out_mp4)
    finally:
        concat_txt.unlink(missing_ok=True)
        silent_joined.unlink(missing_ok=True)
        muxed_tmp.unlink(missing_ok=True)

    comp = inspect_mp4_comprehensive(
        out_mp4,
        expected_frames=n_frames,
        expected_duration=float(timeline["actual_duration_seconds"]),
        tolerance_ms=90.0,
    )

    # Extract 8 representative scene PNG frames directly from final MP4
    vdir = KOKO_OUT_DIR / "verified_frames" / lang
    vdir.mkdir(parents=True, exist_ok=True)
    extracted = []
    for sp in timeline["scene_spans"]:
        mid = (sp["start"] + sp["end"]) * 0.5
        png_p = vdir / f"{sp['scene_id']}.png"
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", f"{mid:.3f}", "-i", str(out_mp4), "-frames:v", "1", str(png_p)],
            check=True,
        )
        with Image.open(png_p) as im:
            stat = ImageStat.Stat(im.convert("RGB"))
            std = round(sum(stat.stddev) / 3.0, 2)
            extracted.append({
                "scene_id": sp["scene_id"],
                "timestamp_s": round(mid, 2),
                "rgb_stddev": std,
                "blank": std < 4.0,
                "path": str(png_p.relative_to(ROOT_DIR)).replace("\\", "/"),
            })

    return {"mp4": comp, "verified_frames": extracted}


def render_spot_previews(tls: dict[str, dict[str, Any]], studio_html: Path) -> list[str]:
    """Render quick visual spot-check screenshots of key scenes prior to full encode."""
    out = KOKO_OUT_DIR / "previews" / "spots"
    out.mkdir(parents=True, exist_ok=True)
    rel_html = str(studio_html.relative_to(ROOT_DIR)).replace("\\", "/")
    saved: list[str] = []
    httpd, port = _start_root_http()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
            pg.goto(f"http://127.0.0.1:{port}/{rel_html}", wait_until="networkidle")
            for sc in tls["en"]["scene_spans"]:
                if sc["scene_id"] in ("scene_01_friends_intro", "scene_02_koko_finds_tree", "scene_03_refuses_to_share", "scene_04_koko_fails", "scene_05_friends_help", "scene_07_sharing_happily"):
                    fi = int(((sc["start"] + sc["end"]) * 0.5) * 30)
                    pg.evaluate(f"window.__storyRenderFrame({fi}, 'en')")
                    dst = out / f"{sc['scene_id']}.png"
                    pg.screenshot(path=str(dst))
                    saved.append(str(dst.relative_to(ROOT_DIR)).replace("\\", "/"))
            b.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
    return saved


if __name__ == "__main__":
    import sys

    tls = {
        lang: json.loads((KOKO_OUT_DIR / f"koko_timeline_{lang}.json").read_text(encoding="utf-8"))
        for lang in ("en", "te")
    }
    html = generate_koko_studio_html(tls)
    if "--spots" in sys.argv:
        spots = render_spot_previews(tls, html)
        print(json.dumps({
            "durations": {l: tls[l]["actual_duration_seconds"] for l in ("en", "te")},
            "frames": {l: tls[l]["total_frames"] for l in ("en", "te")},
            "spots": spots,
        }, indent=2))
    else:
        langs = ["en", "te"]
        if "--lang" in sys.argv:
            idx = sys.argv.index("--lang")
            langs = [sys.argv[idx + 1]]
        out = {lang: render_koko_mp4(lang, tls[lang], html) for lang in langs}
        (KOKO_OUT_DIR / f"render_summary_{'_'.join(langs)}.json").write_text(
            json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps({l: out[l]["mp4"] for l in langs}, indent=2))
