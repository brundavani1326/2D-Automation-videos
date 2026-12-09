"""Playwright Chromium verification of story_planning_studio.html & Phase 3 audit reports."""

from __future__ import annotations

import functools
import http.server
import json
import socketserver
import threading
from pathlib import Path
from typing import Any

from PIL import Image
from playwright.sync_api import sync_playwright

from storytoon.asset_database import DEFAULT_DB_PATH, compute_sha256
from storytoon.asset_repository import AssetRepository

ROOT_DIR = Path(__file__).resolve().parent.parent
STORY_DIR = ROOT_DIR / "stories" / "panchatantra" / "the_elephant_who_forgot_his_strength"
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
AUDIT_DIR = ROOT_DIR / "output" / "audit"
CHECKPOINT_PATH = AUDIT_DIR / "preservation_checkpoint.json"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def _start_http() -> tuple[socketserver.TCPServer, int]:
    httpd = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(_QuietHandler, directory=str(ROOT_DIR)))
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port


def verify_storyboard_resolutions() -> list[dict[str, Any]]:
    checks = []
    for i in range(1, 11):
        p = PLAN_DIR / "storyboard" / f"scene_{i:02d}.png"
        with Image.open(p) as im:
            checks.append({"scene_id": f"scene_{i:02d}", "width": im.width, "height": im.height, "path": str(p.relative_to(ROOT_DIR)).replace("\\", "/")})
    return checks


def verify_story_studio_chromium() -> dict[str, Any]:
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    httpd, port = _start_http()
    base = f"http://127.0.0.1:{port}"
    http_errors: list[dict[str, Any]] = []
    js_errors: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1440, "height": 950})
            page = ctx.new_page()
            page.on("response", lambda r: http_errors.append({"url": r.url, "status": r.status}) if r.status >= 400 else None)
            page.on("pageerror", lambda err: js_errors.append(str(err)))

            page.goto(f"{base}/assets/themes/panchatantra/previews/story_planning_studio.html", wait_until="networkidle")
            page.wait_for_timeout(600)

            # Verify every single storyboard image (1..10) loads cleanly on switching scenes
            loaded_images: list[dict[str, Any]] = []
            for idx in range(10):
                page.select_option("#sceneSelect", str(idx))
                page.wait_for_timeout(120)
                info = page.evaluate("""() => {
                    const img = document.getElementById('storyboardImg');
                    return {
                        src: img.getAttribute('src'),
                        complete: img.complete,
                        naturalWidth: img.naturalWidth,
                        naturalHeight: img.naturalHeight
                    };
                }""")
                loaded_images.append(info)

            # Switch to Telugu and inspect Scene 4
            page.select_option("#langSelect", "te")
            page.select_option("#sceneSelect", "3")
            page.wait_for_timeout(200)
            te_heading = page.locator("#storyTitleHeading").text_content()
            page.screenshot(path=str(AUDIT_DIR / "story_planning_studio_te_screenshot.png"))

            # Switch back to EN Scene 1 for clean EN screenshot
            page.select_option("#langSelect", "en")
            page.select_option("#sceneSelect", "0")
            page.wait_for_timeout(200)
            en_heading = page.locator("#storyTitleHeading").text_content()
            page.screenshot(path=str(AUDIT_DIR / "story_planning_studio_en_screenshot.png"))
            ctx.close()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    return {
        "http_errors": http_errors,
        "js_errors": js_errors,
        "all_storyboard_images_loaded": all(i["complete"] and i["naturalWidth"] == 1920 and i["naturalHeight"] == 1080 for i in loaded_images),
        "storyboard_checks_count": len(loaded_images),
        "en_heading": en_heading,
        "te_heading": te_heading,
        "screenshots": [
            "output/audit/story_planning_studio_en_screenshot.png",
            "output/audit/story_planning_studio_te_screenshot.png",
        ],
    }


