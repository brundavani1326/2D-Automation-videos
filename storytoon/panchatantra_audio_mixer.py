"""Extended vectorized audio mixing engine for Panchatantra Phase 2C/4.

Supports independent mixing levels and mute controls for dialogue, music,
ambience, and SFX, automatic speech-driven ducking, fade-in/fade-out,
crossfade transitions, looping, and zero-clipping peak protection.
"""

from __future__ import annotations

import math
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np

from storytoon.audio_mixer import FFMPEG, SAMPLE_RATE, decode_audio

ROOT_DIR = Path(__file__).resolve().parent.parent


def decode_to_float_mono(audio_path: str | Path) -> np.ndarray:
    """Decode any audio file supported by FFmpeg to float32 mono array [-1.0..1.0]."""
    raw = decode_audio(str(audio_path))
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def loop_samples_to_length(
    samples: list[float] | np.ndarray,
    target_len: int,
    crossfade_sec: float = 0.25,
) -> np.ndarray:
    """Repeat loopable audio to `target_len` samples with smooth crossfading."""
    if target_len <= 0:
        return np.zeros(0, dtype=np.float32)
    arr = np.asarray(samples, dtype=np.float32)
    n = len(arr)
    if n == 0:
        return np.zeros(target_len, dtype=np.float32)

    out = np.zeros(target_len, dtype=np.float32)
    cf_n = min(int(crossfade_sec * SAMPLE_RATE), n // 4)
    pos = 0
    while pos < target_len:
        take = min(n, target_len - pos)
        chunk = arr[:take]
        if pos > 0 and cf_n > 0:
            blend_n = min(cf_n, take)
            alpha = np.linspace(0.0, 1.0, blend_n, dtype=np.float32)
            out[pos : pos + blend_n] = out[pos : pos + blend_n] * (1.0 - alpha) + chunk[:blend_n] * alpha
            if take > blend_n:
                out[pos + blend_n : pos + take] = chunk[blend_n:take]
        else:
            out[pos : pos + take] = chunk
        step = max(1, take - cf_n if (pos + take < target_len) else take)
        pos += step
    return out


def apply_fade(
    samples: list[float] | np.ndarray,
    fade_in_sec: float = 0.0,
    fade_out_sec: float = 0.0,
) -> np.ndarray:
    """Apply smooth cosine fade-in and fade-out cleanly."""
    arr = np.asarray(samples, dtype=np.float32)
    n = len(arr)
    fi_n = min(n // 2, int(max(0.0, fade_in_sec) * SAMPLE_RATE))
    fo_n = min(n // 2, int(max(0.0, fade_out_sec) * SAMPLE_RATE))
    if fi_n > 0:
        idx = np.arange(fi_n, dtype=np.float32)
        arr[:fi_n] *= 0.5 * (1.0 - np.cos(math.pi * idx / max(1, fi_n)))
    if fo_n > 0:
        idx = np.arange(fo_n, dtype=np.float32)
        weights = 0.5 * (1.0 - np.cos(math.pi * idx / max(1, fo_n)))
        arr[n - fo_n :] *= weights[::-1]
    return arr


def concatenate_music_with_crossfade(
    segments: list[dict[str, Any]],
    total_duration_sec: float,
    *,
    crossfade_sec: float = 1.2,
) -> np.ndarray:
    """Build continuous music bed from timed track segments with smooth crossfades."""
    total_n = max(1, int(round(total_duration_sec * SAMPLE_RATE)))
    out = np.zeros(total_n, dtype=np.float32)
    if not segments:
        return out

    cache: dict[str, np.ndarray] = {}
    cf_n = int(max(0.05, crossfade_sec) * SAMPLE_RATE)

    for idx, seg in enumerate(segments):
        p_str = str(seg["path"])
        if p_str not in cache:
            cache[p_str] = decode_to_float_mono(p_str)
        raw_track = cache[p_str]

        s0 = max(0, int(float(seg.get("start_seconds", 0.0)) * SAMPLE_RATE))
        s1 = min(total_n, int(float(seg.get("end_seconds", total_duration_sec)) * SAMPLE_RATE))
        ext_end = min(total_n, s1 + (cf_n // 2 if idx < len(segments) - 1 else 0))
        ext_start = max(0, s0 - (cf_n // 2 if idx > 0 else 0))
        span = max(0, ext_end - ext_start)
        if span <= 0:
            continue

        tiled = loop_samples_to_length(raw_track, span)
        fi = cf_n if idx > 0 else int(0.45 * SAMPLE_RATE)
        fo = cf_n if idx < len(segments) - 1 else int(0.85 * SAMPLE_RATE)
        apply_fade(tiled, fade_in_sec=fi / SAMPLE_RATE, fade_out_sec=fo / SAMPLE_RATE)
        out[ext_start:ext_end] += tiled
    return out


def compute_speech_ducking_envelope(
    dialogue: list[float] | np.ndarray,
    *,
    duck_gain: float = 0.36,
    threshold: float = 0.015,
    attack_coef: float = 0.004,
    release_coef: float = 0.00045,
) -> np.ndarray:
    """Compute smooth dialogue-driven gain envelope [duck_gain..1.0] via 10ms block stepping."""
    arr = np.asarray(dialogue, dtype=np.float32)
    n = len(arr)
    if n == 0:
        return np.zeros(0, dtype=np.float32)

    hop = 480  # 10ms chunks at 48kHz
    n_blocks = max(1, (n + hop - 1) // hop)
    padded_len = n_blocks * hop
    padded = np.zeros(padded_len, dtype=np.float32)
    padded[:n] = np.abs(arr)
    block_levels = padded.reshape(n_blocks, hop).mean(axis=1)

    block_gains = np.ones(n_blocks, dtype=np.float32)
    # Scale per-sample smoothing coeffs cleanly to 10ms hop (1 - (1-c)^hop)
    atk_blk = 1.0 - (1.0 - attack_coef) ** hop
    rel_blk = 1.0 - (1.0 - release_coef) ** hop
    level = 0.0
    gain = 1.0
    for b_idx in range(n_blocks):
        level = level * 0.72 + float(block_levels[b_idx]) * 0.28
        target = duck_gain if level > threshold else 1.0
        coef = atk_blk if target < gain else rel_blk
        gain += (target - gain) * coef
        block_gains[b_idx] = gain

    x_blk = np.arange(n_blocks, dtype=np.float32) * hop + hop * 0.5
    x_smp = np.arange(n, dtype=np.float32)
    return np.interp(x_smp, x_blk, block_gains).astype(np.float32)


def mix_audio_layers(
    *,
    dialogue_path: str | Path | None = None,
    dialogue_samples: list[float] | np.ndarray | None = None,
    music_segments: list[dict[str, Any]] | None = None,
    ambience_path: str | Path | None = None,
    sfx_events: list[dict[str, Any]] | None = None,
    output_mp3: str | Path | None = None,
    output_wav: str | Path | None = None,
    dialogue_volume: float = 1.0,
    music_volume: float = 0.14,
    ambience_volume: float = 0.08,
    sfx_volume: float = 0.22,
    mute_dialogue: bool = False,
    mute_music: bool = False,
    mute_ambience: bool = False,
    mute_sfx: bool = False,
    duck_music_under_speech: float = 0.38,
    duck_ambience_under_speech: float = 0.65,
    total_duration_seconds: float | None = None,
) -> dict[str, Any]:
    """Mix dialogue + music + ambience + scheduled SFX with ducking & zero clipping."""
    if dialogue_samples is not None:
        dlg_raw = np.asarray(dialogue_samples, dtype=np.float32)
    elif dialogue_path is not None:
        dlg_raw = decode_to_float_mono(dialogue_path)
    else:
        dlg_raw = np.zeros(0, dtype=np.float32)

    dur_sec = total_duration_seconds or (len(dlg_raw) / SAMPLE_RATE if len(dlg_raw) > 0 else 8.0)
    total_n = max(1, int(round(dur_sec * SAMPLE_RATE)))

    dlg = np.zeros(total_n, dtype=np.float32)
    copy_n = min(len(dlg_raw), total_n)
    if copy_n > 0:
        dlg[:copy_n] = dlg_raw[:copy_n]

    active_dlg = np.zeros(total_n, dtype=np.float32) if mute_dialogue else (dlg * float(dialogue_volume))
    music_duck = compute_speech_ducking_envelope(active_dlg, duck_gain=duck_music_under_speech)
    amb_duck = compute_speech_ducking_envelope(active_dlg, duck_gain=duck_ambience_under_speech)

    if music_segments and not mute_music and music_volume > 0.0:
        music_buf = concatenate_music_with_crossfade(music_segments, total_n / SAMPLE_RATE)
    else:
        music_buf = np.zeros(total_n, dtype=np.float32)

    if ambience_path and not mute_ambience and ambience_volume > 0.0:
        raw_amb = decode_to_float_mono(ambience_path)
        amb_buf = loop_samples_to_length(raw_amb, total_n)
        apply_fade(amb_buf, fade_in_sec=0.4, fade_out_sec=0.7)
    else:
        amb_buf = np.zeros(total_n, dtype=np.float32)

    sfx_buf = np.zeros(total_n, dtype=np.float32)
    if sfx_events and not mute_sfx and sfx_volume > 0.0:
        sfx_cache: dict[str, np.ndarray] = {}
        for ev in sfx_events:
            p_str = str(ev["path"])
            if p_str not in sfx_cache:
                sfx_cache[p_str] = decode_to_float_mono(p_str)
            clip = sfx_cache[p_str]
            ev_gain = float(ev.get("gain", 1.0)) * float(sfx_volume)
            start_i = max(0, int(float(ev.get("time_seconds", 0.0)) * SAMPLE_RATE))
            span = min(len(clip), total_n - start_i)
            if span > 0:
                sfx_buf[start_i : start_i + span] += clip[:span] * ev_gain

    mixed = (
        active_dlg
        + music_buf * float(music_volume) * music_duck
        + amb_buf * float(ambience_volume) * amb_duck
        + sfx_buf
    )
    raw_clipped = int(np.sum(np.abs(mixed) > 0.96))

    raw_peak = float(np.max(np.abs(mixed))) if total_n > 0 else 0.0
    limiter_scale = min(1.0, 0.94 / raw_peak) if raw_peak > 0.94 else 1.0
    scaled = np.clip(np.rint(mixed * limiter_scale * 32767.0), -32767, 32767).astype(np.int16)

    final_peak = float(np.max(np.abs(scaled))) / 32767.0 if total_n > 0 else 0.0
    final_rms = float(np.sqrt(np.mean((scaled.astype(np.float64) / 32767.0) ** 2)))
    peak_dbfs = round(20.0 * math.log10(max(final_peak, 1e-6)), 2)

    pcm_bytes = scaled.tobytes()
    if output_wav is not None:
        wav_path = Path(output_wav)
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm_bytes)

    if output_mp3 is not None:
        mp3_path = Path(output_mp3)
        mp3_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_wav = Path(tmp.name)
        try:
            with wave.open(str(tmp_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(SAMPLE_RATE)
                wf.writeframes(pcm_bytes)
            res = subprocess.run(
                [FFMPEG, "-y", "-v", "error", "-i", str(tmp_wav), "-codec:a", "libmp3lame", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "1", str(mp3_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                raise RuntimeError(f"FFmpeg encode failed for {mp3_path}: {res.stderr}")
        finally:
            tmp_wav.unlink(missing_ok=True)

    return {
        "duration_seconds": round(total_n / SAMPLE_RATE, 3),
        "sample_rate": SAMPLE_RATE,
        "peak_linear": round(final_peak, 4),
        "peak_dbfs": peak_dbfs,
        "rms_linear": round(final_rms, 4),
        "limiter_scale_applied": round(limiter_scale, 4),
        "raw_samples_above_threshold": raw_clipped,
        "final_clipped_samples": int(np.sum(np.abs(scaled) >= 32767)),
    }
