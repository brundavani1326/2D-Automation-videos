"""Comprehensive automated tests for StoryToon Phase 10E Quota-Aware Gemini TTS.

All tests run strictly offline using an isolated SQLite database copy, fake clocks,
and a fake Google Gemini client transport (zero live API calls).
"""

from __future__ import annotations

import contextlib
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from storytoon.asset_database import ROOT, get_connection
from storytoon.automation.audio_synthesis import synthesize_story_dialogue_audio
from storytoon.automation.gemini_quota_manager import (
    GeminiQuotaManager,
    JobBudgetExhaustedError,
    ModelDailyQuotaExhaustedError,
    QuotaWaitCancelledError,
    classify_tts_api_error,
    estimate_turn_tokens,
    get_next_daily_reset_pt,
    get_quota_day_pt,
)
from storytoon.automation.master_timeline_builder import build_master_timeline_bundle
from storytoon.automation.production_preflight import run_production_preflight
from storytoon.automation.speech_cache import find_exact_matching_cached_gemini_audio
from storytoon.backend.config import BackendSettings
from storytoon.backend.migrations import (
    apply_phase10a_migrations,
    apply_phase10e_migrations,
    rollback_phase10e_migrations,
)
from storytoon.backend.services.generation_worker import SingleGenerationWorker
from storytoon.backend.services.story_analysis_service import analyze_and_persist_story
from storytoon.story_repository import StoryRepository
from storytoon.gemini_tts_provider import (
    LocalAudioProcessingError,
    LockedOutputFileError,
    compute_tts_cache_key,
)


class FakeClock:
    """Deterministic fake epoch clock + sleep controller so RPM/TPM waits execute instantly."""

    def __init__(self, initial_epoch: float = 1797400000.0) -> None:
        self.now = float(initial_epoch)
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        sec = max(0.0, float(seconds))
        self.sleeps.append(sec)
        self.now += sec


def _make_wav_bytes(duration_s: float = 1.1) -> bytes:
    from storytoon.automation.audio_synthesis import _generate_deterministic_offline_fixture_wav

    return _generate_deterministic_offline_fixture_wav("test dialogue cadence", duration_s=duration_s)


