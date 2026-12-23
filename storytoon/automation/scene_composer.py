"""Generic StoryToon Scene Composition & Deterministic Frame Evaluation Engine (Phase 8)."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from storytoon.animal_expressions import _mouth_svg_elements
from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import STANDARD_ANIMAL_EMOTIONS, STANDARD_MOUTH_SHAPES
from storytoon.asset_database import ROOT
from storytoon.background_animation import load_background
from storytoon.panchatantra_prop_assets import load_prop_svg

CHARS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters"
PROPS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "props"


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def clamp_safe_camera_pan(zoom: float, pan_x: float, pan_y: float) -> tuple[float, float, float]:
    """Clamp camera pan offsets strictly so 1920x1080 viewport edges are never exposed."""
    z = max(1.0, float(zoom))
    max_px = 960.0 * (z - 1.0) / z if z > 1.0 else 0.0
    max_py = 540.0 * (z - 1.0) / z if z > 1.0 else 0.0
    cx = max(-max_px, min(max_px, float(pan_x)))
    cy = max(-max_py, min(max_py, float(pan_y)))
    return round(z, 4), round(cx, 3), round(cy, 3)


def compose_scene_assets_payload(
    master_timeline: dict[str, Any],
    *,
    resolved_scene_plan: dict[str, Any] | None = None,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Dynamically load and cache ONLY the characters, backgrounds, rigs, expressions, visemes & props used."""
    chars_dir = base_root / "assets" / "themes" / "panchatantra" / "characters"
    props_dir = base_root / "assets" / "themes" / "panchatantra" / "props"

    # Discover all referenced character IDs from frames / scene positions
    char_ids: set[str] = set()
    for pos_map in (master_timeline.get("character_positions") or {}).values():
        char_ids.update(pos_map.keys())
    for fr in master_timeline.get("frames", []):
        char_ids.update((fr.get("characters") or {}).keys())

    # Cache character SVGs, rigs, expressions & all 7 viseme mouth SVG primitives
    characters_payload: dict[str, Any] = {}
    extra_emotions = ("selfish", "nervous", "thinking", "determined", "surprised", "shy")
    for cid in sorted(char_ids):
        c_dir = chars_dir / cid
        if not (c_dir / "rig.json").is_file():
            raise FileNotFoundError(f"Missing character rig for '{cid}': {c_dir / 'rig.json'}")
        rig = AnimalCharacterRig(c_dir)
        expr_svgs: dict[str, str] = {}
        for emo in list(STANDARD_ANIMAL_EMOTIONS) + list(extra_emotions):
            ep = c_dir / "expressions" / f"{emo}.svg"
            if ep.is_file():
                expr_svgs[emo] = _strip_xml_decl(ep.read_text(encoding="utf-8"))
        mouth_cfg = rig.metadata.get("mouth_config", {})
        visemes = {
            vis: [{"tag": tag, "attrs": attrs} for tag, attrs in _mouth_svg_elements(mouth_cfg, vis)]
            for vis in STANDARD_MOUTH_SHAPES
        }
        characters_payload[cid] = {
            "metadata": rig.metadata,
            "base_svg": _strip_xml_decl(rig.source_svg.read_text(encoding="utf-8")),
            "emotion_svgs": expr_svgs,
            "visemes": visemes,
        }

    # Discover all referenced background IDs dynamically
    bg_ids: list[str] = []
    for sp in master_timeline.get("scene_boundaries", []):
        bid = sp["background_id"]
        if bid not in bg_ids:
            bg_ids.append(bid)
    for fr in master_timeline.get("frames", []):
        bid = fr.get("background_id")
        if bid and bid not in bg_ids:
            bg_ids.append(bid)

    backgrounds_payload: dict[str, Any] = {}
    for bid in bg_ids:
        bg_root, bg_meta = load_background(bid, base_root=base_root)
        backgrounds_payload[bid] = {
            "svg": _strip_xml_decl(ET.tostring(bg_root, encoding="unicode")),
            "metadata": bg_meta,
        }

    # Discover only necessary props explicitly listed in resolved_scene_plan (zero-prop scenes load nothing)
    scene_props_map: dict[str, list[dict[str, Any]]] = {}
    props_payload: dict[str, Any] = {}
    if resolved_scene_plan:
        for sc in resolved_scene_plan.get("scenes", []):
            sid = sc["scene_id"]
            p_list = sc.get("necessary_props") or []
            scene_props_map[sid] = p_list
            for item in p_list:
                pid = item.get("prop_id")
                if not pid or pid in props_payload:
                    continue
                p_meta_path = props_dir / pid / "prop.json"
                if p_meta_path.is_file():
                    p_meta = json.loads(p_meta_path.read_text(encoding="utf-8"))
                    svg_txt = _strip_xml_decl(load_prop_svg(pid, "normal"))
                    props_payload[pid] = {
                        "ground_anchor": p_meta.get("ground_anchor", {"x": 120, "y": 200}),
                        "svg": svg_txt,
                    }

    return {
        "story_id": master_timeline["story_id"],
        "title": master_timeline["title"],
        "language": master_timeline["language"],
        "moral": (resolved_scene_plan or {}).get("moral", master_timeline["title"]),
        "characters": characters_payload,
        "backgrounds": backgrounds_payload,
        "props": props_payload,
        "scene_props": scene_props_map,
    }


