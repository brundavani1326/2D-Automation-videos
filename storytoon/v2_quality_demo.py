"""Version 2 Quality Demonstration Audio, Timeline, Studio, & MP4 Pipeline.

Synthesizes English and Telugu excerpts of *Gajju and the Little Seed* strictly
using Google Gemini TTS (`gemini-3.8-flash-tts`), builds pre-evaluated 30 FPS
frame states with fixed orientation/mirroring, grounded acting, exclusive prop
continuity, audio-driven active-speaker-only lip-sync, and renders Full HD
1920x1080 30 FPS MP4 videos (`quality_demo_en.mp4` and `quality_demo_te.mp4`).
"""

from __future__ import annotations

import base64
import functools
import http.server
import json
import math
import os
import re
import socketserver
import subprocess
import tempfile
import threading
import time
import wave
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np
from playwright.sync_api import sync_playwright

from storytoon.animal_expressions import _mouth_svg_elements
from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import STANDARD_ANIMAL_EMOTIONS, STANDARD_MOUTH_SHAPES
from storytoon.background_animation import load_background
from storytoon.character_orientation import (
    build_stage_placement_transform,
    compute_eye_gaze_offset,
    transform_joint_to_world,
    validate_speaker_facing,
)
from storytoon.frame_renderer import validate_png
from storytoon.gemini_tts_provider import DEFAULT_V2_VOICE_MAP, V2_OUTPUT_DIR, synthesize_gemini_tts
from storytoon.lip_sync import analyze_audio
from storytoon.panchatantra_audio_library import AMBIENCE_DIR, MUSIC_DIR, SFX_DIR, verify_mp3_with_ffmpeg
from storytoon.panchatantra_audio_mixer import mix_audio_layers
from storytoon.panchatantra_env_assets import render_env_asset_svg
from storytoon.panchatantra_phase5_renderer import _encode_pngs_to_silent_mp4
from storytoon.panchatantra_phase5_validator import RENDER_CONFIG, inspect_mp4_comprehensive
from storytoon.panchatantra_prop_assets import PROP_DEFINITIONS, load_prop_svg
from storytoon.scene_video_encoder import validate_video
from storytoon.v2_animal_acting import evaluate_character_acting
from storytoon.v2_story_planner import build_quality_demo_script
from storytoon.video_config import get_ffmpeg

ROOT_DIR = Path(__file__).resolve().parent.parent
CHARS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "characters"
QUALITY_DEMO_DIR = V2_OUTPUT_DIR / "quality_demo"


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def _lerp(a: float, b: float, u: float) -> float:
    return a + (b - a) * max(0.0, min(1.0, u))


def _ease_in_out(u: float) -> float:
    u = max(0.0, min(1.0, float(u)))
    return u * u * (3.0 - 2.0 * u)


def synthesize_demo_dialogue(language: str, *, pace_seconds: float = 0.25) -> list[dict[str, Any]]:
    """Synthesize all dialogue lines for the V2 quality demo using Google Gemini TTS."""
    script = build_quality_demo_script(language)
    lang = script["language"]
    voices = script["voices"]
    audio_dir = QUALITY_DEMO_DIR / "audio" / lang
    audio_dir.mkdir(parents=True, exist_ok=True)

    synthesized: list[dict[str, Any]] = []
    for beat in script["beats"]:
        spk = beat["speaker_id"]
        voice_name = voices.get(spk, DEFAULT_V2_VOICE_MAP[lang]["narrator"])
        res = synthesize_gemini_tts(
            text=beat["text"],
            voice_name=voice_name,
            character_id=spk,
            language=lang,
            emotion=beat["emotion"],
            intensity=float(beat["intensity"]),
            output_mp3=audio_dir / f"{beat['beat_id']}.mp3",
            output_wav=audio_dir / f"{beat['beat_id']}.wav",
        )
        res["beat_id"] = beat["beat_id"]
        synthesized.append(res)
        if not res.get("cache_hit") and pace_seconds > 0:
            time.sleep(pace_seconds)
    return synthesized


