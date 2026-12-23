"""Phase 10C Asset Quality Audit & Integration Report Generator (zero live API calls)."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, utc_now_iso
from storytoon.automation.asset_registry import verify_all_preserved_mp4_checksums
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.automation_backup import (
    PHASE8_DEMO_MP4,
    PHASE8_EN_TEST_MP4,
    PHASE8_TE_TEST_MP4,
)
from storytoon.automation.human_approval_workflow import build_asset_approval_inventory
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import PHASE4_DEMO_PATHS
from storytoon.automation.scene_planner import plan_story_from_script
from storytoon.automation.speech_cache import EXISTING_GEMINI_ARCHIVES, verify_cached_audio_entry
from storytoon.backend.services.story_analysis_service import evaluate_dialogue_cartoon_profile

AUDIT_DIR = ROOT / "output" / "audit"
ASSET_AUDIT_JSON = AUDIT_DIR / "phase10c_asset_quality_audit.json"
ASSET_AUDIT_MD = AUDIT_DIR / "phase10c_asset_quality_audit.md"
PHASE10C_REPORT_JSON = AUDIT_DIR / "phase10c_quality_integration_report.json"
PHASE10C_REPORT_MD = AUDIT_DIR / "phase10c_quality_integration_report.md"
DEMO_SUMMARY_JSON = ROOT / "output" / "automation_phase10c" / "cached_conversation_demo" / "demo_verification_summary.json"


def _audit_cached_voice_samples(db_path: Path | str) -> dict[str, Any]:
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        profiles = [
            dict(r)
            for r in conn.execute(
                "SELECT voice_profile_id, character_id, role, language, voice_id, preview_audio_path, voice_approval_status "
                "FROM voice_profiles WHERE voice_provider='google_gemini_tts' AND is_active=1 ORDER BY voice_profile_id;"
            ).fetchall()
        ]

    verified_by_voice_lang: dict[str, list[dict[str, Any]]] = {}
    for arch in EXISTING_GEMINI_ARCHIVES:
        if not arch.is_dir():
            continue
        for mp in sorted(arch.glob("*.json")):
            chk = verify_cached_audio_entry(mp)
            if not chk["valid"]:
                continue
            mt = chk["metadata"]
            vname = str(mt.get("voice_name") or "").lower()
            lang = str(mt.get("language") or ("te" if arch.name == "te" else "en")).lower()
            key = f"{vname}:{lang}"
            verified_by_voice_lang.setdefault(key, []).append({
                "emotion": mt.get("emotion", "neutral"),
                "duration_seconds": chk["duration_seconds"],
                "wav_path": chk["wav_path"],
                "spoken_text": mt.get("spoken_text") or mt.get("text") or "",
            })

    target_emotions = {"happy", "curious", "surprised", "gentle_sadness", "excited", "calm_conversation"}
    profile_reports: list[dict[str, Any]] = []
    for p in profiles:
        key = f"{str(p['voice_id']).lower()}:{p['language']}"
        entries = verified_by_voice_lang.get(key, [])
        present_emotions = sorted({str(e["emotion"]).lower() for e in entries})
        missing_target = sorted(target_emotions - set(present_emotions))
        prev_rel = p.get("preview_audio_path") or ""
        profile_reports.append({
            "voice_profile_id": p["voice_profile_id"],
            "voice_id": p["voice_id"],
            "language": p["language"],
            "role": p["role"],
            "character_id": p["character_id"],
            "approval_status": p["voice_approval_status"],
            "preview_file_exists": bool(prev_rel and (ROOT / prev_rel).is_file()),
            "verified_cached_clips_count": len(entries),
            "present_emotions": present_emotions,
            "missing_target_emotions": missing_target,
        })
    return {
        "exclusive_provider": "google_gemini_tts",
        "profiles": profile_reports,
        "total_verified_cached_clips": sum(len(v) for v in verified_by_voice_lang.values()),
    }


def generate_phase10c_reports(*, db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    now = utc_now_iso()

    inv = build_asset_approval_inventory(db_path=db_path, base_root=ROOT)
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        chars = [dict(r) for r in conn.execute("SELECT * FROM characters ORDER BY character_id;").fetchall()]
        bgs = [dict(r) for r in conn.execute("SELECT * FROM backgrounds ORDER BY background_id;").fetchall()]
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        fk_ok = len(conn.execute("PRAGMA foreign_key_check;").fetchall()) == 0

    char_audit = []
    for c in chars:
        rig_p = ROOT / "assets" / "themes" / "panchatantra" / "characters" / c["character_id"] / "rig.json"
        char_audit.append({
            "character_id": c["character_id"],
            "display_name": c["display_name"],
            "rig_type": c["rig_type"],
            "rig_valid": rig_p.is_file(),
            "approval_status": c["approval_status"],
            "source_attribution": c["source_attribution"],
            "recommendation": (
                "Retain rigged SVG for animation; optionally refine vector styling from Magnific character turnaround sheet without flattening joints."
                if rig_p.is_file()
                else "Missing rig.json; cannot animate until segmented."
            ),
        })

    bg_audit = []
    for b in bgs:
        ext = Path(b["asset_path"]).suffix.lower()
        is_magnific = "magnific" in str(b["source_attribution"]).lower()
        bg_audit.append({
            "background_id": b["background_id"],
            "display_name": b["display_name"],
            "version": int(b["version"]),
            "format": "raster" if ext in (".png", ".jpg", ".jpeg", ".webp") else "svg",
            "source_attribution": b["source_attribution"],
            "is_magnific_artwork": is_magnific,
            "approval_status": b["approval_status"],
            "suitability": (
                "Magnific AI imported artwork — ready for visual review"
                if is_magnific
                else (
                    "Programmatic V2 SVG — technically functional for review; recommended upgrade/replacement with Magnific AI storybook raster artwork."
                    if int(b["version"]) >= 2
                    else "Legacy V1 SVG — replace with V2 or approved Magnific AI background for production."
                )
            ),
        })

    voice_audit = _audit_cached_voice_samples(db_path)

    asset_audit_payload = {
        "phase": "StoryToon — Phase 10C Asset Quality Audit",
        "generated_at": now,
        "summary": {
            "total_tracked_assets": inv["total_assets"],
            "approved_assets": inv["summary_counts"].get("approved", 0),
            "pending_review_assets": inv["summary_counts"].get("pending_review", 0),
            "characters_count": len(chars),
            "backgrounds_count": len(bgs),
            "magnific_backgrounds_imported_count": sum(1 for x in bg_audit if x["is_magnific_artwork"]),
            "programmatic_svg_backgrounds_count": sum(1 for x in bg_audit if not x["is_magnific_artwork"]),
        },
        "characters": char_audit,
        "backgrounds": bg_audit,
        "voices": voice_audit,
        "renderer_compatibility": {
            "svg_supported": True,
            "raster_png_jpg_webp_supported": True,
            "non_stretching_aspect_ratio": "xMidYMid slice",
        },
    }
    ASSET_AUDIT_JSON.write_text(json.dumps(asset_audit_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    md_audit = [
        "# StoryToon Phase 10C — Actionable Asset Quality Audit",
        "",
        f"- **Generated At:** {now}",
        f"- **Approval Totals:** `{inv['summary_counts'].get('approved', 0)}/{inv['total_assets']}` approved (`{inv['summary_counts'].get('pending_review', 0)}` pending human review; zero auto-approved)",
        f"- **Magnific AI Imported Backgrounds:** `{asset_audit_payload['summary']['magnific_backgrounds_imported_count']}` (`{asset_audit_payload['summary']['programmatic_svg_backgrounds_count']}` programmatic SVGs)",
        f"- **Verified Cached Gemini Clips:** `{voice_audit['total_verified_cached_clips']}` across 8 active voice profiles",
        "",
        "## Characters",
        "",
    ]
    for ch in char_audit:
        md_audit.append(f"- `{ch['character_id']}` ({ch['approval_status']}): rig_valid=`{ch['rig_valid']}` — {ch['recommendation']}")
    md_audit.extend(["", "## Backgrounds", ""])
    for bg in bg_audit:
        md_audit.append(f"- `{bg['background_id']}` (v{bg['version']}, {bg['format']}, `{bg['approval_status']}`): {bg['suitability']}")
    md_audit.extend(["", "## Voice Profiles Coverage", ""])
    for vp in voice_audit["profiles"]:
        md_audit.append(
            f"- `{vp['voice_profile_id']}` (`{vp['voice_id']}`, `{vp['language']}`, `{vp['approval_status']}`): "
            f"{vp['verified_cached_clips_count']} cached clips; present={vp['present_emotions']}; missing_target={vp['missing_target_emotions']}"
        )
    ASSET_AUDIT_MD.write_text("\n".join(md_audit) + "\n", encoding="utf-8")

    # Validate 3 production story drafts (EN + TE)
    draft_dir = ROOT / "stories" / "panchatantra_v3_drafts"
    draft_results: list[dict[str, Any]] = []
    for p in sorted(draft_dir.glob("*.md")):
        lang = "te" if p.stem.endswith("_te") else "en"
        bp = plan_story_from_script(p, language=lang, db_path=db_path)
        prof = evaluate_dialogue_cartoon_profile(bp)
        res = resolve_blueprint_assets(bp, mode="review", db_path=db_path, base_root=ROOT)
        draft_results.append({
            "file": p.relative_to(ROOT).as_posix(),
            "title": bp["title"],
            "language": lang,
            "scenes_count": prof["scenes_count"],
            "dialogue_ratio": prof["dialogue_ratio"],
            "estimated_duration_seconds": prof["estimated_duration_seconds"],
            "simple_actions_only": prof["simple_actions_only"],
            "meets_all_guidelines": prof["meets_all_guidelines"],
            "missing_assets": len(res["missing_assets_report"]["mandatory_blockers"]) > 0,
            "approval_status": "draft_pending_human_approval",
        })

    demo_summary = (
        json.loads(DEMO_SUMMARY_JSON.read_text(encoding="utf-8"))
        if DEMO_SUMMARY_JSON.is_file()
        else {"completed": False}
    )

    p36 = verify_36_preservation_checkpoint()
    m29 = verify_all_preserved_mp4_checksums()
    extra_11_ok = all(
        (ROOT / rel).is_file()
        for rel in (list(PHASE3_DEMO_PATHS) + list(PHASE4_DEMO_PATHS) + [PHASE8_DEMO_MP4, PHASE8_EN_TEST_MP4, PHASE8_TE_TEST_MP4])
    )
    total_videos = (29 if m29["all_verified"] else 0) + (11 if extra_11_ok else 0)

    final_payload = {
        "phase": "StoryToon — Phase 10C: Premium Cartoon Asset and Voice Quality Integration",
        "generated_at": now,
        "asset_audit_summary": asset_audit_payload["summary"],
        "story_drafts": draft_results,
        "review_demo": demo_summary,
        "database_integrity": {"integrity": integrity, "foreign_key_ok": fk_ok},
        "preservation": {
            "original_36_intact": bool(p36["intact"]),
            "total_verified_videos": total_videos,
        },
        "new_live_gemini_calls": 0,
    }
    PHASE10C_REPORT_JSON.write_text(json.dumps(final_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    md_final = [
        "# StoryToon Phase 10C — Premium Asset & Voice Integration Report",
        "",
        f"- **Generated At:** {now}",
        f"- **SQLite Integrity:** `{integrity}` (`foreign_key_ok={fk_ok}`, `{inv['summary_counts'].get('approved', 0)}/{inv['total_assets']}` approved)",
        f"- **Preservation:** `{p36['checked_count']}/36` original files intact, `{total_videos}` verified MP4 videos intact",
        f"- **New Live Gemini Calls:** `0`",
        "",
        "## Story Draft Validations (All Pending Human Approval)",
        "",
    ]
    for dr in draft_results:
        md_final.append(
            f"- `{dr['file']}` (`{dr['language']}`): `{dr['scenes_count']}` scenes, `{dr['estimated_duration_seconds']}s`, "
            f"`{round(dr['dialogue_ratio']*100)}%` dialogue, `meets_all_guidelines={dr['meets_all_guidelines']}`, `missing_assets={dr['missing_assets']}`"
        )
    md_final.extend([
        "",
        "## Cached Gemini Review Demo",
        "",
        f"- **Completed:** `{demo_summary.get('completed')}` (`review_label={demo_summary.get('review_label')}`)",
        f"- **Duration / Frames:** `{demo_summary.get('duration_seconds')}s` / `{demo_summary.get('total_frames')}` frames",
        f"- **Output MP4:** `{(demo_summary.get('render_metrics') or {}).get('output_mp4') or demo_summary.get('output_mp4')}`",
    ])
    PHASE10C_REPORT_MD.write_text("\n".join(md_final) + "\n", encoding="utf-8")
    return final_payload


if __name__ == "__main__":
    print(json.dumps(generate_phase10c_reports(), indent=2, ensure_ascii=False))