def evaluate_deterministic_frame(
    master_timeline: dict[str, Any],
    frame_index: int,
    *,
    resolved_scene_plan: dict[str, Any] | None = None,
    intro_duration_s: float = 1.4,
    ending_duration_s: float = 1.6,
    transition_fade_s: float = 0.35,
) -> dict[str, Any]:
    """Deterministically evaluate exact visual composition, camera, env layers, & char states at frame_index."""
    frames = master_timeline.get("frames", [])
    total_frames = int(master_timeline["total_frames"])
    if not frames or frame_index < 0 or frame_index >= total_frames:
        raise IndexError(f"frame_index {frame_index} out of bounds [0, {total_frames})")

    fr = frames[int(frame_index)]
    t = float(fr["time_seconds"])
    total_dur = float(master_timeline["total_duration_seconds"])
    sid = fr["scene_id"]
    boundaries = master_timeline.get("scene_boundaries", [])
    sp = next((s for s in boundaries if s["scene_id"] == sid), None)

    # Opening / closing / scene-boundary gentle transitions without clipping content
    scene_fade_in = 1.0
    if sp is not None and transition_fade_s > 0.0:
        dt_scene = t - float(sp["start_s"])
        if dt_scene < transition_fade_s:
            scene_fade_in = max(0.0, min(1.0, dt_scene / transition_fade_s))
    closing_fade_out = 1.0
    if total_dur - t < transition_fade_s and transition_fade_s > 0.0:
        closing_fade_out = max(0.0, min(1.0, (total_dur - t) / transition_fade_s))
    stage_opacity = round(min(scene_fade_in, closing_fade_out), 3)

    # Gentle title introduction during opening walk-in, moral banner at closing pause
    intro_cap = min(float(intro_duration_s), total_dur * 0.25)
    title_alpha = 0.0
    if intro_cap > 0.0 and t < intro_cap and not fr.get("subtitle"):
        if t < 0.25:
            title_alpha = t / 0.25
        elif t > intro_cap - 0.35:
            title_alpha = max(0.0, (intro_cap - t) / 0.35)
        else:
            title_alpha = 1.0

    # Moral banner shown cleanly during trailing post-dialogue pause if silent
    last_ev_end = max((float(e["end_s"]) for e in master_timeline.get("dialogue_timings", [])), default=0.0)
    show_moral = bool(
        ending_duration_s > 0.0
        and t >= max(last_ev_end + 0.05, total_dur - ending_duration_s)
        and not fr.get("subtitle")
    )

    cam_raw = fr.get("camera", {})
    z, px, py = clamp_safe_camera_pan(
        cam_raw.get("zoom", 1.0),
        cam_raw.get("pan_x", 0.0),
        cam_raw.get("pan_y", 0.0),
    )

    # Guarantee narrator or non-speaking characters NEVER open mouths during evaluation
    spk_id = fr.get("speaker_id")
    chars_evaluated: dict[str, Any] = {}
    for cid, cp in (fr.get("characters") or {}).items():
        is_spk = bool(cp.get("is_speaking") and cid == spk_id and spk_id != "narrator")
        chars_evaluated[cid] = {
            **cp,
            "is_speaking": is_spk,
            "viseme": cp.get("viseme", "closed") if is_spk else "closed",
            "mouth_openness": float(cp.get("mouth_openness", 0.0)) if is_spk else 0.0,
        }

    scene_props: list[dict[str, Any]] = []
    if resolved_scene_plan:
        sc_obj = next((s for s in resolved_scene_plan.get("scenes", []) if s["scene_id"] == sid), None)
        if sc_obj:
            scene_props = list(sc_obj.get("necessary_props") or [])

    return {
        "frame": int(frame_index),
        "time_seconds": round(t, 4),
        "scene_id": sid,
        "background_id": fr["background_id"],
        "lighting_preset": fr.get("lighting_preset", "morning"),
        "speaker_id": spk_id,
        "subtitle": fr.get("subtitle", ""),
        "stage_opacity": stage_opacity,
        "title_alpha": round(title_alpha, 3),
        "show_moral": show_moral,
        "camera": {**cam_raw, "zoom": z, "pan_x": px, "pan_y": py},
        "env_targets": (fr.get("env_state") or {}).get("targets", {}),
        "characters": chars_evaluated,
        "props": scene_props,
    }


