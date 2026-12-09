"""Interactive Prop and Audio Studio HTML generator for Panchatantra Phase 2C.

Produces `assets/themes/panchatantra/previews/prop_audio_studio.html` with:
- Interactive 1920x1080 Panchatantra scene stage
- Prop selector, state selector, X/Y/scale sliders, animation action preview
- Gajju trunk tip and Chikki paw attachment testing
- Animated environmental effects preview (6 assets)
- Valid relative MP3 playback for 5 music tracks, 12 SFX, and 4 ambience beds
  with preload="metadata", MIME types, loop toggles, volume sliders, and visible errors
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from storytoon.panchatantra_audio_library import AMBIENCE_SPECS, MUSIC_SPECS, SFX_SPECS
from storytoon.panchatantra_env_assets import ENV_ASSET_SPECS, render_env_asset_svg
from storytoon.panchatantra_prop_assets import PROP_DEFINITIONS, load_prop_svg
from storytoon.panchatantra_prop_interaction import CHARACTER_JOINT_ANCHORS

ROOT_DIR = Path(__file__).resolve().parent.parent
PREVIEWS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "previews"
BACKGROUNDS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "backgrounds"
CHARACTERS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "characters"
STUDIO_HTML_PATH = PREVIEWS_DIR / "prop_audio_studio.html"


def _rel_from_previews(target_rel_to_root: str) -> str:
    abs_target = ROOT_DIR / target_rel_to_root
    return os.path.relpath(abs_target, PREVIEWS_DIR).replace(os.sep, "/")


def generate_prop_audio_studio_html(output_path: Path | None = None) -> Path:
    """Build and write the interactive Phase 2C Prop & Audio Studio HTML page."""
    out = output_path or STUDIO_HTML_PATH
    out.parent.mkdir(parents=True, exist_ok=True)

    # Embedded SVG payloads for instant flicker-free state swapping
    props_payload: list[dict[str, Any]] = []
    for spec in PROP_DEFINITIONS:
        pid = spec["prop_id"]
        state_svgs = {st: load_prop_svg(pid, st) for st in spec["states"]}
        props_payload.append({
            "prop_id": pid,
            "display_name": spec["display_name"],
            "category": spec["category"],
            "width": spec["width"],
            "height": spec["height"],
            "default_state": spec["default_state"],
            "states": spec["states"],
            "ground_anchor": spec["ground_anchor"],
            "hold_anchor": spec["hold_anchor"],
            "supported_interactions": spec["supported_interactions"],
            "state_svgs": state_svgs,
        })

    env_payload: list[dict[str, Any]] = []
    for eid, espec in ENV_ASSET_SPECS.items():
        env_payload.append({
            "asset_id": eid,
            "display_name": espec["display_name"],
            "default_x": espec["default_x"],
            "default_y": espec["default_y"],
            "svg": render_env_asset_svg(eid),
        })

    bg_ids = [
        "chikki_flower_garden",
        "enchanted_forest_clearing",
        "forest_riverbank",
        "forest_pathway",
    ]
    bg_payload = [
        {
            "background_id": bid,
            "rel_path": _rel_from_previews(f"assets/themes/panchatantra/backgrounds/{bid}/base.svg"),
        }
        for bid in bg_ids
    ]

    char_payload = {
        "gajju_elephant": {
            "display_name": "Gajju the Elephant",
            "svg_url": _rel_from_previews("assets/themes/panchatantra/characters/gajju_elephant/base.svg"),
            **CHARACTER_JOINT_ANCHORS["gajju_elephant"],
        },
        "chikki_squirrel": {
            "display_name": "Chikki the Squirrel",
            "svg_url": _rel_from_previews("assets/themes/panchatantra/characters/chikki_squirrel/base.svg"),
            **CHARACTER_JOINT_ANCHORS["chikki_squirrel"],
        },
    }

    music_payload = [
        {
            "id": m["track_id"],
            "display_name": m["display_name"],
            "mood": m["mood"],
            "duration_seconds": m["duration_seconds"],
            "src": _rel_from_previews(f"assets/themes/panchatantra/music/{m['track_id']}.mp3"),
        }
        for m in MUSIC_SPECS
    ]
    sfx_payload = [
        {
            "id": s["sfx_id"],
            "display_name": s["display_name"],
            "category": s["category"],
            "src": _rel_from_previews(f"assets/themes/panchatantra/sound_effects/{s['sfx_id']}.mp3"),
        }
        for s in SFX_SPECS
    ]
    ambience_payload = [
        {
            "id": a["ambience_id"],
            "display_name": a["display_name"],
            "duration_seconds": a["duration_seconds"],
            "src": _rel_from_previews(f"assets/themes/panchatantra/audio/ambience/{a['ambience_id']}.mp3"),
        }
        for a in AMBIENCE_SPECS
    ]

    def _audio_cards_html(items: list[dict[str, Any]], group_name: str) -> str:
        blocks = []
        for idx, it in enumerate(items):
            aid = it["id"]
            src = it["src"]
            meta_txt = it.get("mood") or it.get("category") or f"{it.get('duration_seconds', 16)}s loop"
            blocks.append(
                f'<div class="audio-card" data-group="{group_name}" data-id="{aid}">'
                f'<div class="audio-card-head"><strong>{it["display_name"]}</strong>'
                f'<span class="pill">{meta_txt}</span></div>'
                f'<audio id="aud_{group_name}_{aid}" class="track-audio" controls preload="metadata">'
                f'<source src="{src}" type="audio/mpeg" />'
                f"</audio>"
                f'<div class="audio-status" id="st_{group_name}_{aid}">Loading metadata...</div>'
                f"</div>"
            )
        return "".join(blocks)

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>StoryToon Panchatantra Phase 2C — Prop &amp; Audio Studio</title>
<style>
  :root {{
    --bg: #FFFBF2;
    --panel: #FFFFFF;
    --border: #E5D5BE;
    --ink: #2B2118;
    --muted: #6E5D4F;
    --accent: #D97706;
    --accent2: #15803D;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 20px;
    background: var(--bg);
    color: var(--ink);
    font-family: 'Segoe UI', system-ui, sans-serif;
  }}
  h1, h2, h3 {{ margin: 0 0 10px; }}
  .subhead {{ color: var(--muted); margin-bottom: 18px; font-size: 14px; }}
  .layout {{
    display: grid;
    grid-template-columns: 1.55fr 1fr;
    gap: 18px;
    align-items: start;
  }}
  .panel {{
    background: var(--panel);
    border: 2px solid var(--border);
    border-radius: 14px;
    padding: 16px;
    box-shadow: 0 4px 12px rgba(59, 46, 34, 0.06);
  }}
  .stage-wrap {{
    position: relative;
    width: 100%;
    aspect-ratio: 16 / 9;
    background: #E2E8F0;
    border-radius: 12px;
    overflow: hidden;
    border: 2px solid #CBD5E1;
  }}
  .stage-bg {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
  }}
  .stage-layer {{
    position: absolute;
    pointer-events: none;
    transform-origin: center center;
  }}
  #stageCharWrap {{
    width: 28%;
    bottom: 6%;
    left: 22%;
  }}
  #stageCharWrap img {{ width: 100%; height: auto; display: block; }}
  #stagePropWrap {{
    width: 180px;
    height: 180px;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  #stagePropWrap svg {{ width: 100%; height: 100%; }}
  #stageEnvWrap {{
    width: 240px;
    height: 200px;
    left: 58%;
    top: 30%;
  }}
  #stageEnvWrap svg {{ width: 100%; height: 100%; }}
  .controls-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin-bottom: 12px;
  }}
  label {{ display: block; font-size: 12px; font-weight: 700; color: var(--muted); margin-bottom: 4px; }}
  select, input[type="range"] {{ width: 100%; }}
  select {{
    padding: 7px 9px;
    border: 1.5px solid var(--border);
    border-radius: 8px;
    background: #FFFDF8;
    font-size: 13px;
  }}
  .btn-row {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }}
  button {{
    border: none;
    border-radius: 8px;
    padding: 8px 12px;
    font-weight: 600;
    font-size: 13px;
    cursor: pointer;
    background: var(--accent);
    color: #fff;
  }}
  button.secondary {{ background: #475569; }}
  button.green {{ background: var(--accent2); }}
  .audio-mixer-box {{
    margin-top: 14px;
    padding: 12px;
    border-radius: 10px;
    background: #FFFDF7;
    border: 1.5px solid var(--border);
  }}
  .audio-row {{
    display: grid;
    grid-template-columns: 130px 1fr;
    gap: 10px;
    align-items: center;
    margin-bottom: 10px;
  }}
  .audio-status {{ font-size: 11px; color: #0F766E; margin-top: 4px; min-height: 15px; }}
  .audio-status.error {{ color: #DC2626; font-weight: 700; }}
  .audition-section {{ margin-top: 22px; }}
  .audio-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
    gap: 12px;
    margin-top: 10px;
  }}
  .audio-card {{
    background: var(--panel);
    border: 1.5px solid var(--border);
    border-radius: 10px;
    padding: 10px;
  }}
  .audio-card-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 6px;
    font-size: 13px;
  }}
  .pill {{
    background: #FEF3C7;
    color: #92400E;
    border-radius: 999px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
  }}
  audio {{ width: 100%; height: 34px; }}
</style>
</head>
<body>
  <h1>StoryToon — Panchatantra Phase 2C Prop &amp; Audio Studio</h1>
  <div class="subhead">Interactive staging, character joint attachment, environmental effects, and multi-track MP3 playback audit (all Phase 2C assets initially <code>pending_review</code>).</div>

  <div class="layout">
    <div class="panel">
      <div class="stage-wrap" id="sceneStage">
        <img id="stageBgImg" class="stage-bg" src="{bg_payload[0]['rel_path']}" alt="Panchatantra scene background" />
        <div id="stageCharWrap" class="stage-layer"></div>
        <div id="stagePropWrap" class="stage-layer"></div>
        <div id="stageEnvWrap" class="stage-layer"></div>
      </div>
      <div class="btn-row" style="margin-top:12px;">
        <button onclick="runPropAnim('idle')">Preview Idle</button>
        <button onclick="runPropAnim('pickup')">Pick Up</button>
        <button onclick="runPropAnim('water')" class="green">Watering Pour</button>
        <button onclick="runPropAnim('restore')" class="green">Restore Glow</button>
        <button onclick="attachToCharacter()" class="secondary">Attach to Joint</button>
        <button onclick="placeOnGround()" class="secondary">Place on Ground</button>
      </div>
    </div>

    <div class="panel">
      <h3>Prop, Character &amp; Environment Controls</h3>
      <div class="controls-grid">
        <div>
          <label for="bgSelect">Background</label>
          <select id="bgSelect" onchange="updateStage()"></select>
        </div>
        <div>
          <label for="charSelect">Character Preview</label>
          <select id="charSelect" onchange="updateStage()">
            <option value="none">None (Standalone Prop)</option>
            <option value="gajju_elephant" selected>Gajju Elephant</option>
            <option value="chikki_squirrel">Chikki Squirrel</option>
          </select>
        </div>
        <div>
          <label for="propSelect">Story Prop (10)</label>
          <select id="propSelect" onchange="onPropChange()"></select>
        </div>
        <div>
          <label for="propStateSelect">Prop State</label>
          <select id="propStateSelect" onchange="renderActiveProp()"></select>
        </div>
        <div>
          <label for="envSelect">Environmental Effect (6)</label>
          <select id="envSelect" onchange="renderActiveEnv()"></select>
        </div>
        <div>
          <label><input type="checkbox" id="envVisible" checked onchange="renderActiveEnv()" /> Show Env Effect</label>
        </div>
      </div>
      <div class="controls-grid">
        <div>
          <label>Prop X: <span id="propXVal">56%</span></label>
          <input type="range" id="propXSlider" min="5" max="90" value="56" oninput="positionProp()" />
        </div>
        <div>
          <label>Prop Y: <span id="propYVal">64%</span></label>
          <input type="range" id="propYSlider" min="10" max="88" value="64" oninput="positionProp()" />
        </div>
        <div>
          <label>Prop Scale: <span id="propScaleVal">1.0x</span></label>
          <input type="range" id="propScaleSlider" min="0.4" max="2.0" step="0.05" value="1.0" oninput="positionProp()" />
        </div>
        <div>
          <label>Env Intensity: <span id="envIntVal">0.9</span></label>
          <input type="range" id="envIntSlider" min="0.1" max="1.0" step="0.05" value="0.9" oninput="renderActiveEnv()" />
        </div>
      </div>

      <div class="audio-mixer-box">
        <h3>Audio Mixer Preview</h3>
        <div class="audio-row">
          <label>Music Track</label>
          <select id="musicSelect" onchange="loadSelectedAudio('music')"></select>
        </div>
        <audio id="player_music" controls preload="metadata" loop></audio>
        <div class="btn-row" style="margin-bottom:8px;">
          <button onclick="playChannel('music')">Play Music</button>
          <button class="secondary" onclick="pauseChannel('music')">Pause</button>
          <button class="secondary" onclick="restartChannel('music')">Restart</button>
          <label style="display:inline-flex;align-items:center;gap:4px;"><input type="checkbox" id="loop_music" checked onchange="toggleLoop('music')" /> Loop</label>
          <label style="display:inline-flex;align-items:center;gap:6px;">Vol <input type="range" id="vol_music" min="0" max="1" step="0.05" value="0.35" oninput="setVol('music')" style="width:90px;" /></label>
        </div>
        <div class="audio-status" id="status_music"></div>

        <div class="audio-row" style="margin-top:10px;">
          <label>Ambience Track</label>
          <select id="ambienceSelect" onchange="loadSelectedAudio('ambience')"></select>
        </div>
        <audio id="player_ambience" controls preload="metadata" loop></audio>
        <div class="btn-row" style="margin-bottom:8px;">
          <button onclick="playChannel('ambience')">Play Ambience</button>
          <button class="secondary" onclick="pauseChannel('ambience')">Pause</button>
          <button class="secondary" onclick="restartChannel('ambience')">Restart</button>
          <label style="display:inline-flex;align-items:center;gap:4px;"><input type="checkbox" id="loop_ambience" checked onchange="toggleLoop('ambience')" /> Loop</label>
          <label style="display:inline-flex;align-items:center;gap:6px;">Vol <input type="range" id="vol_ambience" min="0" max="1" step="0.05" value="0.25" oninput="setVol('ambience')" style="width:90px;" /></label>
        </div>
        <div class="audio-status" id="status_ambience"></div>

        <div class="audio-row" style="margin-top:10px;">
          <label>Sound Effect</label>
          <select id="sfxSelect" onchange="loadSelectedAudio('sfx')"></select>
        </div>
        <audio id="player_sfx" controls preload="metadata"></audio>
        <div class="btn-row">
          <button onclick="playChannel('sfx')">Trigger SFX</button>
          <button class="secondary" onclick="restartChannel('sfx')">Restart</button>
          <label style="display:inline-flex;align-items:center;gap:4px;"><input type="checkbox" id="loop_sfx" onchange="toggleLoop('sfx')" /> Loop</label>
          <label style="display:inline-flex;align-items:center;gap:6px;">Vol <input type="range" id="vol_sfx" min="0" max="1" step="0.05" value="0.7" oninput="setVol('sfx')" style="width:90px;" /></label>
        </div>
        <div class="audio-status" id="status_sfx"></div>
      </div>
    </div>
  </div>

  <div class="audition-section">
    <h2>Background Music Library (5 Tracks)</h2>
    <div class="audio-grid">{_audio_cards_html(music_payload, 'music')}</div>
  </div>
  <div class="audition-section">
    <h2>Sound Effects Library (12 Effects)</h2>
    <div class="audio-grid">{_audio_cards_html(sfx_payload, 'sfx')}</div>
  </div>
  <div class="audition-section">
    <h2>Environmental Ambience Library (4 Tracks)</h2>
    <div class="audio-grid">{_audio_cards_html(ambience_payload, 'ambience')}</div>
  </div>

<script>
const STUDIO_DATA = {json.dumps({
    "backgrounds": bg_payload,
    "characters": char_payload,
    "props": props_payload,
    "env_assets": env_payload,
    "music": music_payload,
    "sfx": sfx_payload,
    "ambience": ambience_payload,
})};

let propAnimTimer = null;

function initStudio() {{
  const bgSel = document.getElementById('bgSelect');
  STUDIO_DATA.backgrounds.forEach(b => {{
    bgSel.add(new Option(b.background_id, b.background_id));
  }});

  const propSel = document.getElementById('propSelect');
  STUDIO_DATA.props.forEach(p => {{
    propSel.add(new Option(p.display_name, p.prop_id));
  }});

  const envSel = document.getElementById('envSelect');
  STUDIO_DATA.env_assets.forEach(e => {{
    envSel.add(new Option(e.display_name, e.asset_id));
  }});

  const musSel = document.getElementById('musicSelect');
  STUDIO_DATA.music.forEach(m => musSel.add(new Option(m.display_name + ' (' + m.mood + ')', m.id)));

  const ambSel = document.getElementById('ambienceSelect');
  STUDIO_DATA.ambience.forEach(a => ambSel.add(new Option(a.display_name, a.id)));

  const sfxSel = document.getElementById('sfxSelect');
  STUDIO_DATA.sfx.forEach(s => sfxSel.add(new Option(s.display_name + ' (' + s.category + ')', s.id)));

  onPropChange();
  updateStage();
  renderActiveEnv();
  ['music', 'ambience', 'sfx'].forEach(ch => {{
    loadSelectedAudio(ch);
    setVol(ch);
  }});
  wireAuditionStatus();
}}

function wireAuditionStatus() {{
  document.querySelectorAll('audio.track-audio').forEach(el => {{
    const stId = el.id.replace('aud_', 'st_');
    const stEl = document.getElementById(stId);
    const updateMeta = () => {{
      if (stEl) {{
        stEl.className = 'audio-status';
        stEl.textContent = isFinite(el.duration) && el.duration > 0
          ? 'Ready (' + el.duration.toFixed(2) + 's)'
          : 'Metadata loaded';
      }}
    }};
    el.addEventListener('loadedmetadata', updateMeta);
    el.addEventListener('canplay', updateMeta);
    el.addEventListener('error', () => {{
      if (stEl) {{
        stEl.className = 'audio-status error';
        stEl.textContent = 'Audio failed to load (error code ' + (el.error ? el.error.code : '?') + ')';
      }}
    }});
    if (el.readyState >= 1) updateMeta();
  }});
}}

function updateStage() {{
  const bgId = document.getElementById('bgSelect').value;
  const bgObj = STUDIO_DATA.backgrounds.find(b => b.background_id === bgId);
  if (bgObj) document.getElementById('stageBgImg').src = bgObj.rel_path;

  const chId = document.getElementById('charSelect').value;
  const wrap = document.getElementById('stageCharWrap');
  if (chId === 'none') {{
    wrap.innerHTML = '';
  }} else {{
    const ch = STUDIO_DATA.characters[chId];
    wrap.style.width = chId === 'gajju_elephant' ? '33%' : '20%';
    wrap.style.left = chId === 'gajju_elephant' ? '14%' : '24%';
    wrap.innerHTML = '<img src="' + ch.svg_url + '" alt="' + ch.display_name + '" />';
  }}
}}

function onPropChange() {{
  const pid = document.getElementById('propSelect').value;
  const p = STUDIO_DATA.props.find(x => x.prop_id === pid);
  const stSel = document.getElementById('propStateSelect');
  stSel.innerHTML = '';
  p.states.forEach(s => stSel.add(new Option(s, s)));
  stSel.value = p.default_state;
  renderActiveProp();
  positionProp();
}}

function renderActiveProp() {{
  const pid = document.getElementById('propSelect').value;
  const st = document.getElementById('propStateSelect').value;
  const p = STUDIO_DATA.props.find(x => x.prop_id === pid);
  document.getElementById('stagePropWrap').innerHTML = p.state_svgs[st] || '';
}}

function positionProp(dx=0, dy=0, rot=0, scaleMul=1) {{
  const x = parseFloat(document.getElementById('propXSlider').value);
  const y = parseFloat(document.getElementById('propYSlider').value);
  const sc = parseFloat(document.getElementById('propScaleSlider').value);
  document.getElementById('propXVal').textContent = x + '%';
  document.getElementById('propYVal').textContent = y + '%';
  document.getElementById('propScaleVal').textContent = sc.toFixed(2) + 'x';
  const wrap = document.getElementById('stagePropWrap');
  wrap.style.left = x + '%';
  wrap.style.top = y + '%';
  wrap.style.transform = 'translate(-50%, -50%) translate(' + dx + 'px, ' + dy + 'px) scale(' + (sc * scaleMul) + ') rotate(' + rot + 'deg)';
}}

function attachToCharacter() {{
  const ch = document.getElementById('charSelect').value;
  if (ch === 'gajju_elephant') {{
    document.getElementById('propXSlider').value = 43;
    document.getElementById('propYSlider').value = 60;
    document.getElementById('propScaleSlider').value = 0.85;
  }} else if (ch === 'chikki_squirrel') {{
    document.getElementById('propXSlider').value = 38;
    document.getElementById('propYSlider').value = 72;
    document.getElementById('propScaleSlider').value = 0.6;
  }}
  positionProp();
}}

function placeOnGround() {{
  document.getElementById('propXSlider').value = 60;
  document.getElementById('propYSlider').value = 79;
  document.getElementById('propScaleSlider').value = 1.0;
  positionProp();
}}

function runPropAnim(mode) {{
  if (propAnimTimer) clearInterval(propAnimTimer);
  let step = 0;
  if (mode === 'water') {{
    document.getElementById('propSelect').value = 'watering_pot';
    onPropChange();
    document.getElementById('propStateSelect').value = 'pouring_water';
    renderActiveProp();
  }} else if (mode === 'restore') {{
    document.getElementById('propSelect').value = 'colorful_flower_plant';
    onPropChange();
    document.getElementById('propStateSelect').value = 'restored';
    renderActiveProp();
  }}
  propAnimTimer = setInterval(() => {{
    step += 0.12;
    if (step > Math.PI * 2) {{
      clearInterval(propAnimTimer);
      positionProp(0, 0, 0, 1);
      return;
    }}
    if (mode === 'pickup') positionProp(0, -Math.sin(step * 0.5) * 32, -8 * Math.sin(step * 0.5), 1);
    else if (mode === 'water') positionProp(0, Math.sin(step) * 5, 10 * Math.sin(step * 0.5), 1);
    else if (mode === 'restore') positionProp(0, 0, 0, 1 + 0.08 * Math.sin(step));
    else positionProp(0, Math.sin(step) * 8, Math.cos(step) * 3, 1);
  }}, 40);
}}

function renderActiveEnv() {{
  const eid = document.getElementById('envSelect').value;
  const visible = document.getElementById('envVisible').checked;
  const intensity = parseFloat(document.getElementById('envIntSlider').value);
  document.getElementById('envIntVal').textContent = intensity.toFixed(2);
  const wrap = document.getElementById('stageEnvWrap');
  const item = STUDIO_DATA.env_assets.find(e => e.asset_id === eid);
  wrap.style.display = visible ? 'block' : 'none';
  wrap.style.opacity = intensity;
  wrap.innerHTML = item ? item.svg : '';
}}

function loadSelectedAudio(channel) {{
  const selId = document.getElementById(channel + 'Select').value;
  const list = STUDIO_DATA[channel];
  const item = list.find(x => x.id === selId);
  const player = document.getElementById('player_' + channel);
  const st = document.getElementById('status_' + channel);
  if (!item || !player) return;
  player.innerHTML = '<source src="' + item.src + '" type="audio/mpeg" />';
  player.load();
  st.className = 'audio-status';
  st.textContent = 'Loaded source: ' + item.src;
  player.onloadedmetadata = () => {{
    st.className = 'audio-status';
    st.textContent = item.display_name + ' ready (' + player.duration.toFixed(2) + 's)';
  }};
  player.onerror = () => {{
    st.className = 'audio-status error';
    st.textContent = 'Error loading ' + item.src;
  }};
}}

function playChannel(channel) {{
  const player = document.getElementById('player_' + channel);
  player.play().catch(err => {{
    const st = document.getElementById('status_' + channel);
    st.className = 'audio-status error';
    st.textContent = 'Playback error: ' + err.message;
  }});
}}

function pauseChannel(channel) {{
  document.getElementById('player_' + channel).pause();
}}

function restartChannel(channel) {{
  const player = document.getElementById('player_' + channel);
  player.currentTime = 0;
  playChannel(channel);
}}

function toggleLoop(channel) {{
  const player = document.getElementById('player_' + channel);
  player.loop = document.getElementById('loop_' + channel).checked;
}}

function setVol(channel) {{
  const player = document.getElementById('player_' + channel);
  player.volume = parseFloat(document.getElementById('vol_' + channel).value);
}}

window.addEventListener('DOMContentLoaded', initStudio);
</script>
</body>
</html>
"""
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    p = generate_prop_audio_studio_html()
    print(f"Generated Prop & Audio Studio HTML at {p}")