class FakeApiException(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        status: str | None = None,
        headers: dict[str, str] | None = None,
        details: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.headers = headers or {}
        self.details = details


class FakeGenAITransport:
    """Mock Gemini client supporting scripted failures (429 RPM/RPD, 503, RetryInfo) and WAV generation."""

    def __init__(self, handler=None) -> None:
        self.calls: list[dict] = []
        self._handler = handler
        self.models = self

    def generate_content(self, *, model: str, contents=None, config=None):
        spoken = contents if isinstance(contents, str) else str(contents)
        voice_name = config.get("voice_name") if isinstance(config, dict) else None
        call_rec = {
            "index": len(self.calls) + 1,
            "model": model,
            "spoken": spoken,
            "voice_name": voice_name,
        }
        self.calls.append(call_rec)
        if self._handler is not None:
            outcome = self._handler(call_rec)
            if isinstance(outcome, Exception):
                raise outcome
        wav = _make_wav_bytes(duration_s=1.05)
        inline = SimpleNamespace(data=wav, mime_type="audio/wav")
        part = SimpleNamespace(inline_data=inline)
        content = SimpleNamespace(parts=[part])
        cand = SimpleNamespace(content=content)
        return SimpleNamespace(candidates=[cand])


class Phase10EQuotaTTSTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="st_phase10e_"))
        self.db_path = self.tmp / "storytoon.db"
        self.cache_dir = self.tmp / "speech_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "database" / "storytoon.db", self.db_path)
        with contextlib.closing(sqlite3.connect(self.db_path)) as conn:
            for tbl in ("gemini_api_request_ledger", "gemini_model_daily_state", "generation_job_quota_state"):
                exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?;", (tbl,)).fetchone()
                if exists:
                    conn.execute(f"DELETE FROM {tbl};")
            conn.commit()
        self.ledger_path = self.tmp / "approval_ledger.json"
        default_ledger = BackendSettings().ledger_path
        if default_ledger.is_file():
            shutil.copy2(default_ledger, self.ledger_path)
        self.clock = FakeClock(initial_epoch=1797444000.0)  # 2026-12-16 10:00:00 PST
        self.settings = BackendSettings(
            db_path=self.db_path,
            ledger_path=self.ledger_path,
            speech_cache_dir=self.cache_dir,
            jobs_output_root=self.tmp / "jobs_output",
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _qm(self, *, headroom_rpd: int = 0) -> GeminiQuotaManager:
        return GeminiQuotaManager(
            db_path=self.db_path,
            time_fn=self.clock.time,
            sleep_fn=self.clock.sleep,
            default_headroom_rpd=headroom_rpd,
        )

    # 1. SQLite Migration 002 idempotency & reversible rollback
    def test_01_migration_002_idempotent_and_reversible(self) -> None:
        res1 = apply_phase10e_migrations(self.db_path, create_backup_if_unapplied=False)
        res2 = apply_phase10e_migrations(self.db_path, create_backup_if_unapplied=False)
        self.assertTrue(res1["integrity_ok"])
        self.assertTrue(res1["foreign_key_ok"])
        self.assertEqual(res1["tables_count"], 24)
        self.assertEqual(res2["tables_count"], 24)

        rb = rollback_phase10e_migrations(self.db_path)
        self.assertTrue(rb["integrity_ok"])
        self.assertTrue(rb["foreign_key_ok"])
        self.assertEqual(rb["remaining_tables_count"], 20)

        # Re-apply cleanly
        res3 = apply_phase10e_migrations(self.db_path, create_backup_if_unapplied=False)
        self.assertEqual(res3["tables_count"], 24)
        self.assertTrue(res3["integrity_ok"])
        self.assertTrue(res3["foreign_key_ok"])

        with get_connection(self.db_path) as conn:
            rows = conn.execute("SELECT model_id, rpm_limit, tpm_limit, rpd_limit FROM gemini_quota_limits;").fetchall()
        models = {r["model_id"]: dict(r) for r in rows}
        self.assertEqual(set(models.keys()), {
            "gemini-3.8-flash-tts",
            "gemini-3.8-flash-lite-tts",
            "gemini-3.1-flash-tts-preview",
            "gemini-2.5-flash-preview-tts",
        })
        for cfg in models.values():
            self.assertEqual(cfg["rpm_limit"], 3)
            self.assertEqual(cfg["tpm_limit"], 10000)
            self.assertEqual(cfg["rpd_limit"], 10)

    # 2 & 3. River 31-turn Telugu model allocation + generic non-hardcoded allocation on arbitrary EN story
    def test_02_river_allocation_and_generic_multi_story_allocation(self) -> None:
        qm = self._qm()
        worker = SingleGenerationWorker(settings=self.settings, quota_manager=qm)
        pre = worker.run_preflight(
            story_id="river_never_complained_te_video02",
            language="te",
            mode="review",
            audio_mode="authorized_live",
            api_authorized=True,
            max_api_budget=62,
        )
        self.assertEqual(pre["dialogue_turns_count"], 31)
        self.assertEqual(pre["audio_cache_coverage"]["cache_misses"], 31)
        alloc = pre["quota_report"]["allocation"]
        self.assertTrue(alloc["feasible_in_current_window"])
        self.assertEqual(alloc["total_requests_required"], 31)
        self.assertEqual(alloc["per_character"]["narrator"], "gemini-3.1-flash-tts-preview")
        self.assertEqual(alloc["per_character"]["gajju_elephant"], "gemini-3.8-flash-tts")
        self.assertEqual(alloc["per_character"]["chikki_squirrel"], "gemini-3.8-flash-lite-tts")
        self.assertEqual(alloc["per_character"]["koko_monkey"], "gemini-2.5-flash-preview-tts")
        self.assertEqual(alloc["character_details"]["narrator"]["requests_required"], 2)
        self.assertEqual(alloc["character_details"]["gajju_elephant"]["requests_required"], 9)
        self.assertEqual(alloc["character_details"]["chikki_squirrel"]["requests_required"], 10)
        self.assertEqual(alloc["character_details"]["koko_monkey"]["requests_required"], 10)

        # Generic English story works identically without any hardcoded story logic
        created = StoryRepository(db_path=self.db_path).register_story(
            story_id="generic_meadow_chat_en",
            title="Generic Meadow Chat",
            moral="Friendship brightens every morning.",
            theme_id="panchatantra_v2_automation",
            language="en",
            original_script=(
                "## Scene 1: Morning Clearing\n"
                "Narrator: Soft breeze moved across the trees.\n"
                "Gajju (happy, walking): What a bright morning for a stroll!\n"
                "Chikki (excited, standing): Let us count the golden flowers together!\n"
            ),
        )
        self.assertEqual(created["story_id"], "generic_meadow_chat_en")
        pre_en = worker.run_preflight(
            story_id="generic_meadow_chat_en",
            language="en",
            mode="review",
            audio_mode="authorized_live",
            api_authorized=True,
            max_api_budget=20,
        )
        self.assertTrue(pre_en["quota_report"]["allocation"]["feasible_in_current_window"])
        self.assertEqual(pre_en["quota_report"]["allocation"]["total_requests_required"], 3)
        self.assertEqual(len(pre_en["quota_report"]["allocation"]["per_character"]), 3)

    # 4. Infeasible / tight quota detection when single character > remaining RPD or model exhausted
    def test_03_allocation_detects_infeasible_exhausted_quota(self) -> None:
        qm = self._qm()
        day_pt = get_quota_day_pt(self.clock.time())
        with get_connection(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO gemini_model_daily_state (project_scope, model_id, quota_day_pt, provider_daily_exhausted, updated_at)
                VALUES ('default', 'gemini-3.8-flash-lite-tts', ?, 1, ?);
                """,
                (day_pt, "2026-12-16T18:00:00+00:00"),
            )
            conn.execute(
                """
                INSERT INTO gemini_model_daily_state (project_scope, model_id, quota_day_pt, provider_daily_exhausted, updated_at)
                VALUES ('default', 'gemini-3.1-flash-tts-preview', ?, 1, ?);
                """,
                (day_pt, "2026-12-16T18:00:00+00:00"),
            )
            conn.execute(
                """
                INSERT INTO gemini_model_daily_state (project_scope, model_id, quota_day_pt, provider_daily_exhausted, updated_at)
                VALUES ('default', 'gemini-3.8-flash-tts', ?, 1, ?);
                """,
                (day_pt, "2026-12-16T18:00:00+00:00"),
            )
        worker = SingleGenerationWorker(settings=self.settings, quota_manager=qm)
        pre = worker.run_preflight(
            story_id="river_never_complained_te_video02",
            language="te",
            mode="review",
            audio_mode="authorized_live",
            api_authorized=True,
            max_api_budget=62,
        )
        alloc = pre["quota_report"]["allocation"]
        self.assertFalse(alloc["feasible_in_current_window"])
        self.assertTrue(len(alloc["warnings"]) > 0)

    # 5 & 6 & 7 & 8. RPM spacing (>=21s), TPM rolling window, RPD cap + headroom, PT midnight reset
    def test_04_rpm_tpm_rpd_and_pt_midnight_reset(self) -> None:
        qm = self._qm(headroom_rpd=1)
        qm.set_model_limit("gemini-3.8-flash-tts", rpm_limit=3, tpm_limit=500, rpd_limit=5, headroom_rpd=1, min_interval_seconds=21.0)

        t0 = self.clock.time()
        # Call 1 (no wait, 200 tokens)
        r1 = qm.reserve_attempt(model_id="gemini-3.8-flash-tts", estimated_tokens=200)
        qm.record_outcome(r1["request_id"], status="succeeded")
        self.assertAlmostEqual(self.clock.time(), t0, places=3)

        # Call 2 (must wait >=21s min interval)
        r2 = qm.reserve_attempt(model_id="gemini-3.8-flash-tts", estimated_tokens=200)
        qm.record_outcome(r2["request_id"], status="succeeded")
        self.assertGreaterEqual(self.clock.time() - t0, 21.0)

        # Call 3 wants 200 tokens -> rolling 60s sum would be 600 > 500 TPM limit, so must wait past call 1 + 60s!
        r3 = qm.reserve_attempt(model_id="gemini-3.8-flash-tts", estimated_tokens=200)
        qm.record_outcome(r3["request_id"], status="succeeded")
        self.assertGreaterEqual(self.clock.time() - t0, 60.0)

        # Call 4 hits RPD effective limit (5 - 1 headroom = 4 allowed -> call 4 succeeds)
        r4 = qm.reserve_attempt(model_id="gemini-3.8-flash-tts", estimated_tokens=100)
        qm.record_outcome(r4["request_id"], status="succeeded")

        # Call 5 must raise ModelDailyQuotaExhaustedError before hitting 5th (headroom=1)
        with self.assertRaises(ModelDailyQuotaExhaustedError):
            qm.reserve_attempt(model_id="gemini-3.8-flash-tts", estimated_tokens=100)

        # Advance past PT midnight -> quota resets cleanly!
        next_reset_epoch, _ = get_next_daily_reset_pt(self.clock.time())
        self.clock.now = next_reset_epoch + 5.0
        r5 = qm.reserve_attempt(model_id="gemini-3.8-flash-tts", estimated_tokens=100)
        qm.record_outcome(r5["request_id"], status="succeeded")

    # 9. Persistent SQLite ledger & restart continuity
    def test_05_ledger_persists_across_manager_restart(self) -> None:
        qm1 = self._qm()
        rec = qm1.reserve_attempt(model_id="gemini-3.8-flash-lite-tts", estimated_tokens=120, turn_id="t1")
        qm1.record_outcome(rec["request_id"], status="succeeded")

        # New manager instance reading the same DB
        qm2 = self._qm()
        snap = qm2.get_quota_snapshot()
        self.assertEqual(snap["models"]["gemini-3.8-flash-lite-tts"]["local_requests_today"], 1)
        self.assertEqual(snap["models"]["gemini-3.8-flash-lite-tts"]["local_succeeded_today"], 1)
        self.assertEqual(snap["models"]["gemini-3.8-flash-lite-tts"]["local_estimated_remaining_rpd"], 9)

        with get_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT status, model_id FROM gemini_api_request_ledger WHERE request_id = ?;",
                (rec["request_id"],),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "succeeded")

    # 10 & 16. Job max_api_budget enforcement & interruptible cancel during wait
    def test_06_job_budget_pre_dispatch_and_interruptible_cancel(self) -> None:
        qm = self._qm()
        with get_connection(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO generation_jobs (
                    job_id, story_id, story_version, approved_script_checksum, language,
                    mode, audio_mode, api_authorized, max_api_budget, api_attempts_used,
                    status, current_stage, progress_percent, output_dir, created_at, updated_at
                ) VALUES ('job_b1', 'river_never_complained_te_video02', 2, 'chk', 'te',
                          'review', 'authorized_live', 1, 1, 0, 'running', 'audio_synthesis', 50.0,
                          'output/tmp', '2026-12-16T00:00:00Z', '2026-12-16T00:00:00Z');
                """
            )
        rec = qm.reserve_attempt(model_id="gemini-3.8-flash-tts", estimated_tokens=100, job_id="job_b1")
        qm.record_outcome(rec["request_id"], status="succeeded")
        with get_connection(self.db_path) as conn:
            used = int(conn.execute("SELECT api_attempts_used FROM generation_jobs WHERE job_id = 'job_b1';").fetchone()[0])
        self.assertEqual(used, 1)

        with self.assertRaises(JobBudgetExhaustedError):
            qm.reserve_attempt(model_id="gemini-3.8-flash-tts", estimated_tokens=100, job_id="job_b1")

        # Cancel flag interrupts waiting cleanly
        cancel_flag = {"cancelled": False}
        wait_ticks = {"n": 0}

        def interrupting_sleep(sec: float) -> None:
            wait_ticks["n"] += 1
            if wait_ticks["n"] >= 2:
                cancel_flag["cancelled"] = True
            self.clock.sleep(sec)

        qm_cancel = GeminiQuotaManager(
            db_path=self.db_path,
            time_fn=self.clock.time,
            sleep_fn=interrupting_sleep,
        )
        with get_connection(self.db_path) as conn:
            conn.execute("UPDATE generation_jobs SET max_api_budget = 10 WHERE job_id = 'job_b1';")

        with self.assertRaises(QuotaWaitCancelledError):
            qm_cancel.reserve_attempt(
                model_id="gemini-3.8-flash-tts",
                estimated_tokens=100,
                job_id="job_b1",
                cancel_check=lambda: cancel_flag["cancelled"],
            )

    # 11. Error classification (transient 429 vs daily 429 vs 503 vs RetryInfo vs local)
    def test_07_error_classification(self) -> None:
        rpm_exc = FakeApiException(
            "RESOURCE_EXHAUSTED: Rate limit exceeded, retryDelay: 24s",
            code=429,
            status="RESOURCE_EXHAUSTED",
        )
        c_rpm = classify_tts_api_error(rpm_exc)
        self.assertEqual(c_rpm["category"], "rate_limit_429")
        self.assertTrue(c_rpm["retryable"])
        self.assertFalse(c_rpm["is_daily_quota"])
        self.assertAlmostEqual(c_rpm["retry_delay_seconds"], 24.0)

        rpd_exc = FakeApiException(
            "RESOURCE_EXHAUSTED: GenerateRequestsPerDayPerProjectPerModel-FreeTier exceeded",
            code=429,
            status="RESOURCE_EXHAUSTED",
        )
        c_rpd = classify_tts_api_error(rpd_exc)
        self.assertEqual(c_rpd["category"], "daily_quota_exhausted")
        self.assertFalse(c_rpd["retryable"])
        self.assertTrue(c_rpd["is_daily_quota"])

        e503 = FakeApiException("UNAVAILABLE: model overloaded", code=503, status="UNAVAILABLE")
        c_503 = classify_tts_api_error(e503)
        self.assertEqual(c_503["category"], "unavailable_503")
        self.assertTrue(c_503["retryable"])
        self.assertFalse(c_503["is_local"])

        loc = LocalAudioProcessingError("ffmpeg exited with code 4294967283")
        c_loc = classify_tts_api_error(loc)
        self.assertTrue(c_loc["is_local"])
        self.assertFalse(c_loc["retryable"])

        lock_err = LockedOutputFileError("WinError 32 file locked")
        self.assertTrue(classify_tts_api_error(lock_err)["is_local"])

    # 12, 13, 14. Compatible-model fallback toggle & alternate-model cache discovery
    def test_08_fallback_toggle_and_alternate_model_cache(self) -> None:
        analysis = analyze_and_persist_story(
            "river_never_complained_te_video02",
            analysis_mode="deterministic",
            api_authorized=False,
            db_path=self.db_path,
        )
        rplan = analysis["asset_readiness"]["resolved_scene_plan"]
        # Take just 1 Gajju turn to keep test surgical
        gajju_scene = None
        for sc in rplan["scenes"]:
            for ev in sc["dialogue_events"]:
                if ev["speaker_id"] == "gajju_elephant":
                    gajju_scene = {**sc, "dialogue_events": [ev]}
                    break
            if gajju_scene:
                break
        mini_plan = {**rplan, "scenes": [gajju_scene]}

        qm = self._qm()

        def handler_daily_on_38(call):
            if call["model"] == "gemini-3.8-flash-tts":
                return FakeApiException(
                    "RESOURCE_EXHAUSTED: GenerateRequestsPerDayPerProjectPerModel",
                    code=429,
                    status="RESOURCE_EXHAUSTED",
                )
            return None

        transport = FakeGenAITransport(handler=handler_daily_on_38)
        # Default allow_mid_episode_fallback=False -> pauses for voice consistency
        res_pause = synthesize_story_dialogue_audio(
            mini_plan,
            mode="authorized_live",
            api_authorized=True,
            max_api_budget=10,
            cache_dir=self.cache_dir,
            output_audio_dir=self.tmp / "out1",
            quota_manager=qm,
            allocated_models={"gajju_elephant": "gemini-3.8-flash-tts"},
            allow_mid_episode_fallback=False,
            mock_genai_client=transport,
        )
        self.assertTrue(res_pause["paused_for_quota"])
        self.assertEqual(res_pause["quota_pause"]["blocked_model_id"], "gemini-3.8-flash-tts")
        self.assertEqual(len(transport.calls), 1)

        # With allow_mid_episode_fallback=True -> falls back to next compatible model!
        res_fb = synthesize_story_dialogue_audio(
            mini_plan,
            mode="authorized_live",
            api_authorized=True,
            max_api_budget=10,
            cache_dir=self.cache_dir,
            output_audio_dir=self.tmp / "out2",
            quota_manager=qm,
            allocated_models={"gajju_elephant": "gemini-3.8-flash-tts"},
            allow_mid_episode_fallback=True,
            mock_genai_client=transport,
        )
        self.assertFalse(res_fb["paused_for_quota"])
        self.assertEqual(len(res_fb["fallback_events"]), 1)
        used_model = res_fb["entries"][0]["model_used"]
        self.assertNotEqual(used_model, "gemini-3.8-flash-tts")
        self.assertIn(used_model, rplan["selected_voices"]["gajju_elephant"]["supported_models"])

        # Alternate-model cache lookup finds cached turn from `used_model` when requested model is `gemini-3.8-flash-tts`
        ev0 = gajju_scene["dialogue_events"][0]
        v0 = rplan["selected_voices"]["gajju_elephant"]
        from storytoon.automation.emotional_speech import build_emotional_style_direction, prepare_spoken_utterance

        spoken = prepare_spoken_utterance(ev0["text"])
        style = build_emotional_style_direction(
            character_id="gajju_elephant",
            language="te",
            emotion=ev0["emotion"],
            intensity=0.72,
        )
        hit_same_only = find_exact_matching_cached_gemini_audio(
            text=spoken,
            voice_name=v0["voice_id"],
            language="te",
            emotion=ev0["emotion"],
            model="gemini-3.8-flash-tts",
            style_direction=style,
            intensity=0.72,
            cache_dir=self.cache_dir,
            allow_alternate_model_cache=False,
        )
        self.assertIsNone(hit_same_only)

        hit_alt = find_exact_matching_cached_gemini_audio(
            text=spoken,
            voice_name=v0["voice_id"],
            language="te",
            emotion=ev0["emotion"],
            model="gemini-3.8-flash-tts",
            style_direction=style,
            intensity=0.72,
            cache_dir=self.cache_dir,
            compatible_models=v0["supported_models"],
            allow_alternate_model_cache=True,
        )
        self.assertIsNotNone(hit_alt)
        self.assertEqual(hit_alt["metadata"]["model_used"], used_model)

    # 15, 17, 18. Partial job quota_wait pause + PT reset resume without duplicates + prod approval gate
    def test_09_worker_quota_wait_resume_and_production_gate(self) -> None:
        qm = self._qm()
        transport = FakeGenAITransport()
        worker = SingleGenerationWorker(
            settings=self.settings,
            registry_json_path=self.tmp / "export_registry.json",
            quota_manager=qm,
            mock_genai_client=transport,
        )

        # Production gate MUST block unapproved river story even with api_authorized=True
        prod_pf = worker.run_preflight(
            story_id="river_never_complained_te_video02",
            language="te",
            mode="production",
            audio_mode="production",
            api_authorized=True,
            max_api_budget=62,
        )
        self.assertFalse(prod_pf["ready_to_generate"])
        self.assertEqual(prod_pf["blocked_status"], "pending_human_approval")

        # Launch review job with normal 10 RPD per model so initial allocation locks all 4 voices
        job = worker.create_job(
            story_id="river_never_complained_te_video02",
            language="te",
            mode="review",
            audio_mode="authorized_live",
            api_authorized=True,
            max_api_budget=62,
            max_frames=15,
        )
        # Now simulate tight remaining RPD=2 on Koko's locked model right after queuing -> mid-episode pause!
        qm.set_model_limit("gemini-2.5-flash-preview-tts", rpd_limit=2, rpm_limit=3, tpm_limit=10000, min_interval_seconds=21.0)
        # Execute synchronously via _execute_job (no background thread race!)
        worker._execute_job(job["job_id"])
        paused = worker.get_job(job["job_id"])
        self.assertEqual(paused["status"], "quota_wait")
        self.assertIsNotNone(paused["quota_state"])
        self.assertEqual(paused["quota_state"]["blocked_model_id"], "gemini-2.5-flash-preview-tts")
        calls_before_pause = len(transport.calls)
        completed_before = paused["quota_state"]["completed_turns_count"]
        self.assertGreater(completed_before, 0)
        self.assertEqual(paused["api_attempts_used"], calls_before_pause)

        locked_alloc_before = dict(paused["quota_state"]["allocation"])

        # Advance PT clock past midnight AND raise limit back to 10 so resume finishes!
        next_reset_epoch, _ = get_next_daily_reset_pt(self.clock.time())
        self.clock.now = next_reset_epoch + 10.0
        qm.set_model_limit("gemini-2.5-flash-preview-tts", rpd_limit=10, rpm_limit=3, tpm_limit=10000, min_interval_seconds=21.0)

        # Stub final heavy frame render only in this test so we verify resume + timeline + 0 duplicate TTS calls!
        fake_mp4 = self.tmp / "out_sim.mp4"
        fake_mp4.write_bytes(b"ftypmp42_stub")
        with (
            mock.patch("storytoon.automation.video_generation_pipeline.render_master_timeline_to_mp4") as m_ren,
            mock.patch("storytoon.automation.video_generation_pipeline.validate_rendered_mp4_comprehensive") as m_val,
        ):
            m_ren.return_value = {
                "output_mp4": str(fake_mp4),
                "stage_html": str(self.tmp / "stage.html"),
                "newly_rendered_frames": 15,
                "skipped_resumed_frames": 0,
                "average_rendering_fps": 12.0,
                "render_wall_seconds": 0.4,
                "total_frames": 15,
                "expected_duration_seconds": 0.5,
                "resolution": "1920x1080",
                "fps": 30,
                "sha256": "deadbeef" * 8,
            }
            m_val.return_value = {
                "valid": True,
                "mp4_inspection": {
                    "file_path": str(fake_mp4),
                    "video_duration_seconds": 0.5,
                    "checksum_sha256": "deadbeef" * 8,
                    "av_sync_diff_ms": 0.0,
                },
            }
            worker.resume_job(job["job_id"], api_authorized=True, max_api_budget=62)
            worker._execute_job(job["job_id"])

        finished = worker.get_job(job["job_id"])
        self.assertEqual(finished["status"], "completed", finished.get("error_details"))
        self.assertEqual(len(transport.calls), 31)  # Zero duplicate calls for already-cached turns!
        self.assertEqual(finished["api_attempts_used"], 31)
        self.assertEqual(finished["quota_state"]["completed_turns_count"], 31)
        self.assertEqual(finished["quota_state"]["allocation"], locked_alloc_before)

    # 19 & 20. Full 31-turn River Telugu simulated synthesis + timeline + DB integrity + zero Edge-TTS
    def test_10_river_full_31_turn_simulation_and_preservation(self) -> None:
        qm = self._qm()
        transport = FakeGenAITransport()
        analysis = analyze_and_persist_story(
            "river_never_complained_te_video02",
            analysis_mode="deterministic",
            api_authorized=False,
            db_path=self.db_path,
        )
        rplan = analysis["asset_readiness"]["resolved_scene_plan"]
        alloc_map = {
            "narrator": "gemini-3.1-flash-tts-preview",
            "gajju_elephant": "gemini-3.8-flash-tts",
            "chikki_squirrel": "gemini-3.8-flash-lite-tts",
            "koko_monkey": "gemini-2.5-flash-preview-tts",
        }
        bundle = build_master_timeline_bundle(
            rplan,
            plan_mode="review",
            audio_mode="authorized_live",
            cache_dir=self.cache_dir,
            out_dir=self.tmp / "river_bundle",
            api_authorized=True,
            mock_genai_client=transport,
            db_path=self.db_path,
            quota_manager=qm,
            max_api_budget=62,
            allocated_models=alloc_map,
            allow_mid_episode_fallback=False,
        )
        self.assertTrue(bundle["completed"])
        self.assertFalse(bundle.get("paused_for_quota", False))
        audio_res = bundle["audio_manifest"]
        self.assertEqual(len(audio_res["entries"]), 31)
        self.assertEqual(len(transport.calls), 31)

        counts_by_model: dict[str, int] = {}
        for c in transport.calls:
            counts_by_model[c["model"]] = counts_by_model.get(c["model"], 0) + 1
        self.assertEqual(counts_by_model, {
            "gemini-3.1-flash-tts-preview": 2,
            "gemini-3.8-flash-tts": 9,
            "gemini-3.8-flash-lite-tts": 10,
            "gemini-2.5-flash-preview-tts": 10,
        })
        for entry in audio_res["entries"]:
            self.assertEqual(entry["provider"], "google_gemini_tts")
            self.assertNotIn("edge", str(entry["provider"]).lower())

        timeline = bundle["master_timeline"]
        self.assertEqual(len(timeline["scene_boundaries"]), 5)
        self.assertTrue(Path(bundle["mix_result"]["output_wav"]).is_file())
        self.assertGreater(float(timeline["total_duration_seconds"]), 20.0)

        # Verify live production DB remains intact & uncorrupted
        with sqlite3.connect(str(ROOT / "database" / "storytoon.db")) as live_conn:
            ic = live_conn.execute("PRAGMA integrity_check;").fetchone()[0]
            fk = live_conn.execute("PRAGMA foreign_key_check;").fetchall()
        self.assertEqual(ic.lower(), "ok")
        self.assertEqual(fk, [])


if __name__ == "__main__":
    unittest.main()
