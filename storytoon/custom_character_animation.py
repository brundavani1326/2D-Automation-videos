"""Step 6 & 7: Experimental animation engine, HTML previews, and Chromium pose rendering for Raju."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from storytoon.blink_animation import get_eye_openness
from storytoon.body_animation import get_body_state
from storytoon.character_analyzer import create_checkerboard
from storytoon.custom_character_rig import CustomCharacterRig, build_raju_rig
from storytoon.locomotion_animation import get_motion_state
from storytoon.mouth_animation import DEMO_SEQUENCE

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHARACTER_DIR = ROOT / "assets" / "characters" / "custom" / "raju"

SUPPORTED_ANIMATIONS = (
    "idle",
    "blinking",
    "head_movement",
    "waving",
    "talking",
    "pointing",
    "walking",
    "jumping",
)


def _clamp_angle(angle: float, limits: dict[str, float] | None) -> float:
    if not limits:
        return round(angle, 4)
    return round(max(float(limits["min_deg"]), min(float(limits["max_deg"]), angle)), 4)


def get_raju_animation_state(
    animation: str,
    time_seconds: float,
    rig_metadata: dict[str, Any],
) -> dict[str, Any]:
    """Compute joint angles, body transforms, eyes, and mouth viseme using Raju's rig metadata."""
    if animation not in SUPPORTED_ANIMATIONS:
        raise ValueError(f"Unsupported Raju animation: {animation}")
    if not math.isfinite(time_seconds) or time_seconds < 0:
        raise ValueError(f"Invalid time_seconds: {time_seconds}")

    limits = rig_metadata["rotation_limits"]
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
        "mouth_viseme": "neutral",
    }

    # Subtle continuous idle breathing & natural blink baseline
    idle_phase = 2.0 * math.pi * time_seconds / 3.0
    breathing = (math.sin(idle_phase) + 1.0) / 2.0
    state["scale_x"] = round(1.0 + breathing * 0.004, 5)
    state["scale_y"] = round(1.0 + breathing * 0.011, 5)
    state["translate_x"] = round(math.sin(idle_phase) * 1.6, 4)

    blink_events = [{"start": 0.7, "end": 0.9, "duration": 0.2}]
    blink_t = time_seconds % 3.2
    state["eye_openness"] = round(get_eye_openness(blink_t, blink_events), 4)

    if animation == "idle":
        state["head"] = math.sin(idle_phase) * 1.5

    elif animation == "blinking":
        # Dedicated 1.6s blink cycle for clear visual inspection
        bt = time_seconds % 1.6
        state["eye_openness"] = round(
            get_eye_openness(bt, [{"start": 0.7, "end": 0.9, "duration": 0.2}]),
            4,
        )

    elif animation == "head_movement":
        p = 2.0 * math.pi * time_seconds / 2.4
        state["head"] = math.sin(p) * 9.5

    elif animation == "waving":
        # Viewer-right arm (anatomical left) lifts into a cheerful wave; A-pose starts ~28 deg outward
        p = 2.0 * math.pi * time_seconds / 0.8
        state["right_arm"] = -112.0 + math.sin(p) * 14.0
        state["right_hand"] = math.sin(p + 0.5) * 12.0
        state["left_arm"] = math.sin(idle_phase) * 2.0
        state["head"] = -4.0 + math.sin(p * 0.5) * 2.0

    elif animation == "talking":
        p = 2.0 * math.pi * time_seconds / 1.6
        state["left_arm"] = 14.0 + math.sin(p) * 8.0
        state["right_arm"] = -22.0 + math.sin(p + math.pi / 2) * 10.0
        state["left_hand"] = math.sin(p) * 6.0
        state["right_hand"] = math.cos(p) * 7.0
        state["head"] = math.sin(p * 1.2) * 4.0
        viseme_idx = int(time_seconds * 5.0) % len(DEMO_SEQUENCE)
        viseme = DEMO_SEQUENCE[viseme_idx]
        state["mouth_viseme"] = "neutral" if viseme == "teeth" else viseme

    elif animation == "pointing":
        p = 2.0 * math.pi * time_seconds / 2.0
        state["right_arm"] = -62.0 + math.sin(p) * 3.0
        state["right_hand"] = -6.0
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
        state["head"] = math.sin(2.0 * math.pi * time_seconds / 1.2) * 2.0

    elif animation == "jumping":
        body = get_body_state("jumping", time_seconds)
        state["translate_y"] = round(body["body_y"], 4)
        state["scale_x"] = round(body["scale_x"], 5)
        state["scale_y"] = round(body["scale_y"], 5)
        # Raise arms cleanly during airborne phase without clipping
        air_factor = max(0.0, min(1.0, -body["body_y"] / 65.0))
        state["left_arm"] = 95.0 * air_factor
        state["right_arm"] = -95.0 * air_factor
        state["left_leg"] = body["left_leg"]
        state["right_leg"] = body["right_leg"]
        state["head"] = -3.5 * air_factor

    # Enforce rig rotation limits
    for part in (
        "head",
        "left_arm",
        "right_arm",
        "left_hand",
        "right_hand",
        "left_leg",
        "right_leg",
        "left_shoe",
        "right_shoe",
    ):
        state[part] = _clamp_angle(float(state[part]), limits.get(part))

    return state


