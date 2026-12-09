"""Phase 4 Background Review Gallery, Comparison Sheet, and 4 Technical Integration Demo Renderers."""

from __future__ import annotations

import http.server
import json
import math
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
from PIL import Image, ImageDraw, ImageFont, ImageStat
from playwright.sync_api import sync_playwright

from storytoon.animal_expressions import _mouth_svg_elements
from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import STANDARD_ANIMAL_EMOTIONS, STANDARD_MOUTH_SHAPES
from storytoon.asset_database import ROOT
from storytoon.audio_mixer import SAMPLE_RATE
from storytoon.automation.animation_state_machine import StateSegment, evaluate_character_track
from storytoon.automation.animation_validator import validate_conversation_timeline, validate_walking_frames
from storytoon.automation.background_assets_v2 import V2_BACKGROUND_SPECS
from storytoon.automation.background_engine import (
    compute_background_cast_slots,
    enforce_walkable_position,
    evaluate_environmental_layer_transforms,
    evaluate_ground_y,
    load_all_v2_background_metadata,
)
from storytoon.automation.camera_engine import CameraShotSpec, evaluate_camera_shot
from storytoon.automation.conversation_engine import (
    ConversationParticipant,
    ConversationTurn,
    build_conversation_timeline,
    compute_conversational_gaze,
    is_blinking_at_time,
    load_cached_gemini_turn_audio,
)
from storytoon.automation.locomotion_profiles import get_locomotion_profile
from storytoon.background_animation import load_background
from storytoon.frame_renderer import validate_png
from storytoon.panchatantra_audio_mixer import decode_to_float_mono, mix_audio_layers
from storytoon.panchatantra_phase5_validator import inspect_mp4_comprehensive
from storytoon.video_config import get_ffmpeg

CHARS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters"
PREVIEWS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "previews"
GALLERY_HTML_PATH = PREVIEWS_DIR / "automation_background_gallery.html"
COMPARISON_SHEET_PATH = PREVIEWS_DIR / "background_v2_comparison_sheet.png"
DEMOS_DIR = ROOT / "output" / "automation_phase4" / "demos"
DEMO_AUDIO_DIR = DEMOS_DIR / "audio"
VISUAL_CHECK_DIR = ROOT / "output" / "automation_phase4" / "visual_checks"
PEACEFUL_AMBIENCE = ROOT / "assets" / "themes" / "panchatantra" / "audio" / "ambience" / "peaceful_forest.mp3"

