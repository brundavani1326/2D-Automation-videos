"""Generic Google Gemini TTS engine with strict cache, retry, API protection, & zero Edge-TTS."""

from __future__ import annotations

import hashlib
import io
import json
import os
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np

from storytoon.asset_database import ROOT
from storytoon.automation.emotional_speech import build_emotional_style_direction, prepare_spoken_utterance
from storytoon.automation.speech_cache import (
    AUTOMATION_AUDIO_CACHE_DIR,
    find_exact_matching_cached_gemini_audio,
    inspect_wav_integrity,
)
from storytoon.gemini_tts_provider import (
    ALLOWED_GEMINI_TTS_MODELS,
    PRIMARY_GEMINI_TTS_MODEL,
    SPEECH_METADATA_CAPABLE_MODELS,
    _inline_audio_to_wav_bytes,
    _transcode_to_story_formats,
    compute_tts_cache_key,
)

VALID_SYNTHESIS_MODES: tuple[str, ...] = (
    "offline_fixture",
    "cached_only",
    "authorized_live",
    "production",
)


class TTSAuthorizationError(PermissionError):
    """Raised when live Gemini TTS synthesis is attempted without explicit authorization or credentials."""


class UnsupportedTTSProviderError(ValueError):
    """Raised if any non-Gemini or Edge-TTS provider is requested."""


