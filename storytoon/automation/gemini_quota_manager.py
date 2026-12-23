"""Persistent Quota Manager, Rate-Limit Scheduler & Generic Model Allocation Planner (Phase 10E)."""

from __future__ import annotations

import contextlib
import json
import math
import re
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from storytoon.asset_database import DEFAULT_DB_PATH, get_connection
from storytoon.backend.migrations import DEFAULT_PHASE10E_QUOTA_LIMITS, apply_phase10e_migrations
from storytoon.gemini_tts_provider import (
    ALLOWED_GEMINI_TTS_MODELS,
    SPEECH_METADATA_CAPABLE_MODELS,
    LocalAudioProcessingError,
    LockedOutputFileError,
)

try:
    GEMINI_QUOTA_TZ = ZoneInfo("America/Los_Angeles")
    GEMINI_QUOTA_TZ_LABEL = "America/Los_Angeles (Pacific Time)"
except ZoneInfoNotFoundError:  # pragma: no cover
    GEMINI_QUOTA_TZ = timezone(timedelta(hours=-8))
    GEMINI_QUOTA_TZ_LABEL = "UTC-08:00 (Pacific Time fallback)"


class QuotaError(RuntimeError):
    """Base error for quota exhaustion, budget depletion, or wait cancellation."""


class JobBudgetExhaustedError(QuotaError):
    """Raised before dispatch when job.api_attempts_used reaches job.max_api_budget."""


class QuotaWaitCancelledError(QuotaError):
    """Raised cleanly when user cancels a job while waiting on RPM/TPM cooldown."""


class ModelDailyQuotaExhaustedError(QuotaError):
    """Raised when a specific Gemini TTS model has exhausted its conservative or provider RPD limit."""

    def __init__(
        self,
        message: str,
        *,
        model_id: str,
        quota_day_pt: str,
        next_eligible_retry_iso: str,
        category: str = "daily_quota_exhausted",
    ) -> None:
        super().__init__(message)
        self.model_id = model_id
        self.quota_day_pt = quota_day_pt
        self.next_eligible_retry_iso = next_eligible_retry_iso
        self.category = category


def get_quota_day_pt(epoch_s: float) -> str:
    """Return YYYY-MM-DD in documented Google AI Studio daily reset timezone (Pacific Time)."""
    return datetime.fromtimestamp(float(epoch_s), tz=GEMINI_QUOTA_TZ).strftime("%Y-%m-%d")