V2_BG_IDS: tuple[str, ...] = tuple(s["background_id"] for s in V2_BACKGROUND_SPECS)


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def _write_silence_wav(duration_s: float, out_wav: Path) -> Path:
    """Create a 48kHz mono PCM silent WAV track for silent technical preview demos."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    n_samples = max(1, int(round(float(duration_s) * SAMPLE_RATE)))
    zeros = np.zeros(n_samples, dtype=np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(zeros.tobytes())
    return out_wav


def _attach_background_env_and_camera(
    timeline: dict[str, Any],
    metadata: dict[str, Any],
    shot: CameraShotSpec,
    *,
    env_enabled: bool = True,
) -> dict[str, Any]:
    """Attach ground-aligned terrain Y, environmental animation state, and anti-crop camera keyframes."""
    frames = timeline["frames"]
    fps = int(timeline["fps"])
    for idx, f in enumerate(frames):
        t = idx / float(fps)
        draw_boxes: list[dict[str, float]] = []
        for cid, c in f.get("characters", {}).items():
            if c.get("visible", True):
                # Snap terrain ground dynamically to curved ground_profile(x) (e.g. sunset_hill_v2)
                c["y"] = evaluate_ground_y(metadata, float(c["x"]))
                draw_boxes.append({
                    "character_id": cid,
                    "x": float(c["x"]) - 140.0 * float(c["scale"]),
                    "y": float(c["y"]) - 420.0 * float(c["scale"]),
                    "width": 280.0 * float(c["scale"]),
                    "height": 420.0 * float(c["scale"]),
                })
        f["camera"] = evaluate_camera_shot(metadata, shot, t, character_boxes=draw_boxes)
        f["env_state"] = evaluate_environmental_layer_transforms(metadata, t, enabled=env_enabled, intensity=0.85)
    return timeline


def build_forest_pathway_demo_timeline(*, fps: int = 30) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Demo 1: Three animals walking together along forest_pathway_v2 using matching cached Gemini audio."""
    _, meta = load_background("forest_pathway_v2")
    n1 = load_cached_gemini_turn_audio("output/koko_story/audio/en/s1_l1.wav", base_root=ROOT)
    g1 = load_cached_gemini_turn_audio("output/koko_story/audio/en/s1_l3.wav", base_root=ROOT)
    total_dur = round(float(n1["duration_s"]) + 0.4 + float(g1["duration_s"]) + 0.5, 4)
    total_frames = max(1, int(round(total_dur * fps)))

    t_turn1_start, t_turn1_end = 0.2, 0.2 + float(n1["duration_s"])
    t_turn2_start = t_turn1_end + 0.35
    t_turn2_end = t_turn2_start + float(g1["duration_s"])

    # Walk naturally across trail in 2 calm strolled segments with synchronized facing
    segs_gajju = [
        StateSegment(state="walking", start_s=0.0, end_s=8.8, x0=360.0, x1=960.0, y=942.0, facing="right", emotion="happy"),
        StateSegment(state="walking", start_s=8.8, end_s=total_dur, x0=960.0, x1=680.0, y=942.0, facing="left", emotion="happy"),
    ]
    # Add short turn beat cleanly at midpoint
    segs_gajju = [
        StateSegment(state="walking", start_s=0.0, end_s=8.2, x0=360.0, x1=940.0, y=942.0, facing="right", emotion="happy"),
        StateSegment(state="turning", start_s=8.2, end_s=8.5, x0=940.0, x1=940.0, y=942.0, facing="left", turn_from_facing="right", target_facing="left"),
        StateSegment(state="walking", start_s=8.5, end_s=total_dur, x0=940.0, x1=520.0, y=942.0, facing="left", emotion="happy"),
    ]
    segs_chikki = [
        StateSegment(state="walking", start_s=0.0, end_s=8.0, x0=580.0, x1=1220.0, y=942.0, facing="right", emotion="happy"),
        StateSegment(state="turning", start_s=8.0, end_s=8.3, x0=1220.0, x1=1220.0, y=942.0, facing="left", turn_from_facing="right", target_facing="left"),
        StateSegment(state="walking", start_s=8.3, end_s=total_dur, x0=1220.0, x1=860.0, y=942.0, facing="left", emotion="happy"),
    ]
    segs_koko = [
        StateSegment(state="walking", start_s=0.0, end_s=8.4, x0=740.0, x1=1460.0, y=942.0, facing="right", emotion="happy"),
        StateSegment(state="turning", start_s=8.4, end_s=8.7, x0=1460.0, x1=1460.0, y=942.0, facing="left", turn_from_facing="right", target_facing="left"),
        StateSegment(state="walking", start_s=8.7, end_s=total_dur, x0=1460.0, x1=1140.0, y=942.0, facing="left", emotion="happy"),
    ]

    tracks = {"gajju_elephant": segs_gajju, "chikki_squirrel": segs_chikki, "koko_monkey": segs_koko}
    frames: list[dict[str, Any]] = []
    for idx in range(total_frames):
        t = idx / float(fps)
        if t_turn1_start <= t < t_turn1_end:
            spk, sub = "narrator", n1["text"]
            lip_vis = "closed"
        elif t_turn2_start <= t < t_turn2_end:
            spk, sub = "gajju_elephant", g1["text"]
            lf = min(len(g1["lip_sync_frames"]) - 1, max(0, int(round((t - t_turn2_start) * fps))))
            lip_vis = g1["lip_sync_frames"][lf]["mouth_shape"]
        else:
            spk, sub, lip_vis = "narrator", "", "closed"

        chars_f: dict[str, Any] = {}
        for cid, segs in tracks.items():
            prof = get_locomotion_profile(cid)
            pose = evaluate_character_track(character_id=cid, segments=segs, time_s=t, scale=prof.default_scale)
            is_spk = cid == spk
            vis = lip_vis if is_spk else "closed"
            chars_f[cid] = {
                "visible": True,
                "x": pose["x"],
                "y": evaluate_ground_y(meta, pose["x"]),
                "scale": pose["scale"],
                "scale_x_mult": pose["scale_x_mult"],
                "facing": pose["facing"],
                "body_dx": pose["body_dx"],
                "body_dy": pose["body_dy"],
                "tilt_deg": pose["tilt_deg"],
                "state": pose["state"],
                "emotion": pose["emotion"],
                "joint_rotations": pose["joint_rotations"],
                "viseme": vis,
                "mouth_openness": 0.45 if vis != "closed" else 0.0,
                "is_speaking": is_spk,
                "blink": is_blinking_at_time(cid, t),
                "gaze": [2.2 if pose["facing"] == "right" else -2.2, 0.2],
                "estimated_foot_slide_px": pose["estimated_foot_slide_px"],
                "velocity_px_per_sec": pose["velocity_px_per_sec"],
            }
        frames.append({
            "frame": idx,
            "time_seconds": round(t, 4),
            "background_id": "forest_pathway_v2",
            "speaker_id": spk,
            "subtitle": sub,
            "characters": chars_f,
        })

    tl = {
        "schema_version": "1.0",
        "demo_id": "forest_pathway_demo",
        "title": "Forest Pathway Demo — Three Friends Walking (Cached Gemini Audio)",
        "background_id": "forest_pathway_v2",
        "fps": fps,
        "total_frames": total_frames,
        "duration_seconds": total_dur,
        "participants": list(tracks.keys()),
        "audio_mode": "cached_google_gemini_tts",
        "frames": frames,
    }
    shot = CameraShotSpec(
        shot_id="pathway_pan",
        shot_type="establishing_pan",
        background_id="forest_pathway_v2",
        start_s=0.0,
        end_s=total_dur,
        start_zoom=1.02,
        end_zoom=1.08,
        start_pan_x=-25.0,
        end_pan_x=25.0,
    )
    _attach_background_env_and_camera(tl, meta, shot)
    audio_entries = [
        {"start_s": t_turn1_start, **n1},
        {"start_s": t_turn2_start, **g1},
    ]
    return tl, audio_entries


def build_bamboo_conversation_demo_timeline(*, fps: int = 30) -> dict[str, Any]:
    """Demo 2: Three animals conversing in bamboo_forest_v2 (silent technical preview; zero mismatched speech)."""
    _, meta = load_background("bamboo_forest_v2")
    slots = compute_background_cast_slots(meta, ("gajju_elephant", "chikki_squirrel", "koko_monkey"))
    participants = [
        ConversationParticipant(
            character_id=cid,
            start_x=slots[cid]["x"],
            ground_y=slots[cid]["y"],
            initial_facing=slots[cid]["facing"],
        )
        for cid in ("gajju_elephant", "chikki_squirrel", "koko_monkey")
    ]
    turns = [
        ConversationTurn(
            turn_id="bamboo_t1",
            speaker_id="chikki_squirrel",
            target_character_id="gajju_elephant",
            text="[Silent Preview] Bamboo Forest — Chikki greets friends (context audio awaits script approval)",
            duration_s=2.8,
            emotion="happy",
        ),
        ConversationTurn(
            turn_id="bamboo_t2",
            speaker_id="gajju_elephant",
            target_character_id="chikki_squirrel",
            text="[Silent Preview] Bamboo Forest — Gajju responds with warm trunk gesture",
            duration_s=2.8,
            emotion="happy",
        ),
        ConversationTurn(
            turn_id="bamboo_t3",
            speaker_id="koko_monkey",
            target_character_id="chikki_squirrel",
            text="[Silent Preview] Bamboo Forest — Koko joins conversation",
            duration_s=2.8,
            emotion="curious",
        ),
    ]
    tl = build_conversation_timeline(
        participants=participants, turns=turns, background_id="bamboo_forest_v2", fps=fps, pause_between_turns_s=0.25
    )
    tl["demo_id"] = "bamboo_forest_demo"
    tl["title"] = "Bamboo Forest Conversation Demo (Silent Technical Preview)"
    tl["audio_mode"] = "silent_technical_preview"
    shot = CameraShotSpec(
        shot_id="bamboo_medium",
        shot_type="medium_conversation",
        background_id="bamboo_forest_v2",
        start_s=0.0,
        end_s=tl["duration_seconds"],
        start_zoom=1.0,
        end_zoom=1.10,
    )
    return _attach_background_env_and_camera(tl, meta, shot)


