"""Phase 10D Production Preparation: register Story 1 (EN/TE), resolve assets, & compute TTS budgets."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, utc_now_iso
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.human_approval_workflow import DEFAULT_APPROVAL_LEDGER_PATH
from storytoon.automation.production_preflight import run_production_preflight
from storytoon.backend.config import BackendSettings
from storytoon.backend.schemas import StoryCreateRequest
from storytoon.backend.services.generation_worker import SingleGenerationWorker
from storytoon.backend.services.story_analysis_service import (
    inspect_story_asset_readiness,
    register_or_update_story_from_api,
)

AUDIT_DIR = ROOT / "output" / "audit"
PREP_REPORT_JSON = AUDIT_DIR / "phase10d_production_prep_report.json"
PREP_REPORT_MD = AUDIT_DIR / "phase10d_production_prep_report.md"
PROMPTS_JSON = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "magnific_prompts_phase10c.json"


def create_sqlite_safety_backup(db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Create a transactionally consistent pre-Phase 10D SQLite backup using SQLite backup API."""
    backup_dir = ROOT / "database" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = utc_now_iso().replace(":", "").replace("-", "").replace("+0000", "")[:15]
    dst_path = backup_dir / f"storytoon_pre_phase10d_{ts}.db"
    with contextlib.closing(sqlite3.connect(db_path)) as src, contextlib.closing(sqlite3.connect(dst_path)) as dst:
        src.backup(dst)
    with contextlib.closing(sqlite3.connect(dst_path)) as chk:
        integrity = chk.execute("PRAGMA integrity_check;").fetchone()[0]
        fk_ok = len(chk.execute("PRAGMA foreign_key_check;").fetchall()) == 0
    return {
        "backup_path": dst_path.relative_to(ROOT).as_posix(),
        "sha256": compute_sha256(dst_path),
        "integrity": integrity,
        "foreign_key_ok": fk_ok,
    }


def _extract_title_moral(script_text: str) -> tuple[str, str]:
    title = "Untitled Story"
    moral = "Kindness and friendship bring lasting joy."
    for raw in script_text.splitlines():
        line = raw.strip()
        if line.startswith("# ") and title == "Untitled Story":
            title = line[2:].strip()
        elif line.lower().startswith("moral:"):
            moral = line.split(":", 1)[1].strip()
            break
    return title, moral


