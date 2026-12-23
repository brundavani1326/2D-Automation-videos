"""Actual audio-driven dialogue timing & 30 FPS scene boundary engine."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from storytoon.asset_database import ROOT
from storytoon.automation.speech_cache import inspect_wav_integrity
from storytoon.gemini_tts_provider import measure_audio_duration_ffmpeg
from storytoon.panchatantra_duration_estimator import DurationLimitExceededError

MAX_COMPLETE_DURATION_S = 300.0


def compute_actual_dialogue_timings(
    *,
    resolved_scene_plan: dict[str, Any],
    audio_manifest: dict[str, Any],
    fps: int = 30,
    turn_pause_s: float = 0.35,
    scene_pre_pause_s: float = 0.40,
    scene_post_pause_s: float = 0.55,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Compute exact dialogue timestamps and 30 FPS frame spans solely from decoded WAV files."""
    audio_by_turn: dict[tuple[str, str], dict[str, Any]] = {
        (e["scene_id"], e["turn_id"]): e for e in audio_manifest.get("entries", [])
    }

    t_cursor = 0.0
    timing_events: list[dict[str, Any]] = []
    scene_spans: list[dict[str, Any]] = []

    for sc in resolved_scene_plan.get("scenes", []):
        sid = sc["scene_id"]
        sc_start = t_cursor
        has_walk = bool(sc.get("walking_destinations"))
        walk_lead = 1.6 if has_walk else scene_pre_pause_s
        t_cursor += walk_lead

        sc_events: list[dict[str, Any]] = []
        for idx, ev in enumerate(sc.get("dialogue_events", [])):
            tid = ev["turn_id"]
            a_entry = audio_by_turn.get((sid, tid))
            if not a_entry or not a_entry.get("wav_path"):
                raise ValueError(
                    f"Cannot compute actual timing for {sid}.{tid}: audio file missing (status={a_entry.get('status') if a_entry else 'none'})."
                )
            wav_p = Path(a_entry["wav_path"])
            if not wav_p.is_absolute():
                wav_p = base_root / wav_p

            # Measure actual audio duration from disk rather than inventing numbers
            actual_dur = float(measure_audio_duration_ffmpeg(wav_p))
            chk = inspect_wav_integrity(wav_p)
            if not chk["valid"]:
                raise ValueError(f"Invalid audio for timing on {sid}.{tid}: {chk['reason']}")

            d_start = round(t_cursor, 4)
            d_end = round(d_start + actual_dur, 4)
            s_frame = int(round(d_start * fps))
            e_frame = int(round(d_end * fps))

            rec = {
                "scene_id": sid,
                "turn_id": tid,
                "speaker_id": ev["speaker_id"],
                "listeners": ev.get("listeners", []),
                "emotion": ev.get("emotion", "neutral"),
                "action": ev.get("action", "talking"),
                "semantic_action": ev.get("semantic_action", ev.get("action", "talking")),
                "executable_action": ev.get("executable_action", ev.get("action", "talking")),
                "gesture": ev.get("gesture", "default"),
                "look_target_landmark": ev.get("look_target_landmark"),
                "look_target_point": ev.get("look_target_point"),
                "target_partner_id": ev.get("target_partner_id"),
                "group_walk": bool(ev.get("group_walk", False)),
                "text": ev["text"],
                "wav_path": a_entry["wav_path"],
                "actual_duration_seconds": round(actual_dur, 3),
                "start_s": d_start,
                "end_s": d_end,
                "start_frame": s_frame,
                "end_frame": max(s_frame + 1, e_frame),
                "facing_map": ev.get("facing_map", {}),
            }
            sc_events.append(rec)
            timing_events.append(rec)
            t_cursor = d_end + (turn_pause_s if idx < len(sc["dialogue_events"]) - 1 else 0.0)

        t_cursor += scene_post_pause_s
        sc_end = round(t_cursor, 4)
        scene_spans.append({
            "scene_id": sid,
            "scene_number": sc["scene_number"],
            "scene_title": sc["scene_title"],
            "background_id": sc["selected_background"]["background_id"],
            "lighting_preset": sc["selected_background"].get("lighting_preset", "morning"),
            "start_s": round(sc_start, 4),
            "end_s": sc_end,
            "duration_seconds": round(sc_end - sc_start, 4),
            "start_frame": int(round(sc_start * fps)),
            "end_frame": int(round(sc_end * fps)),
            "walk_window_end_s": round(sc_start + walk_lead, 4) if has_walk else None,
        })

    total_dur = round(t_cursor, 4)
    if total_dur > MAX_COMPLETE_DURATION_S:
        raise DurationLimitExceededError(
            f"Actual audio timeline duration {total_dur:.2f}s exceeds hard limit {MAX_COMPLETE_DURATION_S:.1f}s "
            "(silent dialogue truncation is forbidden)."
        )

    total_frames = max(1, int(round(total_dur * fps)))
    return {
        "schema_version": "1.0",
        "story_id": resolved_scene_plan["story_id"],
        "language": resolved_scene_plan["language"],
        "fps": fps,
        "total_duration_seconds": total_dur,
        "total_frames": total_frames,
        "within_300s_limit": total_dur <= MAX_COMPLETE_DURATION_S,
        "scene_spans": scene_spans,
        "events": timing_events,
    }
