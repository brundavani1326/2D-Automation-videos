"""Phase 10B Frontend & Full-Stack Integration Audit Report generator (zero live API calls)."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, utc_now_iso
from storytoon.automation.asset_registry import verify_all_preserved_mp4_checksums
from storytoon.automation.automation_backup import (
    PHASE8_DEMO_MP4,
    PHASE8_EN_TEST_MP4,
    PHASE8_TE_TEST_MP4,
)
from storytoon.automation.human_approval_workflow import build_asset_approval_inventory
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import PHASE4_DEMO_PATHS

AUDIT_DIR = ROOT / "output" / "audit"
PHASE10B_REPORT_JSON = AUDIT_DIR / "phase10b_frontend_report.json"
PHASE10B_REPORT_MD = AUDIT_DIR / "phase10b_frontend_report.md"
BROWSER_VERIFICATION_JSON = AUDIT_DIR / "phase10b_browser_verification.json"


def generate_phase10b_report(*, db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    now = utc_now_iso()

    inv = build_asset_approval_inventory(db_path=db_path, base_root=ROOT)
    p36 = verify_36_preservation_checkpoint()
    m29 = verify_all_preserved_mp4_checksums()
    extra_11_ok = all(
        (ROOT / rel).is_file()
        for rel in (list(PHASE3_DEMO_PATHS) + list(PHASE4_DEMO_PATHS) + [PHASE8_DEMO_MP4, PHASE8_EN_TEST_MP4, PHASE8_TE_TEST_MP4])
    )
    total_videos = (29 if m29["all_verified"] else 0) + (11 if extra_11_ok else 0)

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        fk_issues = conn.execute("PRAGMA foreign_key_check;").fetchall()
        stories_cnt = conn.execute("SELECT COUNT(*) FROM stories;").fetchone()[0]
        exports_cnt = conn.execute("SELECT COUNT(*) FROM video_exports;").fetchone()[0]
        chars_cnt = conn.execute("SELECT COUNT(*) FROM characters;").fetchone()[0]
        bgs_cnt = conn.execute("SELECT COUNT(*) FROM backgrounds;").fetchone()[0]
        voices_cnt = conn.execute(
            "SELECT COUNT(*) FROM voice_profiles WHERE voice_provider='google_gemini_tts' AND is_active=1;"
        ).fetchone()[0]

    browser_chk = (
        json.loads(BROWSER_VERIFICATION_JSON.read_text(encoding="utf-8"))
        if BROWSER_VERIFICATION_JSON.is_file()
        else {"ok": False}
    )

    payload: dict[str, Any] = {
        "phase": "StoryToon — Phase 10B: Complete Frontend Website Development",
        "generated_at": now,
        "frontend_stack": [
            "React 18",
            "TypeScript",
            "Vite 6",
            "Tailwind CSS 3",
            "React Router DOM 6",
            "TanStack Query 5",
            "Lucide React",
            "Vitest + Testing Library",
        ],
        "frontend_pages": [
            {"route": "/", "page": "DashboardPage"},
            {"route": "/create", "page": "CreateCartoonPage"},
            {"route": "/storyboard", "page": "StoryboardPage"},
            {"route": "/characters", "page": "CharactersPage"},
            {"route": "/backgrounds", "page": "BackgroundsPage"},
            {"route": "/voices", "page": "VoiceStudioPage"},
            {"route": "/generation", "page": "GenerationStudioPage"},
            {"route": "/videos", "page": "VideosPage"},
            {"route": "/approvals", "page": "AssetApprovalPage"},
        ],
        "database_metrics": {
            "integrity": integrity,
            "foreign_key_ok": len(fk_issues) == 0,
            "stories": stories_cnt,
            "video_exports": exports_cnt,
            "characters": chars_cnt,
            "backgrounds": bgs_cnt,
            "active_gemini_voices": voices_cnt,
            "total_tracked_assets": inv["total_assets"],
            "approved_assets": inv["summary_counts"].get("approved", 0),
            "pending_review_assets": inv["summary_counts"].get("pending_review", 0),
        },
        "browser_verification": browser_chk,
        "preservation": {
            "original_36_intact": bool(p36["intact"]),
            "original_36_count": int(p36["checked_count"]),
            "total_verified_videos": total_videos,
        },
        "new_live_gemini_calls": 0,
        "urls": {
            "frontend": "http://127.0.0.1:5173",
            "backend": "http://127.0.0.1:8000",
        },
        "startup_command": "powershell -NoProfile -ExecutionPolicy Bypass -File .\\start_storytoon.ps1",
    }

    PHASE10B_REPORT_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# StoryToon Phase 10B — Complete Frontend Audit Report",
        "",
        f"- **Generated At:** {now}",
        f"- **Frontend URL:** `http://127.0.0.1:5173`",
        f"- **Backend URL:** `http://127.0.0.1:8000`",
        f"- **SQLite Integrity:** `{integrity}` (`foreign_key_ok={len(fk_issues) == 0}`, `approved_assets={inv['summary_counts'].get('approved', 0)}/{inv['total_assets']}`)",
        f"- **Preservation:** `{p36['checked_count']}/36` original files intact, `{total_videos}` preserved MP4 videos intact.",
        "- **New Live Gemini API Calls:** `0`",
        "",
        "## Implemented Pages",
        "",
    ]
    for p in payload["frontend_pages"]:
        lines.append(f"- `{p['route']}` — `{p['page']}`")
    lines.extend([
        "",
        "## Browser E2E Verification",
        "",
        f"- **Passed:** `{browser_chk.get('ok')}`",
        f"- **Console Errors:** `{len(browser_chk.get('console_errors', []))}`",
        f"- **Page Errors:** `{len(browser_chk.get('page_errors', []))}`",
        f"- **HTTP >=500 Failures:** `{len(browser_chk.get('http_500_failures', []))}`",
        f"- **Mobile (390x844) Horizontal Overflow:** `{browser_chk.get('mobile_horizontal_overflow_px')} px`",
        f"- **Screenshots:** `{len(browser_chk.get('screenshots', []))}` captured under `output/audit/phase10b_screenshots/`",
        "",
        "## Windows Startup Command",
        "",
        "```powershell",
        "powershell -NoProfile -ExecutionPolicy Bypass -File .\\start_storytoon.ps1",
        "```",
    ])
    PHASE10B_REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    print(json.dumps(generate_phase10b_report(), indent=2, ensure_ascii=False))