def _load_wav_samples_48k(wav_path: Path) -> np.ndarray:
    with wave.open(str(wav_path), "rb") as wf:
        if wf.getframerate() != 48000 or wf.getnchannels() != 1:
            raise ValueError(f"Expected 48kHz mono WAV: {wav_path}")
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def build_demo_timeline_and_audio(language: str) -> dict[str, Any]:
    """Assemble exact 30 FPS timeline, RMS active-speaker lip-sync, and mixed audio track."""
    script = build_quality_demo_script(language)
    lang = script["language"]
    audio_dir = QUALITY_DEMO_DIR / "audio" / lang
    beats = script["beats"]

    # Measure actual WAV lengths and load lip-sync per spoken beat
    beat_records: list[dict[str, Any]] = []
    total_speech_s = 0.0
    for b in beats:
        wav_p = audio_dir / f"{b['beat_id']}.wav"
        mp3_p = audio_dir / f"{b['beat_id']}.mp3"
        meta_p = wav_p.with_suffix(".json")
        samples = _load_wav_samples_48k(wav_p)
        dur_s = round(len(samples) / 48000.0, 3)
        total_speech_s += dur_s
        beat_records.append({
            "beat": b,
            "wav_path": wav_p,
            "mp3_path": mp3_p,
            "samples": samples,
            "speech_dur_s": dur_s,
        })

    # Fit pads cleanly inside [25.0, 40.0]s if needed without cutting speech
    raw_pads = sum(float(rec["beat"].get("pad_before", 0.15)) + float(rec["beat"].get("pad_after", 0.25)) for rec in beat_records)
    raw_total = total_speech_s + raw_pads
    pad_scale = 1.0
    if raw_total > 39.2:
        avail_pad = max(0.6, 38.8 - total_speech_s)
        pad_scale = avail_pad / max(0.1, raw_pads)
    elif raw_total < 26.0:
        pad_scale = (28.0 - total_speech_s) / max(0.1, raw_pads)

    fps = 30
    cur_t = 0.0
    timeline_beats: list[dict[str, Any]] = []
    dialogue_chunks: list[np.ndarray] = []
    sfx_events: list[dict[str, Any]] = []

    sfx_dir = SFX_DIR
    for rec in beat_records:
        b = rec["beat"]
        pad_b = round(float(b.get("pad_before", 0.15)) * pad_scale, 3)
        pad_a = round(float(b.get("pad_after", 0.25)) * pad_scale, 3)
        speech_s = rec["speech_dur_s"]

        beat_start = round(cur_t, 3)
        speech_start = round(cur_t + pad_b, 3)
        speech_end = round(speech_start + speech_s, 3)
        beat_end = round(speech_end + pad_a, 3)

        # Pad audio sample buffer cleanly
        b_samples = round(pad_b * 48000)
        a_samples = round(pad_a * 48000)
        if b_samples > 0:
            dialogue_chunks.append(np.zeros(b_samples, dtype=np.float32))
        dialogue_chunks.append(rec["samples"])
        if a_samples > 0:
            dialogue_chunks.append(np.zeros(a_samples, dtype=np.float32))

        # Lip-sync frames ONLY for spoken dialogue lines spoken by animated animal characters
        visemes: list[str] = []
        if b["speaker_id"] in ("gajju_elephant", "chikki_squirrel"):
            speech_frames = max(1, math.ceil(speech_s * fps))
            ls = analyze_audio(str(rec["wav_path"]), fps=fps, frame_count=speech_frames)
            visemes = [item["mouth_shape"] for item in ls]

        if b.get("sfx"):
            sfx_p = sfx_dir / f"{b['sfx']}.mp3"
            if sfx_p.is_file():
                sfx_t = speech_start + (0.45 if b["sfx"] == "water_splash" else 0.12)
                sfx_events.append({"path": str(sfx_p), "time_seconds": round(sfx_t, 3), "gain": 0.85})

        timeline_beats.append({
            **b,
            "beat_start": beat_start,
            "speech_start": speech_start,
            "speech_end": speech_end,
            "beat_end": beat_end,
            "speech_duration": speech_s,
            "speech_visemes": visemes,
        })
        cur_t = beat_end

    dialogue_full = np.concatenate(dialogue_chunks) if dialogue_chunks else np.zeros(48000, dtype=np.float32)
    # Align audio length to exact multiple of 1/30s (1600 samples @ 48kHz) so audio == video frame duration
    samples_per_frame = 48000 // fps
    aligned_frames = max(1, math.ceil(len(dialogue_full) / samples_per_frame))
    aligned_samples = aligned_frames * samples_per_frame
    if len(dialogue_full) < aligned_samples:
        dialogue_full = np.concatenate([dialogue_full, np.zeros(aligned_samples - len(dialogue_full), dtype=np.float32)])
    actual_dur = round(aligned_frames / float(fps), 3)
    if not (25.0 <= actual_dur <= 40.0):
        raise ValueError(f"Demo {lang} duration {actual_dur}s outside strict 25-40s range!")

    # Mix complete audio track cleanly using V2 calibrated volumes
    music_path = MUSIC_DIR / f"{script['music_track']}.mp3"
    amb_path = AMBIENCE_DIR / f"{script['ambience_track']}.mp3"
    mixed_mp3 = audio_dir / f"quality_demo_mixed_{lang}.mp3"
    mixed_wav = audio_dir / f"quality_demo_mixed_{lang}.wav"
    dlg_wav = audio_dir / f"quality_demo_dialogue_{lang}.wav"

    with wave.open(str(dlg_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(48000)
        wf.writeframes(np.clip(np.rint(dialogue_full * 32767.0), -32767, 32767).astype(np.int16).tobytes())

    mix_stats = mix_audio_layers(
        dialogue_samples=dialogue_full,
        music_segments=[{"path": str(music_path), "duration_seconds": actual_dur}],
        ambience_path=str(amb_path),
        sfx_events=sfx_events,
        output_mp3=mixed_mp3,
        output_wav=mixed_wav,
        dialogue_volume=1.0,
        music_volume=0.11,
        ambience_volume=0.06,
        sfx_volume=0.22,
        duck_music_under_speech=0.35,
        duck_ambience_under_speech=0.58,
        total_duration_seconds=actual_dur,
    )

    if not verify_mp3_with_ffmpeg(mixed_mp3):
        raise RuntimeError(f"Mixed audio FFmpeg verification failed: {mixed_mp3}")

    # Pre-evaluate exact 30 FPS frame state for Python validation + zero-drift Chromium rendering
    gajju_meta = AnimalCharacterRig(CHARS_DIR / "gajju_elephant").metadata
    chikki_meta = AnimalCharacterRig(CHARS_DIR / "chikki_squirrel").metadata
    total_frames = round(actual_dur * fps)
    frames: list[dict[str, Any]] = []

    for fi in range(total_frames):
        t = fi / float(fps)
        active_tb = timeline_beats[-1]
        for tb in timeline_beats:
            if tb["beat_start"] <= t <= tb["beat_end"] + 1e-6:
                active_tb = tb
                break

        b_span = max(0.05, active_tb["beat_end"] - active_tb["beat_start"])
        u = max(0.0, min(1.0, (t - active_tb["beat_start"]) / b_span))
        is_speech = active_tb["speech_start"] <= t <= active_tb["speech_end"]

        # Smooth positions & facing check
        gx = _lerp(active_tb["gajju"]["x0"], active_tb["gajju"]["x1"], _ease_in_out(min(1.0, u * 1.25)))
        gy = float(active_tb["gajju"]["y"])
        cx = _lerp(active_tb["chikki"]["x0"], active_tb["chikki"]["x1"], _ease_in_out(min(1.0, u * 1.25)))
        cy = float(active_tb["chikki"]["y"])
        g_facing = active_tb["gajju"]["facing"]
        c_facing = active_tb["chikki"]["facing"]

        # Multi-phase Chikki action switching on Beat 2 (point -> pick -> plant)
        c_action = active_tb["chikki"]["action"]
        c_u = u
        if active_tb["chikki"].get("phase_actions"):
            p_acts = active_tb["chikki"]["phase_actions"]
            if u < 0.34:
                c_action = p_acts[0]
                c_u = u / 0.34
            elif u < 0.68:
                c_action = p_acts[1]
                c_u = (u - 0.34) / 0.34
            else:
                c_action = p_acts[2]
                c_u = (u - 0.68) / 0.32

        g_action = active_tb["gajju"]["action"]
        g_emo = active_tb["emotion"] if active_tb["speaker_id"] == "gajju_elephant" else (
            "sad" if active_tb["beat_id"] == "beat_04_chikki_scold_warning"
            else ("happy" if active_tb["beat_id"] == "beat_06_teamwork_sprout" else "curious" if active_tb["beat_id"] == "beat_02_chikki_excited_plant" else "neutral")
        )
        c_emo = active_tb["emotion"] if active_tb["speaker_id"] == "chikki_squirrel" else (
            "surprised" if active_tb["beat_id"] == "beat_03_gajju_splash_mistake"
            else ("sad" if active_tb["beat_id"] == "beat_05_gajju_apology" else "happy" if active_tb["beat_id"] == "beat_01_intro_discover" else "neutral")
        )

        g_is_spk = is_speech and active_tb["speaker_id"] == "gajju_elephant"
        c_is_spk = is_speech and active_tb["speaker_id"] == "chikki_squirrel"

        # Validate facing invariant every frame
        if g_is_spk:
            assert validate_speaker_facing(speaker_id="gajju_elephant", speaker_x=gx, facing_direction=g_facing, partner_x=cx)["ok"]
        if c_is_spk:
            assert validate_speaker_facing(speaker_id="chikki_squirrel", speaker_x=cx, facing_direction=c_facing, partner_x=gx)["ok"]

        g_pose = evaluate_character_acting("gajju_elephant", action=g_action, progress=u, time_s=t, emotion=g_emo, intensity=active_tb["intensity"], is_speaking=g_is_spk)
        c_pose = evaluate_character_acting("chikki_squirrel", action=c_action, progress=c_u, time_s=t, emotion=c_emo, intensity=active_tb["intensity"], is_speaking=c_is_spk)

        # Gaze targets
        g_tx = active_tb["gajju"].get("target_x", cx)
        g_ty = active_tb["gajju"].get("target_y", cy - 120)
        c_tx = active_tb["chikki"].get("target_x", gx)
        c_ty = active_tb["chikki"].get("target_y", gy - 140)
        g_gaze = compute_eye_gaze_offset(actor_x=gx, actor_y=gy, facing_direction=g_facing, target_x=g_tx, target_y=g_ty)
        c_gaze = compute_eye_gaze_offset(actor_x=cx, actor_y=cy, facing_direction=c_facing, target_x=c_tx, target_y=c_ty)

        # Natural asynchronous blink every ~3.4s
        g_blink = 0.08 < (t % 3.45) < 0.20
        c_blink = 0.08 < ((t + 1.35) % 3.15) < 0.20

        # Active speaker ONLY lip-sync (Narrator never moves character mouths!)
        g_vis = "closed"
        c_vis = "closed"
        if is_speech and active_tb["speech_visemes"]:
            s_idx = min(len(active_tb["speech_visemes"]) - 1, max(0, int((t - active_tb["speech_start"]) * fps)))
            if g_is_spk:
                g_vis = active_tb["speech_visemes"][s_idx]
            elif c_is_spk:
                c_vis = active_tb["speech_visemes"][s_idx]

        # Exclusive single-seed continuity tracking:
        # 1) Ground beside soil (u < 0.48 in beat_02, or all beat_01)
        # 2) Held in Chikki's mirrored left paw (0.48 <= u < 0.78 in beat_02)
        # 3) Tucked inside soil_pile top (u >= 0.78 in beat_02 and beats 3..5)
        # 4) Hidden once sprouted into growing_plant:seedling (beat_06)
        seed_mode = active_tb["seed_state"]
        seed_info: dict[str, Any] = {"visible": True, "state": "glowing", "x": 1042.0, "y": 844.0, "scale": 0.62}
        if active_tb["plant_state"] == "seedling":
            seed_info = {"visible": False, "state": "planted", "x": 960.0, "y": 838.0, "scale": 0.50}
        elif seed_mode == "ground_glowing":
            seed_info = {"visible": True, "state": "glowing", "x": 1042.0, "y": 844.0, "scale": 0.62}
        elif seed_mode == "pick_then_plant":
            if u < 0.48:
                seed_info = {"visible": True, "state": "glowing", "x": 1042.0, "y": 844.0, "scale": 0.62}
            elif u < 0.78:
                paw_pv = chikki_meta["joint_pivots"]["left_paw"]
                ga = chikki_meta["ground_alignment"]
                px, py = transform_joint_to_world(
                    paw_pv["x"],
                    paw_pv["y"],
                    ground_x=cx,
                    ground_y=cy,
                    scale=0.48,
                    anchor_x=ga["anchor_x"],
                    anchor_y=ga["ground_y"],
                    facing_direction=c_facing,
                    body_dx=c_pose["body_dx"],
                    body_dy=c_pose["body_dy"] + 8.0,
                )
                seed_info = {"visible": True, "state": "normal", "x": px - 8.0, "y": py - 6.0, "scale": 0.52}
            else:
                seed_info = {"visible": True, "state": "planted", "x": 960.0, "y": 836.0, "scale": 0.50}
        else:
            seed_info = {"visible": True, "state": "planted", "x": 960.0, "y": 836.0, "scale": 0.50}

        # Growing sprout emerges smoothly above soil mound only in beat 6
        plant_info: dict[str, Any] = {"visible": False, "state": "seedling", "x": 960.0, "y": 838.0, "scale": 0.01}
        if active_tb["plant_state"] == "seedling":
            grow_s = _lerp(0.35, 1.48, _ease_in_out(min(1.0, u * 1.45)))
            plant_info = {"visible": True, "state": "seedling", "x": 960.0, "y": 838.0, "scale": round(grow_s, 3)}

        # Compute Gajju trunk tip world coord for water droplet FX
        trunk_pv = gajju_meta["joint_pivots"]["trunk_tip"]
        g_ga = gajju_meta["ground_alignment"]
        tx_w, ty_w = transform_joint_to_world(
            trunk_pv["x"],
            trunk_pv["y"],
            ground_x=gx,
            ground_y=gy,
            scale=0.62,
            anchor_x=g_ga["anchor_x"],
            anchor_y=g_ga["ground_y"],
            facing_direction=g_facing,
            body_dx=g_pose["body_dx"],
            body_dy=g_pose["body_dy"],
        )

        # Camera smooth transition inside beat
        cam_z = active_tb["camera"]["zoom"]
        cam_px = active_tb["camera"]["pan_x"]
        cam_py = active_tb["camera"]["pan_y"]

        # Opening title card for first 1.6s cleanly without hiding characters
        title_alpha = max(0.0, 1.0 - max(0.0, t - 1.1) / 0.55) if t < 1.65 else 0.0

        frames.append({
            "frame": fi,
            "t": round(t, 4),
            "beat_id": active_tb["beat_id"],
            "speaker_id": active_tb["speaker_id"] if is_speech else "none",
            "subtitle": active_tb["text"] if is_speech else "",
            "camera": {"zoom": round(cam_z, 4), "pan_x": round(cam_px, 2), "pan_y": round(cam_py, 2)},
            "title_alpha": round(title_alpha, 3),
            "gajju": {
                "x": round(gx, 2),
                "y": gy,
                "scale": 0.62,
                "facing": g_facing,
                "emotion": g_emo,
                "viseme": g_vis,
                "gaze": list(g_gaze),
                "blink": g_blink,
                **g_pose,
            },
            "chikki": {
                "x": round(cx, 2),
                "y": cy,
                "scale": 0.48,
                "facing": c_facing,
                "emotion": c_emo,
                "viseme": c_vis,
                "gaze": list(c_gaze),
                "blink": c_blink,
                **c_pose,
            },
            "seed": seed_info,
            "plant": plant_info,
            "water_fx": bool(active_tb["water_fx"] and 0.18 <= u <= 0.85),
            "water_origin": [round(tx_w + 45.0, 1), round(ty_w - 20.0, 1)],
            "sparkles_fx": bool(active_tb["sparkles_fx"]),
        })

    timeline_obj = {
        "demo_id": script["demo_id"],
        "story_id": script["story_id"],
        "language": lang,
        "title": script["title"],
        "subtitle_header": script["subtitle_header"],
        "fps": fps,
        "total_frames": total_frames,
        "actual_duration_seconds": actual_dur,
        "background_id": script["background_id"],
        "voices": script["voices"],
        "tts_provider": "google_gemini_tts",
        "tts_model": "gemini-3.8-flash-tts",
        "audio": {
            "mixed_mp3": str(mixed_mp3.relative_to(ROOT_DIR)).replace("\\", "/"),
            "mixed_wav": str(mixed_wav.relative_to(ROOT_DIR)).replace("\\", "/"),
            "dialogue_wav": str(dlg_wav.relative_to(ROOT_DIR)).replace("\\", "/"),
            "mix_stats": mix_stats,
        },
        "beats": [
            {k: v for k, v in tb.items() if k != "speech_visemes"}
            for tb in timeline_beats
        ],
        "frames": frames,
    }
    tl_path = QUALITY_DEMO_DIR / f"demo_timeline_{lang}.json"
    tl_path.parent.mkdir(parents=True, exist_ok=True)
    tl_path.write_text(json.dumps(timeline_obj, indent=2, ensure_ascii=False), encoding="utf-8")
    return timeline_obj


def generate_v2_demo_studio_html(timelines: dict[str, dict[str, Any]]) -> Path:
    """Build standalone V2 HTML studio supporting interactive playback and Playwright 30 FPS rendering."""
    out_html = QUALITY_DEMO_DIR / "v2_demo_studio.html"

    chars_payload: dict[str, Any] = {}
    for cid in ("gajju_elephant", "chikki_squirrel"):
        rig = AnimalCharacterRig(CHARS_DIR / cid)
        expr_svgs = {}
        for emo in STANDARD_ANIMAL_EMOTIONS:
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

    bg_root, _ = load_background("chikki_flower_garden")
    bg_svg = _strip_xml_decl(ET.tostring(bg_root, encoding="unicode"))

    # Only props justified in the V2 quality demo: soil_pile, golden_seed, growing_plant
    props_payload: dict[str, Any] = {}
    for spec in PROP_DEFINITIONS:
        pid = spec["prop_id"]
        if pid not in ("soil_pile", "golden_seed", "growing_plant"):
            continue
        props_payload[pid] = {
            "ground_anchor": spec["ground_anchor"],
            "hold_anchor": spec["hold_anchor"],
            "states": {st: _strip_xml_decl(load_prop_svg(pid, st)) for st in spec["states"]},
        }

    env_payload = {
        "water_droplets": _strip_xml_decl(render_env_asset_svg("water_droplets")),
        "magical_sparkles": _strip_xml_decl(render_env_asset_svg("magical_sparkles")),
    }

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>StoryToon V2 Quality Demo Studio</title>
<style>
  html, body {{
    margin: 0; padding: 0; width: 100%; height: 100%;
    background: #0b1220; color: #f8fafc;
    font-family: "Noto Sans Telugu", "Nirmala UI", "Segoe UI", Arial, sans-serif;
    overflow: hidden;
  }}
  #storyStageContainer {{
    position: relative;
    width: 1920px;
    height: 1080px;
    overflow: hidden;
    background: #1a2433;
  }}
  #stageRootSvg {{
    width: 1920px;
    height: 1080px;
    display: block;
  }}
  #titleBanner {{
    position: absolute;
    top: 44px;
    left: 50%;
    transform: translateX(-50%);
    background: rgba(15, 23, 42, 0.78);
    border: 2px solid rgba(251, 191, 36, 0.65);
    border-radius: 22px;
    padding: 16px 38px;
    text-align: center;
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.35);
    pointer-events: none;
  }}
  #titleBanner h1 {{
    margin: 0;
    font-size: 46px;
    color: #fde68a;
    letter-spacing: 0.4px;
  }}
  #titleBanner p {{
    margin: 6px 0 0;
    font-size: 22px;
    color: #e2e8f0;
  }}
  #subtitleBox {{
    position: absolute;
    left: 50%;
    bottom: 34px;
    transform: translateX(-50%);
    max-width: 1460px;
    padding: 16px 34px;
    border-radius: 18px;
    background: rgba(12, 18, 30, 0.84);
    border: 1.5px solid rgba(255, 255, 255, 0.16);
    color: #ffffff;
    font-size: 36px;
    line-height: 1.42;
    font-weight: 600;
    text-align: center;
    text-shadow: 0 2px 6px rgba(0, 0, 0, 0.65);
    pointer-events: none;
    display: none;
  }}
  .spk-badge {{
    display: inline-block;
    font-size: 21px;
    font-weight: 700;
    padding: 3px 12px;
    border-radius: 999px;
    margin-right: 12px;
    vertical-align: middle;
  }}
