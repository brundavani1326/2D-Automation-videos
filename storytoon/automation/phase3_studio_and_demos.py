"""Phase 3 Interactive Generic Studio & Full HD Demo Renderer (zero API calls, cached Gemini WAV reuse)."""

from __future__ import annotations

import http.server
import json
import os
import re
import socketserver
import subprocess
import tempfile
import threading
import wave
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageStat
from playwright.sync_api import sync_playwright

from storytoon.animal_expressions import _mouth_svg_elements
from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import STANDARD_ANIMAL_EMOTIONS, STANDARD_MOUTH_SHAPES
from storytoon.asset_database import ROOT
from storytoon.audio_mixer import SAMPLE_RATE
from storytoon.automation.animation_state_machine import StateSegment, evaluate_character_track
from storytoon.automation.animation_validator import validate_conversation_timeline, validate_walking_frames
from storytoon.automation.conversation_engine import (
    ConversationParticipant,
    ConversationTurn,
    build_conversation_timeline,
    is_blinking_at_time,
    load_cached_gemini_turn_audio,
)
from storytoon.automation.locomotion_profiles import get_locomotion_profile, list_locomotion_profiles
from storytoon.background_animation import load_background
from storytoon.frame_renderer import validate_png
from storytoon.panchatantra_audio_mixer import decode_to_float_mono, mix_audio_layers
from storytoon.panchatantra_phase5_validator import inspect_mp4_comprehensive
from storytoon.video_config import get_ffmpeg

CHARS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters"
STUDIO_HTML_PATH = ROOT / "assets" / "themes" / "panchatantra" / "previews" / "generic_walking_conversation_studio.html"
DEMOS_DIR = ROOT / "output" / "automation_phase3" / "demos"
DEMO_AUDIO_DIR = DEMOS_DIR / "audio"
VISUAL_CHECK_DIR = ROOT / "output" / "automation_phase3" / "visual_checks"
PEACEFUL_AMBIENCE = ROOT / "assets" / "themes" / "panchatantra" / "audio" / "ambience" / "peaceful_forest.mp3"
HAPPY_MUSIC = ROOT / "assets" / "themes" / "panchatantra" / "music" / "happy_forest_morning.mp3"

