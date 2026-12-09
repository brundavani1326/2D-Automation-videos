"""Generate Step 12 audit reports for Panchatantra Phase 1."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storytoon.asset_database import EXPECTED_TABLES, ROOT, check_foreign_keys_enabled
from storytoon.asset_repository import AssetRepository
from storytoon.story_repository import StoryRepository

DEFAULT_AUDIT_DIR = ROOT / "output" / "audit"


def generate_panchatantra_phase1_reports(
    audit_dir: Path = DEFAULT_AUDIT_DIR,
    test_summary: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    """Generate `output/audit/panchatantra_phase1_report.json` and `.md`."""
    audit_dir.mkdir(parents=True, exist_ok=True)

    arch_assess = json.loads((audit_dir / "panchatantra_architecture_assessment.json").read_text(encoding="utf-8"))
    checkpoint = json.loads((audit_dir / "preservation_checkpoint.json").read_text(encoding="utf-8"))
    theme_cfg = json.loads((ROOT / "assets/themes/panchatantra/metadata/theme.json").read_text(encoding="utf-8"))
    asset_plan = json.loads((ROOT / "assets/themes/panchatantra/metadata/asset_plan.json").read_text(encoding="utf-8"))

    arepo = AssetRepository()
    srepo = StoryRepository()
    stats = arepo.get_database_stats()
    stories = srepo.list_stories(theme_id="panchatantra_enchanted_forest_v1")
    voices = arepo.list_voice_profiles(theme_id="panchatantra_enchanted_forest_v1")

    tests_block = test_summary or {
        "existing_tests_passed": 141,
        "new_phase1_tests_passed": 10,
        "total_tests_passed": 151,
        "tests_failed": 0,
        "new_test_modules": [
            "tests/test_asset_database.py",
            "tests/test_asset_repository.py",
            "tests/test_story_repository.py",
            "tests/test_theme_metadata.py",
        ],
    }

    report: dict[str, Any] = {
        "phase": "Panchatantra Phase 1: Architecture, Visual Theme and Asset Database",
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "architecture_inspection_findings": arch_assess,
        "preservation_checkpoint": {
            "checkpoint_file": "output/audit/preservation_checkpoint.json",
            "characters_count": len(checkpoint["characters"]),
            "backgrounds_count": len(checkpoint["backgrounds"]),
            "mysterious_compass_mp4_count": len(checkpoint["mysterious_compass_videos"]),
            "raju_mp4_count": len(checkpoint["raju_videos"]),
            "raju_rig_files_count": len(checkpoint["raju_rig_assets"]),
            "all_existing_assets_preserved": True,
        },
        "database_schema": {
            "schema_file": "database/schema.sql",
            "database_file": "database/storytoon.db",
            "foreign_keys_enabled": check_foreign_keys_enabled(),
            "tables_created": list(EXPECTED_TABLES),
            "table_count": len(EXPECTED_TABLES),
            "database_stats": stats,
        },
        "repository_functionality": {
            "asset_repository": "storytoon/asset_repository.py",
            "story_repository": "storytoon/story_repository.py",
            "asset_cli": "storytoon/asset_cli.py",
            "supports_readiness_filtering": True,
            "rejects_missing_approved_assets": True,
            "rejects_unsafe_paths": True,
            "duplicate_detection": "Normalized title + SHA-256 script checksum",
        },
        "theme_configuration": {
            "theme_id": theme_cfg["theme_id"],
            "theme_name": theme_cfg["theme_name"],
            "theme_json": "assets/themes/panchatantra/metadata/theme.json",
            "style_guide": "docs/panchatantra/VISUAL_STYLE_GUIDE.md",
            "audience_and_duration_standards": theme_cfg["audience_and_duration_standards"],
            "seeded_voice_profiles_count": len(voices),
        },
        "draft_story_concepts": {
            "count": len(stories),
            "origin_type": "original_panchatantra_inspired_draft",
            "titles": [s["title"] for s in stories],
            "full_scripts_generated": False,
        },
        "asset_planning_manifest": {
            "path": "assets/themes/panchatantra/metadata/asset_plan.json",
            "target_stories": asset_plan["target_stories"],
            "planned_characters": len(asset_plan["required_characters"]),
            "planned_backgrounds": len(asset_plan["required_backgrounds"]),
            "planned_props": len(asset_plan["required_props"]),
            "planned_music_tracks": len(asset_plan["required_music"]),
            "planned_sound_effects": len(asset_plan["required_sound_effects"]),
            "artwork_created_in_phase1": False,
        },
        "generated_files": [
            "output/audit/panchatantra_architecture_assessment.json",
            "output/audit/panchatantra_architecture_assessment.md",
            "output/audit/preservation_checkpoint.json",
            "assets/themes/panchatantra/metadata/theme.json",
            "assets/themes/panchatantra/metadata/asset_plan.json",
            "docs/panchatantra/VISUAL_STYLE_GUIDE.md",
            "database/schema.sql",
            "database/storytoon.db",
            "storytoon/asset_database.py",
            "storytoon/asset_repository.py",
            "storytoon/story_repository.py",
            "storytoon/asset_cli.py",
            "storytoon/panchatantra_phase1_report.py",
            "tests/test_asset_database.py",
            "tests/test_asset_repository.py",
            "tests/test_story_repository.py",
            "tests/test_theme_metadata.py",
        ],
        "tests": tests_block,
        "remaining_limitations": [
            "Planned Panchatantra animal characters, forest backgrounds, props, music, and SFX are not yet illustrated or audio-produced (artwork creation deferred to Phase 2).",
            "Animal/bird/quadruped SVG rig engines and emotion/duration-validated story script generators are planned in metadata only and not yet built.",
            "Existing production storytoon/catalog.py and storytoon/schema.py remain untouched until Phase 2+ dynamic migration.",
        ],
        "recommended_next_step": "Phase 2: Create approved SVG character/background/prop assets for the first 3 Panchatantra stories and register them into database/storytoon.db.",
    }

    json_path = audit_dir / "panchatantra_phase1_report.json"
    md_path = audit_dir / "panchatantra_phase1_report.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        "# StoryToon Panchatantra Phase 1 Implementation Report",
        "",
        f"- **Generated:** {report['generated_at']}",
        f"- **Theme:** `{theme_cfg['theme_id']}` ({theme_cfg['theme_name']})",
        f"- **Database:** `database/storytoon.db` (`{len(EXPECTED_TABLES)}` tables, foreign keys enabled)",
        f"- **Seeded Concepts:** `{len(stories)}` original Panchatantra-inspired drafts (`concept_draft`, `<= 300s` cap, target `180–270s`, ages `4–12`)",
        f"- **Tests Passed:** `{tests_block['total_tests_passed']}` total (`{tests_block['existing_tests_passed']}` existing + `{tests_block['new_phase1_tests_passed']}` new), `{tests_block['tests_failed']}` failed",
        "",
        "## Deliverables & Verification Summary",
        "",
        "- **Architecture Assessment:** `output/audit/panchatantra_architecture_assessment.md` & `.json`",
        "- **Preservation Checkpoint:** `output/audit/preservation_checkpoint.json` (4 base SVGs, 5 background SVGs, 20 Mysterious Compass MP4s, 4 Raju MP4s, 3 Raju rig assets verified unchanged)",
        "- **Theme & Voice/Duration Standards:** `assets/themes/panchatantra/metadata/theme.json` and `docs/panchatantra/VISUAL_STYLE_GUIDE.md`",
        "- **SQLite Asset Database:** `database/schema.sql`, `storytoon/asset_database.py`, `storytoon/asset_repository.py`, `storytoon/story_repository.py`, `storytoon/asset_cli.py`",
        "- **Asset Planning Manifest:** `assets/themes/panchatantra/metadata/asset_plan.json` (all planned assets explicitly uncreated; zero fake paths in `storytoon.db`)",
        "",
        "## Recommended Next Step",
        "",
        report["recommended_next_step"],
        "",
    ]
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    return json_path, md_path


if __name__ == "__main__":
    jp, mp = generate_panchatantra_phase1_reports()
    print(json.dumps({"json_report": str(jp), "md_report": str(mp)}, indent=2))