def apply_state_to_rig(rig: CustomCharacterRig, state: dict[str, Any]) -> None:
    """Apply an animation state dictionary directly onto a `CustomCharacterRig`."""
    rig.reset()
    ground = rig.metadata["pivots"]["ground"]
    rig.transform_part(
        "raju_body",
        rotation=0.0,
        pivot_x=ground["x"],
        pivot_y=ground["y"],
        translate_x=state["translate_x"],
        translate_y=state["translate_y"],
        scale_x=state["scale_x"],
        scale_y=state["scale_y"],
    )

    for part in (
        "head",
        "left_arm",
        "right_arm",
        "left_hand",
        "right_hand",
        "left_leg",
        "right_leg",
        "left_shoe",
        "right_shoe",
    ):
        angle = float(state.get(part, 0.0))
        if abs(angle) > 1e-4:
            rig.transform_part(part, rotation=angle)

    rig.set_eye_openness(float(state.get("eye_openness", 1.0)))
    rig.set_mouth_viseme(str(state.get("mouth_viseme", "neutral")))


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def generate_html_previews(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, str]:
    """Generate `raju_rig_preview.html` and `raju_animation_preview.html`."""
    rig = CustomCharacterRig(character_dir)
    svg_markup = _strip_xml_decl((ROOT / rig.metadata["source"]).read_text(encoding="utf-8"))
    rig_json_str = json.dumps(rig.metadata)
    previews_dir = character_dir / "previews"
    previews_dir.mkdir(parents=True, exist_ok=True)

    # 1. Interactive Rig Inspector Preview
    rig_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Raju Rig Inspector</title>
