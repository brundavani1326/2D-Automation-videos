"""Automated tests for Meenu the Deer Telugu Gemini TTS (Aoede) voice audition, budget & riverbank demo."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import subprocess
import unittest

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation.audio_synthesis import TTSAuthorizationError, UnsupportedTTSProviderError, synthesize_story_dialogue_audio
from storytoon.automation.emotional_speech import build_emotional_style_direction
from storytoon.automation.speech_cache import inspect_wav_integrity
from storytoon.automation.voice_resolver import resolve_gemini_voices_for_blueprint
from storytoon.emotion_engine import resolve_character_animation_plan, resolve_emotional_voice_params
from storytoon.meenu_voice_audition import (
    AUDIT_DIR,
    MEENU_TELUGU_AUDITION_LINES,
    PREVIEWS_DIR,
    VOICE_REVIEW_DIR,
    _build_meenu_audition_plan,
)
from storytoon.video_config import get_ffmpeg


class MeenuVoiceAuditionTests(unittest.TestCase):
    def test_sqlite_voice_registry_preserves_cast_and_links_meenu_aoede_pending_review(self) -> None:
        conn = sqlite3.connect(str(DEFAULT_DB_PATH))
        conn.row_factory = sqlite3.Row
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])
            rows = conn.execute(
                "SELECT COALESCE(character_id, role) AS actor, language, voice_id, voice_approval_status "
                "FROM voice_profiles WHERE voice_provider='google_gemini_tts' AND is_active=1;"
            ).fetchall()
            self.assertTrue(all(r["voice_approval_status"] == "pending_review" for r in rows))
            by_key = {(r["actor"], r["language"]): r["voice_id"] for r in rows}
            self.assertEqual(by_key[("narrator", "te")], "sulafat")
            self.assertEqual(by_key[("gajju_elephant", "te")], "achird")
            self.assertEqual(by_key[("chikki_squirrel", "te")], "leda")
            self.assertEqual(by_key[("koko_monkey", "te")], "puck")
            self.assertEqual(by_key[("meenu_deer", "te")], "aoede")

            mchar = conn.execute(
                "SELECT te_voice_profile_id, approval_status FROM characters WHERE character_id='meenu_deer';"
            ).fetchone()
            self.assertEqual(mchar["te_voice_profile_id"], "meenu_gemini_te")
            self.assertEqual(mchar["approval_status"], "pending_review")
        finally:
            conn.close()

    def test_emotional_engine_and_voice_resolver_wire_meenu_without_trunk(self) -> None:
        for emo in ("happy", "sad", "excited", "shy"):
            style = build_emotional_style_direction(character_id="meenu_deer", language="te", emotion=emo)
            self.assertIn("spotted deer", style.lower())
            self.assertIn("telugu", style.lower())

        anim_exc = resolve_character_animation_plan("meenu_deer", "excited")
        self.assertNotEqual(anim_exc["body_animation"], "trunk_movement")
        vp = resolve_emotional_voice_params("meenu_deer", "te", "happy", 0.8)
        self.assertEqual(vp["voice_id"], "aoede")
        self.assertEqual(vp["voice_approval_status"], "pending_review")

        vr = resolve_gemini_voices_for_blueprint(
            {"language": "te"},
            resolved_character_ids=["gajju_elephant", "meenu_deer", "koko_monkey", "chikki_squirrel"],
            mode="review",
        )
        self.assertEqual(vr["missing_voices"], [])
        self.assertEqual(vr["selected_voices"]["meenu_deer"]["voice_id"], "aoede")

    def test_authorization_gate_and_edge_tts_prohibition(self) -> None:
        plan = _build_meenu_audition_plan()
        with self.assertRaises(TTSAuthorizationError):
            synthesize_story_dialogue_audio(plan, mode="authorized_live", api_authorized=False)

        bad_plan = {
            **plan,
            "selected_voices": {
                **plan["selected_voices"],
                "meenu_deer": {**plan["selected_voices"]["meenu_deer"], "provider": "edge_tts"},
            },
        }
        with self.assertRaises(UnsupportedTTSProviderError):
            synthesize_story_dialogue_audio(bad_plan, mode="offline_fixture")

    def test_three_telugu_samples_cached_valid_and_demo_mp4_synced(self) -> None:
        for item in MEENU_TELUGU_AUDITION_LINES:
            emo = item["emotion"]
            wav_p = VOICE_REVIEW_DIR / f"meenu_aoede_te_{emo}.wav"
            mp3_p = VOICE_REVIEW_DIR / f"meenu_aoede_te_{emo}.mp3"
            self.assertTrue(wav_p.is_file(), f"Missing {wav_p}")
            self.assertTrue(mp3_p.is_file(), f"Missing {mp3_p}")
            chk = inspect_wav_integrity(wav_p)
            self.assertTrue(chk["valid"], chk)
            self.assertEqual(chk["sample_rate"], 48000)
            self.assertGreater(chk["duration_seconds"], 1.0)
            self.assertLessEqual(chk["peak"], 0.99)

        demo_mp4 = VOICE_REVIEW_DIR / "meenu_deer_voice_demo.mp4"
        self.assertTrue(demo_mp4.is_file(), "Missing animated riverbank voice demo MP4")
        probe = subprocess.run(
            [get_ffmpeg(), "-hide_banner", "-i", str(demo_mp4)],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertIn("1920x1080", probe.stderr)
        self.assertIn("Video: h264", probe.stderr)
        self.assertIn("Audio: aac", probe.stderr)

        gal = PREVIEWS_DIR / "meenu_voice_audition_gallery.html"
        audit_json = AUDIT_DIR / "meenu_deer_voice_audit.json"
        audit_md = AUDIT_DIR / "meenu_deer_voice_audit.md"
        self.assertTrue(gal.is_file())
        self.assertTrue(audit_json.is_file())
        self.assertTrue(audit_md.is_file())
        payload = json.loads(audit_json.read_text(encoding="utf-8"))
        self.assertEqual(payload["animated_demo"]["background_id"], "peaceful_riverbank_ai_v3")
        self.assertTrue(payload["animated_demo"]["sync_checks"]["meenu_facing_correct_all_frames"])
        self.assertEqual(payload["animated_demo"]["sync_checks"]["listener_mouth_open_violations"], 0)
        self.assertTrue(payload["restrictions_honored"]["zero_edge_tts_fallback"])
        self.assertTrue(payload["restrictions_honored"]["zero_auto_approval"])
