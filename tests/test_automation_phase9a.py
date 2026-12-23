"""Automated test suite for StoryToon Automation Phase 9A: Production Readiness & Approval Workflow."""

from __future__ import annotations

import contextlib
import http.client
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.asset_repository import AssetRepository
from storytoon.automation import verify_all_preserved_mp4_checksums
from storytoon.automation.automation_backup import (
    PHASE8_DEMO_MP4,
    PHASE8_EN_TEST_MP4,
    PHASE8_TE_TEST_MP4,
)
from storytoon.automation.human_approval_workflow import (
    ApprovalWorkflowError,
    build_asset_approval_inventory,
    record_asset_review,
    record_script_review,
    start_local_approval_server,
    verify_script_review_validity,
)
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import (
    ENGLISH_SAMPLE_MD,
    PHASE4_DEMO_PATHS,
    write_sample_scripts,
)
from storytoon.automation.phase9a_studio_and_reports import (
    ASSET_APPROVAL_INV_JSON,
    GEMINI_LIVE_PLAN_JSON,
    PHASE9A_REPORT_JSON,
    PHASE9A_REPORT_MD,
    PROD_READINESS_REPORT_JSON,
    STUDIO_HTML_PATH,
)
from storytoon.automation.production_preflight import (
    inspect_gemini_api_readiness,
    run_production_preflight,
)
from storytoon.automation.scene_planner import plan_story_from_script


def _copy_isolated_db(tmp_dir: Path) -> tuple[Path, Path]:
    db_copy = tmp_dir / "storytoon_copy.db"
    ledger_copy = tmp_dir / "human_approval_ledger.json"
    shutil.copy2(DEFAULT_DB_PATH, db_copy)
    return db_copy, ledger_copy