def build_waterfall_demo_timeline(*, fps: int = 30) -> dict[str, Any]:
    """Demo 3: Animals conversing safely beside waterfall obstacle zone in forest_waterfall_v2 (silent preview)."""
    _, meta = load_background("forest_waterfall_v2")
    # Explicitly place characters comfortably inside dry terrace [280..1080] away from waterfall pool [1095+]
    participants = [
        ConversationParticipant(character_id="gajju_elephant", start_x=380.0, ground_y=935.0, initial_facing="right"),
        ConversationParticipant(character_id="chikki_squirrel", start_x=690.0, ground_y=935.0, initial_facing="right"),
        ConversationParticipant(character_id="koko_monkey", start_x=940.0, ground_y=935.0, initial_facing="left"),
    ]
    turns = [
        ConversationTurn(
            turn_id="wf_t1",
            speaker_id="gajju_elephant",
            target_character_id="koko_monkey",
            text="[Silent Preview] Waterfall Terrace — Animals positioned clear of water & cliff obstacles",
            duration_s=4.0,
            emotion="happy",
        ),
        ConversationTurn(
            turn_id="wf_t2",
            speaker_id="koko_monkey",
            target_character_id="gajju_elephant",
            text="[Silent Preview] Waterfall Terrace — Koko responds beside cascading stream",
            duration_s=4.2,
            emotion="curious",
        ),
    ]
    tl = build_conversation_timeline(
        participants=participants, turns=turns, background_id="forest_waterfall_v2", fps=fps, pause_between_turns_s=0.3
    )
    tl["demo_id"] = "waterfall_background_demo"
    tl["title"] = "Forest Waterfall Demo — Obstacle-Safe Conversation (Silent Technical Preview)"
    tl["audio_mode"] = "silent_technical_preview"
    shot = CameraShotSpec(
        shot_id="waterfall_zoom",
        shot_type="slow_zoom",
        background_id="forest_waterfall_v2",
        start_s=0.0,
        end_s=tl["duration_seconds"],
        start_zoom=1.0,
        end_zoom=1.09,
        start_pan_x=0.0,
        end_pan_x=-24.0,
    )
    return _attach_background_env_and_camera(tl, meta, shot)


def build_sunset_hill_demo_timeline(*, fps: int = 30) -> dict[str, Any]:
    """Demo 4: Three animals walking up & gazing from sunset_hill_v2 viewpoint (silent technical preview)."""
    _, meta = load_background("sunset_hill_v2")
    participants = [
        ConversationParticipant(
            character_id="gajju_elephant", start_x=340.0, walk_in_to_x=540.0, walk_in_duration_s=2.6, ground_y=930.0, initial_facing="right"
        ),
        ConversationParticipant(
            character_id="chikki_squirrel", start_x=740.0, walk_in_to_x=880.0, walk_in_duration_s=2.2, ground_y=926.0, initial_facing="right"
        ),
        ConversationParticipant(
            character_id="koko_monkey", start_x=1480.0, walk_in_to_x=1240.0, walk_in_duration_s=2.5, ground_y=929.0, initial_facing="left"
        ),
    ]
    turns = [
        ConversationTurn(
            turn_id="sun_t1",
            speaker_id="narrator",
            text="[Silent Preview] Sunset Hill Viewpoint — Three friends arrive along curved crest contour",
            duration_s=3.2,
            emotion="happy",
        ),
        ConversationTurn(
            turn_id="sun_t2",
            speaker_id="chikki_squirrel",
            target_character_id="gajju_elephant",
            text="[Silent Preview] Sunset Hill — Warm golden-hour rim light & gentle sunset sky transition",
            duration_s=3.2,
            emotion="happy",
        ),
    ]
    tl = build_conversation_timeline(
        participants=participants, turns=turns, background_id="sunset_hill_v2", fps=fps, pause_between_turns_s=0.25
    )
    tl["demo_id"] = "sunset_hill_demo"
    tl["title"] = "Sunset Hill Viewpoint Demo (Silent Technical Preview)"
    tl["audio_mode"] = "silent_technical_preview"
    shot = CameraShotSpec(
        shot_id="sunset_wide_to_med",
        shot_type="pan",
        background_id="sunset_hill_v2",
        start_s=0.0,
        end_s=tl["duration_seconds"],
        start_zoom=1.06,
        end_zoom=1.10,
        start_pan_x=-22.0,
        end_pan_x=22.0,
    )
    return _attach_background_env_and_camera(tl, meta, shot)


def _mix_pathway_audio(timeline: dict[str, Any], audio_entries: list[dict[str, Any]], out_wav: Path) -> Path:
    total_dur = float(timeline["duration_seconds"])
    total_n = max(1, int(round(total_dur * SAMPLE_RATE)))
    dlg = np.zeros(total_n, dtype=np.float32)
    for entry in audio_entries:
        clip = decode_to_float_mono(ROOT / entry["audio_path"])
        s_idx = max(0, int(round(entry["start_s"] * SAMPLE_RATE)))
        span = min(len(clip), total_n - s_idx)
        if span > 0:
            dlg[s_idx : s_idx + span] += clip[:span]
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    mix_audio_layers(
        dialogue_samples=dlg,
        ambience_path=PEACEFUL_AMBIENCE,
        output_wav=out_wav,
        dialogue_volume=1.0,
        music_volume=0.0,
        ambience_volume=0.10,
        total_duration_seconds=total_dur,
    )
    return out_wav