def get_next_daily_reset_pt(epoch_s: float) -> tuple[float, str]:
    """Return (epoch_seconds, UTC ISO-8601) for next midnight in America/Los_Angeles."""
    cur_pt = datetime.fromtimestamp(float(epoch_s), tz=GEMINI_QUOTA_TZ)
    next_midnight_pt = (cur_pt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    next_utc = next_midnight_pt.astimezone(timezone.utc)
    return next_utc.timestamp(), next_utc.isoformat()


def estimate_turn_tokens(
    spoken_text: str,
    *,
    style_direction: str = "",
    use_speech_metadata: bool = False,
) -> int:
    """Conservative input + TTS audio token estimate for TPM window enforcement."""
    text = str(spoken_text or "")
    non_ascii = sum(1 for ch in text if ord(ch) > 127)
    ascii_chars = max(0, len(text) - non_ascii)
    input_tokens = math.ceil(non_ascii * 1.6 + ascii_chars * 0.35)
    if use_speech_metadata and style_direction:
        input_tokens += math.ceil(len(style_direction) * 0.32)
    est_audio_seconds = max(1.8, len(text) / 11.5)
    output_audio_tokens = math.ceil(est_audio_seconds * 32.0)
    return max(60, input_tokens + output_audio_tokens + 20)


def _parse_retry_delay_seconds(exc: Exception) -> float | None:
    """Extract RetryInfo.retryDelay or Retry-After duration in seconds when present."""
    headers = getattr(exc, "headers", None)
    if isinstance(headers, dict):
        for k, v in headers.items():
            if str(k).lower() == "retry-after":
                try:
                    return max(0.0, float(str(v).strip()))
                except ValueError:
                    pass

    details = getattr(exc, "details", None)
    if details:
        blob = json.dumps(details, default=str) if not isinstance(details, str) else details
        m_det = re.search(r"retryDelay[\"'\s:=]+(\d+(?:\.\d+)?)s?", blob, re.IGNORECASE)
        if m_det:
            return max(0.0, float(m_det.group(1)))

    msg = str(exc)
    for pat in (
        r"retryDelay[\"'\s:=]+(\d+(?:\.\d+)?)s?",
        r"retry\s+(?:in|after)\s+(\d+(?:\.\d+)?)\s*(?:s|sec|seconds)\b",
        r"Retry-After\s*[:=]\s*(\d+(?:\.\d+)?)",
    ):
        m = re.search(pat, msg, re.IGNORECASE)
        if m:
            return max(0.0, float(m.group(1)))
    return None


def classify_tts_api_error(exc: Exception) -> dict[str, Any]:
    """Classify Google Gemini TTS exceptions cleanly (local vs network vs 429 RPM/TPM vs 429 RPD vs 503)."""
    msg = str(exc)
    low = msg.lower()

    if isinstance(exc, (LockedOutputFileError, LocalAudioProcessingError)):
        return {
            "category": getattr(exc, "category", "local_audio_processing_failure"),
            "http_status": None,
            "is_local": True,
            "retryable": False,
            "is_daily_quota": False,
            "retry_delay_seconds": None,
            "message": msg,
        }
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return {
            "category": "network_error",
            "http_status": None,
            "is_local": False,
            "retryable": True,
            "is_daily_quota": False,
            "retry_delay_seconds": None,
            "message": msg,
        }
    if isinstance(exc, OSError):
        if any(tok in low for tok in ("timed out", "connection", "network", "dns", "name resolution", "reset by peer")):
            return {
                "category": "network_error",
                "http_status": None,
                "is_local": False,
                "retryable": True,
                "is_daily_quota": False,
                "retry_delay_seconds": None,
                "message": msg,
            }
        return {
            "category": "local_filesystem_error",
            "http_status": None,
            "is_local": True,
            "retryable": False,
            "is_daily_quota": False,
            "retry_delay_seconds": None,
            "message": msg,
        }

    raw_code = getattr(exc, "code", None)
    if raw_code is None:
        raw_code = getattr(exc, "status_code", None)
    http_status: int | None = None
    if isinstance(raw_code, int) and 400 <= raw_code <= 599:
        http_status = raw_code
    elif isinstance(raw_code, str) and raw_code.isdigit() and 400 <= int(raw_code) <= 599:
        http_status = int(raw_code)
    if http_status is None:
        m_http = re.search(r"\b(?:http|status(?:\s+code)?)\s*[:=]?\s*(400|401|403|404|429|500|502|503|504)\b", low)
        if m_http:
            http_status = int(m_http.group(1))

    api_status = str(getattr(exc, "status", "") or "").strip().upper()
    retry_delay = _parse_retry_delay_seconds(exc)
    details_blob = ""
    details = getattr(exc, "details", None)
    if details:
        details_blob = (json.dumps(details, default=str) if not isinstance(details, str) else details).lower()
    combined = f"{low} {details_blob}"

    if http_status in (401, 403) or api_status in ("UNAUTHENTICATED", "PERMISSION_DENIED"):
        return {
            "category": "auth_error",
            "http_status": http_status or 403,
            "is_local": False,
            "retryable": False,
            "is_daily_quota": False,
            "retry_delay_seconds": None,
            "message": msg,
        }

    if http_status == 404 or api_status == "NOT_FOUND" or "was not found" in combined:
        return {
            "category": "model_unavailable",
            "http_status": http_status or 404,
            "is_local": False,
            "retryable": False,
            "is_daily_quota": False,
            "retry_delay_seconds": None,
            "message": msg,
        }

    # Distinguish temporary RPM/TPM 429 vs explicit Daily RPD exhaustion (do NOT classify all free-tier 429s as daily!)
    if http_status == 429 or api_status == "RESOURCE_EXHAUSTED" or "rate limit" in combined or "quota" in combined:
        explicit_daily = (
            "perday" in combined
            or "per_day" in combined
            or "requestsperday" in combined
            or "daily quota" in combined
            or "daily limit" in combined
            or (retry_delay is not None and retry_delay >= 3600.0)
        )
        return {
            "category": "daily_quota_exhausted" if explicit_daily else "rate_limit_429",
            "http_status": http_status or 429,
            "is_local": False,
            "retryable": not explicit_daily,
            "is_daily_quota": explicit_daily,
            "retry_delay_seconds": retry_delay,
            "message": msg,
        }

    if http_status in (500, 502, 503, 504) or api_status in ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED") or "service unavailable" in combined or "temporarily unavailable" in combined:
        return {
            "category": "unavailable_503",
            "http_status": http_status or 503,
            "is_local": False,
            "retryable": True,
            "is_daily_quota": False,
            "retry_delay_seconds": retry_delay,
            "message": msg,
        }

    return {
        "category": "api_error",
        "http_status": http_status,
        "is_local": False,
        "retryable": False,
        "is_daily_quota": False,
        "retry_delay_seconds": retry_delay,
        "message": msg,
    }


class GeminiQuotaManager:
    """SQLite-backed concurrency-safe RPM / TPM / RPD ledger, reservation engine, and interruptible pacer."""

    def __init__(
        self,
        db_path: Path | str = DEFAULT_DB_PATH,
        *,
        project_scope: str = "default",
        time_fn: Callable[[], float] = time.time,
        sleep_fn: Callable[[float], None] = time.sleep,
        default_headroom_rpd: int = 0,
    ) -> None:
        self.db_path = Path(db_path)
        self.project_scope = project_scope
        self.time_fn = time_fn
        self.sleep_fn = sleep_fn
        self.default_headroom_rpd = max(0, int(default_headroom_rpd))
        self._lock = threading.RLock()
        apply_phase10e_migrations(self.db_path, create_backup_if_unapplied=False)

    def _iso_from_epoch(self, epoch_s: float) -> str:
        return datetime.fromtimestamp(float(epoch_s), tz=timezone.utc).isoformat()

    def set_model_limit(
        self,
        model_id: str,
        *,
        rpm_limit: int | None = None,
        tpm_limit: int | None = None,
        rpd_limit: int | None = None,
        headroom_rpd: int | None = None,
        min_interval_seconds: float | None = None,
        enabled: bool | None = None,
    ) -> None:
        limits = self.get_model_limits()
        cur = limits.get(model_id, {
            "rpm_limit": 3,
            "tpm_limit": 10000,
            "rpd_limit": 10,
            "headroom_rpd": self.default_headroom_rpd,
            "min_interval_seconds": 21.0,
            "enabled": 1,
            "notes": "",
        })
        now_iso = self._iso_from_epoch(self.time_fn())
        with self._lock, get_connection(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO gemini_quota_limits (
                    project_scope, model_id, rpm_limit, tpm_limit, rpd_limit,
                    headroom_rpd, min_interval_seconds, enabled, notes, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_scope, model_id) DO UPDATE SET
                    rpm_limit=excluded.rpm_limit,
                    tpm_limit=excluded.tpm_limit,
                    rpd_limit=excluded.rpd_limit,
                    headroom_rpd=excluded.headroom_rpd,
                    min_interval_seconds=excluded.min_interval_seconds,
                    enabled=excluded.enabled,
                    updated_at=excluded.updated_at;
                """,
                (
                    self.project_scope,
                    model_id,
                    int(rpm_limit if rpm_limit is not None else cur["rpm_limit"]),
                    int(tpm_limit if tpm_limit is not None else cur["tpm_limit"]),
                    int(rpd_limit if rpd_limit is not None else cur["rpd_limit"]),
                    int(headroom_rpd if headroom_rpd is not None else cur["headroom_rpd"]),
                    float(min_interval_seconds if min_interval_seconds is not None else cur["min_interval_seconds"]),
                    1 if (enabled if enabled is not None else cur.get("enabled", 1)) else 0,
                    str(cur.get("notes") or ""),
                    now_iso,
                ),
            )

    def get_model_limits(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {
            item["model_id"]: dict(item, enabled=1) for item in DEFAULT_PHASE10E_QUOTA_LIMITS
        }
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM gemini_quota_limits WHERE project_scope = ? ORDER BY model_id;",
                (self.project_scope,),
            ).fetchall()
        for r in rows:
            out[r["model_id"]] = dict(r)
        return out

    def get_quota_snapshot(self, *, headroom_override: int | None = None) -> dict[str, Any]:
        now = float(self.time_fn())
        day_pt = get_quota_day_pt(now)
        reset_epoch, reset_iso = get_next_daily_reset_pt(now)
        win_start = now - 60.0
        limits = self.get_model_limits()
        models_out: dict[str, dict[str, Any]] = {}

        with get_connection(self.db_path) as conn:
            for mid in ALLOWED_GEMINI_TTS_MODELS:
                cfg = limits.get(mid, {"rpm_limit": 3, "tpm_limit": 10000, "rpd_limit": 10, "headroom_rpd": 0, "min_interval_seconds": 21.0, "enabled": 1})
                headroom = max(
                    0,
                    int(headroom_override if headroom_override is not None else (cfg.get("headroom_rpd") or self.default_headroom_rpd)),
                )
                rpd_limit = int(cfg["rpd_limit"])
                eff_rpd = max(0, rpd_limit - headroom)
                daily_row = conn.execute(
                    """
                    SELECT * FROM gemini_model_daily_state
                    WHERE project_scope = ? AND model_id = ? AND quota_day_pt = ?;
                    """,
                    (self.project_scope, mid, day_pt),
                ).fetchone()
                local_reserved = int(daily_row["local_reserved_count"]) if daily_row else 0
                local_succeeded = int(daily_row["local_succeeded_count"]) if daily_row else 0
                prov_exhausted = bool(daily_row and int(daily_row["provider_daily_exhausted"]) == 1)
                cooldown_until = float(daily_row["provider_cooldown_until_epoch"]) if daily_row else 0.0
                next_retry_iso = (
                    reset_iso
                    if prov_exhausted
                    else (self._iso_from_epoch(cooldown_until) if cooldown_until > now else None)
                )

                recent_rows = conn.execute(
                    """
                    SELECT requested_at_epoch, estimated_tokens
                    FROM gemini_api_request_ledger
                    WHERE project_scope = ? AND model_id = ? AND requested_at_epoch > ?
                      AND status NOT IN ('local_error')
                    ORDER BY requested_at_epoch ASC;
                    """,
                    (self.project_scope, mid, win_start),
                ).fetchall()
                rolling_rpm_used = len(recent_rows)
                rolling_tpm_used = sum(int(rr["estimated_tokens"] or 0) for rr in recent_rows)
                est_remaining_rpd = 0 if prov_exhausted else max(0, eff_rpd - local_reserved)

                models_out[mid] = {
                    "model_id": mid,
                    "enabled": bool(int(cfg.get("enabled", 1))),
                    "rpm_limit": int(cfg["rpm_limit"]),
                    "tpm_limit": int(cfg["tpm_limit"]),
                    "rpd_limit": rpd_limit,
                    "headroom_rpd": headroom,
                    "effective_rpd_limit": eff_rpd,
                    "min_interval_seconds": float(cfg["min_interval_seconds"]),
                    "local_requests_today": local_reserved,
                    "local_succeeded_today": local_succeeded,
                    "local_estimated_remaining_rpd": est_remaining_rpd,
                    "rolling_rpm_used": rolling_rpm_used,
                    "rolling_tpm_used": rolling_tpm_used,
                    "provider_daily_exhausted": prov_exhausted,
                    "provider_cooldown_active": cooldown_until > now,
                    "next_eligible_retry_iso": next_retry_iso,
                    "last_error_category": daily_row["last_error_category"] if daily_row else None,
                    "last_error_message": daily_row["last_error_message"] if daily_row else None,
                    "availability_source": "provider_confirmed_exhausted" if prov_exhausted else "local_estimate_unconfirmed_remote",
                }

        return {
            "project_scope": self.project_scope,
            "quota_day_pt": day_pt,
            "quota_timezone": GEMINI_QUOTA_TZ_LABEL,
            "next_daily_reset_utc": reset_iso,
            "next_daily_reset_epoch": reset_epoch,
            "notice": (
                "Local tracked counts reflect requests dispatched through this StoryToon database. "
                "Zero local usage does NOT guarantee remote Google AI Studio quota remains if external tools used the same project."
            ),
            "models": models_out,
        }

    def check_model_daily_available(self, model_id: str, *, headroom_override: int | None = None) -> tuple[bool, dict[str, Any]]:
        snap = self.get_quota_snapshot(headroom_override=headroom_override)
        m = snap["models"].get(model_id)
        if not m or not m["enabled"]:
            return False, {"reason": "model_disabled_or_unknown", "next_eligible_retry_iso": snap["next_daily_reset_utc"]}
        if m["provider_daily_exhausted"]:
            return False, {
                "reason": "provider_daily_quota_exhausted",
                "next_eligible_retry_iso": snap["next_daily_reset_utc"],
            }
        if m["local_estimated_remaining_rpd"] <= 0:
            return False, {
                "reason": "local_rpd_limit_or_headroom_reached",
                "next_eligible_retry_iso": snap["next_daily_reset_utc"],
            }
        return True, m

    def _compute_wait_seconds_locked(
        self,
        conn: sqlite3.Connection,
        *,
        model_id: str,
        estimated_tokens: int,
        now: float,
        headroom_override: int | None = None,
    ) -> dict[str, Any]:
        day_pt = get_quota_day_pt(now)
        _, reset_iso = get_next_daily_reset_pt(now)
        limits = self.get_model_limits()
        cfg = limits.get(model_id, {"rpm_limit": 3, "tpm_limit": 10000, "rpd_limit": 10, "headroom_rpd": 0, "min_interval_seconds": 21.0, "enabled": 1})
        if not int(cfg.get("enabled", 1)):
            raise ModelDailyQuotaExhaustedError(
                f"Model '{model_id}' is disabled in quota configuration.",
                model_id=model_id,
                quota_day_pt=day_pt,
                next_eligible_retry_iso=reset_iso,
                category="model_disabled",
            )

        headroom = max(0, int(headroom_override if headroom_override is not None else (cfg.get("headroom_rpd") or self.default_headroom_rpd)))
        eff_rpd = max(0, int(cfg["rpd_limit"]) - headroom)

        daily_row = conn.execute(
            """
            SELECT * FROM gemini_model_daily_state
            WHERE project_scope = ? AND model_id = ? AND quota_day_pt = ?;
            """,
            (self.project_scope, model_id, day_pt),
        ).fetchone()
        local_reserved = int(daily_row["local_reserved_count"]) if daily_row else 0
        if daily_row and int(daily_row["provider_daily_exhausted"]) == 1:
            raise ModelDailyQuotaExhaustedError(
                f"Provider reported daily quota exhausted for '{model_id}' on PT day {day_pt}. Resets at {reset_iso}.",
                model_id=model_id,
                quota_day_pt=day_pt,
                next_eligible_retry_iso=reset_iso,
                category="daily_quota_exhausted",
            )
        if local_reserved >= eff_rpd:
            raise ModelDailyQuotaExhaustedError(
                f"Local tracked RPD limit ({local_reserved}/{eff_rpd}, rpd={cfg['rpd_limit']}, headroom={headroom}) reached for '{model_id}' on PT day {day_pt}. Resets at {reset_iso}.",
                model_id=model_id,
                quota_day_pt=day_pt,
                next_eligible_retry_iso=reset_iso,
                category="local_rpd_limit_reached",
            )

        cooldown_until = float(daily_row["provider_cooldown_until_epoch"]) if daily_row else 0.0
        wait_cooldown = max(0.0, cooldown_until - now)

        win_start = now - 60.0
        recent = conn.execute(
            """
            SELECT requested_at_epoch, estimated_tokens
            FROM gemini_api_request_ledger
            WHERE project_scope = ? AND model_id = ? AND requested_at_epoch > ?
              AND status NOT IN ('local_error')
            ORDER BY requested_at_epoch ASC;
            """,
            (self.project_scope, model_id, win_start),
        ).fetchall()

        min_interval = float(cfg["min_interval_seconds"])
        wait_interval = 0.0
        if recent and min_interval > 0.0:
            last_epoch = float(recent[-1]["requested_at_epoch"])
            wait_interval = max(0.0, (last_epoch + min_interval) - now)

        rpm_limit = int(cfg["rpm_limit"])
        wait_rpm = 0.0
        if len(recent) >= rpm_limit:
            oldest_blocking = float(recent[len(recent) - rpm_limit]["requested_at_epoch"])
            wait_rpm = max(0.0, (oldest_blocking + 60.05) - now)

        tpm_limit = int(cfg["tpm_limit"])
        rolling_tokens = sum(int(r["estimated_tokens"] or 0) for r in recent)
        wait_tpm = 0.0
        if recent and (rolling_tokens + estimated_tokens > tpm_limit):
            acc = rolling_tokens
            for rr in recent:
                acc -= int(rr["estimated_tokens"] or 0)
                if acc + estimated_tokens <= tpm_limit:
                    wait_tpm = max(0.0, (float(rr["requested_at_epoch"]) + 60.05) - now)
                    break
            else:
                wait_tpm = max(0.0, (float(recent[-1]["requested_at_epoch"]) + 60.05) - now)

        total_wait = max(wait_cooldown, wait_interval, wait_rpm, wait_tpm)
        reason = None
        if total_wait > 0:
            if wait_tpm == total_wait:
                reason = "tpm_window"
            elif wait_cooldown == total_wait:
                reason = "provider_retry_cooldown"
            elif wait_rpm == total_wait:
                reason = "rpm_window"
            else:
                reason = "rpm_min_interval"
        return {
            "wait_seconds": total_wait,
            "wait_reason": reason,
            "quota_day_pt": day_pt,
            "next_reset_iso": reset_iso,
        }

    def _sleep_interruptibly(
        self,
        seconds: float,
        *,
        job_id: str | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> None:
        remaining = max(0.0, float(seconds))
        while remaining > 0:
            if cancel_check and cancel_check():
                raise QuotaWaitCancelledError("Cancelled while waiting for Gemini API rate limit.")
            if job_id:
                with get_connection(self.db_path) as conn:
                    r = conn.execute(
                        "SELECT cancel_requested FROM generation_jobs WHERE job_id = ?;",
                        (job_id,),
                    ).fetchone()
                if r and int(r["cancel_requested"]) == 1:
                    raise QuotaWaitCancelledError(f"Job '{job_id}' cancelled while waiting for Gemini rate limit.")
            chunk = min(0.5, remaining)
            self.sleep_fn(chunk)
            remaining -= chunk

    def reserve_attempt(
        self,
        *,
        model_id: str,
        estimated_tokens: int,
        job_id: str | None = None,
        story_id: str | None = None,
        voice_profile_id: str | None = None,
        voice_id: str | None = None,
        character_id: str | None = None,
        turn_id: str | None = None,
        cache_key: str | None = None,
        max_api_budget: int | None = None,
        headroom_override: int | None = None,
        cancel_check: Callable[[], bool] | None = None,
        max_wait_seconds: float | None = 90.0,
    ) -> dict[str, Any]:
        """Atomically enforce job budget, RPM, TPM & RPD and reserve 1 attempt in SQLite BEFORE dispatch."""
        waited_total = 0.0
        while True:
            with self._lock:
                conn = sqlite3.connect(str(self.db_path), isolation_level=None, timeout=15.0)
                conn.row_factory = sqlite3.Row
                try:
                    conn.execute("PRAGMA foreign_keys = ON;")
                    conn.execute("BEGIN IMMEDIATE;")
                    now = float(self.time_fn())

                    if cancel_check and cancel_check():
                        conn.execute("ROLLBACK;")
                        raise QuotaWaitCancelledError("Cancelled before reserving Gemini request.")

                    if job_id:
                        jrow = conn.execute(
                            "SELECT api_attempts_used, max_api_budget, cancel_requested FROM generation_jobs WHERE job_id = ?;",
                            (job_id,),
                        ).fetchone()
                        if jrow:
                            if int(jrow["cancel_requested"]) == 1:
                                conn.execute("ROLLBACK;")
                                raise QuotaWaitCancelledError(f"Job '{job_id}' cancellation requested before API call.")
                            eff_budget = int(max_api_budget if max_api_budget is not None else jrow["max_api_budget"])
                            used = int(jrow["api_attempts_used"])
                            if eff_budget <= 0 or used >= eff_budget:
                                conn.execute("ROLLBACK;")
                                raise JobBudgetExhaustedError(
                                    f"Job '{job_id}' reached API attempt budget ({used}/{eff_budget}) before dispatching turn '{turn_id}'."
                                )
                    elif max_api_budget is not None and max_api_budget <= 0:
                        conn.execute("ROLLBACK;")
                        raise JobBudgetExhaustedError("Job max_api_budget (0) exhausted before dispatching Gemini request.")

                    chk = self._compute_wait_seconds_locked(
                        conn,
                        model_id=model_id,
                        estimated_tokens=estimated_tokens,
                        now=now,
                        headroom_override=headroom_override,
                    )
                    wait_s = float(chk["wait_seconds"])
                    if wait_s > 0.001:
                        conn.execute("ROLLBACK;")
                        if max_wait_seconds is not None and wait_s > max_wait_seconds:
                            raise ModelDailyQuotaExhaustedError(
                                f"Required rate-limit cooldown ({wait_s:.1f}s for {chk['wait_reason']}) exceeds max wait.",
                                model_id=model_id,
                                quota_day_pt=chk["quota_day_pt"],
                                next_eligible_retry_iso=self._iso_from_epoch(now + wait_s),
                                category="rate_limit_cooldown",
                            )
                    else:
                        req_id = f"greq_{uuid.uuid4().hex[:16]}"
                        now_iso = self._iso_from_epoch(now)
                        day_pt = chk["quota_day_pt"]
                        conn.execute(
                            """
                            INSERT INTO gemini_api_request_ledger (
                                request_id, job_id, story_id, project_scope, model_id,
                                voice_profile_id, voice_id, character_id, turn_id, cache_key,
                                quota_day_pt, requested_at_epoch, requested_at_iso, estimated_tokens, status
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'reserved');
                            """,
                            (
                                req_id,
                                job_id,
                                story_id,
                                self.project_scope,
                                model_id,
                                voice_profile_id,
                                voice_id,
                                character_id,
                                turn_id,
                                cache_key,
                                day_pt,
                                now,
                                now_iso,
                                int(estimated_tokens),
                            ),
                        )
                        conn.execute(
                            """
                            INSERT INTO gemini_model_daily_state (
                                project_scope, model_id, quota_day_pt, local_reserved_count,
                                local_succeeded_count, provider_daily_exhausted, updated_at
                            ) VALUES (?, ?, ?, 1, 0, 0, ?)
                            ON CONFLICT(project_scope, model_id, quota_day_pt) DO UPDATE SET
                                local_reserved_count = local_reserved_count + 1,
                                updated_at = excluded.updated_at;
                            """,
                            (self.project_scope, model_id, day_pt, now_iso),
                        )
                        if job_id:
                            conn.execute(
                                "UPDATE generation_jobs SET api_attempts_used = api_attempts_used + 1, updated_at = ? WHERE job_id = ?;",
                                (now_iso, job_id),
                            )
                        conn.execute("COMMIT;")
                        return {
                            "request_id": req_id,
                            "model_id": model_id,
                            "quota_day_pt": day_pt,
                            "requested_at_epoch": now,
                            "estimated_tokens": int(estimated_tokens),
                            "waited_seconds": round(waited_total, 3),
                        }
                except Exception:
                    with contextlib.suppress(Exception):
                        conn.execute("ROLLBACK;")
                    raise
                finally:
                    conn.close()

            # Sleep OUTSIDE lock & transaction so cancellation stays responsive
            self._sleep_interruptibly(wait_s, job_id=job_id, cancel_check=cancel_check)
            waited_total += wait_s

    def record_outcome(
        self,
        request_id: str,
        *,
        status: str,
        http_status: int | None = None,
        retry_delay_seconds: float | None = None,
        error_category: str | None = None,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        """Update reserved ledger entry & daily model state cleanly after live call or local failure."""
        now = float(self.time_fn())
        now_iso = self._iso_from_epoch(now)
        _, reset_iso = get_next_daily_reset_pt(now)

        with self._lock:
            conn = sqlite3.connect(str(self.db_path), isolation_level=None, timeout=15.0)
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("BEGIN IMMEDIATE;")
                row = conn.execute(
                    "SELECT model_id, quota_day_pt, project_scope FROM gemini_api_request_ledger WHERE request_id = ?;",
                    (request_id,),
                ).fetchone()
                if not row:
                    conn.execute("ROLLBACK;")
                    return {"updated": False}
                model_id = row["model_id"]
                day_pt = row["quota_day_pt"]
                scope = row["project_scope"]

                conn.execute(
                    """
                    UPDATE gemini_api_request_ledger SET
                        status = ?, http_status = ?, retry_delay_seconds = ?,
                        error_category = ?, error_message = ?, completed_at_iso = ?
                    WHERE request_id = ?;
                    """,
                    (
                        status,
                        http_status,
                        retry_delay_seconds,
                        error_category,
                        (error_message or "")[:500] if error_message else None,
                        now_iso,
                        request_id,
                    ),
                )

                if status == "succeeded":
                    conn.execute(
                        """
                        UPDATE gemini_model_daily_state SET
                            local_succeeded_count = local_succeeded_count + 1,
                            provider_cooldown_until_epoch = 0.0,
                            next_eligible_retry_iso = NULL,
                            last_error_category = NULL,
                            last_error_message = NULL,
                            updated_at = ?
                        WHERE project_scope = ? AND model_id = ? AND quota_day_pt = ?;
                        """,
                        (now_iso, scope, model_id, day_pt),
                    )
                elif status == "daily_quota_exhausted":
                    conn.execute(
                        """
                        UPDATE gemini_model_daily_state SET
                            provider_daily_exhausted = 1,
                            next_eligible_retry_iso = ?,
                            last_error_category = ?,
                            last_error_message = ?,
                            updated_at = ?
                        WHERE project_scope = ? AND model_id = ? AND quota_day_pt = ?;
                        """,
                        (reset_iso, error_category or "daily_quota_exhausted", (error_message or "")[:500], now_iso, scope, model_id, day_pt),
                    )
                elif status in ("rate_limited_429", "unavailable_503", "network_error"):
                    cool_s = float(retry_delay_seconds) if (retry_delay_seconds is not None and retry_delay_seconds > 0) else 21.0
                    cooldown_until = now + cool_s
                    next_iso = self._iso_from_epoch(cooldown_until)
                    conn.execute(
                        """
                        UPDATE gemini_model_daily_state SET
                            provider_cooldown_until_epoch = MAX(provider_cooldown_until_epoch, ?),
                            next_eligible_retry_iso = ?,
                            last_error_category = ?,
                            last_error_message = ?,
                            updated_at = ?
                        WHERE project_scope = ? AND model_id = ? AND quota_day_pt = ?;
                        """,
                        (cooldown_until, next_iso, error_category or status, (error_message or "")[:500], now_iso, scope, model_id, day_pt),
                    )
                conn.execute("COMMIT;")
                return {"updated": True, "model_id": model_id, "quota_day_pt": day_pt, "next_reset_iso": reset_iso}
            finally:
                conn.close()


def plan_story_model_allocation(
    *,
    resolved_scene_plan: dict[str, Any],
    misses_by_speaker: dict[str, int],
    quota_snapshot: dict[str, Any],
    existing_allocation: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Generic constraint-aware 1-model-per-character allocation planner over registered voice compatibility.

    Uses zero hardcoded story IDs or character overrides: computes exact feasible bin-packing across
    eligible Google Gemini TTS models using dialogue misses, SQLite supported_models, voice consistency,
    and available local RPD quota.
    """
    selected_voices = resolved_scene_plan.get("selected_voices", {})
    models_snap = quota_snapshot.get("models", {})

    # Count total turns per speaker (cached + uncached)
    total_turns_by_speaker: dict[str, int] = {}
    for sc in resolved_scene_plan.get("scenes", []):
        for ev in sc.get("dialogue_events", []):
            sp = ev["speaker_id"]
            if sp in selected_voices:
                total_turns_by_speaker[sp] = total_turns_by_speaker.get(sp, 0) + 1

    speakers = sorted(total_turns_by_speaker.keys())
    pinned: dict[str, str] = {}
    candidate_lists: dict[str, list[str]] = {}
    warnings: list[str] = []

    for sp in speakers:
        vinfo = selected_voices[sp]
        raw_compat = list(vinfo.get("supported_models") or vinfo.get("compatible_tts_models") or [])
        compat = [m for m in raw_compat if m in ALLOWED_GEMINI_TTS_MODELS and models_snap.get(m, {}).get("enabled", True)]
        if not compat:
            compat = [m for m in ALLOWED_GEMINI_TTS_MODELS if models_snap.get(m, {}).get("enabled", True)]
        candidate_lists[sp] = compat
        if existing_allocation and existing_allocation.get(sp) in compat:
            pinned[sp] = existing_allocation[sp]

    remaining_rpd: dict[str, int] = {
        mid: int(info.get("local_estimated_remaining_rpd", 0))
        for mid, info in models_snap.items()
    }
    # Subtract pinned allocations first so resume preserves original voice models identically
    for sp, mid in pinned.items():
        remaining_rpd[mid] = remaining_rpd.get(mid, 0) - int(misses_by_speaker.get(sp, 0))

    unpinned = [sp for sp in speakers if sp not in pinned]
    # Order highest-demand / most-constrained speakers first so expressive multi-turn speakers keep primary models
    unpinned.sort(key=lambda sp: (-int(misses_by_speaker.get(sp, 0)), len(candidate_lists[sp]), sp))

    best_assignment: dict[str, str] | None = None
    best_score: tuple[int, int, int] | None = None

    def _backtrack(idx: int, cur_assign: dict[str, str], avail: dict[str, int], weighted_pref_penalty: int) -> None:
        nonlocal best_assignment, best_score
        if idx == len(unpinned):
            min_spare = min(avail.get(m, 0) for m in cur_assign.values()) if cur_assign else 999
            nonzero_bins = sum(1 for m in set(cur_assign.values()))
            # Prefer assignments maximizing spare RPD headroom and minimizing turn-weighted preference deviation
            score = (min_spare, -weighted_pref_penalty, nonzero_bins)
            if best_score is None or score > best_score:
                best_score = score
                best_assignment = dict(cur_assign)
            return

        sp = unpinned[idx]
        need = int(misses_by_speaker.get(sp, 0))
        for rank, mid in enumerate(candidate_lists[sp]):
            if avail.get(mid, 0) >= need:
                cur_assign[sp] = mid
                avail[mid] -= need
                _backtrack(idx + 1, cur_assign, avail, weighted_pref_penalty + rank * max(1, need))
                avail[mid] += need
                del cur_assign[sp]

    _backtrack(0, {}, dict(remaining_rpd), 0)

    feasible_single_session = best_assignment is not None and all(v >= 0 for v in remaining_rpd.values())
    if best_assignment is None:
        # Partial-quota / multi-window fallback: preserve 1 model per character cleanly while spreading across least-loaded models
        best_assignment = {}
        sim_avail = dict(remaining_rpd)
        for sp in unpinned:
            need = int(misses_by_speaker.get(sp, 0))
            choices = sorted(
                enumerate(candidate_lists[sp]),
                key=lambda item: (-max(0, sim_avail.get(item[1], 0)), item[0]),
            )
            chosen = choices[0][1] if choices else ALLOWED_GEMINI_TTS_MODELS[0]
            best_assignment[sp] = chosen
            sim_avail[chosen] = sim_avail.get(chosen, 0) - need
        warnings.append(
            "Uncached turns exceed current local remaining RPD in a single quota window; "
            "job preserves 1 consistent model per character and can pause/resume across daily resets."
        )

    final_map: dict[str, str] = {**pinned, **best_assignment}
    per_character: dict[str, dict[str, Any]] = {}
    per_model_assigned: dict[str, dict[str, Any]] = {}

    for sp in speakers:
        vinfo = selected_voices[sp]
        mid = final_map[sp]
        need = int(misses_by_speaker.get(sp, 0))
        total_sp = int(total_turns_by_speaker.get(sp, 0))
        msnap = models_snap.get(mid, {})
        per_character[sp] = {
            "speaker_id": sp,
            "voice_profile_id": vinfo.get("voice_profile_id"),
            "voice_id": vinfo.get("voice_id"),
            "assigned_model": mid,
            "compatible_models": candidate_lists[sp],
            "total_turns": total_sp,
            "cache_hits": max(0, total_sp - need),
            "cache_misses": need,
            "requests_required": need,
            "pinned_from_checkpoint": sp in pinned,
            "supports_speech_metadata": mid in SPEECH_METADATA_CAPABLE_MODELS,
        }
        entry = per_model_assigned.setdefault(
            mid,
            {
                "model_id": mid,
                "assigned_speakers": [],
                "requests_required": 0,
                "rpm_limit": int(msnap.get("rpm_limit", 3)),
                "tpm_limit": int(msnap.get("tpm_limit", 10000)),
                "rpd_limit": int(msnap.get("rpd_limit", 10)),
                "local_requests_today": int(msnap.get("local_requests_today", 0)),
                "local_estimated_remaining_rpd": int(msnap.get("local_estimated_remaining_rpd", 0)),
                "retry_headroom_after_run": 0,
            },
        )
        entry["assigned_speakers"].append(sp)
        entry["requests_required"] += need
        entry["retry_headroom_after_run"] = entry["local_estimated_remaining_rpd"] - entry["requests_required"]
        if entry["requests_required"] > 0 and entry["retry_headroom_after_run"] == 0:
            warnings.append(
                f"Model '{mid}' uses {entry['requests_required']}/{entry['local_estimated_remaining_rpd']} estimated remaining RPD (0 retry margin if a request fails)."
            )

    return {
        "per_character": final_map,
        "character_details": per_character,
        "per_model_summary": list(per_model_assigned.values()),
        "total_requests_required": sum(int(misses_by_speaker.get(sp, 0)) for sp in speakers),
        "feasible_in_current_window": feasible_single_session,
        "warnings": warnings,
        "quota_day_pt": quota_snapshot.get("quota_day_pt"),
        "next_daily_reset_utc": quota_snapshot.get("next_daily_reset_utc"),
    }
