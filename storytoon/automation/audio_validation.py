"""Audio manifest, mixed WAV, & 30 FPS master timeline continuity/lip-sync validators."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from storytoon.asset_database import ROOT
from storytoon.automation.animation_validator import validate_conversation_timeline
from storytoon.automation.speech_cache import inspect_wav_integrity


def validate_audio_manifest_and_mix(
    *,
    audio_manifest: dict[str, Any],
    mix_result: dict[str, Any] | None = None,
    expected_duration_s: float | None = None,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Validate audio manifest integrity, Google Gemini exclusivity, and 48kHz mixed WAV."""
    issues: list[str] = []
    valid_entries = 0
    for e in audio_manifest.get("entries", []):
        if e.get("provider") not in ("google_gemini_tts", "google_gemini_tts_offline_fixture"):
            issues.append(f"Forbidden audio provider on {e.get('scene_id')}.{e.get('turn_id')}: {e.get('provider')}")
        if not e.get("wav_path"):
            issues.append(f"Missing audio WAV for {e.get('scene_id')}.{e.get('turn_id')} ({e.get('status')})")
            continue
        wp = Path(e["wav_path"])
        if not wp.is_absolute():
            wp = base_root / wp
        chk = inspect_wav_integrity(wp)
        if not chk["valid"]:
            issues.append(f"Corrupted audio on {e.get('scene_id')}.{e.get('turn_id')}: {chk['reason']}")
        else:
            valid_entries += 1

    if audio_manifest.get("contains_mocked_audio") and audio_manifest.get("production_audio_ready"):
        issues.append("Mocked fixture audio must NEVER be marked production_audio_ready=True")

    mix_ok = True
    mix_dur = None
    if mix_result and mix_result.get("output_wav"):
        mp = Path(mix_result["output_wav"])
        if not mp.is_absolute():
            mp = base_root / mp
        mchk = inspect_wav_integrity(mp)
        mix_ok = mchk["valid"]
        if not mix_ok:
            issues.append(f"Mixed WAV invalid: {mchk['reason']}")
        else:
            mix_dur = mchk["duration_seconds"]
            if expected_duration_s is not None and abs(mix_dur - float(expected_duration_s)) > 0.25:
                issues.append(f"Mixed WAV duration {mix_dur}s diverges from expected {expected_duration_s}s")

    return {
        "valid": len(issues) == 0 and mix_ok,
        "valid_audio_lines": valid_entries,
        "total_audio_lines": len(audio_manifest.get("entries", [])),
        "mixed_audio_valid": mix_ok,
        "mixed_duration_seconds": mix_dur,
        "contains_mocked_audio": bool(audio_manifest.get("contains_mocked_audio", False)),
        "production_audio_ready": bool(audio_manifest.get("production_audio_ready", False)),
        "issues": issues,
    }


def validate_master_timeline_integrity(timeline: dict[str, Any]) -> dict[str, Any]:
    """Validate 30 FPS master timeline duration cap, overlap, narrator mouth lock, facing & ground."""
    issues: list[str] = []
    if int(timeline.get("fps", 0)) != 30:
        issues.append(f"Expected 30 FPS, got {timeline.get('fps')}")
    dur = float(timeline.get("total_duration_seconds", 0.0))
    if dur <= 0.0 or dur > 300.0:
        issues.append(f"Total duration {dur}s out of (0, 300.0] bounds")

    frames = timeline.get("frames", [])
    if len(frames) != int(timeline.get("total_frames", -1)):
        issues.append(f"Frame count mismatch: len(frames)={len(frames)} vs total_frames={timeline.get('total_frames')}")

    # Check non-overlapping sequential dialogue timings
    timings = sorted(timeline.get("dialogue_timings", []), key=lambda x: float(x["start_s"]))
    overlap_count = 0
    for i in range(1, len(timings)):
        if float(timings[i]["start_s"]) < float(timings[i - 1]["end_s"]) - 1e-4:
            overlap_count += 1
            issues.append(f"Dialogue overlap between {timings[i-1]['turn_id']} and {timings[i]['turn_id']}")

    convo_metrics = validate_conversation_timeline(timeline)
    if convo_metrics["narrator_mouth_open_leaks"] > 0:
        issues.append(f"Narrator mouth leak count: {convo_metrics['narrator_mouth_open_leaks']}")
    if convo_metrics["listener_mouth_open_leaks"] > 0:
        issues.append(f"Listener mouth leak count: {convo_metrics['listener_mouth_open_leaks']}")
    if convo_metrics["speaker_away_facing_frames"] > 0:
        issues.append(f"Speaker facing-away frames: {convo_metrics['speaker_away_facing_frames']}")
    if convo_metrics["max_ground_penetration_px"] > 0.25:
        issues.append(f"Ground penetration {convo_metrics['max_ground_penetration_px']}px")

    return {
        "valid": len(issues) == 0,
        "total_duration_seconds": dur,
        "total_frames": len(frames),
        "dialogue_overlap_count": overlap_count,
        "conversation_metrics": convo_metrics,
        "issues": issues,
    }
