"""Generic data-driven animation evaluator, interactive HTML preview, and Chromium renderer."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from storytoon.blink_animation import get_eye_openness
from storytoon.body_animation import get_body_state
from storytoon.character_analyzer import create_checkerboard
from storytoon.character_workspace import DEFAULT_CUSTOM_ROOT, resolve_workspace_path, validate_character_id
from storytoon.generic_rig_builder import GenericRigController
from storytoon.locomotion_animation import get_motion_state
from storytoon.mouth_animation import DEMO_SEQUENCE

ROOT = Path(__file__).resolve().parent.parent

ALL_STANDARD_ANIMATIONS: tuple[str, ...] = (
    "idle",
    "blinking",
    "head_movement",
    "waving",
    "talking",
    "pointing",
    "walking",
    "jumping",
)


def _safe_rel(path: Path, base: Path = ROOT) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _resolve_input(path_or_rel: str | Path, base_root: Path = ROOT) -> Path:
    p = Path(path_or_rel)
    return p if p.is_absolute() else (base_root / p)


def _clamp_angle(angle: float, limits: dict[str, float] | None) -> float:
    if not limits:
        return round(angle, 4)
    return round(max(float(limits["min_deg"]), min(float(limits["max_deg"]), angle)), 4)


def get_character_animation_capabilities(rig_metadata: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Determine which standard animations are supported for a given rig and why."""
    parts = rig_metadata.get("body_parts", {})
    facial_caps = rig_metadata.get("facial_capabilities") or {}
    blinking_ok = bool(facial_caps.get("blinking_enabled", False))
    lipsync_ok = bool(facial_caps.get("lip_sync_enabled", False))

    capabilities: dict[str, dict[str, Any]] = {}
    checks = {
        "idle": (True, None),
        "head_movement": ("head" in parts, "Missing 'head' body part" if "head" not in parts else None),
        "blinking": (blinking_ok, None if blinking_ok else "Facial blink layers unavailable"),
        "waving": ("right_arm" in parts or "left_arm" in parts, None if ("right_arm" in parts or "left_arm" in parts) else "Missing arm parts"),
        "talking": (lipsync_ok or ("right_arm" in parts and "left_arm" in parts), None if (lipsync_ok or ("right_arm" in parts and "left_arm" in parts)) else "Missing arms and mouth visemes"),
        "pointing": ("right_arm" in parts or "left_arm" in parts, None if ("right_arm" in parts or "left_arm" in parts) else "Missing arm parts"),
        "walking": (all(p in parts for p in ("left_arm", "right_arm", "left_leg", "right_leg")), None if all(p in parts for p in ("left_arm", "right_arm", "left_leg", "right_leg")) else "Walking requires arms and legs"),
        "jumping": (True, None),
    }
    for anim in ALL_STANDARD_ANIMATIONS:
        ok, reason = checks[anim]
        capabilities[anim] = {"supported": bool(ok), "reason": reason}
    return capabilities


