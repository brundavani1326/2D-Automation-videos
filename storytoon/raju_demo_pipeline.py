"""Step 5 & 6: Raju demo timelines, RMS lip-sync, audio mixing, and complete HTML preview."""

from __future__ import annotations

from array import array
import json
import math
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote
import xml.etree.ElementTree as ET

from storytoon.audio_engine import get_audio_duration
from storytoon.audio_mixer import (
    CHANNELS,
    SAMPLE_RATE,
    SAMPLE_WIDTH,
    decode_audio,
    frames_to_samples,
    validate_wav,
    write_wav,
)
from storytoon.blink_animation import get_blink_schedule, get_eye_openness
from storytoon.body_animation import get_body_state
from storytoon.custom_character_rig import CustomCharacterRig
from storytoon.lip_sync import analyze_audio
from storytoon.locomotion_animation import get_motion_state
from storytoon.timing_engine import frames_to_seconds, seconds_to_frames

ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT / "output" / "custom_character_demo" / "raju"
RAJU_DIR = ROOT / "assets" / "characters" / "custom" / "raju"
AUDIO_ASSETS = ROOT / "assets" / "audio"

FPS = 30
OPENING_PAUSE_SEC = 0.5
DEFAULT_CLOSING_PAUSE_SEC = 0.55
JUMP_CLOSING_PAUSE_SEC = 1.6  # Room for joyful jumping celebration in Scene 3


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _clamp_angle(angle: float, limits: dict[str, float] | None) -> float:
    if not limits:
        return round(angle, 4)
    return round(max(float(limits["min_deg"]), min(float(limits["max_deg"]), angle)), 4)


def _compute_pose_for_action(
    action: str,
    time_seconds: float,
    speaking: bool,
    phase_local_time: float,
) -> dict[str, float]:
    """Compute Raju-safe pose angles avoiding extreme >95 deg sleeve/hip seam stress."""
    idle_phase = 2.0 * math.pi * time_seconds / 3.0
    pose = {
        "translate_x": math.sin(idle_phase) * 1.4,
        "translate_y": 0.0,
        "scale_x": 1.0 + ((math.sin(idle_phase) + 1.0) / 2.0) * 0.004,
        "scale_y": 1.0 + ((math.sin(idle_phase) + 1.0) / 2.0) * 0.010,
        "head": math.sin(idle_phase) * 1.5,
        "left_arm": 0.0,
        "right_arm": 0.0,
        "left_hand": 0.0,
        "right_hand": 0.0,
        "left_leg": 0.0,
        "right_leg": 0.0,
        "left_shoe": 0.0,
        "right_shoe": 0.0,
    }

    if action == "waving":
        p = 2.0 * math.pi * time_seconds / 0.85
        pose["right_arm"] = -95.0 + math.sin(p) * 10.0
        pose["right_hand"] = math.sin(p + 0.5) * 10.0
        pose["left_arm"] = math.sin(idle_phase) * 2.0
        pose["head"] = -4.0 + math.sin(p * 0.5) * 2.0

    elif action == "walking":
        # Gentle stride +/-13 deg keeps hip seam sealed while reading clearly as walking
        motion = get_motion_state("walking", time_seconds, direction=1)
        scale_leg = 13.0 / 22.0
        scale_arm = 14.0 / 18.0
        pose["left_arm"] = motion["left_arm"] * scale_arm
        pose["right_arm"] = motion["right_arm"] * scale_arm
        pose["left_leg"] = motion["left_leg"] * scale_leg
        pose["right_leg"] = motion["right_leg"] * scale_leg
        pose["left_shoe"] = -pose["left_leg"] * 0.35
        pose["right_shoe"] = -pose["right_leg"] * 0.35
        pose["translate_y"] = motion["body_y"]
        pose["head"] = math.sin(2.0 * math.pi * time_seconds / 1.2) * 2.0

    elif action == "pointing":
        p = 2.0 * math.pi * time_seconds / 2.0
        pose["right_arm"] = -60.0 + math.sin(p) * 2.5
        pose["right_hand"] = -6.0
        pose["left_arm"] = 4.0 + math.sin(idle_phase) * 2.0
        pose["head"] = -3.0

    elif action == "talking":
        p = 2.0 * math.pi * time_seconds / 1.5
        amp = 1.0 if speaking else 0.35
        pose["left_arm"] = (12.0 + math.sin(p) * 7.0) * amp
        pose["right_arm"] = (-18.0 + math.sin(p + math.pi / 2) * 9.0) * amp
        pose["left_hand"] = math.sin(p) * 5.0 * amp
        pose["right_hand"] = math.cos(p) * 6.0 * amp
        pose["head"] = math.sin(p * 1.1) * 3.5 * amp

    elif action == "jumping":
        body = get_body_state("jumping", phase_local_time % 1.6)
        pose["translate_y"] = body["body_y"] * 0.88
        pose["scale_x"] = body["scale_x"]
        pose["scale_y"] = body["scale_y"]
        air = max(0.0, min(1.0, -body["body_y"] / 65.0))
        pose["left_arm"] = 82.0 * air
        pose["right_arm"] = -82.0 * air
        pose["left_leg"] = 10.0 * air
        pose["right_leg"] = -10.0 * air
        pose["head"] = -3.0 * air

    return pose


