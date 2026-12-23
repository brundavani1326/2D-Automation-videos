"""Generic Google Gemini TTS engine with strict cache, retry, API protection, & zero Edge-TTS."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import time
import wave
from pathlib import Path
from typing import Any, Callable

import numpy as np

from storytoon.asset_database import ROOT, compute_sha256, utc_now_iso
from storytoon.automation.emotional_speech import build_emotional_style_direction, prepare_spoken_utterance
from storytoon.automation.gemini_quota_manager import (
    GeminiQuotaManager,
    JobBudgetExhaustedError,
    ModelDailyQuotaExhaustedError,
    QuotaWaitCancelledError,
    classify_tts_api_error,
    estimate_turn_tokens,
)
from storytoon.automation.speech_cache import (
    AUTOMATION_AUDIO_CACHE_DIR,
    find_exact_matching_cached_gemini_audio,
    inspect_wav_integrity,
)
from storytoon.gemini_tts_provider import (
    ALLOWED_GEMINI_TTS_MODELS,
    PRIMARY_GEMINI_TTS_MODEL,
    SPEECH_METADATA_CAPABLE_MODELS,
    LocalAudioProcessingError,
    LockedOutputFileError,
    _inline_audio_to_wav_bytes,
    compute_tts_cache_key,
    save_raw_audio_with_provenance,
    transcode_audio_safely,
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


def select_tts_model_for_voice(
    voice_info: dict[str, Any],
    *,
    requested_model: str | None = PRIMARY_GEMINI_TTS_MODEL,
) -> str:
    """Resolve the active Gemini TTS model compatible with the voice+language profile."""
    compat = [
        m
        for m in (voice_info.get("supported_models") or voice_info.get("compatible_tts_models") or [])
        if m in ALLOWED_GEMINI_TTS_MODELS
    ]
    if requested_model and requested_model in ALLOWED_GEMINI_TTS_MODELS:
        if not compat or requested_model in compat:
            return requested_model
    if compat:
        return compat[0]
    preferred = voice_info.get("preferred_tts_model")
    if preferred and preferred in ALLOWED_GEMINI_TTS_MODELS:
        return str(preferred)
    return PRIMARY_GEMINI_TTS_MODEL


def _is_retryable_status(exc: Exception) -> bool:
    """Return True ONLY for retryable Google Gemini API HTTP 429/503/network errors, never daily quota or FFmpeg."""
    info = classify_tts_api_error(exc)
    return bool(info["retryable"] and not info["is_local"] and not info["is_daily_quota"])


def _extract_compatible_models_for_voice(vinfo: dict[str, Any], primary_model: str) -> list[str]:
    raw = list(vinfo.get("supported_models") or vinfo.get("compatible_tts_models") or [])
    compat = [m for m in raw if m in ALLOWED_GEMINI_TTS_MODELS]
    if primary_model in ALLOWED_GEMINI_TTS_MODELS:
        return [primary_model] + [m for m in compat if m != primary_model]
    return compat or [PRIMARY_GEMINI_TTS_MODEL]


def _recover_local_raw_for_candidates(
    *,
    candidates: list[str],
    vname: str,
    lang: str,
    emo: str,
    style: str,
    spoken: str,
    cache_dir: Path,
) -> tuple[str, str, bytes] | None:
    """Recover intact raw Gemini WAV + provenance from cache_dir with zero API calls."""
    for cand_model in candidates:
        key = compute_tts_cache_key(
            model=cand_model,
            voice_name=vname,
            language=lang,
            emotion=emo,
            intensity=0.72,
            style_direction=style,
            spoken_text=spoken,
        )
        raw_out = cache_dir / f"{key}.raw.wav"
        raw_meta_out = cache_dir / f"{key}.raw.json"
        if raw_out.is_file() and raw_meta_out.is_file():
            try:
                raw_meta = json.loads(raw_meta_out.read_text(encoding="utf-8"))
                if raw_meta.get("raw_wav_sha256") == compute_sha256(raw_out) and raw_meta.get("cache_key") == key:
                    return cand_model, key, raw_out.read_bytes()
            except Exception:
                continue
    return None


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
    quota_manager: GeminiQuotaManager | None = None,
    job_id: str | None = None,
    max_api_budget: int | None = None,
    allocated_models: dict[str, str] | None = None,
    allow_mid_episode_fallback: bool = False,
    headroom_rpd: int | None = None,
    cancel_check: Callable[[], bool] | None = None,
    checkpoint_callback: Callable[[dict[str, Any]], None] | None = None,
    pause_on_quota_exhaustion: bool = True,
) -> dict[str, Any]:
    """Synthesize or resolve spoken dialogue lines using Google Gemini TTS exclusively.

    Modes:
      - `offline_fixture`: uses `mock_genai_client` or synthetic fixture WAVs (`mocked=True`, `production_ready=False`).
      - `cached_only`: reuses ONLY exact matching cached Gemini audio; reports `cache_miss` without calling APIs.
      - `authorized_live`: requires `api_authorized=True` + valid `GEMINI_API_KEY`; quota-aware rate limiting & resume.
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
    story_id = resolved_scene_plan["story_id"]
    voices = resolved_scene_plan.get("selected_voices", {})
    out_dir = output_audio_dir or (ROOT / "output" / "automation_phase7" / story_id / "audio")
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    # Flatten ordered turns so remaining turns & checkpoints are deterministic
    all_turns: list[tuple[dict[str, Any], dict[str, Any]]] = [
        (sc, ev)
        for sc in resolved_scene_plan.get("scenes", [])
        for ev in sc.get("dialogue_events", [])
    ]
    total_turns_count = len(all_turns)

    # Deduplicate identical requests within a run
    session_dedup: dict[str, dict[str, Any]] = {}
    entries: list[dict[str, Any]] = []
    completed_turn_ids: list[str] = []
    fallback_events: list[dict[str, Any]] = []
    effective_allocation: dict[str, str] = dict(allocated_models or {})
    cache_hits = 0
    cache_misses = 0
    live_calls = 0
    mocked_calls = 0
    retry_events = 0
    quota_pause: dict[str, Any] | None = None

    genai_client = mock_genai_client
    types_mod = None
    if mode in ("authorized_live", "production") and genai_client is None:
        from google import genai
        from google.genai import types as gtypes
        from storytoon.config import load_settings

        types_mod = gtypes
        genai_client = genai.Client(api_key=load_settings().gemini_api_key, http_options={"api_version": "v1beta"})

    def _emit_checkpoint(rem_ids: list[str]) -> None:
        if checkpoint_callback is not None:
            checkpoint_callback({
                "completed_turns_count": len(completed_turn_ids),
                "total_turns_count": total_turns_count,
                "completed_turn_ids": list(completed_turn_ids),
                "remaining_turn_ids": list(rem_ids),
                "allocation": dict(effective_allocation),
                "cache_hits": cache_hits,
                "live_api_calls": live_calls,
                "retry_events": retry_events,
            })

    for idx, (sc, ev) in enumerate(all_turns):
        turn_id = ev["turn_id"]
        remaining_ids = [t_ev["turn_id"] for _, t_ev in all_turns[idx:]]
        spk = ev["speaker_id"]
        vinfo = voices.get(spk)
        if not vinfo:
            entries.append({
                "scene_id": sc["scene_id"],
                "turn_id": turn_id,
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
        assigned_model = effective_allocation.get(spk) or select_tts_model_for_voice(vinfo, requested_model=model)
        effective_allocation.setdefault(spk, assigned_model)
        compat_models = _extract_compatible_models_for_voice(vinfo, assigned_model)
        emo = ev.get("emotion", "neutral")
        spoken = prepare_spoken_utterance(ev["text"])
        style = build_emotional_style_direction(character_id=spk, language=lang, emotion=emo)
        key = compute_tts_cache_key(
            model=assigned_model,
            voice_name=vname,
            language=lang,
            emotion=emo,
            intensity=0.72,
            style_direction=style,
            spoken_text=spoken,
        )

        # Reuse in-run duplicate request identically
        dedup_lookup_key = f"{vname.lower()}|{lang.lower()}|{emo.lower()}|{spoken.strip()}"
        if key in session_dedup or dedup_lookup_key in session_dedup:
            prev = dict(session_dedup.get(key) or session_dedup[dedup_lookup_key])
            prev.update({"scene_id": sc["scene_id"], "turn_id": turn_id, "deduplicated": True})
            entries.append(prev)
            completed_turn_ids.append(turn_id)
            cache_hits += 1
            _emit_checkpoint([t_ev["turn_id"] for _, t_ev in all_turns[idx + 1:]])
            continue

        # Step 1: Lookup verified exact OR compatible-alternate-model cache match
        cached = find_exact_matching_cached_gemini_audio(
            text=spoken,
            voice_name=vname,
            language=lang,
            emotion=emo,
            model=assigned_model,
            style_direction=style,
            cache_dir=cache_dir,
            compatible_models=compat_models,
            allow_alternate_model_cache=(mode != "offline_fixture"),
        )
        if cached and not (mode in ("authorized_live", "production") and cached["metadata"].get("is_mocked")):
            cache_hits += 1
            rec = {
                "scene_id": sc["scene_id"],
                "turn_id": turn_id,
                "speaker_id": spk,
                "voice_name": vname,
                "voice_profile_id": vinfo["voice_profile_id"],
                "provider": cached["metadata"]["provider"],
                "model_used": cached["metadata"].get("model_used", assigned_model),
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
            session_dedup[dedup_lookup_key] = rec
            entries.append(rec)
            completed_turn_ids.append(turn_id)
            _emit_checkpoint([t_ev["turn_id"] for _, t_ev in all_turns[idx + 1:]])
            continue

        # Step 2: Cache miss behavior depends strictly on mode
        if mode == "cached_only":
            cache_misses += 1
            entries.append({
                "scene_id": sc["scene_id"],
                "turn_id": turn_id,
                "speaker_id": spk,
                "voice_name": vname,
                "model_used": assigned_model,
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
        actual_model = assigned_model
        actual_key = key

        if mode == "offline_fixture":
            mocked_calls += 1
            wav_out = cache_dir / f"{key}.wav"
            mp3_out = cache_dir / f"{key}.mp3"
            meta_out = cache_dir / f"{key}.json"
            raw_out = cache_dir / f"{key}.raw.wav"
            raw_bytes = (
                _inline_audio_to_wav_bytes(
                    mock_genai_client.synthesize(model=assigned_model, text=spoken, voice_name=vname),
                    "audio/wav",
                )
                if mock_genai_client is not None and hasattr(mock_genai_client, "synthesize")
                else _generate_deterministic_offline_fixture_wav(spoken)
            )
            trans = transcode_audio_safely(
                raw_bytes,
                wav_out,
                mp3_out,
                raw_save_path=raw_out,
                meta_path=meta_out,
                preserve_raw=True,
                allow_versioned_fallback=True,
            )
            wav_out = trans["wav_path"]
            mp3_out = trans["mp3_path"]
            meta_out = trans["meta_path"] or meta_out
            provider_label = "google_gemini_tts_offline_fixture"
            is_mocked = True
        else:
            cand_models = compat_models if allow_mid_episode_fallback else [assigned_model]
            recovered = _recover_local_raw_for_candidates(
                candidates=cand_models,
                vname=vname,
                lang=lang,
                emo=emo,
                style=style,
                spoken=spoken,
                cache_dir=cache_dir,
            )
            raw_bytes: bytes | None = None
            if recovered is not None:
                actual_model, actual_key, raw_bytes = recovered
            else:
                last_err_info: dict[str, Any] | None = None
                blocked_reason: dict[str, Any] | None = None

                for m_idx, cand_model in enumerate(cand_models):
                    use_meta = cand_model in SPEECH_METADATA_CAPABLE_MODELS
                    cand_key = compute_tts_cache_key(
                        model=cand_model,
                        voice_name=vname,
                        language=lang,
                        emotion=emo,
                        intensity=0.72,
                        style_direction=style,
                        spoken_text=spoken,
                    )
                    est_tok = estimate_turn_tokens(spoken, style_direction=style, use_speech_metadata=use_meta)
                    model_exhausted_or_unusable = False

                    for attempt in range(1, max_retries + 1):
                        if cancel_check and cancel_check():
                            raise QuotaWaitCancelledError("Cancelled during TTS synthesis.")
                        if max_api_budget is not None and live_calls >= int(max_api_budget):
                            blocked_reason = {
                                "blocked_model_id": cand_model,
                                "quota_category": "job_budget_exhausted",
                                "next_eligible_retry_iso": None,
                                "pause_reason": f"API attempt budget ({live_calls}/{int(max_api_budget)}) reached before dispatching turn '{turn_id}'.",
                            }
                            model_exhausted_or_unusable = True
                            break

                        req_rec: dict[str, Any] | None = None
                        if quota_manager is not None:
                            try:
                                req_rec = quota_manager.reserve_attempt(
                                    model_id=cand_model,
                                    estimated_tokens=est_tok,
                                    job_id=job_id,
                                    story_id=story_id,
                                    voice_profile_id=vinfo.get("voice_profile_id"),
                                    voice_id=vname,
                                    character_id=spk,
                                    turn_id=turn_id,
                                    cache_key=cand_key,
                                    max_api_budget=max_api_budget,
                                    headroom_override=headroom_rpd,
                                    cancel_check=cancel_check,
                                )
                            except (JobBudgetExhaustedError, ModelDailyQuotaExhaustedError) as qexc:
                                blocked_reason = {
                                    "blocked_model_id": getattr(qexc, "model_id", cand_model),
                                    "quota_category": getattr(qexc, "category", "job_budget_exhausted"),
                                    "next_eligible_retry_iso": getattr(qexc, "next_eligible_retry_iso", None),
                                    "pause_reason": str(qexc),
                                }
                                model_exhausted_or_unusable = True
                                break

                        live_calls += 1
                        if attempt > 1:
                            retry_events += 1
                        try:
                            if types_mod is not None:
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
                                    model=cand_model,
                                    contents=[types_mod.Content(parts=[part])],
                                    config=cfg,
                                )
                            else:
                                resp = genai_client.models.generate_content(
                                    model=cand_model,
                                    contents=spoken,
                                    config={"voice_name": vname, "speech_metadata_style": style if use_meta else None},
                                )
                            inline = resp.candidates[0].content.parts[0].inline_data
                            raw_bytes = _inline_audio_to_wav_bytes(inline.data, getattr(inline, "mime_type", None))
                            actual_model = cand_model
                            actual_key = cand_key
                            if req_rec is not None and quota_manager is not None:
                                quota_manager.record_outcome(req_rec["request_id"], status="succeeded")
                            if cand_model != assigned_model:
                                fallback_events.append({
                                    "turn_id": turn_id,
                                    "speaker_id": spk,
                                    "voice_id": vname,
                                    "primary_model": assigned_model,
                                    "fallback_model": cand_model,
                                    "reason": (blocked_reason or last_err_info or {}).get("pause_reason")
                                    or (blocked_reason or last_err_info or {}).get("category")
                                    or "compatible_fallback",
                                })
                            break
                        except Exception as exc:  # noqa: BLE001
                            err_info = classify_tts_api_error(exc)
                            last_err_info = err_info
                            if req_rec is not None and quota_manager is not None:
                                if err_info["is_local"]:
                                    quota_manager.record_outcome(
                                        req_rec["request_id"],
                                        status="local_error",
                                        error_category=err_info["category"],
                                        error_message=err_info["message"],
                                    )
                                elif err_info["is_daily_quota"]:
                                    out_info = quota_manager.record_outcome(
                                        req_rec["request_id"],
                                        status="daily_quota_exhausted",
                                        http_status=err_info["http_status"],
                                        retry_delay_seconds=err_info["retry_delay_seconds"],
                                        error_category="daily_quota_exhausted",
                                        error_message=err_info["message"],
                                    )
                                    blocked_reason = {
                                        "blocked_model_id": cand_model,
                                        "quota_category": "daily_quota_exhausted",
                                        "next_eligible_retry_iso": out_info.get("next_reset_iso"),
                                        "pause_reason": err_info["message"],
                                    }
                                else:
                                    out_st = (
                                        "unavailable_503"
                                        if err_info["category"] == "unavailable_503"
                                        else (
                                            "network_error"
                                            if err_info["category"] == "network_error"
                                            else (
                                                "rate_limited_429"
                                                if err_info["category"] == "rate_limit_429"
                                                else "failed"
                                            )
                                        )
                                    )
                                    quota_manager.record_outcome(
                                        req_rec["request_id"],
                                        status=out_st,
                                        http_status=err_info["http_status"],
                                        retry_delay_seconds=err_info["retry_delay_seconds"],
                                        error_category=err_info["category"],
                                        error_message=err_info["message"],
                                    )

                            if err_info["is_local"]:
                                raise
                            if err_info["is_daily_quota"]:
                                model_exhausted_or_unusable = True
                                if blocked_reason is None:
                                    blocked_reason = {
                                        "blocked_model_id": cand_model,
                                        "quota_category": "daily_quota_exhausted",
                                        "next_eligible_retry_iso": None,
                                        "pause_reason": err_info["message"],
                                    }
                                break
                            if err_info["category"] in ("auth_error", "model_unavailable"):
                                if err_info["category"] == "model_unavailable":
                                    model_exhausted_or_unusable = True
                                    break
                                raise RuntimeError(f"Gemini TTS failed ({err_info['category']}): {err_info['message']}")
                            if err_info["retryable"] and attempt < max_retries:
                                if quota_manager is None:
                                    # Deterministic tests without quota_manager don't force 21s sleep
                                    pass
                                continue
                            break

                    if raw_bytes is not None:
                        break
                    if not model_exhausted_or_unusable and not allow_mid_episode_fallback:
                        break
                    if m_idx == len(cand_models) - 1:
                        break

                if raw_bytes is None:
                    is_quota_or_budget = blocked_reason is not None or (
                        last_err_info is not None and last_err_info["category"] in ("rate_limit_429", "daily_quota_exhausted", "unavailable_503")
                    )
                    if pause_on_quota_exhaustion and is_quota_or_budget and (quota_manager is not None or blocked_reason is not None):
                        blk = blocked_reason or {
                            "blocked_model_id": assigned_model,
                            "quota_category": (last_err_info or {}).get("category", "quota_exhausted"),
                            "next_eligible_retry_iso": None,
                            "pause_reason": (last_err_info or {}).get("message", "Quota or rate limit exhausted"),
                        }
                        quota_pause = {
                            **blk,
                            "completed_turns_count": len(completed_turn_ids),
                            "total_turns_count": total_turns_count,
                            "completed_turn_ids": list(completed_turn_ids),
                            "remaining_turn_ids": remaining_ids,
                        }
                        _emit_checkpoint(remaining_ids)
                        break
                    raise RuntimeError(
                        f"Gemini TTS failed after bounded retries ({max_retries}): "
                        f"{(blocked_reason or {}).get('pause_reason') or (last_err_info or {}).get('message')}"
                    )

                raw_out = cache_dir / f"{actual_key}.raw.wav"
                raw_meta_out = cache_dir / f"{actual_key}.raw.json"
                save_raw_audio_with_provenance(
                    raw_bytes,
                    raw_out,
                    provenance={
                        "provider": "google_gemini_tts",
                        "model_used": actual_model,
                        "voice_name": vname,
                        "character_id": spk,
                        "language": lang,
                        "emotion": emo,
                        "style_direction": style,
                        "spoken_text": spoken,
                        "cache_key": actual_key,
                        "generated_at": utc_now_iso(),
                    },
                    raw_meta_path=raw_meta_out,
                )

            wav_out = cache_dir / f"{actual_key}.wav"
            mp3_out = cache_dir / f"{actual_key}.mp3"
            meta_out = cache_dir / f"{actual_key}.json"
            raw_out = cache_dir / f"{actual_key}.raw.wav"
            trans = transcode_audio_safely(
                raw_bytes,
                wav_out,
                mp3_out,
                raw_save_path=raw_out,
                meta_path=meta_out,
                preserve_raw=True,
                allow_versioned_fallback=True,
            )
            wav_out = trans["wav_path"]
            mp3_out = trans["mp3_path"]
            meta_out = trans["meta_path"] or meta_out
            provider_label = "google_gemini_tts"
            is_mocked = False

        wav_chk = inspect_wav_integrity(wav_out)
        if not wav_chk["valid"]:
            raise RuntimeError(f"Corrupted audio after synthesis ({wav_chk['reason']})")

        rel_wav = wav_out.relative_to(ROOT).as_posix() if wav_out.is_relative_to(ROOT) else str(wav_out)
        rel_mp3 = mp3_out.relative_to(ROOT).as_posix() if mp3_out.is_relative_to(ROOT) else str(mp3_out)
        meta_payload = {
            "provider": provider_label,
            "model_used": actual_model,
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
            "turn_id": turn_id,
            "speaker_id": spk,
            "voice_name": vname,
            "voice_profile_id": vinfo["voice_profile_id"],
            "provider": provider_label,
            "model_used": actual_model,
            "language": lang,
            "emotion": emo,
            "style_direction": style,
            "text": ev["text"],
            "spoken_text": spoken,
            "status": "synthesized_fixture" if is_mocked else "synthesized_live",
            "match_type": "newly_generated_fallback" if actual_model != assigned_model else "newly_generated",
            "cache_key": actual_key,
            "wav_path": rel_wav,
            "sha256_wav": wav_chk["sha256"],
            "duration_seconds": wav_chk["duration_seconds"],
            "rms": wav_chk["rms"],
            "is_mocked": is_mocked,
        }
        session_dedup[actual_key] = rec
        session_dedup[dedup_lookup_key] = rec
        entries.append(rec)
        completed_turn_ids.append(turn_id)
        _emit_checkpoint([t_ev["turn_id"] for _, t_ev in all_turns[idx + 1:]])

    missing_or_missed = [e for e in entries if e["status"] in ("cache_miss", "missing_voice")]
    any_mocked = any(bool(e.get("is_mocked")) for e in entries)
    model_usage_breakdown: dict[str, int] = {}
    for e in entries:
        mu = str(e.get("model_used") or "")
        if mu and e.get("status") in ("cache_hit", "synthesized_live", "synthesized_fixture"):
            model_usage_breakdown[mu] = model_usage_breakdown.get(mu, 0) + 1

    manifest = {
        "schema_version": "1.0",
        "story_id": story_id,
        "language": lang,
        "mode": mode,
        "model": model,
        "exclusive_provider": "google_gemini_tts",
        "edge_tts_fallback_used": False,
        "allocated_models": effective_allocation,
        "fallback_events": fallback_events,
        "model_usage_breakdown": model_usage_breakdown,
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "live_api_calls": live_calls,
        "mocked_api_calls": mocked_calls,
        "retry_events": retry_events,
        "completed_turns_count": len(completed_turn_ids),
        "total_turns_count": total_turns_count,
        "completed_turn_ids": completed_turn_ids,
        "remaining_turn_ids": quota_pause["remaining_turn_ids"] if quota_pause else (
            [e["turn_id"] for e in missing_or_missed]
        ),
        "paused_for_quota": quota_pause is not None,
        "quota_pause": quota_pause,
        "contains_mocked_audio": any_mocked,
        "production_audio_ready": (
            quota_pause is None
            and (not missing_or_missed)
            and (not any_mocked)
            and bool(resolved_scene_plan.get("rendering_readiness", {}).get("ready_for_production"))
        ),
        "entries": entries,
    }
    return manifest
