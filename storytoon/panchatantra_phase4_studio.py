"""Interactive Full-Story Animation Studio & Playwright frame hook generator."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from storytoon.animal_expressions import _mouth_svg_elements
from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import STANDARD_ANIMAL_EMOTIONS, STANDARD_MOUTH_SHAPES
from storytoon.background_animation import load_background
from storytoon.panchatantra_env_assets import ENV_ASSET_SPECS, render_env_asset_svg
from storytoon.panchatantra_prop_assets import PROP_DEFINITIONS, load_prop_svg

ROOT_DIR = Path(__file__).resolve().parent.parent
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
CHARS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "characters"
PREVIEWS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "previews"
FULL_STUDIO_HTML = PREVIEWS_DIR / "full_story_animation_studio.html"


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def _rel_from_previews(rel_to_root: str) -> str:
    return os.path.relpath(ROOT_DIR / rel_to_root, PREVIEWS_DIR).replace(os.sep, "/")


def generate_full_story_studio_html(
    *,
    plan_dir: Path | None = None,
    output_path: Path | None = None,
) -> Path:
    """Build interactive full-story 30 FPS animation studio + deterministic Playwright frame hook."""
    p_dir = plan_dir or PLAN_DIR
    out = output_path or FULL_STUDIO_HTML
    out.parent.mkdir(parents=True, exist_ok=True)

    tl_en = json.loads((p_dir / "timelines" / "master_timeline_en.json").read_text(encoding="utf-8"))
    tl_te = json.loads((p_dir / "timelines" / "master_timeline_te.json").read_text(encoding="utf-8"))
    checklist = json.loads((p_dir / "required_asset_approval_checklist.json").read_text(encoding="utf-8"))

    for tl in (tl_en, tl_te):
        tl["audio"]["complete_mixed_rel"] = _rel_from_previews(tl["audio"]["complete_mixed_path"])
        tl["audio"]["dialogue_only_rel"] = _rel_from_previews(tl["audio"]["dialogue_only_path"])

    # Characters payload (base + 8 expression SVGs + 6 mouth visemes)
    chars_payload: dict[str, Any] = {}
    for cid in ("gajju_elephant", "chikki_squirrel"):
        rig = AnimalCharacterRig(CHARS_DIR / cid)
        expr_svgs = {}
        for emo in STANDARD_ANIMAL_EMOTIONS:
            ep = CHARS_DIR / cid / "expressions" / f"{emo}.svg"
            if ep.is_file():
                expr_svgs[emo] = _strip_xml_decl(ep.read_text(encoding="utf-8"))
        visemes = {
            vis: [
                {"tag": tag, "attrs": attrs}
                for tag, attrs in _mouth_svg_elements(rig.metadata["mouth_config"], vis)
            ]
            for vis in STANDARD_MOUTH_SHAPES
        }
        chars_payload[cid] = {
            "metadata": rig.metadata,
            "base_svg": _strip_xml_decl(rig.source_svg.read_text(encoding="utf-8")),
            "emotion_svgs": expr_svgs,
            "visemes": visemes,
        }

    # Backgrounds payload
    bg_payload: dict[str, Any] = {}
    for bid in (
        "enchanted_forest_clearing",
        "chikki_flower_garden",
        "forest_pathway",
        "forest_riverbank",
    ):
        bg_root, bg_meta = load_background(bid)
        bg_payload[bid] = {
            "metadata": bg_meta,
            "svg": _strip_xml_decl(ET.tostring(bg_root, encoding="unicode")),
        }

    # Props payload (every prop x state SVG + anchors)
    props_payload: dict[str, Any] = {}
    for spec in PROP_DEFINITIONS:
        pid = spec["prop_id"]
        props_payload[pid] = {
            "ground_anchor": spec["ground_anchor"],
            "hold_anchor": spec["hold_anchor"],
            "states": {st: _strip_xml_decl(load_prop_svg(pid, st)) for st in spec["states"]},
        }

    # Environmental overlay SVGs
    env_payload = {
        eid: _strip_xml_decl(render_env_asset_svg(eid))
        for eid in ENV_ASSET_SPECS
    }

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>StoryToon Phase 4 — Full-Story Panchatantra Animation Studio</title>
<style>
  :root {{
    --bg: #0F172A; --card: #1E293B; --border: #334155; --text: #F8FAFC;
    --muted: #94A3B8; --accent: #F59E0B; --green: #22C55E; --blue: #38BDF8;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 18px; background: var(--bg); color: var(--text); font-family: 'Segoe UI', 'Noto Sans Telugu', system-ui, sans-serif; }}
  .wrap {{ max-width: 1380px; margin: 0 auto; }}
  .top {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 12px; }}
  .pill {{ display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; background: rgba(245,158,11,0.16); color: #FBBF24; border: 1px solid rgba(245,158,11,0.4); }}
  .stage-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 14px; }}
  .stage {{ position: relative; width: 100%; aspect-ratio: 16 / 9; background: #000; border-radius: 12px; overflow: hidden; border: 1px solid var(--border); }}
  svg#storyStageSvg {{ width: 100%; height: 100%; display: block; }}
  .hud {{ position: absolute; top: 12px; left: 14px; right: 14px; display: flex; justify-content: space-between; background: rgba(15,23,42,0.8); padding: 7px 14px; border-radius: 9px; font-size: 13px; z-index: 3; }}
  .title-card {{ position: absolute; inset: 0; display: none; flex-direction: column; align-items: center; justify-content: center; background: rgba(15,23,42,0.58); z-index: 4; text-align: center; padding: 24px; }}
  .title-card h2 {{ font-size: 40px; margin: 0 0 10px; color: #FDE68A; text-shadow: 0 3px 12px rgba(0,0,0,0.65); }}
  .title-card p {{ font-size: 22px; margin: 0; color: #F8FAFC; max-width: 78%; }}
  .subtitle {{ position: absolute; left: 50%; transform: translateX(-50%); bottom: 18px; max-width: 82%; background: rgba(15,23,42,0.86); color: #FFFDF7; padding: 10px 20px; border-radius: 10px; font-size: 22px; line-height: 1.38; text-align: center; z-index: 3; }}
  .controls-bar {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-top: 12px; }}
  button, select {{ padding: 7px 12px; border-radius: 8px; border: 1px solid var(--border); background: #0B1220; color: var(--text); font-size: 13px; cursor: pointer; }}
  button.primary {{ background: var(--accent); color: #111827; font-weight: 700; border: none; }}
  .seek-row {{ display: flex; align-items: center; gap: 10px; margin-top: 10px; }}
  input[type="range"] {{ flex: 1; }}
  .scene-strip {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }}
  .scene-btn {{ font-size: 12px; padding: 5px 10px; }}
  .scene-btn.active {{ background: var(--accent); color: #111827; font-weight: 700; border-color: var(--accent); }}
  .audio-status {{ font-size: 12px; color: var(--blue); margin-top: 6px; }}
  .audio-status.err {{ color: #FCA5A5; font-weight: 700; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="top">
    <div>
      <h1 id="studioMainTitle" style="margin:0 0 4px;font-size:22px;">Full-Story Animation Studio</h1>
      <span class="pill" id="approvalBadge">PENDING HUMAN REVIEW: {checklist['approved_count']}/{checklist['total_required_assets']} APPROVED (EXPERIMENTAL PREVIEW)</span>
    </div>
    <div style="display:flex;gap:8px;align-items:center;">
      <label style="font-size:13px;">Language:
        <select id="langSel" onchange="switchLanguage()">
          <option value="en" selected>English (EN)</option>
          <option value="te">Telugu (TE)</option>
        </select>
      </label>
      <label style="font-size:13px;">Audio Mix:
        <select id="mixSel" onchange="loadStoryAudio(true)">
          <option value="complete_mixed" selected>Music + SFX + Ambience + Dialogue</option>
          <option value="dialogue_only">Clean Dialogue Only</option>
        </select>
      </label>
      <button onclick="toggleFullscreen()">Fullscreen</button>
    </div>
  </div>

  <div class="stage-card">
    <div class="stage" id="storyStageContainer">
      <div class="hud">
        <span id="hudLeft">Intro | Speaker: narrator | Emotion: happy</span>
        <span id="hudRight">0.00s / 0.00s | Lip-Sync: closed</span>
      </div>
      <div class="title-card" id="titleOverlay">
        <h2 id="titleOverlayMain"></h2>
        <p id="titleOverlaySub"></p>
      </div>
      <svg id="storyStageSvg" viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg"></svg>
      <div class="subtitle" id="subtitleBar"></div>
    </div>

    <div class="seek-row">
      <button class="primary" onclick="playStory()">Play</button>
      <button onclick="pauseStory()">Pause</button>
      <button onclick="restartStory()">Restart</button>
      <input type="range" id="seekSlider" min="0" max="300" step="0.05" value="0" oninput="onSeekInput()" />
      <span id="timeLabel" style="font-size:13px;min-width:125px;text-align:right;">0.00 / 0.00 s</span>
    </div>

    <div class="controls-bar">
      <label><input type="checkbox" id="subToggle" checked onchange="renderAtTime(masterAudio.currentTime || 0)" /> Subtitles</label>
      <label>Jump to Scene:
        <select id="sceneSel" onchange="jumpToSelectedScene()"></select>
      </label>
      <audio id="masterAudio" controls preload="metadata" style="flex:1;min-width:260px;height:36px;"></audio>
    </div>
    <div class="audio-status" id="audioStatus">Initializing timeline...</div>
    <div class="scene-strip" id="sceneStrip"></div>
  </div>
</div>

<script>
const TIMELINES = {json.dumps({"en": tl_en, "te": tl_te}, ensure_ascii=False)};
const CHARS = {json.dumps(chars_payload)};
const BACKGROUNDS = {json.dumps(bg_payload)};
const PROPS = {json.dumps(props_payload)};
const ENV_FX = {json.dumps(env_payload)};
const SVG_NS = "http://www.w3.org/2000/svg";

const masterAudio = document.getElementById('masterAudio');
const storyStageSvg = document.getElementById('storyStageSvg');
const seekSlider = document.getElementById('seekSlider');
const timeLabel = document.getElementById('timeLabel');
const hudLeft = document.getElementById('hudLeft');
const hudRight = document.getElementById('hudRight');
const subtitleBar = document.getElementById('subtitleBar');
const titleOverlay = document.getElementById('titleOverlay');
const titleOverlayMain = document.getElementById('titleOverlayMain');
const titleOverlaySub = document.getElementById('titleOverlaySub');
const audioStatus = document.getElementById('audioStatus');

let currentLang = 'en';
let mountedSceneId = null;
let curCharExpr = {{ gajju_elephant: '', chikki_squirrel: '' }};
let rafHandle = null;

function prefixNodeIds(el, pfx) {{
  if (el.id) el.id = pfx + el.id;
  ['fill', 'clip-path', 'filter'].forEach(attr => {{
    const v = el.getAttribute && el.getAttribute(attr);
    if (v && v.includes('url(#')) el.setAttribute(attr, v.replaceAll('url(#', 'url(#' + pfx));
  }});
  Array.from(el.children || []).forEach(ch => prefixNodeIds(ch, pfx));
}}

function switchLanguage() {{
  currentLang = document.getElementById('langSel').value;
  mountedSceneId = null;
  curCharExpr = {{ gajju_elephant: '', chikki_squirrel: '' }};
  buildSceneControls();
  loadStoryAudio(false);
  renderAtTime(0);
}}

function buildSceneControls() {{
  const tl = TIMELINES[currentLang];
  document.getElementById('studioMainTitle').textContent = tl.title + ' (' + currentLang.toUpperCase() + ')';
  seekSlider.max = tl.actual_duration_seconds;
  const sel = document.getElementById('sceneSel');
  const strip = document.getElementById('sceneStrip');
  sel.innerHTML = '';
  strip.innerHTML = '';

  const introBtn = document.createElement('button');
  introBtn.className = 'scene-btn';
  introBtn.textContent = 'Intro';
  introBtn.onclick = () => seekTo(0);
  strip.appendChild(introBtn);
  sel.add(new Option('Title Intro (0.0s)', 0));

  tl.scenes.forEach(sc => {{
    sel.add(new Option(`Scene ${{sc.scene_number}}: ${{sc.scene_title}} (${{sc.actual_duration_seconds.toFixed(1)}}s)`, sc.start_seconds));
    const b = document.createElement('button');
    b.className = 'scene-btn';
    b.dataset.sid = sc.scene_id;
    b.textContent = `${{sc.scene_number}}. ${{sc.scene_title}}`;
    b.onclick = () => seekTo(sc.start_seconds);
    strip.appendChild(b);
  }});
}}

function loadStoryAudio(preserveTime) {{
  const tl = TIMELINES[currentLang];
  const prevT = preserveTime ? (masterAudio.currentTime || 0) : 0;
  const wasPlaying = !masterAudio.paused && !masterAudio.ended;
  const mixMode = document.getElementById('mixSel').value;
  const srcUrl = mixMode === 'dialogue_only' ? tl.audio.dialogue_only_rel : tl.audio.complete_mixed_rel;

  masterAudio.innerHTML = `<source src="${{srcUrl}}" type="audio/mpeg" />`;
  masterAudio.load();
  audioStatus.className = 'audio-status';
  audioStatus.textContent = `Loading ${{srcUrl}}...`;
  masterAudio.onloadedmetadata = () => {{
    audioStatus.className = 'audio-status';
    audioStatus.textContent = `Ready (${{masterAudio.duration.toFixed(2)}}s actual MP3 | Timeline: ${{tl.actual_duration_seconds.toFixed(2)}}s | 30 FPS synced)`;
    if (preserveTime) masterAudio.currentTime = Math.min(prevT, masterAudio.duration || prevT);
    if (wasPlaying) masterAudio.play().catch(() => {{}});
  }};
  masterAudio.onerror = () => {{
    audioStatus.className = 'audio-status err';
    audioStatus.textContent = `Audio failed to load: ${{srcUrl}}`;
  }};
}}

function mountSceneDom(sceneObj) {{
  if (mountedSceneId === sceneObj.scene_id) return;
  mountedSceneId = sceneObj.scene_id;
  curCharExpr = {{ gajju_elephant: '', chikki_squirrel: '' }};

  const bgEntry = BACKGROUNDS[sceneObj.background_id] || BACKGROUNDS.chikki_flower_garden;
  const bgDoc = new DOMParser().parseFromString(bgEntry.svg, 'image/svg+xml');
  storyStageSvg.innerHTML = '';

  const camRig = document.createElementNS(SVG_NS, 'g');
  camRig.setAttribute('id', 'camera_rig');
  storyStageSvg.appendChild(camRig);

  Array.from(bgDoc.documentElement.children).forEach(node => {{
    camRig.appendChild(document.importNode(node, true));
  }});

  // Apply lighting preset
  const lp = bgEntry.metadata.lighting_presets[sceneObj.lighting_preset] || bgEntry.metadata.lighting_presets.day;
  const skyOv = camRig.querySelector('#sky_tint_overlay');
  const ambOv = camRig.querySelector('#lighting_ambient_overlay');
  if (skyOv) {{ skyOv.setAttribute('fill', lp.sky_tint); skyOv.setAttribute('opacity', String(lp.sky_tint_opacity)); }}
  if (ambOv) {{ ambOv.setAttribute('fill', lp.ambient_tint); ambOv.setAttribute('opacity', String(lp.ambient_opacity)); }}

  // Character, prop, env containers inside camera_rig above midground before lighting overlays
  const charLayer = document.createElementNS(SVG_NS, 'g');
  charLayer.setAttribute('id', 'stage_characters');
  const propLayer = document.createElementNS(SVG_NS, 'g');
  propLayer.setAttribute('id', 'stage_props');
  const envLayer = document.createElementNS(SVG_NS, 'g');
  envLayer.setAttribute('id', 'stage_env');

  const anchorBefore = camRig.querySelector('#lighting') || camRig.querySelector('#foreground');
  if (anchorBefore) {{
    camRig.insertBefore(propLayer, anchorBefore);
    camRig.insertBefore(charLayer, anchorBefore);
    camRig.insertBefore(envLayer, anchorBefore);
  }} else {{
    camRig.appendChild(propLayer);
    camRig.appendChild(charLayer);
    camRig.appendChild(envLayer);
  }}

  // Mount characters
  sceneObj.characters.forEach(cTrack => {{
    const g = document.createElementNS(SVG_NS, 'g');
    g.setAttribute('id', 'placed_' + cTrack.character_id);
    charLayer.appendChild(g);
    mountCharacterSvg(cTrack.character_id, 'neutral');
  }});

  // Mount props
  sceneObj.props.forEach((pr, idx) => {{
    const pSpec = PROPS[pr.prop_id];
    if (!pSpec) return;
    const rawSvg = pSpec.states[pr.state] || Object.values(pSpec.states)[0];
    if (!rawSvg) return;
    const pDoc = new DOMParser().parseFromString(rawSvg, 'image/svg+xml');
    const g = document.createElementNS(SVG_NS, 'g');
    g.setAttribute('id', `placed_prop_${{idx}}`);
    Array.from(pDoc.documentElement.children).forEach(ch => {{
      const imp = document.importNode(ch, true);
      prefixNodeIds(imp, `p${{idx}}_`);
      g.appendChild(imp);
    }});
    const anch = pr.mode === 'attached_to_joint' ? pSpec.hold_anchor : pSpec.ground_anchor;
    g.setAttribute('transform', `translate(${{pr.x}} ${{pr.y}}) scale(${{pr.scale}}) translate(${{-anch.x}} ${{-anch.y}})`);
    propLayer.appendChild(g);
  }});

  // Mount env overlays
  const envSpots = [[1460, 400], [500, 350], [960, 500]];
  (sceneObj.environmental_effects || []).slice(0, 3).forEach((eid, idx) => {{
    const rawEnv = ENV_FX[eid];
    if (!rawEnv) return;
    const eDoc = new DOMParser().parseFromString(rawEnv, 'image/svg+xml');
    const g = document.createElementNS(SVG_NS, 'g');
    g.setAttribute('id', `placed_env_${{idx}}`);
    const pt = envSpots[idx % envSpots.length];
    g.dataset.baseX = pt[0];
    g.dataset.baseY = pt[1];
    Array.from(eDoc.documentElement.children).forEach(ch => g.appendChild(document.importNode(ch, true)));
    envLayer.appendChild(g);
  }});
}}

function mountCharacterSvg(cid, expr) {{
  if (curCharExpr[cid] === expr) return;
  const box = storyStageSvg.querySelector('#placed_' + cid);
  if (!box) return;
  const ch = CHARS[cid];
  const xmlTxt = ch.emotion_svgs[expr] || ch.base_svg;
  const doc = new DOMParser().parseFromString(xmlTxt, 'image/svg+xml');
  box.innerHTML = '';
  Array.from(doc.documentElement.children).forEach(chNode => box.appendChild(document.importNode(chNode, true)));
  curCharExpr[cid] = expr;
}}

function setJointRot(box, meta, pid, rot, ty=0) {{
  const el = box.querySelector('#' + CSS.escape(pid));
  if (!el) return;
  const pv = (meta.joint_pivots || {{}})[pid] || meta.ground_alignment;
  const px = pv.x !== undefined ? pv.x : pv.anchor_x;
  const py = pv.y !== undefined ? pv.y : pv.ground_y;
  el.setAttribute('transform', `translate(0 ${{ty.toFixed(2)}}) rotate(${{rot.toFixed(2)}} ${{px}} ${{py}})`);
}}

function applyVisemeToChar(cid, viseme) {{
  const box = storyStageSvg.querySelector('#placed_' + cid);
  if (!box) return;
  const mouth = box.querySelector('#mouth');
  if (!mouth) return;
  mouth.innerHTML = '';
  const els = (CHARS[cid].visemes || {{}})[viseme] || [];
  els.forEach(item => {{
    const node = document.createElementNS(SVG_NS, item.tag);
    Object.entries(item.attrs || {{}}).forEach(([k, v]) => node.setAttribute(k, v));
    mouth.appendChild(node);
  }});
}}

function animateSceneCharacters(sceneObj, activeLine, t, localT, viseme) {{
  sceneObj.characters.forEach(cTrack => {{
    const cid = cTrack.character_id;
    const isSpk = activeLine && activeLine.speaker_id === cid;
    let expr = 'neutral';
    let anim = 'idle';
    if (activeLine) {{
      expr = activeLine.emotion || 'neutral';
      anim = isSpk ? (activeLine.rig_animation || 'talking') : (activeLine.listener_reaction || 'head_nodding');
    }} else if (localT < cTrack.walk_in_duration) {{
      anim = 'walking';
    }}
    mountCharacterSvg(cid, expr);

    const box = storyStageSvg.querySelector('#placed_' + cid);
    if (!box) return;
    const rig = CHARS[cid].metadata;
    const ga = rig.ground_alignment;

    // Dynamic horizontal entry path
    let curGroundX = cTrack.target_x;
    if (cTrack.walk_in_duration > 0 && localT < cTrack.walk_in_duration) {{
      const p = Math.min(1, localT / cTrack.walk_in_duration);
      curGroundX = cTrack.start_x + (cTrack.target_x - cTrack.start_x) * p;
    }}
    const drawX = curGroundX - ga.anchor_x * cTrack.svg_scale;
    const drawY = cTrack.ground_y - ga.ground_y * cTrack.svg_scale;
    box.setAttribute('transform', `translate(${{drawX.toFixed(1)}} ${{drawY.toFixed(1)}}) scale(${{cTrack.svg_scale.toFixed(4)}})`);

    Object.keys(rig.joint_pivots || {{}}).forEach(pid => {{
      const el = box.querySelector('#' + CSS.escape(pid));
      if (el) el.removeAttribute('transform');
    }});

    if (anim === 'walking') {{
      const s = Math.sin(t * 5.2);
      const bob = -Math.abs(Math.cos(t * 5.2)) * 5;
      setJointRot(box, rig, rig.body_wrapper_id, 0, bob);
      if (cid === 'gajju_elephant') {{
        setJointRot(box, rig, 'front_right_leg', s * 13);
        setJointRot(box, rig, 'back_left_leg', s * 13);
        setJointRot(box, rig, 'front_left_leg', -s * 13);
        setJointRot(box, rig, 'back_right_leg', -s * 13);
        setJointRot(box, rig, 'trunk_base', s * 6);
      }} else {{
        setJointRot(box, rig, 'right_hindleg', s * 14);
        setJointRot(box, rig, 'left_hindleg', -s * 14);
        setJointRot(box, rig, 'right_foreleg', -s * 12);
      }}
    }} else if (anim === 'happy_reaction' || anim === 'jumping') {{
      const bounce = -Math.abs(Math.sin(t * 5.8)) * (cid === 'chikki_squirrel' ? 16 : 8);
      setJointRot(box, rig, rig.body_wrapper_id, 0, bounce);
      setJointRot(box, rig, 'head', Math.sin(t * 5.8) * 5);
      setJointRot(box, rig, 'tail', Math.sin(t * 6.5) * 11);
    }} else if (anim === 'trunk_movement' && cid === 'gajju_elephant') {{
      setJointRot(box, rig, 'trunk_base', -10 + Math.sin(t * 3.5) * 12);
      setJointRot(box, rig, 'trunk_mid', -6 + Math.sin(t * 3.5 - 0.5) * 13);
      setJointRot(box, rig, 'head', Math.sin(t * 2.5) * 3.5);
    }} else if (anim === 'paw_gestures' && cid === 'chikki_squirrel') {{
      setJointRot(box, rig, 'right_foreleg', -16 + Math.sin(t * 5.0) * 12);
      setJointRot(box, rig, 'head', Math.sin(t * 4.2) * 4);
    }} else {{
      setJointRot(box, rig, 'head', Math.sin(t * 2.2) * 3);
      setJointRot(box, rig, 'tail', Math.sin(t * 2.6) * 5);
    }}

    // Only non-narrator active speaker lip-syncs!
    if (isSpk && viseme) applyVisemeToChar(cid, viseme);
    else applyVisemeToChar(cid, 'closed');
  }});
}}

function renderAtTime(timeSeconds) {{
  const tl = TIMELINES[currentLang];
  const t = Math.max(0, Math.min(tl.actual_duration_seconds, Number(timeSeconds) || 0));
  seekSlider.value = t;
  timeLabel.textContent = `${{t.toFixed(2)}} / ${{tl.actual_duration_seconds.toFixed(2)}} s`;

  const inIntro = t <= tl.intro.end_seconds;
  const inEnding = t >= tl.ending.start_seconds;

  let activeScene = tl.scenes.find(s => t >= s.start_seconds && t <= s.end_seconds);
  if (!activeScene) activeScene = t < tl.scenes[0].start_seconds ? tl.scenes[0] : tl.scenes[tl.scenes.length - 1];

  mountSceneDom(activeScene);
  const localT = Math.max(0, t - activeScene.start_seconds);

  // Highlight active scene pill
  document.querySelectorAll('.scene-btn').forEach(b => {{
    b.classList.toggle('active', b.dataset.sid === activeScene.scene_id);
  }});

  // Title & moral overlays
  if (inIntro) {{
    titleOverlay.style.display = 'flex';
    titleOverlayMain.textContent = tl.title;
    titleOverlaySub.textContent = 'Panchatantra Enchanted Forest • Gajju & Chikki';
  }} else if (inEnding) {{
    titleOverlay.style.display = 'flex';
    titleOverlayMain.textContent = currentLang === 'en' ? 'Story Moral' : 'కథలోని నీతి';
    titleOverlaySub.textContent = tl.moral;
  }} else {{
    titleOverlay.style.display = 'none';
  }}

  // Camera zoom gently breathes toward target
  const camRig = storyStageSvg.querySelector('#camera_rig');
  if (camRig) {{
    const zBase = (activeScene.camera && activeScene.camera.zoom) || 1.0;
    const prog = Math.min(1, localT / Math.max(1, activeScene.actual_duration_seconds));
    const zoom = 1.0 + (zBase - 1.0) * Math.sin(prog * Math.PI * 0.5);
    if (Math.abs(zoom - 1.0) > 0.005) {{
      camRig.setAttribute('transform', `translate(960 540) scale(${{zoom.toFixed(4)}}) translate(-960 -540)`);
    }} else {{
      camRig.removeAttribute('transform');
    }}
  }}

  // Env fx gentle float
  storyStageSvg.querySelectorAll('[id^="placed_env_"]').forEach((el, idx) => {{
    const bx = Number(el.dataset.baseX || 960);
    const by = Number(el.dataset.baseY || 420);
    const dx = Math.sin(t * 1.4 + idx) * 18;
    const dy = Math.cos(t * 1.8 + idx) * 10;
    el.setAttribute('transform', `translate(${{(bx + dx).toFixed(1)}} ${{(by + dy).toFixed(1)}}) scale(0.95)`);
  }});

  const activeLine = activeScene.dialogue.find(d => t >= d.start_seconds && t <= d.end_seconds) || null;
  const frame = Math.round(t * tl.fps);
  const ls = activeLine && activeLine.speaker_id !== 'narrator'
    ? tl.lip_sync_frames.find(f => f.frame === frame && f.speaker_id === activeLine.speaker_id)
    : null;
  const viseme = ls ? ls.mouth_shape : 'closed';

  animateSceneCharacters(activeScene, activeLine, t, localT, viseme);

  // Subtitles
  const sub = tl.subtitles.find(sb => t >= sb.start_seconds && t <= sb.end_seconds);
  const showSub = document.getElementById('subToggle').checked && Boolean(sub);
  subtitleBar.style.display = showSub ? 'block' : 'none';
  if (showSub) subtitleBar.textContent = sub.text;

  const spkTxt = activeLine ? activeLine.speaker_id : (inIntro ? 'narrator (intro)' : 'ambient');
  const emoTxt = activeLine ? activeLine.emotion : 'neutral';
  hudLeft.textContent = `Scene ${{activeScene.scene_number}}/10: ${{activeScene.scene_title}} | Speaker: ${{spkTxt}} | Emotion: ${{emoTxt}}`;
  hudRight.textContent = `${{t.toFixed(2)}}s / ${{tl.actual_duration_seconds.toFixed(2)}}s | Lip-Sync: ${{viseme}}`;
}}

function playStory() {{ masterAudio.play().catch(err => {{ audioStatus.textContent = 'Play error: ' + err.message; }}); }}
function pauseStory() {{ masterAudio.pause(); }}
function seekTo(sec) {{ masterAudio.currentTime = sec; renderAtTime(sec); }}
function restartStory() {{ seekTo(0); playStory(); }}
function onSeekInput() {{ seekTo(parseFloat(seekSlider.value)); }}
function jumpToSelectedScene() {{ seekTo(parseFloat(document.getElementById('sceneSel').value)); }}
function toggleFullscreen() {{
  const el = document.getElementById('storyStageContainer');
  if (document.fullscreenElement) document.exitFullscreen();
  else if (el.requestFullscreen) el.requestFullscreen();
}}

function tick() {{
  if (!masterAudio.paused && !masterAudio.ended) renderAtTime(masterAudio.currentTime || 0);
  rafHandle = requestAnimationFrame(tick);
}}

// Deterministic Playwright frame-rendering compatibility hook for Phase 5 video export
window.__storyRenderAtTime = function(timeSeconds, lang) {{
  if (lang && lang !== currentLang) {{
    document.getElementById('langSel').value = lang;
    switchLanguage();
  }}
  masterAudio.pause();
  renderAtTime(timeSeconds);
  return {{
    time: Number(timeSeconds),
    language: currentLang,
    mountedSceneId: mountedSceneId,
    hudLeft: hudLeft.textContent,
    hudRight: hudRight.textContent,
  }};
}};

window.addEventListener('DOMContentLoaded', () => {{
  buildSceneControls();
  loadStoryAudio(false);
  renderAtTime(0);
  tick();
}});
</script>
</body>
</html>
"""
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    p = generate_full_story_studio_html()
    print(f"Generated Full-Story Animation Studio HTML at {p}")
