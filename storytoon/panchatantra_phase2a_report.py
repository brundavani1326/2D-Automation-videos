"""Generate Phase 2A audit JSON and Markdown reports from live verified project state."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, utc_now_iso
from storytoon.asset_repository import AssetRepository

AUDIT_DIR = ROOT / "output" / "audit"
REPORT_JSON_PATH = AUDIT_DIR / "panchatantra_phase2a_report.json"
REPORT_MD_PATH = AUDIT_DIR / "panchatantra_phase2a_report.md"
THEME_DIR = ROOT / "assets" / "themes" / "panchatantra"
PRESERVATION_PATH = AUDIT_DIR / "preservation_checkpoint.json"


def generate_phase2a_report(
    *,
    tests_total: int,
    tests_passed: int,
    tests_failed: int,
    gallery_errors: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Assemble and write output/audit/panchatantra_phase2a_report.{json,md}."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    repo = AssetRepository(db_path=DEFAULT_DB_PATH, base_root=ROOT)

    gajju_meta = json.loads((THEME_DIR / "characters" / "gajju_elephant" / "rig.json").read_text(encoding="utf-8"))
    chikki_meta = json.loads((THEME_DIR / "characters" / "chikki_squirrel" / "rig.json").read_text(encoding="utf-8"))
    voice_meta = json.loads((THEME_DIR / "metadata" / "voice_candidates.json").read_text(encoding="utf-8"))
    asset_plan = json.loads((THEME_DIR / "metadata" / "asset_plan.json").read_text(encoding="utf-8"))
    checkpoint = json.loads(PRESERVATION_PATH.read_text(encoding="utf-8"))

    preserved_entries: list[dict[str, Any]] = []
    preserved_entries.extend(checkpoint["characters"].values())
    preserved_entries.extend(checkpoint["backgrounds"].values())
    preserved_entries.extend(checkpoint["mysterious_compass_videos"])
    preserved_entries.extend(checkpoint["raju_videos"])
    preserved_entries.extend(checkpoint["raju_rig_assets"])

    preserved_ok = 0
    preserved_total = len(preserved_entries)
    for item in preserved_entries:
        p = ROOT / str(item["path"])
        if p.is_file() and compute_sha256(p) == item["sha256"]:
            preserved_ok += 1

    db_stats = repo.get_database_stats()
    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        approved_chars = conn.execute(
            "SELECT COUNT(*) FROM characters WHERE approval_status = 'approved';"
        ).fetchone()[0]
        approved_voices = conn.execute(
            "SELECT COUNT(*) FROM voice_profiles WHERE voice_approval_status = 'approved';"
        ).fetchone()[0]

    report: dict[str, Any] = {
        "phase": "Panchatantra Phase 2A — Premium SVG Character Library & Animal Animation Foundation",
        "generated_at": utc_now_iso(),
        "theme_id": "panchatantra_enchanted_forest_v1",
        "existing_project_preservation": {
            "preserved_files_verified": preserved_ok,
            "preserved_files_total": preserved_total,
            "all_preserved_intact": preserved_ok == preserved_total,
            "raju_assets_present": (ROOT / "assets" / "characters" / "custom" / "raju" / "base.svg").is_file(),
            "anjali_assets_present": (ROOT / "assets" / "characters" / "custom" / "anjali").is_dir(),
        },
        "characters_created": [
            {
                "character_id": "gajju_elephant",
                "display_name": gajju_meta["display_name"],
                "species": gajju_meta["species"],
                "character_category": gajju_meta["character_category"],
                "rig_type": gajju_meta["rig_type"],
                "canvas_size": gajju_meta["canvas_size"],
                "target_stage_height_px": gajju_meta["target_stage_height_px"],
                "svg_groups_count": len(gajju_meta["body_part_groups"]),
                "supported_emotions": gajju_meta["supported_emotions"],
                "mouth_shapes": gajju_meta["mouth_shapes"],
                "supported_movements": gajju_meta["supported_movements"],
                "approval_status": repo.get_character("gajju_elephant")["approval_status"],
            },
            {
                "character_id": "chikki_squirrel",
                "display_name": chikki_meta["display_name"],
                "species": chikki_meta["species"],
                "character_category": chikki_meta["character_category"],
                "rig_type": chikki_meta["rig_type"],
                "canvas_size": chikki_meta["canvas_size"],
                "target_stage_height_px": chikki_meta["target_stage_height_px"],
                "svg_groups_count": len(chikki_meta["body_part_groups"]),
                "supported_emotions": chikki_meta["supported_emotions"],
                "mouth_shapes": chikki_meta["mouth_shapes"],
                "supported_movements": chikki_meta["supported_movements"],
                "approval_status": repo.get_character("chikki_squirrel")["approval_status"],
            },
        ],
        "expressions_and_visemes": {
            "standard_emotions_count": 8,
            "mouth_visemes_count": 6,
            "lip_sync_truth_note": "Amplitude/viseme switching only (closed, open, wide, rounded, narrow, neutral); not phoneme-accurate.",
        },
        "previews_and_galleries": {
            "character_design_gallery": "assets/themes/panchatantra/previews/character_design_gallery.html",
            "character_animation_gallery": "assets/themes/panchatantra/previews/character_animation_gallery.html",
            "images": [
                "assets/themes/panchatantra/previews/gajju_character_preview.png",
                "assets/themes/panchatantra/previews/chikki_character_preview.png",
                "assets/themes/panchatantra/previews/character_style_comparison.png",
                "assets/themes/panchatantra/previews/character_scale_comparison.png",
                "assets/themes/panchatantra/previews/gajju_facial_expressions.png",
                "assets/themes/panchatantra/previews/chikki_facial_expressions.png",
                "assets/themes/panchatantra/previews/mouth_visemes_comparison.png",
                "assets/themes/panchatantra/previews/gajju_pose_sheet.png",
                "assets/themes/panchatantra/previews/chikki_pose_sheet.png",
            ],
            "chromium_console_errors": gallery_errors or {},
        },
        "voice_candidates": {
            "total_candidates": voice_meta["total_candidates"],
            "edge_tts_online_reachable": voice_meta["edge_tts_online_reachable"],
            "synthesized_sample_count": voice_meta["synthesized_sample_count"],
            "voice_approval_status": voice_meta["voice_approval_status"],
            "notes": voice_meta["notes"],
        },
        "database_and_asset_plan": {
            "table_counts": db_stats["table_counts"],
            "asset_validation": db_stats["asset_validation"],
            "ready_characters_count": len(repo.list_characters(ready_only=True)),
            "approved_characters_count": approved_chars,
            "approved_voices_count": approved_voices,
            "planned_characters_remaining": [
                c["character_id"]
                for c in asset_plan["required_characters"]
                if c.get("status") == "planned"
            ],
        },
        "automated_tests": {
            "total": tests_total,
            "passed": tests_passed,
            "failed": tests_failed,
        },
        "visual_approval_status": "Pending User/Manager Review",
        "scope_limitations": [
            "Only Gajju (elephant) and Chikki (palm squirrel) were created in Phase 2A; other story animals, backgrounds, props, music, and SFX remain planned.",
            "Bird, reptile, and aquatic animal rig generators remain deferred to Phase 2B.",
            "Character & voice approvals remain pending_review; full story video rendering was intentionally not started.",
            "Edge-TTS audio sample synthesis was unreachable in the offline sandbox environment.",
        ],
    }

    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        "# Panchatantra Phase 2A Report",
        "",
        f"- **Generated:** {report['generated_at']}",
        f"- **Theme:** `{report['theme_id']}`",
        f"- **Visual Approval Status:** **{report['visual_approval_status']}**",
        "",
        "## Characters Created (Pending Visual Review)",
        "- **Gajju (`gajju_elephant`)**: 760x720 quadruped SVG rig (`~700 px` 1080p stage height), 15 named SVG groups including 3-segment trunk (`trunk_base -> trunk_mid -> trunk_tip`), 8 expressions, 6 visemes, 10 movements.",
        "- **Chikki (`chikki_squirrel`)**: 520x560 small-mammal SVG rig (`~270 px` 1080p stage height), 15 named SVG groups including dorsal palm squirrel stripes & jointed tail/paws, 8 expressions, 6 visemes, 10 movements.",
        "",
        "## Candidate Voices",
        f"- Registered {voice_meta['total_candidates']} EN/TE voice candidates (`pending_review`).",
        f"- Edge-TTS online reachable: `{voice_meta['edge_tts_online_reachable']}` ({voice_meta['synthesized_sample_count']} audio files synthesized; {voice_meta['notes']}).",
        "",
        "## Database & Preservation",
        f"- Preserved baseline files verified: `{preserved_ok}/{preserved_total}` (SHA-256 unchanged).",
        f"- SQLite asset validation valid: `{db_stats['asset_validation']['valid']}` (`ready_only` characters: `{len(repo.list_characters(ready_only=True))}`, approved voices: `{approved_voices}`).",
        f"- Automated tests: `{tests_passed}/{tests_total}` passed (`{tests_failed}` failed).",
        "",
        "## Review Galleries",
        "- `assets/themes/panchatantra/previews/character_design_gallery.html`",
        "- `assets/themes/panchatantra/previews/character_animation_gallery.html`",
    ]
    REPORT_MD_PATH.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report
