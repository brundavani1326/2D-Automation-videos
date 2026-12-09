"""Original procedural music, sound effects, and environmental ambience for Panchatantra Phase 2C.

All waveforms are synthesized cleanly in Python at 48,000 Hz 16-bit mono PCM
and encoded to web-compatible MP3 + checked with FFmpeg via `imageio_ffmpeg`.
"""

from __future__ import annotations

import array
import json
import math
import random
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Callable

import imageio_ffmpeg

ROOT_DIR = Path(__file__).resolve().parent.parent
MUSIC_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "music"
SFX_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "sound_effects"
AMBIENCE_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "audio" / "ambience"

SAMPLE_RATE = 48000
TAU = math.tau
FFMPEG_EXE = imageio_ffmpeg.get_ffmpeg_exe()
THEME_ID = "panchatantra_enchanted_forest_v1"

# Standard equal-temperament frequencies helper
_NOTE_INDEX = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
    "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11,
}


def note_freq(name: str) -> float:
    pitch = name[:-1]
    octave = int(name[-1])
    midi = (octave + 1) * 12 + _NOTE_INDEX[pitch]
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def _soft_pluck(dt: float, dur: float, freq: float, harmonic: float = 0.25) -> float:
    if dt < 0.0 or dt >= dur:
        return 0.0
    attack = min(1.0, dt / 0.015)
    decay = math.exp(-dt * (3.2 / max(0.12, dur)))
    fade_end = min(1.0, max(0.0, (dur - dt) / 0.02))
    env = attack * decay * fade_end
    sig = math.sin(TAU * freq * dt) + harmonic * math.sin(TAU * freq * 2.0 * dt) * math.exp(-dt * 6.0)
    return sig * env


def _soft_flute(dt: float, dur: float, freq: float) -> float:
    if dt < 0.0 or dt >= dur:
        return 0.0
    attack = min(1.0, dt / 0.09)
    release = min(1.0, max(0.0, (dur - dt) / 0.14))
    vib = math.sin(TAU * 4.5 * dt) * 0.004
    env = attack * release
    sig = 0.85 * math.sin(TAU * freq * (1.0 + vib) * dt) + 0.18 * math.sin(TAU * freq * 2.0 * dt)
    return sig * env


def _soft_pad(t: float, freqs: list[float]) -> float:
    if not freqs:
        return 0.0
    val = sum(math.sin(TAU * f * t) for f in freqs)
    return val / max(1, len(freqs))