def generate_background_review_gallery(timelines: dict[str, dict[str, Any]]) -> Path:
    """Create interactive HTML review gallery with all 6 v2 backgrounds, controls, camera & lighting toggles."""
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

    bg_metas = load_all_v2_background_metadata()
    bg_svgs: dict[str, str] = {}
    for bid in V2_BG_IDS:
        svg_root, _ = load_background(bid)
        bg_svgs[bid] = _strip_xml_decl(ET.tostring(svg_root, encoding="unicode"))

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>StoryToon Phase 4 — Background Review Gallery</title>
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0; width: 100%; height: 100%;
    background: #0b1220; color: #f8fafc; font-family: "Segoe UI", Arial, sans-serif; overflow: hidden;
  }}
  #stageWrap {{ position: relative; width: 100vw; height: 100vh; display: flex; align-items: center; justify-content: center; }}
  #storyStageContainer {{ position: relative; width: 1920px; height: 1080px; transform-origin: center center; overflow: hidden; }}
  #stageRootSvg {{ width: 1920px; height: 1080px; display: block; }}
  #subtitleBox {{
    position: absolute; left: 50%; bottom: 26px; transform: translateX(-50%);
    max-width: 1480px; padding: 14px 30px; border-radius: 16px;
    background: rgba(12, 18, 30, 0.84); border: 1.5px solid rgba(255,255,255,0.18);
    color: #fff; font-size: 28px; line-height: 1.35; font-weight: 600; text-align: center;
    pointer-events: none; display: none;
  }}
  .spk-badge {{
    display: inline-block; font-size: 18px; font-weight: 700; padding: 3px 12px; border-radius: 999px; margin-right: 10px;
  }}
  #galleryHud {{
    position: fixed; top: 12px; left: 50%; transform: translateX(-50%); z-index: 40;
    display: flex; flex-wrap: wrap; gap: 8px; align-items: center; max-width: 97vw;
    background: rgba(15, 23, 42, 0.92); border: 1px solid rgba(148,163,184,0.38);
    border-radius: 14px; padding: 10px 14px; box-shadow: 0 10px 28px rgba(0,0,0,0.45);
  }}
  #galleryHud select, #galleryHud button, #galleryHud input {{
    background: #1e293b; color: #f8fafc; border: 1px solid #475569; border-radius: 8px; padding: 5px 10px; font-size: 13px; cursor: pointer;
  }}
  #galleryHud button.active {{ background: #2563eb; border-color: #60a5fa; }}
  #galleryHud label {{ font-size: 12px; color: #cbd5e1; display: inline-flex; align-items: center; gap: 5px; }}
  body.headless-capture #galleryHud {{ display: none !important; }}
</style>
</head>
<body>
<div id="galleryHud">
  <label>Environment
    <select id="bgSelect">
      <option value="forest_clearing_v2">1. Forest Clearing (V2)</option>
      <option value="forest_pathway_v2">2. Winding Forest Pathway (V2)</option>
      <option value="bamboo_forest_v2">3. Bamboo Forest (V2)</option>
      <option value="peaceful_riverbank_v2">4. Peaceful Riverbank (V2)</option>
      <option value="forest_waterfall_v2">5. Forest Waterfall (V2)</option>
      <option value="sunset_hill_v2">6. Sunset Hill Viewpoint (V2)</option>
    </select>
  </label>
  <label>Preview Mode
    <select id="modeSelect">
      <option value="placement">Standing Conversation Placement</option>
      <option value="walking">Walking Path Integration</option>
      <option value="demo">Synced Demo Timeline (If Available)</option>
    </select>
  </label>
  <label>Lighting
    <select id="lightingSelect">
      <option value="default">Background Default</option>
      <option value="morning">Morning</option>
      <option value="day">Day</option>
      <option value="sunset">Sunset</option>
    </select>
  </label>
  <label>Camera
    <select id="cameraSelect">
      <option value="wide">Static Wide (1.0x)</option>
      <option value="medium">Medium Shot (1.10x)</option>
      <option value="pan_lr">Slow Pan</option>
    </select>
  </label>
  <button id="playBtn">Pause</button>
  <label><input id="showCharsChk" type="checkbox" checked> Placement</label>
  <label><input id="gajjuChk" type="checkbox" checked> Gajju</label>
  <label><input id="chikkiChk" type="checkbox" checked> Chikki</label>
  <label><input id="kokoChk" type="checkbox" checked> Koko</label>
  <label><input id="groundGuidesChk" type="checkbox"> Ground &amp; Obstacles</label>
  <label><input id="envAnimChk" type="checkbox" checked> Env Anim</label>
  <label>t=<span id="timeLbl">0.0s</span></label>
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
const BG_SVGS = {json.dumps(bg_svgs, ensure_ascii=False)};
const BG_METAS = {json.dumps(bg_metas, ensure_ascii=False)};
const TIMELINES = {json.dumps(timelines, ensure_ascii=False)};

const BG_DEMO_MAP = {{
  forest_pathway_v2: 'forest_pathway_demo',
  bamboo_forest_v2: 'bamboo_forest_demo',
  forest_waterfall_v2: 'waterfall_background_demo',
  sunset_hill_v2: 'sunset_hill_demo',
}};

let mountedBgId = null;
let curExpr = {{ gajju_elephant: null, chikki_squirrel: null, koko_monkey: null }};
let playing = true;
let simTime = 0.0;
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
  Array.from(node.children).forEach(ch => prefixIds(ch, prefix));
}}