def compute_generic_animation_state(
    animation: str,
    time_seconds: float,
    rig_metadata: dict[str, Any],
) -> dict[str, Any]:
    """Compute character-specific joint angles & expressions respecting limits and capabilities."""
    if animation not in ALL_STANDARD_ANIMATIONS:
        raise ValueError(f"Unknown animation type: {animation!r}")
    if not math.isfinite(time_seconds) or time_seconds < 0:
        raise ValueError(f"Invalid time_seconds: {time_seconds}")

    caps = get_character_animation_capabilities(rig_metadata)
    if not caps[animation]["supported"]:
        raise ValueError(
            f"Animation {animation!r} is disabled for {rig_metadata.get('character_id')}: "
            f"{caps[animation]['reason']}"
        )

    limits = rig_metadata.get("rotation_limits") or {}
    facial_caps = rig_metadata.get("facial_capabilities") or {}
    blinking_ok = bool(facial_caps.get("blinking_enabled", False))
    lipsync_ok = bool(facial_caps.get("lip_sync_enabled", False))
    mouth_shapes = rig_metadata.get("supported_mouth_shapes") or ["neutral"]
    parts = rig_metadata.get("body_parts", {})

    state: dict[str, Any] = {
        "animation": animation,
        "time_seconds": round(time_seconds, 4),
        "translate_x": 0.0,
        "translate_y": 0.0,
        "scale_x": 1.0,
        "scale_y": 1.0,
        "head": 0.0,
        "left_arm": 0.0,
        "right_arm": 0.0,
        "left_hand": 0.0,
        "right_hand": 0.0,
        "left_leg": 0.0,
        "right_leg": 0.0,
        "left_shoe": 0.0,
        "right_shoe": 0.0,
        "eye_openness": 1.0,
        "mouth_viseme": mouth_shapes[0],
    }

    idle_phase = 2.0 * math.pi * time_seconds / 3.0
    breathing = (math.sin(idle_phase) + 1.0) / 2.0
    state["scale_x"] = round(1.0 + breathing * 0.004, 5)
    state["scale_y"] = round(1.0 + breathing * 0.011, 5)
    state["translate_x"] = round(math.sin(idle_phase) * 1.5, 4)

    if blinking_ok:
        blink_events = [{"start": 0.7, "end": 0.9, "duration": 0.2}]
        state["eye_openness"] = round(get_eye_openness(time_seconds % 3.2, blink_events), 4)

    if animation == "idle":
        if "head" in parts:
            state["head"] = math.sin(idle_phase) * 1.5
    elif animation == "blinking":
        state["eye_openness"] = round(
            get_eye_openness(time_seconds % 1.6, [{"start": 0.7, "end": 0.9, "duration": 0.2}]),
            4,
        )
    elif animation == "head_movement":
        p = 2.0 * math.pi * time_seconds / 2.4
        state["head"] = math.sin(p) * 9.5
    elif animation == "waving":
        p = 2.0 * math.pi * time_seconds / 0.8
        state["right_arm"] = -112.0 + math.sin(p) * 14.0
        state["right_hand"] = math.sin(p + 0.5) * 12.0
        state["left_arm"] = math.sin(idle_phase) * 2.0
        if "head" in parts:
            state["head"] = -4.0 + math.sin(p * 0.5) * 2.0
    elif animation == "talking":
        p = 2.0 * math.pi * time_seconds / 1.6
        if "left_arm" in parts:
            state["left_arm"] = 14.0 + math.sin(p) * 8.0
            state["left_hand"] = math.sin(p) * 6.0
        if "right_arm" in parts:
            state["right_arm"] = -22.0 + math.sin(p + math.pi / 2) * 10.0
            state["right_hand"] = math.cos(p) * 7.0
        if "head" in parts:
            state["head"] = math.sin(p * 1.2) * 4.0
        if lipsync_ok:
            v = DEMO_SEQUENCE[int(time_seconds * 5.0) % len(DEMO_SEQUENCE)]
            mapped = "neutral" if v == "teeth" else v
            state["mouth_viseme"] = mapped if mapped in mouth_shapes else mouth_shapes[0]
    elif animation == "pointing":
        p = 2.0 * math.pi * time_seconds / 2.0
        state["right_arm"] = -62.0 + math.sin(p) * 3.0
        state["right_hand"] = -6.0
        if "head" in parts:
            state["head"] = -3.0
    elif animation == "walking":
        motion = get_motion_state("walking", time_seconds, direction=1)
        state["left_arm"] = motion["left_arm"]
        state["right_arm"] = motion["right_arm"]
        state["left_leg"] = motion["left_leg"]
        state["right_leg"] = motion["right_leg"]
        state["left_shoe"] = -motion["left_leg"] * 0.35
        state["right_shoe"] = -motion["right_leg"] * 0.35
        state["translate_y"] = round(motion["body_y"], 4)
        if "head" in parts:
            state["head"] = math.sin(2.0 * math.pi * time_seconds / 1.2) * 2.0
    elif animation == "jumping":
        body = get_body_state("jumping", time_seconds)
        state["translate_y"] = round(body["body_y"], 4)
        state["scale_x"] = round(body["scale_x"], 5)
        state["scale_y"] = round(body["scale_y"], 5)
        air_factor = max(0.0, min(1.0, -body["body_y"] / 65.0))
        if "left_arm" in parts:
            state["left_arm"] = 95.0 * air_factor
        if "right_arm" in parts:
            state["right_arm"] = -95.0 * air_factor
        if "left_leg" in parts:
            state["left_leg"] = body["left_leg"]
        if "right_leg" in parts:
            state["right_leg"] = body["right_leg"]
        if "head" in parts:
            state["head"] = -3.5 * air_factor

    for part in ("head", "left_arm", "right_arm", "left_hand", "right_hand", "left_leg", "right_leg", "left_shoe", "right_shoe"):
        state[part] = _clamp_angle(float(state[part]), limits.get(part))

    return state


