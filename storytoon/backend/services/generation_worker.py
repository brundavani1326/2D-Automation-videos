"""Persistent single-worker cartoon generation manager with checkpoints, budgets, & cancellation."""

from __future__ import annotations

import json
import queue
import threading
import uuid
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection, utc_now_iso
from storytoon.automation.config_schemas import ScriptApprovalRecord
from storytoon.automation.gemini_quota_manager import (
    GeminiQuotaManager,
    QuotaWaitCancelledError,
    plan_story_model_allocation,
)
from storytoon.automation.human_approval_workflow import DEFAULT_APPROVAL_LEDGER_PATH
from storytoon.automation.production_preflight import run_production_preflight
from storytoon.automation.speech_cache import AUTOMATION_AUDIO_CACHE_DIR
from storytoon.automation.video_export_validator import EXTENDED_REGISTRY_JSON, register_phase8_video_export
from storytoon.automation.video_generation_pipeline import run_script_to_video_pipeline
from storytoon.backend.config import BackendSettings
from storytoon.backend.services.story_analysis_service import (
    analyze_and_persist_story,
    get_latest_persisted_blueprint,
    inspect_story_asset_readiness,
)
from storytoon.story_repository import StoryRepository

STAGE_PROGRESS_PCT: dict[str, tuple[float, float]] = {
    "preflight": (3.0, 8.0),
    "script_input": (10.0, 14.0),
    "script_analysis": (16.0, 20.0),
    "blueprint_validation": (22.0, 26.0),
    "asset_resolution": (28.0, 34.0),
    "capability_validation": (36.0, 40.0),
    "approval_validation": (42.0, 46.0),
    "audio_synthesis": (48.0, 58.0),
    "master_timeline": (60.0, 66.0),
    "scene_rendering": (68.0, 84.0),
    "video_encoding": (86.0, 92.0),
    "final_validation": (94.0, 97.0),
    "export_registration": (98.0, 100.0),
}


class DuplicateJobConflictError(RuntimeError):
    """Raised when an active queued/running job already exists for the same story/mode."""

    def __init__(self, message: str, existing_job_id: str) -> None:
        super().__init__(message)
        self.existing_job_id = existing_job_id


class JobStateTransitionError(ValueError):
    """Raised when resume/cancel is requested in an invalid job state."""


class _JobCancelledSignal(RuntimeError):
    """Internal cooperative signal raised between pipeline stages when cancel_requested=1."""


