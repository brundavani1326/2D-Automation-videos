"""Full-story 30 FPS master timeline, dynamic scene composition, and mixed audio
engine for Panchatantra Phase 4 (`The Elephant Who Forgot His Strength`)."""

from __future__ import annotations

import array
import json
import math
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

from mutagen.mp3 import MP3

from storytoon.audio_mixer import CHANNELS, FFMPEG, SAMPLE_RATE, SAMPLE_WIDTH, decode_audio
from storytoon.lip_sync import analyze_audio
from storytoon.panchatantra_audio_library import AMBIENCE_DIR, MUSIC_DIR, SFX_DIR, verify_mp3_with_ffmpeg
from storytoon.panchatantra_audio_mixer import decode_to_float_mono, mix_audio_layers

ROOT_DIR = Path(__file__).resolve().parent.parent
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
MAX_TOTAL_SECONDS = 300.0


def _pcm_to_mp3(pcm: bytes, out_mp3: Path) -> None:
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_wav = Path(tmp.name)
    try:
        with wave.open(str(tmp_wav), "wb") as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(SAMPLE_WIDTH)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm)
        res = subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-i", str(tmp_wav), "-codec:a", "libmp3lame", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "1", str(out_mp3)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg encode failed for {out_mp3}: {res.stderr}")
    finally:
        tmp_wav.unlink(missing_ok=True)


def _float_samples_to_pcm(samples: list[float]) -> bytes:
    arr = array.array(
        "h",
        (max(-32767, min(32767, int(round(x * 32767.0)))) for x in samples),
    )
    return arr.tobytes()