function mountBackground(bgId) {{
  if (mountedBgId === bgId) return;
  const root = document.getElementById('stageRootSvg');
  const raw = BG_SVGS[bgId] || BG_SVGS['forest_clearing_v2'];
  const doc = new DOMParser().parseFromString(raw, 'image/svg+xml');
  root.innerHTML = '';
  Array.from(doc.documentElement.children).forEach(ch => root.appendChild(document.importNode(ch, true)));

  const camRig = root.querySelector('#camera_rig') || root;
  const charLayer = document.createElementNS(SVG_NS, 'g');
  charLayer.setAttribute('id', 'phase4_char_layer');
  const guideLayer = document.createElementNS(SVG_NS, 'g');
  guideLayer.setAttribute('id', 'phase4_guide_layer');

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
    curExpr[cid] = null;
    mountChar(cid, 'neutral');
  }}
  mountedBgId = bgId;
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
  if (!fChar || !fChar.visible) {{ box.style.display = 'none'; return; }}
  box.style.display = '';
  const meta = CHARS[cid].metadata;
  const ga = meta.ground_alignment;
  mountChar(cid, fChar.emotion || 'neutral');

  const sign = fChar.facing === 'left' ? -1 : 1;
  const xMult = fChar.scale_x_mult !== undefined ? fChar.scale_x_mult : 1.0;
  const wx = fChar.x + (fChar.body_dx || 0);
  const wy = fChar.y + (fChar.body_dy || 0);
  const sx = sign * fChar.scale * xMult;
  const sy = fChar.scale;
  const rotPart = Math.abs(fChar.tilt_deg || 0) > 0.01 ? ` rotate(${{fChar.tilt_deg.toFixed(2)}})` : '';
  box.setAttribute('transform', `translate(${{wx.toFixed(2)}} ${{wy.toFixed(2)}})${{rotPart}} scale(${{sx.toFixed(4)}} ${{sy.toFixed(4)}}) translate(${{-ga.anchor_x}} ${{-ga.ground_y}})`);

  const pivots = meta.joint_pivots || {{}};
  for (const [pid, deg] of Object.entries(fChar.joint_rotations || {{}})) {{
    const el = qJoint(box, cid, pid);
    if (!el) continue;
    const pv = pivots[pid] || ga;
    el.setAttribute('transform', `rotate(${{Number(deg).toFixed(2)}} ${{pv.x}} ${{pv.y}})`);
  }}
  const eyesEl = qJoint(box, cid, 'eyes');
  if (eyesEl) {{
    const ep = pivots['eyes'] || {{ x: ga.anchor_x, y: ga.ground_y - 240 }};
    const gx = (fChar.gaze && fChar.gaze[0]) || 0;
    const gy = (fChar.gaze && fChar.gaze[1]) || 0;
    if (fChar.blink) eyesEl.setAttribute('transform', `translate(${{ep.x}} ${{ep.y}}) scale(1 0.14) translate(${{-ep.x}} ${{-ep.y}})`);
    else eyesEl.setAttribute('transform', `translate(${{gx.toFixed(2)}} ${{gy.toFixed(2)}})`);
  }}
  const mouthEl = qJoint(box, cid, 'mouth');
  if (mouthEl) {{
    mouthEl.innerHTML = '';
    const vEls = (CHARS[cid].visemes || {{}})[fChar.viseme || 'closed'] || (CHARS[cid].visemes || {{}})['closed'] || [];
    vEls.forEach(item => {{
      const node = document.createElementNS(SVG_NS, item.tag);
      Object.entries(item.attrs || {{}}).forEach(([k, v]) => node.setAttribute(k, v));
      mouthEl.appendChild(node);
    }});
  }}
}}

function applyEnvAndCamera(bgId, envTargets, camObj, lightPreset) {{
  const root = document.getElementById('stageRootSvg');
  const meta = BG_METAS[bgId];
  const camRig = root.querySelector('#camera_rig');
  if (camRig && camObj) {{
    const z = camObj.zoom || 1.0;
    const px = camObj.pan_x || 0.0;
    const py = camObj.pan_y || 0.0;
    camRig.setAttribute('transform', `translate(960 540) scale(${{z.toFixed(4)}}) translate(${{(-960 + px).toFixed(2)}} ${{(-540 + py).toFixed(2)}})`);
  }}

  // Clear previous anim transforms on layer targets first
  for (const spec of Object.values(meta.environmental_animations || {{}})) {{
    const el = root.querySelector('#' + CSS.escape(spec.target_id));
    if (el) {{ el.removeAttribute('transform'); el.removeAttribute('opacity'); }}
  }}
  // Apply parallax + environmental animation safely (never moves #ground)
  const par = (camObj && camObj.parallax_offsets) || {{}};
  for (const [lid, off] of Object.entries(par)) {{
    if (lid === 'ground') continue;
    const el = root.querySelector('#' + CSS.escape(lid));
    if (!el) continue;
    let tParts = [];
    if (Math.abs(off.dx) > 0.05 || Math.abs(off.dy) > 0.05) tParts.push(`translate(${{off.dx}} ${{off.dy}})`);
    const ev = envTargets && envTargets[lid];
    if (ev) {{
      if (Math.abs(ev.tx) > 0.01 || Math.abs(ev.ty) > 0.01) tParts.push(`translate(${{ev.tx}} ${{ev.ty}})`);
      if (Math.abs(ev.rotation) > 0.01) tParts.push(`rotate(${{ev.rotation}} ${{ev.pivot_x || 960}} ${{ev.pivot_y || 540}})`);
      if (ev.opacity !== undefined && Math.abs(ev.opacity - 1.0) > 0.01) el.setAttribute('opacity', String(ev.opacity));
    }}
    if (tParts.length) el.setAttribute('transform', tParts.join(' '));
  }}
  for (const [tid, ev] of Object.entries(envTargets || {{}})) {{
    if (par[tid] || tid === 'ground') continue;
    const el = root.querySelector('#' + CSS.escape(tid));
    if (!el) continue;
    let tParts = [];
    if (Math.abs(ev.tx) > 0.01 || Math.abs(ev.ty) > 0.01) tParts.push(`translate(${{ev.tx}} ${{ev.ty}})`);
    if (Math.abs(ev.rotation) > 0.01) tParts.push(`rotate(${{ev.rotation}} ${{ev.pivot_x || 960}} ${{ev.pivot_y || 540}})`);
    if (tParts.length) el.setAttribute('transform', tParts.join(' '));
    if (ev.opacity !== undefined && Math.abs(ev.opacity - 1.0) > 0.01) el.setAttribute('opacity', String(ev.opacity));
  }}

  if (lightPreset && lightPreset !== 'default' && meta.lighting_presets && meta.lighting_presets[lightPreset]) {{
    const cfg = meta.lighting_presets[lightPreset];
    const sOv = root.querySelector('#sky_tint_overlay');
    const aOv = root.querySelector('#lighting_ambient_overlay');
    if (sOv) {{ sOv.setAttribute('fill', cfg.sky_tint); sOv.setAttribute('opacity', String(cfg.sky_tint_opacity)); }}
    if (aOv) {{ aOv.setAttribute('fill', cfg.ambient_tint); aOv.setAttribute('opacity', String(cfg.ambient_opacity)); }}
  }}
}}