def apply_state_to_generic_rig(rig: GenericRigController, state: dict[str, Any]) -> None:
    """Apply an animation state dictionary to `GenericRigController`."""
    rig.reset()
    ground = rig.metadata["pivots"]["ground"]
    rig.transform_part(
        rig.body_wrapper_id,
        rotation=0.0,
        pivot_x=ground["x"],
        pivot_y=ground["y"],
        translate_x=state["translate_x"],
        translate_y=state["translate_y"],
        scale_x=state["scale_x"],
        scale_y=state["scale_y"],
    )
    for part in ("head", "left_arm", "right_arm", "left_hand", "right_hand", "left_leg", "right_leg", "left_shoe", "right_shoe"):
        angle = float(state.get(part, 0.0))
        if abs(angle) > 1e-4 and rig.has_part(part):
            rig.transform_part(part, rotation=angle)
    rig.set_eye_openness(float(state.get("eye_openness", 1.0)))
    rig.set_mouth_viseme(str(state.get("mouth_viseme", "neutral")))


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def generate_generic_animation_preview_html(
    character_id: str,
    *,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    base_root: Path = ROOT,
) -> Path:
    """Generate offline interactive HTML animation preview driven purely by `rig/rig.json`."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    ws = resolve_workspace_path(clean_id, custom_root=custom_root)
    rig = GenericRigController(ws, base_root=base_root)
    rig_meta = rig.metadata
    caps = get_character_animation_capabilities(rig_meta)

    svg_markup = _strip_xml_decl(rig.source_svg.read_text(encoding="utf-8"))
    vb = rig_meta["canvas_dimensions"]
    vb_w, vb_h = int(vb["width"]), int(vb["height"])

    options_html = "\n".join(
        f'<option value="{anim}" {"disabled" if not caps[anim]["supported"] else ""}>'
        f'{anim}{"" if caps[anim]["supported"] else " (disabled: " + str(caps[anim]["reason"]) + ")"}</option>'
        for anim in ALL_STANDARD_ANIMATIONS
    )

    out_html = ws / "previews" / "character_animation_preview.html"
    out_html.parent.mkdir(parents=True, exist_ok=True)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>StoryToon Animation Preview — {rig_meta.get('character_name', clean_id)}</title>
<style>
  * {{ box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, sans-serif; }}
  body {{ margin: 0; background: #0f172a; color: #f8fafc; display: flex; flex-direction: column; align-items: center; padding: 20px; min-height: 100vh; }}
  h1 {{ font-size: 20px; margin: 0 0 4px; }}
  .sub {{ font-size: 12px; color: #94a3b8; margin-bottom: 14px; text-align: center; }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: center; background: #1e293b;
              padding: 10px 14px; border-radius: 10px; border: 1px solid #334155; margin-bottom: 16px; }}
  button, select {{ background: #334155; color: #f8fafc; border: 1px solid #475569; padding: 6px 12px; border-radius: 6px; cursor: pointer; font-size: 13px; }}
  button.active {{ background: #2563eb; border-color: #3b82f6; }}
  .stage {{ width: min({vb_w}px, 92vw); aspect-ratio: {vb_w} / {vb_h}; border-radius: 12px; border: 1px solid #334155; position: relative;
            background-image: linear-gradient(45deg, #e2e8f0 25%, transparent 25%),
                              linear-gradient(-45deg, #e2e8f0 25%, transparent 25%),
                              linear-gradient(45deg, transparent 75%, #e2e8f0 75%),
                              linear-gradient(-45deg, transparent 75%, #e2e8f0 75%);
            background-size: 24px 24px; background-position: 0 0, 0 12px, 12px -12px, -12px 0; background-color: #cbd5e1; }}
  .stage.dark {{ background: #1e293b; }}
  .stage.light {{ background: #ffffff; }}
  .stage svg {{ width: 100%; height: 100%; display: block; }}
  #jointOverlay {{ position: absolute; inset: 0; pointer-events: none; width: 100%; height: 100%; }}
  #timeReadout {{ font-family: ui-monospace, Consolas, monospace; font-size: 12px; min-width: 82px; text-align: center; color: #cbd5e1; }}
</style>
</head>
<body>
  <h1 id="pageTitle">{rig_meta.get('character_name', clean_id)} — Generic Rig Animation Preview</h1>
  <div id="pageSub" class="sub">Driven by rig/rig.json ({vb_w}x{vb_h} viewBox) | Rotation limits & disabled capabilities enforced</div>

  <div id="controlsBar" class="controls">
    <select id="animSelect">{options_html}</select>
    <button id="playBtn">Play</button>
    <button id="pauseBtn">Pause</button>
    <button id="restartBtn">Restart</button>
    <label style="font-size:12px;">Speed
      <select id="speedSelect">
        <option value="0.25">0.25x</option>
        <option value="0.5">0.5x</option>
        <option value="1" selected>1.0x</option>
        <option value="1.5">1.5x</option>
        <option value="2">2.0x</option>
      </select>
    </label>
    <button id="jointsBtn" class="active">Joint Overlay</button>
    <button id="bgChecker" class="active">Checker</button>
    <button id="bgDark">Dark</button>
    <button id="bgLight">White</button>
    <button id="fullscreenBtn">Fullscreen</button>
    <span id="timeReadout">t = 0.00s</span>
  </div>

  <div id="stageWrap">
    <div id="stage" class="stage">
      {svg_markup}
      <svg id="jointOverlay" viewBox="0 0 {vb_w} {vb_h}"></svg>
    </div>
  </div>

<script>
const RIG = {json.dumps(rig_meta)};
const CAPS = {json.dumps(caps)};
const BODY_ID = RIG.body_wrapper_id || (RIG.character_id + '_body');
const svg = document.querySelector('#stage svg');
const overlaySvg = document.getElementById('jointOverlay');
const limits = RIG.rotation_limits || {{}};
const facialCaps = RIG.facial_capabilities || {{}};
const partsMap = RIG.body_parts || {{}};
const mouthShapes = RIG.supported_mouth_shapes || [];
let showJoints = true;
let speed = 1.0;

function clampAngle(v, lim) {{
  if (!lim) return v;
  return Math.max(lim.min_deg, Math.min(lim.max_deg, v));
}}

function eyeOpennessAt(t, events) {{
  for (const ev of events) {{
    if (t >= ev.start && t <= ev.end) {{
      const u = (t - ev.start) / ev.duration;
      return Math.max(0.04, 1.0 - Math.sin(Math.PI * u) * 0.96);
    }}
  }}
  return 1.0;
}}

function computeState(anim, t) {{
  const idleP = 2 * Math.PI * t / 3.0;
  const breath = (Math.sin(idleP) + 1) / 2;
  const s = {{
    tx: Math.sin(idleP) * 1.5, ty: 0, sx: 1 + breath * 0.004, sy: 1 + breath * 0.011,
    head: 0, left_arm: 0, right_arm: 0, left_hand: 0, right_hand: 0,
    left_leg: 0, right_leg: 0, left_shoe: 0, right_shoe: 0,
    eye: facialCaps.blinking_enabled ? eyeOpennessAt(t % 3.2, [{{start: 0.7, end: 0.9, duration: 0.2}}]) : 1.0,
    mouth: mouthShapes[0] || 'neutral'
  }};
  if (anim === 'idle' && partsMap.head) s.head = Math.sin(idleP) * 1.5;
  else if (anim === 'blinking' && facialCaps.blinking_enabled) s.eye = eyeOpennessAt(t % 1.6, [{{start: 0.7, end: 0.9, duration: 0.2}}]);
  else if (anim === 'head_movement' && partsMap.head) s.head = Math.sin(2 * Math.PI * t / 2.4) * 9.5;
  else if (anim === 'waving') {{
    const p = 2 * Math.PI * t / 0.8;
    s.right_arm = -112 + Math.sin(p) * 14; s.right_hand = Math.sin(p + 0.5) * 12;
    s.left_arm = Math.sin(idleP) * 2;
    if (partsMap.head) s.head = -4 + Math.sin(p * 0.5) * 2;
  }} else if (anim === 'talking') {{
    const p = 2 * Math.PI * t / 1.6;
    s.left_arm = 14 + Math.sin(p) * 8; s.right_arm = -22 + Math.sin(p + Math.PI/2) * 10;
    s.left_hand = Math.sin(p) * 6; s.right_hand = Math.cos(p) * 7;
    if (partsMap.head) s.head = Math.sin(p * 1.2) * 4;
    if (facialCaps.lip_sync_enabled && mouthShapes.length) {{
      const seq = ['closed','open','wide','neutral','rounded','narrow'];
      const cand = seq[Math.floor(t * 5) % seq.length];
      s.mouth = mouthShapes.includes(cand) ? cand : mouthShapes[0];
    }}
  }} else if (anim === 'pointing') {{
    s.right_arm = -62 + Math.sin(2 * Math.PI * t / 2.0) * 3; s.right_hand = -6;
    if (partsMap.head) s.head = -3;
  }} else if (anim === 'walking') {{
    const wp = 2 * Math.PI * t / 1.2;
    s.left_leg = Math.sin(wp) * 22; s.right_leg = -Math.sin(wp) * 22;
    s.left_arm = -Math.sin(wp) * 22; s.right_arm = Math.sin(wp) * 22;
    s.left_shoe = -s.left_leg * 0.35; s.right_shoe = -s.right_leg * 0.35;
    s.ty = -Math.abs(Math.sin(wp)) * 6;
    if (partsMap.head) s.head = Math.sin(wp) * 2;
  }} else if (anim === 'jumping') {{
    const jp = (t % 1.4) / 1.4;
    if (jp < 0.22) {{ const u = jp/0.22; s.sy = 1 - 0.08*u; s.sx = 1 + 0.06*u; s.ty = 8*u; }}
    else if (jp < 0.78) {{ const u = (jp-0.22)/0.56; const arc = Math.sin(Math.PI*u); s.ty = -65*arc; s.left_arm = 95*arc; s.right_arm = -95*arc; s.left_leg = -18*arc; s.right_leg = 18*arc; if (partsMap.head) s.head = -3.5*arc; }}
    else {{ const u = 1 - (jp-0.78)/0.22; s.sy = 1 - 0.06*u; s.sx = 1 + 0.04*u; s.ty = 6*u; }}
  }}
  for (const k of ['head','left_arm','right_arm','left_hand','right_hand','left_leg','right_leg','left_shoe','right_shoe']) {{
    s[k] = clampAngle(s[k], limits[k]);
  }}
  return s;
}}

function setTransform(id, rot, tx=0, ty=0, sx=1, sy=1) {{
  const el = svg.getElementById(id);
  if (!el) return;
  const pv = (RIG.pivots && (RIG.pivots[id] || RIG.pivots.ground)) || {{x: 0, y: 0}};
  el.setAttribute('transform', `translate(${{tx}} ${{ty}}) rotate(${{rot}} ${{pv.x}} ${{pv.y}}) translate(${{pv.x}} ${{pv.y}}) scale(${{sx}} ${{sy}}) translate(${{-pv.x}} ${{-pv.y}})`);
}}

function drawJointOverlay() {{
  overlaySvg.innerHTML = '';
  if (!showJoints) return;
  Object.entries(RIG.pivots || {{}}).forEach(([k, pt]) => {{
    const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    c.setAttribute('cx', pt.x); c.setAttribute('cy', pt.y); c.setAttribute('r', 4);
    c.setAttribute('fill', '#22c55e'); c.setAttribute('stroke', '#ffffff'); c.setAttribute('stroke-width', '1.2');
    overlaySvg.appendChild(c);
  }});
}}

function applyState(s) {{
  setTransform(BODY_ID, 0, s.tx, s.ty, s.sx, s.sy);
  for (const part of ['head','left_arm','right_arm','left_hand','right_hand','left_leg','right_leg','left_shoe','right_shoe']) {{
    setTransform(part, s[part]);
  }}
  if (facialCaps.blinking_enabled && RIG.pivots && RIG.pivots.eyes) {{
    const closed = s.eye <= 0.15;
    const py = RIG.pivots.eyes.y;
    for (const eid of ['left_eye','right_eye']) {{
      const o = svg.getElementById(eid + '_open_img');
      const cl = svg.getElementById(eid + '_closed_img');
      const grp = svg.getElementById(eid);
      if (!o || !cl || !grp) continue;
      if (closed) {{ o.setAttribute('display','none'); cl.removeAttribute('display'); grp.removeAttribute('transform'); }}
      else {{ cl.setAttribute('display','none'); o.removeAttribute('display'); grp.setAttribute('transform', `translate(0 ${{py}}) scale(1 ${{s.eye.toFixed(4)}}) translate(0 ${{-py}})`); }}
    }}
  }}
  mouthShapes.forEach(v => {{
    const el = svg.getElementById('mouth_' + v + '_img');
    if (el) {{ if (v === s.mouth) el.removeAttribute('display'); else el.setAttribute('display', 'none'); }}
  }});
}}

let currentAnim = 'idle', playing = true, simTime = 0, lastTs = null;
window.setCharacterPose = (anim, t) => {{
  playing = false; currentAnim = anim; simTime = t;
  document.getElementById('animSelect').value = anim;
  document.getElementById('timeReadout').textContent = `t = ${{t.toFixed(2)}}s`;
  applyState(computeState(anim, t));
}};

function tick(ts) {{
  if (lastTs === null) lastTs = ts;
  const dt = ((ts - lastTs) / 1000.0) * speed;
  lastTs = ts;
  if (playing) {{
    simTime += dt;
    document.getElementById('timeReadout').textContent = `t = ${{simTime.toFixed(2)}}s`;
    applyState(computeState(currentAnim, simTime));
  }}
  requestAnimationFrame(tick);
}}

document.getElementById('animSelect').onchange = (e) => {{ currentAnim = e.target.value; simTime = 0; applyState(computeState(currentAnim, 0)); }};
document.getElementById('playBtn').onclick = () => {{ playing = true; lastTs = null; }};
document.getElementById('pauseBtn').onclick = () => {{ playing = false; }};
document.getElementById('restartBtn').onclick = () => {{ simTime = 0; playing = true; lastTs = null; applyState(computeState(currentAnim, 0)); }};
document.getElementById('speedSelect').onchange = (e) => {{ speed = parseFloat(e.target.value || '1'); }};
document.getElementById('jointsBtn').onclick = (e) => {{ showJoints = !showJoints; e.target.classList.toggle('active', showJoints); drawJointOverlay(); }};
document.getElementById('fullscreenBtn').onclick = () => {{ document.getElementById('stageWrap').requestFullscreen?.(); }};

const stage = document.getElementById('stage');
['Checker','Dark','Light'].forEach(m => {{
  document.getElementById('bg' + m).onclick = () => {{
    stage.className = 'stage ' + (m === 'Checker' ? '' : m.toLowerCase());
    ['Checker','Dark','Light'].forEach(k => document.getElementById('bg' + k).classList.toggle('active', k === m));
  }};
}});

drawJointOverlay();
applyState(computeState('idle', 0));
requestAnimationFrame(tick);
</script>
</body>
</html>
"""
    out_html.write_text(html, encoding="utf-8")
    return out_html


