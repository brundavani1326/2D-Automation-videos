"""Unit tests for custom character English and Telugu voice profile management."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from storytoon.custom_character_voices import (
    ROOT,
    VoiceProfileValidationError,
    check_voices_available,
    get_custom_character_voice,
    list_custom_character_voices,
    register_custom_character_voices,
    remove_custom_character_voices,
    validate_voice_profile,
)


class CustomCharacterVoiceProfilesTests(unittest.TestCase):
    def test_registers_reads_updates_and_deletes_en_and_te_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store_path = Path(tmp) / "voice_profiles_custom.json"

            entry = register_custom_character_voices(
                "kiran_hero",
                en_profile={
                    "voice": "en-IN-PrabhatNeural",
                    "display_name": "Kiran",
                    "rate": "+5%",
                    "pitch": "+6Hz",
                    "volume": "+0%",
                },
                te_profile={
                    "voice": "te-IN-MohanNeural",
                    "display_name": "Kiran",
                    "rate": "+4%",
                    "pitch": "+8Hz",
                },
                store_path=store_path,
            )
            self.assertIn("en", entry["languages"])
            self.assertIn("te", entry["languages"])

            en = get_custom_character_voice("kiran_hero", "en", store_path=store_path)
            te = get_custom_character_voice("kiran_hero", "te", store_path=store_path)
            self.assertEqual(en["voice"], "en-IN-PrabhatNeural")
            self.assertEqual(te["voice"], "te-IN-MohanNeural")
            self.assertIn("kiran_hero", list_custom_character_voices(store_path=store_path))

            self.assertTrue(remove_custom_character_voices("kiran_hero", store_path=store_path))
            self.assertEqual(list_custom_character_voices(store_path=store_path), {})

    def test_rejects_malformed_profiles_and_production_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store_path = Path(tmp) / "voice_profiles_custom.json"

            # Production character ID blocked
            with self.assertRaises(ValueError):
                register_custom_character_voices(
                    "leo",
                    en_profile={"voice": "en-IN-PrabhatNeural", "display_name": "Leo"},
                    store_path=store_path,
                )

            # Language/voice mismatch
            with self.assertRaises(VoiceProfileValidationError):
                validate_voice_profile(
                    "en",
                    {"voice": "te-IN-MohanNeural", "display_name": "Hero"},
                )

            # Malformed Edge-TTS voice name
            with self.assertRaises(VoiceProfileValidationError):
                validate_voice_profile("en", {"voice": "bad_voice", "display_name": "Hero"})

            # Out-of-bounds pitch and rate
            with self.assertRaises(VoiceProfileValidationError):
                validate_voice_profile(
                    "te",
                    {"voice": "te-IN-ShrutiNeural", "display_name": "Hero", "rate": "+250%"},
                )
            with self.assertRaises(VoiceProfileValidationError):
                validate_voice_profile(
                    "te",
                    {"voice": "te-IN-ShrutiNeural", "display_name": "Hero", "pitch": "-500Hz"},
                )

    def test_optional_voice_availability_check_uses_edge_tts_catalog(self) -> None:
        fake_catalog = [
            {"ShortName": "en-IN-PrabhatNeural"},
            {"ShortName": "te-IN-MohanNeural"},
        ]
        with patch("edge_tts.list_voices", new=AsyncMock(return_value=fake_catalog)):
            res = check_voices_available(["en-IN-PrabhatNeural", "te-IN-MohanNeural", "en-US-MissingNeural"])
        self.assertTrue(res["checked"])
        self.assertTrue(res["available"]["en-IN-PrabhatNeural"])
        self.assertTrue(res["available"]["te-IN-MohanNeural"])
        self.assertFalse(res["available"]["en-US-MissingNeural"])
        self.assertFalse(res["all_found"])

    def test_production_voice_files_remain_untouched_and_raju_isolated(self) -> None:
        en_prod = json.loads((ROOT / "assets" / "voices" / "voice_profiles.json").read_text(encoding="utf-8"))
        te_prod = json.loads((ROOT / "assets" / "voices" / "voice_profiles_te.json").read_text(encoding="utf-8"))
        self.assertEqual(set(en_prod.keys()), {"leo", "maya", "pip", "professor_oakley"})
        self.assertEqual(set(te_prod.keys()), {"leo", "maya", "pip", "professor_oakley"})

        raju_en = get_custom_character_voice("raju", "en")
        raju_te = get_custom_character_voice("raju", "te")
        self.assertEqual(raju_en["voice"], "en-IN-PrabhatNeural")
        self.assertEqual(raju_te["voice"], "te-IN-MohanNeural")


if __name__ == "__main__":
    unittest.main()