class TestPhase9AApprovalWorkflowAndInvalidation(unittest.TestCase):
    def test_explicit_approval_required_and_version_checksum_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            db_copy, ledger_copy = _copy_isolated_db(tmp_p)

            # Reject automatic/unattributed approval calls
            with self.assertRaises(ApprovalWorkflowError):
                record_asset_review(
                    asset_type="character",
                    asset_id="gajju_elephant",
                    review_status="approved",
                    reviewer="Lead",
                    explicit_user_action=False,
                    db_path=db_copy,
                    ledger_path=ledger_copy,
                )
            with self.assertRaises(ApprovalWorkflowError):
                record_asset_review(
                    asset_type="character",
                    asset_id="gajju_elephant",
                    review_status="approved",
                    reviewer=" ",
                    explicit_user_action=True,
                    db_path=db_copy,
                    ledger_path=ledger_copy,
                )
            with self.assertRaises(ApprovalWorkflowError):
                record_asset_review(
                    asset_type="character",
                    asset_id="gajju_elephant",
                    review_status="auto_accepted",
                    reviewer="Lead",
                    explicit_user_action=True,
                    db_path=db_copy,
                    ledger_path=ledger_copy,
                )

            # Valid explicit approval persists to ledger & isolated SQLite copy
            rec = record_asset_review(
                asset_type="character",
                asset_id="gajju_elephant",
                review_status="approved",
                reviewer="Director A",
                comments="Looks great",
                explicit_user_action=True,
                db_path=db_copy,
                ledger_path=ledger_copy,
            )
            self.assertEqual(rec["review_status"], "approved")
            inv1 = build_asset_approval_inventory(db_path=db_copy, ledger_path=ledger_copy)
            gaj1 = next(x for x in inv1["items"] if x["asset_id"] == "gajju_elephant" and x["asset_type"] == "character")
            self.assertEqual(gaj1["effective_status"], "approved")
            self.assertFalse(gaj1["stale_invalidated"])

            # Simulate version bump in isolated DB -> existing approval MUST invalidate cleanly!
            with contextlib.closing(sqlite3.connect(db_copy)) as conn:
                conn.execute("UPDATE characters SET version = version + 1 WHERE character_id='gajju_elephant';")
                conn.commit()
            inv2 = build_asset_approval_inventory(db_path=db_copy, ledger_path=ledger_copy)
            gaj2 = next(x for x in inv2["items"] if x["asset_id"] == "gajju_elephant" and x["asset_type"] == "character")
            self.assertEqual(gaj2["effective_status"], "revision_required")
            self.assertTrue(gaj2["stale_invalidated"])

    def test_script_revision_history_and_checksum_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            db_copy, ledger_copy = _copy_isolated_db(tmp_p)
            bp1 = plan_story_from_script(ENGLISH_SAMPLE_MD, db_path=db_copy)
            sha1 = bp1["script_checksums"]["normalized_sha256"]

            record_script_review(
                story_id=bp1["story_id"],
                script_checksum=sha1,
                stage_status="draft",
                reviewer="Writer",
                script_version=1,
                comments="First draft",
                explicit_user_action=True,
                db_path=db_copy,
                ledger_path=ledger_copy,
            )
            entry = record_script_review(
                story_id=bp1["story_id"],
                script_checksum=sha1,
                stage_status="approved",
                reviewer="Boss",
                script_version=2,
                comments="Approved v2",
                explicit_user_action=True,
                db_path=db_copy,
                ledger_path=ledger_copy,
            )
            self.assertEqual(len(entry["revision_history"]), 2)
            self.assertTrue(verify_script_review_validity(story_id=bp1["story_id"], current_script_checksum=sha1, ledger_path=ledger_copy)["approved"])

            # Editing one word changes checksum and immediately invalidates approval
            edited_md = ENGLISH_SAMPLE_MD.replace("Kind words return", "Gentle words return")
            bp2 = plan_story_from_script(edited_md, db_path=db_copy)
            sha2 = bp2["script_checksums"]["normalized_sha256"]
            chk2 = verify_script_review_validity(story_id=bp1["story_id"], current_script_checksum=sha2, ledger_path=ledger_copy)
            self.assertFalse(chk2["approved"])
            self.assertEqual(chk2["status"], "revision_requested")

    def test_local_http_review_server_endpoint(self) -> None:
        with self.assertRaises(ValueError):
            start_local_approval_server(host="0.0.0.0", port=0)

        with tempfile.TemporaryDirectory() as tmp:
            db_copy, ledger_copy = _copy_isolated_db(Path(tmp))
            httpd, port = start_local_approval_server(port=0, db_path=db_copy, ledger_path=ledger_copy)
            try:
                # 1. Health & Approvals API & Static HTML Preview
                for path, exp_code in (
                    ("/api/health", 200),
                    ("/api/approvals", 200),
                    ("/assets/themes/panchatantra/previews/production_readiness_studio.html", 200),
                    ("/.env", 403),
                    ("/.env.example", 403),
                    ("/database/storytoon.db", 403),
                    ("/storytoon/config.py", 403),
                    ("/assets/../../.env", 403),
                    ("/assets/themes/panchatantra/previews/nonexistent_preview.html", 404),
                ):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", path)
                    resp = conn.getresponse()
                    raw_body = resp.read()
                    conn.close()
                    self.assertEqual(resp.status, exp_code, f"Unexpected status for {path}: {resp.status}")
                    if path == "/api/approvals":
                        ap = json.loads(raw_body.decode("utf-8"))
                        self.assertGreaterEqual(ap["inventory"]["total_assets"], 74)
                        self.assertEqual(ap["inventory"]["summary_counts"]["approved"], 0)
                    elif path == "/assets/themes/panchatantra/previews/production_readiness_studio.html":
                        self.assertIn("syncFromApprovalApi", raw_body.decode("utf-8"))

                # 2. Explicit POST /api/review-asset persists in isolated DB & ledger
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request(
                    "POST",
                    "/api/review-asset",
                    body=json.dumps({
                        "asset_type": "background",
                        "asset_id": "bamboo_forest_v2",
                        "review_status": "approved",
                        "reviewer": "Art Lead",
                        "comments": "Approved in browser test",
                    }),
                    headers={"Content-Type": "application/json"},
                )
                resp = conn.getresponse()
                body = json.loads(resp.read().decode("utf-8"))
                conn.close()
                self.assertEqual(resp.status, 200)
                self.assertTrue(body["ok"])
                self.assertEqual(body["record"]["review_status"], "approved")
            finally:
                httpd.shutdown()
                httpd.server_close()

        # 3. Verify `serve` CLI subprocess stays running, prints URL, and serves HTTP cleanly before termination
        import socket

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            cli_port = s.getsockname()[1]

        proc = subprocess.Popen(
            [sys.executable, "-u", "-W", "error::RuntimeWarning", "-m", "storytoon.automation.human_approval_workflow", "serve", "--port", str(cli_port)],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            ok = False
            for _ in range(30):
                if proc.poll() is not None:
                    break
                try:
                    c = http.client.HTTPConnection("127.0.0.1", cli_port, timeout=1)
                    c.request("GET", "/api/health")
                    r = c.getresponse()
                    r.read()
                    c.close()
                    if r.status == 200:
                        ok = True
                        break
                except OSError:
                    time.sleep(0.15)
            self.assertTrue(ok, "Approval workflow CLI serve process failed to answer /api/health")
        finally:
            proc.terminate()
            out_s, err_s = proc.communicate(timeout=5)
        self.assertNotIn("RuntimeWarning", err_s)
        self.assertIn(f"http://127.0.0.1:{cli_port}/assets/themes/panchatantra/previews/production_readiness_studio.html", out_s)


class TestPhase9APreflightAndGeminiReadiness(unittest.TestCase):
    def test_preflight_blocks_unapproved_missing_and_unauthorized_and_passes_when_explicitly_approved(self) -> None:
        samples = write_sample_scripts()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            db_copy, ledger_copy = _copy_isolated_db(tmp_p)

            # 1. Missing/unsupported assets blocked cleanly
            pf_bad = run_production_preflight(samples["unsupported_json"], api_authorized=False, db_path=db_copy, ledger_path=ledger_copy)
            self.assertFalse(pf_bad["ready_for_production"])
            self.assertGreater(pf_bad["mandatory_blockers_count"], 0)

            # 2. Unapproved EN sample blocked cleanly
            pf_unapproved = run_production_preflight(samples["en_md"], api_authorized=False, db_path=db_copy, ledger_path=ledger_copy)
            self.assertFalse(pf_unapproved["ready_for_production"])
            b_types = {b["asset_type"] for b in pf_unapproved["mandatory_blockers"]}
            self.assertIn("script_approval_gate", b_types)
            self.assertIn("api_authorization", b_types)

            # 3. Explicitly approve ONLY what EN sample needs inside isolated DB & ledger
            bp = plan_story_from_script(samples["en_md"], db_path=db_copy)
            record_script_review(
                story_id=bp["story_id"],
                script_checksum=bp["script_checksums"]["normalized_sha256"],
                stage_status="approved",
                reviewer="Director",
                explicit_user_action=True,
                db_path=db_copy,
                ledger_path=ledger_copy,
            )
            for cid in ("gajju_elephant", "chikki_squirrel", "koko_monkey"):
                record_asset_review(asset_type="character", asset_id=cid, review_status="approved", reviewer="Director", explicit_user_action=True, db_path=db_copy, ledger_path=ledger_copy)
            for bid in ("forest_pathway_v2", "bamboo_forest_v2"):
                record_asset_review(asset_type="background", asset_id=bid, review_status="approved", reviewer="Director", explicit_user_action=True, db_path=db_copy, ledger_path=ledger_copy)
            for vid in ("narrator_gemini_en", "gajju_gemini_en", "chikki_gemini_en", "koko_gemini_en"):
                record_asset_review(asset_type="voice_profile", asset_id=vid, review_status="approved", reviewer="Director", explicit_user_action=True, db_path=db_copy, ledger_path=ledger_copy)

            # Still blocks when api_authorized=False because audio isn't cached yet
            pf_no_api = run_production_preflight(bp, api_authorized=False, db_path=db_copy, ledger_path=ledger_copy)
            self.assertFalse(pf_no_api["ready_for_production"])
            self.assertEqual([b["asset_type"] for b in pf_no_api["mandatory_blockers"]], ["api_authorization"])

            # Passes cleanly once api_authorized=True AND all required approvals exist
            pf_ready = run_production_preflight(bp, api_authorized=True, db_path=db_copy, ledger_path=ledger_copy)
            self.assertTrue(pf_ready["ready_for_production"], pf_ready["mandatory_blockers"])

    def test_gemini_readiness_never_leaks_api_key_or_runs_live_calls(self) -> None:
        readiness = inspect_gemini_api_readiness()
        dumped = json.dumps(readiness)
        self.assertFalse(readiness["live_verification_executed"])
        self.assertTrue(readiness["edge_tts_fallback_disabled"])
        self.assertEqual(readiness["live_verification_plan"]["planned_requests_count"], 5)
        self.assertNotIn("AIza", dumped)


class TestPhase9AStudioBackupReportsAndPreservation(unittest.TestCase):
    def test_studio_backup_audit_reports_and_zero_auto_approvals(self) -> None:
        self.assertTrue(STUDIO_HTML_PATH.is_file())
        html = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        for tok in ("gajju_elephant", "chikki_squirrel", "koko_monkey", "bamboo_forest_v2", "forest_waterfall_v2", "sulafat", "panchatantra_010_deer_forest"):
            self.assertIn(tok, html)
        self.assertNotIn("AIza", html)

        for rp in (PHASE9A_REPORT_JSON, PHASE9A_REPORT_MD, PROD_READINESS_REPORT_JSON, ASSET_APPROVAL_INV_JSON, GEMINI_LIVE_PLAN_JSON):
            self.assertTrue(rp.is_file(), f"Missing Phase 9A report: {rp}")

        rep = json.loads(PHASE9A_REPORT_JSON.read_text(encoding="utf-8"))
        bkp_dir = ROOT / rep["automation_backup"]["backup_dir"]
        self.assertTrue(bkp_dir.is_dir())
        self.assertTrue((bkp_dir / "backup_manifest.json").is_file())
        # Ensure .env secret was NEVER copied into backup!
        self.assertFalse((bkp_dir / ".env").exists())
        self.assertTrue(rep["automation_backup"]["verified"])
        self.assertEqual(rep["approvals_inventory"]["approved"], 0)

        # Preservation: 36 baseline files + legacy 29 + Phase 3 + Phase 4 + Phase 8 MP4s + DB integrity
        p36 = verify_36_preservation_checkpoint()
        self.assertTrue(p36["intact"])
        self.assertEqual(p36["checked_count"], 36)
        m29 = verify_all_preserved_mp4_checksums()
        self.assertTrue(m29["all_verified"])
        for rel in (list(PHASE3_DEMO_PATHS) + list(PHASE4_DEMO_PATHS) + [PHASE8_DEMO_MP4, PHASE8_EN_TEST_MP4, PHASE8_TE_TEST_MP4]):
            self.assertTrue((ROOT / rel).is_file(), f"Missing preserved video: {rel}")

        repo = AssetRepository(db_path=DEFAULT_DB_PATH, base_root=ROOT)
        self.assertTrue(repo.validate_asset_references()["valid"])
        with contextlib.closing(sqlite3.connect(DEFAULT_DB_PATH)) as conn:
            deer = conn.execute(
                "SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';"
            ).fetchone()[0]
        self.assertEqual(deer, "concept_draft")


if __name__ == "__main__":
    unittest.main()
