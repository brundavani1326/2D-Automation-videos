"""Automated regression and verification tests for Panchatantra Phase 2C."""

from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, EXPECTED_TABLES
from storytoon.asset_repository import AssetRepository
from storytoon.panchatantra_asset_selector import select_assets_for_context
from storytoon.panchatantra_audio_library import (
    AMBIENCE_DIR,
    AMBIENCE_SPECS,
    MUSIC_DIR,
    MUSIC_SPECS,
    SFX_DIR,
    SFX_SPECS,
    verify_mp3_with_ffmpeg,
)
from storytoon.panchatantra_audio_mixer import mix_audio_layers
from storytoon.panchatantra_env_assets import (
    ENV_ASSETS_DIR,
    ENV_ASSET_SPECS,
    get_env_asset_state,
)
from storytoon.panchatantra_prop_assets import PROP_DEFINITIONS, PROPS_BASE_DIR
from storytoon.panchatantra_prop_interaction import (
    compute_attached_prop_placement,
    evaluate_prop_interaction,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
PREVIEWS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "previews"


class PanchatantraPhase2CTests(unittest.TestCase):
    def test_01_all_ten_props_states_and_previews_exist(self) -> None:
        self.assertEqual(len(PROP_DEFINITIONS), 10)
        for spec in PROP_DEFINITIONS:
            pid = spec["prop_id"]
            pdir = PROPS_BASE_DIR / pid
            self.assertTrue((pdir / "prop.svg").is_file(), f"Missing prop.svg for {pid}")
            self.assertTrue((pdir / "metadata.json").is_file(), f"Missing metadata.json for {pid}")
            self.assertTrue((pdir / "preview.png").is_file(), f"Missing preview.png for {pid}")
            for st in spec["states"]:
                svg_p = pdir / f"{st}.svg"
                self.assertTrue(svg_p.is_file(), f"Missing state SVG {st}.svg for {pid}")
                content = svg_p.read_text(encoding="utf-8")
                self.assertIn("<svg", content)

    def test_02_environmental_assets_deterministic_motion(self) -> None:
        self.assertEqual(len(ENV_ASSET_SPECS), 6)
        for eid in ENV_ASSET_SPECS:
            self.assertTrue((ENV_ASSETS_DIR / f"{eid}.svg").is_file())
            s0 = get_env_asset_state(eid, 0.2, x=400, y=300, scale=1.2, speed=1.0, intensity=0.8, visible=True)
            s1 = get_env_asset_state(eid, 2.5, x=400, y=300, scale=1.2, speed=1.0, intensity=0.8, visible=True)
            self.assertNotEqual(s0, s1)
            s_hidden = get_env_asset_state(eid, 1.0, visible=False)
            self.assertFalse(s_hidden["visible"])

    def test_03_character_prop_attachments_and_interactions(self) -> None:
        gajju_attach = compute_attached_prop_placement(
            "gajju_elephant", "trunk_tip", "watering_pot", char_scene_x=640, char_ground_y=940, char_scale=0.6
        )
        chikki_attach = compute_attached_prop_placement(
            "chikki_squirrel", "right_paw", "golden_seed", char_scene_x=1180, char_ground_y=940, char_scale=0.6
        )
        self.assertGreater(gajju_attach["scene_x"], 640)
        self.assertLess(gajju_attach["scene_y"], 940)
        self.assertGreater(chikki_attach["scene_x"], 1180)

        pour = evaluate_prop_interaction("water", "watering_pot", 0.5)
        self.assertEqual(pour["state"], "pouring_water")
        restored = evaluate_prop_interaction("restore", "colorful_flower_plant", 0.7)
        self.assertEqual(restored["state"], "restored")

    def test_04_music_sfx_and_ambience_mp3_integrity(self) -> None:
        self.assertEqual(len(MUSIC_SPECS), 5)
        for m in MUSIC_SPECS:
            mp3 = MUSIC_DIR / f"{m['track_id']}.mp3"
            meta = json.loads((MUSIC_DIR / f"{m['track_id']}.metadata.json").read_text(encoding="utf-8"))
            self.assertTrue(verify_mp3_with_ffmpeg(mp3), f"FFmpeg failed music {mp3}")
            self.assertGreaterEqual(meta["duration_seconds"], 30.0)
            self.assertLessEqual(meta["duration_seconds"], 60.0)
            self.assertEqual(meta["approval_status"], "pending_review")

        self.assertEqual(len(SFX_SPECS), 12)
        for s in SFX_SPECS:
            mp3 = SFX_DIR / f"{s['sfx_id']}.mp3"
            self.assertTrue(verify_mp3_with_ffmpeg(mp3), f"FFmpeg failed SFX {mp3}")

        self.assertEqual(len(AMBIENCE_SPECS), 4)
        for a in AMBIENCE_SPECS:
            mp3 = AMBIENCE_DIR / f"{a['ambience_id']}.mp3"
            self.assertTrue(verify_mp3_with_ffmpeg(mp3), f"FFmpeg failed ambience {mp3}")

    def test_05_audio_mixer_ducking_mute_and_clipping_prevention(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_mp3 = Path(tmpdir) / "mix_test.mp3"
            res = mix_audio_layers(
                dialogue_samples=[0.45] * 24000 + [0.0] * 24000,
                music_segments=[{
                    "path": MUSIC_DIR / "happy_forest_morning.mp3",
                    "start_seconds": 0.0,
                    "end_seconds": 1.0,
                }],
                ambience_path=AMBIENCE_DIR / "peaceful_forest.mp3",
                sfx_events=[{"path": SFX_DIR / "gentle_surprise_effect.mp3", "time_seconds": 0.1}],
                output_mp3=tmp_mp3,
                dialogue_volume=1.0,
                music_volume=0.25,
                ambience_volume=0.12,
                sfx_volume=0.35,
            )
            self.assertTrue(verify_mp3_with_ffmpeg(tmp_mp3))
            self.assertEqual(res["final_clipped_samples"], 0)
            self.assertLessEqual(res["peak_linear"], 0.95)

            res_muted = mix_audio_layers(
                dialogue_samples=[0.2] * 12000,
                music_segments=[{"path": MUSIC_DIR / "happy_forest_morning.mp3", "start_seconds": 0.0, "end_seconds": 0.25}],
                mute_music=True,
                mute_ambience=True,
                mute_sfx=True,
            )
            self.assertEqual(res_muted["final_clipped_samples"], 0)

    def test_06_deterministic_asset_selector_and_approval_gate(self) -> None:
        sel = select_assets_for_context(
            "Chikki spots a glowing golden seed while Gajju pours water to restore the flowers.",
            location="chikki_flower_garden",
            action="water_and_restore",
            emotion="happy",
            object_interaction="watering_pot colorful_flower_plant",
            approved_only=False,
        )
        self.assertEqual(sel["background_id"], "chikki_flower_garden")
        self.assertEqual(sel["ambience_track"], "forest_garden_ambience")
        prop_ids = {p["prop_id"]: p["state"] for p in sel["props"]}
        self.assertEqual(prop_ids.get("colorful_flower_plant"), "restored")
        self.assertEqual(prop_ids.get("watering_pot"), "pouring_water")
        self.assertIn("water_pouring", sel["sfx_events"])
        self.assertIn("flower_restoration_chime", sel["sfx_events"])

        ov = select_assets_for_context(
            location="forest_riverbank",
            overrides={"music_track": "gentle_sadness", "ambience_track": "peaceful_forest"},
            approved_only=False,
        )
        self.assertEqual(ov["music_track"], "gentle_sadness")
        self.assertEqual(ov["ambience_track"], "peaceful_forest")

        gated = select_assets_for_context(location="chikki_flower_garden", approved_only=True)
        self.assertIsNone(gated["music_track"])
        self.assertEqual(gated["props"], [])
        self.assertGreater(len(gated["filtered_unapproved"]), 0)

    def test_07_html_studios_and_relative_audio_paths(self) -> None:
        for html_name in ("prop_audio_studio.html", "emotional_voice_animation_studio.html"):
            p = PREVIEWS_DIR / html_name
            self.assertTrue(p.is_file(), f"Missing {html_name}")
            txt = p.read_text(encoding="utf-8")
            self.assertIn('preload="metadata"', txt)
            self.assertNotIn("assets/themes/panchatantra/music/", txt)
            self.assertIn("../music/", txt)
            self.assertIn("../audio/ambience/", txt)
            self.assertIn("../sound_effects/", txt)

    def test_08_database_registration_and_pending_review(self) -> None:
        conn = sqlite3.connect(DEFAULT_DB_PATH)
        try:
            tables = {
                r[0]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            for expected in EXPECTED_TABLES:
                self.assertIn(expected, tables)

            pending_props = conn.execute(
                "SELECT prop_id, approval_status FROM props WHERE theme_id='panchatantra_enchanted_forest_v1'"
            ).fetchall()
            self.assertGreaterEqual(len(pending_props), 10)
            for pid, st in pending_props:
                if pid in {p["prop_id"] for p in PROP_DEFINITIONS}:
                    self.assertEqual(st, "pending_review")

            pending_music = conn.execute(
                "SELECT track_id, approval_status FROM music_tracks WHERE theme_id='panchatantra_enchanted_forest_v1'"
            ).fetchall()
            self.assertEqual(len(pending_music), 5)
            self.assertTrue(all(st == "pending_review" for _, st in pending_music))
        finally:
            conn.close()

        repo = AssetRepository(DEFAULT_DB_PATH)
        validation = repo.validate_asset_references(theme_id="panchatantra_enchanted_forest_v1")
        self.assertTrue(validation["valid"])
        self.assertEqual(validation["issues"], [])


if __name__ == "__main__":
    unittest.main()
