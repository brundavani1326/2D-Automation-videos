"""Automated test suite for StoryToon Phase 9B Step 2: Gemini Verification Preparation."""

from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.asset_repository import AssetRepository
from storytoon.automation import (
    AttemptBudgetExceededError,
    EXIT_ALL_VERIFIED,
    EXIT_BLOCKED_OR_ERROR,
    EXIT_PARTIAL_BUDGET_OR_FAILED,
    LiveVerificationBlockedError,
    attempt_local_raw_recovery,
    build_controlled_live_verification_plan,
    classify_gemini_error,
    execute_controlled_live_verification,
    inspect_existing_live_output_dir,
    resolve_gemini_voices_for_blueprint,
    select_tts_model_for_voice,
    select_voice_compatible_model,
    validate_synthesized_gemini_sample,
    verify_all_preserved_mp4_checksums,
)
from storytoon.automation.audio_synthesis import _is_retryable_status
from storytoon.automation.gemini_live_verifier import main as live_verifier_cli_main
from storytoon.automation.automation_backup import (
    PHASE8_DEMO_MP4,
    PHASE8_EN_TEST_MP4,
    PHASE8_TE_TEST_MP4,
)
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import PHASE4_DEMO_PATHS
from storytoon.automation.phase9b_gemini_preparation import (
    GEMINI_LIVE_PLAN_PATH,
    PHASE9B_PREP_JSON,
    PHASE9B_PREP_MD,
    PHASE9B_STEP3_JSON,
    PHASE9B_STEP3_MD,
    PHASE9B_STEP35_JSON,
    PHASE9B_STEP35_MD,
)
from storytoon.gemini_tts_provider import (
    LocalAudioProcessingError,
    LockedOutputFileError,
    transcode_audio_safely,
)


def _make_wav_bytes(duration_s: float = 0.6, sr: int = 48000, amp: int = 8000) -> bytes:
    import math
    import struct

    n = int(duration_s * sr)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        raw = bytearray()
        for i in range(n):
            v = int(amp * math.sin(2.0 * math.pi * 440.0 * (i / sr)))
            raw.extend(struct.pack("<h", v))
        wf.writeframes(bytes(raw))
    return buf.getvalue()


class _FakeModelsClient:
    """Fake google-genai client supporting models.list() and generate_content()."""

    def __init__(self, *, available_models: list[str], fail_tts_first_n: int = 0) -> None:
        self.available_models = available_models
        self.fail_tts_first_n = fail_tts_first_n
        self.calls: list[dict[str, str]] = []
        self.models = self

    def list(self) -> list[object]:
        return [SimpleNamespace(name=f"models/{m}") for m in self.available_models]

    def generate_content(self, *, model: str, contents: object, config: object = None) -> object:
        self.calls.append({"model": model})
        # First call if text model returns JSON story structure
        if "3.5-flash" in model or "response_mime_type" in str(config):
            payload = {
                "title": "Test",
                "moral": "Be kind",
                "language": "en",
                "scenes": [
                    {
                        "scene_number": 1,
                        "scene_title": "Scene 1",
                        "setting": "forest_pathway_v2",
                        "lighting": "morning",
                        "characters": ["gajju_elephant", "chikki_squirrel"],
                        "props": [],
                        "dialogue": [
                            {"speaker": "gajju_elephant", "emotion": "happy", "action": "talking", "text": "Hello!"}
                        ],
                    }
                ],
            }
            return SimpleNamespace(text=json.dumps(payload))

        tts_calls = [c for c in self.calls if "tts" in c["model"]]
        if len(tts_calls) <= self.fail_tts_first_n:
            err = RuntimeError("HTTP 503 unavailable")
            err.code = 503  # type: ignore[attr-defined]
            raise err

        wav_b = _make_wav_bytes()
        part = SimpleNamespace(inline_data=SimpleNamespace(data=wav_b, mime_type="audio/wav"))
        return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])


