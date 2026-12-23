"""Comprehensive integration & security test suite for StoryToon Phase 10A FastAPI Backend."""

from __future__ import annotations

import contextlib
import http.client
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection
from storytoon.automation.asset_registry import verify_all_preserved_mp4_checksums
from storytoon.automation.automation_backup import (
    PHASE8_DEMO_MP4,
    PHASE8_EN_TEST_MP4,
    PHASE8_TE_TEST_MP4,
)
from storytoon.automation.generic_video_renderer import _start_root_http
from storytoon.automation.human_approval_workflow import DEFAULT_APPROVAL_LEDGER_PATH
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import PHASE4_DEMO_PATHS
from storytoon.backend.app import create_app
from storytoon.backend.config import BackendSettings
from storytoon.backend.migrations import (
    apply_phase10a_migrations,
    rollback_phase10a_migrations,
    rollback_phase10e_migrations,
)
from storytoon.backend.phase10a_report import PHASE10A_REPORT_JSON, PHASE10A_REPORT_MD
from storytoon.backend.server import main as server_cli_main


def _make_isolated_settings(tmp_dir: Path) -> tuple[BackendSettings, Path]:
    db_copy = tmp_dir / "storytoon_test.db"
    ledger_copy = tmp_dir / "human_approval_ledger.json"
    registry_copy = tmp_dir / "video_export_registry.json"
    jobs_root = ROOT / "output" / f"_test_phase10a_{tmp_dir.name}"
    jobs_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DEFAULT_DB_PATH, db_copy)
    if DEFAULT_APPROVAL_LEDGER_PATH.is_file():
        shutil.copy2(DEFAULT_APPROVAL_LEDGER_PATH, ledger_copy)
    else:
        ledger_copy.write_text(
            json.dumps({"schema_version": "1.0", "updated_at": "", "assets": {}, "scripts": {}}, indent=2),
            encoding="utf-8",
        )
    settings = BackendSettings(
        host="127.0.0.1",
        port=8000,
        db_path=db_copy,
        ledger_path=ledger_copy,
        base_root=ROOT,
        jobs_output_root=jobs_root,
    )
    return settings, registry_copy


class _FakeStoryGeminiClient:
    """Offline mock mimicking GeminiScriptClient.analyze_story without live network/API spend."""

    def __init__(self) -> None:
        self.calls: int = 0

    def analyze_story(self, system_prompt: str, user_prompt: str) -> dict:
        self.calls += 1
        return {
            "title": "The Friendly Bamboo Walk",
            "moral": "Listening kindly builds strong friendship.",
            "scenes": [
                {
                    "scene_number": 1,
                    "scene_title": "Bamboo Trail Greeting",
                    "background_id": "bamboo_forest_v2",
                    "props": [],
                    "dialogue": [
                        {"speaker": "gajju_elephant", "emotion": "happy", "action": "walking", "text": "Good morning, Chikki! Look how peaceful the bamboo trail feels."},
                        {"speaker": "chikki_squirrel", "emotion": "excited", "action": "talking", "text": "Good morning, Gajju! Let us walk slowly and chat along the way."},
                        {"speaker": "gajju_elephant", "emotion": "happy", "action": "listening", "text": "Yes, sharing kind words makes every morning brighter."},
                    ],
                }
            ],
        }


