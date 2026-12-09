"""Story-relevant music & environment audio selector + 48 kHz mono mixer with speech ducking."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from storytoon.asset_database import ROOT
from storytoon.audio_mixer import SAMPLE_RATE
from storytoon.panchatantra_audio_mixer import decode_to_float_mono, mix_audio_layers

MUSIC_DIR = ROOT / "assets" / "themes" / "panchatantra" / "music"
AMBIENCE_DIR = ROOT / "assets" / "themes" / "panchatantra" / "audio" / "ambience"


def select_scene_ambience_and_music(background_id: str, lighting_preset: str) -> tuple[Path, Path]:
    """Select context-matching local ambience & background music without inventing extraneous sounds."""
    bg = background_id.lower()
    if "bamboo" in bg:
        amb = AMBIENCE_DIR / "gentle_wind_leaves.mp3"
        mus = MUSIC_DIR / "happy_forest_morning.mp3"
    elif "waterfall" in bg or "river" in bg:
        amb = AMBIENCE_DIR / "flowing_river.mp3"
        mus = MUSIC_DIR / "curious_adventure.mp3"
    elif "sunset" in bg or lighting_preset == "sunset":
        amb = AMBIENCE_DIR / "peaceful_forest.mp3"
        mus = MUSIC_DIR / "friendship_happy_ending.mp3"
    else:
        amb = AMBIENCE_DIR / "peaceful_forest.mp3"
        mus = MUSIC_DIR / "happy_forest_morning.mp3"

    if not amb.is_file():
        amb = AMBIENCE_DIR / "peaceful_forest.mp3"
    if not mus.is_file():
        mus = MUSIC_DIR / "happy_forest_morning.mp3"
    return amb, mus


def mix_story_audio_track(
    *,
    dialogue_timing: dict[str, Any],
    output_wav: Path,
    base_root: Path = ROOT,
    music_volume: float = 0.13,
    ambience_volume: float = 0.08,
) -> dict[str, Any]:
    """Mix actual dialogue WAVs, context ambience, & ducked music into 48 kHz mono WAV."""
    total_dur = float(dialogue_timing["total_duration_seconds"])
    total_n = max(1, int(round(total_dur * SAMPLE_RATE)))
    dlg_buf = np.zeros(total_n, dtype=np.float32)

    for ev in dialogue_timing.get("events", []):
        wav_p = Path(ev["wav_path"])
        if not wav_p.is_absolute():
            wav_p = base_root / wav_p
        clip = decode_to_float_mono(wav_p)
        s_idx = max(0, int(round(float(ev["start_s"]) * SAMPLE_RATE)))
        span = min(len(clip), total_n - s_idx)
        if span > 0:
            dlg_buf[s_idx : s_idx + span] += clip[:span]

    spans = dialogue_timing.get("scene_spans", [])
    music_segments: list[dict[str, Any]] = []
    amb_chosen = AMBIENCE_DIR / "peaceful_forest.mp3"
    for idx, sp in enumerate(spans):
        amb_p, mus_p = select_scene_ambience_and_music(sp["background_id"], sp.get("lighting_preset", "morning"))
        if idx == 0:
            amb_chosen = amb_p
        music_segments.append({
            "path": str(mus_p),
            "start_seconds": float(sp["start_s"]),
            "end_seconds": float(sp["end_s"]),
        })

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    mix_res = mix_audio_layers(
        dialogue_samples=dlg_buf,
        music_segments=music_segments,
        ambience_path=amb_chosen,
        output_wav=output_wav,
        dialogue_volume=1.0,
        music_volume=music_volume,
        ambience_volume=ambience_volume,
        duck_music_under_speech=0.35,
        duck_ambience_under_speech=0.65,
        total_duration_seconds=total_dur,
    )
    return {
        **mix_res,
        "output_wav": output_wav.relative_to(base_root).as_posix() if output_wav.is_relative_to(base_root) else str(output_wav),
        "music_segments": music_segments,
        "ambience_path": amb_chosen.relative_to(base_root).as_posix() if amb_chosen.is_relative_to(base_root) else str(amb_chosen),
        "sample_rate": SAMPLE_RATE,
        "channels": 1,
    }
