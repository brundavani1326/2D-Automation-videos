"""Regression tests for Panchatantra Phase 2A voice audition catalog and gallery."""

from __future__ import annotations

import json
import sqlite3
import unittest
from pathlib import Path

from storytoon.animal_voices import (
    AUDITION_SPECS,
    DIALOGUE_SCRIPTS,
    VOICE_CANDIDATES_PATH,
    VOICE_GALLERY_PATH,
    _configure_edge_tts_ca_bundle,
)
from storytoon.asset_database import DEFAULT_DB_PATH, ROOT


class PanchatantraVoiceAuditionTests(unittest.TestCase):
    def test_18_audition_specs_cover_3_roles_2_languages_3_variations(self) -> None:
        self.assertEqual(len(AUDITION_SPECS), 18)
        counts: dict[tuple[str, str], int] = {}
        for spec in AUDITION_SPECS:
            role_key = spec["character_id"] or "narrator"
            counts[(role_key, spec["language"])] = counts.get((role_key, spec["language"]), 0) + 1
            # Ensure pitch adjustments stay mild and non-robotic (-10Hz..+10Hz)
            pitch_hz = int(spec["pitch"].replace("Hz", ""))
            self.assertGreaterEqual(pitch_hz, -10)
            self.assertLessEqual(pitch_hz, 10)
        for role_key in ("gajju_elephant", "chikki_squirrel", "narrator"):
            for lang in ("en", "te"):
                self.assertEqual(counts.get((role_key, lang)), 3)
                self.assertTrue(DIALOGUE_SCRIPTS[role_key][lang]["text"].strip())

    def test_ssl_verification_preserved(self) -> None:
        import edge_tts.network as edge_net
        import ssl

        _configure_edge_tts_ca_bundle()
        self.assertEqual(edge_net.SSL_CTX.verify_mode, ssl.CERT_REQUIRED)

    def test_voice_candidates_json_and_audition_gallery_valid(self) -> None:
        self.assertTrue(VOICE_CANDIDATES_PATH.is_file())
        data = json.loads(VOICE_CANDIDATES_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["total_candidates"], 18)
        self.assertEqual(data["voice_approval_status"], "pending_review")
        self.assertTrue(data["connectivity_diagnostic"]["ssl_verification_preserved"])

        # Never leave dummy zero-byte MP3s on disk; any listed audio must exist and be >= 1024 bytes
        for cand in data["candidates"]:
            self.assertEqual(cand["voice_approval_status"], "pending_review")
            ap = cand.get("preview_audio_path")
            if ap:
                p = ROOT / ap
                self.assertTrue(p.is_file())
                self.assertGreaterEqual(p.stat().st_size, 1024)

        self.assertTrue(VOICE_GALLERY_PATH.is_file())
        html = VOICE_GALLERY_PATH.read_text(encoding="utf-8")
        self.assertIn("gajju_elephant", html)
        self.assertIn("chikki_squirrel", html)
        self.assertIn("narrator", html)
        self.assertIn("../audio/voice_audition/", html)
        self.assertNotIn("../../../assets/", html)
        self.assertNotIn("assets/assets/", html)
        self.assertIn('preload="metadata"', html)
        self.assertIn('type="audio/mpeg"', html)
        self.assertIn("voice_candidates", html.replace("CANDIDATES", "voice_candidates"))

    def test_database_never_auto_approves_voices(self) -> None:
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            approved = conn.execute(
                "SELECT COUNT(*) FROM voice_profiles WHERE voice_approval_status = 'approved';"
            ).fetchone()[0]
        self.assertEqual(approved, 0)


if __name__ == "__main__":
    unittest.main()
