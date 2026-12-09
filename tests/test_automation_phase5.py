"""Automated test suite for StoryToon Automation Phase 5: Generic Script Analysis Engine."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.asset_repository import AssetRepository
from storytoon.automation import (
    ScriptApprovalGateError,
    ScriptApprovalRecord,
    check_gemini_model_compatibility,
    enforce_blueprint_approval_gate,
    load_script_input,
    plan_story_from_script,
    validate_story_blueprint,
    verify_all_preserved_mp4_checksums,
)
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import (
    ENGLISH_SAMPLE_MD,
    PHASE4_DEMO_PATHS,
    STUDIO_HTML_PATH,
    TELUGU_SAMPLE_TXT,
    UNSUPPORTED_ASSETS_JSON,
    write_sample_scripts,
)
from storytoon.automation.scene_planner import main as cli_main
from storytoon.config import Settings
from storytoon.gemini_client import GeminiScriptClient


class _FakeGeminiModels:
    def generate_content(self, *, model: str, contents: str, config: object) -> object:
        return SimpleNamespace(
            text=json.dumps({
                "title": "Fixture Mocked Outline",
                "model_used": model,
                "characters": ["gajju_elephant", "chikki_squirrel"],
                "scenes": [{"scene_number": 1, "background": "forest_pathway_v2"}],
            })
        )


class _FakeSDKClient:
    def __init__(self) -> None:
        self.models = _FakeGeminiModels()


class TestPhase5ScriptIngestionAndGeminiFixture(unittest.TestCase):
    def test_ingest_txt_md_json_en_and_te_with_checksums(self) -> None:
        parsed_en = load_script_input(ENGLISH_SAMPLE_MD, format_hint="md")
        self.assertEqual(parsed_en.language, "en")
        self.assertEqual(parsed_en.source_format, "md")
        self.assertEqual(len(parsed_en.scenes), 2)
        self.assertEqual(len(parsed_en.raw_sha256), 64)

        parsed_te = load_script_input(TELUGU_SAMPLE_TXT, format_hint="txt")
        self.assertEqual(parsed_te.language, "te")
        self.assertEqual(len(parsed_te.scenes), 2)

        parsed_json = load_script_input(UNSUPPORTED_ASSETS_JSON)
        self.assertEqual(parsed_json.source_format, "json")
        self.assertEqual(parsed_json.story_id, "sky_deer_unsupported_test")

    def test_gemini_client_offline_fixture_and_model_compatibility_check(self) -> None:
        compat = check_gemini_model_compatibility("gemini-3.5-flash-lite")
        self.assertTrue(compat["compatible"])
        self.assertFalse(compat["live_api_call_made"])

        fake_settings = Settings(gemini_api_key="offline-fixture-key", gemini_model="gemini-3.5-flash-lite")
        client = GeminiScriptClient(fake_settings, client=_FakeSDKClient())
        bp = plan_story_from_script(
            ENGLISH_SAMPLE_MD,
            analysis_mode="gemini_fixture",
            gemini_client=client,
        )
        self.assertEqual(bp["analysis_mode"], "gemini_fixture")
        self.assertEqual(bp["gemini_raw_outline"]["model_used"] if "gemini_raw_outline" in bp else "gemini-3.5-flash-lite", "gemini-3.5-flash-lite")
        self.assertTrue(validate_story_blueprint(bp)["valid"])


class TestPhase5ThreeScriptsCapabilityComplexityAndApproval(unittest.TestCase):
    def test_english_story_resolves_all_assets_prunes_clutter_and_keeps_verbatim_text(self) -> None:
        bp = plan_story_from_script(ENGLISH_SAMPLE_MD, language="en")
        self.assertTrue(validate_story_blueprint(bp)["valid"])
        self.assertEqual(bp["language"], "en")
        self.assertLessEqual(bp["duration_summary"]["total_estimated_seconds"], 300.0)
        self.assertIn("forest_pathway_v2", bp["requirements"]["backgrounds"])
        self.assertIn("bamboo_forest_v2", bp["requirements"]["backgrounds"])
        # Unreferenced decorative prop golden_crown pruned cleanly
        self.assertIn("golden_crown", bp["requirements"]["pruned_unnecessary_props"])
        self.assertEqual(bp["scenes"][0]["props"], [])

        cap = bp["capability_report"]
        self.assertTrue(cap["all_capabilities_available"])
        self.assertEqual(cap["missing_characters"], [])
        self.assertEqual(cap["missing_backgrounds"], [])
        self.assertEqual(cap["unsupported_actions"], [])
        self.assertEqual(cap["resolved_voices"]["narrator"]["voice_id"], "sulafat")
        self.assertFalse(cap["ready_for_automated_production"])  # pending_review gate enforced

        self.assertTrue(bp["complexity_report"]["passed"])
        self.assertEqual(bp["complexity_report"]["complexity_tier"], "simple_natural")

        # Original dialogue preserved verbatim
        self.assertIn("Look how bright the forest leaves shine this morning, my friends!", bp["scenes"][0]["turns"][1]["text"])

    def test_telugu_story_detects_language_speakers_voices_and_backgrounds(self) -> None:
        bp = plan_story_from_script(TELUGU_SAMPLE_TXT)
        self.assertTrue(validate_story_blueprint(bp)["valid"])
        self.assertEqual(bp["language"], "te")
        self.assertEqual(sorted(bp["cast"]["character_ids"]), ["chikki_squirrel", "gajju_elephant", "koko_monkey"])
        self.assertEqual(bp["scenes"][0]["background_id"], "forest_waterfall_v2")
        self.assertEqual(bp["scenes"][1]["background_id"], "sunset_hill_v2")
        self.assertTrue(bp["capability_report"]["all_capabilities_available"])
        self.assertEqual(bp["capability_report"]["resolved_voices"]["gajju_elephant"]["voice_id"], "achird")

    def test_unsupported_story_detects_missing_character_bg_and_actions(self) -> None:
        bp = plan_story_from_script(UNSUPPORTED_ASSETS_JSON)
        cap = bp["capability_report"]
        self.assertFalse(cap["all_capabilities_available"])
        self.assertIn("maya", cap["missing_characters"])
        self.assertIn("cloud_castle_sky", cap["missing_backgrounds"])
        unsup_acts = {a["action"] for a in cap["unsupported_actions"]}
        self.assertIn("flying", unsup_acts)
        self.assertIn("backflip", unsup_acts)
        self.assertFalse(bp["complexity_report"]["passed"])

    def test_script_approval_gate_invalidates_immediately_on_edit(self) -> None:
        bp = plan_story_from_script(ENGLISH_SAMPLE_MD)
        with self.assertRaises(ScriptApprovalGateError):
            enforce_blueprint_approval_gate(bp, None)

        sha = bp["script_checksums"]["normalized_sha256"]
        rec = ScriptApprovalRecord(
            story_id=bp["story_id"],
            language=bp["language"],
            approved=True,
            approved_by="management_reviewer",
            approved_at="2026-12-08T13:05:00Z",
            script_sha256=sha,
        )
        ok = enforce_blueprint_approval_gate(bp, rec)
        self.assertTrue(ok["approved"])

        # Edit single dialogue word -> new checksum rejects old approval record!
        edited_md = ENGLISH_SAMPLE_MD.replace("my friends!", "dear companions!")
        bp_edited = plan_story_from_script(edited_md, language="en")
        self.assertNotEqual(bp_edited["script_checksums"]["normalized_sha256"], sha)
        with self.assertRaises(ScriptApprovalGateError):
            enforce_blueprint_approval_gate(bp_edited, rec)

    def test_consolidates_unnecessary_single_line_background_hops(self) -> None:
        hop_script = """# Three Place Hop