function renderGuides(bgId, show) {{
  const gg = document.getElementById('phase4_guide_layer');
  gg.innerHTML = '';
  if (!show || document.body.classList.contains('headless-capture')) return;
  const meta = BG_METAS[bgId];
  const wa = meta.walkable_area;
  const r = document.createElementNS(SVG_NS, 'rect');
  r.setAttribute('x', wa.x_min); r.setAttribute('y', wa.y_min);
  r.setAttribute('width', wa.x_max - wa.x_min); r.setAttribute('height', wa.y_max - wa.y_min);
  r.setAttribute('fill', 'rgba(34, 197, 94, 0.14)'); r.setAttribute('stroke', '#22c55e');
  r.setAttribute('stroke-width', '3'); r.setAttribute('stroke-dasharray', '10 6');
  gg.appendChild(r);

  for (const obs of (meta.obstacle_areas || [])) {{
    const o = document.createElementNS(SVG_NS, 'rect');
    o.setAttribute('x', obs.x_min); o.setAttribute('y', obs.y_min);
    o.setAttribute('width', obs.x_max - obs.x_min); o.setAttribute('height', obs.y_max - obs.y_min);
    o.setAttribute('fill', 'rgba(239, 68, 68, 0.16)'); o.setAttribute('stroke', '#ef4444');
    o.setAttribute('stroke-width', '2.5'); o.setAttribute('stroke-dasharray', '6 6');
    gg.appendChild(o);
  }}
}}

function computeFallbackStaticFrame(bgId, tSec, mode) {{
  const meta = BG_METAS[bgId];
  const wa = meta.walkable_area;
  const span = wa.x_max - wa.x_min;
  const gy = meta.ground_anchors.default_y;
  const envs = {{}};
  if (document.getElementById('envAnimChk').checked) {{
    for (const [k, s] of Object.entries(meta.environmental_animations || {{}})) {{
      const ph = 2 * Math.PI * (tSec / Math.max(0.5, s.period_s || 8.0));
      envs[s.target_id] = {{
        tx: s.max_dx ? Number((Math.sin(ph) * s.max_dx).toFixed(2)) : 0,
        ty: s.max_dy ? Number((Math.cos(ph) * s.max_dy).toFixed(2)) : 0,
        rotation: s.max_deg ? Number((Math.sin(ph) * s.max_deg).toFixed(2)) : 0,
        pivot_x: (s.pivot && s.pivot[0]) || 960,
        pivot_y: (s.pivot && s.pivot[1]) || 540,
        opacity: (s.min_opacity !== undefined && s.max_opacity !== undefined)
          ? Number((s.min_opacity + (s.max_opacity - s.min_opacity) * (0.5 + 0.5 * Math.sin(ph))).toFixed(3)) : 1.0,
      }};
    }}
  }}
  const walkOffset = mode === 'walking' ? Math.sin(tSec * 1.1) * (span * 0.14) : 0;
  const facingWalk = mode === 'walking' ? (Math.cos(tSec * 1.1) >= 0 ? 'right' : 'left') : null;
  const legDeg = mode === 'walking' ? Math.sin(tSec * 5.2) * 16 : 0;
  const chars = {{
    gajju_elephant: {{ visible: true, x: wa.x_min + span * 0.20 + walkOffset, y: gy, scale: 0.72, facing: facingWalk || 'right', emotion: 'happy', viseme: 'closed', joint_rotations: {{ front_left_leg: legDeg, back_right_leg: legDeg, front_right_leg: -legDeg, back_left_leg: -legDeg }} }},
    chikki_squirrel: {{ visible: true, x: wa.x_min + span * 0.50 + walkOffset * 0.9, y: gy, scale: 0.48, facing: facingWalk || 'right', emotion: 'happy', viseme: 'closed', joint_rotations: {{ left_hindleg: legDeg, right_hindleg: -legDeg }} }},
    koko_monkey: {{ visible: true, x: wa.x_min + span * 0.80 + walkOffset * 0.95, y: gy, scale: 0.66, facing: facingWalk || 'left', emotion: 'happy', viseme: 'closed', joint_rotations: {{ left_hindleg: legDeg, right_hindleg: -legDeg, left_foreleg: -legDeg, right_foreleg: legDeg }} }},
  }};
  const camSel = document.getElementById('cameraSelect').value;
  let cam = {{ zoom: 1.0, pan_x: 0.0, pan_y: 0.0 }};
  if (camSel === 'medium') cam = {{ zoom: 1.10, pan_x: 0.0, pan_y: 22.0 }};
  else if (camSel === 'pan_lr') cam = {{ zoom: 1.06, pan_x: Math.sin(tSec * 0.7) * 45.0, pan_y: 12.0 }};
  return {{ background_id: bgId, characters: chars, env_state: {{ targets: envs }}, camera: cam, subtitle: '' }};
}}

function renderFrameObj(f, showGuides) {{
  mountBackground(f.background_id);
  const visMap = {{
    gajju_elephant: document.getElementById('showCharsChk').checked && document.getElementById('gajjuChk').checked,
    chikki_squirrel: document.getElementById('showCharsChk').checked && document.getElementById('chikkiChk').checked,
    koko_monkey: document.getElementById('showCharsChk').checked && document.getElementById('kokoChk').checked,
  }};
  for (const cid of ['gajju_elephant', 'chikki_squirrel', 'koko_monkey']) {{
    const cd = (f.characters || {{}})[cid];
    applyCharPose(cid, visMap[cid] && cd ? cd : null);
  }}
  applyEnvAndCamera(f.background_id, (f.env_state && f.env_state.targets) || {{}}, f.camera, document.getElementById('lightingSelect').value);
  renderGuides(f.background_id, showGuides);

  const subBox = document.getElementById('subtitleBox');
  const badge = document.getElementById('spkBadge');
  const subTxt = document.getElementById('subText');
  if (f.subtitle && f.subtitle.trim()) {{
    subBox.style.display = 'block';
    const names = {{ narrator: 'Narrator', gajju_elephant: 'Gajju', chikki_squirrel: 'Chikki', koko_monkey: 'Koko' }};
    badge.textContent = names[f.speaker_id] || 'Preview';
    badge.style.background = f.speaker_id === 'gajju_elephant' ? '#2563eb' : (f.speaker_id === 'chikki_squirrel' ? '#d97706' : '#475569');
    subTxt.textContent = f.subtitle;
  }} else {{
    subBox.style.display = 'none';
  }}
}}

