"""Speech cache, SHA-256 integrity checks, corruption detection, and verified Gemini archive matcher."""

from __future__ import annotations

import hashlib
import json
import wave
from pathlib import Path
from typing import Any

import numpy as np

from storytoon.asset_database import ROOT
from storytoon.gemini_tts_provider import (
    SPEECH_METADATA_CAPABLE_MODELS,
    compute_tts_cache_key,
    sanitize_spoken_text,
)
from storytoon.panchatantra_audio_library import verify_mp3_with_ffmpeg

AUTOMATION_AUDIO_CACHE_DIR = ROOT / "output" / "automation_cache" / "audio"
EXISTING_GEMINI_ARCHIVES: tuple[Path, ...] = (
    ROOT / "output" / "koko_story" / "audio" / "en",
    ROOT / "output" / "koko_story" / "audio" / "te",
    ROOT / "output" / "panchatantra_v2" / "audio_cache",
)


def inspect_wav_integrity(wav_path: Path) -> dict[str, Any]:
    """Verify RIFF WAV is 48 kHz mono PCM, non-empty, and neither corrupted nor dead silent."""
    if not wav_path.is_file() or wav_path.stat().st_size < 128:
        return {"valid": False, "reason": "missing_or_empty_file"}
    try:
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            nf = wf.getnframes()
            raw = wf.readframes(nf)
    except Exception as exc:
        return {"valid": False, "reason": f"corrupted_wav_header({type(exc).__name__})"}

    if nf <= 0 or sr != 48000 or ch != 1 or sw != 2:
        return {"valid": False, "reason": f"invalid_wav_format(sr={sr},ch={ch},sw={sw},frames={nf})"}

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    dur = round(nf / float(sr), 3)
    rms = round(float(np.sqrt(np.mean(samples**2))), 5) if len(samples) else 0.0
    peak = round(float(np.max(np.abs(samples))), 5) if len(samples) else 0.0
    if dur <= 0.15 or rms < 0.002:
        return {"valid": False, "reason": f"silent_or_truncated(dur={dur},rms={rms})"}

    return {
        "valid": True,
        "duration_seconds": dur,
        "sample_rate": sr,
        "channels": ch,
        "rms": rms,
        "peak": peak,
        "sha256": hashlib.sha256(wav_path.read_bytes()).hexdigest(),
    }


def verify_cached_audio_entry(meta_path: Path) -> dict[str, Any]:
    """Validate a cache metadata JSON alongside its WAV (+ optional MP3) and SHA-256 checksum."""
    if not meta_path.is_file():
        return {"valid": False, "reason": "missing_metadata"}
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return {"valid": False, "reason": "corrupted_metadata_json"}

    if meta.get("provider") not in ("google_gemini_tts", "google_gemini_tts_offline_fixture"):
        return {"valid": False, "reason": f"forbidden_provider({meta.get('provider')})"}

    wav_rel = meta.get("wav_path")
    wav_p = (ROOT / wav_rel) if wav_rel and not Path(wav_rel).is_absolute() else (
        Path(wav_rel) if wav_rel else meta_path.with_suffix(".wav")
    )
    wav_chk = inspect_wav_integrity(wav_p)
    if not wav_chk["valid"]:
        return {"valid": False, "reason": wav_chk["reason"]}

    exp_sha = meta.get("sha256_wav")
    if exp_sha and exp_sha != wav_chk["sha256"]:
        return {"valid": False, "reason": "wav_sha256_mismatch"}

    mp3_rel = meta.get("mp3_path")
    if mp3_rel:
        mp3_p = ROOT / mp3_rel if not Path(mp3_rel).is_absolute() else Path(mp3_rel)
        if mp3_p.is_file() and not verify_mp3_with_ffmpeg(mp3_p):
            return {"valid": False, "reason": "corrupted_mp3"}

    return {
        "valid": True,
        "metadata": meta,
        "wav_path": wav_p.as_posix(),
        "wav_sha256": wav_chk["sha256"],
        "duration_seconds": wav_chk["duration_seconds"],
        "rms": wav_chk["rms"],
    }


