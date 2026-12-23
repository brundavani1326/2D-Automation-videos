"""Phase 10D verification tests: registered Story 1 EN/TE drafts, preflight, raster auto-select & generic workflow."""

from __future__ import annotations

import contextlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.asset_repository import AssetRepository
from storytoon.automation.asset_registry import verify_all_preserved_mp4_checksums
from storytoon.automation.automation_backup import (
    PHASE8_DEMO_MP4,
    PHASE8_EN_TEST_MP4,
    PHASE8_TE_TEST_MP4,
)
from storytoon.automation.background_resolver import resolve_backgrounds_for_blueprint
from storytoon.automation.human_approval_workflow import DEFAULT_APPROVAL_LEDGER_PATH
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import PHASE4_DEMO_PATHS
from storytoon.automation.scene_planner import plan_story_from_script
from storytoon.backend.app import create_app
from storytoon.backend.config import BackendSettings
from storytoon.backend.phase10d_prep import PREP_REPORT_JSON, prepare_story_pair_for_production


class TestPhase10DProductionPreparation(unittest.TestCase):
    def test_whispering_forest_en_and_te_registered_in_db_and_storyboard_ready(self) -> None:
        settings = BackendSettings(db_path=DEFAULT_DB_PATH, ledger_path=DEFAULT_APPROVAL_LEDGER_PATH, base_root=ROOT)
        app = create_app(settings, start_worker=False, create_migration_backup=False)

        with TestClient(app) as client:
            stories_list = client.get("/api/stories").json()["stories"]
            ids = {s["story_id"]: s for s in stories_list}
            for sid, exp_lang in (
                ("the_secret_of_the_whispering_forest_en", "en"),
                ("the_secret_of_the_whispering_forest_te", "te"),
            ):
                self.assertIn(sid, ids)
                self.assertEqual(ids[sid]["language"], exp_lang)
                self.assertEqual(ids[sid]["review_status"], "script_draft")

                sb_resp = client.get(f"/api/stories/{sid}/storyboard")
                self.assertEqual(sb_resp.status_code, 200)
                sb = sb_resp.json()
                self.assertEqual(len(sb["scenes"]), 5)
                self.assertFalse(sb["script_approval"]["approved"])
                self.assertFalse(sb["missing_assets_report"]["has_missing_assets"])
                self.assertGreaterEqual(sb["dialogue_profile_report"]["dialogue_ratio"], 0.80)

                pf_resp = client.post(
                    "/api/generation/preflight",
                    json={
                        "story_id": sid,
                        "language": exp_lang,
                        "mode": "production",
                        "audio_mode": "production",
                        "api_authorized": False,
                    },
                )
                self.assertEqual(pf_resp.status_code, 200)
                pf = pf_resp.json()
                self.assertFalse(pf["ready_to_generate"])
                self.assertEqual(pf["blocked_status"], "pending_human_approval")
                self.assertGreater(len(pf["blockers"]), 0)

    def test_imported_magnific_backgrounds_auto_selected_after_approval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_copy = tmp_dir / "p10d_bg.db"
            shutil.copy2(DEFAULT_DB_PATH, db_copy)

            mag_dir = ROOT / "assets" / "themes" / "panchatantra" / "magnific_imports" / "backgrounds"
            mag_dir.mkdir(parents=True, exist_ok=True)
            created_files: list[Path] = []
            envs = [
                ("forest_clearing", 935),
                ("forest_pathway", 942),
                ("bamboo_forest", 935),
                ("forest_waterfall", 935),
                ("sunset_hill", 932),
            ]
            try:
                repo = AssetRepository(db_path=db_copy, base_root=ROOT)
                imported_ids: dict[str, str] = {}
                for env_t, gy in envs:
                    bid = f"_unit_p10d_{env_t}_{tmp_dir.name}"
                    rel = f"assets/themes/panchatantra/magnific_imports/backgrounds/{bid}.png"
                    abs_f = ROOT / rel
                    Image.new("RGB", (1920, 1080), color=(48, 120, 76)).save(abs_f, format="PNG")
                    created_files.append(abs_f)
                    created_files.append(abs_f.with_suffix(".metadata.json"))
                    repo.register_background(
                        background_id=bid,
                        theme_id="panchatantra_enchanted_forest_v1",
                        display_name=f"Magnific {env_t}",
                        location_type=env_t,
                        scene_description=f"Imported {env_t}",
                        width=1920,
                        height=1080,
                        ground_alignment_y=gy,
                        asset_path=rel,
                        approval_status="approved",
                        source_attribution="magnific_ai_imported",
                        licensing_info="test",
                        upsert=True,
                    )
                    imported_ids[env_t] = bid

                bp = plan_story_from_script(
                    ROOT / "stories/panchatantra_v3_drafts/the_secret_of_the_whispering_forest_en.md",
                    language="en",
                    db_path=db_copy,
                )
                sel = resolve_backgrounds_for_blueprint(bp, mode="production", db_path=db_copy, base_root=ROOT)
                self.assertEqual(sel["missing_or_blocked_backgrounds"], [])
                chosen_ids = [sel["scene_backgrounds"][f"scene_0{i}"]["background_id"] for i in range(1, 6)]
                self.assertEqual(chosen_ids, [imported_ids[e] for e, _ in envs])
            finally:
                for p in created_files:
                    p.unlink(missing_ok=True)

    def test_subsequent_stories_work_generically_without_story_specific_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_copy = tmp_dir / "p10d_generic.db"
            ledger_copy = tmp_dir / "ledger.json"
            shutil.copy2(DEFAULT_DB_PATH, db_copy)
            ledger_copy.write_text(json.dumps({"schema_version": "1.0", "updated_at": "", "assets": {}, "scripts": {}}), encoding="utf-8")

            rep = prepare_story_pair_for_production(
                [
                    {
                        "story_id": "river_never_complained_generic_test",
                        "language": "en",
                        "script_rel_path": "stories/panchatantra_v3_drafts/the_river_that_never_complained_en.md",
                    },
                    {
                        "story_id": "who_is_greatest_generic_test",
                        "language": "te",
                        "script_rel_path": "stories/panchatantra_v3_drafts/who_is_the_greatest_te.md",
                    },
                ],
                db_path=db_copy,
                ledger_path=ledger_copy,
                create_backup=False,
            )
            self.assertEqual(len(rep["stories"]), 2)
            for s in rep["stories"]:
                self.assertEqual(s["review_status"], "script_draft")
                self.assertTrue(s["meets_dialogue_guidelines"])
                self.assertEqual(s["missing_assets_report"]["has_missing_assets"], False)

    def test_prep_report_preservation_and_zero_auto_approvals(self) -> None:
        self.assertTrue(PREP_REPORT_JSON.is_file())
        p36 = verify_36_preservation_checkpoint()
        self.assertTrue(p36["intact"])
        m29 = verify_all_preserved_mp4_checksums()
        self.assertTrue(m29["all_verified"])
        for rel in (list(PHASE3_DEMO_PATHS) + list(PHASE4_DEMO_PATHS) + [PHASE8_DEMO_MP4, PHASE8_EN_TEST_MP4, PHASE8_TE_TEST_MP4]):
            self.assertTrue((ROOT / rel).is_file())
        with contextlib.closing(sqlite3.connect(DEFAULT_DB_PATH)) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
            # Verify 0 auto-approved assets
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM characters WHERE approval_status='approved';").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM backgrounds WHERE approval_status='approved';").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM stories WHERE review_status='approved';").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
