"""Automatic frame-aligned audio lip-sync engine reusing StoryToon's RMS viseme pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from storytoon.asset_database import ROOT
from storytoon.lip_sync import analyze_audio

RMS_LIP_SYNC_LIMITATION_NOTE = (
    "RMS amplitude-envelope viseme selection drives mouth openness (closed/narrow/wide/rounded/open) "
    "accurately from acoustic speech energy, but does not perform phoneme-level formant/bilinear viseme "
    "classification (e.g., differentiating 'M/B/P' bilabial closures vs vowels independently of amplitude)."
)


def compute_dialogue_lip_sync_tracks(
    *,
    dialogue_timing: dict[str, Any],
    fps: int = 30,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Generate 30 FPS mouth visemes per spoken dialogue event (zero animal mouth motion for narration)."""
    event_lip_maps: dict[tuple[str, str], list[dict[str, Any]]] = {}

    for ev in dialogue_timing.get("events", []):
        sid = ev["scene_id"]
        tid = ev["turn_id"]
        spk = ev["speaker_id"]
        n_frames = max(1, int(ev["end_frame"]) - int(ev["start_frame"]))

        if spk == "narrator":
            # Strict rule: narration never activates animal mouth animations
            event_lip_maps[(sid, tid)] = [
                {"frame": i, "mouth_shape": "closed", "openness": 0.0} for i in range(n_frames)
            ]
            continue

        wav_p = Path(ev["wav_path"])
        if not wav_p.is_absolute():
            wav_p = base_root / wav_p
        analyzed = analyze_audio(wav_p, fps=fps, frame_count=n_frames)
        # Guarantee last tail settles cleanly at end of line
        if analyzed:
            analyzed[-1] = {**analyzed[-1], "mouth_shape": "closed", "openness": 0.0}
        event_lip_maps[(sid, tid)] = analyzed

    return {
        "fps": fps,
        "limitation_note": RMS_LIP_SYNC_LIMITATION_NOTE,
        "event_tracks": event_lip_maps,
    }