</style>
</head>
<body>
<div id="storyStageContainer">
  <svg id="stageRootSvg" viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg"></svg>
  <div id="titleBanner"><h1 id="titleText"></h1><p id="titleSub"></p></div>
  <div id="subtitleBox"><span id="spkBadge" class="spk-badge"></span><span id="subText"></span></div>
</div>

<script>
const SVG_NS = "http://www.w3.org/2000/svg";
const CHARS = {json.dumps(chars_payload, ensure_ascii=False)};
const BG_SVG = {json.dumps(bg_svg, ensure_ascii=False)};
const PROPS = {json.dumps(props_payload, ensure_ascii=False)};
const ENV_FX = {json.dumps(env_payload, ensure_ascii=False)};
const TIMELINES = {json.dumps(timelines, ensure_ascii=False)};

let currentMountedLang = null;
let curExpr = {{ gajju_elephant: null, chikki_squirrel: null }};
let curSeedState = null;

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

function ensureStageBuilt(lang) {{
  if (currentMountedLang === lang) return;
  const root = document.getElementById('stageRootSvg');
  const bgDoc = new DOMParser().parseFromString(BG_SVG, 'image/svg+xml');
  root.innerHTML = '';
  Array.from(bgDoc.documentElement.children).forEach(ch => root.appendChild(document.importNode(ch, true)));

  const camRig = root.querySelector('#camera_rig') || root;
  const propBack = document.createElementNS(SVG_NS, 'g');
  propBack.setAttribute('id', 'v2_props_back');
  const charLayer = document.createElementNS(SVG_NS, 'g');
  charLayer.setAttribute('id', 'v2_characters');
  const propFront = document.createElementNS(SVG_NS, 'g');
  propFront.setAttribute('id', 'v2_props_front');
  const fxLayer = document.createElementNS(SVG_NS, 'g');
  fxLayer.setAttribute('id', 'v2_fx_layer');

  const anchorBefore = camRig.querySelector('#lighting') || camRig.querySelector('#foreground');
  if (anchorBefore) {{
    camRig.insertBefore(propBack, anchorBefore);
    camRig.insertBefore(charLayer, anchorBefore);
    camRig.insertBefore(propFront, anchorBefore);
    camRig.insertBefore(fxLayer, anchorBefore);
  }} else {{
    camRig.appendChild(propBack);
    camRig.appendChild(charLayer);
    camRig.appendChild(propFront);
    camRig.appendChild(fxLayer);
  }}

  // Soil pile (always grounded nicely at center clearing)
  const soilG = mountProp('soil_pile', 'normal', 'v2_soil_pile', 'soil_');
  const soilAnch = PROPS['soil_pile'].ground_anchor;
  soilG.setAttribute('transform', `translate(960 844) scale(1.06) translate(${{-soilAnch.x}} ${{-soilAnch.y}})`);
  propBack.appendChild(soilG);

  // Plant slot (hidden until beat 6)
  const plantG = mountProp('growing_plant', 'seedling', 'v2_growing_plant', 'plt_');
  plantG.style.display = 'none';
  propBack.appendChild(plantG);

  // Characters: Gajju & Chikki
  for (const cid of ['gajju_elephant', 'chikki_squirrel']) {{
    const g = document.createElementNS(SVG_NS, 'g');
    g.setAttribute('id', 'placed_' + cid);
    charLayer.appendChild(g);
    curExpr[cid] = null;
    mountCharacter(cid, 'neutral');
  }}

  // Single exclusive golden_seed container (above characters when held, on ground/soil otherwise)
  const seedG = document.createElementNS(SVG_NS, 'g');
  seedG.setAttribute('id', 'v2_golden_seed');
  propFront.appendChild(seedG);
  curSeedState = null;

  // FX groups (water droplets + sparkles)
  const waterG = document.createElementNS(SVG_NS, 'g');
  waterG.setAttribute('id', 'v2_fx_water');
  const wDoc = new DOMParser().parseFromString(ENV_FX['water_droplets'], 'image/svg+xml');
  Array.from(wDoc.documentElement.children).forEach(ch => {{
    const imp = document.importNode(ch, true);
    prefixIds(imp, 'wfx_');
    waterG.appendChild(imp);
  }});
  waterG.style.display = 'none';
  fxLayer.appendChild(waterG);

  const spkG = document.createElementNS(SVG_NS, 'g');
  spkG.setAttribute('id', 'v2_fx_sparkles');
  const sDoc = new DOMParser().parseFromString(ENV_FX['magical_sparkles'], 'image/svg+xml');
  Array.from(sDoc.documentElement.children).forEach(ch => {{
    const imp = document.importNode(ch, true);
    prefixIds(imp, 'sfx_');
    spkG.appendChild(imp);
  }});
  spkG.style.display = 'none';
  fxLayer.appendChild(spkG);

  const tl = TIMELINES[lang];
  document.getElementById('titleText').textContent = tl.title;
  document.getElementById('titleSub').textContent = tl.subtitle_header;
  currentMountedLang = lang;
}}