def prepare_story_pair_for_production(
    story_specs: list[dict[str, str]],
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
    base_root: Path = ROOT,
    create_backup: bool = True,
) -> dict[str, Any]:
    """Generic reusable preparation flow registering drafts, resolving assets, and computing API budgets."""
    backup_info = create_sqlite_safety_backup(Path(db_path)) if create_backup else None
    settings = BackendSettings(db_path=Path(db_path), ledger_path=ledger_path, base_root=base_root)
    worker = SingleGenerationWorker(settings=settings)

    prompts_data = json.loads(PROMPTS_JSON.read_text(encoding="utf-8")) if PROMPTS_JSON.is_file() else {"backgrounds": []}
    bg_prompt_by_env = {b["location_type"]: b for b in prompts_data.get("backgrounds", [])}

    prepared_stories: list[dict[str, Any]] = []
    combined_required_assets: dict[tuple[str, str], dict[str, Any]] = {}
    combined_bg_envs: list[str] = []
    total_cache_hits = 0
    total_cache_misses = 0

    for spec in story_specs:
        script_path = base_root / spec["script_rel_path"]
        raw_text = script_path.read_text(encoding="utf-8")
        title, moral = _extract_title_moral(raw_text)
        lang = "te" if spec["language"] == "te" else "en"

        req = StoryCreateRequest(
            story_id=spec["story_id"],
            title=title,
            story_text=raw_text,
            moral=moral,
            language=lang,
            theme_id=spec.get("theme_id", "panchatantra_enchanted_forest_v1"),
            target_duration_seconds=float(spec.get("target_duration_seconds", 220.0)),
            auto_analyze=True,
        )
        reg_out = register_or_update_story_from_api(
            req,
            db_path=db_path,
            profile_defaults=settings.cartoon_profile,
        )
        story_row = reg_out["story"]
        analysis = reg_out["analysis"]
        bp = analysis["blueprint"]
        readiness = inspect_story_asset_readiness(
            bp,
            story_id=spec["story_id"],
            ledger_path=ledger_path,
            db_path=db_path,
            base_root=base_root,
        )
        resolved_plan = readiness["resolved_scene_plan"]

        # Full preflight in strict production mode (unapproved assets & unauthorized API cleanly surfaced)
        pf_prod = worker.run_preflight(
            story_id=spec["story_id"],
            language=lang,
            mode="production",
            audio_mode="production",
            api_authorized=False,
        )
        # Also evaluate raw audio_cache_coverage directly
        raw_pf = run_production_preflight(
            bp,
            api_authorized=False,
            db_path=db_path,
            ledger_path=ledger_path,
            cache_dir=settings.speech_cache_dir,
            base_root=base_root,
        )

        # Collect deduplicated assets requiring human approval
        for cid, cinfo in readiness["selected_assets"]["characters"].items():
            combined_required_assets[("character", cid)] = {
                "asset_type": "character",
                "asset_id": cid,
                "approval_status": cinfo["approval_status"],
            }
        for bid, binfo in readiness["selected_assets"]["backgrounds"].items():
            combined_required_assets[("background", bid)] = {
                "asset_type": "background",
                "asset_id": bid,
                "approval_status": binfo["approval_status"],
            }
        for vpid, vinfo in readiness["selected_assets"]["voices"].items():
            combined_required_assets[("voice_profile", vpid)] = {
                "asset_type": "voice_profile",
                "asset_id": vpid,
                "role": vinfo["role"],
                "voice_id": vinfo["voice_id"],
                "language": lang,
                "approval_status": vinfo["approval_status"],
            }
        for pa in readiness["pending_approvals"]:
            key = (pa["asset_type"], pa["asset_id"])
            if key not in combined_required_assets:
                combined_required_assets[key] = {
                    "asset_type": pa["asset_type"],
                    "asset_id": pa["asset_id"],
                    "approval_status": pa["status"],
                }

        # Collect expression & animation IDs used across scenes
        exprs_used: set[str] = set()
        anims_used: set[str] = set()
        for sc in resolved_plan.get("scenes", []):
            sb = sc.get("selected_background") or {}
            env_t = str(sb.get("environment_type") or "")
            if env_t and env_t not in combined_bg_envs:
                combined_bg_envs.append(env_t)
            for ev in sc.get("dialogue_events", []):
                sp = ev["speaker_id"]
                if sp != "narrator":
                    exprs_used.add(f"{sp}_{ev.get('emotion', 'neutral')}")
                    anims_used.add(f"{sp}:{ev.get('action', 'talking')}")
                for lcid, lstate in (ev.get("listener_states") or {}).items():
                    exprs_used.add(f"{lcid}_{lstate.get('emotion', 'neutral')}")
                    anims_used.add(f"{lcid}:{lstate.get('action', 'listening')}")

        turns_count = int(pf_prod["dialogue_turns_count"])
        hits = int(raw_pf["audio_cache_coverage"]["cached_hits"])
        misses = int(raw_pf["audio_cache_coverage"]["cache_misses"])
        total_cache_hits += hits
        total_cache_misses += misses

        # Bounded retry + fallback budget formula:
        # 1 initial synthesis per cache miss + up to 1 retry per miss (capped strictly <= 250 max_per_job_api_budget)
        initial_requests = misses
        retry_fallback_reserve = max(6, int(round(misses * 0.4))) if misses > 0 else 0
        bounded_job_budget = min(settings.max_per_job_api_budget, initial_requests + retry_fallback_reserve)

        prepared_stories.append({
            "story_id": story_row["story_id"],
            "title": story_row["title"],
            "language": lang,
            "review_status": story_row["review_status"],
            "story_version": int(story_row["story_version"]),
            "script_checksum": readiness["script_checksum"],
            "storyboard_url": f"http://127.0.0.1:5173/storyboard?storyId={story_row['story_id']}",
            "generation_url": f"http://127.0.0.1:5173/generation?storyId={story_row['story_id']}",
            "scenes_count": len(bp["scenes"]),
            "dialogue_turns_count": turns_count,
            "estimated_duration_seconds": analysis["dialogue_profile_report"]["estimated_duration_seconds"],
            "dialogue_ratio": analysis["dialogue_profile_report"]["dialogue_ratio"],
            "meets_dialogue_guidelines": analysis["dialogue_profile_report"]["meets_all_guidelines"],
            "selected_assets": readiness["selected_assets"],
            "expressions_referenced": sorted(exprs_used),
            "animations_referenced": sorted(anims_used),
            "missing_assets_report": readiness["missing_assets_report"],
            "tts_cache": {
                "total_turns": turns_count,
                "cache_hits": hits,
                "cache_misses": misses,
                "initial_api_requests_required": initial_requests,
                "retry_and_fallback_reserve": retry_fallback_reserve,
                "bounded_per_job_budget": bounded_job_budget,
                "hard_ceiling": settings.max_per_job_api_budget,
            },
            "production_preflight": {
                "ready_to_generate": pf_prod["ready_to_generate"],
                "blocked_status": pf_prod["blocked_status"],
                "blockers_count": len(pf_prod["blockers"]),
                "blockers": pf_prod["blockers"],
            },
        })

    required_magnific_backgrounds = []
    for env_t in combined_bg_envs:
        pr = bg_prompt_by_env.get(env_t)
        if pr:
            required_magnific_backgrounds.append({
                "environment_type": env_t,
                "suggested_asset_id": pr["suggested_asset_id"],
                "ground_alignment_y": pr["ground_alignment_y"],
                "time_of_day": pr["time_of_day"],
                "prompt": pr["prompt"],
                "negative_prompt": pr["negative_prompt"],
            })

    total_initial_requests = total_cache_misses
    total_retry_reserve = sum(s["tts_cache"]["retry_and_fallback_reserve"] for s in prepared_stories)
    combined_budget = sum(s["tts_cache"]["bounded_per_job_budget"] for s in prepared_stories)

    report = {
        "phase": "Phase 10D — First Complete Cartoon Production Preparation",
        "generated_at": utc_now_iso(),
        "backup": backup_info,
        "stories": prepared_stories,
        "required_magnific_backgrounds": required_magnific_backgrounds,
        "assets_requiring_human_approval": sorted(
            combined_required_assets.values(),
            key=lambda x: (x["asset_type"], x["asset_id"]),
        ),
        "tts_budget_summary": {
            "total_turns_both_languages": total_cache_hits + total_cache_misses,
            "total_cache_hits": total_cache_hits,
            "total_cache_misses": total_cache_misses,
            "initial_new_api_requests_required": total_initial_requests,
            "bounded_retry_and_fallback_reserve": total_retry_reserve,
            "combined_bounded_budget": combined_budget,
        },
        "new_live_api_calls": 0,
    }
    return report