class SingleGenerationWorker:
    """Single-worker background job executor backed by SQLite `generation_jobs` & `generation_job_events`."""

    def __init__(
        self,
        *,
        settings: BackendSettings | None = None,
        registry_json_path: Path = EXTENDED_REGISTRY_JSON,
        quota_manager: GeminiQuotaManager | None = None,
        mock_genai_client: Any | None = None,
    ) -> None:
        self.settings = settings or BackendSettings.from_env()
        self.registry_json_path = Path(registry_json_path)
        self._quota_manager = quota_manager
        self._mock_genai_client = mock_genai_client
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._active_job_id: str | None = None
        self._done_events: dict[str, threading.Event] = {}

    def _get_quota_manager(self) -> GeminiQuotaManager:
        if self._quota_manager is None:
            self._quota_manager = GeminiQuotaManager(db_path=self.settings.db_path)
        return self._quota_manager

    def get_quota_status(self, *, headroom_rpd: int | None = None) -> dict[str, Any]:
        return self._get_quota_manager().get_quota_snapshot(headroom_override=headroom_rpd)

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @property
    def active_job_id(self) -> str | None:
        with self._lock:
            return self._active_job_id

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop_event.clear()
            self.recover_interrupted_jobs()
            self._thread = threading.Thread(target=self._worker_loop, name="storytoon-gen-worker", daemon=True)
            self._thread.start()

    def stop(self, timeout_s: float = 5.0) -> None:
        self._stop_event.set()
        self._queue.put(None)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout_s)

    def recover_interrupted_jobs(self) -> list[str]:
        """Mark any orphaned `running` jobs from a previous crash as failed/resumable cleanly."""
        now = utc_now_iso()
        recovered: list[str] = []
        with get_connection(self.settings.db_path) as conn:
            rows = conn.execute("SELECT job_id, current_stage, progress_percent FROM generation_jobs WHERE status='running';").fetchall()
            for r in rows:
                jid = r["job_id"]
                recovered.append(jid)
                conn.execute(
                    """
                    UPDATE generation_jobs SET
                        status='failed',
                        error_details=?,
                        updated_at=?
                    WHERE job_id=?;
                    """,
                    ("Interrupted by backend restart; safe to resume from preserved checkpoints.", now, jid),
                )
                conn.execute(
                    """
                    INSERT INTO generation_job_events (job_id, stage, status, progress_percent, message, details_json, created_at)
                    VALUES (?, ?, 'failed', ?, ?, '{}', ?);
                    """,
                    (jid, r["current_stage"], float(r["progress_percent"]), "Recovered orphaned running job after restart.", now),
                )
            # Re-enqueue any queued jobs persisted before shutdown
            q_rows = conn.execute("SELECT job_id FROM generation_jobs WHERE status='queued' ORDER BY created_at ASC;").fetchall()
        for qr in q_rows:
            self._enqueue(qr["job_id"])
        return recovered

    def _enqueue(self, job_id: str) -> None:
        with self._lock:
            self._done_events.setdefault(job_id, threading.Event()).clear()
        self._queue.put(job_id)

    def wait_for_job(self, job_id: str, timeout: float = 30.0) -> dict[str, Any]:
        ev = self._done_events.get(job_id)
        if ev is not None:
            ev.wait(timeout=timeout)
        return self.get_job(job_id)

    def _append_event(
        self,
        *,
        job_id: str,
        stage: str,
        status: str,
        progress_percent: float,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        now = utc_now_iso()
        with get_connection(self.settings.db_path) as conn:
            conn.execute(
                """
                UPDATE generation_jobs SET
                    current_stage = ?,
                    progress_percent = ?,
                    updated_at = ?
                WHERE job_id = ?;
                """,
                (stage, round(max(0.0, min(100.0, float(progress_percent))), 2), now, job_id),
            )
            conn.execute(
                """
                INSERT INTO generation_job_events (job_id, stage, status, progress_percent, message, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    job_id,
                    stage,
                    status,
                    round(max(0.0, min(100.0, float(progress_percent))), 2),
                    message,
                    json.dumps(details or {}, ensure_ascii=False),
                    now,
                ),
            )

    def _is_cancel_requested(self, job_id: str) -> bool:
        with get_connection(self.settings.db_path) as conn:
            row = conn.execute("SELECT cancel_requested FROM generation_jobs WHERE job_id = ?;", (job_id,)).fetchone()
        return bool(row and int(row["cancel_requested"]) == 1)

    def run_preflight(
        self,
        *,
        story_id: str,
        language: str = "en",
        mode: str = "production",
        audio_mode: str = "cached_only",
        api_authorized: bool = False,
        max_api_budget: int | None = None,
        allow_mid_episode_fallback: bool = False,
        headroom_rpd: int | None = None,
        existing_allocation: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Server-side authoritative preflight verifying script approval, DB assets, and per-job API budget."""
        repo = StoryRepository(db_path=self.settings.db_path)
        story = repo.get_story(story_id)
        story_lang = "te" if story["language"] == "te" else "en"
        req_lang = "te" if str(language).strip().lower() == "te" else "en"
        if req_lang != story_lang:
            raise ValueError(
                f"Incompatible language '{req_lang}' for story '{story_id}' (story is registered in '{story_lang}')."
            )
        analysis = analyze_and_persist_story(
            story_id,
            analysis_mode="deterministic",
            api_authorized=False,
            db_path=self.settings.db_path,
            ledger_path=self.settings.ledger_path,
            base_root=self.settings.base_root,
        )
        blueprint = analysis["blueprint"]
        readiness = analysis["asset_readiness"]
        missing_rep = readiness["missing_assets_report"]

        # Always run authoritative production preflight engine too (ignoring any client claims!)
        pf = run_production_preflight(
            blueprint,
            api_authorized=api_authorized,
            db_path=self.settings.db_path,
            ledger_path=self.settings.ledger_path,
            cache_dir=self.settings.speech_cache_dir,
            base_root=self.settings.base_root,
        )

        dialogue_count = sum(len(sc.get("turns", [])) for sc in blueprint.get("scenes", []))
        cache_misses = int(pf["audio_cache_coverage"]["cache_misses"])
        misses_by_speaker = dict(pf["audio_cache_coverage"].get("misses_by_speaker") or {})
        qm = self._get_quota_manager()
        quota_snap = qm.get_quota_snapshot(headroom_override=headroom_rpd)
        allocation = plan_story_model_allocation(
            resolved_scene_plan=readiness["resolved_scene_plan"],
            misses_by_speaker=misses_by_speaker,
            quota_snapshot=quota_snap,
            existing_allocation=existing_allocation,
        )
        recommended_budget = min(
            self.settings.max_per_job_api_budget,
            max(cache_misses * 2, dialogue_count * 2, self.settings.default_per_job_api_budget),
        )
        effective_budget = (
            min(int(max_api_budget), self.settings.max_per_job_api_budget)
            if max_api_budget is not None
            else (recommended_budget if audio_mode in ("authorized_live", "production") else 0)
        )

        blockers: list[dict[str, Any]] = []
        blocked_status: str | None = None

        if mode == "production" and audio_mode == "offline_fixture":
            blockers.append({
                "asset_type": "mode_policy",
                "reason": "offline_fixture audio is strictly forbidden in production mode.",
            })
            blocked_status = "pending_human_approval"

        if missing_rep["has_missing_assets"]:
            for k in ("missing_characters", "missing_backgrounds", "missing_props", "missing_voices"):
                for item in missing_rep[k]:
                    blockers.append({"asset_type": k, "asset_id": item, "reason": f"Missing {k}: {item}"})
            for act in missing_rep["unsupported_actions"]:
                blockers.append({
                    "asset_type": "unsupported_action",
                    "asset_id": f"{act['character_id']}:{act['action']}",
                    "reason": f"Unsupported action '{act['action']}' for {act['character_id']}",
                })
            blocked_status = "blocked_missing_assets"

        if mode == "production" and not readiness["all_assets_approved"]:
            for pa in readiness["pending_approvals"]:
                blockers.append({"asset_type": pa["asset_type"], "asset_id": pa["asset_id"], "reason": pa["reason"]})
            if blocked_status is None:
                blocked_status = "pending_human_approval"

        if audio_mode in ("authorized_live", "production") and cache_misses > 0:
            if not api_authorized:
                blockers.append({
                    "asset_type": "api_authorization",
                    "asset_id": story_id,
                    "reason": f"{cache_misses} dialogue lines require authorized Google Gemini TTS (api_authorized=False).",
                })
                blocked_status = blocked_status or "pending_human_approval"
            elif effective_budget < cache_misses:
                blockers.append({
                    "asset_type": "api_budget",
                    "asset_id": story_id,
                    "reason": f"Per-job max_api_budget ({effective_budget}) is lower than required cache misses ({cache_misses}).",
                })
                blocked_status = blocked_status or "pending_human_approval"

        if audio_mode == "cached_only" and cache_misses > 0:
            blockers.append({
                "asset_type": "speech_cache",
                "asset_id": story_id,
                "reason": f"{cache_misses} dialogue lines are not cached under audio_mode='cached_only'.",
            })
            blocked_status = blocked_status or "blocked_missing_assets"

        ready_to_run = len(blockers) == 0
        return {
            "story_id": story_id,
            "story_version": int(story["story_version"]),
            "language": blueprint["language"],
            "mode": mode,
            "audio_mode": audio_mode,
            "script_checksum": readiness["script_checksum"],
            "ready_to_generate": ready_to_run,
            "blocked_status": blocked_status,
            "blockers": blockers,
            "dialogue_turns_count": dialogue_count,
            "audio_cache_coverage": pf["audio_cache_coverage"],
            "recommended_per_job_api_budget": recommended_budget,
            "effective_per_job_api_budget": effective_budget,
            "quota_report": {
                "quota_day_pt": quota_snap["quota_day_pt"],
                "quota_timezone": quota_snap["quota_timezone"],
                "next_daily_reset_utc": quota_snap["next_daily_reset_utc"],
                "notice": quota_snap["notice"],
                "models": quota_snap["models"],
                "allocation": allocation,
                "allow_mid_episode_fallback": allow_mid_episode_fallback,
            },
            "selected_assets": readiness["selected_assets"],
            "missing_assets_report": missing_rep,
            "pending_approvals": readiness["pending_approvals"],
            "environment": pf["environment"],
            "blueprint_id": analysis["blueprint_id"],
            "blueprint": blueprint,
            "script_approval": readiness["script_approval"],
        }

    def create_job(
        self,
        *,
        story_id: str,
        language: str = "en",
        mode: str = "review",
        audio_mode: str = "cached_only",
        api_authorized: bool = False,
        max_api_budget: int | None = None,
        workers: int = 1,
        max_frames: int | None = None,
        allow_mid_episode_fallback: bool = False,
        headroom_rpd: int | None = None,
    ) -> dict[str, Any]:
        """Validate server gates, persist a generation job & model allocation, and enqueue if eligible."""
        effective_audio_mode = "offline_fixture" if mode == "test_fixture" else audio_mode
        is_test_only = 1 if (mode == "test_fixture" or effective_audio_mode == "offline_fixture") else 0

        pf = self.run_preflight(
            story_id=story_id,
            language=language,
            mode=mode,
            audio_mode=effective_audio_mode,
            api_authorized=api_authorized,
            max_api_budget=max_api_budget,
            allow_mid_episode_fallback=allow_mid_episode_fallback,
            headroom_rpd=headroom_rpd,
        )

        idemp_key = f"{story_id}:{language}:{mode}:{effective_audio_mode}:{pf['script_checksum']}"
        with get_connection(self.settings.db_path) as conn:
            dup = conn.execute(
                """
                SELECT job_id FROM generation_jobs
                WHERE (idempotency_key = ? OR (story_id = ? AND language = ? AND mode = ?))
                  AND status IN ('queued', 'running')
                ORDER BY created_at DESC LIMIT 1;
                """,
                (idemp_key, story_id, language, mode),
            ).fetchone()
            if dup:
                raise DuplicateJobConflictError(
                    f"An active generation job already exists for '{story_id}' ({mode}/{effective_audio_mode}).",
                    existing_job_id=dup["job_id"],
                )

        job_id = f"job_{uuid.uuid4().hex[:12]}"
        job_dir = (self.settings.jobs_output_root / job_id).resolve()
        job_dir.mkdir(parents=True, exist_ok=True)
        base_resolved = self.settings.base_root.resolve()
        rel_out_dir = (
            job_dir.relative_to(base_resolved).as_posix()
            if job_dir.is_relative_to(base_resolved)
            else job_dir.as_posix()
        )
        ckpt_rel = f"{rel_out_dir}/pipeline_state.json"
        now = utc_now_iso()

        initial_status = "queued" if pf["ready_to_generate"] else str(pf["blocked_status"] or "pending_human_approval")
        err_text = None if pf["ready_to_generate"] else "; ".join(b["reason"] for b in pf["blockers"])
        # Save job parameters metadata strictly server-side for deterministic resume
        (job_dir / "job_spec.json").write_text(
            json.dumps(
                {
                    "job_id": job_id,
                    "story_id": story_id,
                    "language": pf["language"],
                    "mode": mode,
                    "audio_mode": effective_audio_mode,
                    "workers": int(workers),
                    "max_frames": max_frames,
                    "is_test_only": bool(is_test_only),
                    "allow_mid_episode_fallback": bool(allow_mid_episode_fallback),
                    "headroom_rpd": headroom_rpd,
                    "allocated_models": pf["quota_report"]["allocation"]["per_character"],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        alloc_obj = pf["quota_report"]["allocation"]
        with get_connection(self.settings.db_path) as conn:
            conn.execute(
                """
                INSERT INTO generation_jobs (
                    job_id, story_id, story_version, approved_script_checksum, language, mode, audio_mode,
                    selected_assets_json, current_stage, progress_percent, status, error_details,
                    output_dir, api_authorized, api_attempts_used, max_api_budget, checkpoint_path,
                    cancel_requested, is_test_only, idempotency_key, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?, ?, ?, 0, ?, ?, 0, ?, ?, ?, ?);
                """,
                (
                    job_id,
                    story_id,
                    pf["story_version"],
                    pf["script_checksum"],
                    pf["language"],
                    mode,
                    effective_audio_mode,
                    json.dumps(pf["selected_assets"], ensure_ascii=False),
                    "queued" if initial_status == "queued" else "preflight",
                    initial_status,
                    err_text,
                    rel_out_dir,
                    1 if api_authorized else 0,
                    int(pf["effective_per_job_api_budget"]),
                    ckpt_rel,
                    is_test_only,
                    idemp_key,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO generation_job_quota_state (
                    job_id, project_scope, allocation_json, completed_turns_count,
                    total_turns_count, completed_turn_ids_json, remaining_turn_ids_json, updated_at
                ) VALUES (?, 'default', ?, ?, ?, '[]', '[]', ?);
                """,
                (
                    job_id,
                    json.dumps(alloc_obj["per_character"], ensure_ascii=False),
                    int(pf["audio_cache_coverage"]["cached_hits"]),
                    int(pf["dialogue_turns_count"]),
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO generation_job_events (job_id, stage, status, progress_percent, message, details_json, created_at)
                VALUES (?, ?, ?, 0.0, ?, ?, ?);
                """,
                (
                    job_id,
                    "preflight",
                    initial_status,
                    "Job queued for worker execution." if initial_status == "queued" else f"Job blocked: {err_text}",
                    json.dumps({"blockers": pf["blockers"], "is_test_only": bool(is_test_only)}, ensure_ascii=False),
                    now,
                ),
            )

        if initial_status == "queued":
            self._enqueue(job_id)
        else:
            with self._lock:
                ev = self._done_events.setdefault(job_id, threading.Event())
                ev.set()
        return self.get_job(job_id)

    def resume_job(
        self,
        job_id: str,
        *,
        api_authorized: bool | None = None,
        max_api_budget: int | None = None,
    ) -> dict[str, Any]:
        """Re-verify approvals/preflight cleanly and re-queue failed, blocked, or cancelled jobs."""
        job = self.get_job(job_id)
        if job["status"] in ("queued", "running", "completed"):
            raise JobStateTransitionError(f"Cannot resume job '{job_id}' in status '{job['status']}'.")
        story = StoryRepository(db_path=self.settings.db_path).get_story(job["story_id"])
        story_lang = "te" if story["language"] == "te" else "en"
        if job["language"] != story_lang:
            raise JobStateTransitionError(
                f"Cannot resume job '{job_id}': job language '{job['language']}' is incompatible with story language '{story_lang}'. "
                f"Cancel this misconfigured job and create a corrected '{story_lang}' job."
            )

        eff_auth = bool(api_authorized) if api_authorized is not None else bool(job["api_authorized"])
        eff_budget = max_api_budget if max_api_budget is not None else int(job["max_api_budget"])
        persisted_alloc = (job.get("quota_state") or {}).get("allocation") or None
        job_dir = (self.settings.base_root / job["output_dir"]).resolve()
        spec_p = job_dir / "job_spec.json"
        spec = json.loads(spec_p.read_text(encoding="utf-8")) if spec_p.is_file() else {}
        pf = self.run_preflight(
            story_id=job["story_id"],
            language=job["language"],
            mode=job["mode"],
            audio_mode=job["audio_mode"],
            api_authorized=eff_auth,
            max_api_budget=eff_budget,
            allow_mid_episode_fallback=bool(spec.get("allow_mid_episode_fallback", False)),
            headroom_rpd=spec.get("headroom_rpd"),
            existing_allocation=persisted_alloc,
        )
        now = utc_now_iso()
        if not pf["ready_to_generate"]:
            err = "; ".join(b["reason"] for b in pf["blockers"])
            new_st = str(pf["blocked_status"] or "pending_human_approval")
            with get_connection(self.settings.db_path) as conn:
                conn.execute(
                    """
                    UPDATE generation_jobs SET
                        status=?, current_stage='preflight', error_details=?, updated_at=?
                    WHERE job_id=?;
                    """,
                    (new_st, err, now, job_id),
                )
            self._append_event(
                job_id=job_id,
                stage="preflight",
                status=new_st,
                progress_percent=float(job["progress_percent"]),
                message=f"Resume still blocked: {err}",
                details={"blockers": pf["blockers"]},
            )
            return self.get_job(job_id)

        with get_connection(self.settings.db_path) as conn:
            conn.execute(
                """
                UPDATE generation_jobs SET
                    status='queued',
                    cancel_requested=0,
                    error_details=NULL,
                    approved_script_checksum=?,
                    selected_assets_json=?,
                    api_authorized=?,
                    max_api_budget=?,
                    updated_at=?
                WHERE job_id=?;
                """,
                (
                    pf["script_checksum"],
                    json.dumps(pf["selected_assets"], ensure_ascii=False),
                    1 if eff_auth else 0,
                    int(pf["effective_per_job_api_budget"]),
                    now,
                    job_id,
                ),
            )
            conn.execute(
                """
                UPDATE generation_job_quota_state SET
                    blocked_model_id=NULL,
                    quota_category=NULL,
                    next_eligible_retry_iso=NULL,
                    pause_reason=NULL,
                    updated_at=?
                WHERE job_id=?;
                """,
                (now, job_id),
            )
        self._append_event(
            job_id=job_id,
            stage="preflight",
            status="queued",
            progress_percent=float(job["progress_percent"]),
            message="Resumed and re-queued from existing checkpoints.",
        )
        self._enqueue(job_id)
        return self.get_job(job_id)

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        """Request cooperative cancellation cleanly for queued or running jobs."""
        job = self.get_job(job_id)
        if job["status"] in ("completed", "cancelled"):
            raise JobStateTransitionError(f"Job '{job_id}' is already '{job['status']}'.")
        now = utc_now_iso()
        if job["status"] in ("queued", "pending_human_approval", "blocked_missing_assets", "quota_wait", "failed"):
            with get_connection(self.settings.db_path) as conn:
                conn.execute(
                    "UPDATE generation_jobs SET status='cancelled', cancel_requested=1, completed_at=?, updated_at=? WHERE job_id=?;",
                    (now, now, job_id),
                )
            self._append_event(
                job_id=job_id,
                stage=job["current_stage"],
                status="cancelled",
                progress_percent=float(job["progress_percent"]),
                message="Job cancelled before execution completed.",
            )
            with self._lock:
                self._done_events.setdefault(job_id, threading.Event()).set()
        else:
            # Currently running: worker checks cancel_requested between stages & finishes cleanly
            with get_connection(self.settings.db_path) as conn:
                conn.execute(
                    "UPDATE generation_jobs SET cancel_requested=1, updated_at=? WHERE job_id=?;",
                    (now, job_id),
                )
            self._append_event(
                job_id=job_id,
                stage=job["current_stage"],
                status="running",
                progress_percent=float(job["progress_percent"]),
                message="Cancellation requested; halting at next safe stage boundary.",
            )
        return self.get_job(job_id)

    def list_jobs(self, *, story_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if story_id:
            clauses.append("story_id = ?")
            params.append(story_id)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with get_connection(self.settings.db_path) as conn:
            rows = conn.execute(f"SELECT job_id FROM generation_jobs {where} ORDER BY created_at DESC;", params).fetchall()
        return [self.get_job(r["job_id"]) for r in rows]

    def get_job(self, job_id: str) -> dict[str, Any]:
        with get_connection(self.settings.db_path) as conn:
            row = conn.execute("SELECT * FROM generation_jobs WHERE job_id = ?;", (job_id,)).fetchone()
            if not row:
                raise KeyError(f"Unknown job_id: {job_id!r}")
            events = conn.execute(
                "SELECT * FROM generation_job_events WHERE job_id = ? ORDER BY event_id ASC;",
                (job_id,),
            ).fetchall()
            qrow = conn.execute(
                "SELECT * FROM generation_job_quota_state WHERE job_id = ?;",
                (job_id,),
            ).fetchone()
        item = dict(row)
        item["selected_assets"] = json.loads(item.pop("selected_assets_json") or "{}")
        item["api_authorized"] = bool(item["api_authorized"])
        item["cancel_requested"] = bool(item["cancel_requested"])
        item["is_test_only"] = bool(item["is_test_only"])
        item["quota_state"] = (
            {
                "allocation": json.loads(qrow["allocation_json"] or "{}"),
                "completed_turns_count": int(qrow["completed_turns_count"]),
                "total_turns_count": int(qrow["total_turns_count"]),
                "completed_turn_ids": json.loads(qrow["completed_turn_ids_json"] or "[]"),
                "remaining_turn_ids": json.loads(qrow["remaining_turn_ids_json"] or "[]"),
                "blocked_model_id": qrow["blocked_model_id"],
                "quota_category": qrow["quota_category"],
                "next_eligible_retry_iso": qrow["next_eligible_retry_iso"],
                "pause_reason": qrow["pause_reason"],
                "updated_at": qrow["updated_at"],
            }
            if qrow
            else None
        )
        item["events"] = [
            {
                "event_id": ev["event_id"],
                "stage": ev["stage"],
                "status": ev["status"],
                "progress_percent": ev["progress_percent"],
                "message": ev["message"],
                "details": json.loads(ev["details_json"] or "{}"),
                "created_at": ev["created_at"],
            }
            for ev in events
        ]
        return item

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                job_id = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if job_id is None:
                self._queue.task_done()
                break
            try:
                self._execute_job(job_id)
            finally:
                with self._lock:
                    self._active_job_id = None
                    ev = self._done_events.setdefault(job_id, threading.Event())
                    ev.set()
                self._queue.task_done()

    def _execute_job(self, job_id: str) -> None:
        with self._lock:
            self._active_job_id = job_id

        with get_connection(self.settings.db_path) as conn:
            row = conn.execute("SELECT * FROM generation_jobs WHERE job_id = ?;", (job_id,)).fetchone()
        if not row or row["status"] in ("cancelled", "completed"):
            return
        if int(row["cancel_requested"]) == 1:
            now = utc_now_iso()
            with get_connection(self.settings.db_path) as conn:
                conn.execute("UPDATE generation_jobs SET status='cancelled', completed_at=?, updated_at=? WHERE job_id=?;", (now, now, job_id))
            self._append_event(job_id=job_id, stage=row["current_stage"], status="cancelled", progress_percent=float(row["progress_percent"]), message="Cancelled prior to start.")
            return

        now = utc_now_iso()
        with get_connection(self.settings.db_path) as conn:
            conn.execute(
                "UPDATE generation_jobs SET status='running', started_at=COALESCE(started_at, ?), updated_at=? WHERE job_id=?;",
                (now, now, job_id),
            )
        self._append_event(job_id=job_id, stage="preflight", status="running", progress_percent=4.0, message="Re-validating approvals and starting worker.")

        job_dir = (self.settings.base_root / row["output_dir"]).resolve()
        spec = json.loads((job_dir / "job_spec.json").read_text(encoding="utf-8")) if (job_dir / "job_spec.json").is_file() else {}

        try:
            with get_connection(self.settings.db_path) as conn:
                qrow = conn.execute("SELECT allocation_json FROM generation_job_quota_state WHERE job_id=?;", (job_id,)).fetchone()
            persisted_alloc = json.loads(qrow["allocation_json"] or "{}") if qrow else spec.get("allocated_models")

            # Strict backend re-verification right before execution (Task 9)
            pf = self.run_preflight(
                story_id=row["story_id"],
                language=row["language"],
                mode=row["mode"],
                audio_mode=row["audio_mode"],
                api_authorized=bool(row["api_authorized"]),
                max_api_budget=int(row["max_api_budget"]),
                allow_mid_episode_fallback=bool(spec.get("allow_mid_episode_fallback", False)),
                headroom_rpd=spec.get("headroom_rpd"),
                existing_allocation=persisted_alloc,
            )
            if not pf["ready_to_generate"]:
                err = "; ".join(b["reason"] for b in pf["blockers"])
                b_st = str(pf["blocked_status"] or "pending_human_approval")
                with get_connection(self.settings.db_path) as conn:
                    conn.execute(
                        "UPDATE generation_jobs SET status=?, error_details=?, updated_at=? WHERE job_id=?;",
                        (b_st, err, utc_now_iso(), job_id),
                    )
                self._append_event(job_id=job_id, stage="preflight", status=b_st, progress_percent=5.0, message=err)
                return

            blueprint = pf["blueprint"]
            approval_rec = None
            sc_app = pf["script_approval"]
            if sc_app.get("approved") and sc_app.get("record"):
                rec = sc_app["record"]
                approval_rec = ScriptApprovalRecord(
                    story_id=row["story_id"],
                    language=row["language"],
                    approved=True,
                    approved_by=rec["reviewer"],
                    approved_at=rec["reviewed_at"],
                    script_sha256=rec["script_checksum"],
                    notes=rec.get("comments", ""),
                )

            def _progress_cb(stage_name: str, st_val: str, detail_val: str | None, _out_val: str | None) -> None:
                if self._is_cancel_requested(job_id):
                    raise _JobCancelledSignal("Cancellation requested by user.")
                lo, hi = STAGE_PROGRESS_PCT.get(stage_name, (50.0, 50.0))
                pct = hi if st_val == "completed" else lo
                self._append_event(
                    job_id=job_id,
                    stage=stage_name,
                    status="running" if st_val in ("running", "completed") else st_val,
                    progress_percent=pct,
                    message=f"{stage_name}: {st_val}" + (f" ({detail_val})" if detail_val else ""),
                )

            def _audio_ckpt_cb(ckpt: dict[str, Any]) -> None:
                tot = max(1, int(ckpt.get("total_turns_count") or 1))
                comp = int(ckpt.get("completed_turns_count") or 0)
                pct = round(48.0 + 10.0 * (comp / tot), 2)
                now_ck = utc_now_iso()
                with get_connection(self.settings.db_path) as conn:
                    conn.execute(
                        "UPDATE generation_jobs SET current_stage='audio_synthesis', progress_percent=?, updated_at=? WHERE job_id=?;",
                        (pct, now_ck, job_id),
                    )
                    conn.execute(
                        """
                        INSERT INTO generation_job_quota_state (
                            job_id, project_scope, allocation_json, completed_turns_count,
                            total_turns_count, completed_turn_ids_json, remaining_turn_ids_json, updated_at
                        ) VALUES (?, 'default', ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(job_id) DO UPDATE SET
                            allocation_json=excluded.allocation_json,
                            completed_turns_count=excluded.completed_turns_count,
                            total_turns_count=excluded.total_turns_count,
                            completed_turn_ids_json=excluded.completed_turn_ids_json,
                            remaining_turn_ids_json=excluded.remaining_turn_ids_json,
                            updated_at=excluded.updated_at;
                        """,
                        (
                            job_id,
                            json.dumps(ckpt.get("allocation") or {}, ensure_ascii=False),
                            comp,
                            tot,
                            json.dumps(ckpt.get("completed_turn_ids") or [], ensure_ascii=False),
                            json.dumps(ckpt.get("remaining_turn_ids") or [], ensure_ascii=False),
                            now_ck,
                        ),
                    )

            pipe_mode = "review" if row["mode"] == "test_fixture" else row["mode"]
            res = run_script_to_video_pipeline(
                blueprint,
                out_dir=job_dir,
                language=row["language"],
                mode=pipe_mode,
                audio_mode=row["audio_mode"],
                approval_record=approval_rec,
                api_authorized=bool(row["api_authorized"]),
                dry_run=False,
                resume=True,
                workers=int(spec.get("workers", 1)),
                max_frames=spec.get("max_frames"),
                register_export=False,
                cache_dir=self.settings.speech_cache_dir,
                db_path=self.settings.db_path,
                base_root=self.settings.base_root,
                progress_callback=_progress_cb,
                quota_manager=self._get_quota_manager(),
                job_id=job_id,
                max_api_budget=int(row["max_api_budget"]),
                allocated_models=persisted_alloc or pf["quota_report"]["allocation"]["per_character"],
                allow_mid_episode_fallback=bool(spec.get("allow_mid_episode_fallback", False)),
                headroom_rpd=spec.get("headroom_rpd"),
                cancel_check=lambda: self._is_cancel_requested(job_id),
                checkpoint_callback=_audio_ckpt_cb,
                mock_genai_client=self._mock_genai_client,
            )

            if res.get("paused_for_quota"):
                qp = res.get("quota_pause") or {}
                now_q = utc_now_iso()
                comp_cnt = int(qp.get("completed_turns_count") or 0)
                tot_cnt = max(1, int(qp.get("total_turns_count") or 1))
                pct_q = round(48.0 + 10.0 * (comp_cnt / tot_cnt), 2)
                p_msg = str(qp.get("pause_reason") or "Gemini quota exhausted; completed audio cached for safe resume.")
                with get_connection(self.settings.db_path) as conn:
                    conn.execute(
                        "UPDATE generation_jobs SET status='quota_wait', current_stage='audio_synthesis', progress_percent=?, error_details=?, updated_at=? WHERE job_id=?;",
                        (pct_q, p_msg, now_q, job_id),
                    )
                    conn.execute(
                        """
                        UPDATE generation_job_quota_state SET
                            completed_turns_count=?,
                            total_turns_count=?,
                            completed_turn_ids_json=?,
                            remaining_turn_ids_json=?,
                            blocked_model_id=?,
                            quota_category=?,
                            next_eligible_retry_iso=?,
                            pause_reason=?,
                            updated_at=?
                        WHERE job_id=?;
                        """,
                        (
                            comp_cnt,
                            tot_cnt,
                            json.dumps(qp.get("completed_turn_ids") or [], ensure_ascii=False),
                            json.dumps(qp.get("remaining_turn_ids") or [], ensure_ascii=False),
                            qp.get("blocked_model_id"),
                            qp.get("quota_category"),
                            qp.get("next_eligible_retry_iso"),
                            p_msg,
                            now_q,
                            job_id,
                        ),
                    )
                self._append_event(
                    job_id=job_id,
                    stage="audio_synthesis",
                    status="quota_wait",
                    progress_percent=pct_q,
                    message=p_msg,
                    details=qp,
                )
                return

            if not res.get("completed"):
                err_msg = str(res.get("reason") or (res.get("state") or {}).get("error") or "Pipeline did not complete.")
                with get_connection(self.settings.db_path) as conn:
                    conn.execute(
                        "UPDATE generation_jobs SET status='failed', error_details=?, updated_at=? WHERE job_id=?;",
                        (err_msg, utc_now_iso(), job_id),
                    )
                self._append_event(job_id=job_id, stage="final_validation", status="failed", progress_percent=90.0, message=err_msg)
                return

            tl_bundle = res.get("timeline_bundle") or {}
            aud_man = tl_bundle.get("audio_manifest") or {}
            api_used = int(aud_man.get("live_api_calls", 0)) + int(aud_man.get("retry_events", 0))

            # Register validated output MP4 strictly as test_only or review_only (never auto production_approved)
            export_id = f"api_{job_id}"
            review_label = "test_only" if (int(row["is_test_only"]) == 1 or res.get("review_label") == "test_only") else "review_only"
            tl = res["master_timeline"]
            reg_rec = register_phase8_video_export(
                export_id=export_id,
                story_id=row["story_id"],
                title=tl["title"],
                moral=blueprint.get("moral", tl["title"]),
                language=row["language"],
                script_checksum=tl["script_checksum"],
                timeline_checksum=tl["resolved_plan_checksum"],
                audio_source=tl.get("audio_mode", row["audio_mode"]),
                selected_assets=pf["selected_assets"],
                mp4_validation=res["validation"],
                render_metrics=res["render_metrics"],
                review_mode=review_label,
                db_path=self.settings.db_path,
                registry_json_path=self.registry_json_path,
                base_root=self.settings.base_root,
            )

            done_ts = utc_now_iso()
            with get_connection(self.settings.db_path) as conn:
                conn.execute(
                    """
                    UPDATE generation_jobs SET
                        status='completed',
                        current_stage='export_registration',
                        progress_percent=100.0,
                        completed_at=?,
                        video_export_id=?,
                        output_file_path=?,
                        api_attempts_used=MAX(api_attempts_used, ?),
                        error_details=NULL,
                        updated_at=?
                    WHERE job_id=?;
                    """,
                    (done_ts, export_id, reg_rec["video_file_path"], api_used, done_ts, job_id),
                )
                conn.execute(
                    """
                    UPDATE generation_job_quota_state SET
                        completed_turns_count=total_turns_count,
                        remaining_turn_ids_json='[]',
                        blocked_model_id=NULL,
                        quota_category=NULL,
                        next_eligible_retry_iso=NULL,
                        pause_reason=NULL,
                        updated_at=?
                    WHERE job_id=?;
                    """,
                    (done_ts, job_id),
                )
            self._append_event(
                job_id=job_id,
                stage="export_registration",
                status="completed",
                progress_percent=100.0,
                message=f"Video export '{export_id}' completed ({review_label}).",
                details={"video_export_id": export_id, "output_file_path": reg_rec["video_file_path"], "is_test_only": review_label == "test_only"},
            )
        except (_JobCancelledSignal, QuotaWaitCancelledError):
            now_c = utc_now_iso()
            with get_connection(self.settings.db_path) as conn:
                conn.execute(
                    "UPDATE generation_jobs SET status='cancelled', completed_at=?, updated_at=? WHERE job_id=?;",
                    (now_c, now_c, job_id),
                )
            self._append_event(job_id=job_id, stage="cancelled", status="cancelled", progress_percent=0.0, message="Job halted cleanly upon cancellation request.")
        except Exception as exc:  # noqa: BLE001
            now_f = utc_now_iso()
            err_s = str(exc)
            with get_connection(self.settings.db_path) as conn:
                conn.execute(
                    "UPDATE generation_jobs SET status='failed', error_details=?, updated_at=? WHERE job_id=?;",
                    (err_s, now_f, job_id),
                )
            self._append_event(job_id=job_id, stage="failed", status="failed", progress_percent=0.0, message=err_s)