def _compact_eval_frames(
    master_timeline: dict[str, Any],
    resolved_scene_plan: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Pre-evaluate compact deterministic frame dicts suitable for instant O(1) Chromium lookup."""
    total_frames = int(master_timeline["total_frames"])
    out: list[dict[str, Any]] = []
    for f_idx in range(total_frames):
        ev = evaluate_deterministic_frame(
            master_timeline,
            f_idx,
            resolved_scene_plan=resolved_scene_plan,
        )
        out.append({
            "f": ev["frame"],
            "sid": ev["scene_id"],
            "bid": ev["background_id"],
            "spk": ev["speaker_id"],
            "sub": ev["subtitle"],
            "op": ev["stage_opacity"],
            "ta": ev["title_alpha"],
            "mo": 1 if ev["show_moral"] else 0,
            "cam": {
                "z": ev["camera"]["zoom"],
                "px": ev["camera"]["pan_x"],
                "py": ev["camera"]["pan_y"],
                "par": ev["camera"].get("parallax_offsets", {}),
            },
            "env": {
                tid: {
                    "tx": round(float(d.get("tx", 0.0)), 2),
                    "ty": round(float(d.get("ty", 0.0)), 2),
                    "rot": round(float(d.get("rotation", 0.0)), 2),
                    "op": round(float(d.get("opacity", 1.0)), 3),
                }
                for tid, d in ev["env_targets"].items()
            },
            "chars": ev["characters"],
            "props": [
                {
                    "pid": p.get("prop_id"),
                    "x": p.get("x", 960),
                    "y": p.get("y", 910),
                    "s": p.get("scale", 0.75),
                }
                for p in ev["props"]
            ],
        })
    return out


def build_generic_stage_html(
    master_timeline: dict[str, Any],
    out_html: Path,
    *,
    resolved_scene_plan: dict[str, Any] | None = None,
    base_root: Path = ROOT,
) -> Path:
    """Build deterministic 1920x1080 Chromium stage HTML controlled solely via window.__storyRenderFrame(idx)."""
    assets = compose_scene_assets_payload(
        master_timeline,
        resolved_scene_plan=resolved_scene_plan,
        base_root=base_root,
    )
    eval_frames = _compact_eval_frames(master_timeline, resolved_scene_plan=resolved_scene_plan)
    sub_font = (master_timeline.get("subtitles") or {}).get(
        "font_family", '"Noto Sans Telugu", "Nirmala UI", "Segoe UI", Arial, sans-serif'
    )

    html = f"""<!doctype html>
<html lang="{assets['language']}">
<head>
<meta charset="utf-8">
<title>{assets['title']} — StoryToon Generic Stage</title>
<style>
  html, body {{
    margin: 0; padding: 0; width: 1920px; height: 1080px;
    background: #0b1220; overflow: hidden;
    font-family: {sub_font};
  }}
  #storyStageContainer {{
    position: relative; width: 1920px; height: 1080px; overflow: hidden; background: #0b1220;
  }}
  #stageRootSvg {{ width: 1920px; height: 1080px; display: block; }}
  #titleBanner {{
    position: absolute; top: 44px; left: 50%; transform: translateX(-50%);
    background: rgba(15, 23, 42, 0.82); border: 2px solid rgba(251, 191, 36, 0.75);
    border-radius: 22px; padding: 14px 40px; text-align: center;
    box-shadow: 0 12px 30px rgba(0, 0, 0, 0.36); pointer-events: none; display: none;
  }}
  #titleBanner h1 {{ margin: 0; font-size: 44px; color: #fde68a; }}
  #titleBanner p {{ margin: 6px 0 0; font-size: 22px; color: #e2e8f0; }}
  #moralBanner {{
    position: absolute; top: 38px; left: 50%; transform: translateX(-50%);
    background: rgba(20, 83, 45, 0.88); border: 2px solid #fbbf24;
    border-radius: 999px; padding: 12px 34px; font-size: 26px; font-weight: 700;
    color: #fef3c7; display: none; pointer-events: none;
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.34);
  }}
  #subtitleBox {{
    position: absolute; left: 50%; bottom: 30px; transform: translateX(-50%);
    max-width: 1540px; padding: 14px 32px; border-radius: 18px;
    background: rgba(12, 18, 30, 0.86); border: 1.5px solid rgba(255, 255, 255, 0.18);
    color: #ffffff; font-size: 34px; line-height: 1.42; font-weight: 600;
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
const META = {json.dumps({"title": assets["title"], "moral": assets["moral"], "language": assets["language"]}, ensure_ascii=False)};
const CHARS = {json.dumps(assets["characters"], ensure_ascii=False)};
const BGS = {json.dumps(assets["backgrounds"], ensure_ascii=False)};
const PROPS = {json.dumps(assets["props"], ensure_ascii=False)};
const FRAMES = {json.dumps(eval_frames, ensure_ascii=False)};
window.__storyFrameCount = FRAMES.length;

