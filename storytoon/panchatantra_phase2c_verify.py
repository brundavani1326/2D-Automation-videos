"""Playwright Chromium HTTP audio/UI verification & Phase 2C audit report builder."""

from __future__ import annotations

import functools
import http.server
import json
import socketserver
import threading
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from storytoon.asset_database import DEFAULT_DB_PATH, EXPECTED_TABLES, compute_sha256
from storytoon.asset_repository import AssetRepository
from storytoon.panchatantra_audio_library import (
    AMBIENCE_DIR,
    AMBIENCE_SPECS,
    MUSIC_DIR,
    MUSIC_SPECS,
    SFX_DIR,
    SFX_SPECS,
    verify_mp3_with_ffmpeg,
)
from storytoon.panchatantra_env_assets import ENV_ASSET_SPECS
from storytoon.panchatantra_prop_assets import PROP_DEFINITIONS, PROPS_BASE_DIR

ROOT_DIR = Path(__file__).resolve().parent.parent
AUDIT_DIR = ROOT_DIR / "output" / "audit"
CHECKPOINT_PATH = AUDIT_DIR / "preservation_checkpoint.json"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def _start_http_server() -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(_QuietHandler, directory=str(ROOT_DIR))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, port


def verify_studios_in_chromium() -> dict[str, Any]:
    """Audit prop_audio_studio.html & emotional_voice_animation_studio.html in Chromium."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    httpd, port = _start_http_server()
    base_url = f"http://127.0.0.1:{port}"
    result: dict[str, Any] = {}

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--autoplay-policy=no-user-gesture-required"],
            )

            # 1. Verify prop_audio_studio.html
            ctx1 = browser.new_context(viewport={"width": 1440, "height": 900})
            page1 = ctx1.new_page()
            http_errors_1: list[dict[str, Any]] = []
            js_errors_1: list[str] = []
            page1.on("response", lambda r: http_errors_1.append({"url": r.url, "status": r.status}) if r.status >= 400 else None)
            page1.on("pageerror", lambda err: js_errors_1.append(str(err)))

            page1.goto(f"{base_url}/assets/themes/panchatantra/previews/prop_audio_studio.html", wait_until="networkidle")
            page1.wait_for_timeout(1200)

            track_checks = page1.evaluate("""async () => {
                const els = Array.from(document.querySelectorAll('audio.track-audio'));
                const out = [];
                for (const el of els) {
                    if (el.readyState < 1) {
                        await new Promise(res => {
                            const timer = setTimeout(res, 2500);
                            el.addEventListener('loadedmetadata', () => { clearTimeout(timer); res(); }, {once:true});
                            el.addEventListener('error', () => { clearTimeout(timer); res(); }, {once:true});
                        });
                    }
                    out.push({
                        id: el.id,
                        readyState: el.readyState,
                        duration: Number.isFinite(el.duration) ? Number(el.duration.toFixed(3)) : null,
                        error: el.error ? el.error.code : null,
                    });
                }
                return out;
            }""")

            # Play first track of music, sfx, ambience and verify time advances
            playback_test = page1.evaluate("""async () => {
                const ids = [
                    'aud_music_happy_forest_morning',
                    'aud_sfx_flower_restoration_chime',
                    'aud_ambience_forest_garden_ambience',
                ];
                const res = {};
                for (const id of ids) {
                    const el = document.getElementById(id);
                    if (!el) continue;
                    el.currentTime = 0;
                    await el.play();
                    await new Promise(r => setTimeout(r, 350));
                    res[id] = { currentTime: Number(el.currentTime.toFixed(3)), paused: el.paused };
                    el.pause();
                }
                return res;
            }""")

            # Interactive stage exercise: select watering_pot -> pouring_water & chikki
            page1.select_option("#propSelect", "watering_pot")
            page1.select_option("#propStateSelect", "pouring_water")
            page1.click("button:has-text('Attach to Joint')")
            page1.wait_for_timeout(200)
            stage_svg_present = page1.locator("#stagePropWrap svg").count() > 0
            page1.screenshot(path=str(AUDIT_DIR / "prop_audio_studio_screenshot.png"))
            ctx1.close()

            result["prop_audio_studio"] = {
                "http_errors": http_errors_1,
                "js_errors": js_errors_1,
                "track_count": len(track_checks),
                "all_tracks_valid": all(
                    (t["readyState"] >= 1 and (t["duration"] or 0) > 0 and t["error"] is None)
                    for t in track_checks
                ),
                "track_checks": track_checks,
                "playback_advancement": playback_test,
                "stage_svg_rendered": stage_svg_present,
                "screenshot": "output/audit/prop_audio_studio_screenshot.png",
            }

            # 2. Verify emotional_voice_animation_studio.html
            ctx2 = browser.new_context(viewport={"width": 1440, "height": 900})
            page2 = ctx2.new_page()
            http_errors_2: list[dict[str, Any]] = []
            js_errors_2: list[str] = []
            page2.on("response", lambda r: http_errors_2.append({"url": r.url, "status": r.status}) if r.status >= 400 else None)
            page2.on("pageerror", lambda err: js_errors_2.append(str(err)))

            page2.goto(f"{base_url}/assets/themes/panchatantra/previews/emotional_voice_animation_studio.html", wait_until="networkidle")
            page2.wait_for_timeout(1200)

            studio_check = page2.evaluate("""async () => {
                const conv = document.getElementById('convAudio');
                if (conv && conv.readyState < 1) {
                    await new Promise(res => {
                        const t = setTimeout(res, 2500);
                        conv.addEventListener('loadedmetadata', () => { clearTimeout(t); res(); }, {once:true});
                    });
                }
                let adv = 0;
                if (conv) {
                    conv.currentTime = 0;
                    await conv.play();
                    await new Promise(r => setTimeout(r, 450));
                    adv = Number(conv.currentTime.toFixed(3));
                    conv.pause();
                }
                return {
                    bgSelected: document.getElementById('bgSelect')?.value,
                    propsSvgCount: document.querySelectorAll('#stage_phase2c_props > g').length,
                    envSvgCount: document.querySelectorAll('#stage_phase2c_env > g').length,
                    convDuration: conv && Number.isFinite(conv.duration) ? Number(conv.duration.toFixed(3)) : null,
                    convError: conv && conv.error ? conv.error.code : null,
                    convPlayedSeconds: adv,
                    togglesPresent: Boolean(
                        document.getElementById('musicCheck')
                        && document.getElementById('ambienceCheck')
                        && document.getElementById('propsFxCheck')
                        && document.getElementById('sfxCheck')
                    ),
                };
            }""")
            page2.screenshot(path=str(AUDIT_DIR / "emotional_studio_phase2c_screenshot.png"))
            ctx2.close()

            result["emotional_voice_animation_studio"] = {
                "http_errors": http_errors_2,
                "js_errors": js_errors_2,
                **studio_check,
                "screenshot": "output/audit/emotional_studio_phase2c_screenshot.png",
            }
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    return result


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


def verify_preservation_checkpoint() -> dict[str, Any]:
    """Verify every hash recorded in preservation_checkpoint.json matches current files."""
    if not CHECKPOINT_PATH.is_file():
        return {"present": False, "matched": 0, "total": 0, "mismatches": []}
    data = json.loads(CHECKPOINT_PATH.read_text(encoding="utf-8"))
    entries = _iter_checkpoint_entries(data)
    mismatches = []
    for entry in entries:
        rel = entry["path"]
        fp = ROOT_DIR / rel
        if not fp.is_file():
            mismatches.append({"file": rel, "reason": "missing"})
            continue
        actual = compute_sha256(fp)
        if actual != entry["sha256"]:
            mismatches.append({"file": rel, "reason": "hash_mismatch"})
    return {
        "present": True,
        "total": len(entries),
        "matched": len(entries) - len(mismatches),
        "mismatches": mismatches,
    }


def write_phase2c_audit_reports(
    db_info: dict[str, Any] | None = None,
    mix_info: dict[str, Any] | None = None,
    test_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run Chromium & file verification and write JSON + Markdown Phase 2C audit reports."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    browser_audit = verify_studios_in_chromium()
    checkpoint_audit = verify_preservation_checkpoint()
    repo = AssetRepository(DEFAULT_DB_PATH)
    db_stats = repo.get_database_stats()
    db_val = repo.validate_asset_references(theme_id="panchatantra_enchanted_forest_v1")

    audio_metadata = {
        "music": [json.loads((MUSIC_DIR / f"{m['track_id']}.metadata.json").read_text(encoding="utf-8")) for m in MUSIC_SPECS],
        "sound_effects": [json.loads((SFX_DIR / f"{s['sfx_id']}.metadata.json").read_text(encoding="utf-8")) for s in SFX_SPECS],
        "ambience": [json.loads((AMBIENCE_DIR / f"{a['ambience_id']}.metadata.json").read_text(encoding="utf-8")) for a in AMBIENCE_SPECS],
    }

    report = {
        "phase": "panchatantra_phase_2c",
        "props_count": len(PROP_DEFINITIONS),
        "props_created": [p["prop_id"] for p in PROP_DEFINITIONS],
        "environmental_assets_count": len(ENV_ASSET_SPECS),
        "environmental_assets": list(ENV_ASSET_SPECS.keys()),
        "music_tracks_count": len(MUSIC_SPECS),
        "sound_effects_count": len(SFX_SPECS),
        "ambience_tracks_count": len(AMBIENCE_SPECS),
        "audio_metadata": audio_metadata,
        "enhanced_conversation_mixes": mix_info or {},
        "browser_verification": browser_audit,
        "preservation_checkpoint": checkpoint_audit,
        "database_stats": db_stats,
        "database_validation": db_val,
        "tests": test_summary or {},
    }
    json_path = AUDIT_DIR / "panchatantra_phase2c_report.json"
    md_path = AUDIT_DIR / "panchatantra_phase2c_report.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        "# StoryToon — Panchatantra Phase 2C Audit Report",
        "",
        "## Asset Inventory Created",
        f"- **Props (`{len(PROP_DEFINITIONS)}`):** " + ", ".join(p["prop_id"] for p in PROP_DEFINITIONS),
        f"- **Animated Environmental Assets (`{len(ENV_ASSET_SPECS)}`):** " + ", ".join(ENV_ASSET_SPECS.keys()),
        f"- **Procedural Music Tracks (`{len(MUSIC_SPECS)}`):** " + ", ".join(m["track_id"] for m in MUSIC_SPECS),
        f"- **Sound Effects (`{len(SFX_SPECS)}`):** " + ", ".join(s["sfx_id"] for s in SFX_SPECS),
        f"- **Environmental Ambience Tracks (`{len(AMBIENCE_SPECS)}`):** " + ", ".join(a["ambience_id"] for a in AMBIENCE_SPECS),
        "",
        "## Browser & Audio Playback Verification",
        f"- `prop_audio_studio.html`: tracks_checked={browser_audit['prop_audio_studio']['track_count']}, all_tracks_valid={browser_audit['prop_audio_studio']['all_tracks_valid']}, http_errors={len(browser_audit['prop_audio_studio']['http_errors'])}, js_errors={len(browser_audit['prop_audio_studio']['js_errors'])}",
        f"- `emotional_voice_animation_studio.html`: default_bg={browser_audit['emotional_voice_animation_studio']['bgSelected']}, props_mounted={browser_audit['emotional_voice_animation_studio']['propsSvgCount']}, env_mounted={browser_audit['emotional_voice_animation_studio']['envSvgCount']}, conv_duration={browser_audit['emotional_voice_animation_studio']['convDuration']}s, http_errors={len(browser_audit['emotional_voice_animation_studio']['http_errors'])}, js_errors={len(browser_audit['emotional_voice_animation_studio']['js_errors'])}",
        "",
        "## Database & Preservation Verification",
        f"- Database valid references: valid={db_val['valid']}, issues={len(db_val['issues'])}, summary={db_val['summary']}",
        f"- Preservation checkpoint: {checkpoint_audit['matched']}/{checkpoint_audit['total']} files unchanged",
        "",
        "## Approval Status",
        "- All Phase 2C props, music tracks, sound effects, and ambience tracks are stored as `pending_review` (awaiting human review).",
        "",
    ]
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = write_phase2c_audit_reports()
    print(json.dumps({
        "prop_audio_studio_valid": out["browser_verification"]["prop_audio_studio"]["all_tracks_valid"],
        "prop_audio_studio_tracks": out["browser_verification"]["prop_audio_studio"]["track_count"],
        "emotional_studio_bg": out["browser_verification"]["emotional_voice_animation_studio"]["bgSelected"],
        "checkpoint": out["preservation_checkpoint"],
        "db_valid": out["database_validation"]["valid"],
        "db_issues": out["database_validation"]["issues"],
    }, indent=2))