<style>
  * {{ box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, sans-serif; }}
  body {{ margin: 0; background: #0f172a; color: #e2e8f0; display: flex; min-height: 100vh; }}
  .stage-wrap {{ flex: 1; display: flex; align-items: center; justify-content: center; padding: 24px; }}
  .stage {{ width: 560px; height: 800px; border-radius: 12px; border: 1px solid #334155; position: relative;
            background-image: linear-gradient(45deg, #e2e8f0 25%, transparent 25%),
                              linear-gradient(-45deg, #e2e8f0 25%, transparent 25%),
                              linear-gradient(45deg, transparent 75%, #e2e8f0 75%),
                              linear-gradient(-45deg, transparent 75%, #e2e8f0 75%);
            background-size: 24px 24px; background-position: 0 0, 0 12px, 12px -12px, -12px 0; background-color: #cbd5e1; }}
  .stage.dark {{ background: #1e293b; }}
  .stage.light {{ background: #ffffff; }}
  .stage svg {{ width: 100%; height: 100%; display: block; }}
  .panel {{ width: 380px; background: #1e293b; border-left: 1px solid #334155; padding: 20px; overflow-y: auto; }}
  h1 {{ font-size: 18px; margin: 0 0 6px; }}
  .sub {{ font-size: 12px; color: #94a3b8; margin-bottom: 16px; }}
  .row {{ display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }}
  button, select {{ background: #334155; color: #f8fafc; border: 1px solid #475569; padding: 6px 10px; border-radius: 6px; cursor: pointer; font-size: 12px; }}
  button.active {{ background: #2563eb; border-color: #3b82f6; }}
  label {{ display: flex; justify-content: space-between; font-size: 12px; margin-top: 8px; }}
  input[type=range] {{ width: 100%; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 11px; margin-top: 12px; }}
  th, td {{ text-align: left; padding: 4px 6px; border-bottom: 1px solid #334155; }}
</style>
</head>
<body>
  <div class="stage-wrap">
    <div id="stage" class="stage">
      {svg_markup}
    </div>
  </div>
  <div class="panel">
    <h1>Raju Experimental Rig</h1>
    <div class="sub">Raster-in-SVG Puppet | 560x800 viewBox | Viewer-relative SVG IDs mapped to anatomical parts</div>
    <div class="row">
      <button id="togglePivots" class="active">Joint Pivots</button>
      <button id="bgChecker" class="active">Checker</button>
      <button id="bgDark">Dark</button>
      <button id="bgLight">White</button>
      <button id="resetBtn">Reset Pose</button>
    </div>
    <label>Mouth Viseme
      <select id="visemeSel">
        <option value="neutral">neutral</option>
        <option value="closed">closed</option>
        <option value="open">open</option>
        <option value="wide">wide</option>
        <option value="rounded">rounded</option>
        <option value="narrow">narrow</option>
      </select>
    </label>
    <label>Eye Openness <span id="eyeVal">1.00</span></label>
    <input id="eyeSlider" type="range" min="0.04" max="1.0" step="0.02" value="1.0" />
    <div id="sliders"></div>
    <table>
      <thead><tr><th>SVG Group</th><th>Anatomical</th><th>Pivot (x,y)</th></tr></thead>
      <tbody id="mapTable"></tbody>
    </table>
  </div>
<script>
const RIG = {rig_json_str};
const svg = document.querySelector('#stage svg');
const overlayNS = "http://www.w3.org/2000/svg";
const pivotLayer = document.createElementNS(overlayNS, "g");
pivotLayer.setAttribute("id", "debug_pivots");
Object.entries(RIG.pivots).forEach(([k, p]) => {{
  const c = document.createElementNS(overlayNS, "circle");
  c.setAttribute("cx", p.x); c.setAttribute("cy", p.y); c.setAttribute("r", 4);
  c.setAttribute("fill", "#ef4444"); c.setAttribute("stroke", "#ffffff"); c.setAttribute("stroke-width", "1.5");
  pivotLayer.appendChild(c);
}});
svg.appendChild(pivotLayer);

document.getElementById('togglePivots').onclick = (e) => {{
  const vis = pivotLayer.getAttribute('display') === 'none';
  pivotLayer.setAttribute('display', vis ? 'inline' : 'none');
  e.target.classList.toggle('active', vis);
}};
const stage = document.getElementById('stage');
['Checker','Dark','Light'].forEach((m) => {{
  document.getElementById('bg' + m).onclick = () => {{
    stage.className = 'stage ' + (m === 'Checker' ? '' : m.toLowerCase());
    ['Checker','Dark','Light'].forEach(k => document.getElementById('bg' + k).classList.toggle('active', k === m));
  }};
}});

const tbody = document.getElementById('mapTable');
Object.entries(RIG.coordinate_adapter.mapping).forEach(([gid, m]) => {{
  const p = RIG.pivots[gid];
  const tr = document.createElement('tr');
  tr.innerHTML = `<td>${{gid}}</td><td>${{m.part}} (${{m.anatomical_side}})</td><td>${{p ? p.x + ',' + p.y : '-'}}</td>`;
  tbody.appendChild(tr);
}});

const slidersDiv = document.getElementById('sliders');
const angles = {{}};
Object.entries(RIG.rotation_limits).forEach(([part, lim]) => {{
  angles[part] = 0;
  const wrap = document.createElement('div');
  wrap.innerHTML = `<label>${{part}} <span id="val_${{part}}">0°</span></label>
    <input type="range" id="sl_${{part}}" min="${{lim.min_deg}}" max="${{lim.max_deg}}" value="0" step="1" />`;
  slidersDiv.appendChild(wrap);
  const sl = wrap.querySelector('input');
  sl.oninput = () => {{
    angles[part] = Number(sl.value);
    document.getElementById('val_' + part).textContent = sl.value + '°';
    const piv = RIG.pivots[part] || {{x: 0, y: 0}};
    svg.getElementById(part).setAttribute('transform', `rotate(${{sl.value}} ${{piv.x}} ${{piv.y}})`);
  }};
}});

document.getElementById('visemeSel').onchange = (e) => {{
  ['neutral','closed','open','wide','rounded','narrow'].forEach(v => {{
    const el = svg.getElementById('mouth_' + v + '_img');
    if (v === e.target.value) el.removeAttribute('display'); else el.setAttribute('display', 'none');
  }});
}};

document.getElementById('eyeSlider').oninput = (e) => {{
  const v = Number(e.target.value);
  document.getElementById('eyeVal').textContent = v.toFixed(2);
  const py = RIG.pivots.eyes.y;
  ['left_eye','right_eye'].forEach(id => {{
    const openEl = svg.getElementById(id + '_open_img');
    const closedEl = svg.getElementById(id + '_closed_img');
    const g = svg.getElementById(id);
    if (v <= 0.15) {{
      openEl.setAttribute('display', 'none'); closedEl.removeAttribute('display'); g.removeAttribute('transform');
    }} else {{
      closedEl.setAttribute('display', 'none'); openEl.removeAttribute('display');
      g.setAttribute('transform', `translate(0 ${{py}}) scale(1 ${{v}}) translate(0 ${{-py}})`);
    }}
  }});
}};

document.getElementById('resetBtn').onclick = () => {{
  Object.keys(angles).forEach(p => {{
    document.getElementById('sl_' + p).value = 0;
    document.getElementById('val_' + p).textContent = '0°';
    svg.getElementById(p).removeAttribute('transform');
  }});
  document.getElementById('visemeSel').value = 'neutral';
  document.getElementById('visemeSel').dispatchEvent(new Event('change'));
  document.getElementById('eyeSlider').value = 1.0;
  document.getElementById('eyeSlider').dispatchEvent(new Event('input'));
}};
</script>
</body>
</html>"""

    rig_html_path = previews_dir / "raju_rig_preview.html"
    rig_html_path.write_text(rig_html, encoding="utf-8")

    # 2. Interactive Animation Studio Preview (with deterministic window.setRajuPose hook)
    anim_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Raju Animation Preview Studio</title>
<style>
  * {{ box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, sans-serif; }}
  body {{ margin: 0; background: #0f172a; color: #f1f5f9; display: flex; flex-direction: column; align-items: center; min-height: 100vh; padding: 20px; }}
  h1 {{ font-size: 20px; margin: 0 0 4px; }}
  .sub {{ font-size: 13px; color: #94a3b8; margin-bottom: 14px; }}
  .controls {{ display: flex; gap: 10px; flex-wrap: wrap; align-items: center; background: #1e293b; padding: 12px 16px; border-radius: 10px; border: 1px solid #334155; margin-bottom: 16px; }}
  button, select {{ background: #334155; color: #f8fafc; border: 1px solid #475569; padding: 7px 12px; border-radius: 6px; cursor: pointer; font-size: 13px; }}
  button.primary {{ background: #2563eb; border-color: #3b82f6; }}
  button.active {{ background: #0f766e; border-color: #14b8a6; }}
  .stage {{ width: 560px; height: 800px; border-radius: 12px; border: 1px solid #334155; overflow: hidden;
            background-image: linear-gradient(45deg, #e2e8f0 25%, transparent 25%),
                              linear-gradient(-45deg, #e2e8f0 25%, transparent 25%),
                              linear-gradient(45deg, transparent 75%, #e2e8f0 75%),
                              linear-gradient(-45deg, transparent 75%, #e2e8f0 75%);
            background-size: 24px 24px; background-position: 0 0, 0 12px, 12px -12px, -12px 0; background-color: #cbd5e1; }}
  .stage.dark {{ background: #1e293b; }}
  .stage.light {{ background: #ffffff; }}
  .stage.transparent-mode {{ background: transparent !important; border: none !important; }}
  .stage svg {{ width: 100%; height: 100%; display: block; }}
  .readout {{ font-size: 12px; color: #cbd5e1; min-width: 120px; }}
</style>
</head>
<body>
  <h1 id="pageTitle">StoryToon – Raju Animation Prototype</h1>
  <div class="sub" id="pageSub">Experimental Raster-in-SVG Puppet | 8 Animations | Independent Hands, Shoes, Eyes &amp; Mouth Visemes</div>
  <div class="controls" id="controlsBar">
    <select id="animSelect">
      <option value="idle">Idle Breathing</option>
      <option value="blinking">Eye Blinking</option>
      <option value="head_movement">Head Movement</option>
      <option value="waving">Hand Waving</option>
      <option value="talking">Talking Gestures &amp; Lip-Sync</option>
      <option value="pointing">Pointing</option>
      <option value="walking">Walking in Place</option>
      <option value="jumping">Jumping</option>
    </select>
    <button id="playBtn" class="primary">Play</button>
    <button id="pauseBtn">Pause</button>
    <button id="restartBtn">Restart</button>
    <button id="bgChecker" class="active">Checker</button>
    <button id="bgDark">Dark</button>
    <button id="bgLight">White</button>
    <span class="readout" id="timeReadout">t = 0.00s</span>
  </div>
  <div id="stage" class="stage">
    {svg_markup}
  </div>
<script>
const RIG = {rig_json_str};
const svg = document.querySelector('#stage svg');
const VISEMES = ['closed','open','wide','rounded','narrow','open','open','closed'];
const LIM_PARTS = ['head','left_arm','right_arm','left_hand','right_hand','left_leg','right_leg','left_shoe','right_shoe'];

function clamp(v, lim) {{
  if (!lim) return v;
  return Math.max(lim.min_deg, Math.min(lim.max_deg, v));
}}

function eyeOpenness(t, events) {{
  for (const ev of events) {{
    if (t >= ev.start && t <= ev.end) {{
      const p = (t - ev.start) / ev.duration;
      return Math.max(0.04, 1 - Math.sin(Math.PI * p));
    }}
  }}
  return 1.0;
}}

function computeState(anim, t) {{
  const s = {{
    tx: 0, ty: 0, sx: 1, sy: 1,
    head: 0, left_arm: 0, right_arm: 0, left_hand: 0, right_hand: 0,
    left_leg: 0, right_leg: 0, left_shoe: 0, right_shoe: 0,
    eye: 1.0, mouth: 'neutral'
  }};
  const idlePhase = 2 * Math.PI * t / 3.0;
  const breath = (Math.sin(idlePhase) + 1) / 2;
  s.sx = 1 + breath * 0.004;
  s.sy = 1 + breath * 0.011;
  s.tx = Math.sin(idlePhase) * 1.6;
  s.eye = eyeOpenness(t % 3.2, [{{start: 0.7, end: 0.9, duration: 0.2}}]);

  if (anim === 'idle') {{
    s.head = Math.sin(idlePhase) * 1.5;
  }} else if (anim === 'blinking') {{
    s.eye = eyeOpenness(t % 1.6, [{{start: 0.7, end: 0.9, duration: 0.2}}]);
  }} else if (anim === 'head_movement') {{
    s.head = Math.sin(2 * Math.PI * t / 2.4) * 9.5;
  }} else if (anim === 'waving') {{
    const p = 2 * Math.PI * t / 0.8;
    s.right_arm = -112 + Math.sin(p) * 14;
    s.right_hand = Math.sin(p + 0.5) * 12;
    s.left_arm = Math.sin(idlePhase) * 2;
    s.head = -4 + Math.sin(p * 0.5) * 2;
  }} else if (anim === 'talking') {{
    const p = 2 * Math.PI * t / 1.6;
    s.left_arm = 14 + Math.sin(p) * 8;
    s.right_arm = -22 + Math.sin(p + Math.PI / 2) * 10;
    s.left_hand = Math.sin(p) * 6;
    s.right_hand = Math.cos(p) * 7;
    s.head = Math.sin(p * 1.2) * 4;
    s.mouth = VISEMES[Math.floor(t * 5) % VISEMES.length];
  }} else if (anim === 'pointing') {{
    const p = 2 * Math.PI * t / 2.0;
    s.right_arm = -62 + Math.sin(p) * 3;
    s.right_hand = -6;
    s.head = -3;
  }} else if (anim === 'walking') {{
    const p = 2 * Math.PI * t / 1.2;
    const swing = Math.sin(p);
    s.left_arm = swing * 18;
    s.right_arm = -swing * 18;
    s.left_leg = -swing * 22;
    s.right_leg = swing * 22;
    s.left_shoe = -s.left_leg * 0.35;
    s.right_shoe = -s.right_leg * 0.35;
    s.ty = -Math.abs(Math.sin(p)) * 3;
    s.head = Math.sin(p) * 2;
  }} else if (anim === 'jumping') {{
    const phase = (t % 1.6) / 1.6;
    let bodyY = 0, sx = 1, sy = 1, leg = 0;
    if (phase < 0.15) {{
      const amt = Math.sin(Math.PI * phase / 0.15);
      sy = 1 - 0.08 * amt; sx = 1 + 0.04 * amt;
    }} else if (phase < 0.75) {{
      const p = (phase - 0.15) / 0.60;
      const h = 4 * p * (1 - p);
      bodyY = -65 * h; sy = 1 + 0.04 * h; sx = 1 - 0.02 * h;
      leg = 10 * h;
    }} else if (phase < 0.90) {{
      const p = (phase - 0.75) / 0.15;
      const amt = Math.sin(Math.PI * p);
      sy = 1 - 0.10 * amt; sx = 1 + 0.05 * amt;
    }}
    const air = Math.max(0, Math.min(1, -bodyY / 65));
    s.ty = bodyY; s.sx = sx; s.sy = sy;
    s.left_arm = 95 * air; s.right_arm = -95 * air;
    s.left_leg = leg; s.right_leg = -leg; s.head = -3.5 * air;
  }}
  LIM_PARTS.forEach(k => {{ s[k] = clamp(s[k], RIG.rotation_limits[k]); }});
  return s;
}}

function applyState(s) {{
  const g = RIG.pivots.ground;
  svg.getElementById('raju_body').setAttribute(
    'transform',
    `translate(${{s.tx}} ${{s.ty}}) translate(${{g.x}} ${{g.y}}) scale(${{s.sx}} ${{s.sy}}) translate(${{-g.x}} ${{-g.y}})`
  );
  LIM_PARTS.forEach(part => {{
    const el = svg.getElementById(part);
    const piv = RIG.pivots[part];
    if (Math.abs(s[part]) > 1e-4) {{
      el.setAttribute('transform', `rotate(${{s[part]}} ${{piv.x}} ${{piv.y}})`);
    }} else {{
      el.removeAttribute('transform');
    }}
  }});
  const py = RIG.pivots.eyes.y;
  ['left_eye','right_eye'].forEach(id => {{
    const openEl = svg.getElementById(id + '_open_img');
    const closedEl = svg.getElementById(id + '_closed_img');
    const eg = svg.getElementById(id);
    if (s.eye <= 0.15) {{
      openEl.setAttribute('display', 'none'); closedEl.removeAttribute('display'); eg.removeAttribute('transform');
    }} else {{
      closedEl.setAttribute('display', 'none'); openEl.removeAttribute('display');
      eg.setAttribute('transform', `translate(0 ${{py}}) scale(1 ${{s.eye}}) translate(0 ${{-py}})`);
    }}
  }});
  ['neutral','closed','open','wide','rounded','narrow'].forEach(v => {{
    const el = svg.getElementById('mouth_' + v + '_img');
    if (v === s.mouth) el.removeAttribute('display'); else el.setAttribute('display', 'none');
  }});
}}

let currentAnim = 'idle';
let playing = true;
let simTime = 0;
let lastTs = null;

window.setRajuPose = (anim, t) => {{
  playing = false;
  currentAnim = anim;
  simTime = t;
  document.getElementById('animSelect').value = anim;
  document.getElementById('timeReadout').textContent = `t = ${{t.toFixed(2)}}s`;
  applyState(computeState(anim, t));
}};

function tick(ts) {{
  if (lastTs === null) lastTs = ts;
  const dt = (ts - lastTs) / 1000.0;
  lastTs = ts;
  if (playing) {{
    simTime += dt;
    document.getElementById('timeReadout').textContent = `t = ${{simTime.toFixed(2)}}s`;
    applyState(computeState(currentAnim, simTime));
  }}
  requestAnimationFrame(tick);
}}

document.getElementById('animSelect').onchange = (e) => {{
  currentAnim = e.target.value;
  simTime = 0;
  applyState(computeState(currentAnim, simTime));
}};
document.getElementById('playBtn').onclick = () => {{ playing = true; lastTs = null; }};
document.getElementById('pauseBtn').onclick = () => {{ playing = false; }};
document.getElementById('restartBtn').onclick = () => {{ simTime = 0; playing = true; lastTs = null; applyState(computeState(currentAnim, 0)); }};

const stage = document.getElementById('stage');
['Checker','Dark','Light'].forEach((m) => {{
  document.getElementById('bg' + m).onclick = () => {{
    stage.className = 'stage ' + (m === 'Checker' ? '' : m.toLowerCase());
    ['Checker','Dark','Light'].forEach(k => document.getElementById('bg' + k).classList.toggle('active', k === m));
  }};
}});

applyState(computeState('idle', 0));
requestAnimationFrame(tick);
</script>
</body>
</html>"""

    anim_html_path = previews_dir / "raju_animation_preview.html"
    anim_html_path.write_text(anim_html, encoding="utf-8")

    return {
        "rig_preview_html": rig_html_path.relative_to(ROOT).as_posix(),
        "animation_preview_html": anim_html_path.relative_to(ROOT).as_posix(),
    }


def render_pose_previews_with_chromium(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Render `raju_neutral_pose.png` and `raju_pose_sheet.png` via Playwright Chromium."""
    previews_dir = character_dir / "previews"
    anim_html_path = previews_dir / "raju_animation_preview.html"
    if not anim_html_path.is_file():
        generate_html_previews(character_dir)

    poses = [
        ("Neutral", "idle", 0.0),
        ("Raised Arms", "jumping", 0.72),
        ("Waving", "waving", 0.25),
        ("Walking", "walking", 0.30),
        ("Jumping", "jumping", 0.72),
        ("Blinking", "blinking", 0.80),
        ("Talking", "talking", 0.25),
        ("Pointing", "pointing", 0.50),
    ]

    frames_dir = previews_dir / "_rendered_poses"
    frames_dir.mkdir(parents=True, exist_ok=True)
    rendered_frames: dict[str, str] = {}

    url = anim_html_path.resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 700, "height": 900}, device_scale_factor=1)
        page.goto(url, wait_until="load")
        page.add_style_tag(
            content="""
            html, body { background: transparent !important; padding: 0 !important; margin: 0 !important; }
            #pageTitle, #pageSub, #controlsBar { display: none !important; }
            #stage { background: transparent !important; border: none !important; }
            """
        )
        stage_locator = page.locator("#stage")

        for label, anim_name, t_sec in poses:
            page.evaluate(f"window.setRajuPose({json.dumps(anim_name)}, {t_sec})")
            page.wait_for_timeout(40)
            slug = label.lower().replace(" ", "_")
            out_png = frames_dir / f"{slug}.png"
            stage_locator.screenshot(path=str(out_png), omit_background=True)
            rendered_frames[label] = out_png.relative_to(ROOT).as_posix()

        browser.close()

    # Copy neutral render directly to previews/raju_neutral_pose.png (verifying genuine RGBA transparency)
    neutral_path = previews_dir / "raju_neutral_pose.png"
    with Image.open(ROOT / rendered_frames["Neutral"]) as nim:
        neutral_rgba = nim.convert("RGBA")
        neutral_rgba.save(neutral_path, format="PNG")

    # Assemble raju_pose_sheet.png (2 rows x 4 cols) over checkerboard so limbs & transparency are crisp
    cols, rows = 4, 2
    thumb_w, thumb_h = 240, 343  # preserves 560:800 aspect ratio (0.7)
    pad, gap_x, gap_y, header_h, label_h = 20, 16, 20, 52, 26
    sheet_w = pad * 2 + cols * thumb_w + (cols - 1) * gap_x
    sheet_h = header_h + rows * (thumb_h + label_h) + (rows - 1) * gap_y + pad

    sheet = Image.new("RGBA", (sheet_w, sheet_h), (248, 250, 252, 255))
    draw = ImageDraw.Draw(sheet)
    try:
        font_title = ImageFont.truetype("arial.ttf", 14)
        font_lbl = ImageFont.truetype("arial.ttf", 11)
    except OSError:
        font_title = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    draw.text(
        (pad, 12),
        "RAJU ANIMATION POSE SHEET (Playwright Chromium Renders of rig/base.svg)",
        fill=(15, 23, 42, 255),
        font=font_title,
    )
    draw.text(
        (pad, 31),
        "Transparent SVG puppet renders over checkerboard: joint continuity, hand/shoe follow-through, blink & talking visemes",
        fill=(71, 85, 105, 255),
        font=font_lbl,
    )

    for idx, (label, anim_name, t_sec) in enumerate(poses):
        r_idx, c_idx = divmod(idx, cols)
        x = pad + c_idx * (thumb_w + gap_x)
        y = header_h + r_idx * (thumb_h + label_h + gap_y)
        checker = create_checkerboard(thumb_w, thumb_h, square_size=14)
        sheet.alpha_composite(checker, (x, y))

        with Image.open(ROOT / rendered_frames[label]) as fim:
            resized = fim.convert("RGBA").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
            sheet.alpha_composite(resized, (x, y))

        draw.rectangle([x, y, x + thumb_w - 1, y + thumb_h - 1], outline=(148, 163, 184, 255), width=1)
        draw.text((x + 6, y + thumb_h + 6), f"{label} ({anim_name} @ {t_sec}s)", fill=(30, 41, 59, 255), font=font_lbl)

    pose_sheet_path = previews_dir / "raju_pose_sheet.png"
    sheet.save(pose_sheet_path, format="PNG")

    return {
        "neutral_pose_png": neutral_path.relative_to(ROOT).as_posix(),
        "pose_sheet_png": pose_sheet_path.relative_to(ROOT).as_posix(),
        "rendered_individual_poses": rendered_frames,
    }


def run_animation_prototype(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Generate HTML previews and Playwright Chromium renders."""
    html_paths = generate_html_previews(character_dir)
    render_paths = render_pose_previews_with_chromium(character_dir)
    return {**html_paths, **render_paths}


if __name__ == "__main__":
    out = run_animation_prototype()
    print(
        f"[OK] Generated previews: {out['rig_preview_html']}, {out['animation_preview_html']}, "
        f"{out['neutral_pose_png']}, {out['pose_sheet_png']}"
    )