def render_generic_pose_previews(
    character_id: str,
    *,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Render `neutral_pose.png` and `animation_pose_sheet.png` via Playwright Chromium."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    ws = resolve_workspace_path(clean_id, custom_root=custom_root)
    previews_dir = ws / "previews"
    anim_html_path = generate_generic_animation_preview_html(clean_id, custom_root=custom_root, base_root=base_root)
    rig = GenericRigController(ws, base_root=base_root)
    caps = get_character_animation_capabilities(rig.metadata)
    vb = rig.metadata["canvas_dimensions"]
    vb_w, vb_h = int(vb["width"]), int(vb["height"])

    pose_candidates = [
        ("Neutral", "idle", 0.0),
        ("Head Turn", "head_movement", 0.60),
        ("Waving", "waving", 0.25),
        ("Talking", "talking", 0.25),
        ("Pointing", "pointing", 0.50),
        ("Walking", "walking", 0.30),
        ("Jumping", "jumping", 0.72),
        ("Blinking", "blinking", 0.80),
    ]
    poses = [(lbl, anim, t) for (lbl, anim, t) in pose_candidates if caps[anim]["supported"]]

    frames_dir = previews_dir / "_generic_rendered_poses"
    frames_dir.mkdir(parents=True, exist_ok=True)
    rendered_frames: dict[str, str] = {}

    url = anim_html_path.resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": max(700, vb_w + 120), "height": max(900, vb_h + 120)}, device_scale_factor=1)
        page.goto(url, wait_until="load")
        page.add_style_tag(
            content="""
            html, body { background: transparent !important; padding: 0 !important; margin: 0 !important; }
            #pageTitle, #pageSub, #controlsBar, #jointOverlay { display: none !important; }
            #stage { background: transparent !important; border: none !important; }
            """
        )
        stage_locator = page.locator("#stage")
        for label, anim_name, t_sec in poses:
            page.evaluate(f"window.setCharacterPose({json.dumps(anim_name)}, {t_sec})")
            page.wait_for_timeout(35)
            slug = label.lower().replace(" ", "_")
            out_png = frames_dir / f"{slug}.png"
            stage_locator.screenshot(path=str(out_png), omit_background=True)
            rendered_frames[label] = _safe_rel(out_png, base_root)
        browser.close()

    neutral_path = previews_dir / "neutral_pose.png"
    with Image.open(_resolve_input(rendered_frames["Neutral"], base_root)) as nim:
        nim.convert("RGBA").save(neutral_path, format="PNG")

    cols = min(4, len(poses))
    rows = max(1, (len(poses) + cols - 1) // cols)
    thumb_w = 220
    thumb_h = max(180, int(round(thumb_w * (vb_h / max(1, vb_w)))))
    pad, gap_x, gap_y, header_h, label_h = 20, 16, 20, 50, 26
    sheet_w = max(560, pad * 2 + cols * thumb_w + (cols - 1) * gap_x)
    sheet_h = header_h + rows * (thumb_h + label_h) + (rows - 1) * gap_y + pad

    sheet = Image.new("RGBA", (sheet_w, sheet_h), (248, 250, 252, 255))
    draw = ImageDraw.Draw(sheet)
    try:
        font_t = ImageFont.truetype("arial.ttf", 14)
        font_l = ImageFont.truetype("arial.ttf", 11)
    except OSError:
        font_t = ImageFont.load_default()
        font_l = ImageFont.load_default()

    draw.text((pad, 12), f"{clean_id.upper()} GENERIC ANIMATION POSE SHEET ({vb_w}x{vb_h})", fill=(15, 23, 42, 255), font=font_t)
    draw.text((pad, 31), f"Playwright Chromium SVG puppet renders | Supported: {len(poses)} poses", fill=(71, 85, 105, 255), font=font_l)

    for idx, (label, anim_name, t_sec) in enumerate(poses):
        r, c = divmod(idx, cols)
        x = pad + c * (thumb_w + gap_x)
        y = header_h + r * (thumb_h + label_h + gap_y)
        sheet.alpha_composite(create_checkerboard(thumb_w, thumb_h, square_size=14), (x, y))
        with Image.open(_resolve_input(rendered_frames[label], base_root)) as fim:
            sheet.alpha_composite(fim.convert("RGBA").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS), (x, y))
        draw.rectangle([x, y, x + thumb_w - 1, y + thumb_h - 1], outline=(148, 163, 184, 255), width=1)
        draw.text((x + 6, y + thumb_h + 6), f"{label} ({anim_name} @ {t_sec}s)", fill=(30, 41, 59, 255), font=font_l)

    pose_sheet_path = previews_dir / "animation_pose_sheet.png"
    sheet.save(pose_sheet_path, format="PNG")

    return {
        "animation_preview_html": _safe_rel(anim_html_path, base_root),
        "neutral_pose_png": _safe_rel(neutral_path, base_root),
        "animation_pose_sheet_png": _safe_rel(pose_sheet_path, base_root),
        "rendered_poses": rendered_frames,
        "capabilities": caps,
    }