def build_language_master_timeline_and_audio(
    language: str,
    *,
    fps: int = 30,
    plan_dir: Path | None = None,
) -> dict[str, Any]:
    """Assemble sample-accurate dialogue audio, 30 FPS timelines, and full mixed audio."""
    if language not in ("en", "te"):
        raise ValueError(f"Unsupported language {language!r}")
    p_dir = plan_dir or PLAN_DIR
    scene_plan = json.loads((p_dir / f"scene_plan_{language}.json").read_text(encoding="utf-8"))
    dl_manifest = json.loads((p_dir / "audio" / "dialogue_manifest.json").read_text(encoding="utf-8"))

    intro_rec = dl_manifest["intros"][language]
    if not intro_rec.get("audio_path") or not (ROOT_DIR / intro_rec["audio_path"]).is_file():
        raise RuntimeError(
            f"Synthesized intro audio missing for '{language}'. Run Phase 4 speech synthesis with network access first."
        )

    line_map = {rec["line_id"]: rec for rec in dl_manifest["dialogues"][language]}

    scene_audio_dir = p_dir / "audio" / "scenes" / language
    story_audio_dir = p_dir / "audio" / "story"
    timelines_dir = p_dir / "timelines"
    comp_dir = p_dir / "composition"
    for d in (scene_audio_dir, story_audio_dir, timelines_dir, comp_dir):
        d.mkdir(parents=True, exist_ok=True)

    full_dialogue_pcm: list[bytes] = []
    music_segments: list[dict[str, Any]] = []
    sfx_events: list[dict[str, Any]] = []
    ambience_segments: list[dict[str, Any]] = []
    lip_sync_frames: list[dict[str, Any]] = []
    subtitles: list[dict[str, Any]] = []
    scene_timelines: list[dict[str, Any]] = []

    cursor_samples = 0

    def _append_silence(seconds: float) -> None:
        nonlocal cursor_samples
        cnt = max(0, int(round(seconds * SAMPLE_RATE)))
        if cnt > 0:
            full_dialogue_pcm.append(b"\x00\x00" * cnt)
            cursor_samples += cnt

    # 1. Animated Title Intro Segment
    intro_start_s = 0.0
    _append_silence(0.65)
    intro_mp3 = ROOT_DIR / intro_rec["audio_path"]
    intro_pcm = decode_audio(intro_mp3)
    intro_n = len(intro_pcm) // SAMPLE_WIDTH
    intro_speech_start_s = round(cursor_samples / SAMPLE_RATE, 4)
    full_dialogue_pcm.append(intro_pcm)
    cursor_samples += intro_n
    intro_speech_end_s = round(cursor_samples / SAMPLE_RATE, 4)
    _append_silence(0.75)
    intro_end_s = round(cursor_samples / SAMPLE_RATE, 4)

    subtitles.append({
        "kind": "title_intro",
        "scene_id": "intro",
        "speaker_id": "narrator",
        "start_seconds": intro_speech_start_s,
        "end_seconds": intro_speech_end_s,
        "text": intro_rec["text"],
    })
    music_segments.append({
        "track_id": "happy_forest_morning",
        "path": str(MUSIC_DIR / "happy_forest_morning.mp3"),
        "start_seconds": intro_start_s,
        "end_seconds": intro_end_s,
    })
    sfx_events.append({
        "sfx_id": "magical_discovery_chime",
        "path": str(SFX_DIR / "magical_discovery_chime.mp3"),
        "time_seconds": 0.25,
        "gain": 0.65,
    })

    # 2. All 10 Story Scenes Driven by Exact Recorded Audio Lengths
    for sc_idx, sc in enumerate(scene_plan["scenes"]):
        sid = sc["scene_id"]
        snum = sc["scene_number"]
        scene_start_samples = cursor_samples
        scene_start_s = round(scene_start_samples / SAMPLE_RATE, 4)
        scene_pcm_parts: list[bytes] = []

        # Scene opening movement lead-in (keeps character entry visible before speech)
        lead_samples = int(round(0.9 * SAMPLE_RATE))
        scene_pcm_parts.append(b"\x00\x00" * lead_samples)
        cursor_samples += lead_samples

        # Schedule timed scene SFX
        for tsfx in sc.get("timed_sound_effects", []):
            sfx_id = tsfx["sfx_id"]
            sfx_p = SFX_DIR / f"{sfx_id}.mp3"
            if sfx_p.is_file():
                sfx_events.append({
                    "sfx_id": sfx_id,
                    "path": str(sfx_p),
                    "time_seconds": round(scene_start_s + float(tsfx["time_seconds"]), 3),
                    "gain": 0.72,
                })

        dialogue_entries: list[dict[str, Any]] = []
        for dl_idx, dl in enumerate(sc["dialogue_sequence"]):
            lid = dl["line_id"]
            rec = line_map.get(lid)
            if not rec or not rec.get("audio_path"):
                raise RuntimeError(f"Synthesized dialogue audio missing for {language}:{lid}")
            mp3_p = ROOT_DIR / rec["audio_path"]
            if not mp3_p.is_file():
                raise RuntimeError(f"Audio file missing on disk: {mp3_p}")

            pcm = decode_audio(mp3_p)
            n_samp = len(pcm) // SAMPLE_WIDTH
            line_start_s = round(cursor_samples / SAMPLE_RATE, 4)
            line_end_s = round((cursor_samples + n_samp) / SAMPLE_RATE, 4)
            actual_dur_s = round(n_samp / SAMPLE_RATE, 4)

            # RMS Lip-sync frames ONLY for non-narrator active characters
            spk = dl["speaker_id"]
            start_frame = round(line_start_s * fps)
            expected_frames = max(1, round(actual_dur_s * fps))
            if spk in ("gajju_elephant", "chikki_squirrel"):
                lip_states = analyze_audio(mp3_p, fps=fps, frame_count=expected_frames)
                for st in lip_states:
                    lip_sync_frames.append({
                        "frame": start_frame + st["frame"],
                        "time": round(line_start_s + st["time_seconds"], 4),
                        "scene_id": sid,
                        "speaker_id": spk,
                        "mouth_shape": st["mouth_shape"],
                        "openness": st["openness"],
                    })

            subtitles.append({
                "kind": "dialogue",
                "scene_id": sid,
                "line_id": lid,
                "speaker_id": spk,
                "emotion": dl["emotion"],
                "start_seconds": line_start_s,
                "end_seconds": line_end_s,
                "text": dl["text"],
            })

            scene_pcm_parts.append(pcm)
            cursor_samples += n_samp

            pause_s = float(dl.get("pause_after_s", 0.55))
            # Slightly tighter last pause if nearing closing
            pause_samp = int(round(pause_s * SAMPLE_RATE))
            scene_pcm_parts.append(b"\x00\x00" * pause_samp)
            cursor_samples += pause_samp

            dialogue_entries.append({
                "line_id": lid,
                "speaker_id": spk,
                "emotion": dl["emotion"],
                "emotion_intensity": dl["emotion_intensity"],
                "action": dl.get("action", "talking"),
                "rig_animation": dl.get("rig_animation", "talking"),
                "listener_reaction": dl.get("listener_reaction", "head_nodding"),
                "voice_profile_id": rec["voice_profile_id"],
                "voice_approval_status": rec["voice_approval_status"],
                "audio_path": rec["audio_path"],
                "start_seconds": line_start_s,
                "end_seconds": line_end_s,
                "actual_speech_seconds": actual_dur_s,
                "pause_after_seconds": pause_s,
                "text": dl["text"],
            })

        # Scene closing action + transition buffer
        trail_s = 1.9 if sc_idx == len(scene_plan["scenes"]) - 1 else 0.75
        trail_samp = int(round(trail_s * SAMPLE_RATE))
        scene_pcm_parts.append(b"\x00\x00" * trail_samp)
        cursor_samples += trail_samp
        scene_end_s = round(cursor_samples / SAMPLE_RATE, 4)
        scene_dur_s = round(scene_end_s - scene_start_s, 4)

        full_dialogue_pcm.extend(scene_pcm_parts)
        sc_speech_bytes = b"".join(scene_pcm_parts)

        # Save scene speech MP3 and scene mixed MP3
        sc_speech_mp3 = scene_audio_dir / f"{sid}_speech.mp3"
        _pcm_to_mp3(sc_speech_bytes, sc_speech_mp3)

        mus_id = sc.get("music_mood") or "happy_forest_morning"
        amb_id = sc.get("ambience") or "peaceful_forest"
        music_segments.append({
            "track_id": mus_id,
            "path": str(MUSIC_DIR / f"{mus_id}.mp3"),
            "start_seconds": scene_start_s,
            "end_seconds": scene_end_s,
        })
        ambience_segments.append({
            "ambience_id": amb_id,
            "path": str(AMBIENCE_DIR / f"{amb_id}.mp3"),
            "start_seconds": scene_start_s,
            "end_seconds": scene_end_s,
        })

        # Scene-level mix
        sc_samples = decode_to_float_mono(sc_speech_mp3)
        sc_sfx = [
            {
                "path": str(SFX_DIR / f"{ts['sfx_id']}.mp3"),
                "time_seconds": float(ts["time_seconds"]),
                "gain": 0.72,
            }
            for ts in sc.get("timed_sound_effects", [])
            if (SFX_DIR / f"{ts['sfx_id']}.mp3").is_file()
        ]
        mix_audio_layers(
            dialogue_samples=sc_samples,
            music_segments=[{
                "path": str(MUSIC_DIR / f"{mus_id}.mp3"),
                "start_seconds": 0.0,
                "end_seconds": scene_dur_s,
            }],
            ambience_path=AMBIENCE_DIR / f"{amb_id}.mp3",
            sfx_events=sc_sfx,
            output_mp3=scene_audio_dir / f"{sid}_mixed.mp3",
            dialogue_volume=1.0,
            music_volume=0.14,
            ambience_volume=0.07,
            sfx_volume=0.22,
            total_duration_seconds=scene_dur_s,
        )

        # Dynamic motion & camera specs for scene
        char_tracks = []
        for cp in sc["character_positions"]:
            char_tracks.append({
                "character_id": cp["character_id"],
                "slot": cp["slot"],
                "start_x": cp["start_ground_x"],
                "target_x": cp["target_ground_x"],
                "end_x": cp["end_ground_x"],
                "ground_y": cp["ground_y"],
                "svg_scale": cp["svg_scale"],
                "draw_width": cp["draw_width"],
                "draw_height": cp["draw_height"],
                "depth_order": cp["depth_order"],
                "walk_in_duration": 1.15 if cp["has_movement_path"] else 0.0,
            })

        scene_timelines.append({
            "scene_id": sid,
            "scene_number": snum,
            "scene_title": sc["scene_title"],
            "narrative_purpose": sc["narrative_purpose"],
            "background_id": sc["background_asset_id"],
            "lighting_preset": sc["lighting_preset"],
            "start_seconds": scene_start_s,
            "end_seconds": scene_end_s,
            "actual_duration_seconds": scene_dur_s,
            "camera": sc["camera_instructions"],
            "transition": sc["scene_transition"],
            "characters": char_tracks,
            "props": sc["props"],
            "object_interactions": sc["object_interactions"],
            "environmental_effects": sc["environmental_effects"],
            "music_track": mus_id,
            "ambience_track": amb_id,
            "dialogue": dialogue_entries,
            "scene_speech_audio": str(sc_speech_mp3.relative_to(ROOT_DIR)).replace("\\", "/"),
            "scene_mixed_audio": str((scene_audio_dir / f"{sid}_mixed.mp3").relative_to(ROOT_DIR)).replace("\\", "/"),
        })

    # Append 1.5s closing moral hold & fade out
    moral_start_s = round((cursor_samples - int(1.5 * SAMPLE_RATE)) / SAMPLE_RATE, 4)
    _append_silence(0.6)
    total_actual_s = round(cursor_samples / SAMPLE_RATE, 3)

    if total_actual_s > MAX_TOTAL_SECONDS:
        raise ValueError(
            f"{language} actual story duration {total_actual_s}s exceeds strict 300.0s cap!"
        )

    subtitles.append({
        "kind": "moral_ending",
        "scene_id": "ending",
        "speaker_id": "narrator",
        "start_seconds": max(0.0, round(total_actual_s - 2.4, 3)),
        "end_seconds": total_actual_s,
        "text": f"{'Moral' if language == 'en' else 'నీతి'}: {scene_plan['moral']}",
    })

    # Write full-story dialogue MP3
    full_dlg_mp3 = story_audio_dir / f"{language}_dialogue_only.mp3"
    _pcm_to_mp3(b"".join(full_dialogue_pcm), full_dlg_mp3)

    # Mix full-story complete MP3 with crossfading music + smooth forest/garden ambience + SFX + ducking
    full_mixed_mp3 = story_audio_dir / f"{language}_complete_mixed.mp3"
    dlg_float = decode_to_float_mono(full_dlg_mp3)
    mix_stats = mix_audio_layers(
        dialogue_samples=dlg_float,
        music_segments=music_segments,
        ambience_path=AMBIENCE_DIR / "forest_garden_ambience.mp3",
        sfx_events=sfx_events,
        output_mp3=full_mixed_mp3,
        dialogue_volume=1.0,
        music_volume=0.14,
        ambience_volume=0.07,
        sfx_volume=0.22,
        duck_music_under_speech=0.34,
        duck_ambience_under_speech=0.6,
        total_duration_seconds=total_actual_s,
    )
    mixed_ffmpeg_ok = verify_mp3_with_ffmpeg(full_mixed_mp3)
    actual_mp3_len = round(float(MP3(str(full_mixed_mp3)).info.length), 3)

    master_timeline = {
        "schema_version": "4.0",
        "story_id": scene_plan["story_id"],
        "title": scene_plan["title"],
        "moral": scene_plan["moral"],
        "language": language,
        "fps": fps,
        "total_frames": round(total_actual_s * fps),
        "actual_duration_seconds": total_actual_s,
        "encoded_mp3_duration_seconds": actual_mp3_len,
        "within_300s_limit": total_actual_s <= MAX_TOTAL_SECONDS and actual_mp3_len <= MAX_TOTAL_SECONDS,
        "intro": {
            "start_seconds": intro_start_s,
            "end_seconds": intro_end_s,
            "speech_start_seconds": intro_speech_start_s,
            "speech_end_seconds": intro_speech_end_s,
            "title": scene_plan["title"],
            "audio_path": intro_rec["audio_path"],
        },
        "ending": {
            "start_seconds": moral_start_s,
            "end_seconds": total_actual_s,
            "moral": scene_plan["moral"],
        },
        "audio": {
            "dialogue_only_path": str(full_dlg_mp3.relative_to(ROOT_DIR)).replace("\\", "/"),
            "complete_mixed_path": str(full_mixed_mp3.relative_to(ROOT_DIR)).replace("\\", "/"),
            "ffmpeg_verified": mixed_ffmpeg_ok,
            "mix_stats": mix_stats,
        },
        "lip_sync_limitations": (
            "Audio-driven RMS energy amplitude shapes mouth openness across 6 SVG visemes "
            "(closed/narrow/open/wide/rounded/neutral) without phoneme-level forced alignment."
        ),
        "scenes": scene_timelines,
        "subtitles": subtitles,
        "lip_sync_frames": lip_sync_frames,
    }

    (timelines_dir / f"master_timeline_{language}.json").write_text(
        json.dumps(master_timeline, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    comp_manifest = {
        "story_id": scene_plan["story_id"],
        "language": language,
        "resolution": "1920x1080",
        "fps": fps,
        "scene_count": len(scene_timelines),
        "scenes": [
            {
                "scene_id": s["scene_id"],
                "background_id": s["background_id"],
                "lighting_preset": s["lighting_preset"],
                "characters": s["characters"],
                "props": s["props"],
                "environmental_effects": s["environmental_effects"],
                "camera": s["camera"],
                "start_seconds": s["start_seconds"],
                "end_seconds": s["end_seconds"],
            }
            for s in scene_timelines
        ],
    }
    (comp_dir / f"scene_composition_{language}.json").write_text(
        json.dumps(comp_manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (p_dir / f"manifest_{language}.json").write_text(
        json.dumps({
            "story_id": scene_plan["story_id"],
            "language": language,
            "actual_duration_seconds": total_actual_s,
            "within_300s_limit": master_timeline["within_300s_limit"],
            "timeline_path": f"output/panchatantra/the_elephant_who_forgot_his_strength/timelines/master_timeline_{language}.json",
            "composition_path": f"output/panchatantra/the_elephant_who_forgot_his_strength/composition/scene_composition_{language}.json",
            "complete_mixed_audio": master_timeline["audio"]["complete_mixed_path"],
            "dialogue_only_audio": master_timeline["audio"]["dialogue_only_path"],
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return master_timeline


def build_all_phase4_timelines_and_audio() -> dict[str, Any]:
    tl_en = build_language_master_timeline_and_audio("en")
    tl_te = build_language_master_timeline_and_audio("te")

    dur_report = {
        "story_id": "panchatantra_001_elephant_strength",
        "en_actual_seconds": tl_en["actual_duration_seconds"],
        "te_actual_seconds": tl_te["actual_duration_seconds"],
        "en_within_300s": tl_en["within_300s_limit"],
        "te_within_300s": tl_te["within_300s_limit"],
        "en_within_target_180_270": 180.0 <= tl_en["actual_duration_seconds"] <= 270.0,
        "te_within_target_180_270": 180.0 <= tl_te["actual_duration_seconds"] <= 270.0,
    }
    val_dir = PLAN_DIR / "validation"
    val_dir.mkdir(parents=True, exist_ok=True)
    (val_dir / "duration_verification.json").write_text(json.dumps(dur_report, indent=2), encoding="utf-8")
    return dur_report


if __name__ == "__main__":
    print(json.dumps(build_all_phase4_timelines_and_audio(), indent=2))