let curBg = null;
let curCharsKey = null;
let curExpr = {{}};
let curPropsKey = null;
const PARALLAX_LAYERS = ['sky', 'clouds', 'distant_landscape', 'distant_trees', 'water', 'middle_ground', 'trees', 'bushes', 'foreground'];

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

function ensureSceneMounted(bgId, charIds, propList) {{
  const charsKey = charIds.join(',');
  const propsKey = (propList || []).map(p => p.pid).join(',');
  if (curBg === bgId && curCharsKey === charsKey && curPropsKey === propsKey) return;

  const root = document.getElementById('stageRootSvg');
  const bg = BGS[bgId];
  root.innerHTML = '';
  if (bg && bg.svg) {{
    const doc = new DOMParser().parseFromString(bg.svg, 'image/svg+xml');
    Array.from(doc.documentElement.children).forEach(ch => root.appendChild(document.importNode(ch, true)));
  }}

  const camRig = root.querySelector('#camera_rig') || root;
  const propLayer = document.createElementNS(SVG_NS, 'g');
  propLayer.setAttribute('id', 'generic_prop_layer');
  const charLayer = document.createElementNS(SVG_NS, 'g');
  charLayer.setAttribute('id', 'generic_char_layer');

  const anchorBefore = camRig.querySelector('#lighting') || camRig.querySelector('#foreground');
  if (anchorBefore) {{
    camRig.insertBefore(propLayer, anchorBefore);
    camRig.insertBefore(charLayer, anchorBefore);
  }} else {{
    camRig.appendChild(propLayer);
    camRig.appendChild(charLayer);
  }}

  curExpr = {{}};
  for (const cid of charIds) {{
    const g = document.createElementNS(SVG_NS, 'g');
    g.setAttribute('id', 'placed_' + cid);
    charLayer.appendChild(g);
    curExpr[cid] = null;
    mountChar(cid, 'neutral');
  }}

  (propList || []).forEach((p, idx) => {{
    const pAsset = PROPS[p.pid];
    if (!pAsset) return;
    const pg = document.createElementNS(SVG_NS, 'g');
    pg.setAttribute('id', 'generic_prop_' + idx);
    const pDoc = new DOMParser().parseFromString(pAsset.svg, 'image/svg+xml');
    Array.from(pDoc.documentElement.children).forEach(ch => {{
      const imp = document.importNode(ch, true);
      prefixIds(imp, `pr${{idx}}_`);
      pg.appendChild(imp);
    }});
    const ga = pAsset.ground_anchor || {{ x: 120, y: 200 }};
    const sc = p.s || 0.75;
    pg.setAttribute('transform', `translate(${{p.x}} ${{p.y}}) scale(${{sc}}) translate(${{-ga.x}} ${{-ga.y}})`);
    propLayer.appendChild(pg);
  }});

  document.getElementById('titleText').textContent = META.title;
  document.getElementById('titleSub').textContent = META.moral;
  document.getElementById('moralBanner').textContent = META.moral;

  curBg = bgId;
  curCharsKey = charsKey;
  curPropsKey = propsKey;
}}