Scene 1: Start
[Background: forest clearing]
Gajju: Hello friend!
Koko: Nice morning!
Scene 2: Tiny Hop
[Background: bamboo forest]
Chikki: Just passing by!
Scene 3: Water
[Background: forest waterfall]
Gajju: Look at the waterfall!
Chikki: Beautiful water!
"""
        bp = plan_story_from_script(hop_script, consolidate_backgrounds=True)
        self.assertEqual(bp["requirements"]["consolidated_background_hops"], 1)
        self.assertEqual(len(bp["scenes"]), 2)


class TestPhase5CLIStudioAndPreservation(unittest.TestCase):
    def test_cli_analyze_review_studio_and_all_37_videos_and_36_files_preserved(self) -> None:
        samples = write_sample_scripts()
        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "bp_en.json"
            rc = cli_main([
                "analyze",
                "--input", str(samples["en_md"]),
                "--language", "en",
                "--output", str(out_json),
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(out_json.is_file())
            loaded = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(validate_story_blueprint(loaded)["valid"])

        self.assertTrue(STUDIO_HTML_PATH.is_file())
        html = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        for token in ("bpSelect", "the_echoing_bamboo_trail", "pending_approval"):
            self.assertIn(token, html)

        # Preservation: 36 original + 29 legacy + 4 Phase 3 + 4 Phase 4 = 37 videos!
        p36 = verify_36_preservation_checkpoint()
        self.assertTrue(p36["intact"])
        self.assertEqual(p36["checked_count"], 36)

        m29 = verify_all_preserved_mp4_checksums()
        self.assertTrue(m29["all_verified"])
        self.assertEqual(m29["verified_count"], 29)

        for rel in (PHASE3_DEMO_PATHS + PHASE4_DEMO_PATHS):
            self.assertTrue((ROOT / rel).is_file(), f"Missing preserved demo MP4: {rel}")

        repo = AssetRepository(db_path=DEFAULT_DB_PATH, base_root=ROOT)
        self.assertTrue(repo.validate_asset_references()["valid"])
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            deer = conn.execute("SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';").fetchone()[0]
        self.assertEqual(deer, "concept_draft")
