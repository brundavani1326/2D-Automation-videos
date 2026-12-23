"""Backend integration & security tests for StoryToon Phase 10B media, streaming, & upload routes."""

from __future__ import annotations

import base64
import contextlib
import io
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation.asset_registry import verify_all_preserved_mp4_checksums
from storytoon.automation.automation_backup import (
    PHASE8_DEMO_MP4,
    PHASE8_EN_TEST_MP4,
    PHASE8_TE_TEST_MP4,
)
from storytoon.automation.human_approval_workflow import DEFAULT_APPROVAL_LEDGER_PATH
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import PHASE4_DEMO_PATHS
from storytoon.backend.app import create_app
from storytoon.backend.config import BackendSettings


def _make_isolated_env(tmp_dir: Path) -> tuple[BackendSettings, Path]:
    db_copy = tmp_dir / "storytoon_10b_test.db"
    ledger_copy = tmp_dir / "human_approval_ledger.json"
    reg_copy = tmp_dir / "video_export_registry.json"
    shutil.copy2(DEFAULT_DB_PATH, db_copy)
    if DEFAULT_APPROVAL_LEDGER_PATH.is_file():
        shutil.copy2(DEFAULT_APPROVAL_LEDGER_PATH, ledger_copy)
    else:
        ledger_copy.write_text(
            json.dumps({"schema_version": "1.0", "updated_at": "", "assets": {}, "scripts": {}}, indent=2),
            encoding="utf-8",
        )
    jobs_root = ROOT / "output" / f"_test_phase10b_{tmp_dir.name}"
    jobs_root.mkdir(parents=True, exist_ok=True)
    settings = BackendSettings(
        host="127.0.0.1",
        port=8000,
        db_path=db_copy,
        ledger_path=ledger_copy,
        base_root=ROOT,
        jobs_output_root=jobs_root,
    )
    return settings, reg_copy