def _encode_samples_to_mp3(
    samples: list[float],
    out_mp3: Path,
    *,
    loop_crossfade: bool = False,
    target_peak: float = 0.82,
) -> dict[str, Any]:
    """Normalize safely without clipping, write temp WAV, encode MP3 via FFmpeg."""
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    n = len(samples)
    if n == 0:
        raise ValueError("Cannot encode empty audio sample buffer")

    # Apply subtle loop crossfade on boundary if track is loopable
    if loop_crossfade and n > SAMPLE_RATE:
        fade_n = int(SAMPLE_RATE * 0.35)
        for i in range(fade_n):
            alpha = i / fade_n
            # Blend end gently toward zero and start gently from zero so any seam is clean
            samples[i] *= alpha
            samples[n - 1 - i] *= alpha
    else:
        edge_n = min(int(SAMPLE_RATE * 0.02), n // 6)
        for i in range(edge_n):
            alpha = i / max(1, edge_n)
            samples[i] *= alpha
            samples[n - 1 - i] *= alpha

    peak = max((abs(x) for x in samples), default=1e-6)
    scale = (target_peak * 32767.0) / max(peak, 1e-6)
    pcm = array.array("h", (max(-32767, min(32767, int(round(x * scale)))) for x in samples))

    raw_rms = math.sqrt(sum(s * s for s in pcm) / max(1, len(pcm))) / 32767.0
    final_peak = max((abs(s) for s in pcm), default=0) / 32767.0

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_wav = Path(tmp.name)
    try:
        with wave.open(str(tmp_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm.tobytes())

        cmd = [
            FFMPEG_EXE,
            "-y",
            "-v",
            "error",
            "-i",
            str(tmp_wav),
            "-codec:a",
            "libmp3lame",
            "-b:a",
            "192k",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "1",
            str(out_mp3),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg MP3 encode failed for {out_mp3}: {res.stderr}")
    finally:
        tmp_wav.unlink(missing_ok=True)

    return {
        "duration_seconds": round(n / SAMPLE_RATE, 3),
        "sample_rate": SAMPLE_RATE,
        "peak_linear": round(final_peak, 4),
        "rms_linear": round(raw_rms, 4),
        "file_size_bytes": out_mp3.stat().st_size,
    }


def _synthesize_music_track(
    duration_seconds: float,
    chord_progression: list[list[str]],
    melody_notes: list[str],
    tempo_step: float,
    *,
    lead_style: str = "kalimba",
    bass_gain: float = 0.28,
    pad_gain: float = 0.24,
) -> list[float]:
    n = int(round(duration_seconds * SAMPLE_RATE))
    chord_freqs = [[note_freq(nt) for nt in ch] for ch in chord_progression]
    mel_freqs = [note_freq(nt) if nt != "-" else 0.0 for nt in melody_notes]
    chord_dur = duration_seconds / max(1, len(chord_freqs))
    samples = [0.0] * n

    for i in range(n):
        t = i / SAMPLE_RATE
        c_idx = int(t / chord_dur) % len(chord_freqs)
        chord = chord_freqs[c_idx]
        c_local_t = t - c_idx * chord_dur
        c_env = math.sin(min(1.0, c_local_t / 0.35) * math.pi * 0.5) * min(
            1.0, max(0.0, (chord_dur - c_local_t) / 0.35)
        )

        # Warm bass root + soft pad
        bass = math.sin(TAU * (chord[0] * 0.5) * t) * bass_gain * (0.45 + 0.55 * c_env)
        pad = _soft_pad(t, chord) * pad_gain * c_env

        # Melody plucks / flute notes
        step_idx = int(t / tempo_step)
        step_dt = t - step_idx * tempo_step
        m_freq = mel_freqs[step_idx % len(mel_freqs)]
        lead = 0.0
        if m_freq > 0.0:
            if lead_style == "flute":
                lead = _soft_flute(step_dt, tempo_step * 0.94, m_freq) * 0.48
            elif lead_style == "celesta":
                lead = _soft_pluck(step_dt, tempo_step * 0.9, m_freq, harmonic=0.4) * 0.52
            else:
                lead = _soft_pluck(step_dt, tempo_step * 0.9, m_freq, harmonic=0.22) * 0.52

        # Soft chord arpeggio harp
        arp_step = tempo_step * 0.5
        a_idx = int(t / arp_step)
        a_dt = t - a_idx * arp_step
        arp_f = chord[a_idx % len(chord)]
        arp = _soft_pluck(a_dt, arp_step * 0.88, arp_f, harmonic=0.14) * 0.19

        samples[i] = bass + pad + lead + arp
    return samples


def _synth_elephant_footsteps() -> list[float]:
    dur = 1.6
    n = int(dur * SAMPLE_RATE)
    out = [0.0] * n
    rng = random.Random(201)
    for hit_t in (0.12, 0.66, 1.18):
        start = int(hit_t * SAMPLE_RATE)
        span = int(0.36 * SAMPLE_RATE)
        for k in range(min(span, n - start)):
            dt = k / SAMPLE_RATE
            freq = 62.0 * math.exp(-dt * 5.0) + 34.0
            env = min(1.0, dt / 0.012) * math.exp(-dt * 9.5)
            thud = math.sin(TAU * freq * dt) * 0.85
            brush = (rng.random() * 2.0 - 1.0) * 0.14 * math.exp(-dt * 18.0)
            out[start + k] += (thud + brush) * env
    return out


def _synth_squirrel_footsteps() -> list[float]:
    dur = 1.15
    n = int(dur * SAMPLE_RATE)
    out = [0.0] * n
    rng = random.Random(202)
    for idx in range(7):
        hit_t = 0.08 + idx * 0.14
        start = int(hit_t * SAMPLE_RATE)
        span = int(0.09 * SAMPLE_RATE)
        base_f = 260.0 + (idx % 3) * 45.0
        for k in range(min(span, n - start)):
            dt = k / SAMPLE_RATE
            env = min(1.0, dt / 0.004) * math.exp(-dt * 38.0)
            tap = math.sin(TAU * (base_f * math.exp(-dt * 12.0)) * dt) * 0.65
            crisp = (rng.random() * 2.0 - 1.0) * 0.25 * math.exp(-dt * 45.0)
            out[start + k] += (tap + crisp) * env
    return out


def _synth_squirrel_jumping() -> list[float]:
    dur = 0.9
    n = int(dur * SAMPLE_RATE)
    out = [0.0] * n
    phase = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        if t < 0.45:
            p = t / 0.45
            freq = 250.0 + 440.0 * (p ** 1.3)
            env = math.sin(p * math.pi)
            phase += TAU * freq / SAMPLE_RATE
            out[i] += math.sin(phase) * 0.55 * env
        elif 0.54 <= t <= 0.72:
            dt = t - 0.54
            env = min(1.0, dt / 0.005) * math.exp(-dt * 24.0)
            out[i] += math.sin(TAU * (185.0 * math.exp(-dt * 8.0)) * dt) * 0.6 * env
    return out


def _synth_soft_object_drop() -> list[float]:
    dur = 0.85
    n = int(dur * SAMPLE_RATE)
    out = [0.0] * n
    for hit_t, gain, f0 in ((0.08, 0.85, 165.0), (0.34, 0.35, 195.0)):
        start = int(hit_t * SAMPLE_RATE)
        span = int(0.24 * SAMPLE_RATE)
        for k in range(min(span, n - start)):
            dt = k / SAMPLE_RATE
            env = min(1.0, dt / 0.006) * math.exp(-dt * 15.0)
            freq = f0 * math.exp(-dt * 7.0) + 55.0
            out[start + k] += (math.sin(TAU * freq * dt) + 0.3 * math.sin(TAU * freq * 2.1 * dt)) * env * gain
    return out


def _synth_branch_movement() -> list[float]:
    dur = 1.3
    n = int(dur * SAMPLE_RATE)
    out = [0.0] * n
    rng = random.Random(205)
    lp1 = 0.0
    lp2 = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        creak_env = math.exp(-((t - 0.35) ** 2) / 0.03) + 0.7 * math.exp(-((t - 0.85) ** 2) / 0.035)
        creak = math.sin(TAU * (135.0 + 30.0 * math.sin(TAU * 7.0 * t)) * t) * 0.32 * creak_env
        white = rng.random() * 2.0 - 1.0
        lp1 += (white - lp1) * 0.16
        lp2 += (lp1 - lp2) * 0.16
        band = lp1 - lp2
        rustle_env = math.sin(min(1.0, t / dur) * math.pi)
        out[i] = creak + band * 0.9 * rustle_env
    return out


def _synth_leaf_rustling() -> list[float]:
    dur = 1.5
    n = int(dur * SAMPLE_RATE)
    out = [0.0] * n
    rng = random.Random(206)
    lp1 = 0.0
    lp2 = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        white = rng.random() * 2.0 - 1.0
        lp1 += (white - lp1) * 0.24
        lp2 += (lp1 - lp2) * 0.08
        shimmer = lp1 - lp2
        wave_env = math.sin(min(1.0, t / dur) * math.pi) * (0.55 + 0.45 * math.sin(TAU * 3.2 * t))
        out[i] = shimmer * 1.15 * max(0.0, wave_env)
    return out


def _synth_water_splash() -> list[float]:
    dur = 1.25
    n = int(dur * SAMPLE_RATE)
    out = [0.0] * n
    rng = random.Random(207)
    lp = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        splash_env = math.exp(-((t - 0.14) ** 2) / 0.012) + 0.55 * math.exp(-((t - 0.38) ** 2) / 0.02)
        white = rng.random() * 2.0 - 1.0
        lp += (white - lp) * 0.22
        out[i] += lp * splash_env * 0.8
    for plink_t, freq in ((0.22, 680.0), (0.34, 890.0), (0.48, 1080.0), (0.65, 960.0), (0.82, 1220.0)):
        start = int(plink_t * SAMPLE_RATE)
        span = int(0.14 * SAMPLE_RATE)
        for k in range(min(span, n - start)):
            dt = k / SAMPLE_RATE
            f_up = freq * (1.0 + 0.45 * min(1.0, dt / 0.05))
            env = min(1.0, dt / 0.004) * math.exp(-dt * 26.0)
            out[start + k] += math.sin(TAU * f_up * dt) * env * 0.42
    return out


def _synth_water_pouring() -> list[float]:
    dur = 2.2
    n = int(dur * SAMPLE_RATE)
    out = [0.0] * n
    rng = random.Random(208)
    lp1 = 0.0
    lp2 = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        bed_env = math.sin(min(1.0, t / 0.25) * math.pi * 0.5) * min(1.0, max(0.0, (dur - t) / 0.35))
        white = rng.random() * 2.0 - 1.0
        lp1 += (white - lp1) * 0.18
        lp2 += (lp1 - lp2) * 0.05
        out[i] += (lp1 - lp2) * 0.9 * bed_env
    # Gentle water droplets over the stream
    for idx in range(14):
        plink_t = 0.14 + idx * 0.135
        freq = 540.0 + (idx * 173 % 580)
        start = int(plink_t * SAMPLE_RATE)
        span = int(0.11 * SAMPLE_RATE)
        for k in range(min(span, n - start)):
            dt = k / SAMPLE_RATE
            env = min(1.0, dt / 0.004) * math.exp(-dt * 30.0)
            out[start + k] += math.sin(TAU * freq * (1.0 + dt * 4.5) * dt) * env * 0.28
    return out


def _synth_chime_arpeggio(notes: list[str], dur: float, step: float, harmonic: float = 0.32) -> list[float]:
    n = int(dur * SAMPLE_RATE)
    out = [0.0] * n
    freqs = [note_freq(nt) for nt in notes]
    for idx, f in enumerate(freqs):
        start = int(idx * step * SAMPLE_RATE)
        rem = n - start
        note_dur = max(0.25, rem / SAMPLE_RATE)
        for k in range(rem):
            dt = k / SAMPLE_RATE
            out[start + k] += _soft_pluck(dt, note_dur, f, harmonic=harmonic) * 0.5
    return out


def _synth_gentle_surprise() -> list[float]:
    return _synth_chime_arpeggio(["C5", "G5", "C6"], dur=0.9, step=0.11, harmonic=0.28)


def _synth_ambience(kind: str, dur: float = 16.0) -> list[float]:
    n = int(dur * SAMPLE_RATE)
    out = [0.0] * n
    rng = random.Random({"peaceful_forest": 301, "flowing_river": 302, "gentle_wind_leaves": 303, "forest_garden_ambience": 304}[kind])
    lp = 0.0
    lp2 = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        white = rng.random() * 2.0 - 1.0
        lp += (white - lp) * (0.14 if kind == "flowing_river" else 0.05)
        lp2 += (lp - lp2) * 0.02
        sway = 0.65 + 0.35 * math.sin(TAU * (t / 5.5))
        if kind == "flowing_river":
            out[i] += (lp * 0.65 + (lp - lp2) * 0.35) * sway * 0.55
        elif kind == "gentle_wind_leaves":
            out[i] += (lp * 0.45 + (lp - lp2) * 0.5) * sway * 0.52
        else:
            out[i] += lp2 * sway * 0.55 + (lp - lp2) * sway * 0.16

    # Gentle woodland bird chirps for forest & garden ambiences
    if kind in ("peaceful_forest", "forest_garden_ambience"):
        chirp_times = [1.4, 3.8, 6.2, 8.9, 11.4, 13.9] if kind == "forest_garden_ambience" else [1.8, 5.2, 9.6, 13.1]
        for idx, ct in enumerate(chirp_times):
            base_f = 2250.0 + (idx % 3) * 320.0
            for sub in (0.0, 0.16):
                start = int((ct + sub) * SAMPLE_RATE)
                span = int(0.11 * SAMPLE_RATE)
                for k in range(min(span, n - start)):
                    dt = k / SAMPLE_RATE
                    env = math.sin(min(1.0, dt / 0.11) * math.pi)
                    f_chirp = base_f + math.sin(dt * 42.0) * 360.0 + dt * 1800.0
                    out[start + k] += math.sin(TAU * f_chirp * dt) * env * 0.18
    elif kind == "flowing_river":
        for idx in range(18):
            pt = 0.7 + idx * 0.82
            freq = 640.0 + (idx * 137 % 480)
            start = int(pt * SAMPLE_RATE)
            span = int(0.09 * SAMPLE_RATE)
            for k in range(min(span, n - start)):
                dt = k / SAMPLE_RATE
                env = min(1.0, dt / 0.004) * math.exp(-dt * 32.0)
                out[start + k] += math.sin(TAU * freq * (1.0 + dt * 3.5) * dt) * env * 0.14
    return out


MUSIC_SPECS: list[dict[str, Any]] = [
    {
        "track_id": "happy_forest_morning",
        "display_name": "Happy Forest Morning",
        "mood": "happy",
        "duration_seconds": 32.0,
        "loopable": True,
        "mood_tags": ["happy", "morning", "forest", "peaceful", "intro"],
        "tags": ["happy", "forest", "morning", "panchatantra"],
        "synth_args": {
            "chord_progression": [["C4", "E4", "G4"], ["F4", "A4", "C5"], ["G4", "B4", "D5"], ["C4", "E4", "G4"]],
            "melody_notes": ["E5", "G5", "A5", "G5", "E5", "D5", "C5", "E5", "G5", "C6", "A5", "G5", "E5", "D5", "C5", "-"],
            "tempo_step": 0.5,
            "lead_style": "kalimba",
        },
    },
    {
        "track_id": "curious_adventure",
        "display_name": "Curious Forest Adventure",
        "mood": "curious",
        "duration_seconds": 32.0,
        "loopable": True,
        "mood_tags": ["curious", "exploration", "playful", "journey"],
        "tags": ["curious", "adventure", "playful", "panchatantra"],
        "synth_args": {
            "chord_progression": [["D4", "F4", "A4"], ["G4", "B4", "D5"], ["C4", "E4", "G4"], ["A3", "E4", "A4"]],
            "melody_notes": ["D5", "F5", "A5", "-", "G5", "E5", "F5", "D5", "C5", "E5", "G5", "A5", "F5", "E5", "D5", "-"],
            "tempo_step": 0.4,
            "lead_style": "kalimba",
        },
    },
    {
        "track_id": "gentle_sadness",
        "display_name": "Gentle Sadness",
        "mood": "sad",
        "duration_seconds": 32.0,
        "loopable": True,
        "mood_tags": ["sad", "empathy", "gentle", "emotional"],
        "tags": ["sad", "gentle", "emotional", "panchatantra"],
        "synth_args": {
            "chord_progression": [["A3", "C4", "E4"], ["F3", "A3", "C4"], ["C4", "E4", "G4"], ["G3", "B3", "D4"]],
            "melody_notes": ["E5", "D5", "C5", "-", "A4", "C5", "B4", "-", "G4", "A4", "C5", "E5", "D5", "B4", "A4", "-"],
            "tempo_step": 0.8,
            "lead_style": "flute",
        },
    },
    {
        "track_id": "light_suspense",
        "display_name": "Light Woodland Suspense",
        "mood": "suspense",
        "duration_seconds": 32.0,
        "loopable": True,
        "mood_tags": ["suspense", "mystery", "careful", "problem"],
        "tags": ["suspense", "light", "mystery", "panchatantra"],
        "synth_args": {
            "chord_progression": [["E4", "G4", "B4"], ["C4", "E4", "G4"], ["A3", "C4", "E4"], ["B3", "E4", "G4"]],
            "melody_notes": ["B4", "-", "E5", "G5", "F#5", "-", "E5", "B4", "C5", "-", "A4", "C5", "B4", "-", "E4", "-"],
            "tempo_step": 0.4,
            "lead_style": "celesta",
        },
    },
    {
        "track_id": "friendship_happy_ending",
        "display_name": "Friendship Happy Ending",
        "mood": "uplifting",
        "duration_seconds": 32.0,
        "loopable": True,
        "mood_tags": ["friendship", "celebration", "restored", "happy_ending"],
        "tags": ["friendship", "happy", "ending", "moral", "panchatantra"],
        "synth_args": {
            "chord_progression": [["G4", "B4", "D5"], ["C4", "E4", "G4"], ["D4", "F#4", "A4"], ["G4", "B4", "D5"]],
            "melody_notes": ["G5", "A5", "B5", "D6", "B5", "A5", "G5", "D5", "E5", "G5", "A5", "C6", "B5", "A5", "G5", "-"],
            "tempo_step": 0.5,
            "lead_style": "celesta",
        },
    },
]

SFX_SPECS: list[dict[str, Any]] = [
    {"sfx_id": "elephant_footsteps", "display_name": "Elephant Footsteps", "category": "movement", "synth": _synth_elephant_footsteps, "tags": ["gajju", "footsteps", "walk"]},
    {"sfx_id": "squirrel_footsteps", "display_name": "Squirrel Footsteps", "category": "movement", "synth": _synth_squirrel_footsteps, "tags": ["chikki", "footsteps", "scamper"]},
    {"sfx_id": "squirrel_jumping", "display_name": "Squirrel Jumping", "category": "movement", "synth": _synth_squirrel_jumping, "tags": ["chikki", "jump", "hop"]},
    {"sfx_id": "soft_object_drop", "display_name": "Soft Object Drop", "category": "prop", "synth": _synth_soft_object_drop, "tags": ["drop", "place", "prop"]},
    {"sfx_id": "branch_movement", "display_name": "Branch Movement", "category": "prop", "synth": _synth_branch_movement, "tags": ["branch", "wood", "push"]},
    {"sfx_id": "leaf_rustling", "display_name": "Leaf Rustling", "category": "nature", "synth": _synth_leaf_rustling, "tags": ["leaf", "breeze", "forest"]},
    {"sfx_id": "water_splash", "display_name": "Water Splash", "category": "water", "synth": _synth_water_splash, "tags": ["water", "splash", "river"]},
    {"sfx_id": "water_pouring", "display_name": "Water Pouring", "category": "water", "synth": _synth_water_pouring, "tags": ["water", "pouring", "watering_pot"]},
    {
        "sfx_id": "flower_restoration_chime",
        "display_name": "Flower Restoration Chime",
        "category": "magic",
        "synth": lambda: _synth_chime_arpeggio(["C5", "E5", "G5", "B5", "C6", "E6"], dur=2.0, step=0.14),
        "tags": ["restore", "flowers", "sparkle", "magic"],
    },
    {
        "sfx_id": "magical_discovery_chime",
        "display_name": "Magical Discovery Chime",
        "category": "magic",
        "synth": lambda: _synth_chime_arpeggio(["G5", "B5", "D6", "G6"], dur=1.8, step=0.13),
        "tags": ["magic", "golden_seed", "discovery", "reveal"],
    },
    {"sfx_id": "gentle_surprise_effect", "display_name": "Gentle Surprise Effect", "category": "emotion", "synth": _synth_gentle_surprise, "tags": ["surprise", "pop", "curious"]},
    {
        "sfx_id": "happy_achievement_effect",
        "display_name": "Happy Achievement Effect",
        "category": "emotion",
        "synth": lambda: _synth_chime_arpeggio(["C5", "E5", "G5", "C6"], dur=1.9, step=0.15, harmonic=0.35),
        "tags": ["happy", "achievement", "friendship", "moral"],
    },
]

AMBIENCE_SPECS: list[dict[str, Any]] = [
    {"ambience_id": "peaceful_forest", "display_name": "Peaceful Forest Ambience", "duration_seconds": 16.0, "tags": ["forest", "clearing", "peaceful", "birds"]},
    {"ambience_id": "flowing_river", "display_name": "Flowing River Ambience", "duration_seconds": 16.0, "tags": ["river", "riverbank", "water", "calm"]},
    {"ambience_id": "gentle_wind_leaves", "display_name": "Gentle Wind and Leaves", "duration_seconds": 16.0, "tags": ["pathway", "wind", "leaves", "forest"]},
    {"ambience_id": "forest_garden_ambience", "display_name": "Forest Garden Ambience", "duration_seconds": 16.0, "tags": ["garden", "flowers", "birds", "sunshine"]},
]


def verify_mp3_with_ffmpeg(mp3_path: Path) -> bool:
    """Verify MP3 decodes cleanly through FFmpeg with zero stream errors."""
    if not mp3_path.exists() or mp3_path.stat().st_size == 0:
        return False
    cmd = [FFMPEG_EXE, "-v", "error", "-i", str(mp3_path), "-f", "null", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return res.returncode == 0 and not res.stderr.strip()


def generate_all_audio_assets() -> dict[str, list[dict[str, Any]]]:
    """Generate all 5 music tracks, 12 SFX, and 4 ambience MP3s + JSON metadata."""
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    AMBIENCE_DIR.mkdir(parents=True, exist_ok=True)

    music_out: list[dict[str, Any]] = []
    for spec in MUSIC_SPECS:
        tid = spec["track_id"]
        mp3_path = MUSIC_DIR / f"{tid}.mp3"
        samples = _synthesize_music_track(spec["duration_seconds"], **spec["synth_args"])
        stats = _encode_samples_to_mp3(samples, mp3_path, loop_crossfade=True, target_peak=0.72)
        ok = verify_mp3_with_ffmpeg(mp3_path)
        meta = {
            "track_id": tid,
            "theme_id": THEME_ID,
            "display_name": spec["display_name"],
            "mood": spec["mood"],
            "mood_tags": spec["mood_tags"],
            "tags": spec["tags"],
            "loopable": True,
            "generation_method": "procedural_multi_voice_synthesis_48khz",
            "asset_path": str(mp3_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            "ffmpeg_verified": ok,
            **stats,
            "source_attribution": "StoryToon Phase 2C Procedural Audio Synthesis",
            "licensing_info": "Project Original Procedural Audio - Internal StoryToon License",
            "approval_status": "pending_review",
        }
        (MUSIC_DIR / f"{tid}.metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        music_out.append(meta)

    sfx_out: list[dict[str, Any]] = []
    for spec in SFX_SPECS:
        sid = spec["sfx_id"]
        mp3_path = SFX_DIR / f"{sid}.mp3"
        samples = spec["synth"]()
        stats = _encode_samples_to_mp3(samples, mp3_path, loop_crossfade=False, target_peak=0.80)
        ok = verify_mp3_with_ffmpeg(mp3_path)
        meta = {
            "sfx_id": sid,
            "theme_id": THEME_ID,
            "display_name": spec["display_name"],
            "category": spec["category"],
            "tags": spec["tags"],
            "generation_method": "procedural_sound_synthesis_48khz",
            "asset_path": str(mp3_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            "ffmpeg_verified": ok,
            **stats,
            "source_attribution": "StoryToon Phase 2C Procedural Sound Effect",
            "licensing_info": "Project Original Procedural Audio - Internal StoryToon License",
            "approval_status": "pending_review",
        }
        (SFX_DIR / f"{sid}.metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        sfx_out.append(meta)

    ambience_out: list[dict[str, Any]] = []
    for spec in AMBIENCE_SPECS:
        aid = spec["ambience_id"]
        mp3_path = AMBIENCE_DIR / f"{aid}.mp3"
        samples = _synth_ambience(aid, dur=spec["duration_seconds"])
        stats = _encode_samples_to_mp3(samples, mp3_path, loop_crossfade=True, target_peak=0.58)
        ok = verify_mp3_with_ffmpeg(mp3_path)
        meta = {
            "ambience_id": aid,
            "theme_id": THEME_ID,
            "display_name": spec["display_name"],
            "category": "ambience",
            "loopable": True,
            "tags": spec["tags"],
            "generation_method": "procedural_environmental_ambience_48khz",
            "asset_path": str(mp3_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            "ffmpeg_verified": ok,
            **stats,
            "source_attribution": "StoryToon Phase 2C Procedural Environmental Audio",
            "licensing_info": "Project Original Procedural Audio - Internal StoryToon License",
            "approval_status": "pending_review",
        }
        (AMBIENCE_DIR / f"{aid}.metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        ambience_out.append(meta)

    return {"music": music_out, "sound_effects": sfx_out, "ambience": ambience_out}


if __name__ == "__main__":
    summary = generate_all_audio_assets()
    print(
        f"Generated {len(summary['music'])} music tracks, "
        f"{len(summary['sound_effects'])} SFX, and {len(summary['ambience'])} ambience tracks."
    )