class TestPhase9BGeminiPreparation(unittest.TestCase):
    def test_zero_runtime_warning_across_automation_clis(self) -> None:
        for mod, args in (
            ("storytoon.automation.production_preflight", ["--help"]),
            ("storytoon.automation.gemini_live_verifier", ["plan"]),
        ):
            proc = subprocess.run(
                [sys.executable, "-W", "error::RuntimeWarning", "-m", mod, *args],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("RuntimeWarning", proc.stderr)

    def test_voice_and_language_specific_model_compatibility_corrected(self) -> None:
        # Resolve voices for English & Telugu and verify SQLite compatibility metadata is honored!
        en_v = resolve_gemini_voices_for_blueprint(
            {"language": "en"},
            resolved_character_ids=["gajju_elephant", "chikki_squirrel", "koko_monkey"],
            mode="review",
        )["selected_voices"]
        te_v = resolve_gemini_voices_for_blueprint(
            {"language": "te"},
            resolved_character_ids=["gajju_elephant", "chikki_squirrel", "koko_monkey"],
            mode="review",
        )["selected_voices"]

        self.assertEqual(en_v["narrator"]["voice_id"], "sulafat")
        self.assertEqual(en_v["gajju_elephant"]["voice_id"], "achird")
        self.assertEqual(en_v["chikki_squirrel"]["voice_id"], "leda")
        self.assertEqual(en_v["koko_monkey"]["voice_id"], "puck")
        self.assertEqual(en_v["koko_monkey"]["preferred_tts_model"], "gemini-2.5-flash-preview-tts")

        # Crucial Task 2 regression check: Telugu Leda & Puck do NOT support gemini-3.8-flash-tts!
        self.assertNotIn("gemini-3.8-flash-tts", te_v["chikki_squirrel"]["supported_models"])
        self.assertEqual(select_tts_model_for_voice(te_v["chikki_squirrel"]), "gemini-3.8-flash-lite-tts")
        self.assertNotIn("gemini-3.8-flash-tts", te_v["koko_monkey"]["supported_models"])
        self.assertEqual(select_tts_model_for_voice(te_v["koko_monkey"]), "gemini-2.5-flash-preview-tts")

        # Live plan MUST reflect Telugu compatibility accurately and NOT assign gemini-3.8-flash-tts to TE Leda/Puck
        plan = build_controlled_live_verification_plan()
        self.assertFalse(plan["executed"])
        self.assertEqual(plan["planned_requests_count"], 5)
        te_steps = [s for s in plan["planned_requests"] if s.get("language") == "te"]
        self.assertEqual(len(te_steps), 2)
        for st in te_steps:
            self.assertNotEqual(st["preferred_model"], "gemini-3.8-flash-tts")
            self.assertNotIn("gemini-3.8-flash-tts", st["compatible_models"])

        # Dynamic live filtering: never assume registered model works until live list confirms it
        sel = select_voice_compatible_model(
            {"voice_profile_id": "chikki_gemini_te", "language": "te", "voice_id": "leda", "registered_compatible_models": ["gemini-3.8-flash-lite-tts", "gemini-2.5-flash-preview-tts"]},
            live_available_models={"gemini-2.5-flash-preview-tts"},
        )
        self.assertEqual(sel["selected_model"], "gemini-2.5-flash-preview-tts")
        self.assertTrue(sel["live_api_availability_verified"])

    def test_unauthorized_free_tier_and_5_attempt_budget_guards(self) -> None:
        with self.assertRaises(LiveVerificationBlockedError):
            execute_controlled_live_verification(api_authorized=False, confirm_live_api=True, free_tier_verified=True)
        with self.assertRaises(LiveVerificationBlockedError):
            execute_controlled_live_verification(api_authorized=True, confirm_live_api=False, free_tier_verified=True)
        with self.assertRaises(LiveVerificationBlockedError):
            execute_controlled_live_verification(api_authorized=True, confirm_live_api=True, free_tier_verified=False)
        with self.assertRaises(AttemptBudgetExceededError):
            execute_controlled_live_verification(api_authorized=True, confirm_live_api=True, free_tier_verified=True, max_total_attempts=6)

        # Pass 1 two-pass reservation: even if 1st TTS call fails on Pass 1, remaining tasks STILL get their 1st reserved attempt!
        fake_budget = _FakeModelsClient(
            available_models=[
                "gemini-3.5-flash-lite",
                "gemini-3.8-flash-tts",
                "gemini-3.8-flash-lite-tts",
                "gemini-2.5-flash-preview-tts",
                "gemini-3.1-flash-tts-preview",
            ],
            fail_tts_first_n=1,
        )
        with tempfile.TemporaryDirectory() as tmp:
            res_p = execute_controlled_live_verification(
                api_authorized=True,
                confirm_live_api=True,
                free_tier_verified=True,
                max_total_attempts=5,
                out_dir=Path(tmp),
                mock_genai_client=fake_budget,
            )
            self.assertEqual(res_p["status"], "partial_budget_exhausted")
            self.assertTrue(res_p["budget_exhausted"])
            self.assertEqual(res_p["attempts_used"], 5)
            # text_analysis_ping + gajju + chikki + koko succeeded; ONLY narrator failed on Pass 1 & was queued cleanly!
            self.assertIn("koko_gemini_te", res_p["completed_steps"])
            self.assertEqual([f["step_id"] for f in res_p["failed_steps"]], ["narrator_gemini_en"])
            self.assertTrue((Path(tmp) / "live_verification_checkpoint.json").is_file())
            self.assertTrue((Path(tmp) / "live_verification_report.json").is_file())

            # Resume cleanly on the SAME out_dir -> skips 4 completed steps and finishes narrator with 1 single attempt!
            fake_resume = _FakeModelsClient(
                available_models=[
                    "gemini-3.5-flash-lite",
                    "gemini-3.8-flash-tts",
                    "gemini-3.8-flash-lite-tts",
                    "gemini-2.5-flash-preview-tts",
                    "gemini-3.1-flash-tts-preview",
                ],
                fail_tts_first_n=0,
            )
            res_r = execute_controlled_live_verification(
                api_authorized=True,
                confirm_live_api=True,
                free_tier_verified=True,
                max_total_attempts=5,
                resume=True,
                out_dir=Path(tmp),
                mock_genai_client=fake_resume,
            )
            self.assertTrue(res_r["all_verified"])
            self.assertEqual(res_r["attempts_used"], 1)
            self.assertEqual(len(fake_resume.calls), 1)
            self.assertEqual(len(res_r["tts_samples"]), 4)

            # Partial CLI exit code check: unauthorized CLI returns EXIT_BLOCKED_OR_ERROR (2)
            rc_blk = live_verifier_cli_main(["verify-live"])
            self.assertEqual(rc_blk, EXIT_BLOCKED_OR_ERROR)

            # Inspect existing live output dir marks legacy untracked WAVs honestly without fabricating metadata
            aud_p9 = inspect_existing_live_output_dir(ROOT / "output" / "automation_phase9b_live_check")
            self.assertTrue(any(x["wav_valid"] for x in aud_p9["tts_files"]))

            # Error classifier distinguishes auth, 404 model_unavailable, 429 daily quota, and 503 transient
            e401 = RuntimeError("Unauthorized")
            e401.code = 401  # type: ignore[attr-defined]
            e404 = RuntimeError("Model not found")
            e404.code = 404  # type: ignore[attr-defined]
            e429d = RuntimeError("Free tier perday quota exceeded")
            e429d.code = 429  # type: ignore[attr-defined]
            e503 = RuntimeError("Service unavailable")
            e503.code = 503  # type: ignore[attr-defined]
            self.assertEqual(classify_gemini_error(e401)["category"], "auth_error")
            self.assertFalse(classify_gemini_error(e401)["retryable"])
            self.assertEqual(classify_gemini_error(e404)["category"], "model_unavailable")
            self.assertTrue(classify_gemini_error(e404)["try_fallback_model"])
            self.assertEqual(classify_gemini_error(e429d)["category"], "daily_quota_exhausted")
            self.assertFalse(classify_gemini_error(e429d)["retryable"])
            self.assertEqual(classify_gemini_error(e503)["category"], "retryable_transient")
            self.assertTrue(classify_gemini_error(e503)["retryable"])

        # Mocked happy run succeeds cleanly with <= 5 calls & validates audio while requiring listening review
        fake_ok = _FakeModelsClient(
            available_models=[
                "gemini-3.5-flash-lite",
                "gemini-3.8-flash-tts",
                "gemini-3.8-flash-lite-tts",
                "gemini-2.5-flash-preview-tts",
                "gemini-3.1-flash-tts-preview",
            ],
            fail_tts_first_n=0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = execute_controlled_live_verification(
                api_authorized=True,
                confirm_live_api=True,
                free_tier_verified=True,
                max_total_attempts=5,
                out_dir=Path(tmp),
                mock_genai_client=fake_ok,
            )
            self.assertEqual(res["attempts_used"], 5)
            self.assertTrue(res["listening_review_required"])
            self.assertEqual(len(res["tts_samples"]), 4)
            for s in res["tts_samples"]:
                self.assertTrue(s["validation"]["valid"])
                self.assertTrue(s["validation"]["listening_review_required"])
                self.assertFalse(s["validation"]["pronunciation_human_reviewed"])

    def test_audio_validation_catches_clipping_silence_and_mismatch_and_checks_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clip_wav = Path(tmp) / "clip.wav"
            clip_wav.write_bytes(_make_wav_bytes(amp=32760))
            v_clip = validate_synthesized_gemini_sample(
                clip_wav,
                expected_voice_id="sulafat",
                expected_language="en",
                expected_text="Hello",
                metadata={"provider": "google_gemini_tts", "voice_id": "leda", "language": "en", "spoken_text": "Hello"},
            )
            self.assertFalse(v_clip["valid"])
            self.assertTrue(v_clip["clipped"])
            self.assertGreaterEqual(len(v_clip["issues"]), 2)

        # Reports, 40 preserved videos, 36 preservation files & DB integrity
        for rp in (
            GEMINI_LIVE_PLAN_PATH,
            PHASE9B_PREP_JSON,
            PHASE9B_PREP_MD,
            PHASE9B_STEP3_JSON,
            PHASE9B_STEP3_MD,
            PHASE9B_STEP35_JSON,
            PHASE9B_STEP35_MD,
        ):
            self.assertTrue(rp.is_file(), f"Missing Phase 9B report: {rp}")

        p36 = verify_36_preservation_checkpoint()
        self.assertTrue(p36["intact"])
        self.assertEqual(p36["checked_count"], 36)
        m29 = verify_all_preserved_mp4_checksums()
        self.assertTrue(m29["all_verified"])
        for rel in (list(PHASE3_DEMO_PATHS) + list(PHASE4_DEMO_PATHS) + [PHASE8_DEMO_MP4, PHASE8_EN_TEST_MP4, PHASE8_TE_TEST_MP4]):
            self.assertTrue((ROOT / rel).is_file())

        repo = AssetRepository(db_path=DEFAULT_DB_PATH, base_root=ROOT)
        self.assertTrue(repo.validate_asset_references()["valid"])
        with contextlib.closing(sqlite3.connect(DEFAULT_DB_PATH)) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])

    def test_ffmpeg_error_classification_separation_no_429_substring_bug(self) -> None:
        # FFmpeg Windows unsigned exit 4294967283 (-13 EACCES) MUST NOT look like HTTP 429!
        ff_eacces = subprocess.CalledProcessError(
            4294967283,
            ["ffmpeg.exe", "-y", "-i", "in.raw.wav", "out.wav"],
            stderr="Permission denied",
        )
        cls_ff = classify_gemini_error(ff_eacces)
        self.assertEqual(cls_ff["category"], "ffmpeg_subprocess_failure")
        self.assertEqual(cls_ff["detail_category"], "windows_permission_denied")
        self.assertEqual(cls_ff["signed_code"], -13)
        self.assertTrue(cls_ff["is_local"])
        self.assertFalse(cls_ff["retryable"])
        self.assertFalse(cls_ff["try_fallback_model"])
        self.assertFalse(_is_retryable_status(ff_eacces))

        # Generic FFmpeg failure
        ff_gen = subprocess.CalledProcessError(1, ["ffmpeg.exe", "-i", "bad.wav", "out.wav"], stderr="Invalid stream")
        cls_gen = classify_gemini_error(ff_gen)
        self.assertEqual(cls_gen["category"], "ffmpeg_subprocess_failure")
        self.assertFalse(cls_gen["retryable"])
        self.assertFalse(cls_gen["try_fallback_model"])

        # Windows PermissionError vs LockedOutputFileError vs LocalAudioProcessingError
        perm_err = PermissionError(13, "Access is denied")
        cls_perm = classify_gemini_error(perm_err)
        self.assertEqual(cls_perm["category"], "windows_permission_denied")
        self.assertTrue(cls_perm["is_local"])
        self.assertFalse(cls_perm["retryable"])

        lock_err = LockedOutputFileError("Locked by media player")
        cls_lock = classify_gemini_error(lock_err)
        self.assertEqual(cls_lock["category"], "locked_output_file")
        self.assertTrue(cls_lock["is_local"])
        self.assertFalse(cls_lock["retryable"])

        local_err = LocalAudioProcessingError("Corrupt MP3")
        cls_loc = classify_gemini_error(local_err)
        self.assertEqual(cls_loc["category"], "local_audio_processing_failure")
        self.assertTrue(cls_loc["is_local"])
        self.assertFalse(cls_loc["retryable"])

        # Actual structured Gemini API HTTP 429 vs 503
        api_429 = RuntimeError("RESOURCE_EXHAUSTED")
        api_429.code = 429  # type: ignore[attr-defined]
        api_429.status = "RESOURCE_EXHAUSTED"  # type: ignore[attr-defined]
        cls_429 = classify_gemini_error(api_429)
        self.assertEqual(cls_429["category"], "rate_limit_429")
        self.assertFalse(cls_429["is_local"])
        self.assertTrue(cls_429["retryable"])
        self.assertTrue(_is_retryable_status(api_429))

        api_503 = RuntimeError("UNAVAILABLE")
        api_503.code = 503  # type: ignore[attr-defined]
        api_503.status = "UNAVAILABLE"  # type: ignore[attr-defined]
        cls_503 = classify_gemini_error(api_503)
        self.assertEqual(cls_503["category"], "retryable_transient")
        self.assertFalse(cls_503["is_local"])
        self.assertTrue(_is_retryable_status(api_503))

    def test_windows_locked_output_fallback_raw_preservation_and_local_retry(self) -> None:
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            locked_wav = out_dir / "locked_sample.wav"
            locked_mp3 = out_dir / "locked_sample.mp3"
            raw_wav = out_dir / "locked_sample.raw.wav"
            original_bytes = _make_wav_bytes(duration_s=0.4)
            locked_wav.write_bytes(original_bytes)

            # Hold a real Windows FILE_SHARE_READ lock simulating an open media player
            lock_ctx: contextlib.AbstractContextManager[object]
            if sys.platform == "win32":
                import ctypes
                from ctypes import wintypes

                class _WinFileLock:
                    def __init__(self, p: Path) -> None:
                        self.p = p
                        self.handle = None

                    def __enter__(self) -> "_WinFileLock":
                        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                        # FILE_SHARE_READ (1) ONLY -> blocks overwrite/delete/FFmpeg -y
                        self.handle = k32.CreateFileW(str(self.p), 0x80000000, 1, None, 3, 0x80, None)
                        assert self.handle not in (None, 0, wintypes.HANDLE(-1).value)
                        return self

                    def __exit__(self, *args: object) -> None:
                        if self.handle:
                            ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle(self.handle)

                lock_ctx = _WinFileLock(locked_wav)
            else:
                lock_ctx = patch("storytoon.gemini_tts_provider.is_file_locked", return_value=(True, "locked"))

            with lock_ctx:
                # 1. With allow_versioned_fallback=False, fails cleanly with LockedOutputFileError BEFORE overwriting original
                with self.assertRaises(LockedOutputFileError):
                    transcode_audio_safely(
                        _make_wav_bytes(duration_s=0.7),
                        locked_wav,
                        locked_mp3,
                        raw_save_path=raw_wav,
                        preserve_raw=True,
                        allow_versioned_fallback=False,
                        max_local_retries=0,
                    )
                self.assertTrue(raw_wav.is_file())
                self.assertEqual(locked_wav.read_bytes(), original_bytes)

                # 2. With allow_versioned_fallback=True, safely writes _v2 without touching locked original!
                res_fb = transcode_audio_safely(
                    _make_wav_bytes(duration_s=0.7),
                    locked_wav,
                    locked_mp3,
                    raw_save_path=raw_wav,
                    preserve_raw=True,
                    allow_versioned_fallback=True,
                )
                self.assertTrue(res_fb["fallback_used"])
                self.assertEqual(Path(res_fb["wav_path"]).name, "locked_sample_v2.wav")
                self.assertTrue(Path(res_fb["wav_path"]).is_file())
                self.assertTrue(Path(res_fb["mp3_path"]).is_file())
                self.assertEqual(locked_wav.read_bytes(), original_bytes)

            # 3. Local-only FFmpeg retry succeeds without any API call when first local FFmpeg attempt transiently fails
            real_run = subprocess.run
            calls = {"n": 0}

            def _flaky_ffmpeg(*args: object, **kwargs: object) -> object:
                cmd = args[0] if args else kwargs.get("args", [])
                if isinstance(cmd, (list, tuple)) and cmd and "ffmpeg" in str(cmd[0]).lower() and ".tmp." in str(cmd[-1]):
                    calls["n"] += 1
                    if calls["n"] == 1:
                        raise subprocess.CalledProcessError(1, list(cmd), stderr="Transient local hiccup")
                return real_run(*args, **kwargs)  # type: ignore[arg-type]

            with patch("storytoon.gemini_tts_provider.subprocess.run", side_effect=_flaky_ffmpeg):
                res_retry = transcode_audio_safely(
                    _make_wav_bytes(duration_s=0.6),
                    out_dir / "retry_ok.wav",
                    out_dir / "retry_ok.mp3",
                    raw_save_path=out_dir / "retry_ok.raw.wav",
                    preserve_raw=True,
                    max_local_retries=2,
                )
            self.assertEqual(res_retry["local_attempts"], 2)
            # Temp files cleaned up; raw file preserved!
            self.assertEqual(list(out_dir.glob("*.tmp.*")), [])
            self.assertTrue((out_dir / "retry_ok.raw.wav").is_file())

    def test_raw_preservation_avoids_duplicate_api_call_and_resumes_two_remaining_steps(self) -> None:
        from unittest.mock import patch

        fake = _FakeModelsClient(
            available_models=[
                "gemini-3.5-flash-lite",
                "gemini-3.8-flash-tts",
                "gemini-3.8-flash-lite-tts",
                "gemini-2.5-flash-preview-tts",
                "gemini-3.1-flash-tts-preview",
            ],
            fail_tts_first_n=0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)

            # Fail FFmpeg for ALL local attempts when gajju_gemini_en transcodes -> API ran ONCE, raw saved BEFORE FFmpeg!
            with patch(
                "storytoon.automation.gemini_live_verifier.transcode_audio_safely",
                side_effect=subprocess.CalledProcessError(4294967283, ["ffmpeg", "in.raw.wav", "gajju.wav"], stderr="Permission denied"),
            ):
                res_fail = execute_controlled_live_verification(
                    api_authorized=True,
                    confirm_live_api=True,
                    free_tier_verified=True,
                    max_total_attempts=5,
                    out_dir=out_dir,
                    mock_genai_client=fake,
                )
            # Only 5 Pass-1 calls (no Pass-2 Gemini fallback triggered on FFmpeg 4294967283!)
            self.assertEqual(res_fail["attempts_used"], 5)
            self.assertTrue(res_fail["text_analysis_valid"])
            self.assertIn("text_analysis_ping", res_fail["completed_steps"])
            for failed in res_fail["failed_steps"]:
                self.assertEqual(failed["last_error"]["category"], "ffmpeg_subprocess_failure")
                self.assertFalse(failed["last_error"]["retryable"])
                self.assertFalse(failed["last_error"]["try_fallback_model"])
            self.assertTrue((out_dir / "gajju_gemini_en.raw.wav").is_file())
            self.assertTrue((out_dir / "gajju_gemini_en.raw.json").is_file())

            # Zero-API local recovery completes ALL failed TTS steps with ZERO additional Gemini API calls!
            rec = attempt_local_raw_recovery(out_dir)
            self.assertEqual(rec["api_calls_used"], 0)
            self.assertEqual(len(rec["recovered_steps"]), 4)
            fake_resume_zero = _FakeModelsClient(
                available_models=fake.available_models,
                fail_tts_first_n=0,
            )
            res_after = execute_controlled_live_verification(
                api_authorized=True,
                confirm_live_api=True,
                free_tier_verified=True,
                max_total_attempts=2,
                resume=True,
                out_dir=out_dir,
                mock_genai_client=fake_resume_zero,
            )
            self.assertTrue(res_after["all_verified"])
            self.assertEqual(res_after["attempts_used"], 0)
            self.assertEqual(len(fake_resume_zero.calls), 0)

        # Also test resuming an isolated checkpoint shaped with legacy 4294967283 FFmpeg errors (2 outstanding steps -> max 2 calls)
        with tempfile.TemporaryDirectory() as tmp2:
            copy_dir = Path(tmp2)
            fake_init = _FakeModelsClient(available_models=fake.available_models, fail_tts_first_n=0)
            execute_controlled_live_verification(
                api_authorized=True,
                confirm_live_api=True,
                free_tier_verified=True,
                max_total_attempts=5,
                out_dir=copy_dir,
                mock_genai_client=fake_init,
            )
            ckpt_obj = json.loads((copy_dir / "live_verification_checkpoint.json").read_text(encoding="utf-8"))
            ckpt_obj["status"] = "partial_budget_exhausted"
            for sid, mname in (
                ("gajju_gemini_en", "gemini-3.8-flash-tts"),
                ("chikki_gemini_te", "gemini-3.8-flash-lite-tts"),
            ):
                for ext in (".wav", ".mp3", ".json", ".raw.wav", ".raw.json"):
                    (copy_dir / f"{sid}{ext}").unlink(missing_ok=True)
                legacy_err = {
                    "code": 429,
                    "category": "rate_limit_429",
                    "retryable": True,
                    "try_fallback_model": True,
                    "message": f"Command 'ffmpeg.exe ... {sid}.wav' returned non-zero exit status 4294967283.",
                }
                ckpt_obj["steps"][sid]["status"] = "failed"
                ckpt_obj["steps"][sid]["tried_models"] = [mname]
                ckpt_obj["steps"][sid]["model_used"] = None
                ckpt_obj["steps"][sid]["wav_path"] = None
                ckpt_obj["steps"][sid]["mp3_path"] = None
                ckpt_obj["steps"][sid]["meta_path"] = None
                ckpt_obj["steps"][sid]["raw_wav_path"] = None
                ckpt_obj["steps"][sid]["raw_meta_path"] = None
                ckpt_obj["steps"][sid]["raw_audio_saved"] = False
                ckpt_obj["steps"][sid]["last_error"] = legacy_err
                ckpt_obj["steps"][sid]["attempts"] = [
                    {"attempt_index": 3, "pass": "pass_1_initial", "model": mname, "status": "failed", "error": legacy_err}
                ]
            (copy_dir / "live_verification_checkpoint.json").write_text(json.dumps(ckpt_obj, indent=2), encoding="utf-8")

            fake_two = _FakeModelsClient(
                available_models=fake.available_models,
                fail_tts_first_n=0,
            )
            res_two = execute_controlled_live_verification(
                api_authorized=True,
                confirm_live_api=True,
                free_tier_verified=True,
                max_total_attempts=2,
                resume=True,
                out_dir=copy_dir,
                mock_genai_client=fake_two,
            )
            self.assertTrue(res_two["all_verified"])
            self.assertEqual(res_two["attempts_used"], 2)
            # Confirmed primary models were NOT wrongly skipped on resume despite prior 4294967283 FFmpeg error!
            self.assertEqual(
                [c["model"] for c in fake_two.calls],
                ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"],
            )


if __name__ == "__main__":
    unittest.main()