def _iter_checkpoint_entries(obj: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(obj, dict):
        if "path" in obj and "sha256" in obj:
            found.append(obj)
        else:
            for v in obj.values():
                found.extend(_iter_checkpoint_entries(v))
    elif isinstance(obj, list):
        for v in obj:
            found.extend(_iter_checkpoint_entries(v))
    return found


def verify_checkpoint() -> dict[str, Any]:
    data = json.loads(CHECKPOINT_PATH.read_text(encoding="utf-8"))
    entries = _iter_checkpoint_entries(data)
    mismatches = []
    for ent in entries:
        fp = ROOT_DIR / ent["path"]
        if not fp.is_file() or compute_sha256(fp) != ent["sha256"]:
            mismatches.append(ent["path"])
    return {"total": len(entries), "matched": len(entries) - len(mismatches), "mismatches": mismatches}


def generate_phase3_audit_reports() -> dict[str, Any]:
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    sb_res = verify_storyboard_resolutions()
    studio_audit = verify_story_studio_chromium()
    ckpt = verify_checkpoint()

    meta = json.loads((STORY_DIR / "story_metadata.json").read_text(encoding="utf-8"))
    plan_en = json.loads((PLAN_DIR / "scene_plan_en.json").read_text(encoding="utf-8"))
    plan_te = json.loads((PLAN_DIR / "scene_plan_te.json").read_text(encoding="utf-8"))
    missing = json.loads((PLAN_DIR / "missing_assets_report.json").read_text(encoding="utf-8"))
    checklist = json.loads((PLAN_DIR / "required_asset_approval_checklist.json").read_text(encoding="utf-8"))
    db_stats = AssetRepository(DEFAULT_DB_PATH).get_database_stats()

    report = {
        "phase": "panchatantra_phase_3",
        "story_title_en": meta["title_en"],
        "story_title_te": meta["title_te"],
        "story_files": [
            f"stories/panchatantra/the_elephant_who_forgot_his_strength/{fn}"
            for fn in ("story_en.txt", "story_te.txt", "story_en.json", "story_te.json", "story_metadata.json", "storyboard.md")
        ],
        "word_counts": meta["word_counts"],
        "scene_count": meta["scene_count"],
        "estimated_durations": {
            "en": plan_en["duration_summary"],
            "te": plan_te["duration_summary"],
        },
        "ai_planning_mode": plan_en["ai_planning_mode"],
        "ai_status_reason": plan_en["ai_status_reason"],
        "assets_selected": {
            "characters": meta["characters"],
            "backgrounds": meta["environments"],
            "props": meta["props"],
            "environmental_assets": meta["environmental_assets"],
            "music": sorted({s["music_mood"] for s in plan_en["scenes"] if s.get("music_mood")}),
            "ambience": sorted({s["ambience"] for s in plan_en["scenes"] if s.get("ambience")}),
        },
        "missing_assets": missing,
        "approval_checklist_summary": {
            "total_required": checklist["total_required_assets"],
            "approved_count": checklist["approved_count"],
            "pending_or_unapproved_count": checklist["pending_or_unapproved_count"],
            "production_gate_ready": checklist["production_gate_ready"],
        },
        "storyboard_resolutions": sb_res,
        "browser_verification": studio_audit,
        "database_stats": db_stats,
        "preservation_checkpoint": ckpt,
        "remaining_limitations": [
            "All Panchatantra assets and provisional Variation 1 voice profiles currently have 'pending_review' / unapproved status and require explicit human approval before production rendering.",
            "Story durations (EN 234.99s, TE 251.77s) are pre-synthesis planning estimates; actual synthesized Edge-TTS durations must be measured and re-validated in the next animation phase before video rendering.",
            "Scene planning used deterministic local structured fixtures in the offline sandbox rather than live Gemini API execution.",
        ],
        "ready_for_full_story_animation": False,
        "ready_for_human_review_and_next_phase": True,
    }

    (AUDIT_DIR / "panchatantra_phase3_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        "# StoryToon — Panchatantra Phase 3 Audit Report",
        "",
        f"- **Story Title:** {meta['title_en']} / {meta['title_te']}",
        f"- **Word Counts:** EN={meta['word_counts']['en']} words | TE={meta['word_counts']['te']} words",
        f"- **Scenes:** {meta['scene_count']} scenes",
        f"- **Estimated Durations (Pre-Synthesis Estimate Only):** EN={plan_en['duration_summary']['total_estimated_seconds']}s | TE={plan_te['duration_summary']['total_estimated_seconds']}s (hard cap <= 300s)",
        f"- **AI Planning Mode:** `{plan_en['ai_planning_mode']}` ({plan_en['ai_status_reason']})",
        f"- **Missing Assets:** mandatory={missing['missing_mandatory_count']}, optional={missing['missing_optional_count']}",
        f"- **Approval Status:** {checklist['approved_count']}/{checklist['total_required_assets']} approved ({checklist['pending_or_unapproved_count']} pending human review)",
        f"- **Browser Studio Verification:** storyboard_loaded={studio_audit['all_storyboard_images_loaded']} ({studio_audit['storyboard_checks_count']}/10 at 1920x1080), http_errors={len(studio_audit['http_errors'])}, js_errors={len(studio_audit['js_errors'])}",
        f"- **Preservation Checkpoint:** {ckpt['matched']}/{ckpt['total']} original files unchanged",
        "",
        "## Remaining Limitations",
        "- Human visual/audio review & approval required before production animation rendering.",
        "- Pre-synthesis duration estimates must be confirmed against synthesized EN/TE TTS audio in the next phase.",
        "- Offline sandbox used deterministic local planning rather than live Gemini API calls.",
    ]
    (AUDIT_DIR / "panchatantra_phase3_report.md").write_text("\n".join(md), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = generate_phase3_audit_reports()
    print(json.dumps({
        "browser_all_1920x1080_loaded": out["browser_verification"]["all_storyboard_images_loaded"],
        "http_errors": len(out["browser_verification"]["http_errors"]),
        "js_errors": len(out["browser_verification"]["js_errors"]),
        "checkpoint": out["preservation_checkpoint"],
        "table_counts": out["database_stats"]["table_counts"],
    }, indent=2))