WALK_DEMO_SPECS: dict[str, dict[str, Any]] = {
    "gajju_walking": {
        "character_id": "gajju_elephant",
        "title": "Gajju Walking Demo — Four-Legged Stride-Locked Quadruped Gait",
        "x_left": 380.0,
        "x_right": 1340.0,
        "ground_y": 935.0,
        "walk_dur": 4.9,
        "mp4_name": "gajju_walking_demo.mp4",
    },
    "chikki_walking": {
        "character_id": "chikki_squirrel",
        "title": "Chikki Walking Demo — Grounded Nimble Short Steps (Zero Continuous Hopping)",
        "x_left": 430.0,
        "x_right": 1360.0,
        "ground_y": 935.0,
        "walk_dur": 4.6,
        "mp4_name": "chikki_walking_demo.mp4",
    },
    "koko_walking": {
        "character_id": "koko_monkey",
        "title": "Koko Walking Demo — Agile Alternating Walk + Arm & Tail Coordination",
        "x_left": 410.0,
        "x_right": 1360.0,
        "ground_y": 935.0,
        "walk_dur": 4.6,
        "mp4_name": "koko_walking_demo.mp4",
    },
}


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def build_walking_demo_timeline(demo_key: str, *, fps: int = 30) -> dict[str, Any]:
    """Generate a single-character left->right->turn->right->left->settle demo timeline."""
    spec = WALK_DEMO_SPECS[demo_key]
    cid = spec["character_id"]
    xl = float(spec["x_left"])
    xr = float(spec["x_right"])
    gy = float(spec["ground_y"])
    wd = float(spec["walk_dur"])
    prof = get_locomotion_profile(cid)

    segments = [
        StateSegment(state="idle", start_s=0.0, end_s=0.35, x0=xl, x1=xl, y=gy, facing="right", emotion="neutral"),
        StateSegment(state="walking", start_s=0.35, end_s=0.35 + wd, x0=xl, x1=xr, y=gy, facing="right", emotion="happy"),
        StateSegment(state="idle", start_s=0.35 + wd, end_s=0.60 + wd, x0=xr, x1=xr, y=gy, facing="right", emotion="neutral"),
        StateSegment(
            state="turning",
            start_s=0.60 + wd,
            end_s=0.90 + wd,
            x0=xr,
            x1=xr,
            y=gy,
            facing="left",
            turn_from_facing="right",
            target_facing="left",
            emotion="curious",
        ),
        StateSegment(state="walking", start_s=0.90 + wd, end_s=0.90 + 2 * wd, x0=xr, x1=xl, y=gy, facing="left", emotion="happy"),
        StateSegment(
            state="turning",
            start_s=0.90 + 2 * wd,
            end_s=1.20 + 2 * wd,
            x0=xl,
            x1=xl,
            y=gy,
            facing="right",
            turn_from_facing="left",
            target_facing="right",
            emotion="happy",
        ),
        StateSegment(state="idle", start_s=1.20 + 2 * wd, end_s=1.65 + 2 * wd, x0=xl, x1=xl, y=gy, facing="right", emotion="happy"),
    ]
    total_dur = segments[-1].end_s
    total_frames = max(1, int(round(total_dur * fps)))

    frames: list[dict[str, Any]] = []
    for idx in range(total_frames):
        t = idx / float(fps)
        pose = evaluate_character_track(
            character_id=cid,
            segments=segments,
            time_s=t,
            scale=prof.default_scale,
        )
        gx = 2.4 if pose["facing"] == "right" else -2.4
        frames.append({
            "frame": idx,
            "time_seconds": round(t, 4),
            "background_id": "enchanted_forest_clearing",
            "speaker_id": "narrator",
            "subtitle": f"{spec['title']} | State: {pose['state'].upper()} | Facing: {pose['facing']}",
            "camera": {"zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0},
            "characters": {
                cid: {
                    "visible": True,
                    "x": pose["x"],
                    "y": pose["y"],
                    "scale": pose["scale"],
                    "scale_x_mult": pose["scale_x_mult"],
                    "facing": pose["facing"],
                    "body_dx": pose["body_dx"],
                    "body_dy": pose["body_dy"],
                    "tilt_deg": pose["tilt_deg"],
                    "state": pose["state"],
                    "emotion": pose["emotion"],
                    "joint_rotations": pose["joint_rotations"],
                    "viseme": "closed",
                    "mouth_openness": 0.0,
                    "is_speaking": False,
                    "blink": is_blinking_at_time(cid, t),
                    "gaze": [gx, 0.2],
                    "estimated_foot_slide_px": pose["estimated_foot_slide_px"],
                    "velocity_px_per_sec": pose["velocity_px_per_sec"],
                }
            },
        })

    return {
        "schema_version": "1.0",
        "demo_id": demo_key,
        "title": spec["title"],
        "background_id": "enchanted_forest_clearing",
        "fps": fps,
        "total_frames": total_frames,
        "duration_seconds": round(total_dur, 4),
        "participants": [cid],
        "frames": frames,
    }


def build_three_char_conversation_demo(*, fps: int = 30) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Build 3-character + narrator conversation timeline reusing cached Gemini WAVs (ZERO API calls)."""
    participants = [
        ConversationParticipant(
            character_id="gajju_elephant",
            start_x=310.0,
            walk_in_to_x=490.0,
            walk_in_duration_s=1.8,
            ground_y=935.0,
            initial_facing="right",
        ),
        ConversationParticipant(
            character_id="chikki_squirrel",
            start_x=740.0,
            walk_in_to_x=870.0,
            walk_in_duration_s=1.5,
            ground_y=935.0,
            initial_facing="right",
        ),
        ConversationParticipant(
            character_id="koko_monkey",
            start_x=1470.0,
            walk_in_to_x=1250.0,
            walk_in_duration_s=1.7,
            ground_y=935.0,
            initial_facing="left",
        ),
    ]

    cached_specs = [
        {
            "turn_id": "turn_01_narrator",
            "speaker_id": "narrator",
            "wav": "output/koko_story/audio/en/s1_l1.wav",
            "target_character_id": None,
            "emotion": "happy",
            "listener_reactions": {},
        },
        {
            "turn_id": "turn_02_chikki",
            "speaker_id": "chikki_squirrel",
            "wav": "output/koko_story/audio/en/s1_l2.wav",
            "target_character_id": "gajju_elephant",
            "emotion": "happy",
            "listener_reactions": {"koko_monkey": {"state": "reacting", "emotion": "happy", "gesture": "happy_nod"}},
        },
        {
            "turn_id": "turn_03_gajju",
            "speaker_id": "gajju_elephant",
            "wav": "output/koko_story/audio/en/s1_l3.wav",
            "target_character_id": "chikki_squirrel",
            "emotion": "happy",
            "listener_reactions": {"chikki_squirrel": {"state": "reacting", "emotion": "happy", "gesture": "happy_nod"}},
        },
        {
            "turn_id": "turn_04_koko",
            "speaker_id": "koko_monkey",
            "wav": "output/koko_story/audio/en/s6_l2.wav",
            "target_character_id": "gajju_elephant",
            "emotion": "happy",
            "listener_reactions": {
                "gajju_elephant": {"state": "reacting", "emotion": "happy", "gesture": "happy_nod"},
                "chikki_squirrel": {"state": "reacting", "emotion": "excited", "gesture": "happy_nod"},
            },
        },
    ]

    turns: list[ConversationTurn] = []
    audio_entries: list[dict[str, Any]] = []
    for sp in cached_specs:
        info = load_cached_gemini_turn_audio(sp["wav"], base_root=ROOT)
        turns.append(
            ConversationTurn(
                turn_id=sp["turn_id"],
                speaker_id=sp["speaker_id"],
                text=info["text"],
                duration_s=info["duration_s"],
                target_character_id=sp["target_character_id"],
                emotion=sp["emotion"],
                intensity=0.80,
                audio_path=sp["wav"],
                listener_reactions=sp["listener_reactions"],
                language="en",
            )
        )
        audio_entries.append({"turn_id": sp["turn_id"], **info})

    tl = build_conversation_timeline(
        participants=participants,
        turns=turns,
        background_id="enchanted_forest_clearing",
        fps=fps,
        pause_between_turns_s=0.35,
    )
    tl["demo_id"] = "three_character_conversation"
    tl["title"] = "Three-Character Conversation Demo (Gajju, Chikki, Koko + Narrator)"
    return tl, audio_entries


def build_two_char_conversation_demo(*, fps: int = 30) -> dict[str, Any]:
    """Interactive studio preset for 2-character conversation (Gajju & Chikki)."""
    participants = [
        ConversationParticipant(character_id="gajju_elephant", start_x=430.0, walk_in_to_x=640.0, walk_in_duration_s=1.4, ground_y=935.0, initial_facing="right"),
        ConversationParticipant(character_id="chikki_squirrel", start_x=1360.0, walk_in_to_x=1140.0, walk_in_duration_s=1.4, ground_y=935.0, initial_facing="left"),
    ]
    c_info = load_cached_gemini_turn_audio("output/koko_story/audio/en/s1_l2.wav", base_root=ROOT)
    g_info = load_cached_gemini_turn_audio("output/koko_story/audio/en/s1_l3.wav", base_root=ROOT)
    turns = [
        ConversationTurn(
            turn_id="two_chikki",
            speaker_id="chikki_squirrel",
            text=c_info["text"],
            duration_s=c_info["duration_s"],
            target_character_id="gajju_elephant",
            emotion="happy",
            audio_path="output/koko_story/audio/en/s1_l2.wav",
        ),
        ConversationTurn(
            turn_id="two_gajju",
            speaker_id="gajju_elephant",
            text=g_info["text"],
            duration_s=g_info["duration_s"],
            target_character_id="chikki_squirrel",
            emotion="happy",
            audio_path="output/koko_story/audio/en/s1_l3.wav",
        ),
    ]
    tl = build_conversation_timeline(participants=participants, turns=turns, background_id="enchanted_forest_clearing", fps=fps, pause_between_turns_s=0.3)
    tl["demo_id"] = "two_character_conversation"
    tl["title"] = "Two-Character Conversation Preset (Gajju & Chikki)"
    return tl


def _mix_conversation_audio(timeline: dict[str, Any], audio_entries: list[dict[str, Any]], out_wav: Path) -> Path:
    total_dur = float(timeline["duration_seconds"])
    total_n = max(1, int(round(total_dur * SAMPLE_RATE)))
    dlg_buf = np.zeros(total_n, dtype=np.float32)

    by_id = {w["turn_id"]: w for w in timeline["turn_windows"]}
    for entry in audio_entries:
        win = by_id[entry["turn_id"]]
        clip = decode_to_float_mono(ROOT / entry["audio_path"])
        s_idx = max(0, int(round(win["start_s"] * SAMPLE_RATE)))
        span = min(len(clip), total_n - s_idx)
        if span > 0:
            dlg_buf[s_idx : s_idx + span] += clip[:span]

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    music_segs = [{"path": str(HAPPY_MUSIC), "start_seconds": 0.0, "end_seconds": total_dur}]
    mix_audio_layers(
        dialogue_samples=dlg_buf,
        music_segments=music_segs,
        ambience_path=PEACEFUL_AMBIENCE,
        output_wav=out_wav,
        dialogue_volume=1.0,
        music_volume=0.11,
        ambience_volume=0.09,
        total_duration_seconds=total_dur,
    )
    return out_wav


def _build_silent_or_ambient_audio(duration_s: float, out_wav: Path) -> Path:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    mix_audio_layers(
        dialogue_samples=np.zeros(int(round(duration_s * SAMPLE_RATE)), dtype=np.float32),
        ambience_path=PEACEFUL_AMBIENCE,
        output_wav=out_wav,
        dialogue_volume=0.0,
        music_volume=0.0,
        ambience_volume=0.14,
        total_duration_seconds=duration_s,
    )
    return out_wav


def generate_phase3_studio_html(timelines: dict[str, dict[str, Any]]) -> Path:
    """Create the interactive Phase 3 Generic Walking & Conversation Studio HTML + Playwright render hook."""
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

    bg_root, _ = load_background("enchanted_forest_clearing")
    bg_svg = _strip_xml_decl(ET.tostring(bg_root, encoding="unicode"))
    profiles_json = list_locomotion_profiles()

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>StoryToon Phase 3 — Generic Natural Walking &amp; Conversation Studio</title>
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0; width: 100%; height: 100%;
    background: #0b1220; color: #f8fafc;
    font-family: "Segoe UI", Arial, sans-serif;
    overflow: hidden;
  }}
  #stageWrap {{
    position: relative; width: 100vw; height: 100vh; display: flex;
    align-items: center; justify-content: center; background: #0b1220;
  }}
  #storyStageContainer {{
    position: relative; width: 1920px; height: 1080px;
    transform-origin: center center; overflow: hidden;
  }}
  #stageRootSvg {{ width: 1920px; height: 1080px; display: block; }}
  #subtitleBox {{
    position: absolute; left: 50%; bottom: 28px; transform: translateX(-50%);
    max-width: 1520px; padding: 14px 32px; border-radius: 16px;
    background: rgba(12, 18, 30, 0.84); border: 1.5px solid rgba(255,255,255,0.18);
    color: #fff; font-size: 30px; line-height: 1.38; font-weight: 600;
    text-align: center; pointer-events: none; display: none;
  }}
  .spk-badge {{
    display: inline-block; font-size: 19px; font-weight: 700;
    padding: 3px 12px; border-radius: 999px; margin-right: 10px;
  }}
  #studioHud {{
    position: fixed; top: 14px; left: 50%; transform: translateX(-50%);
    z-index: 40; display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
    background: rgba(15, 23, 42, 0.90); border: 1px solid rgba(148,163,184,0.35);
    border-radius: 14px; padding: 10px 14px; max-width: 96vw;
    box-shadow: 0 10px 28px rgba(0,0,0,0.45);
  }}
  #studioHud select, #studioHud button, #studioHud input {{
    background: #1e293b; color: #f8fafc; border: 1px solid #475569;
    border-radius: 8px; padding: 5px 10px; font-size: 13px; cursor: pointer;
  }}
  #studioHud button.active {{ background: #2563eb; border-color: #60a5fa; }}
  #studioHud label {{ font-size: 12px; color: #cbd5e1; display: inline-flex; align-items: center; gap: 5px; }}
  #telemetryBar {{ font-size: 12px; color: #93c5fd; font-family: Consolas, monospace; margin-left: 6px; }}
  body.headless-capture #studioHud {{ display: none !important; }}
</style>
</head>
<body>
<div id="studioHud">
  <label>Character
    <select id="charSelect">
      <option value="gajju_elephant">Gajju (Elephant)</option>
      <option value="chikki_squirrel">Chikki (Squirrel)</option>
      <option value="koko_monkey">Koko (Monkey)</option>
      <option value="all_three_cast">All 3 Friends (Cast)</option>
    </select>
  </label>
  <button id="playBtn">Pause</button>
  <label>Speed <input id="speedSlider" type="range" min="0.25" max="2.0" step="0.25" value="1.0"><span id="speedLbl">1.00x</span></label>
  <button class="modeBtn" data-mode="walk_left">Walk Left</button>
  <button class="modeBtn" data-mode="walk_right">Walk Right</button>
  <button class="modeBtn" data-mode="stand">Stand</button>
  <button class="modeBtn" data-mode="talk">Talk</button>
  <button class="modeBtn" data-mode="listen">Listen</button>
  <button class="modeBtn" data-mode="two_char_convo">2-Char Convo</button>
  <button class="modeBtn active" data-mode="three_char_convo">3-Char Convo</button>
  <label>Emotion
    <select id="emotionSelect">
      <option value="neutral">neutral</option>
      <option value="happy" selected>happy</option>
      <option value="curious">curious</option>
      <option value="excited">excited</option>
      <option value="sad">sad</option>
      <option value="surprised">surprised</option>
    </select>
  </label>
  <label>Frame <input id="frameSlider" type="range" min="0" max="100" value="0" style="width:150px;"><span id="frameLbl">0/0</span></label>
  <label><input id="groundGuideChk" type="checkbox" checked> Ground Guide</label>
  <label><input id="jointGuideChk" type="checkbox"> Rig Joint Guide</label>
  <span id="telemetryBar">state=walking</span>
</div>

<div id="stageWrap">
  <div id="storyStageContainer">
    <svg id="stageRootSvg" viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg"></svg>
    <div id="subtitleBox"><span id="spkBadge" class="spk-badge"></span><span id="subText"></span></div>
  </div>
</div>

<script>
const SVG_NS = "http://www.w3.org/2000/svg";
const CHARS = {json.dumps(chars_payload, ensure_ascii=False)};
const BG_SVG = {json.dumps(bg_svg, ensure_ascii=False)};
const PROFILES = {json.dumps(profiles_json, ensure_ascii=False)};
const TIMELINES = {json.dumps(timelines, ensure_ascii=False)};

let bgMounted = false;
let curExpr = {{ gajju_elephant: null, chikki_squirrel: null, koko_monkey: null }};
let curDemoKey = 'three_character_conversation';
let liveMode = 'three_char_convo';
let selectedChar = 'gajju_elephant';
let selectedEmotion = 'happy';
let playing = true;
let playbackSpeed = 1.0;
let curFrameIdx = 0;
let lastTick = performance.now();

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

function ensureBackgroundMounted() {{
  if (bgMounted) return;
  const root = document.getElementById('stageRootSvg');
  const doc = new DOMParser().parseFromString(BG_SVG, 'image/svg+xml');
  root.innerHTML = '';
  Array.from(doc.documentElement.children).forEach(ch => root.appendChild(document.importNode(ch, true)));

  const camRig = root.querySelector('#camera_rig') || root;
  const charLayer = document.createElementNS(SVG_NS, 'g');
  charLayer.setAttribute('id', 'phase3_char_layer');
  const guideLayer = document.createElementNS(SVG_NS, 'g');
  guideLayer.setAttribute('id', 'phase3_guide_layer');

  const anchorBefore = camRig.querySelector('#lighting') || camRig.querySelector('#foreground');
  if (anchorBefore) {{
    camRig.insertBefore(charLayer, anchorBefore);
    camRig.insertBefore(guideLayer, anchorBefore);
  }} else {{
    camRig.appendChild(charLayer);
    camRig.appendChild(guideLayer);
  }}

  for (const cid of ['gajju_elephant', 'koko_monkey', 'chikki_squirrel']) {{
    const g = document.createElementNS(SVG_NS, 'g');
    g.setAttribute('id', 'placed_' + cid);
    charLayer.appendChild(g);
    mountChar(cid, 'neutral');
  }}

  // Crisp Ground Alignment Guide y=935
  const gLine = document.createElementNS(SVG_NS, 'line');
  gLine.setAttribute('id', 'groundAlignmentLine');
  gLine.setAttribute('x1', '120'); gLine.setAttribute('x2', '1800');
  gLine.setAttribute('y1', '935'); gLine.setAttribute('y2', '935');
  gLine.setAttribute('stroke', '#22c55e'); gLine.setAttribute('stroke-width', '2.5');
  gLine.setAttribute('stroke-dasharray', '12 8'); gLine.setAttribute('opacity', '0.72');
  guideLayer.appendChild(gLine);

  const jointMarkers = document.createElementNS(SVG_NS, 'g');
  jointMarkers.setAttribute('id', 'jointGuideGroup');
  guideLayer.appendChild(jointMarkers);

  bgMounted = true;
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
  const xMult = fChar.scale_x_mult !== undefined ? fChar.scale_x_mult : 1.0;
  const wx = fChar.x + fChar.body_dx;
  const wy = fChar.y + fChar.body_dy;
  const sx = sign * fChar.scale * xMult;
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

function renderGuides(f) {{
  const gLine = document.getElementById('groundAlignmentLine');
  const showGround = document.getElementById('groundGuideChk').checked && !document.body.classList.contains('headless-capture');
  gLine.style.display = showGround ? '' : 'none';

  const jg = document.getElementById('jointGuideGroup');
  jg.innerHTML = '';
  if (!document.getElementById('jointGuideChk').checked || document.body.classList.contains('headless-capture')) return;
  for (const [cid, c] of Object.entries(f.characters || {{}})) {{
    if (!c.visible) continue;
    const ga = CHARS[cid].metadata.ground_alignment;
    const pv = CHARS[cid].metadata.joint_pivots || {{}};
    const sign = c.facing === 'left' ? -1 : 1;
    const anchorDot = document.createElementNS(SVG_NS, 'circle');
    anchorDot.setAttribute('cx', c.x); anchorDot.setAttribute('cy', c.y);
    anchorDot.setAttribute('r', '7'); anchorDot.setAttribute('fill', '#22c55e');
    jg.appendChild(anchorDot);
    for (const pt of Object.values(pv)) {{
      const wx = c.x + c.body_dx + sign * (pt.x - ga.anchor_x) * c.scale;
      const wy = c.y + c.body_dy + (pt.y - ga.ground_y) * c.scale;
      const dot = document.createElementNS(SVG_NS, 'circle');
      dot.setAttribute('cx', wx.toFixed(1)); dot.setAttribute('cy', wy.toFixed(1));
      dot.setAttribute('r', '4.2'); dot.setAttribute('fill', '#38bdf8');
      jg.appendChild(dot);
    }}
  }}
}}

function renderFrameObj(f) {{
  ensureBackgroundMounted();
  for (const cid of ['gajju_elephant', 'chikki_squirrel', 'koko_monkey']) {{
    applyCharPose(cid, (f.characters || {{}})[cid]);
  }}
  renderGuides(f);

  const subBox = document.getElementById('subtitleBox');
  const badge = document.getElementById('spkBadge');
  const subTxt = document.getElementById('subText');
  if (f.subtitle && f.subtitle.trim()) {{
    subBox.style.display = 'block';
    const names = {{ narrator: 'Narrator', gajju_elephant: 'Gajju', chikki_squirrel: 'Chikki', koko_monkey: 'Koko' }};
    const colors = {{ narrator: '#475569', gajju_elephant: '#2563eb', chikki_squirrel: '#d97706', koko_monkey: '#b45309' }};
    badge.textContent = names[f.speaker_id] || 'Studio';
    badge.style.background = colors[f.speaker_id] || '#334155';
    subTxt.textContent = f.subtitle;
  }} else {{
    subBox.style.display = 'none';
  }}

  const parts = Object.entries(f.characters || {{}}).filter(([,v]) => v && v.visible);
  const tel = parts.map(([k, v]) => `${{k.split('_')[0]}}:${{v.state}}(${{v.facing}},dy=${{v.body_dy}})`).join(' | ');
  document.getElementById('telemetryBar').textContent = tel;
}}

window.__phase3RenderFrame = function(demoKey, frameIdx, hideControls = true) {{
  if (hideControls) document.body.classList.add('headless-capture');
  else document.body.classList.remove('headless-capture');
  const tl = TIMELINES[demoKey];
  if (!tl) throw new Error('Unknown demoKey: ' + demoKey);
  const idx = Math.max(0, Math.min(tl.frames.length - 1, frameIdx));
  renderFrameObj(tl.frames[idx]);
  return idx;
}};

function fitStage() {{
  if (document.body.classList.contains('headless-capture')) {{
    document.getElementById('storyStageContainer').style.transform = 'none';
    return;
  }}
  const s = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
  document.getElementById('storyStageContainer').style.transform = `scale(${{s.toFixed(4)}})`;
}}
window.addEventListener('resize', fitStage);

function activeTimeline() {{
  if (liveMode === 'two_char_convo') return TIMELINES['two_character_conversation'];
  if (liveMode === 'three_char_convo') return TIMELINES['three_character_conversation'];
  const cid = selectedChar === 'all_three_cast' ? 'gajju_elephant' : selectedChar;
  const map = {{ gajju_elephant: 'gajju_walking', chikki_squirrel: 'chikki_walking', koko_monkey: 'koko_walking' }};
  return TIMELINES[map[cid] || 'gajju_walking'];
}}

function evaluateInteractiveFrame(tSec) {{
  const tl = activeTimeline();
  if (liveMode === 'two_char_convo' || liveMode === 'three_char_convo') {{
    const idx = curFrameIdx % tl.frames.length;
    return tl.frames[idx];
  }}
  const cid = selectedChar === 'all_three_cast' ? 'gajju_elephant' : selectedChar;
  const prof = PROFILES[cid];
  const baseIdx = curFrameIdx % tl.frames.length;
  const refFrame = JSON.parse(JSON.stringify(tl.frames[baseIdx]));
  const c = refFrame.characters[cid];
  if (liveMode === 'walk_left') {{
    c.facing = 'left';
    c.emotion = selectedEmotion;
  }} else if (liveMode === 'walk_right') {{
    c.facing = 'right';
    c.emotion = selectedEmotion;
  }} else if (liveMode === 'stand') {{
    c.x = 960; c.body_dy = 0; c.tilt_deg = 0; c.state = 'idle';
    c.emotion = selectedEmotion;
    c.joint_rotations = Object.fromEntries(Object.keys(c.joint_rotations).map(k => [k, 0]));
  }} else if (liveMode === 'talk') {{
    c.x = 960; c.body_dy = 0; c.state = 'talking'; c.emotion = selectedEmotion;
    const osc = Math.abs(Math.sin(tSec * 12.0));
    c.viseme = osc > 0.5 ? 'open' : (osc > 0.25 ? 'mid' : 'small');
    c.joint_rotations.head = Number((Math.sin(tSec * 4.5) * 5.0).toFixed(2));
  }} else if (liveMode === 'listen') {{
    c.x = 960; c.body_dy = 0; c.state = 'listening'; c.emotion = selectedEmotion;
    c.viseme = 'closed';
    c.joint_rotations.head = Number((2.5 + Math.sin(tSec * 2.2) * 2.5).toFixed(2));
  }}
  refFrame.subtitle = `${{cid}} | Mode: ${{liveMode}} | Emotion: ${{selectedEmotion}}`;
  refFrame.speaker_id = liveMode === 'talk' ? cid : 'narrator';
  return refFrame;
}}

function syncSliderBounds() {{
  const tl = activeTimeline();
  const s = document.getElementById('frameSlider');
  s.max = String(Math.max(0, tl.frames.length - 1));
  if (curFrameIdx >= tl.frames.length) curFrameIdx = 0;
  s.value = String(curFrameIdx);
  document.getElementById('frameLbl').textContent = `${{curFrameIdx}}/${{tl.frames.length - 1}}`;
}}

document.getElementById('charSelect').addEventListener('change', e => {{
  selectedChar = e.target.value;
  if (selectedChar === 'all_three_cast') liveMode = 'three_char_convo';
  curFrameIdx = 0;
  syncSliderBounds();
}});
document.getElementById('emotionSelect').addEventListener('change', e => {{ selectedEmotion = e.target.value; }});
document.getElementById('playBtn').addEventListener('click', e => {{
  playing = !playing;
  e.target.textContent = playing ? 'Pause' : 'Play';
}});
document.getElementById('speedSlider').addEventListener('input', e => {{
  playbackSpeed = Number(e.target.value);
  document.getElementById('speedLbl').textContent = playbackSpeed.toFixed(2) + 'x';
}});
document.getElementById('frameSlider').addEventListener('input', e => {{
  playing = false;
  document.getElementById('playBtn').textContent = 'Play';
  curFrameIdx = Number(e.target.value);
  renderFrameObj(evaluateInteractiveFrame(curFrameIdx / 30.0));
  document.getElementById('frameLbl').textContent = `${{curFrameIdx}}/${{document.getElementById('frameSlider').max}}`;
}});
document.querySelectorAll('.modeBtn').forEach(btn => {{
  btn.addEventListener('click', () => {{
    document.querySelectorAll('.modeBtn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    liveMode = btn.dataset.mode;
    curFrameIdx = 0;
    syncSliderBounds();
  }});
}});

function tick(now) {{
  if (!document.body.classList.contains('headless-capture')) {{
    const dt = (now - lastTick) / 1000.0;
    if (playing && dt >= (1.0 / (30.0 * playbackSpeed))) {{
      lastTick = now;
      const tl = activeTimeline();
      curFrameIdx = (curFrameIdx + 1) % tl.frames.length;
      document.getElementById('frameSlider').value = String(curFrameIdx);
      document.getElementById('frameLbl').textContent = `${{curFrameIdx}}/${{tl.frames.length - 1}}`;
      renderFrameObj(evaluateInteractiveFrame(curFrameIdx / 30.0));
    }}
  }}
  requestAnimationFrame(tick);
}}

fitStage();
syncSliderBounds();
renderFrameObj(TIMELINES['three_character_conversation'].frames[0]);
requestAnimationFrame(tick);
</script>
</body>
</html>
"""
    STUDIO_HTML_PATH.parent.mkdir(parents=True, exist_ok=True)
    STUDIO_HTML_PATH.write_text(html, encoding="utf-8")
    return STUDIO_HTML_PATH


def _render_timeline_to_mp4(
    *,
    demo_key: str,
    timeline: dict[str, Any],
    wav_path: Path,
    out_mp4: Path,
    studio_html: Path,
) -> dict[str, Any]:
    """Render deterministic timeline frames via Chromium + FFmpeg to 1920x1080 30 FPS H.264/AAC MP4."""
    ffmpeg = get_ffmpeg()
    n_frames = int(timeline["total_frames"])
    fps = int(timeline["fps"])
    dur = float(timeline["duration_seconds"])
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        frames_dir = Path(tmp) / demo_key
        frames_dir.mkdir(parents=True, exist_ok=True)

        class _Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, directory=str(studio_html.parent), **kwargs)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                pass

        with socketserver.TCPServer(("127.0.0.1", 0), _Handler) as httpd:
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
                    page = ctx.new_page()
                    page.goto(f"http://127.0.0.1:{port}/{studio_html.name}", wait_until="load")
                    for idx in range(n_frames):
                        page.evaluate(f"window.__phase3RenderFrame({json.dumps(demo_key)}, {idx}, true);")
                        fpath = frames_dir / f"frame_{idx:05d}.jpg"
                        page.screenshot(path=str(fpath), type="jpeg", quality=92)
                    ctx.close()
                    browser.close()
            finally:
                httpd.shutdown()
                httpd.server_close()

        tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")
        try:
            subprocess.run(
                [
                    ffmpeg, "-y", "-v", "error",
                    "-framerate", str(fps),
                    "-i", str(frames_dir / "frame_%05d.jpg"),
                    "-i", str(wav_path),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "1",
                    "-movflags", "+faststart", "-t", f"{n_frames / float(fps):.4f}",
                    str(tmp_mp4),
                ],
                check=True,
            )
            tmp_mp4.replace(out_mp4)
        finally:
            tmp_mp4.unlink(missing_ok=True)

    comp = inspect_mp4_comprehensive(
        out_mp4,
        expected_frames=n_frames,
        expected_duration=dur,
        tolerance_ms=90.0,
    )
    return comp


