"""Controlled Gemini Live API Verification Harness, Checkpointed Resume & Budget Scheduler (Phase 9B)."""

from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection, utc_now_iso
from storytoon.automation.audio_synthesis import UnsupportedTTSProviderError
from storytoon.automation.speech_cache import inspect_wav_integrity
from storytoon.config import Settings, load_settings
from storytoon.exceptions import GeminiAPIError
from storytoon.gemini_client import GeminiScriptClient
from storytoon.gemini_tts_provider import (
    ALLOWED_GEMINI_TTS_MODELS,
    SPEECH_METADATA_CAPABLE_MODELS,
    LocalAudioProcessingError,
    LockedOutputFileError,
    _inline_audio_to_wav_bytes,
    _is_ffmpeg_lock_or_permission_failure,
    _is_lock_or_permission_oserror,
    _signed_exit_code,
    resolve_safe_output_triplet,
    sanitize_spoken_text,
    save_raw_audio_with_provenance,
    transcode_audio_safely,
)

MAX_CONTROLLED_LIVE_ATTEMPTS = 5
EXIT_ALL_VERIFIED = 0
EXIT_BLOCKED_OR_ERROR = 2
EXIT_PARTIAL_BUDGET_OR_FAILED = 3


class LiveVerificationBlockedError(PermissionError):
    """Raised when live API verification is unauthorized, lacks free-tier assurance, or violates billing/policy."""


class AttemptBudgetExceededError(RuntimeError):
    """Raised when max_total_attempts parameter itself exceeds strict safety bounds."""


def classify_gemini_error(exc: Exception) -> dict[str, Any]:
    """Distinguish local FFmpeg/file-lock/OS errors from structured Google Gemini API errors cleanly."""
    msg = str(exc)
    low = msg.lower()

    # 1. Local audio / FFmpeg / filesystem failures MUST NEVER be treated as Gemini HTTP errors or trigger API retries.
    if isinstance(exc, LockedOutputFileError):
        return {
            "code": exc.returncode,
            "signed_code": _signed_exit_code(exc.returncode),
            "category": "locked_output_file",
            "source": "local_filesystem",
            "is_local": True,
            "retryable": False,
            "try_fallback_model": False,
            "local_retryable": True,
            "message": msg,
        }

    if isinstance(exc, LocalAudioProcessingError):
        cat = getattr(exc, "category", "local_audio_processing_failure") or "local_audio_processing_failure"
        return {
            "code": exc.returncode,
            "signed_code": _signed_exit_code(exc.returncode),
            "category": cat,
            "source": "local_audio",
            "is_local": True,
            "retryable": False,
            "try_fallback_model": False,
            "local_retryable": cat in ("locked_output_file", "ffmpeg_subprocess_failure", "windows_permission_denied"),
            "message": msg,
        }

    if isinstance(exc, subprocess.CalledProcessError):
        stderr_txt = exc.stderr if isinstance(exc.stderr, str) else ""
        is_locked, is_perm = _is_ffmpeg_lock_or_permission_failure(exc.returncode, f"{stderr_txt} {msg}")
        signed = _signed_exit_code(exc.returncode)
        detail = "locked_output_file" if is_locked else ("windows_permission_denied" if is_perm else "ffmpeg_subprocess_failure")
        return {
            "code": exc.returncode,
            "signed_code": signed,
            "category": "ffmpeg_subprocess_failure",
            "detail_category": detail,
            "permission_denied": is_perm,
            "file_locked": is_locked,
            "source": "local_ffmpeg",
            "is_local": True,
            "retryable": False,
            "try_fallback_model": False,
            "local_retryable": True,
            "message": msg,
        }

    if isinstance(exc, OSError):
        is_locked, is_perm = _is_lock_or_permission_oserror(exc)
        cat = "locked_output_file" if is_locked else ("windows_permission_denied" if is_perm else "local_audio_processing_failure")
        return {
            "code": getattr(exc, "winerror", None) or getattr(exc, "errno", None),
            "category": cat,
            "source": "local_filesystem",
            "is_local": True,
            "retryable": False,
            "try_fallback_model": False,
            "local_retryable": is_locked,
            "message": msg,
        }

    # 2. Structured Google API errors (no raw numeric substring matching like `"429" in "4294967283"`!)
    raw_code = getattr(exc, "code", None)
    if raw_code is None:
        raw_code = getattr(exc, "status_code", None)
    http_code: int | None = None
    if isinstance(raw_code, int) and 400 <= raw_code <= 599:
        http_code = raw_code
    elif isinstance(raw_code, str) and raw_code.isdigit() and 400 <= int(raw_code) <= 599:
        http_code = int(raw_code)

    if http_code is None:
        m_http = re.search(r"\b(?:http|status(?:\s+code)?)\s*[:=]?\s*(401|403|404|429|500|502|503|504)\b", low)
        if m_http:
            http_code = int(m_http.group(1))

    api_status = str(getattr(exc, "status", "") or "").strip().upper()
    is_api_exc = isinstance(exc, GeminiAPIError) or http_code is not None or bool(api_status)
    if not is_api_exc:
        try:
            from google.genai import errors as genai_errors

            is_api_exc = isinstance(exc, genai_errors.APIError)
        except Exception:
            pass

    if http_code in (401, 403) or api_status in ("UNAUTHENTICATED", "PERMISSION_DENIED") or (
        "api key" in low or "authentication failed" in low or "unauthorized" in low
    ):
        return {
            "code": http_code,
            "category": "auth_error",
            "source": "gemini_api",
            "is_local": False,
            "retryable": False,
            "try_fallback_model": False,
            "message": msg,
        }

    if http_code == 404 or api_status == "NOT_FOUND" or "was not found" in low or "not supported for" in low or (
        "model" in low and "not found" in low
    ):
        return {
            "code": http_code or 404,
            "category": "model_unavailable",
            "source": "gemini_api",
            "is_local": False,
            "retryable": False,
            "try_fallback_model": True,
            "message": msg,
        }

    if http_code == 429 or api_status == "RESOURCE_EXHAUSTED" or (
        "rate limit" in low or "quota exceeded" in low or "resource_exhausted" in low
    ):
        daily = "perday" in low or "daily" in low or "free_tier" in low
        return {
            "code": http_code or 429,
            "category": "daily_quota_exhausted" if daily else "rate_limit_429",
            "source": "gemini_api",
            "is_local": False,
            "retryable": not daily,
            "try_fallback_model": not daily,
            "message": msg,
        }

    if http_code in (500, 502, 503, 504) or api_status in ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED") or (
        "service unavailable" in low or "temporarily unavailable" in low or "timeout" in low
    ):
        return {
            "code": http_code or 503,
            "category": "retryable_transient",
            "source": "gemini_api",
            "is_local": False,
            "retryable": True,
            "try_fallback_model": True,
            "message": msg,
        }

    return {
        "code": http_code,
        "category": "api_error" if is_api_exc else "local_audio_processing_failure",
        "source": "gemini_api" if is_api_exc else "unknown",
        "is_local": not is_api_exc,
        "retryable": False,
        "try_fallback_model": is_api_exc,
        "message": msg,
    }