class TestPhase10BBackendEndpoints(unittest.TestCase):
    def test_media_voice_samples_video_range_stream_and_magnific_upload_security(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings, reg_copy = _make_isolated_env(Path(tmp))
            app = create_app(settings, registry_json_path=reg_copy, start_worker=False, create_migration_backup=False)
            uploaded_rel_file: Path | None = None
            try:
                with TestClient(app) as client:
                    # 1. Themes endpoint
                    th = client.get("/api/assets/themes")
                    self.assertEqual(th.status_code, 200)
                    self.assertGreaterEqual(th.json()["count"], 1)

                    # 2. Safe asset media serving + strict security blocks
                    ok_svg = client.get("/api/assets/media", params={"path": "assets/themes/panchatantra/characters/gajju_elephant/base.svg"})
                    self.assertEqual(ok_svg.status_code, 200)
                    self.assertIn("image/svg+xml", ok_svg.headers.get("content-type", ""))

                    for bad in (
                        ".env",
                        "database/storytoon.db",
                        "../.env",
                        "storytoon/config.py",
                        "assets/themes/panchatantra/.hidden.svg",
                        "assets/themes/panchatantra/metadata/theme.json",
                    ):
                        blk = client.get("/api/assets/media", params={"path": bad})
                        self.assertEqual(blk.status_code, 403, f"Expected 403 for {bad}, got {blk.status_code}")

                    # 3. Voice sample playback endpoint
                    voices_res = client.get("/api/assets/voices")
                    self.assertEqual(voices_res.status_code, 200)
                    voices = voices_res.json()["voices"]
                    self.assertGreaterEqual(len(voices), 8)
                    with_sample = [v for v in voices if v.get("sample_available")]
                    self.assertGreaterEqual(len(with_sample), 1)
                    smp = client.get(with_sample[0]["sample_url"])
                    self.assertEqual(smp.status_code, 200)
                    self.assertTrue(
                        smp.headers.get("content-type", "").startswith("audio/"),
                        smp.headers.get("content-type"),
                    )

                    # 4. Video listing, HTTP Range 206 streaming, & real JPEG thumbnail
                    vids_res = client.get("/api/videos")
                    self.assertEqual(vids_res.status_code, 200)
                    vids = [v for v in vids_res.json()["videos"] if v.get("file_exists")]
                    self.assertGreaterEqual(len(vids), 1)
                    vid = vids[0]
                    rng = client.get(vid["stream_url"], headers={"Range": "bytes=0-1023"})
                    self.assertEqual(rng.status_code, 206)
                    self.assertEqual(rng.headers.get("accept-ranges"), "bytes")
                    self.assertTrue((rng.headers.get("content-range") or "").startswith("bytes 0-1023/"))
                    self.assertEqual(len(rng.content), 1024)

                    bad_rng = client.get(vid["stream_url"], headers={"Range": "bytes=999999999999-9999999999999"})
                    self.assertEqual(bad_rng.status_code, 416)

                    thumb = client.get(vid["thumbnail_url"])
                    self.assertEqual(thumb.status_code, 200)
                    self.assertEqual(thumb.headers.get("content-type"), "image/jpeg")
                    self.assertGreater(len(thumb.content), 1000)

                    # 5. Magnific upload validation (reject <1920x1080 background, reject script SVG, accept valid 1920x1080 PNG strictly pending_review)
                    small_buf = io.BytesIO()
                    Image.new("RGB", (640, 360), color=(20, 90, 60)).save(small_buf, format="PNG")
                    bad_dim = client.post(
                        "/api/assets/magnific/upload",
                        json={
                            "asset_kind": "background",
                            "asset_id": "test_small_mag_bg",
                            "display_name": "Too Small BG",
                            "filename": "small.png",
                            "content_base64": base64.b64encode(small_buf.getvalue()).decode(),
                            "register_asset": True,
                        },
                    )
                    self.assertEqual(bad_dim.status_code, 400)

                    bad_svg = client.post(
                        "/api/assets/magnific/upload",
                        json={
                            "asset_kind": "background",
                            "asset_id": "test_bad_svg_bg",
                            "display_name": "Bad Script SVG",
                            "filename": "evil.svg",
                            "content_base64": base64.b64encode(b"<svg><script>alert(1)</script></svg>").decode(),
                            "register_asset": True,
                        },
                    )
                    self.assertEqual(bad_svg.status_code, 400)

                    valid_buf = io.BytesIO()
                    Image.new("RGB", (1920, 1080), color=(34, 110, 72)).save(valid_buf, format="PNG")
                    ok_up = client.post(
                        "/api/assets/magnific/upload",
                        json={
                            "asset_kind": "background",
                            "asset_id": "_unit_test_mag_bg_10b",
                            "display_name": "Unit Test Magnific Glade",
                            "filename": "glade.png",
                            "content_base64": base64.b64encode(valid_buf.getvalue()).decode(),
                            "register_asset": True,
                        },
                    )
                    self.assertEqual(ok_up.status_code, 200, ok_up.text)
                    up_json = ok_up.json()
                    self.assertEqual(up_json["approval_status"], "pending_review")
                    self.assertEqual(up_json["record"]["source_attribution"], "magnific_ai_imported")
                    uploaded_rel_file = ROOT / up_json["stored_relative_path"]
                    self.assertTrue(uploaded_rel_file.is_file())
            finally:
                shutil.rmtree(settings.jobs_output_root, ignore_errors=True)
                if uploaded_rel_file and uploaded_rel_file.is_file():
                    uploaded_rel_file.unlink(missing_ok=True)
                    meta_companion = uploaded_rel_file.with_suffix(".metadata.json")
                    meta_companion.unlink(missing_ok=True)

        # Confirm baseline files, 40 videos, and live DB integrity remain 100% intact
        p36 = verify_36_preservation_checkpoint()
        self.assertTrue(p36["intact"])
        m29 = verify_all_preserved_mp4_checksums()
        self.assertTrue(m29["all_verified"])
        for rel in (list(PHASE3_DEMO_PATHS) + list(PHASE4_DEMO_PATHS) + [PHASE8_DEMO_MP4, PHASE8_EN_TEST_MP4, PHASE8_TE_TEST_MP4]):
            self.assertTrue((ROOT / rel).is_file())
        with contextlib.closing(sqlite3.connect(DEFAULT_DB_PATH)) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check;").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