def _blend_poses(a: dict[str, float], b: dict[str, float], alpha: float) -> dict[str, float]:
    return {k: _lerp(a[k], b[k], alpha) for k in a}


def build_timelines_and_lipsync(language: str, demo_dir: Path = DEMO_DIR) -> dict[str, Any]:
    """Build timing, RMS lip-sync, and unified animation JSON for one language."""
    audio_manifest = json.loads(
        (demo_dir / "audio" / language / f"audio_manifest_{language}.json").read_text(encoding="utf-8")
    )
    rig = CustomCharacterRig(RAJU_DIR)
    limits = rig.metadata["rotation_limits"]

    timeline_scenes = []
    lip_scenes = []
    anim_scenes = []
    global_frame = 0

    for scene in audio_manifest["scenes"]:
        s_num = scene["scene_number"]
        opening_frames = seconds_to_frames(OPENING_PAUSE_SEC)
        closing_sec = JUMP_CLOSING_PAUSE_SEC if s_num == 3 else DEFAULT_CLOSING_PAUSE_SEC
        closing_frames = seconds_to_frames(closing_sec)

        dlg = scene["dialogues"][0]
        audio_path = ROOT / dlg["audio_path"]
        duration = get_audio_duration(audio_path)
        speech_frames = seconds_to_frames(duration)
        start_frame = opening_frames
        end_frame = start_frame + speech_frames
        scene_frames = end_frame + closing_frames

        # 1. Timeline entry
        dialogue_entry = {
            **dlg,
            "audio_duration_seconds": round(duration, 6),
            "duration_frames": speech_frames,
            "start_frame": start_frame,
            "end_frame": end_frame,
            "start_seconds": frames_to_seconds(start_frame),
            "end_seconds": frames_to_seconds(end_frame),
            "global_start_frame": global_frame + start_frame,
            "global_end_frame": global_frame + end_frame,
        }
        timeline_scenes.append(
            {
                "scene_number": s_num,
                "background_id": scene["background_id"],
                "background_asset": scene["background_asset"],
                "global_start_frame": global_frame,
                "global_end_frame": global_frame + scene_frames,
                "duration_frames": scene_frames,
                "duration_seconds": frames_to_seconds(scene_frames),
                "dialogues": [dialogue_entry],
            }
        )

        # 2. RMS lip-sync via existing StoryToon lip_sync.analyze_audio
        mouth_states = analyze_audio(audio_path, fps=FPS, frame_count=speech_frames)
        for st in mouth_states:
            st["scene_frame"] = start_frame + st["frame"]
        lip_scenes.append(
            {
                "scene_number": s_num,
                "duration_frames": scene_frames,
                "dialogues": [
                    {
                        **dialogue_entry,
                        "mouth_frames": mouth_states,
                    }
                ],
            }
        )
        speech_lookup = {st["scene_frame"]: st for st in mouth_states}

        # 3. Unified frame-by-frame animation timeline using Raju's actual rig
        blink_events = get_blink_schedule("leo", scene_frames / FPS, seed=100 + s_num)
        frames_out = []

        # Transition boundaries for multi-action scenes
        s2_switch_frame = int(round(scene_frames * 0.46))
        s3_jump_start = end_frame
        blend_frames = 8  # ~0.27s smooth ease

        for f in range(scene_frames):
            t = f / FPS
            sp = speech_lookup.get(f)
            speaking = sp is not None

            if s_num == 1:
                pose = _compute_pose_for_action("waving", t, speaking, t)
                active_action = "waving"
            elif s_num == 2:
                walk_pose = _compute_pose_for_action("walking", t, speaking, t)
                point_pose = _compute_pose_for_action("pointing", t, speaking, t)
                w = _smoothstep(s2_switch_frame - blend_frames, s2_switch_frame + blend_frames, f)
                pose = _blend_poses(walk_pose, point_pose, w)
                active_action = "walking" if w < 0.5 else "pointing"
            else:
                talk_pose = _compute_pose_for_action("talking", t, speaking, t)
                jump_t = max(0.0, (f - s3_jump_start) / FPS)
                jump_pose = _compute_pose_for_action("jumping", t, False, jump_t)
                w = _smoothstep(s3_jump_start - 2, s3_jump_start + blend_frames, f)
                pose = _blend_poses(talk_pose, jump_pose, w)
                active_action = "talking" if w < 0.5 else "jumping"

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
                pose[part] = _clamp_angle(pose[part], limits.get(part))

            eye_open = round(get_eye_openness(t, blink_events), 4)
            mouth_shape = sp["mouth_shape"] if sp is not None else "neutral"
            mouth_openness = sp["openness"] if sp is not None else 0.0

            frames_out.append(
                {
                    "frame": f,
                    "global_frame": global_frame + f,
                    "time_seconds": round(t, 6),
                    "active_action": active_action,
                    "eye_openness": eye_open,
                    "mouth_openness": mouth_openness,
                    "mouth_shape": mouth_shape,
                    "pose": {k: round(float(v), 5) for k, v in pose.items()},
                    "subtitle": (
                        {
                            "speaker_id": "raju",
                            "speaker_name": "Raju",
                            "text": dlg["text"],
                        }
                        if sp is not None
                        else None
                    ),
                }
            )

        anim_scenes.append(
            {
                "scene_number": s_num,
                "background_id": scene["background_id"],
                "background_asset": scene["background_asset"],
                "duration_frames": scene_frames,
                "duration_seconds": frames_to_seconds(scene_frames),
                "global_start_frame": global_frame,
                "global_end_frame": global_frame + scene_frames,
                "frames": frames_out,
            }
        )
        global_frame += scene_frames

    timelines_dir = demo_dir / "timelines"
    timelines_dir.mkdir(parents=True, exist_ok=True)

    timeline_doc = {
        "title": audio_manifest["title"],
        "language": language,
        "fps": FPS,
        "resolution": {"width": 1920, "height": 1080},
        "total_scenes": len(timeline_scenes),
        "total_frames": global_frame,
        "total_duration_seconds": frames_to_seconds(global_frame),
        "scenes": timeline_scenes,
    }
    (timelines_dir / f"timeline_{language}.json").write_text(
        json.dumps(timeline_doc, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    lip_doc = {
        "title": audio_manifest["title"],
        "language": language,
        "fps": FPS,
        "method": "rms_amplitude",
        "accuracy_note": (
            "Amplitude-based RMS lip-sync is approximate and drives mouth openness from "
            "audio energy rather than phoneme-level viseme alignment."
        ),
        "scenes": lip_scenes,
    }
    (timelines_dir / f"lip_sync_{language}.json").write_text(
        json.dumps(lip_doc, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    anim_doc = {
        "title": audio_manifest["title"],
        "language": language,
        "fps": FPS,
        "resolution": {"width": 1920, "height": 1080},
        "total_scenes": len(anim_scenes),
        "total_frames": global_frame,
        "total_duration_seconds": frames_to_seconds(global_frame),
        "scenes": anim_scenes,
    }
    (timelines_dir / f"animation_{language}.json").write_text(
        json.dumps(anim_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )

    return {"timeline": timeline_doc, "lip_sync": lip_doc, "animation": anim_doc}


def _read_mono_wav(path: Path) -> array:
    import wave

    with wave.open(str(path), "rb") as w:
        assert w.getframerate() == SAMPLE_RATE
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2
        samples = array("h")
        samples.frombytes(w.readframes(w.getnframes()))
    return samples


def build_demo_audio_tracks(language: str, demo_dir: Path = DEMO_DIR) -> dict[str, Any]:
    """Mix dialogue-only WAVs and enhanced (music + ambience) WAVs for one language."""
    timeline = json.loads((demo_dir / "timelines" / f"timeline_{language}.json").read_text(encoding="utf-8"))
    anim = json.loads((demo_dir / "timelines" / f"animation_{language}.json").read_text(encoding="utf-8"))

    scenes_audio_dir = demo_dir / "audio" / language / "scenes"
    scenes_audio_dir.mkdir(parents=True, exist_ok=True)

    complete_dialogue_pcm = bytearray()
    complete_enhanced_pcm = bytearray()

    music_samples = _read_mono_wav(AUDIO_ASSETS / "music" / "adventure_theme.wav")
    music_offset = 0

    scene_records = []
    for scene, anim_scene in zip(timeline["scenes"], anim["scenes"]):
        s_num = scene["scene_number"]
        total_samples = frames_to_samples(scene["duration_frames"], FPS)
        buf = bytearray(total_samples * SAMPLE_WIDTH)

        for dlg in scene["dialogues"]:
            start = frames_to_samples(dlg["start_frame"], FPS)
            end = frames_to_samples(dlg["end_frame"], FPS)
            speech = decode_audio(ROOT / dlg["audio_path"])
            avail = (end - start) * SAMPLE_WIDTH
            if len(speech) > avail:
                speech = speech[:avail]
            offset = start * SAMPLE_WIDTH
            buf[offset : offset + len(speech)] = speech

        scene_wav = scenes_audio_dir / f"scene_{s_num:03d}.wav"
        write_wav(scene_wav, buf)
        dur = validate_wav(scene_wav, total_samples)
        complete_dialogue_pcm.extend(buf)

        # Enhanced mix: dialogue (1.0) + adventure_theme (0.10) + ambience (0.06), ducked during speech
        voice_arr = array("h")
        voice_arr.frombytes(buf)
        amb_file = AUDIO_ASSETS / "ambience" / f"{scene['background_id']}.wav"
        amb_samples = _read_mono_wav(amb_file) if amb_file.is_file() else None

        mixed = array("h")
        duck = 1.0
        for i in range(total_samples):
            f_idx = min(int(i * FPS / SAMPLE_RATE), len(anim_scene["frames"]) - 1)
            speaking_now = anim_scene["frames"][f_idx]["subtitle"] is not None
            target_duck = 0.42 if speaking_now else 1.0
            duck += (target_duck - duck) * 0.002

            m_val = music_samples[(music_offset + i) % len(music_samples)] * 0.10 * duck
            a_val = (amb_samples[i % len(amb_samples)] * 0.06 * duck) if amb_samples is not None else 0.0
            sample = voice_arr[i] * 1.0 + m_val + a_val
            if sample > 32767:
                sample = 32767
            elif sample < -32768:
                sample = -32768
            mixed.append(int(round(sample)))

        music_offset = (music_offset + total_samples) % len(music_samples)
        enh_wav = scenes_audio_dir / f"scene_{s_num:03d}_enhanced.wav"
        write_wav(enh_wav, mixed.tobytes())
        validate_wav(enh_wav, total_samples)
        complete_enhanced_pcm.extend(mixed.tobytes())

        scene_records.append(
            {
                "scene_number": s_num,
                "duration_frames": scene["duration_frames"],
                "duration_seconds": dur,
                "dialogue_wav": scene_wav.relative_to(ROOT).as_posix(),
                "enhanced_wav": enh_wav.relative_to(ROOT).as_posix(),
            }
        )

    expected_total_samples = frames_to_samples(timeline["total_frames"], FPS)
    complete_wav = scenes_audio_dir / "complete_story.wav"
    write_wav(complete_wav, complete_dialogue_pcm)
    total_dur = validate_wav(complete_wav, expected_total_samples)

    complete_enh_wav = scenes_audio_dir / "complete_story_enhanced.wav"
    write_wav(complete_enh_wav, complete_enhanced_pcm)
    validate_wav(complete_enh_wav, expected_total_samples)

    manifest = {
        "language": language,
        "sample_rate": SAMPLE_RATE,
        "channels": CHANNELS,
        "fps": FPS,
        "total_frames": timeline["total_frames"],
        "total_duration_seconds": total_dur,
        "complete_dialogue_wav": complete_wav.relative_to(ROOT).as_posix(),
        "complete_enhanced_wav": complete_enh_wav.relative_to(ROOT).as_posix(),
        "scenes": scene_records,
    }
    (scenes_audio_dir / "scene_audio_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return manifest


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def build_complete_cartoon_html(demo_dir: Path = DEMO_DIR) -> Path:
    """Build interactive English & Telugu Raju cartoon HTML preview."""
    rig = CustomCharacterRig(RAJU_DIR)
    raju_svg = _strip_xml_decl((ROOT / rig.metadata["source"]).read_text(encoding="utf-8"))
    rig_json_str = json.dumps(rig.metadata)

    backgrounds_svg = {}
    for bg_id in ("sunny_park", "forest_clearing"):
        bg_path = ROOT / "assets" / "backgrounds" / f"{bg_id}.svg"
        backgrounds_svg[bg_id] = _strip_xml_decl(bg_path.read_text(encoding="utf-8"))

    anim_data: dict[str, Any] = {}
    audio_urls: dict[str, str] = {}
    preview_path = demo_dir / "previews" / "raju_complete_cartoon.html"
    preview_path.parent.mkdir(parents=True, exist_ok=True)

    for lang in ("en", "te"):
        anim_data[lang] = json.loads(
            (demo_dir / "timelines" / f"animation_{lang}.json").read_text(encoding="utf-8")
        )
        wav_path = demo_dir / "audio" / lang / "scenes" / "complete_story.wav"
        rel = Path(os.path.relpath(wav_path.resolve(), preview_path.parent.resolve())).as_posix()
        audio_urls[lang] = quote(rel, safe="/")

    payload_json = json.dumps(anim_data, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    bg_json = json.dumps(backgrounds_svg, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    audio_json = json.dumps(audio_urls)

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>StoryToon – Raju Multilingual Cartoon Demo</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #090e1a; color: #f8fafc; font-family: Arial, "Nirmala UI", "Noto Sans Telugu", sans-serif; }}
  .container {{ max-width: 1220px; margin: auto; padding: 20px; }}
  .brand {{ font-size: 24px; font-weight: bold; color: #38bdf8; }}
  .sub {{ font-size: 13px; color: #94a3b8; margin-bottom: 14px; }}
  .panel {{ background: #151e30; border: 1px solid #334155; border-radius: 16px; padding: 16px; }}
  .toolbar {{ display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-bottom: 14px; }}
  button, select {{ background: #263248; color: #fff; border: 1px solid #475569; border-radius: 8px; padding: 8px 14px; font-size: 13px; cursor: pointer; }}
  button.primary {{ background: #2563eb; border-color: #3b82f6; }}
  .spacer {{ flex: 1; }}
  .viewer {{ position: relative; width: 100%; aspect-ratio: 16 / 9; overflow: hidden; border-radius: 10px; background: #000; }}
  #stage {{ width: 100%; height: 100%; display: block; }}
  #subtitle {{ position: absolute; left: 8%; right: 8%; bottom: 2.8%; text-align: center;
               background: rgba(9, 14, 26, 0.84); color: #f8fafc; border: 1px solid rgba(148,163,184,0.35);
               border-radius: 12px; padding: 12px 20px; font-size: 26px; line-height: 1.45;
               font-family: "Nirmala UI", "Noto Sans Telugu", Arial, sans-serif; display: none; }}
  .status {{ margin-top: 10px; font-size: 13px; color: #cbd5e1; display: flex; justify-content: space-between; }}
</style>
</head>
<body>
<div class="container">
  <div class="brand" id="pageTitle">StoryToon – Raju Custom Character Demo</div>
  <div class="sub" id="pageSub">Experimental Magnific AI Raster-in-SVG Puppet | English &amp; Telugu | 1920x1080 @ 30 FPS</div>
  <div class="panel">
    <div class="toolbar" id="toolbar">
      <select id="langSelect">
        <option value="en">English (en-IN-PrabhatNeural)</option>
        <option value="te">Telugu (te-IN-MohanNeural)</option>
      </select>
      <button id="playBtn" class="primary">Play</button>
      <button id="pauseBtn">Pause</button>
      <button id="restartBtn">Restart</button>
      <button id="prevSceneBtn">Prev Scene</button>
      <button id="nextSceneBtn">Next Scene</button>
      <button id="fullBtn">Fullscreen</button>
      <span class="spacer"></span>
      <span id="timeLabel">0.00s / 0.00s</span>
    </div>
    <div id="viewer" class="viewer">
      <svg id="stage" viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid meet" xmlns="http://www.w3.org/2000/svg">
        <g id="bgLayer"></g>
        <!-- Scale Raju 560x800 rig by 0.96 and anchor ground_y (740) at y=950 centered at x=960 -->
        <g id="rajuStageSlot" transform="translate(960 950) scale(0.96) translate(-280 -740)">
          {raju_svg}
        </g>
      </svg>
      <div id="subtitle"></div>
    </div>
    <div class="status" id="statusBar">
      <span id="sceneLabel">Scene 1 / 3</span>
      <span id="actionLabel">Action: waving</span>
    </div>
  </div>
</div>
<audio id="audioPlayer" preload="auto"></audio>
<script>
const RIG = {rig_json_str};
const DATA = {payload_json};
const BACKGROUNDS = {bg_json};
const AUDIO_URLS = {audio_json};

const bgLayer = document.getElementById('bgLayer');
const subtitleEl = document.getElementById('subtitle');
const audioEl = document.getElementById('audioPlayer');
const LIM_PARTS = ['head','left_arm','right_arm','left_hand','right_hand','left_leg','right_leg','left_shoe','right_shoe'];

let currentLang = 'en';
let currentGlobalFrame = 0;
let playing = false;
let rafId = null;
let loadedBgId = null;

function buildFrameLookup(lang) {{
  const map = [];
  for (const sc of DATA[lang].scenes) {{
    for (const fr of sc.frames) {{
      map.push({{ scene: sc, frame: fr }});
    }}
  }}
  return map;
}}

const LOOKUPS = {{ en: buildFrameLookup('en'), te: buildFrameLookup('te') }};

function setBackground(bgId) {{
  if (loadedBgId === bgId) return;
  loadedBgId = bgId;
  bgLayer.innerHTML = BACKGROUNDS[bgId] || '';
  const inner = bgLayer.querySelector('svg');
  if (inner) {{
    inner.setAttribute('width', '1920');
    inner.setAttribute('height', '1080');
  }}
}}

function applyRajuFrame(frameObj) {{
  const p = frameObj.pose;
  const g = RIG.pivots.ground;
  const stageSvg = document.getElementById('stage');

  stageSvg.getElementById('raju_body').setAttribute(
    'transform',
    `translate(${{p.translate_x}} ${{p.translate_y}}) translate(${{g.x}} ${{g.y}}) scale(${{p.scale_x}} ${{p.scale_y}}) translate(${{-g.x}} ${{-g.y}})`
  );

  for (const part of LIM_PARTS) {{
    const el = stageSvg.getElementById(part);
    const piv = RIG.pivots[part];
    const deg = p[part] || 0;
    if (Math.abs(deg) > 1e-4) {{
      el.setAttribute('transform', `rotate(${{deg}} ${{piv.x}} ${{piv.y}})`);
    }} else {{
      el.removeAttribute('transform');
    }}
  }}

  const py = RIG.pivots.eyes.y;
  const eyeVal = frameObj.eye_openness;
  for (const eyeId of ['left_eye', 'right_eye']) {{
    const openEl = stageSvg.getElementById(eyeId + '_open_img');
    const closedEl = stageSvg.getElementById(eyeId + '_closed_img');
    const eg = stageSvg.getElementById(eyeId);
    if (eyeVal <= 0.15) {{
      openEl.setAttribute('display', 'none');
      closedEl.removeAttribute('display');
      eg.removeAttribute('transform');
    }} else {{
      closedEl.setAttribute('display', 'none');
      openEl.removeAttribute('display');
      eg.setAttribute('transform', `translate(0 ${{py}}) scale(1 ${{eyeVal}}) translate(0 ${{-py}})`);
    }}
  }}

  const viseme = frameObj.mouth_shape || 'neutral';
  for (const v of ['neutral','closed','open','wide','rounded','narrow']) {{
    const mel = stageSvg.getElementById('mouth_' + v + '_img');
    if (v === viseme) mel.removeAttribute('display'); else mel.setAttribute('display', 'none');
  }}

  if (frameObj.subtitle) {{
    subtitleEl.textContent = frameObj.subtitle.text;
    subtitleEl.style.display = 'block';
  }} else {{
    subtitleEl.style.display = 'none';
  }}
}}

function renderAtGlobalFrame(lang, idx) {{
  currentLang = lang;
  const list = LOOKUPS[lang];
  const clamped = Math.max(0, Math.min(list.length - 1, idx));
  currentGlobalFrame = clamped;
  const item = list[clamped];
  setBackground(item.scene.background_id);
  applyRajuFrame(item.frame);

  const totalSec = DATA[lang].total_duration_seconds;
  const curSec = clamped / DATA[lang].fps;
  document.getElementById('timeLabel').textContent = `${{curSec.toFixed(2)}}s / ${{totalSec.toFixed(2)}}s`;
  document.getElementById('sceneLabel').textContent = `Scene ${{item.scene.scene_number}} / ${{DATA[lang].total_scenes}} (${{item.scene.background_id}})`;
  document.getElementById('actionLabel').textContent = `Action: ${{item.frame.active_action}} | Mouth: ${{item.frame.mouth_shape}}`;
}}

// Deterministic hook used by Playwright frame renderer
window.renderRajuDemoFrame = (lang, globalFrameIndex) => {{
  playing = false;
  audioEl.pause();
  renderAtGlobalFrame(lang, globalFrameIndex);
}};

function switchLanguage(lang) {{
  playing = false;
  audioEl.pause();
  currentLang = lang;
  audioEl.src = AUDIO_URLS[lang];
  audioEl.currentTime = 0;
  renderAtGlobalFrame(lang, 0);
}}

function loop() {{
  if (!playing) return;
  const f = Math.floor(audioEl.currentTime * DATA[currentLang].fps);
  if (f >= LOOKUPS[currentLang].length) {{
    playing = false;
    renderAtGlobalFrame(currentLang, LOOKUPS[currentLang].length - 1);
    return;
  }}
  renderAtGlobalFrame(currentLang, f);
  rafId = requestAnimationFrame(loop);
}}

document.getElementById('langSelect').onchange = (e) => switchLanguage(e.target.value);
document.getElementById('playBtn').onclick = () => {{
  playing = true;
  audioEl.play().catch(() => {{}});
  rafId = requestAnimationFrame(loop);
}};
document.getElementById('pauseBtn').onclick = () => {{
  playing = false;
  audioEl.pause();
  if (rafId) cancelAnimationFrame(rafId);
}};
document.getElementById('restartBtn').onclick = () => {{
  audioEl.currentTime = 0;
  renderAtGlobalFrame(currentLang, 0);
  playing = true;
  audioEl.play().catch(() => {{}});
  rafId = requestAnimationFrame(loop);
}};
document.getElementById('prevSceneBtn').onclick = () => {{
  const curSc = LOOKUPS[currentLang][currentGlobalFrame].scene.scene_number;
  const target = Math.max(1, curSc - 1);
  const sc = DATA[currentLang].scenes.find(s => s.scene_number === target);
  if (sc) {{
    audioEl.currentTime = sc.global_start_frame / DATA[currentLang].fps;
    renderAtGlobalFrame(currentLang, sc.global_start_frame);
  }}
}};
document.getElementById('nextSceneBtn').onclick = () => {{
  const curSc = LOOKUPS[currentLang][currentGlobalFrame].scene.scene_number;
  const target = Math.min(DATA[currentLang].total_scenes, curSc + 1);
  const sc = DATA[currentLang].scenes.find(s => s.scene_number === target);
  if (sc) {{
    audioEl.currentTime = sc.global_start_frame / DATA[currentLang].fps;
    renderAtGlobalFrame(currentLang, sc.global_start_frame);
  }}
}};
document.getElementById('fullBtn').onclick = () => {{
  const viewer = document.getElementById('viewer');
  if (viewer.requestFullscreen) viewer.requestFullscreen();
}};

switchLanguage('en');
</script>
</body>
</html>"""

    preview_path.write_text(html_doc, encoding="utf-8")
    return preview_path


def run_all_timelines_and_preview(demo_dir: Path = DEMO_DIR) -> dict[str, Any]:
    """Build timelines, lip-sync, audio mixes, and HTML preview for both languages."""
    results: dict[str, Any] = {}
    for lang in ("en", "te"):
        tl = build_timelines_and_lipsync(lang, demo_dir)
        audio_mix = build_demo_audio_tracks(lang, demo_dir)
        results[lang] = {
            "total_frames": tl["timeline"]["total_frames"],
            "total_duration_seconds": tl["timeline"]["total_duration_seconds"],
            "dialogue_wav": audio_mix["complete_dialogue_wav"],
            "enhanced_wav": audio_mix["complete_enhanced_wav"],
        }
        print(
            f"[OK] {lang.upper()} | {tl['timeline']['total_frames']} frames | "
            f"{tl['timeline']['total_duration_seconds']:.2f}s | Audio mixed"
        )
    html_path = build_complete_cartoon_html(demo_dir)
    results["html_preview"] = html_path.relative_to(ROOT).as_posix()
    print(f"[OK] HTML preview: {html_path}")
    return results


if __name__ == "__main__":
    run_all_timelines_and_preview()