def find_exact_matching_cached_gemini_audio(
    *,
    text: str,
    voice_name: str,
    language: str,
    emotion: str,
    model: str,
    style_direction: str,
    intensity: float = 0.72,
    cache_dir: Path = AUTOMATION_AUDIO_CACHE_DIR,
    search_archives: tuple[Path, ...] = EXISTING_GEMINI_ARCHIVES,
    compatible_models: tuple[str, ...] | list[str] | None = None,
    allow_alternate_model_cache: bool = False,
) -> dict[str, Any] | None:
    """Lookup exact key match OR verified compatible-model/archive match for exact dialogue+voice+language."""
    clean_text = sanitize_spoken_text(text)
    key = compute_tts_cache_key(
        model=model,
        voice_name=voice_name,
        language=language,
        emotion=emotion,
        intensity=intensity,
        style_direction=style_direction,
        spoken_text=clean_text,
    )
    direct_meta = cache_dir / f"{key}.json"
    if direct_meta.is_file():
        chk = verify_cached_audio_entry(direct_meta)
        if chk["valid"]:
            return {**chk, "match_type": "exact_cache_key", "cache_key": key}

    target_voice = voice_name.strip().lower()
    target_lang = language.strip().lower()
    target_emotion = (emotion or "neutral").strip().lower()

    # Check alternate compatible-model entries inside cache_dir (e.g. generated via fallback on earlier run)
    if allow_alternate_model_cache and cache_dir.is_dir():
        compat_set = set(compatible_models or ())
        for jp in sorted(cache_dir.glob("*.json")):
            if jp.name.endswith(".raw.json"):
                continue
            try:
                m = json.loads(jp.read_text(encoding="utf-8"))
            except Exception:
                continue
            if m.get("provider") != "google_gemini_tts" or m.get("is_mocked"):
                continue
            m_model = str(m.get("model_used") or "")
            if compat_set and m_model not in compat_set:
                continue
            m_text = sanitize_spoken_text(str(m.get("spoken_text") or m.get("text") or ""))
            m_voice = str(m.get("voice_name") or "").strip().lower()
            m_lang = str(m.get("language") or "").strip().lower()
            m_emo = str(m.get("emotion") or "neutral").strip().lower()
            if not (m_text == clean_text and m_voice == target_voice and m_lang == target_lang and m_emo == target_emotion):
                continue
            if m_model in SPEECH_METADATA_CAPABLE_MODELS and style_direction:
                if str(m.get("style_direction") or "").strip() != style_direction.strip():
                    continue
            chk = verify_cached_audio_entry(jp)
            if chk["valid"]:
                return {**chk, "match_type": "compatible_alternate_model_cache", "cache_key": jp.stem}

    # Scan existing real Google Gemini archives ONLY for exact spoken_text + voice + language matches.
    # Filter JSON metadata first before running heavy WAV/FFmpeg verification so multi-turn preflight is fast.
    for arc in search_archives:
        if not arc.is_dir():
            continue
        for jp in sorted(arc.glob("*.json")):
            try:
                m = json.loads(jp.read_text(encoding="utf-8"))
            except Exception:
                continue
            if m.get("provider") != "google_gemini_tts":
                continue
            m_text = sanitize_spoken_text(str(m.get("spoken_text") or m.get("text") or ""))
            m_voice = str(m.get("voice_name") or "").strip().lower()
            m_lang = str(m.get("language") or target_lang).strip().lower()
            if m_text == clean_text and m_voice == target_voice and m_lang == target_lang:
                chk = verify_cached_audio_entry(jp)
                if chk["valid"]:
                    return {**chk, "match_type": "verified_gemini_archive_exact_text", "cache_key": jp.stem}
    return None