def _generate_deterministic_offline_fixture_wav(text: str, *, duration_s: float | None = None) -> bytes:
    """Create non-silent synthetic 48kHz mono PCM fixture bytes strictly for offline testing."""
    words = max(2, len(str(text).split()))
    dur = float(duration_s if duration_s is not None else min(4.5, max(1.4, words * 0.34)))
    sr = 48000
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float32) / sr
    # Gentle multi-syllable amplitude envelope simulating speech cadence for RMS lip-sync tests
    syllable_env = 0.28 + 0.65 * np.abs(np.sin(2.0 * np.pi * 2.8 * t))
    tone = (0.14 * np.sin(2.0 * np.pi * 240.0 * t) + 0.06 * np.sin(2.0 * np.pi * 480.0 * t)) * syllable_env
    pcm = np.clip(np.rint(tone * 32767.0), -32767, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _is_retryable_status(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    if code in (429, 503):
        return True
    low = str(exc).lower()
    return ("429" in low or "503" in low or "rate limit" in low or "temporarily unavailable" in low) and "perday" not in low


def synthesize_story_dialogue_audio(
    resolved_scene_plan: dict[str, Any],
    *,
    mode: str = "cached_only",
    model: str = PRIMARY_GEMINI_TTS_MODEL,
    cache_dir: Path = AUTOMATION_AUDIO_CACHE_DIR,
    output_audio_dir: Path | None = None,
    api_authorized: bool = False,
    mock_genai_client: Any | None = None,
    max_retries: int = 3,
    backoff_base_s: float = 0.8,
) -> dict[str, Any]:
    """Synthesize or resolve spoken dialogue lines using Google Gemini TTS exclusively.

    Modes:
      - `offline_fixture`: uses `mock_genai_client` or synthetic fixture WAVs (`mocked=True`, `production_ready=False`).
      - `cached_only`: reuses ONLY exact matching cached Gemini audio; reports `cache_miss` without calling APIs.
      - `authorized_live`: requires `api_authorized=True` + valid `GEMINI_API_KEY`; bounded 429/503 retries.
      - `production`: enforces resolved readiness `ready_for_production=True` and disallows any mocked audio.
    """
    if mode not in VALID_SYNTHESIS_MODES:
        raise ValueError(f"Unsupported synthesis mode {mode!r}; expected {VALID_SYNTHESIS_MODES}")
    if model not in ALLOWED_GEMINI_TTS_MODELS:
        raise UnsupportedTTSProviderError(
            f"Model '{model}' is not an allowed Google Gemini TTS model ({ALLOWED_GEMINI_TTS_MODELS})."
        )

    if mode == "production":
        rr = resolved_scene_plan.get("rendering_readiness", {})
        if not rr.get("ready_for_production"):
            raise TTSAuthorizationError(
                f"Production audio synthesis blocked: plan '{resolved_scene_plan.get('story_id')}' "
                f"is not ready_for_production ({rr.get('readiness_status')})."
            )

    if mode in ("authorized_live", "production") and mock_genai_client is None:
        if not api_authorized:
            raise TTSAuthorizationError(
                "Live Google Gemini TTS requires explicit api_authorized=True."
            )
        from storytoon.config import load_settings
        # Validates GEMINI_API_KEY without exposing secret
        load_settings()

    lang = resolved_scene_plan["language"]
    voices = resolved_scene_plan.get("selected_voices", {})
    out_dir = output_audio_dir or (ROOT / "output" / "automation_phase7" / resolved_scene_plan["story_id"] / "audio")
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    # Deduplicate identical requests within a run
    session_dedup: dict[str, dict[str, Any]] = {}
    entries: list[dict[str, Any]] = []
    cache_hits = 0
    cache_misses = 0
    live_calls = 0
    mocked_calls = 0
    retry_events = 0

    genai_client = mock_genai_client
    types_mod = None
    if mode in ("authorized_live", "production") and genai_client is None:
        from google import genai
        from google.genai import types as gtypes
        from storytoon.config import load_settings

        types_mod = gtypes
        genai_client = genai.Client(api_key=load_settings().gemini_api_key, http_options={"api_version": "v1beta"})

    for sc in resolved_scene_plan.get("scenes", []):
        for ev in sc.get("dialogue_events", []):
            spk = ev["speaker_id"]
            vinfo = voices.get(spk)
            if not vinfo:
                entries.append({
                    "scene_id": sc["scene_id"],
                    "turn_id": ev["turn_id"],
                    "speaker_id": spk,
                    "status": "missing_voice",
                    "text": ev["text"],
                    "spoken_text": ev["text"],
                    "wav_path": None,
                    "duration_seconds": None,
                })
                continue

            if vinfo.get("provider") != "google_gemini_tts":
                raise UnsupportedTTSProviderError(
                    f"Forbidden voice provider '{vinfo.get('provider')}'; Edge-TTS is prohibited."
                )

            vname = vinfo["voice_id"]
            emo = ev.get("emotion", "neutral")
            spoken = prepare_spoken_utterance(ev["text"])
            style = build_emotional_style_direction(character_id=spk, language=lang, emotion=emo)
            key = compute_tts_cache_key(
                model=model,
                voice_name=vname,
                language=lang,
                emotion=emo,
                intensity=0.72,
                style_direction=style,
                spoken_text=spoken,
            )

            # Reuse in-run duplicate request identically
            if key in session_dedup:
                prev = dict(session_dedup[key])
                prev.update({"scene_id": sc["scene_id"], "turn_id": ev["turn_id"], "deduplicated": True})
                entries.append(prev)
                cache_hits += 1
                continue

            # Step 1: Lookup verified exact cache / archive match (real Gemini audio never uses fixture cache)
            cached = find_exact_matching_cached_gemini_audio(
                text=spoken,
                voice_name=vname,
                language=lang,
                emotion=emo,
                model=model,
                style_direction=style,
                cache_dir=cache_dir,
            )
            if cached and not (mode in ("authorized_live", "production") and cached["metadata"].get("is_mocked")):
                cache_hits += 1
                rec = {
                    "scene_id": sc["scene_id"],
                    "turn_id": ev["turn_id"],
                    "speaker_id": spk,
                    "voice_name": vname,
                    "voice_profile_id": vinfo["voice_profile_id"],
                    "provider": cached["metadata"]["provider"],
                    "language": lang,
                    "emotion": emo,
                    "style_direction": style,
                    "text": ev["text"],
                    "spoken_text": spoken,
                    "status": "cache_hit",
                    "match_type": cached["match_type"],
                    "cache_key": cached["cache_key"],
                    "wav_path": cached["wav_path"],
                    "sha256_wav": cached["wav_sha256"],
                    "duration_seconds": cached["duration_seconds"],
                    "rms": cached["rms"],
                    "is_mocked": bool(cached["metadata"].get("is_mocked", False)),
                }
                session_dedup[key] = rec
                entries.append(rec)
                continue

            # Step 2: Cache miss behavior depends strictly on mode
            if mode == "cached_only":
                cache_misses += 1
                entries.append({
                    "scene_id": sc["scene_id"],
                    "turn_id": ev["turn_id"],
                    "speaker_id": spk,
                    "voice_name": vname,
                    "provider": "google_gemini_tts",
                    "language": lang,
                    "emotion": emo,
                    "text": ev["text"],
                    "spoken_text": spoken,
                    "status": "cache_miss",
                    "cache_key": key,
                    "wav_path": None,
                    "duration_seconds": None,
                    "is_mocked": False,
                })
                continue

            cache_misses += 1
            wav_out = cache_dir / f"{key}.wav"
            mp3_out = cache_dir / f"{key}.mp3"
            meta_out = cache_dir / f"{key}.json"

            if mode == "offline_fixture":
                mocked_calls += 1
                raw_bytes = (
                    _inline_audio_to_wav_bytes(
                        mock_genai_client.synthesize(model=model, text=spoken, voice_name=vname),
                        "audio/wav",
                    )
                    if mock_genai_client is not None and hasattr(mock_genai_client, "synthesize")
                    else _generate_deterministic_offline_fixture_wav(spoken)
                )
                dur, rms = _transcode_to_story_formats(raw_bytes, wav_out, mp3_out)
                provider_label = "google_gemini_tts_offline_fixture"
                is_mocked = True
            else:
                # authorized_live or production with bounded retries on HTTP 429 / 503
                raw_bytes = None
                last_err: Exception | None = None
                for attempt in range(1, max_retries + 1):
                    try:
                        live_calls += 1
                        if types_mod is not None:
                            use_meta = model in SPEECH_METADATA_CAPABLE_MODELS
                            part = (
                                types_mod.Part(text=spoken, speech_metadata=types_mod.SpeechMetadata(style=style))
                                if use_meta
                                else types_mod.Part(text=spoken)
                            )
                            cfg = types_mod.GenerateContentConfig(
                                response_modalities=["AUDIO"],
                                speech_config=types_mod.SpeechConfig(
                                    voice_config=types_mod.VoiceConfig(
                                        prebuilt_voice_config=types_mod.PrebuiltVoiceConfig(voice_name=vname)
                                    )
                                ),
                            )
                            resp = genai_client.models.generate_content(
                                model=model,
                                contents=[types_mod.Content(parts=[part])],
                                config=cfg,
                            )
                        else:
                            resp = genai_client.models.generate_content(model=model, contents=spoken, config={"voice_name": vname})
                        inline = resp.candidates[0].content.parts[0].inline_data
                        raw_bytes = _inline_audio_to_wav_bytes(inline.data, getattr(inline, "mime_type", None))
                        break
                    except Exception as exc:  # noqa: BLE001
                        last_err = exc
                        if _is_retryable_status(exc) and attempt < max_retries:
                            retry_events += 1
                            time.sleep(min(8.0, backoff_base_s * (2 ** (attempt - 1))))
                            continue
                        break
                if raw_bytes is None:
                    raise RuntimeError(f"Gemini TTS failed after bounded retries ({max_retries}): {last_err}")
                dur, rms = _transcode_to_story_formats(raw_bytes, wav_out, mp3_out)
                provider_label = "google_gemini_tts"
                is_mocked = False

            wav_chk = inspect_wav_integrity(wav_out)
            if not wav_chk["valid"]:
                raise RuntimeError(f"Corrupted audio after synthesis ({wav_chk['reason']})")

            rel_wav = wav_out.relative_to(ROOT).as_posix() if wav_out.is_relative_to(ROOT) else str(wav_out)
            rel_mp3 = mp3_out.relative_to(ROOT).as_posix() if mp3_out.is_relative_to(ROOT) else str(mp3_out)
            meta_payload = {
                "provider": provider_label,
                "model_used": model,
                "voice_name": vname,
                "character_id": spk,
                "language": lang,
                "emotion": emo,
                "style_direction": style,
                "spoken_text": spoken,
                "duration_seconds": wav_chk["duration_seconds"],
                "rms": wav_chk["rms"],
                "sha256_wav": wav_chk["sha256"],
                "wav_path": rel_wav,
                "mp3_path": rel_mp3,
                "is_mocked": is_mocked,
            }
            meta_out.write_text(json.dumps(meta_payload, indent=2, ensure_ascii=False), encoding="utf-8")

            rec = {
                "scene_id": sc["scene_id"],
                "turn_id": ev["turn_id"],
                "speaker_id": spk,
                "voice_name": vname,
                "voice_profile_id": vinfo["voice_profile_id"],
                "provider": provider_label,
                "language": lang,
                "emotion": emo,
                "style_direction": style,
                "text": ev["text"],
                "spoken_text": spoken,
                "status": "synthesized_fixture" if is_mocked else "synthesized_live",
                "match_type": "newly_generated",
                "cache_key": key,
                "wav_path": rel_wav,
                "sha256_wav": wav_chk["sha256"],
                "duration_seconds": wav_chk["duration_seconds"],
                "rms": wav_chk["rms"],
                "is_mocked": is_mocked,
            }
            session_dedup[key] = rec
            entries.append(rec)

    missing_or_missed = [e for e in entries if e["status"] in ("cache_miss", "missing_voice")]
    any_mocked = any(bool(e.get("is_mocked")) for e in entries)
    manifest = {
        "schema_version": "1.0",
        "story_id": resolved_scene_plan["story_id"],
        "language": lang,
        "mode": mode,
        "model": model,
        "exclusive_provider": "google_gemini_tts",
        "edge_tts_fallback_used": False,
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "live_api_calls": live_calls,
        "mocked_api_calls": mocked_calls,
        "retry_events": retry_events,
        "contains_mocked_audio": any_mocked,
        "production_audio_ready": (not missing_or_missed) and (not any_mocked) and bool(resolved_scene_plan.get("rendering_readiness", {}).get("ready_for_production")),
        "entries": entries,
    }
    return manifest