window.__phase4RenderDemoFrame = function(demoId, frameIdx, hideControls = true) {{
  if (hideControls) document.body.classList.add('headless-capture');
  else document.body.classList.remove('headless-capture');
  document.getElementById('showCharsChk').checked = true;
  document.getElementById('gajjuChk').checked = true;
  document.getElementById('chikkiChk').checked = true;
  document.getElementById('kokoChk').checked = true;
  document.getElementById('lightingSelect').value = 'default';
  const tl = TIMELINES[demoId];
  const idx = Math.max(0, Math.min(tl.frames.length - 1, frameIdx));
  renderFrameObj(tl.frames[idx], false);
  return idx;
}};

window.__phase4RenderEnvPreview = function(bgId) {{
  document.body.classList.add('headless-capture');
  document.getElementById('showCharsChk').checked = true;
  document.getElementById('gajjuChk').checked = true;
  document.getElementById('chikkiChk').checked = true;
  document.getElementById('kokoChk').checked = true;
  document.getElementById('lightingSelect').value = 'default';
  const frameObj = computeFallbackStaticFrame(bgId, 0.5, 'placement');
  renderFrameObj(frameObj, false);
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
document.getElementById('playBtn').addEventListener('click', e => {{ playing = !playing; e.target.textContent = playing ? 'Pause' : 'Play'; }});

function tick(now) {{
  if (!document.body.classList.contains('headless-capture')) {{
    const dt = (now - lastTick) / 1000.0;
    lastTick = now;
    if (playing) simTime += dt;
    document.getElementById('timeLbl').textContent = simTime.toFixed(1) + 's';
    const bgId = document.getElementById('bgSelect').value;
    const mode = document.getElementById('modeSelect').value;
    const demoKey = BG_DEMO_MAP[bgId];
    if (mode === 'demo' && demoKey && TIMELINES[demoKey]) {{
      const tl = TIMELINES[demoKey];
      const fIdx = Math.floor(simTime * tl.fps) % tl.frames.length;
      renderFrameObj(tl.frames[fIdx], document.getElementById('groundGuidesChk').checked);
    }} else {{
      renderFrameObj(computeFallbackStaticFrame(bgId, simTime, mode), document.getElementById('groundGuidesChk').checked);
    }}
  }}
  requestAnimationFrame(tick);
}}

fitStage();
renderFrameObj(computeFallbackStaticFrame('forest_clearing_v2', 0.0, 'placement'), false);
requestAnimationFrame(tick);
</script>
</body>
</html>
"""
    GALLERY_HTML_PATH.parent.mkdir(parents=True, exist_ok=True)
    GALLERY_HTML_PATH.write_text(html, encoding="utf-8")
    return GALLERY_HTML_PATH


def render_env_previews_and_contact_sheet(gallery_html: Path) -> dict[str, Any]:
    """Capture 6 individual background+cast screenshots & assemble 3x2 comparison contact sheet."""
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    rendered_paths: dict[str, str] = {}

    class _Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(gallery_html.parent), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

    with socketserver.TCPServer(("127.0.0.1", 0), _Handler) as httpd:
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
                page = ctx.new_page()
                page.goto(f"http://127.0.0.1:{port}/{gallery_html.name}", wait_until="load")
                for bid in V2_BG_IDS:
                    out_png = PREVIEWS_DIR / f"v2_{bid}.png"
                    page.evaluate(f"window.__phase4RenderEnvPreview({json.dumps(bid)});")
                    page.screenshot(path=str(out_png), type="png")
                    validate_png(out_png, 1920, 1080)
                    rendered_paths[bid] = out_png.relative_to(ROOT).as_posix()
                ctx.close()
                browser.close()
        finally:
            httpd.shutdown()
            httpd.server_close()

    # Build crisp 3x2 comparison contact sheet
    tile_w, tile_h = 620, 349
    cols, rows = 3, 2
    pad = 24
    sheet = Image.new("RGB", (cols * tile_w + (cols + 1) * pad, rows * (tile_h + 44) + 84), (241, 245, 249))
    draw = ImageDraw.Draw(sheet)
    try:
        font_hdr = ImageFont.truetype("arial.ttf", 26)
        font_lbl = ImageFont.truetype("arial.ttf", 17)
    except OSError:
        font_hdr = font_lbl = ImageFont.load_default()
    draw.text((pad, 20), "STORYTOON AUTOMATION PHASE 4 — SIX V2 STORYBOOK BACKGROUNDS & CAST INTEGRATION", fill=(15, 23, 42), font=font_hdr)

    for idx, bid in enumerate(V2_BG_IDS):
        c, r = idx % cols, idx // cols
        x = pad + c * (tile_w + pad)
        y = 70 + r * (tile_h + 44)
        with Image.open(ROOT / rendered_paths[bid]) as im:
            thumb = im.convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        sheet.paste(thumb, (x, y))
        draw.rectangle([x, y, x + tile_w, y + tile_h], outline=(100, 116, 139), width=2)
        draw.text((x + 4, y + tile_h + 8), f"{idx + 1}. {bid} (1920x1080, pending_review)", fill=(30, 41, 59), font=font_lbl)

    sheet.save(COMPARISON_SHEET_PATH, format="PNG")
    return {
        "env_previews": rendered_paths,
        "comparison_sheet": COMPARISON_SHEET_PATH.relative_to(ROOT).as_posix(),
    }


def _render_demo_mp4(
    *,
    demo_id: str,
    timeline: dict[str, Any],
    wav_path: Path,
    out_mp4: Path,
    gallery_html: Path,
) -> dict[str, Any]:
    ffmpeg = get_ffmpeg()
    n_frames = int(timeline["total_frames"])
    fps = int(timeline["fps"])
    dur = float(timeline["duration_seconds"])
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        frames_dir = Path(tmp) / demo_id
        frames_dir.mkdir(parents=True, exist_ok=True)

        class _Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, directory=str(gallery_html.parent), **kwargs)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                pass

        with socketserver.TCPServer(("127.0.0.1", 0), _Handler) as httpd:
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
                    page = ctx.new_page()
                    page.goto(f"http://127.0.0.1:{port}/{gallery_html.name}", wait_until="load")
                    for idx in range(n_frames):
                        page.evaluate(f"window.__phase4RenderDemoFrame({json.dumps(demo_id)}, {idx}, true);")
                        page.screenshot(path=str(frames_dir / f"frame_{idx:05d}.jpg"), type="jpeg", quality=92)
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

    return inspect_mp4_comprehensive(
        out_mp4,
        expected_frames=n_frames,
        expected_duration=dur,
        tolerance_ms=110.0,
    )


def _extract_sequential_checks(demo_id: str, mp4_path: Path, dur: float) -> list[dict[str, Any]]:
    ffmpeg = get_ffmpeg()
    out_dir = VISUAL_CHECK_DIR / demo_id
    out_dir.mkdir(parents=True, exist_ok=True)
    res: list[dict[str, Any]] = []
    for idx, frac in enumerate((0.15, 0.45, 0.78), start=1):
        ts = max(0.1, min(dur - 0.1, dur * frac))
        png_p = out_dir / f"seq_{idx:02d}_{ts:.2f}s.png"
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(mp4_path), "-frames:v", "1", str(png_p)],
            check=True,
        )
        validate_png(png_p, 1920, 1080)
        with Image.open(png_p) as im:
            std = round(sum(ImageStat.Stat(im.convert("RGB")).stddev) / 3.0, 2)
        res.append({
            "frame_sample": idx,
            "timestamp_s": round(ts, 2),
            "rgb_stddev": std,
            "blank": std < 4.0,
            "path": png_p.relative_to(ROOT).as_posix(),
        })
    return res


def build_and_render_all_phase4_deliverables(*, render_videos: bool = True, force_rerender: bool = False) -> dict[str, Any]:
    """Generate gallery, 6 preview PNGs, contact sheet, validations, and 4 Full HD demo MP4s."""
    pathway_tl, pathway_audio = build_forest_pathway_demo_timeline(fps=30)
    bamboo_tl = build_bamboo_conversation_demo_timeline(fps=30)
    waterfall_tl = build_waterfall_demo_timeline(fps=30)
    sunset_tl = build_sunset_hill_demo_timeline(fps=30)

    timelines = {
        "forest_pathway_demo": pathway_tl,
        "bamboo_forest_demo": bamboo_tl,
        "waterfall_background_demo": waterfall_tl,
        "sunset_hill_demo": sunset_tl,
    }

    gallery_html = generate_background_review_gallery(timelines)
    previews = render_env_previews_and_contact_sheet(gallery_html)

    validations = {
        "forest_pathway_walking_gajju": validate_walking_frames(
            character_id="gajju_elephant", frames=pathway_tl["frames"], background_id="forest_pathway_v2"
        ),
        "forest_pathway_walking_chikki": validate_walking_frames(
            character_id="chikki_squirrel", frames=pathway_tl["frames"], background_id="forest_pathway_v2"
        ),
        "forest_pathway_walking_koko": validate_walking_frames(
            character_id="koko_monkey", frames=pathway_tl["frames"], background_id="forest_pathway_v2"
        ),
        "bamboo_forest_conversation": validate_conversation_timeline(bamboo_tl),
        "waterfall_background_conversation": validate_conversation_timeline(waterfall_tl),
        "sunset_hill_conversation": validate_conversation_timeline(sunset_tl),
    }

    rendered_demos: dict[str, Any] = {}
    visual_checks: dict[str, Any] = {}
    if render_videos:
        DEMOS_DIR.mkdir(parents=True, exist_ok=True)
        DEMO_AUDIO_DIR.mkdir(parents=True, exist_ok=True)

        wav_map = {
            "forest_pathway_demo": _mix_pathway_audio(pathway_tl, pathway_audio, DEMO_AUDIO_DIR / "forest_pathway_mix.wav"),
            "bamboo_forest_demo": _write_silence_wav(bamboo_tl["duration_seconds"], DEMO_AUDIO_DIR / "bamboo_silence.wav"),
            "waterfall_background_demo": _write_silence_wav(waterfall_tl["duration_seconds"], DEMO_AUDIO_DIR / "waterfall_silence.wav"),
            "sunset_hill_demo": _write_silence_wav(sunset_tl["duration_seconds"], DEMO_AUDIO_DIR / "sunset_silence.wav"),
        }

        for demo_id, tl in timelines.items():
            mp4_p = DEMOS_DIR / f"{demo_id}.mp4"
            comp = None
            if not force_rerender and mp4_p.is_file():
                try:
                    c = inspect_mp4_comprehensive(
                        mp4_p,
                        expected_frames=int(tl["total_frames"]),
                        expected_duration=float(tl["duration_seconds"]),
                        tolerance_ms=110.0,
                    )
                    if c.get("within_300s_limit"):
                        comp = c
                except Exception:
                    comp = None
            if comp is None:
                comp = _render_demo_mp4(
                    demo_id=demo_id,
                    timeline=tl,
                    wav_path=wav_map[demo_id],
                    out_mp4=mp4_p,
                    gallery_html=gallery_html,
                )
            rendered_demos[demo_id] = comp
            visual_checks[demo_id] = _extract_sequential_checks(demo_id, mp4_p, float(tl["duration_seconds"]))

    return {
        "gallery_html": gallery_html.relative_to(ROOT).as_posix(),
        "previews": previews,
        "validations": validations,
        "rendered_demos": rendered_demos,
        "visual_checks": visual_checks,
    }


if __name__ == "__main__":
    print(json.dumps(build_and_render_all_phase4_deliverables(render_videos=True), indent=2))
