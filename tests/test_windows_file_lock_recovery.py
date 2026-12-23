"""Targeted regression tests for Windows file-lock resilience and non-OneDrive render scratch."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from storytoon.asset_database import compute_sha256
from storytoon.automation.fs_safety import (
    atomic_write_bytes,
    is_onedrive_path,
    resolve_render_scratch_root,
    safe_cleanup_temp_frames,
    safe_replace,
    safe_unlink,
)
from storytoon.automation.render_checkpoint import load_or_init_checkpoint, mark_segment_completed


class TestWindowsFileLockResilience(unittest.TestCase):
    def test_01_onedrive_scratch_isolation_and_override(self) -> None:
        od_work = Path(r"C:\Users\Example\OneDrive\Documents\Desktop\2d-cartoon-website\output\job_1\render_work")
        self.assertTrue(is_onedrive_path(od_work))
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"STORYTOON_RENDER_SCRATCH_DIR": tmp}, clear=False):
                scratch_dir, isolated = resolve_render_scratch_root(od_work)
            self.assertTrue(isolated)
            self.assertTrue(str(scratch_dir).startswith(str(Path(tmp).resolve())))

        with tempfile.TemporaryDirectory() as tmp:
            local_work = Path(tmp) / "render_work"
            if not is_onedrive_path(local_work):
                scratch_dir, isolated = resolve_render_scratch_root(local_work)
                self.assertFalse(isolated)
                self.assertEqual(scratch_dir, local_work / "_frames")

    def test_02_safe_replace_and_unlink_recover_from_transient_winerror32(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src = tmp_dir / "seg.tmp.mp4"
            dst = tmp_dir / "seg.mp4"
            src.write_bytes(b"new-mp4-bytes")

            orig_replace = Path.replace
            calls = {"n": 0}

            def flaky_replace(self_p: Path, target: Path) -> Path:
                calls["n"] += 1
                if self_p == src and calls["n"] <= 2:
                    err = PermissionError("sharing violation")
                    err.winerror = 32  # type: ignore[attr-defined]
                    raise err
                return orig_replace(self_p, target)

            with mock.patch.object(Path, "replace", flaky_replace):
                safe_replace(src, dst, max_attempts=5, initial_delay_s=0.005)
            self.assertEqual(calls["n"], 3)
            self.assertEqual(dst.read_bytes(), b"new-mp4-bytes")

            # Transient unlink recovery
            calls_u = {"n": 0}
            orig_unlink = Path.unlink

            def flaky_unlink(self_p: Path, missing_ok: bool = False) -> None:
                calls_u["n"] += 1
                if self_p == dst and calls_u["n"] <= 2:
                    err = PermissionError("locked by scanner")
                    err.winerror = 32  # type: ignore[attr-defined]
                    raise err
                return orig_unlink(self_p, missing_ok=missing_ok)

            with mock.patch.object(Path, "unlink", flaky_unlink):
                removed = safe_unlink(dst, max_attempts=5, initial_delay_s=0.005)
            self.assertTrue(removed)
            self.assertFalse(dst.exists())

    def test_03_cleanup_never_aborts_on_persistent_external_lock_and_atomic_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            frames = tmp_dir / "frames"
            frames.mkdir()
            locked_f = frames / "frame_000358.jpg"
            free_f = frames / "frame_000359.jpg"
            locked_f.write_bytes(b"jpg1")
            free_f.write_bytes(b"jpg2")

            orig_unlink = Path.unlink

            def always_locked_for_358(self_p: Path, missing_ok: bool = False) -> None:
                if self_p == locked_f:
                    err = PermissionError("held by OneDrive")
                    err.winerror = 32  # type: ignore[attr-defined]
                    raise err
                return orig_unlink(self_p, missing_ok=missing_ok)

            with mock.patch.object(Path, "unlink", always_locked_for_358):
                rep = safe_cleanup_temp_frames(frames)
            self.assertEqual(rep["removed_files"], 1)
            self.assertEqual(rep["locked_files"], [str(locked_f)])

            # Atomic write & checkpoint completion persistence
            mp4 = tmp_dir / "seg_05_scene_05.mp4"
            atomic_write_bytes(mp4, b"valid-seg-bytes")
            ckpt_p = tmp_dir / "render_checkpoint.json"
            segs = [
                {
                    "seg_index": 1,
                    "seg_id": "seg_05_scene_05",
                    "scene_id": "scene_05",
                    "start_frame": 0,
                    "end_frame": 30,
                    "frame_count": 30,
                    "start_seconds": 0.0,
                    "end_seconds": 1.0,
                    "duration_seconds": 1.0,
                }
            ]
            ckpt = load_or_init_checkpoint(ckpt_p, timeline_checksum="abc123", segments=segs)
            mark_segment_completed(ckpt, ckpt_p, seg_id="seg_05_scene_05", mp4_path=mp4, decoded_frames=30)
            saved = json.loads(ckpt_p.read_text(encoding="utf-8"))
            self.assertEqual(saved["segments"][0]["status"], "completed")
            self.assertEqual(saved["segments"][0]["sha256"], compute_sha256(mp4))
            self.assertEqual(saved["segments"][0]["decoded_frames"], 30)


if __name__ == "__main__":
    unittest.main()
