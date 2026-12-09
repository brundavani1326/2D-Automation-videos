"""Generate Phase 2B Audit JSON & Markdown reports from verified workspace state."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, utc_now_iso
from storytoon.asset_repository import AssetRepository
from storytoon.background_animation import load_background
from storytoon.panchatantra_db_phase2b import BACKGROUND_IDS

AUDIT_DIR = ROOT / "output" / "audit"
REPORT_JSON = AUDIT_DIR / "panchatantra_phase2b_report.json"
REPORT_MD = AUDIT_DIR / "panchatantra_phase2b_report.md"
PRESERVATION_PATH = AUDIT_DIR / "preservation_checkpoint.json"


def generate_phase2b_report(
    *,
    tests_total: int,
    tests_passed: int,
    tests_failed: int,
    browser_verification: dict[str, Any],
) -> dict[str, Any]:
    """Assemble and write output/audit/panchatantra_phase2b_report.{json,md}."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    repo = AssetRepository(db_path=DEFAULT_DB_PATH, base_root=ROOT)
    checkpoint = json.loads(PRESERVATION_PATH.read_text(encoding="utf-8"))

    preserved_entries: list[dict[str, Any]] = []
    preserved_entries.extend(checkpoint["characters"].values())
    preserved_entries.extend(checkpoint["backgrounds"].values())
    preserved_entries.extend(checkpoint["mysterious_compass_videos"])
    preserved_entries.extend(checkpoint["raju_videos"])
    preserved_entries.extend(checkpoint["raju_rig_assets"])
    preserved_ok = sum(
        1 for it in preserved_entries
        if (ROOT / str(it["path"])).is_file() and compute_sha256(ROOT / str(it["path"])) == it["sha256"]
    )

    backgrounds_info: list[dict[str, Any]] = []
    for bid in BACKGROUND_IDS:
        _, meta = load_background(bid)
        row = repo.get_background(bid)
        backgrounds_info.append(
            {
                "background_id": bid,
                "display_name": meta["display_name"],
                "location_type": meta["location_type"],
                "resolution": "1920x1080",
                "svg_path": meta["source"],
                "metadata_path": f"assets/themes/panchatantra/backgrounds/{bid}/metadata.json",
                "preview_png": f"assets/themes/panchatantra/backgrounds/{bid}/preview.png",
                "integration_preview_png": f"assets/themes/panchatantra/previews/integration_{bid}.png",
                "layers": meta["layers"],
                "ground_alignment_y": meta["ground_anchors"]["default_y"],
                "walkable_area": meta["walkable_area"],
                "environmental_animations": list(meta["environmental_animations"].keys()),
                "editable_assets": meta.get("editable_assets", {}),
                "approval_status": row["approval_status"],
            }
        )

    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        approved_bgs = conn.execute(
            "SELECT COUNT(*) FROM backgrounds WHERE approval_status = 'approved';"
        ).fetchone()[0]
        approved_voices = conn.execute(
            "SELECT COUNT(*) FROM voice_profiles WHERE voice_approval_status = 'approved';"
        ).fetchone()[0]

    report: dict[str, Any] = {
        "phase": "Panchatantra Phase 2B — Premium 1920x1080 SVG Background Library",
        "generated_at": utc_now_iso(),
        "theme_id": "panchatantra_enchanted_forest_v1",
        "backgrounds_created": backgrounds_info,
        "visual_preview_paths": {
            "background_design_gallery": "assets/themes/panchatantra/previews/background_design_gallery.html",
            "background_comparison_sheet": "assets/themes/panchatantra/previews/background_comparison_sheet.png",
            "flower_garden_states": "assets/themes/panchatantra/previews/flower_garden_states.png",
            "emotional_voice_animation_studio": "assets/themes/panchatantra/previews/emotional_voice_animation_studio.html",
        },
        "svg_layer_architecture": {
            "resolution": "1920x1080",
            "canonical_layers": ["sky", "clouds", "distant_landscape", "distant_trees", "water (riverbank)", "middle_ground", "trees", "bushes", "ground", "flowers", "lighting", "foreground"],
            "flower_garden_editable_states": ["healthy", "damaged", "restored"],
        },
        "character_placement_capabilities": [
            "left/center/right slot presets and custom (x, y) stage placement",
            "per-background ground_anchors & walkable_area clamping",
            "perspective scaling preserving Gajju-to-Chikki (~700:270 px) relative size",
            "multi-character depth ordering behind lighting and corner foreground fronds",
        ],
        "environmental_animation_capabilities": [
            "slow cloud drift",
            "subtle tree canopy sway",
            "gentle flower cluster sway",
            "river ripple flow (forest_riverbank)",
            "subtle sunlight glow pulse",
            "deterministic frame-by-frame computation with enable/disable & intensity scaling",
        ],
        "customization_controls": [
            "lighting presets (morning, day, sunset) & intensity slider",
            "camera zoom & pan clamped to metadata camera_limits",
            "character visibility, blocking preset, horizontal offset & scale",
            "per-layer SVG visibility toggles & fullscreen view",
            "chikki_flower_garden healthy/damaged/restored flower layer swap",
        ],
        "emotional_conversation_integration": {
            "default_background": "chikki_flower_garden",
            "all_four_backgrounds_selectable": True,
            "existing_audio_preserved": True,
            "english_conversation": "assets/themes/panchatantra/audio/conversations/conversation_en.mp3",
            "telugu_conversation": "assets/themes/panchatantra/audio/conversations/conversation_te.mp3",
        },
        "database_registration": {
            "stats": repo.get_database_stats(),
            "ready_backgrounds_count": len(repo.list_backgrounds(ready_only=True)),
            "approved_backgrounds_count": approved_bgs,
            "approved_voices_count": approved_voices,
        },
        "existing_asset_preservation": {
            "checkpoint_files_verified": preserved_ok,
            "checkpoint_files_total": len(preserved_entries),
            "all_intact": preserved_ok == len(preserved_entries),
            "voice_auditions_intact": len(list((ROOT / "assets/themes/panchatantra/audio/voice_audition").glob("*.mp3"))),
        },
        "browser_verification": browser_verification,
        "automated_tests": {"total": tests_total, "passed": tests_passed, "failed": tests_failed},
        "visual_quality_notes": "Initial primitive lollipop canopies, stiff banyan vertical sticks, sharp sky sun disc, and corner wedge blocks were visually identified via Chromium PNG inspection and refined into forked organic trunks, scalloped leaf canopies, radial sun glow, cobble-bordered lush flower beds, and corner fern fronds.",
        "remaining_limitations": [
            "Dedicated animated story props and full story scene MP4 rendering remain scheduled for Phase 2C / Phase 3.",
            "All 4 backgrounds and characters/voices remain pending human visual review (ready_only=True returns empty).",
        ],
        "human_approval_required": True,
    }
    REPORT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md = [
        "# Panchatantra Phase 2B Report — Premium Background Library",
        "",
        f"- **Generated:** {report['generated_at']}",
        f"- **Theme:** `{report['theme_id']}`",
        "- **Visual Approval Gate:** **Pending Visual Review (`approved_backgrounds = 0`)**",
        "",
        "## Backgrounds Created (1920x1080 SVG, Pending Visual Review)",
        *[
            f"- **`{b['background_id']}`** ({b['display_name']}): `ground_y={b['ground_alignment_y']}`, `{len(b['layers'])}` layers — `{b['svg_path']}`"
            for b in backgrounds_info
        ],
        "",
        "## Galleries & Previews",
        "- Background Design Gallery: `assets/themes/panchatantra/previews/background_design_gallery.html`",
        "- Emotional Voice & Conversation Studio: `assets/themes/panchatantra/previews/emotional_voice_animation_studio.html`",
        "- Comparison Sheet: `assets/themes/panchatantra/previews/background_comparison_sheet.png`",
        "- Flower Garden States: `assets/themes/panchatantra/previews/flower_garden_states.png`",
        "",
        "## Verification",
        f"- Preserved baseline checkpoint files: `{preserved_ok}/{len(preserved_entries)}`",
        f"- Automated tests: `{tests_passed}/{tests_total}` passed (`{tests_failed}` failed)",
        f"- Browser verification errors: BG gallery `{len(browser_verification.get('background_gallery_errors', []))}`, Studio `{len(browser_verification.get('studio_gallery_errors', []))}`",
    ]
    REPORT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    return report
