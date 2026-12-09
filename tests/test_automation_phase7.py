"""Automated test suite for StoryToon Automation Phase 7: Audio & 30 FPS Master Timeline Engine."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.asset_repository import AssetRepository
from storytoon.automation import verify_all_preserved_mp4_checksums
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.audio_synthesis import (
    TTSAuthorizationError,
    UnsupportedTTSProviderError,
    synthesize_story_dialogue_audio,
)
from storytoon.automation.audio_validation import (
    validate_audio_manifest_and_mix,
    validate_master_timeline_integrity,
)
from storytoon.automation.automatic_lip_sync import (
    RMS_LIP_SYNC_LIMITATION_NOTE,
    compute_dialogue_lip_sync_tracks,
)
from storytoon.automation.dialogue_timing import (
    DurationLimitExceededError,
    compute_actual_dialogue_timings,
)
from storytoon.automation.emotional_speech import (
    build_emotional_style_direction,
    prepare_spoken_utterance,
)
from storytoon.automation.master_timeline_builder import build_master_timeline_bundle
from storytoon.automation.master_timeline_builder import main as timeline_cli_main
from storytoon.automation.master_timeline_schema import validate_master_timeline_schema
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import (
    ENGLISH_SAMPLE_MD,
    PHASE4_DEMO_PATHS,
    TELUGU_SAMPLE_TXT,
    write_sample_scripts,
)
from storytoon.automation.phase7_studio_and_reports import (
    PHASE7_REPORT_JSON_PATH,
    PHASE7_REPORT_MD_PATH,
    STUDIO_HTML_PATH,
    write_cached_demo_script,
)
from storytoon.automation.speech_cache import inspect_wav_integrity, verify_cached_audio_entry
from storytoon.automation.story_audio_mixer import select_scene_ambience_and_music
from storytoon.automation.subtitle_engine import generate_subtitles_from_timing, write_subtitle_files
from storytoon.gemini_tts_provider import PRIMARY_GEMINI_TTS_MODEL


def _make_fake_pcm_wav_bytes(duration_s: float = 0.8, sr: int = 48000) -> bytes:
    """Create a valid non-silent WAV byte buffer for mock genai responses."""
    import io
    import math
    import struct

    n = int(duration_s * sr)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            v = int(8500 * math.sin(2.0 * math.pi * 440.0 * (i / sr)))
            frames.extend(struct.pack("<h", v))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class _Fake429ThenOkClient:
    """Fake genai client raising transient 429/503 twice before succeeding."""

    def __init__(self, fail_times: int = 2) -> None:
        self.fail_times = fail_times
        self.calls = 0
        self.models = self

    def generate_content(self, **_: object) -> object:
        self.calls += 1
        if self.calls <= self.fail_times:
            err = RuntimeError("HTTP 429 rate limit exceeded")
            err.code = 429  # type: ignore[attr-defined]
            raise err
        wav_b = _make_fake_pcm_wav_bytes()
        part = SimpleNamespace(inline_data=SimpleNamespace(data=wav_b, mime_type="audio/wav"))
        return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])


class TestPhase7SpeechAndCacheValidation(unittest.TestCase):
    def test_emotional_speech_prep_and_non_gemini_provider_blocked(self) -> None:
        clean = prepare_spoken_utterance("  Hello [pause] friends!  ")
        self.assertEqual(clean, "Hello friends!")

        style_en = build_emotional_style_direction(character_id="gajju_elephant", language="en", emotion="happy")
        style_te = build_emotional_style_direction(character_id="chikki_squirrel", language="te", emotion="curious")
        self.assertIn("elephant", style_en.lower())
        self.assertIn("telugu", style_te.lower())

        plan = json.loads(json.dumps(resolve_blueprint_assets(ENGLISH_SAMPLE_MD, mode="review")["resolved_scene_plan"]))
        plan["selected_voices"]["narrator"]["provider"] = "edge_tts"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(UnsupportedTTSProviderError):
                synthesize_story_dialogue_audio(
                    plan,
                    mode="cached_only",
                    cache_dir=Path(tmp) / "cache",
                    output_audio_dir=Path(tmp) / "audio",
                )

    def test_corrupted_and_silent_wav_rejected_and_api_auth_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            bad_wav = tmp_p / "corrupt.wav"
            bad_wav.write_bytes(b"NOT_A_WAV_FILE_12345")
            chk_bad = inspect_wav_integrity(bad_wav)
            self.assertFalse(chk_bad["valid"])

            silent_wav = tmp_p / "silent.wav"
            with wave.open(str(silent_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(48000)
                wf.writeframes(b"\x00\x00" * 24000)
            chk_sil = inspect_wav_integrity(silent_wav)
            self.assertFalse(chk_sil["valid"])
            self.assertIn("silent", chk_sil["reason"])

            meta = tmp_p / "corrupt.json"
            meta.write_text(json.dumps({"provider": "google_gemini_tts", "wav_path": str(bad_wav)}), encoding="utf-8")
            self.assertFalse(verify_cached_audio_entry(meta)["valid"])

            plan = resolve_blueprint_assets(ENGLISH_SAMPLE_MD, mode="review")["resolved_scene_plan"]
            with self.assertRaises(TTSAuthorizationError):
                synthesize_story_dialogue_audio(
                    plan,
                    mode="authorized_live",
                    api_authorized=False,
                    cache_dir=tmp_p / "c",
                    output_audio_dir=tmp_p / "a",
                )

            with self.assertRaises(TTSAuthorizationError):
                synthesize_story_dialogue_audio(
                    plan,
                    mode="production",
                    api_authorized=True,
                    cache_dir=tmp_p / "c",
                    output_audio_dir=tmp_p / "a",
                )

    def test_bounded_retry_on_429_and_production_rejects_mocked(self) -> None:
        plan = resolve_blueprint_assets(ENGLISH_SAMPLE_MD, mode="review")["resolved_scene_plan"]
        # Trim to 1 dialogue line for fast isolated retry verification
        plan_one = json.loads(json.dumps(plan))
        plan_one["scenes"] = [plan_one["scenes"][0]]
        plan_one["scenes"][0]["dialogue_events"] = [plan_one["scenes"][0]["dialogue_events"][0]]

        fake_ok = _Fake429ThenOkClient(fail_times=2)
        with tempfile.TemporaryDirectory() as tmp:
            res = synthesize_story_dialogue_audio(
                plan_one,
                mode="authorized_live",
                model=PRIMARY_GEMINI_TTS_MODEL,
                cache_dir=Path(tmp) / "c1",
                output_audio_dir=Path(tmp) / "a1",
                api_authorized=True,
                mock_genai_client=fake_ok,
                max_retries=3,
                backoff_base_s=0.01,
            )
            self.assertEqual(res["retry_events"], 2)
            self.assertEqual(res["entries"][0]["status"], "synthesized_live")

            # Exceeding max_retries must fail clearly
            fake_always_429 = _Fake429ThenOkClient(fail_times=10)
            with self.assertRaises(RuntimeError):
                synthesize_story_dialogue_audio(
                    plan_one,
                    mode="authorized_live",
                    cache_dir=Path(tmp) / "c2",
                    output_audio_dir=Path(tmp) / "a2",
                    api_authorized=True,
                    mock_genai_client=fake_always_429,
                    max_retries=2,
                    backoff_base_s=0.01,
                )


class TestPhase7MasterTimelineAndSubtitles(unittest.TestCase):
    def test_cached_only_real_gemini_reuse_and_explicit_cache_miss(self) -> None:
        demo_md = write_cached_demo_script()
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Exact cached real Google Gemini speech demo
            cached_res = build_master_timeline_bundle(
                demo_md,
                plan_mode="review",
                audio_mode="cached_only",
                out_dir=Path(tmp) / "real_cached",
            )
            self.assertTrue(cached_res["completed"])
            self.assertEqual(cached_res["speech_cache_report"]["cache_hits"], 4)
            self.assertEqual(cached_res["speech_cache_report"]["cache_misses"], 0)
            self.assertEqual(cached_res["speech_cache_report"]["live_api_calls"], 0)
            self.assertFalse(cached_res["audio_manifest"]["contains_mocked_audio"])
            self.assertTrue(cached_res["timeline_validation_report"]["valid"])
            self.assertTrue(cached_res["audio_validation_report"]["valid"])
            self.assertGreater(cached_res["master_timeline"]["total_duration_seconds"], 25.0)
            self.assertLessEqual(cached_res["master_timeline"]["total_duration_seconds"], 300.0)

            # 2. Novel script in cached_only hits clean cache_miss without generating fake audio
            miss_res = build_master_timeline_bundle(
                ENGLISH_SAMPLE_MD,
                plan_mode="review",
                audio_mode="cached_only",
                cache_dir=Path(tmp) / "empty_cache",
                out_dir=Path(tmp) / "miss_out",
            )
            self.assertFalse(miss_res["completed"])
            self.assertEqual(miss_res["reason"], "missing_cached_audio")
            self.assertGreater(miss_res["speech_cache_report"]["cache_misses"], 0)
            self.assertEqual(miss_res["speech_cache_report"]["live_api_calls"], 0)

    def test_english_and_telugu_offline_timelines_lip_sync_mix_and_subtitles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            en_res = build_master_timeline_bundle(
                ENGLISH_SAMPLE_MD,
                plan_mode="review",
                audio_mode="offline_fixture",
                cache_dir=tmp_p / "en_c",
                out_dir=tmp_p / "en_o",
            )
            te_res = build_master_timeline_bundle(
                TELUGU_SAMPLE_TXT,
                plan_mode="review",
                audio_mode="offline_fixture",
                cache_dir=tmp_p / "te_c",
                out_dir=tmp_p / "te_o",
            )

            for label, res in (("en", en_res), ("te", te_res)):
                self.assertTrue(res["completed"], label)
                tl = res["master_timeline"]
                # Mocked audio must NEVER report production_ready
                self.assertTrue(tl["rendering_readiness"]["contains_mocked_audio"])
                self.assertFalse(tl["rendering_readiness"]["ready_for_production"])
                self.assertTrue(validate_master_timeline_schema(tl)["valid"])
                self.assertTrue(validate_master_timeline_integrity(tl)["valid"])
                self.assertTrue(res["audio_validation_report"]["valid"])
                self.assertIn("RMS", tl["lip_sync_note"])

                # 48 kHz mono mixed audio exists & passes verification
                mix_wav = Path(tl["mixed_audio_path"])
                if not mix_wav.is_absolute():
                    mix_wav = ROOT / mix_wav
                self.assertTrue(mix_wav.is_file())
                with wave.open(str(mix_wav), "rb") as wf:
                    self.assertEqual(wf.getframerate(), 48000)
                    self.assertEqual(wf.getnchannels(), 1)

                # Narrator frames suppress character mouths; non-speaking listeners keep mouths closed
                for fr in tl["frames"]:
                    spk = fr["speaker_id"]
                    for cid, cstate in fr["characters"].items():
                        if spk in (None, "narrator") or cid != spk:
                            self.assertEqual(cstate["viseme"], "closed")

            # Telugu subtitles retain Telugu UTF-8 script verbatim
            te_srt = (tmp_p / "te_o" / "subtitles.srt").read_text(encoding="utf-8")
            te_vtt = (tmp_p / "te_o" / "subtitles.vtt").read_text(encoding="utf-8")
            self.assertIn("WEBVTT", te_vtt)
            self.assertTrue(any("\u0c00" <= ch <= "\u0c7f" for ch in te_srt))
            self.assertIn("Noto Sans Telugu", te_res["subtitles"]["font_family"])

            # Context-matched ambience differs cleanly between bamboo & waterfall scenes
            bamboo_amb, bamboo_mus = select_scene_ambience_and_music("bamboo_forest_v2", "morning")
            water_amb, water_mus = select_scene_ambience_and_music("forest_waterfall_v2", "golden_hour")
            self.assertEqual(bamboo_amb.name, "gentle_wind_leaves.mp3")
            self.assertEqual(water_amb.name, "flowing_river.mp3")
            self.assertNotEqual(bamboo_mus.name, water_mus.name)

    def test_duration_limit_over_300s_raises_without_truncation(self) -> None:
        plan = resolve_blueprint_assets(ENGLISH_SAMPLE_MD, mode="review")["resolved_scene_plan"]
        # Fake audio manifest whose single line reports 305.0s exceeds hard 300s limit cleanly
        ev = plan["scenes"][0]["dialogue_events"][0]
        with tempfile.TemporaryDirectory() as tmp:
            long_wav = Path(tmp) / "fake_long.wav"
            long_wav.write_bytes(_make_fake_pcm_wav_bytes(0.5))
            # Check direct validation & timing guard
            bad_manifest = {
                "mode": "cached_only",
                "entries": [
                    {
                        "scene_id": plan["scenes"][0]["scene_id"],
                        "turn_id": ev["turn_id"],
                        "speaker_id": ev["speaker_id"],
                        "voice_name": "sulafat",
                        "language": "en",
                        "emotion": "neutral",
                        "text": ev["text"],
                        "status": "cache_hit",
                        "wav_path": str(long_wav),
                        "duration_seconds": 305.0,
                        "is_mocked": False,
                    }
                ],
            }
            # Direct DurationLimitExceededError guard via subtitle/timing helper
            with self.assertRaises(DurationLimitExceededError):
                # Force 305s duration via tiny turn pause + large scene pause across > 300s
                compute_actual_dialogue_timings(
                    resolved_scene_plan=plan,
                    audio_manifest={
                        "entries": [
                            {
                                "scene_id": sc["scene_id"],
                                "turn_id": d["turn_id"],
                                "speaker_id": d["speaker_id"],
                                "voice_name": "sulafat",
                                "language": "en",
                                "emotion": d["emotion"],
                                "text": d["text"],
                                "wav_path": str(long_wav),
                                "is_mocked": False,
                            }
                            for sc in plan["scenes"]
                            for d in sc["dialogue_events"]
                        ]
                    },
                    scene_post_pause_s=160.0,
                )


class TestPhase7CLISchemaStudioAndPreservation(unittest.TestCase):
    def test_cli_dry_run_and_full_outputs_plus_preservation(self) -> None:
        samples = write_sample_scripts()
        with tempfile.TemporaryDirectory() as tmp:
            dry_out = Path(tmp) / "dry_run_out"
            rc_dry = timeline_cli_main([
                "build",
                "--input", str(samples["en_md"]),
                "--audio-mode", "offline_fixture",
                "--out-dir", str(dry_out),
                "--dry-run",
            ])
            self.assertEqual(rc_dry, 0)
            self.assertFalse(dry_out.exists(), "--dry-run must not write outputs to out_dir")

            real_out = Path(tmp) / "cli_full_out"
            # Resolve to file first to verify CLI also handles resolved_scene_plan.json input
            res_p6 = resolve_blueprint_assets(ENGLISH_SAMPLE_MD, mode="review")["resolved_scene_plan"]
            plan_json = Path(tmp) / "resolved_scene_plan.json"
            plan_json.write_text(json.dumps(res_p6), encoding="utf-8")

            # Use temporary patch of DEFAULT cache or let offline run clean
            rc_full = timeline_cli_main([
                "build",
                "--input", str(plan_json),
                "--audio-mode", "offline_fixture",
                "--out-dir", str(real_out),
            ])
            self.assertEqual(rc_full, 0)
            for fname in (
                "audio_manifest.json",
                "speech_cache_report.json",
                "dialogue_timing.json",
                "master_timeline.json",
                "subtitles.srt",
                "subtitles.vtt",
                "mixed_audio.wav",
                "audio_validation_report.json",
                "timeline_validation_report.json",
            ):
                self.assertTrue((real_out / fname).is_file(), f"Missing CLI Phase 7 artifact: {fname}")

        # Verify Review Studio HTML & Audit Reports exist with real SVG & audio integration
        self.assertTrue(STUDIO_HTML_PATH.is_file())
        studio_html = STUDIO_HTML_PATH.read_text(encoding="utf-8")
        for tok in ("<audio", "cached_real_speech_demo", "english_sample_offline", "telugu_sample_offline", "gajju_elephant"):
            self.assertIn(tok, studio_html)
        self.assertTrue(PHASE7_REPORT_JSON_PATH.is_file())
        self.assertTrue(PHASE7_REPORT_MD_PATH.is_file())

        # Preservation: 36 baseline files + all 37 existing MP4s + SQLite integrity & zero auto-approvals
        p36 = verify_36_preservation_checkpoint()
        self.assertTrue(p36["intact"])
        self.assertEqual(p36["checked_count"], 36)
        m29 = verify_all_preserved_mp4_checksums()
        self.assertTrue(m29["all_verified"])
        for rel in (PHASE3_DEMO_PATHS + PHASE4_DEMO_PATHS):
            self.assertTrue((ROOT / rel).is_file())

        repo = AssetRepository(db_path=DEFAULT_DB_PATH, base_root=ROOT)
        self.assertTrue(repo.validate_asset_references()["valid"])
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            deer = conn.execute(
                "SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';"
            ).fetchone()[0]
        self.assertEqual(deer, "concept_draft")


if __name__ == "__main__":
    unittest.main()