def run_phase10d_default_prep() -> dict[str, Any]:
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    specs = [
        {
            "story_id": "the_secret_of_the_whispering_forest_en",
            "language": "en",
            "script_rel_path": "stories/panchatantra_v3_drafts/the_secret_of_the_whispering_forest_en.md",
            "theme_id": "panchatantra_enchanted_forest_v1",
            "target_duration_seconds": "225.0",
        },
        {
            "story_id": "the_secret_of_the_whispering_forest_te",
            "language": "te",
            "script_rel_path": "stories/panchatantra_v3_drafts/the_secret_of_the_whispering_forest_te.md",
            "theme_id": "panchatantra_enchanted_forest_v1",
            "target_duration_seconds": "210.0",
        },
    ]
    rep = prepare_story_pair_for_production(specs, create_backup=True)
    PREP_REPORT_JSON.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# StoryToon Phase 10D — Production Preparation Report",
        "",
        f"- **Generated At:** {rep['generated_at']}",
        f"- **SQLite Backup:** `{rep['backup']['backup_path']}` (`integrity={rep['backup']['integrity']}`, `fk_ok={rep['backup']['foreign_key_ok']}`)",
        f"- **New Live API Calls Executed:** `{rep['new_live_api_calls']}`",
        "",
        "## Registered Stories (Drafts Pending Human Approval)",
        "",
    ]
    for st in rep["stories"]:
        lines.append(
            f"- `{st['story_id']}` (`{st['language']}`): status=`{st['review_status']}`, "
            f"scenes=`{st['scenes_count']}`, turns=`{st['dialogue_turns_count']}`, "
            f"est=`{st['estimated_duration_seconds']}s`, hits=`{st['tts_cache']['cache_hits']}`, "
            f"misses=`{st['tts_cache']['cache_misses']}`, bounded_budget=`{st['tts_cache']['bounded_per_job_budget']}`, "
            f"preflight_ready=`{st['production_preflight']['ready_to_generate']}` (`{st['production_preflight']['blocked_status']}`, "
            f"`{st['production_preflight']['blockers_count']}` blockers)"
        )
    lines.extend(["", "## Required Magnific AI Backgrounds (5 Environments)", ""])
    for bg in rep["required_magnific_backgrounds"]:
        lines.append(f"- `{bg['environment_type']}` → suggested ID `{bg['suggested_asset_id']}` (ground Y=`{bg['ground_alignment_y']}`)")
    lines.extend(["", "## Assets Requiring Human Approval", ""])
    for asset in rep["assets_requiring_human_approval"]:
        lines.append(f"- `{asset['asset_type']}`: `{asset['asset_id']}` (`{asset['approval_status']}`)")
    PREP_REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rep


if __name__ == "__main__":
    print(json.dumps(run_phase10d_default_prep(), indent=2, ensure_ascii=False))