function mountProp(pid, st, domId, prefix) {{
  const pSpec = PROPS[pid];
  const raw = pSpec.states[st] || Object.values(pSpec.states)[0];
  const doc = new DOMParser().parseFromString(raw, 'image/svg+xml');
  const g = document.createElementNS(SVG_NS, 'g');
  g.setAttribute('id', domId);
  Array.from(doc.documentElement.children).forEach(ch => {{
    const imp = document.importNode(ch, true);
    prefixIds(imp, prefix);
    g.appendChild(imp);
  }});
  return g;
}}

function mountCharacter(cid, expr) {{
  if (curExpr[cid] === expr) return;
  const box = document.getElementById('placed_' + cid);
  if (!box) return;
  const ch = CHARS[cid];
  const xmlTxt = ch.emotion_svgs[expr] || ch.base_svg;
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
  const meta = CHARS[cid].metadata;
  const ga = meta.ground_alignment;
  mountCharacter(cid, fChar.emotion);

  const sign = fChar.facing === 'left' ? -1 : 1;
  const wx = fChar.x + fChar.body_dx;
  const wy = fChar.y + fChar.body_dy;
  const sx = sign * fChar.scale;
  const sy = fChar.scale;
  const rotPart = Math.abs(fChar.tilt_deg) > 0.01 ? ` rotate(${{fChar.tilt_deg.toFixed(2)}})` : '';
  box.setAttribute('transform', `translate(${{wx.toFixed(2)}} ${{wy.toFixed(2)}})${{rotPart}} scale(${{sx.toFixed(4)}} ${{sy.toFixed(4)}}) translate(${{-ga.anchor_x}} ${{-ga.ground_y}})`);

  // Joint rotations
  const pivots = meta.joint_pivots || {{}};
  for (const [pid, deg] of Object.entries(fChar.joint_rotations || {{}})) {{
    const el = qJoint(box, cid, pid);
    if (!el) continue;
    const pv = pivots[pid] || ga;
    const px = pv.x !== undefined ? pv.x : pv.anchor_x;
    const py = pv.y !== undefined ? pv.y : pv.ground_y;
    el.setAttribute('transform', `rotate(${{Number(deg).toFixed(2)}} ${{px}} ${{py}})`);
  }}

  // Eye gaze + subtle blink scale around eye center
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

  // Audio-driven viseme mouth (active speaker ONLY)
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
  ensureStageBuilt(lang);
  const root = document.getElementById('stageRootSvg');
  const camRig = root.querySelector('#camera_rig');
  if (camRig) {{
    const z = f.camera.zoom || 1.0;
    const px = f.camera.pan_x || 0;
    const py = f.camera.pan_y || 0;
    camRig.setAttribute('transform', `translate(960 540) scale(${{z.toFixed(4)}}) translate(${{(-960 + px).toFixed(2)}} ${{(-540 + py).toFixed(2)}})`);
  }}

  applyCharPose('gajju_elephant', f.gajju);
  applyCharPose('chikki_squirrel', f.chikki);

  // Update exclusive golden_seed
  const seedG = document.getElementById('v2_golden_seed');
  if (!f.seed.visible) {{
    seedG.style.display = 'none';
  }} else {{
    seedG.style.display = '';
    if (curSeedState !== f.seed.state) {{
      const rawS = PROPS['golden_seed'].states[f.seed.state] || PROPS['golden_seed'].states['normal'];
      const sDoc = new DOMParser().parseFromString(rawS, 'image/svg+xml');
      seedG.innerHTML = '';
      Array.from(sDoc.documentElement.children).forEach(ch => {{
        const imp = document.importNode(ch, true);
        prefixIds(imp, 'gs_');
        seedG.appendChild(imp);
      }});
      curSeedState = f.seed.state;
    }}
    const sa = f.seed.state === 'normal' ? PROPS['golden_seed'].hold_anchor : PROPS['golden_seed'].ground_anchor;
    seedG.setAttribute('transform', `translate(${{f.seed.x}} ${{f.seed.y}}) scale(${{f.seed.scale}}) translate(${{-sa.x}} ${{-sa.y}})`);
  }}

  // Growing sprout
  const plantG = document.getElementById('v2_growing_plant');
  if (f.plant && f.plant.visible) {{
    plantG.style.display = '';
    const pa = PROPS['growing_plant'].ground_anchor;
    plantG.setAttribute('transform', `translate(${{f.plant.x}} ${{f.plant.y}}) scale(${{f.plant.scale}}) translate(${{-pa.x}} ${{-pa.y}})`);
  }} else {{
    plantG.style.display = 'none';
  }}

  // Water droplets FX (strictly during Gajju trunk spray beat)
  const wG = document.getElementById('v2_fx_water');
  if (f.water_fx) {{
    wG.style.display = '';
    const driftY = (f.t * 140) % 90;
    const ox = f.water_origin[0] - 80;
    const oy = f.water_origin[1] - 110 + driftY * 0.45;
    wG.setAttribute('transform', `translate(${{ox.toFixed(1)}} ${{oy.toFixed(1)}}) scale(1.15)`);
  }} else {{
    wG.style.display = 'none';
  }}

  // Magical sparkles FX (strictly around golden seed / seedling, never floating randomly on heads)
  const sG = document.getElementById('v2_fx_sparkles');
  if (f.sparkles_fx) {{
    sG.style.display = '';
    const pulse = 0.90 + 0.12 * Math.sin(f.t * 6.0);
    sG.setAttribute('transform', `translate(860 665) scale(${{pulse.toFixed(3)}})`);
  }} else {{
    sG.style.display = 'none';
  }}

  // Title banner fade
  const titleEl = document.getElementById('titleBanner');
  titleEl.style.opacity = f.title_alpha;
  titleEl.style.display = f.title_alpha > 0.02 ? 'block' : 'none';

  // Subtitles & speaker pill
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
    }};
    const colors = {{
      narrator: '#475569',
      gajju_elephant: '#2563eb',
      chikki_squirrel: '#d97706',
    }};
    badge.textContent = names[f.speaker_id] || '';
    badge.style.background = colors[f.speaker_id] || '#334155';
    subTxt.textContent = f.subtitle;
  }} else {{
    subBox.style.display = 'none';
  }}
}}