function mountChar(cid, expr) {{
  if (curExpr[cid] === expr) return;
  const box = document.getElementById('placed_' + cid);
  const ch = CHARS[cid];
  if (!box || !ch) return;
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
  if (!box || !CHARS[cid]) return;
  if (!fChar || !fChar.visible) {{
    box.style.display = 'none';
    return;
  }}
  box.style.display = '';
  const meta = CHARS[cid].metadata;
  const ga = meta.ground_alignment;
  mountChar(cid, fChar.emotion);

  const sign = fChar.facing === 'left' ? -1 : 1;
  const wx = Number(fChar.x) + Number(fChar.body_dx || 0);
  const wy = Number(fChar.y) + Number(fChar.body_dy || 0);
  const sx = sign * Number(fChar.scale);
  const sy = Number(fChar.scale);
  const rotPart = Math.abs(Number(fChar.tilt_deg || 0)) > 0.01 ? ` rotate(${{Number(fChar.tilt_deg).toFixed(2)}})` : '';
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

function renderFrameObj(f) {{
  const cids = Object.keys(f.chars).sort();
  ensureSceneMounted(f.bid, cids, f.props);

  const root = document.getElementById('stageRootSvg');
  root.style.opacity = String(f.op !== undefined ? f.op : 1.0);
  const camRig = root.querySelector('#camera_rig');
  if (camRig) {{
    camRig.setAttribute('transform', `translate(960 540) scale(${{f.cam.z.toFixed(4)}}) translate(${{(-960 + f.cam.px).toFixed(2)}} ${{(-540 + f.cam.py).toFixed(2)}})`);
  }}
  for (const lid of PARALLAX_LAYERS) {{
    const el = root.querySelector('#' + CSS.escape(lid));
    if (!el) continue;
    const po = (f.cam.par && f.cam.par[lid]) || {{ dx: 0, dy: 0 }};
    const env = (f.env && f.env[lid]) || null;
    const dx = Number(po.dx || 0) + (env ? Number(env.tx || 0) : 0);
    const dy = Number(po.dy || 0) + (env ? Number(env.ty || 0) : 0);
    el.setAttribute('transform', `translate(${{dx.toFixed(2)}} ${{dy.toFixed(2)}})`);
  }}
  for (const [tid, ed] of Object.entries(f.env || {{}})) {{
    if (tid === 'ground' || tid === 'stage_ground') continue;
    const el = root.querySelector('#' + CSS.escape(tid));
    if (!el) continue;
    if (!PARALLAX_LAYERS.includes(tid)) {{
      el.setAttribute('transform', `translate(${{ed.tx}} ${{ed.ty}}) rotate(${{ed.rot}})`);
    }}
    if (ed.op !== undefined && ed.op < 0.999) el.style.opacity = String(ed.op);
  }}

  for (const cid of cids) {{
    applyCharPose(cid, f.chars[cid]);
  }}

  const titleEl = document.getElementById('titleBanner');
  titleEl.style.opacity = String(f.ta || 0);
  titleEl.style.display = f.ta > 0.02 ? 'block' : 'none';

  const moralEl = document.getElementById('moralBanner');
  moralEl.style.display = f.mo ? 'block' : 'none';

  const subBox = document.getElementById('subtitleBox');
  const badge = document.getElementById('spkBadge');
  const subTxt = document.getElementById('subText');
  if (f.sub && f.sub.trim()) {{
    subBox.style.display = 'block';
    const isTe = META.language === 'te';
    const names = {{
      narrator: isTe ? 'కథకుడు' : 'Narrator',
      gajju_elephant: isTe ? 'గజ్జు' : 'Gajju',
      chikki_squirrel: isTe ? 'చిక్కీ' : 'Chikki',
      koko_monkey: isTe ? 'కోకో' : 'Koko',
      meenu_deer: isTe ? 'మీనూ' : 'Meenu',
    }};
    const colors = {{
      narrator: '#475569',
      gajju_elephant: '#2563eb',
      chikki_squirrel: '#d97706',
      koko_monkey: '#b45309',
      meenu_deer: '#c2410c',
    }};
    badge.textContent = names[f.spk] || f.spk || '';
    badge.style.background = colors[f.spk] || '#334155';
    subTxt.textContent = f.sub;
  }} else {{
    subBox.style.display = 'none';
  }}
}}

window.__storyRenderFrame = function(frameIdx) {{
  if (!FRAMES.length) return;
  const idx = Math.max(0, Math.min(FRAMES.length - 1, Number(frameIdx)));
  renderFrameObj(FRAMES[idx]);
  return FRAMES[idx].f;
}};

window.addEventListener('DOMContentLoaded', () => window.__storyRenderFrame(0));
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html, encoding="utf-8")
    return out_html