def _fetch_active_gemini_voice_rows(db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT voice_profile_id, role, character_id, language, voice_id, voice_provider,
                   supported_models_json, voice_approval_status, is_active
            FROM voice_profiles
            WHERE voice_provider='google_gemini_tts' AND is_active=1
            ORDER BY voice_profile_id;
            """
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        models = json.loads(r["supported_models_json"] or "[]")
        out.append({
            "voice_profile_id": r["voice_profile_id"],
            "role": r["role"],
            "character_id": r["character_id"] or "narrator",
            "language": r["language"],
            "voice_id": r["voice_id"],
            "provider": r["voice_provider"],
            "registered_compatible_models": [m for m in models if m in ALLOWED_GEMINI_TTS_MODELS],
            "approval_status": r["voice_approval_status"],
        })
    return out


def select_voice_compatible_model(
    voice_row: dict[str, Any],
    *,
    live_available_models: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Select highest-priority Gemini TTS model compatible with voice+language metadata."""
    registered = [
        m
        for m in (voice_row.get("registered_compatible_models") or voice_row.get("supported_models") or [])
        if m in ALLOWED_GEMINI_TTS_MODELS
    ]
    if live_available_models is not None:
        live_candidates = [m for m in registered if m in live_available_models]
        selected = live_candidates[0] if live_candidates else None
        fallback_models = live_candidates[1:]
        live_verified = selected is not None
    else:
        selected = registered[0] if registered else None
        fallback_models = registered[1:]
        live_verified = False

    return {
        "voice_profile_id": voice_row.get("voice_profile_id"),
        "character_id": voice_row.get("character_id", "narrator"),
        "language": voice_row.get("language"),
        "voice_id": voice_row.get("voice_id"),
        "selected_model": selected,
        "fallback_models": fallback_models,
        "registered_compatible_models": registered,
        "live_api_availability_verified": live_verified,
        "provider": "google_gemini_tts",
    }


def build_controlled_live_verification_plan(
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Build deterministic zero-spend 5-request verification plan with two-pass budget reservation."""
    api_configured = False
    text_model = None
    max_tokens = None
    cfg_error = None
    try:
        st = load_settings()
        api_configured = bool(st.gemini_api_key)
        text_model = st.gemini_model
        max_tokens = st.max_output_tokens
    except Exception as exc:
        cfg_error = str(exc)

    voice_rows = _fetch_active_gemini_voice_rows(db_path=db_path)
    by_id = {v["voice_profile_id"]: v for v in voice_rows}
    compatibility_matrix = [select_voice_compatible_model(v) for v in voice_rows]

    sample_specs = [
        ("tts_sample_en", "narrator_gemini_en", "en", "Good morning friends, the sunlit forest path awaits."),
        ("tts_sample_en", "gajju_gemini_en", "en", "Let us walk kindly together."),
        ("tts_sample_te", "chikki_gemini_te", "te", "శుభోదయం మిత్రమా, ఈ అడవి దారి ఎంతో అందంగా ఉంది."),
        ("tts_sample_te", "koko_gemini_te", "te", "రండి, మనమంతా కలిసి ఆనందంగా నడుద్దాం!"),
    ]
    planned_requests: list[dict[str, Any]] = [
        {
            "step": 1,
            "step_id": "text_analysis_ping",
            "kind": "text_analysis_ping",
            "model": text_model or "gemini-3.5-flash-lite",
            "live_model_verified": False,
            "estimated_calls": 1,
            "purpose": "Verify live structured JSON scene analysis output matching schema.",
        }
    ]
    for idx, (kind, vpid, lang, text) in enumerate(sample_specs, start=2):
        vrow = by_id[vpid]
        sel = select_voice_compatible_model(vrow)
        planned_requests.append({
            "step": idx,
            "step_id": vpid,
            "kind": kind,
            "voice_profile_id": vpid,
            "character_id": vrow["character_id"],
            "voice_id": vrow["voice_id"],
            "language": lang,
            "preferred_model": sel["selected_model"],
            "compatible_models": sel["registered_compatible_models"],
            "fallback_models": sel["fallback_models"],
            "live_model_verified": False,
            "estimated_calls": 1,
            "text": text,
        })

    return {
        "schema_version": "1.1",
        "generated_at": utc_now_iso(),
        "executed": False,
        "api_key_configured": api_configured,
        "configuration_error": cfg_error,
        "text_model": text_model or "gemini-3.5-flash-lite",
        "max_output_tokens": max_tokens or 4096,
        "max_total_generation_attempts": MAX_CONTROLLED_LIVE_ATTEMPTS,
        "budget_scheduling_policy": "two_pass_reserve_one_initial_attempt_per_outstanding_task",
        "retries_and_fallbacks_count_toward_budget": True,
        "authorization_required": "api_authorized=True AND confirm_live_api=True",
        "free_tier_policy": {
            "billing_enabled": False,
            "require_free_tier_confirmation": True,
            "block_when_free_tier_unverified": True,
            "edge_tts_fallback_allowed": False,
        },
        "live_model_availability_assumption": "none_assumed_until_probed_live",
        "voice_compatibility_matrix": compatibility_matrix,
        "planned_requests_count": len(planned_requests),
        "planned_requests": planned_requests,
        "prepared_cli_command": (
            ".venv\\Scripts\\python.exe -m storytoon.automation.gemini_live_verifier "
            "verify-live --api-authorized --confirm-live-api --confirm-free-tier --max-attempts 5"
        ),
        "dry_plan_cli_command": (
            ".venv\\Scripts\\python.exe -m storytoon.automation.gemini_live_verifier plan"
        ),
    }


def _compute_wav_peak_abs(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    if not raw:
        return 0.0
    samples = struct.unpack(f"<{len(raw) // 2}h", raw)
    return round(max(abs(s) for s in samples) / 32768.0, 4)


def validate_synthesized_gemini_sample(
    wav_path: Path,
    *,
    expected_voice_id: str,
    expected_language: str,
    expected_text: str,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Validate audio properties & metadata strictly while requiring human listening review."""
    issues: list[str] = []
    if str(metadata.get("provider") or "") != "google_gemini_tts":
        issues.append(f"Expected provider google_gemini_tts, got {metadata.get('provider')!r}")
    if str(metadata.get("voice_id") or "").lower() != expected_voice_id.lower():
        issues.append(f"Voice mismatch: {metadata.get('voice_id')!r} != {expected_voice_id!r}")
    if str(metadata.get("language") or "").lower() != expected_language.lower():
        issues.append(f"Language mismatch: {metadata.get('language')!r} != {expected_language!r}")
    if sanitize_spoken_text(str(metadata.get("spoken_text") or "")) != sanitize_spoken_text(expected_text):
        issues.append("Spoken dialogue text in metadata does not preserve expected text verbatim.")

    chk = inspect_wav_integrity(wav_path)
    peak = _compute_wav_peak_abs(wav_path) if wav_path.is_file() and chk.get("valid") else 0.0
    clipped = peak > 0.99
    if not chk.get("valid"):
        issues.append(f"Invalid decoded audio: {chk.get('reason')}")
    elif clipped:
        issues.append(f"Audio clipping detected (peak={peak:.4f} > 0.99)")

    return {
        "valid": len(issues) == 0,
        "issues": issues,
        "voice_id": expected_voice_id,
        "language": expected_language,
        "spoken_text_preserved": sanitize_spoken_text(str(metadata.get("spoken_text") or "")) == sanitize_spoken_text(expected_text),
        "duration_seconds": chk.get("duration_seconds"),
        "sample_rate": chk.get("sample_rate", 48000 if chk.get("valid") else None),
        "rms": chk.get("rms"),
        "peak_abs": peak,
        "clipped": clipped,
        "silent": not chk.get("valid") and "silent" in str(chk.get("reason", "")),
        "sha256_wav": chk.get("sha256"),
        "listening_review_required": True,
        "pronunciation_human_reviewed": False,
        "voice_quality_human_reviewed": False,
    }


def _probe_live_models(genai_client: Any) -> set[str]:
    """Query models.list() (zero generation cost) to verify currently live model names."""
    available: set[str] = set()
    for m in genai_client.models.list():
        raw_name = str(getattr(m, "name", "") or "")
        short = raw_name.split("/")[-1]
        if short:
            available.add(short)
    return available


def _resolve_existing_path(raw_path: str | None, fallback: Path) -> Path:
    if not raw_path:
        return fallback
    p = Path(raw_path)
    if p.is_file():
        return p
    if not p.is_absolute():
        cand = ROOT / p
        if cand.is_file():
            return cand
    return p


def _normalize_legacy_error_info(err: dict[str, Any] | None) -> dict[str, Any] | None:
    """Re-evaluate legacy error records that misclassified FFmpeg exit 4294967283 as HTTP 429."""
    if not err:
        return None
    msg = str(err.get("message") or "")
    low = msg.lower()
    if err.get("is_local"):
        return err
    if "ffmpeg" in low or "returned non-zero exit status 4294967283" in low:
        fake_rc = 4294967283 if "4294967283" in low else err.get("code")
        is_locked, is_perm = _is_ffmpeg_lock_or_permission_failure(
            int(fake_rc) if isinstance(fake_rc, int) else None,
            msg,
        )
        return {
            **err,
            "code": fake_rc,
            "signed_code": _signed_exit_code(fake_rc if isinstance(fake_rc, int) else None),
            "category": "ffmpeg_subprocess_failure",
            "detail_category": "locked_output_file" if is_locked else ("windows_permission_denied" if is_perm else "ffmpeg_subprocess_failure"),
            "source": "local_ffmpeg",
            "is_local": True,
            "retryable": False,
            "try_fallback_model": False,
            "local_retryable": True,
        }
    return err


def _effective_api_tried_models(st_rec: dict[str, Any]) -> set[str]:
    """Only treat models as tried/failed when the Gemini API itself rejected them, not on local FFmpeg errors."""
    attempts = st_rec.get("attempts") or []
    if attempts:
        api_failed: set[str] = set()
        for att in attempts:
            if att.get("status") != "failed":
                continue
            err_norm = _normalize_legacy_error_info(att.get("error"))
            if err_norm and err_norm.get("is_local"):
                continue
            if att.get("model"):
                api_failed.add(str(att["model"]))
        return api_failed
    err_norm = _normalize_legacy_error_info(st_rec.get("last_error"))
    if err_norm and err_norm.get("is_local"):
        return set()
    return set(st_rec.get("tried_models", []))


def _try_recover_step_from_raw(
    st_rec: dict[str, Any],
    *,
    out_p: Path,
    allow_versioned_fallback: bool = True,
) -> dict[str, Any]:
    """Attempt local audio recovery from persisted raw WAV + provenance JSON with ZERO Gemini API calls."""
    sid = st_rec["step_id"]
    raw_wav_p = _resolve_existing_path(st_rec.get("raw_wav_path"), out_p / f"{sid}.raw.wav")
    raw_meta_p = _resolve_existing_path(st_rec.get("raw_meta_path"), out_p / f"{sid}.raw.json")
    if not raw_wav_p.is_file() or not raw_meta_p.is_file():
        return {"step_id": sid, "recovered": False, "reason": "raw_audio_or_provenance_missing", "raw_wav_found": raw_wav_p.is_file(), "raw_meta_found": raw_meta_p.is_file()}

    raw_meta = json.loads(raw_meta_p.read_text(encoding="utf-8"))
    raw_chk = inspect_wav_integrity(raw_wav_p)
    if not raw_chk.get("valid"):
        return {"step_id": sid, "recovered": False, "reason": f"invalid_raw_wav:{raw_chk.get('reason')}", "raw_wav_found": True, "raw_meta_found": True}
    if raw_meta.get("raw_wav_sha256") != raw_chk.get("sha256"):
        return {"step_id": sid, "recovered": False, "reason": "raw_sha256_mismatch", "raw_wav_found": True, "raw_meta_found": True}
    if str(raw_meta.get("voice_id") or "").lower() != str(st_rec["voice_id"]).lower() or str(raw_meta.get("language") or "").lower() != str(st_rec["language"]).lower():
        return {"step_id": sid, "recovered": False, "reason": "raw_metadata_mismatch", "raw_wav_found": True, "raw_meta_found": True}
    if sanitize_spoken_text(str(raw_meta.get("spoken_text") or "")) != sanitize_spoken_text(st_rec["text"]):
        return {"step_id": sid, "recovered": False, "reason": "raw_spoken_text_mismatch", "raw_wav_found": True, "raw_meta_found": True}

    wav_p = out_p / f"{sid}.wav"
    mp3_p = out_p / f"{sid}.mp3"
    meta_p = out_p / f"{sid}.json"
    trans = transcode_audio_safely(
        None,
        wav_p,
        mp3_p,
        raw_save_path=raw_wav_p,
        meta_path=meta_p,
        preserve_raw=True,
        allow_versioned_fallback=allow_versioned_fallback,
        max_local_retries=2,
    )
    eff_wav: Path = trans["wav_path"]
    eff_mp3: Path = trans["mp3_path"]
    eff_meta: Path = trans["meta_path"] or meta_p
    model_used = str(raw_meta.get("model_used") or st_rec.get("model_used") or st_rec.get("preferred_model") or "")
    sample_meta = {
        "provider": "google_gemini_tts",
        "model_used": model_used,
        "voice_profile_id": st_rec["voice_profile_id"],
        "voice_id": st_rec["voice_id"],
        "language": st_rec["language"],
        "spoken_text": st_rec["text"],
        "duration_seconds": trans["duration_seconds"],
        "rms": trans["rms"],
        "wav_sha256": compute_sha256(eff_wav),
        "raw_wav_path": raw_wav_p.as_posix(),
        "raw_wav_sha256": raw_chk["sha256"],
        "recovered_from_raw": True,
        "output_fallback_used": bool(trans["fallback_used"]),
        "generated_at": raw_meta.get("generated_at") or utc_now_iso(),
    }
    _save_json(eff_meta, sample_meta)
    val = validate_synthesized_gemini_sample(
        eff_wav,
        expected_voice_id=st_rec["voice_id"],
        expected_language=st_rec["language"],
        expected_text=st_rec["text"],
        metadata=sample_meta,
    )
    if not val["valid"]:
        return {"step_id": sid, "recovered": False, "reason": f"recovered_validation_failed:{val['issues']}", "raw_wav_found": True, "raw_meta_found": True}

    st_rec["status"] = "completed"
    st_rec["model_used"] = model_used
    st_rec["wav_path"] = eff_wav.as_posix()
    st_rec["mp3_path"] = eff_mp3.as_posix()
    st_rec["meta_path"] = eff_meta.as_posix()
    st_rec["metadata"] = sample_meta
    st_rec["validation"] = val
    st_rec["last_error"] = None
    st_rec["recovered_from_raw"] = True
    st_rec["reused_on_resume"] = True
    st_rec["requires_new_api_call"] = False
    st_rec.setdefault("attempts", []).append({
        "attempt_index": 0,
        "pass": "local_raw_recovery",
        "model": model_used,
        "status": "succeeded",
        "api_calls_used": 0,
        "timestamp": utc_now_iso(),
    })
    return {
        "step_id": sid,
        "recovered": True,
        "api_calls_used": 0,
        "wav_path": eff_wav.as_posix(),
        "fallback_used": bool(trans["fallback_used"]),
    }


def inspect_existing_live_output_dir(
    out_dir: Path,
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Audit previously generated WAVs, raw files, and checkpoint state inside live output dir."""
    plan = build_controlled_live_verification_plan(db_path=db_path)
    ckpt_p = out_dir / "live_verification_checkpoint.json"
    ckpt_data = json.loads(ckpt_p.read_text(encoding="utf-8")) if ckpt_p.is_file() else None
    ckpt_steps = ckpt_data.get("steps", {}) if ckpt_data else {}
    step_files: list[dict[str, Any]] = []
    for st in plan["planned_requests"][1:]:
        vpid = st["voice_profile_id"]
        st_rec = ckpt_steps.get(vpid, {})
        wav_p = _resolve_existing_path(st_rec.get("wav_path"), out_dir / f"{vpid}.wav")
        meta_p = _resolve_existing_path(st_rec.get("meta_path"), out_dir / f"{vpid}.json")
        raw_wav_p = _resolve_existing_path(st_rec.get("raw_wav_path"), out_dir / f"{vpid}.raw.wav")
        raw_meta_p = _resolve_existing_path(st_rec.get("raw_meta_path"), out_dir / f"{vpid}.raw.json")
        if wav_p.is_file():
            chk = inspect_wav_integrity(wav_p)
            has_meta = meta_p.is_file()
            meta = json.loads(meta_p.read_text(encoding="utf-8")) if has_meta else None
            val = (
                validate_synthesized_gemini_sample(
                    wav_p,
                    expected_voice_id=st["voice_id"],
                    expected_language=st["language"],
                    expected_text=st["text"],
                    metadata=meta,
                )
                if meta
                else None
            )
            step_files.append({
                "voice_profile_id": vpid,
                "wav_path": wav_p.as_posix(),
                "wav_valid": bool(chk.get("valid")),
                "duration_seconds": chk.get("duration_seconds"),
                "sample_rate": chk.get("sample_rate"),
                "rms": chk.get("rms"),
                "sha256": chk.get("sha256"),
                "has_provenance_metadata": has_meta,
                "model_used": meta.get("model_used") if meta else None,
                "verified_for_resume": bool(val and val["valid"] and meta.get("wav_sha256") == chk.get("sha256")),
                "raw_wav_found": raw_wav_p.is_file(),
                "raw_meta_found": raw_meta_p.is_file(),
            })
        else:
            step_files.append({
                "voice_profile_id": vpid,
                "wav_path": None,
                "wav_valid": False,
                "has_provenance_metadata": False,
                "verified_for_resume": False,
                "raw_wav_found": raw_wav_p.is_file(),
                "raw_meta_found": raw_meta_p.is_file(),
            })

    completed_ids: list[str] = []
    outstanding_ids: list[str] = []
    if ckpt_data:
        loaded = _load_or_init_live_checkpoint(ckpt_p, plan=plan, out_dir=out_dir, resume=True)
        for sid, rec in sorted(loaded.get("steps", {}).items(), key=lambda kv: int(kv[1].get("step", 0))):
            if rec.get("status") == "completed":
                completed_ids.append(sid)
            else:
                outstanding_ids.append(sid)

    return {
        "out_dir": out_dir.as_posix(),
        "checkpoint_exists": ckpt_p.is_file(),
        "checkpoint_summary": {
            "status": ckpt_data.get("status"),
            "updated_at": ckpt_data.get("updated_at"),
            "total_attempts_historical": ckpt_data.get("total_attempts_historical"),
            "completed_steps_verified_for_resume": completed_ids,
            "outstanding_steps": outstanding_ids,
            "remaining_api_requests_required": len(outstanding_ids),
        }
        if ckpt_data
        else None,
        "tts_files": step_files,
    }


def attempt_local_raw_recovery(
    out_dir: Path,
    *,
    allow_versioned_fallback: bool = True,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Attempt zero-API-cost local recovery for unfinished steps using existing raw WAV + provenance."""
    plan = build_controlled_live_verification_plan(db_path=db_path)
    ckpt_p = out_dir / "live_verification_checkpoint.json"
    if not ckpt_p.is_file():
        return {
            "out_dir": out_dir.as_posix(),
            "checkpoint_exists": False,
            "recovered_steps": [],
            "unrecovered_steps": [],
            "api_calls_used": 0,
        }

    ckpt = _load_or_init_live_checkpoint(ckpt_p, plan=plan, out_dir=out_dir, resume=True)
    recovered: list[dict[str, Any]] = []
    unrecovered: list[dict[str, Any]] = []
    for st_rec in sorted(ckpt.get("steps", {}).values(), key=lambda s: int(s.get("step", 0))):
        if st_rec.get("status") == "completed" or st_rec.get("kind") == "text_analysis_ping":
            continue
        res = _try_recover_step_from_raw(st_rec, out_p=out_dir, allow_versioned_fallback=allow_versioned_fallback)
        if res.get("recovered"):
            recovered.append(res)
        else:
            unrecovered.append({**res, "requires_fresh_api_call": True})

    if recovered:
        rem = [s for s in ckpt["steps"].values() if s.get("status") != "completed"]
        ckpt["status"] = "completed_all_verified" if not rem else "partial_with_failures"
        ckpt["updated_at"] = utc_now_iso()
        _save_json(ckpt_p, ckpt)

    return {
        "out_dir": out_dir.as_posix(),
        "checkpoint_exists": True,
        "recovered_steps": recovered,
        "unrecovered_steps": unrecovered,
        "api_calls_used": 0,
    }


def _save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _load_or_init_live_checkpoint(
    ckpt_path: Path,
    *,
    plan: dict[str, Any],
    out_dir: Path,
    resume: bool,
) -> dict[str, Any]:
    if resume and ckpt_path.is_file():
        ckpt = json.loads(ckpt_path.read_text(encoding="utf-8"))
        # Re-validate cached/previous TTS files on disk so deleted/corrupted WAVs get re-queued cleanly!
        for st_rec in ckpt.get("steps", {}).values():
            if st_rec.get("kind") == "text_analysis_ping":
                if st_rec.get("status") == "completed" and st_rec.get("text_analysis_valid"):
                    st_rec["reused_on_resume"] = True
                else:
                    st_rec["status"] = "pending"
            else:
                if st_rec.get("status") == "completed":
                    meta_p = _resolve_existing_path(st_rec.get("meta_path"), out_dir / f"{st_rec['step_id']}.json")
                    wav_p = _resolve_existing_path(st_rec.get("wav_path"), out_dir / f"{st_rec['step_id']}.wav")
                    ok = False
                    if wav_p.is_file() and meta_p.is_file():
                        meta = json.loads(meta_p.read_text(encoding="utf-8"))
                        val = validate_synthesized_gemini_sample(
                            wav_p,
                            expected_voice_id=st_rec["voice_id"],
                            expected_language=st_rec["language"],
                            expected_text=st_rec["text"],
                            metadata=meta,
                        )
                        if val["valid"] and meta.get("wav_sha256") == val["sha256_wav"]:
                            st_rec["validation"] = val
                            st_rec["metadata"] = meta
                            st_rec["reused_on_resume"] = True
                            ok = True
                    if not ok:
                        st_rec["status"] = "pending"
                        st_rec["reused_on_resume"] = False
                else:
                    # Normalize legacy misclassified FFmpeg failures so primary model isn't wrongly skipped on resume
                    if st_rec.get("last_error"):
                        st_rec["last_error"] = _normalize_legacy_error_info(st_rec.get("last_error"))
                    st_rec["tried_models"] = [
                        m for m in (st_rec.get("tried_models") or [])
                        if m in _effective_api_tried_models(st_rec)
                    ]
        return ckpt

    steps_map: dict[str, Any] = {}
    for st in plan["planned_requests"]:
        sid = st["step_id"]
        steps_map[sid] = {
            **st,
            "status": "pending",
            "reused_on_resume": False,
            "attempts": [],
            "tried_models": [],
            "model_used": None,
            "wav_path": None,
            "mp3_path": None,
            "meta_path": None,
            "metadata": None,
            "validation": None,
            "text_analysis_valid": False,
            "text_analysis_payload": None,
            "last_error": None,
        }
    return {
        "schema_version": "1.1",
        "created_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
        "status": "initialized",
        "total_attempts_historical": 0,
        "steps": steps_map,
    }


def _build_verification_report(
    *,
    ckpt: dict[str, Any],
    attempts_this_run: int,
    max_total_attempts: int,
    budget_exhausted: bool,
    live_models: set[str] | None,
    ckpt_path: Path,
    report_path: Path,
) -> dict[str, Any]:
    steps_ordered = sorted(ckpt["steps"].values(), key=lambda s: int(s["step"]))
    completed = [s for s in steps_ordered if s["status"] == "completed"]
    failed = [s for s in steps_ordered if s["status"] == "failed"]
    unexecuted = [s for s in steps_ordered if s["status"] in ("pending", "skipped_budget_exhausted")]

    all_done = len(completed) == len(steps_ordered) and not failed and not unexecuted
    overall_status = (
        "completed_all_verified"
        if all_done
        else ("partial_budget_exhausted" if budget_exhausted else ("partial_with_failures" if failed else "partial"))
    )

    tts_samples = [
        {"metadata": s["metadata"], "validation": s["validation"], "reused_on_resume": s.get("reused_on_resume", False)}
        for s in steps_ordered
        if s["kind"] != "text_analysis_ping" and s["status"] == "completed" and s.get("validation")
    ]
    text_step = ckpt["steps"].get("text_analysis_ping", {})

    report = {
        "schema_version": "1.1",
        "generated_at": utc_now_iso(),
        "executed": attempts_this_run > 0,
        "status": overall_status,
        "all_verified": all_done,
        "budget_exhausted": budget_exhausted,
        "attempts_used": attempts_this_run,
        "max_total_attempts": max_total_attempts,
        "total_attempts_historical": ckpt.get("total_attempts_historical", attempts_this_run),
        "live_models_probed": sorted(live_models) if live_models is not None else None,
        "text_analysis_valid": bool(text_step.get("status") == "completed" and text_step.get("text_analysis_valid")),
        "completed_steps": [s["step_id"] for s in completed],
        "failed_steps": [
            {"step_id": s["step_id"], "last_error": s.get("last_error"), "attempts": s.get("attempts", [])}
            for s in failed
        ],
        "unexecuted_steps": [
            {"step_id": s["step_id"], "status": s["status"], "reason": "attempt_budget_exhausted" if budget_exhausted else "pending"}
            for s in unexecuted
        ],
        "tts_samples": tts_samples,
        "listening_review_required": True,
        "checkpoint_path": ckpt_path.as_posix(),
        "report_path": report_path.as_posix(),
    }
    return report


def execute_controlled_live_verification(
    *,
    api_authorized: bool = False,
    confirm_live_api: bool = False,
    free_tier_verified: bool = False,
    max_total_attempts: int = MAX_CONTROLLED_LIVE_ATTEMPTS,
    resume: bool = True,
    allow_versioned_fallback: bool = True,
    out_dir: Path | None = None,
    mock_genai_client: Any | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Resumable two-pass live verification (<= 5 attempts/run) saving raw audio + provenance before FFmpeg."""
    if max_total_attempts < 1 or max_total_attempts > MAX_CONTROLLED_LIVE_ATTEMPTS:
        raise AttemptBudgetExceededError(
            f"max_total_attempts must be between 1 and {MAX_CONTROLLED_LIVE_ATTEMPTS}, got {max_total_attempts}."
        )
    if not api_authorized or not confirm_live_api:
        raise LiveVerificationBlockedError(
            "Live Gemini verification blocked: requires both api_authorized=True and confirm_live_api=True."
        )
    if not free_tier_verified:
        raise LiveVerificationBlockedError(
            "Live Gemini verification blocked: free-tier availability must be verified (--confirm-free-tier) without billing."
        )

    plan = build_controlled_live_verification_plan(db_path=db_path)
    out_p = Path(out_dir) if out_dir else (ROOT / "output" / "automation_phase9b_live_check")
    out_p.mkdir(parents=True, exist_ok=True)
    ckpt_path = out_p / "live_verification_checkpoint.json"
    report_path = out_p / "live_verification_report.json"

    if mock_genai_client is None:
        settings = load_settings()
        from google import genai
        from google.genai import types as gtypes

        client = genai.Client(api_key=settings.gemini_api_key, http_options={"api_version": "v1beta"})
        types_mod = gtypes
    else:
        client = mock_genai_client
        types_mod = None
        settings = Settings(gemini_api_key="MOCK_TEST_KEY", gemini_model=plan["text_model"])

    live_models: set[str] | None = None
    if hasattr(client, "models") and hasattr(client.models, "list"):
        live_models = _probe_live_models(client)
        if plan["text_model"] not in live_models:
            raise LiveVerificationBlockedError(
                f"Configured text model '{plan['text_model']}' is not listed as available in live API ({sorted(live_models)})."
            )

    ckpt = _load_or_init_live_checkpoint(ckpt_path, plan=plan, out_dir=out_p, resume=resume)
    attempts_used = 0
    budget_exhausted = False

    # Task 3/4: Attempt zero-API local recovery first for any unfinished step that already saved valid raw audio!
    ordered_steps_pre = sorted(ckpt["steps"].values(), key=lambda s: int(s["step"]))
    local_recovered_any = False
    for st_rec in ordered_steps_pre:
        if st_rec.get("status") != "completed" and st_rec.get("kind") != "text_analysis_ping":
            rec_res = _try_recover_step_from_raw(
                st_rec,
                out_p=out_p,
                allow_versioned_fallback=allow_versioned_fallback,
            )
            if rec_res.get("recovered"):
                local_recovered_any = True
    if local_recovered_any:
        ckpt["updated_at"] = utc_now_iso()
        _save_json(ckpt_path, ckpt)

    def _attempt_step_once(st_rec: dict[str, Any], *, pass_label: str) -> bool:
        """Execute at most ONE API generation attempt for `st_rec`, persisting result immediately."""
        nonlocal attempts_used, budget_exhausted
        if attempts_used >= max_total_attempts:
            budget_exhausted = True
            return False

        if st_rec["kind"] == "text_analysis_ping":
            model_name = st_rec["model"]
            attempts_used += 1
            ckpt["total_attempts_historical"] = int(ckpt.get("total_attempts_historical", 0)) + 1
            try:
                text_client = GeminiScriptClient(settings=settings, client=client)
                text_payload = text_client.analyze_story(
                    "Return strict JSON matching schema.",
                    "Scene 1 in forest_pathway_v2: Gajju greets Chikki warmly.",
                )
                st_rec["status"] = "completed"
                st_rec["model_used"] = model_name
                st_rec["text_analysis_valid"] = isinstance(text_payload, dict)
                st_rec["text_analysis_payload"] = text_payload
                st_rec["last_error"] = None
                st_rec["attempts"].append({
                    "attempt_index": attempts_used,
                    "pass": pass_label,
                    "model": model_name,
                    "status": "succeeded",
                    "timestamp": utc_now_iso(),
                })
                ckpt["updated_at"] = utc_now_iso()
                _save_json(ckpt_path, ckpt)
                return True
            except Exception as exc:  # noqa: BLE001
                err_info = classify_gemini_error(exc)
                st_rec["status"] = "failed"
                st_rec["last_error"] = err_info
                st_rec["attempts"].append({
                    "attempt_index": attempts_used,
                    "pass": pass_label,
                    "model": model_name,
                    "status": "failed",
                    "error": err_info,
                    "timestamp": utc_now_iso(),
                })
                ckpt["updated_at"] = utc_now_iso()
                _save_json(ckpt_path, ckpt)
                return False

        # Voice sample step: choose next compatible untried (or retryable) model
        cand_info = select_voice_compatible_model(
            {
                "voice_profile_id": st_rec["voice_profile_id"],
                "character_id": st_rec["character_id"],
                "language": st_rec["language"],
                "voice_id": st_rec["voice_id"],
                "registered_compatible_models": st_rec["compatible_models"],
            },
            live_available_models=live_models,
        )
        all_candidates = [m for m in ([cand_info["selected_model"]] + cand_info["fallback_models"]) if m]
        if not all_candidates:
            st_rec["status"] = "failed"
            st_rec["last_error"] = {"category": "model_unavailable", "retryable": False, "message": "No compatible live Gemini TTS model."}
            _save_json(ckpt_path, ckpt)
            return False

        tried = _effective_api_tried_models(st_rec)
        untried = [m for m in all_candidates if m not in tried]
        if untried:
            mname = untried[0]
        elif (st_rec.get("last_error") or {}).get("retryable") and not (st_rec.get("last_error") or {}).get("is_local"):
            mname = all_candidates[0]
        else:
            return False

        if mname not in ALLOWED_GEMINI_TTS_MODELS:
            raise UnsupportedTTSProviderError(f"Disallowed model: {mname}")

        wav_p = out_p / f"{st_rec['step_id']}.wav"
        mp3_p = out_p / f"{st_rec['step_id']}.mp3"
        meta_p = out_p / f"{st_rec['step_id']}.json"

        # Pre-API file accessibility check: never spend Gemini quota when destination is strictly locked!
        try:
            resolve_safe_output_triplet(wav_p, mp3_p, meta_p, allow_versioned_fallback=allow_versioned_fallback)
        except Exception as pre_exc:  # noqa: BLE001
            err_info = classify_gemini_error(pre_exc)
            st_rec["status"] = "failed"
            st_rec["last_error"] = err_info
            st_rec["requires_new_api_call"] = False
            st_rec["attempts"].append({
                "attempt_index": 0,
                "pass": pass_label,
                "model": mname,
                "status": "failed_precheck",
                "error": err_info,
                "api_calls_used": 0,
                "timestamp": utc_now_iso(),
            })
            ckpt["updated_at"] = utc_now_iso()
            _save_json(ckpt_path, ckpt)
            return False

        attempts_used += 1
        ckpt["total_attempts_historical"] = int(ckpt.get("total_attempts_historical", 0)) + 1

        try:
            if types_mod is not None:
                part = (
                    types_mod.Part(text=st_rec["text"], speech_metadata=types_mod.SpeechMetadata(style=f"Clear {st_rec['language']} children's voice"))
                    if mname in SPEECH_METADATA_CAPABLE_MODELS
                    else types_mod.Part(text=st_rec["text"])
                )
                cfg = types_mod.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types_mod.SpeechConfig(
                        voice_config=types_mod.VoiceConfig(
                            prebuilt_voice_config=types_mod.PrebuiltVoiceConfig(voice_name=st_rec["voice_id"])
                        )
                    ),
                )
                resp = client.models.generate_content(
                    model=mname,
                    contents=[types_mod.Content(parts=[part])],
                    config=cfg,
                )
            else:
                resp = client.models.generate_content(
                    model=mname,
                    contents=st_rec["text"],
                    config={"voice_name": st_rec["voice_id"], "language": st_rec["language"]},
                )
            inline = resp.candidates[0].content.parts[0].inline_data
            raw_bytes = _inline_audio_to_wav_bytes(inline.data, getattr(inline, "mime_type", None))
        except Exception as exc:  # noqa: BLE001
            err_info = classify_gemini_error(exc)
            if not err_info.get("is_local") and mname not in st_rec.get("tried_models", []):
                st_rec.setdefault("tried_models", []).append(mname)
            st_rec["status"] = "failed"
            st_rec["last_error"] = err_info
            st_rec["attempts"].append({
                "attempt_index": attempts_used,
                "pass": pass_label,
                "model": mname,
                "status": "failed",
                "error": err_info,
                "timestamp": utc_now_iso(),
            })
            ckpt["updated_at"] = utc_now_iso()
            _save_json(ckpt_path, ckpt)
            return False

        # API returned audio -> preserve raw audio + request provenance BEFORE normalization!
        raw_wav_p = out_p / f"{st_rec['step_id']}.raw.wav"
        raw_meta_p = out_p / f"{st_rec['step_id']}.raw.json"
        gen_ts = utc_now_iso()
        try:
            raw_info = save_raw_audio_with_provenance(
                raw_bytes,
                raw_wav_p,
                provenance={
                    "provider": "google_gemini_tts",
                    "model_used": mname,
                    "voice_profile_id": st_rec["voice_profile_id"],
                    "voice_id": st_rec["voice_id"],
                    "language": st_rec["language"],
                    "spoken_text": st_rec["text"],
                    "generated_at": gen_ts,
                },
                raw_meta_path=raw_meta_p,
            )
            st_rec["raw_wav_path"] = raw_wav_p.as_posix()
            st_rec["raw_meta_path"] = raw_meta_p.as_posix()
            st_rec["raw_wav_sha256"] = raw_info["raw_wav_sha256"]
            st_rec["raw_audio_saved"] = True
            st_rec["model_used"] = mname
            st_rec["requires_new_api_call"] = False
            ckpt["updated_at"] = utc_now_iso()
            _save_json(ckpt_path, ckpt)

            trans = transcode_audio_safely(
                raw_bytes,
                wav_p,
                mp3_p,
                raw_save_path=raw_wav_p,
                meta_path=meta_p,
                preserve_raw=True,
                allow_versioned_fallback=allow_versioned_fallback,
                max_local_retries=2,
            )
            eff_wav: Path = trans["wav_path"]
            eff_mp3: Path = trans["mp3_path"]
            eff_meta: Path = trans["meta_path"] or meta_p
            sample_meta = {
                "provider": "google_gemini_tts",
                "model_used": mname,
                "voice_profile_id": st_rec["voice_profile_id"],
                "voice_id": st_rec["voice_id"],
                "language": st_rec["language"],
                "spoken_text": st_rec["text"],
                "duration_seconds": trans["duration_seconds"],
                "rms": trans["rms"],
                "wav_sha256": compute_sha256(eff_wav),
                "raw_wav_path": raw_wav_p.as_posix(),
                "raw_wav_sha256": raw_info["raw_wav_sha256"],
                "output_fallback_used": bool(trans["fallback_used"]),
                "generated_at": gen_ts,
            }
            _save_json(eff_meta, sample_meta)
            val = validate_synthesized_gemini_sample(
                eff_wav,
                expected_voice_id=st_rec["voice_id"],
                expected_language=st_rec["language"],
                expected_text=st_rec["text"],
                metadata=sample_meta,
            )

            st_rec["status"] = "completed"
            st_rec["model_used"] = mname
            st_rec["wav_path"] = eff_wav.as_posix()
            st_rec["mp3_path"] = eff_mp3.as_posix()
            st_rec["meta_path"] = eff_meta.as_posix()
            st_rec["metadata"] = sample_meta
            st_rec["validation"] = val
            st_rec["last_error"] = None
            st_rec["requires_new_api_call"] = False
            st_rec["attempts"].append({
                "attempt_index": attempts_used,
                "pass": pass_label,
                "model": mname,
                "status": "succeeded",
                "output_fallback_used": bool(trans["fallback_used"]),
                "timestamp": utc_now_iso(),
            })
            ckpt["updated_at"] = utc_now_iso()
            _save_json(ckpt_path, ckpt)
            return True
        except Exception as local_exc:  # noqa: BLE001
            err_info = classify_gemini_error(local_exc)
            st_rec["status"] = "failed"
            st_rec["last_error"] = err_info
            # Raw audio + provenance already saved on disk -> local recovery needs ZERO new Gemini API requests!
            st_rec["requires_new_api_call"] = not bool(st_rec.get("raw_audio_saved"))
            st_rec["attempts"].append({
                "attempt_index": attempts_used,
                "pass": pass_label,
                "model": mname,
                "status": "failed_local_processing",
                "api_succeeded": True,
                "raw_audio_saved": bool(st_rec.get("raw_audio_saved")),
                "error": err_info,
                "timestamp": utc_now_iso(),
            })
            ckpt["updated_at"] = utc_now_iso()
            _save_json(ckpt_path, ckpt)
            return False

    ordered_steps = sorted(ckpt["steps"].values(), key=lambda s: int(s["step"]))

    # Pass 1 (Task 4): Reserve 1 initial attempt for EVERY outstanding pending/failed task so early retries cannot starve later tasks!
    outstanding = [s for s in ordered_steps if s["status"] != "completed"]
    for st_rec in outstanding:
        if attempts_used >= max_total_attempts:
            budget_exhausted = True
            break
        _attempt_step_once(st_rec, pass_label="pass_1_initial")

    # Pass 2: Spend remaining attempt budget cleanly on recoverable failed tasks (fallback model or transient retry)
    while attempts_used < max_total_attempts:
        progressed = False
        for st_rec in ordered_steps:
            if attempts_used >= max_total_attempts:
                budget_exhausted = True
                break
            if st_rec["status"] != "failed":
                continue
            err_cat = (st_rec.get("last_error") or {})
            if err_cat.get("is_local") or st_rec.get("raw_audio_saved"):
                # Never retry Gemini API or trigger model fallback for local FFmpeg/locking failures!
                continue
            if not err_cat.get("retryable") and not err_cat.get("try_fallback_model"):
                continue
            before_att = attempts_used
            _attempt_step_once(st_rec, pass_label="pass_2_fallback_retry")
            if attempts_used > before_att:
                progressed = True
                if attempts_used >= max_total_attempts:
                    break
        if not progressed:
            break

    # Mark any still-pending/failed steps honestly if budget ceiling ended execution
    remaining_unfinished = [s for s in ordered_steps if s["status"] != "completed"]
    if remaining_unfinished and attempts_used >= max_total_attempts:
        budget_exhausted = True
        for s in remaining_unfinished:
            if s["status"] == "pending":
                s["status"] = "skipped_budget_exhausted"

    ckpt["status"] = "completed_all_verified" if not remaining_unfinished else (
        "partial_budget_exhausted" if budget_exhausted else "partial_with_failures"
    )
    ckpt["updated_at"] = utc_now_iso()
    _save_json(ckpt_path, ckpt)

    report = _build_verification_report(
        ckpt=ckpt,
        attempts_this_run=attempts_used,
        max_total_attempts=max_total_attempts,
        budget_exhausted=budget_exhausted,
        live_models=live_models,
        ckpt_path=ckpt_path,
        report_path=report_path,
    )
    _save_json(report_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m storytoon.automation.gemini_live_verifier")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan", help="Display bounded 5-call live verification plan without calling live APIs.")

    p_inspect = sub.add_parser("inspect", help="Inspect existing live output artifacts without calling live APIs.")
    p_inspect.add_argument("--out-dir", default="output/automation_phase9b_live_check")

    p_recover = sub.add_parser("recover-local", help="Attempt zero-API local recovery from preserved raw audio + provenance.")
    p_recover.add_argument("--out-dir", default="output/automation_phase9b_live_check")

    p_live = sub.add_parser("verify-live", help="Execute resumable bounded 5-call live Gemini verification.")
    p_live.add_argument("--api-authorized", action="store_true")
    p_live.add_argument("--confirm-live-api", action="store_true")
    p_live.add_argument("--confirm-free-tier", action="store_true")
    p_live.add_argument("--max-attempts", type=int, default=MAX_CONTROLLED_LIVE_ATTEMPTS)
    p_live.add_argument("--no-resume", action="store_true")
    p_live.add_argument("--out-dir", default="output/automation_phase9b_live_check")

    args = parser.parse_args(argv)
    if args.command == "plan":
        print(json.dumps(build_controlled_live_verification_plan(), indent=2, ensure_ascii=False))
        return EXIT_ALL_VERIFIED
    if args.command == "inspect":
        print(json.dumps(inspect_existing_live_output_dir(Path(args.out_dir)), indent=2, ensure_ascii=False))
        return EXIT_ALL_VERIFIED
    if args.command == "recover-local":
        print(json.dumps(attempt_local_raw_recovery(Path(args.out_dir)), indent=2, ensure_ascii=False))
        return EXIT_ALL_VERIFIED
    if args.command == "verify-live":
        try:
            res = execute_controlled_live_verification(
                api_authorized=args.api_authorized,
                confirm_live_api=args.confirm_live_api,
                free_tier_verified=args.confirm_free_tier,
                max_total_attempts=args.max_attempts,
                resume=not args.no_resume,
                out_dir=Path(args.out_dir),
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return EXIT_ALL_VERIFIED if res["all_verified"] else EXIT_PARTIAL_BUDGET_OR_FAILED
        except (LiveVerificationBlockedError, AttemptBudgetExceededError) as exc:
            print(json.dumps({"executed": False, "blocked": True, "error": str(exc)}, indent=2))
            return EXIT_BLOCKED_OR_ERROR
    return EXIT_ALL_VERIFIED


if __name__ == "__main__":
    raise SystemExit(main())