window.__storyRenderAtTime = function(t, lang) {{
  const tl = TIMELINES[lang || 'en'];
  if (!tl) return;
  const idx = Math.max(0, Math.min(tl.frames.length - 1, Math.round(t * tl.fps)));
  renderFrameObj(lang || 'en', tl.frames[idx]);
}};

window.__storyRenderFrame = function(frameIdx, lang) {{
  const tl = TIMELINES[lang || 'en'];
  if (!tl) return;
  const idx = Math.max(0, Math.min(tl.frames.length - 1, Number(frameIdx)));
  renderFrameObj(lang || 'en', tl.frames[idx]);
}};

// Initialize frame 0 cleanly for browser visual inspection
window.addEventListener('DOMContentLoaded', () => window.__storyRenderFrame(0, 'en'));
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html, encoding="utf-8")
    return out_html


def _start_root_http():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT_DIR))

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


def render_quality_demo_mp4(
    language: str,
    timeline: dict[str, Any],
    studio_html: Path,
    *,
    reuse_existing_frames: bool = True,
) -> dict[str, Any]:
    """Render Full HD 1920x1080 30 FPS MP4 for one language and verify A/V integrity."""
    lang = timeline["language"]
    n_frames = int(timeline["total_frames"])
    out_mp4 = QUALITY_DEMO_DIR / f"quality_demo_{lang}.mp4"
    silent_mp4 = QUALITY_DEMO_DIR / f"_tmp_silent_{lang}.mp4"
    muxed_tmp = QUALITY_DEMO_DIR / f"_tmp_mux_{lang}.mp4"
    log_p = QUALITY_DEMO_DIR / f"encode_{lang}.log"
    frames_dir = Path(tempfile.gettempdir()) / f"storytoon_v2_demo_frames_{lang}"
    frames_dir.mkdir(parents=True, exist_ok=True)
    existing_count = len(list(frames_dir.glob("frame_*.jpg")))
    have_all_frames = reuse_existing_frames and existing_count == n_frames and (frames_dir / "frame_000000.png").is_file()

    if not have_all_frames:
        for old in list(frames_dir.glob("*.png")) + list(frames_dir.glob("*.jpg")):
            old.unlink(missing_ok=True)
        rel_html = str(studio_html.relative_to(ROOT_DIR)).replace("\\", "/")
        httpd, port = _start_root_http()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
                page = ctx.new_page()
                cdp = ctx.new_cdp_session(page)
                page.goto(f"http://127.0.0.1:{port}/{rel_html}", wait_until="networkidle")
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
                for fi in range(n_frames):
                    page.evaluate(f"window.__storyRenderFrame({fi}, '{lang}')")
                    if fi == 0:
                        shot_png = cdp.send("Page.captureScreenshot", {"format": "png"})
                        (frames_dir / "frame_000000.png").write_bytes(base64.b64decode(shot_png["data"]))
                    shot = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 98})
                    (frames_dir / f"frame_{fi:06d}.jpg").write_bytes(base64.b64decode(shot["data"]))
                ctx.close()
                browser.close()
        finally:
            httpd.shutdown()
            httpd.server_close()

    if not validate_png(frames_dir / "frame_000000.png", 1920, 1080):
        raise RuntimeError(f"Frame 0 validation failed for {lang}")

    ffmpeg = get_ffmpeg()
    enc_cmd = [
        ffmpeg,
        "-y",
        "-v",
        "error",
        "-framerate",
        str(int(RENDER_CONFIG["fps"])),
        "-i",
        str(frames_dir / "frame_%06d.jpg"),
        "-c:v",
        str(RENDER_CONFIG["video_codec"]),
        "-pix_fmt",
        str(RENDER_CONFIG["pixel_format"]),
        "-crf",
        str(int(RENDER_CONFIG["crf"])),
        "-preset",
        str(RENDER_CONFIG["preset"]),
        str(silent_mp4),
    ]
    enc = subprocess.run(enc_cmd, capture_output=True, text=True)
    if enc.returncode != 0:
        log_p.write_text(enc.stderr or enc.stdout, encoding="utf-8")
        raise RuntimeError(f"FFmpeg silent encode failed for {lang}; see {log_p}")

    # Mux mixed 48kHz audio cleanly into final Full HD MP4
    ffmpeg = get_ffmpeg()
    mixed_wav = ROOT_DIR / timeline["audio"]["mixed_wav"]
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-i",
            str(silent_mp4),
            "-i",
            str(mixed_wav),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "1",
            "-movflags",
            "+faststart",
            "-t",
            f"{n_frames / 30.0:.4f}",
            str(muxed_tmp),
        ],
        check=True,
    )
    muxed_tmp.replace(out_mp4)
    silent_mp4.unlink(missing_ok=True)

    # Validate final MP4 & clean up temp frames
    v_res = validate_video(out_mp4, n_frames)
    comp = inspect_mp4_comprehensive(
        out_mp4,
        expected_frames=n_frames,
        expected_duration=float(timeline["actual_duration_seconds"]),
        tolerance_ms=80.0,
    )
    if not (25.0 <= comp["video_duration_seconds"] <= 40.0):
        raise RuntimeError(f"Demo duration out of 25-40s range for {out_mp4}: {comp['video_duration_seconds']}s")
    comp["decoded_frames_checked"] = v_res["decoded_frames"]

    for img in list(frames_dir.glob("*.png")) + list(frames_dir.glob("*.jpg")):
        img.unlink(missing_ok=True)
    return comp


def run_quality_demo_pipeline(*, skip_tts: bool = False) -> dict[str, Any]:
    """Build timelines, studio, and EN + TE quality demo MP4s."""
    if not skip_tts:
        for lang in ("en", "te"):
            synthesize_demo_dialogue(lang)

    timelines = {
        lang: build_demo_timeline_and_audio(lang)
        for lang in ("en", "te")
    }
    studio_html = generate_v2_demo_studio_html(timelines)
    videos = {
        lang: render_quality_demo_mp4(lang, timelines[lang], studio_html)
        for lang in ("en", "te")
    }
    summary = {
        "studio_html": str(studio_html.relative_to(ROOT_DIR)).replace("\\", "/"),
        "videos": videos,
    }
    (QUALITY_DEMO_DIR / "quality_demo_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return summary


if __name__ == "__main__":
    import sys

    skip = "--skip-tts" in sys.argv
    out = run_quality_demo_pipeline(skip_tts=skip)
    print(json.dumps(out, indent=2))