class TestPhase10ABackendIntegration(unittest.TestCase):
    def test_migration_idempotent_and_reversible_preserving_core_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_copy = Path(tmp) / "mig.db"
            bkp_dir = Path(tmp) / "bkps"
            shutil.copy2(DEFAULT_DB_PATH, db_copy)
            # Revert Phase 10E additive tables on the isolated copy so Phase 10A 16<->20 transition is tested cleanly
            rollback_phase10e_migrations(db_copy)

            with contextlib.closing(sqlite3.connect(db_copy)) as conn:
                orig_story_cnt = conn.execute("SELECT COUNT(*) FROM stories;").fetchone()[0]
                orig_char_cnt = conn.execute("SELECT COUNT(*) FROM characters;").fetchone()[0]

            r1 = apply_phase10a_migrations(db_copy, create_backup_if_unapplied=True, backup_dir=bkp_dir)
            self.assertTrue(r1["integrity_ok"])
            self.assertTrue(r1["foreign_key_ok"])
            self.assertEqual(r1["tables_count"], 20)

            r2 = apply_phase10a_migrations(db_copy, create_backup_if_unapplied=True, backup_dir=bkp_dir)
            self.assertTrue(r2["already_applied"])
            self.assertIsNone(r2["backup"])

            rb = rollback_phase10a_migrations(db_copy)
            self.assertTrue(rb["integrity_ok"])
            self.assertTrue(rb["foreign_key_ok"])
            self.assertEqual(rb["remaining_tables_count"], 16)

            with contextlib.closing(sqlite3.connect(db_copy)) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM stories;").fetchone()[0], orig_story_cnt)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM characters;").fetchone()[0], orig_char_cnt)

            r3 = apply_phase10a_migrations(db_copy, create_backup_if_unapplied=True, backup_dir=bkp_dir)
            self.assertEqual(r3["tables_count"], 20)

    def test_security_gates_renderer_isolation_and_magnific_interface(self) -> None:
        # 1. Server CLI rejects non-loopback host cleanly
        self.assertEqual(server_cli_main(["--host", "0.0.0.0", "--port", "8000"]), 2)
        proc = subprocess.run(
            [sys.executable, "-W", "error::RuntimeWarning", "-m", "storytoon.backend.server", "--host", "0.0.0.0"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("RuntimeWarning", proc.stderr)

        # 2. Renderer internal HTTP server MUST NOT expose .env or database/storytoon.db!
        httpd, rport = _start_root_http(ROOT)
        try:
            for forbidden in ("/.env", "/.env.example", "/database/storytoon.db", "/storytoon/config.py", "/assets/../../.env"):
                c = http.client.HTTPConnection("127.0.0.1", rport, timeout=3)
                c.request("GET", forbidden)
                resp = c.getresponse()
                resp.read()
                c.close()
                self.assertEqual(resp.status, 403, f"Renderer HTTP exposed forbidden path {forbidden} ({resp.status})")
        finally:
            httpd.shutdown()
            httpd.server_close()

        # 3. API security gates, approval validation, missing assets, and Magnific extension interface
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            settings, reg_copy = _make_isolated_settings(tmp_p)
            try:
                app = create_app(settings, registry_json_path=reg_copy, start_worker=False, create_migration_backup=False)
                with TestClient(app) as client:
                    self.assertEqual(client.get("/api/health").status_code, 200)
                    dash = client.get("/api/dashboard").json()
                    self.assertGreaterEqual(dash["assets"]["total"], 74)
                    self.assertFalse(dash["magnific_extension"]["live_image_generation_implemented"])

                    # Reject client-smuggled ready_for_production / extra fields with 422
                    bad_pf = client.post(
                        "/api/generation/preflight",
                        json={"story_id": "panchatantra_010_deer_forest", "ready_for_production": True},
                    )
                    self.assertEqual(bad_pf.status_code, 422)

                    # Plain story text with complex action & unknown animal -> blocked_missing_assets
                    missing_resp = client.post(
                        "/api/stories",
                        json={
                            "story_id": "missing_tiger_story",
                            "title": "Shera on the Bamboo Path",
                            "story_text": (
                                "Shera the tiger (happy, climbing): Look at me climb!\n"
                                "Gajju (curious, talking): Please be careful up there."
                            ),
                            "language": "en",
                        },
                    )
                    self.assertEqual(missing_resp.status_code, 201)
                    analysis = missing_resp.json()["analysis"]
                    self.assertIn("shera_the_tiger", analysis["asset_readiness"]["missing_assets_report"]["missing_characters"])
                    self.assertFalse(analysis["dialogue_profile_report"]["simple_actions_only"])

                    blk_job = client.post(
                        "/api/generation/jobs",
                        json={"story_id": "missing_tiger_story", "language": "en", "mode": "production", "audio_mode": "cached_only"},
                    )
                    self.assertEqual(blk_job.status_code, 201)
                    self.assertEqual(blk_job.json()["status"], "blocked_missing_assets")

                    # Plain prose (NO Speaker: tags!) converts cleanly, caches blueprint, blocks unauthorized live analysis
                    plain_story = client.post(
                        "/api/stories",
                        json={
                            "story_id": "plain_prose_demo",
                            "title": "Walk by the River",
                            "story_text": (
                                "Gajju and Chikki strolled along the peaceful riverbank trail together. "
                                "\"Good morning, Gajju! What calm sparkling water!\" smiled Chikki happily. "
                                "\"Yes indeed, listening to the river brings joy,\" replied Gajju warmly."
                            ),
                            "moral": "Calm kindness refreshes the heart.",
                            "language": "en",
                        },
                    )
                    self.assertEqual(plain_story.status_code, 201)
                    sb = client.get("/api/stories/plain_prose_demo/storyboard").json()
                    self.assertGreaterEqual(len(sb["scenes"]), 1)
                    self.assertFalse(sb["missing_assets_report"]["has_missing_assets"])

                    # Duplicate deterministic analysis call reuses persisted blueprint (zero recompute/API calls)
                    re_an = client.post("/api/stories/plain_prose_demo/analyze", json={"analysis_mode": "deterministic"}).json()
                    self.assertTrue(re_an["reused_persisted_blueprint"])
                    self.assertEqual(re_an["live_api_calls"], 0)

                    # Unauthorized gemini_live analysis blocked 403
                    unauth_an = client.post("/api/stories/plain_prose_demo/analyze", json={"analysis_mode": "gemini_live", "api_authorized": False})
                    self.assertEqual(unauth_an.status_code, 403)

                    # Authorized injected Gemini client analysis succeeds once & caches (0 duplicate LLM calls!)
                    fake_gem = _FakeStoryGeminiClient()
                    app.state.mock_gemini_client = fake_gem
                    gem_an1 = client.post(
                        "/api/stories/plain_prose_demo/analyze",
                        json={"analysis_mode": "gemini_live", "api_authorized": True},
                    )
                    self.assertEqual(gem_an1.status_code, 200)
                    self.assertEqual(gem_an1.json()["live_api_calls"], 1)
                    gem_an2 = client.post(
                        "/api/stories/plain_prose_demo/analyze",
                        json={"analysis_mode": "gemini_live", "api_authorized": True},
                    )
                    self.assertEqual(gem_an2.json()["live_api_calls"], 0)
                    self.assertTrue(gem_an2.json()["reused_persisted_blueprint"])
                    self.assertEqual(fake_gem.calls, 1)

                    # Production job without approvals -> pending_human_approval (NEVER starts running!)
                    prod_blk = client.post(
                        "/api/generation/jobs",
                        json={"story_id": "plain_prose_demo", "language": "en", "mode": "production", "audio_mode": "authorized_live", "api_authorized": True, "max_api_budget": 30},
                    )
                    self.assertEqual(prod_blk.status_code, 201)
                    self.assertEqual(prod_blk.json()["status"], "pending_human_approval")
                    # Confirm per-job budget > 5 works cleanly in preflight (unlike 5-attempt smoke cap)
                    pf_b = client.post(
                        "/api/generation/preflight",
                        json={"story_id": "plain_prose_demo", "language": "en", "mode": "production", "audio_mode": "authorized_live", "api_authorized": True, "max_api_budget": 40},
                    ).json()
                    self.assertEqual(pf_b["effective_per_job_api_budget"], 40)

                    # Script approval gate enforcement & checksum validation
                    stale_chk = client.post(
                        "/api/stories/plain_prose_demo/approve",
                        json={
                            "stage_status": "approved",
                            "reviewer": "Producer",
                            "script_checksum": "0" * 64,
                            "confirm_human_review": True,
                        },
                    )
                    self.assertEqual(stale_chk.status_code, 409)

                    latest_sha = gem_an1.json()["blueprint"]["script_checksums"]["normalized_sha256"]
                    unconfirmed = client.post(
                        "/api/stories/plain_prose_demo/approve",
                        json={
                            "stage_status": "approved",
                            "reviewer": "Producer",
                            "script_checksum": latest_sha,
                            "confirm_human_review": False,
                        },
                    )
                    self.assertEqual(unconfirmed.status_code, 400)
                    confirmed = client.post(
                        "/api/stories/plain_prose_demo/approve",
                        json={
                            "stage_status": "approved",
                            "reviewer": "Producer",
                            "script_checksum": latest_sha,
                            "confirm_human_review": True,
                        },
                    )
                    self.assertEqual(confirmed.status_code, 200)

                    # Magnific adapter rejects unsafe path outside assets/ & checks valid existing file safely
                    bad_mag = client.post(
                        "/api/assets/magnific/import-manifest",
                        json={
                            "asset_kind": "background",
                            "asset_id": "bad_bg",
                            "display_name": "Bad",
                            "relative_asset_path": "../.env",
                        },
                    )
                    self.assertEqual(bad_mag.status_code, 400)
                    ok_mag = client.post(
                        "/api/assets/magnific/import-manifest?register=true",
                        json={
                            "asset_kind": "background",
                            "asset_id": "magnific_demo_clearing",
                            "display_name": "Magnific Imported Clearing",
                            "relative_asset_path": "assets/themes/panchatantra/previews/v2_forest_clearing_v2.png",
                            "width": 1920,
                            "height": 1080,
                        },
                    )
                    self.assertEqual(ok_mag.status_code, 200)
                    self.assertEqual(ok_mag.json()["approval_status"], "pending_review")

                    # Tampered video export path outside output/ rejected with 403 on download!
                    with get_connection(settings.db_path) as conn:
                        conn.execute(
                            "UPDATE video_exports SET output_path = '.env' WHERE export_id = ?;",
                            ("archive_koko_and_the_mango_promise_en_01",),
                        )
                    dl_blk = client.get("/api/videos/archive_koko_and_the_mango_promise_en_01/download")
                    self.assertEqual(dl_blk.status_code, 403)
            finally:
                shutil.rmtree(settings.jobs_output_root, ignore_errors=True)

    def test_end_to_end_worker_generation_cancellation_resume_and_video_download(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            settings, reg_copy = _make_isolated_settings(tmp_p)
            try:
                app = create_app(settings, registry_json_path=reg_copy, start_worker=True, create_migration_backup=False)
                with TestClient(app) as client:
                    # 1. Verify catalog endpoints
                    self.assertGreaterEqual(client.get("/api/assets").json()["total_assets"], 74)
                    self.assertGreaterEqual(client.get("/api/assets/characters").json()["count"], 3)
                    self.assertEqual(client.get("/api/assets/backgrounds").json()["count"], 15)
                    self.assertGreaterEqual(client.get("/api/assets/voices").json()["count"], 8)

                    # 2. Submit dialogue-driven story using registered characters & v2 background
                    st_resp = client.post(
                        "/api/stories",
                        json={
                            "story_id": "bamboo_friendship_e2e",
                            "title": "The Kind Bamboo Greeting",
                            "moral": "Warm words make every walk joyful.",
                            "language": "en",
                            "story_text": (
                                "# The Kind Bamboo Greeting\n"
                                "Moral: Warm words make every walk joyful.\n\n"
                                "## Scene 1: Morning Trail\n"
                                "[Background: bamboo_forest_v2]\n"
                                "Gajju (happy, walking): Good morning Chikki! The emerald bamboo smells so fresh.\n"
                                "Chikki (excited, talking): Good morning Gajju! Shall we stroll together?\n"
                            ),
                        },
                    )
                    self.assertEqual(st_resp.status_code, 201)
                    self.assertEqual(client.get("/api/stories/bamboo_friendship_e2e").status_code, 200)

                    # 3. Create real MP4 generation job using offline_fixture (test_only) capped cleanly at 30 frames (1.0s)
                    job_resp = client.post(
                        "/api/generation/jobs",
                        json={
                            "story_id": "bamboo_friendship_e2e",
                            "language": "en",
                            "mode": "test_fixture",
                            "audio_mode": "offline_fixture",
                            "max_frames": 30,
                            "workers": 1,
                        },
                    )
                    self.assertEqual(job_resp.status_code, 201)
                    job = job_resp.json()
                    job_id = job["job_id"]
                    self.assertTrue(job["is_test_only"])

                    # Wait generously for real Chromium + FFmpeg E2E completion even under full-suite CPU load
                    done = app.state.worker.wait_for_job(job_id, timeout=180.0)
                    self.assertEqual(done["status"], "completed", done.get("error_details"))
                    self.assertEqual(done["progress_percent"], 100.0)
                    self.assertEqual(done["api_attempts_used"], 0)
                    self.assertTrue(done["is_test_only"])
                    self.assertGreater(len(done["events"]), 5)
                    export_id = done["video_export_id"]
                    self.assertTrue(export_id)

                    # Verify job details + list endpoints
                    self.assertEqual(client.get(f"/api/generation/jobs/{job_id}").json()["status"], "completed")
                    self.assertGreaterEqual(client.get("/api/generation/jobs").json()["count"], 1)

                    # Verify video catalog & MP4 download endpoint strictly label it test_only!
                    v_meta = client.get(f"/api/videos/{export_id}").json()
                    self.assertTrue(v_meta["is_test_only"])
                    self.assertEqual(v_meta["review_status"], "test_only")
                    dl = client.get(f"/api/videos/{export_id}/download")
                    self.assertEqual(dl.status_code, 200)
                    self.assertEqual(dl.headers.get("content-type"), "video/mp4")
                    self.assertGreater(len(dl.content), 5000)

                    # 4. Cancellation & Restart Recovery -> Resume test
                    # Pause worker momentarily or test cancel on blocked/queued job + resume recovery
                    c_job = client.post(
                        "/api/generation/jobs",
                        json={"story_id": "plain_prose_cancel_test" if False else "bamboo_friendship_e2e", "language": "en", "mode": "production", "audio_mode": "cached_only"},
                    )
                    self.assertEqual(c_job.status_code, 201)
                    cj_id = c_job.json()["job_id"]
                    self.assertEqual(c_job.json()["status"], "pending_human_approval")
                    c_res = client.post(f"/api/generation/jobs/{cj_id}/cancel")
                    self.assertEqual(c_res.status_code, 200)
                    self.assertEqual(c_res.json()["status"], "cancelled")

                    # Simulate orphaned running job interrupted before shutdown -> recover -> resume!
                    app.state.worker.stop()
                    with get_connection(settings.db_path) as conn:
                        conn.execute(
                            "UPDATE generation_jobs SET status='running', current_stage='scene_rendering', progress_percent=72.0 WHERE job_id=?;",
                            (cj_id,),
                        )
                    rec_ids = app.state.worker.recover_interrupted_jobs()
                    self.assertIn(cj_id, rec_ids)
                    self.assertEqual(client.get(f"/api/generation/jobs/{cj_id}").json()["status"], "failed")

                    # Flip to test_fixture cleanly via DB is forbidden for resume, so resume stays pending_human_approval cleanly
                    res_blk = client.post(f"/api/generation/jobs/{cj_id}/resume")
                    self.assertEqual(res_blk.status_code, 200)
                    self.assertEqual(res_blk.json()["status"], "pending_human_approval")
            finally:
                shutil.rmtree(settings.jobs_output_root, ignore_errors=True)

        # Confirm ALL 40 baseline videos, 36 preservation checkpoints, & live DB integrity remain 100% intact!
        p36 = verify_36_preservation_checkpoint()
        self.assertTrue(p36["intact"])
        self.assertEqual(p36["checked_count"], 36)
        m29 = verify_all_preserved_mp4_checksums()
        self.assertTrue(m29["all_verified"])
        for rel in (list(PHASE3_DEMO_PATHS) + list(PHASE4_DEMO_PATHS) + [PHASE8_DEMO_MP4, PHASE8_EN_TEST_MP4, PHASE8_TE_TEST_MP4]):
            self.assertTrue((ROOT / rel).is_file())
        self.assertTrue(PHASE10A_REPORT_JSON.is_file(), f"Missing audit report JSON: {PHASE10A_REPORT_JSON}")
        self.assertTrue(PHASE10A_REPORT_MD.is_file(), f"Missing audit report MD: {PHASE10A_REPORT_MD}")
        with contextlib.closing(sqlite3.connect(DEFAULT_DB_PATH)) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