def extract_visual_check_frames(demo_key: str, mp4_path: Path, timeline: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract sequential moving PNG frames directly from a rendered MP4 for visual inspection."""
    ffmpeg = get_ffmpeg()
    dur = float(timeline["duration_seconds"])
    out_dir = VISUAL_CHECK_DIR / demo_key
    out_dir.mkdir(parents=True, exist_ok=True)
    # 5 spread sample points across key beats (start move, mid stride 1, turn/mid, stride 2, settle)
    fractions = (0.14, 0.30, 0.49, 0.68, 0.90)
    results: list[dict[str, Any]] = []
    for idx, frac in enumerate(fractions, start=1):
        ts = max(0.1, min(dur - 0.1, dur * frac))
        png_p = out_dir / f"seq_{idx:02d}_{ts:.2f}s.png"
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(mp4_path), "-frames:v", "1", str(png_p)],
            check=True,
        )
        validate_png(png_p, 1920, 1080)
        with Image.open(png_p) as im:
            stat = ImageStat.Stat(im.convert("RGB"))
            std = round(sum(stat.stddev) / 3.0, 2)
        results.append({
            "frame_sample": idx,
            "timestamp_s": round(ts, 2),
            "rgb_stddev": std,
            "blank": std < 4.0,
            "path": png_p.relative_to(ROOT).as_posix(),
        })
    return results


def build_and_render_all_phase3_demos(*, render_videos: bool = True, force_rerender: bool = False) -> dict[str, Any]:
    """Generate studio HTML, validate trajectories & conversation, and render all 4 Full HD demo MP4s."""
    timelines: dict[str, dict[str, Any]] = {}
    walk_validations: dict[str, Any] = {}

    for demo_key, spec in WALK_DEMO_SPECS.items():
        tl = build_walking_demo_timeline(demo_key, fps=30)
        timelines[demo_key] = tl
        walk_validations[spec["character_id"]] = validate_walking_frames(
            character_id=spec["character_id"],
            frames=tl["frames"],
            background_id="enchanted_forest_clearing",
            fps=30,
        )

    convo_tl, audio_entries = build_three_char_conversation_demo(fps=30)
    timelines["three_character_conversation"] = convo_tl
    timelines["two_character_conversation"] = build_two_char_conversation_demo(fps=30)
    convo_validation = validate_conversation_timeline(convo_tl)

    studio_html = generate_phase3_studio_html(timelines)

    rendered_demos: dict[str, Any] = {}
    visual_checks: dict[str, Any] = {}
    if render_videos:
        DEMOS_DIR.mkdir(parents=True, exist_ok=True)
        DEMO_AUDIO_DIR.mkdir(parents=True, exist_ok=True)

        for demo_key, spec in WALK_DEMO_SPECS.items():
            tl = timelines[demo_key]
            wav_p = DEMO_AUDIO_DIR / f"{demo_key}_ambience.wav"
            _build_silent_or_ambient_audio(float(tl["duration_seconds"]), wav_p)
            mp4_p = DEMOS_DIR / spec["mp4_name"]
            comp = None
            if not force_rerender and mp4_p.is_file():
                try:
                    c = inspect_mp4_comprehensive(
                        mp4_p,
                        expected_frames=int(tl["total_frames"]),
                        expected_duration=float(tl["duration_seconds"]),
                        tolerance_ms=90.0,
                    )
                    if c.get("within_300s_limit"):
                        comp = c
                except Exception:
                    comp = None
            if comp is None:
                comp = _render_timeline_to_mp4(
                    demo_key=demo_key,
                    timeline=tl,
                    wav_path=wav_p,
                    out_mp4=mp4_p,
                    studio_html=studio_html,
                )
            rendered_demos[demo_key] = comp
            visual_checks[demo_key] = extract_visual_check_frames(demo_key, mp4_p, tl)

        convo_wav = DEMO_AUDIO_DIR / "three_character_conversation_mix.wav"
        _mix_conversation_audio(convo_tl, audio_entries, convo_wav)
        convo_mp4 = DEMOS_DIR / "three_character_conversation_demo.mp4"
        comp_convo = None
        if not force_rerender and convo_mp4.is_file():
            try:
                c = inspect_mp4_comprehensive(
                    convo_mp4,
                    expected_frames=int(convo_tl["total_frames"]),
                    expected_duration=float(convo_tl["duration_seconds"]),
                    tolerance_ms=90.0,
                )
                if c.get("within_300s_limit"):
                    comp_convo = c
            except Exception:
                comp_convo = None
        if comp_convo is None:
            comp_convo = _render_timeline_to_mp4(
                demo_key="three_character_conversation",
                timeline=convo_tl,
                wav_path=convo_wav,
                out_mp4=convo_mp4,
                studio_html=studio_html,
            )
        rendered_demos["three_character_conversation"] = comp_convo
        visual_checks["three_character_conversation"] = extract_visual_check_frames(
            "three_character_conversation", convo_mp4, convo_tl
        )

    return {
        "studio_html": studio_html.relative_to(ROOT).as_posix(),
        "walking_validation": walk_validations,
        "conversation_validation": convo_validation,
        "rendered_demos": rendered_demos,
        "visual_checks": visual_checks,
    }


if __name__ == "__main__":
    print(json.dumps(build_and_render_all_phase3_demos(render_videos=True), indent=2))
