"""Safe versioned repair helper for misregistered Telugu stories & incompatible blueprints."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection, utc_now_iso
from storytoon.automation.human_approval_workflow import (
    DEFAULT_APPROVAL_LEDGER_PATH,
    load_approval_ledger,
    save_approval_ledger,
)
from storytoon.automation.production_preflight import run_production_preflight
from storytoon.backend.config import BackendSettings
from storytoon.backend.schemas import StoryCreateRequest
from storytoon.backend.services.generation_worker import SingleGenerationWorker
from storytoon.backend.services.story_analysis_service import register_or_update_story_from_api


def create_sqlite_backup(
    db_path: Path = DEFAULT_DB_PATH,
    *,
    tag: str = "pre_telugu_repair",
) -> dict[str, Any]:
    backup_dir = ROOT / "database" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = utc_now_iso().replace(":", "").replace("-", "").replace("+0000", "")[:15]
    dst_path = backup_dir / f"storytoon_{tag}_{ts}.db"
    with contextlib.closing(sqlite3.connect(db_path)) as src, contextlib.closing(sqlite3.connect(dst_path)) as dst:
        src.backup(dst)
    with contextlib.closing(sqlite3.connect(dst_path)) as chk:
        integrity = chk.execute("PRAGMA integrity_check;").fetchone()[0]
        fk_ok = len(chk.execute("PRAGMA foreign_key_check;").fetchall()) == 0
    return {
        "backup_path": dst_path.relative_to(ROOT).as_posix() if dst_path.is_relative_to(ROOT) else dst_path.as_posix(),
        "sha256": compute_sha256(dst_path),
        "integrity": integrity,
        "foreign_key_ok": fk_ok,
    }


def _extract_moral(raw_text: str, default: str) -> str:
    for line in raw_text.splitlines():
        s = line.strip()
        if s.lower().startswith("moral:") or s.startswith("నీతి:"):
            val = s.split(":", 1)[1].strip()
            if val:
                return val
    return default


def repair_misregistered_telugu_story(
    *,
    story_id: str = "river_never_complained_te_video02",
    script_rel_path: str = "stories/panchatantra_v3_drafts/the_river_that_never_complained_te.md",
    title_override: str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
    base_root: Path = ROOT,
    create_backup: bool = True,
) -> dict[str, Any]:
    """Repair a misregistered story via version increment, blueprint/approval invalidation, and TE re-analysis."""
    db_file = Path(db_path)
    backup = create_sqlite_backup(db_file) if create_backup else None

    with get_connection(db_file) as conn:
        existing = conn.execute("SELECT * FROM stories WHERE story_id = ?;", (story_id,)).fetchone()
        if not existing:
            raise KeyError(f"Story '{story_id}' not found in database.")
        prev_version = int(existing["story_version"])
        prev_lang = existing["language"]

    script_file = base_root / script_rel_path
    raw_text = script_file.read_text(encoding="utf-8")
    moral = _extract_moral(raw_text, str(existing["moral"] or "Kindness and patience bring joy."))
    title = (title_override or str(existing["title"])).strip()

    # Invalidate any prior script approval record if language or script changes
    ledger = load_approval_ledger(ledger_path)
    scripts_map = ledger.setdefault("scripts", {})
    if story_id in scripts_map and scripts_map[story_id].get("stage_status") == "approved":
        scripts_map[story_id]["stage_status"] = "revision_requested"
        scripts_map[story_id]["comments"] = (
            f"{scripts_map[story_id].get('comments', '')} [Invalidated on Telugu versioned repair]".strip()
        )
        save_approval_ledger(ledger, ledger_path)

    settings = BackendSettings(db_path=db_file, ledger_path=ledger_path, base_root=base_root)
    req = StoryCreateRequest(
        story_id=story_id,
        title=title,
        story_text=raw_text,
        moral=moral,
        language="te",
        theme_id=str(existing["theme_id"] or "panchatantra_enchanted_forest_v1"),
        target_duration_seconds=float(existing["target_duration_seconds"] or 230.0),
        auto_analyze=True,
    )
    reg = register_or_update_story_from_api(
        req,
        db_path=db_file,
        profile_defaults=settings.cartoon_profile,
    )
    analysis = reg["analysis"]
    bp = analysis["blueprint"]

    worker = SingleGenerationWorker(settings=settings)
    pf_te_live = worker.run_preflight(
        story_id=story_id,
        language="te",
        mode="review",
        audio_mode="authorized_live",
        api_authorized=False,
    )
    pf_te_prod = worker.run_preflight(
        story_id=story_id,
        language="te",
        mode="production",
        audio_mode="production",
        api_authorized=False,
    )
    raw_pf = run_production_preflight(
        bp,
        api_authorized=False,
        db_path=db_file,
        ledger_path=ledger_path,
        cache_dir=settings.speech_cache_dir,
        base_root=base_root,
    )

    return {
        "backup": backup,
        "story_id": story_id,
        "previous_version": prev_version,
        "previous_language": prev_lang,
        "repaired_version": int(reg["story"]["story_version"]),
        "repaired_language": reg["story"]["language"],
        "review_status": reg["story"]["review_status"],
        "title": reg["story"]["title"],
        "scenes_count": len(bp["scenes"]),
        "dialogue_turns_count": sum(len(sc["turns"]) for sc in bp["scenes"]),
        "dialogue_ratio": analysis["dialogue_profile_report"]["dialogue_ratio"],
        "estimated_duration_seconds": bp["duration_summary"]["total_estimated_seconds"],
        "characters": bp["requirements"]["characters"],
        "backgrounds": bp["requirements"]["backgrounds"],
        "voices": bp["cast"]["gemini_voices"],
        "cache_hits": raw_pf["audio_cache_coverage"]["cached_hits"],
        "cache_misses": raw_pf["audio_cache_coverage"]["cache_misses"],
        "recommended_per_job_api_budget": pf_te_prod["recommended_per_job_api_budget"],
        "review_preflight_blockers": pf_te_live["blockers"],
        "production_preflight_status": pf_te_prod["blocked_status"],
        "production_preflight_blockers_count": len(pf_te_prod["blockers"]),
    }


def repair_descriptive_actions_in_story(
    *,
    story_id: str = "river_never_complained_te_video03",
    action_replacements: dict[str, str] | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
    base_root: Path = ROOT,
    create_backup: bool = True,
) -> dict[str, Any]:
    """Safely revise unrepresentable action tags on an existing story without altering spoken lines or creating duplicates."""
    import re
    from storytoon.automation.semantic_action_mapper import UNREPRESENTABLE_VISUAL_REQUIREMENTS

    db_file = Path(db_path)
    backup = create_sqlite_backup(db_file, tag="pre_v3_action_repair") if create_backup else None

    with get_connection(db_file) as conn:
        existing = conn.execute("SELECT * FROM stories WHERE story_id = ?;", (story_id,)).fetchone()
        if not existing:
            raise KeyError(f"Story '{story_id}' not found in database.")
        prev_version = int(existing["story_version"])
        raw_before = str(existing["original_script"] or "")

    repl_map = {
        k: v["suggested_supported_action"]
        for k, v in UNREPRESENTABLE_VISUAL_REQUIREMENTS.items()
    }
    if action_replacements:
        repl_map.update(action_replacements)

    replaced_tags: list[dict[str, str]] = []
    out_lines: list[str] = []
    # Match optional `(emotion, action)` tag at speaker prefix cleanly without ever touching spoken text after `:`
    prefix_re = re.compile(r"^([^:(\n]{1,40}\(\s*([^,)\s]+)\s*,\s*)([a-zA-Z0-9_]+)(\s*\)\s*:)(.*)$")
    for line in raw_before.splitlines():
        m = prefix_re.match(line)
        if m:
            head, _emo, act_tok, tail_colon, spoken_part = m.groups()
            act_low = act_tok.strip().lower()
            if act_low in repl_map:
                new_act = repl_map[act_low]
                replaced_tags.append({"from": act_low, "to": new_act})
                out_lines.append(f"{head}{new_act}{tail_colon}{spoken_part}")
                continue
        out_lines.append(line)

    raw_after = "\n".join(out_lines) + ("\n" if raw_before.endswith("\n") else "")

    # Invalidate outdated script approval if present
    ledger = load_approval_ledger(ledger_path)
    scripts_map = ledger.setdefault("scripts", {})
    if story_id in scripts_map and scripts_map[story_id].get("stage_status") == "approved":
        scripts_map[story_id]["stage_status"] = "revision_requested"
        scripts_map[story_id]["comments"] = (
            f"{scripts_map[story_id].get('comments', '')} [Invalidated after unrepresentable-action repair]".strip()
        )
        save_approval_ledger(ledger, ledger_path)

    settings = BackendSettings(db_path=db_file, ledger_path=ledger_path, base_root=base_root)
    req = StoryCreateRequest(
        story_id=story_id,
        title=str(existing["title"]),
        story_text=raw_after,
        moral=str(existing["moral"] or "Kindness and patience bring joy."),
        language=str(existing["language"] or "te"),
        theme_id=str(existing["theme_id"] or "panchatantra_enchanted_forest_v1"),
        target_duration_seconds=float(existing["target_duration_seconds"] or 230.0),
        auto_analyze=True,
    )
    reg = register_or_update_story_from_api(
        req,
        db_path=db_file,
        profile_defaults=settings.cartoon_profile,
    )
    analysis = reg["analysis"]
    bp = analysis["blueprint"]

    # Verify verbatim preservation of every spoken line
    spoken_before = [t["text"] for sc in plan_story_from_script_safe(raw_before, str(existing["language"]), db_file) for t in sc]
    spoken_after = [t["text"] for sc in bp["scenes"] for t in sc["turns"]]
    if spoken_before != spoken_after:
        raise RuntimeError("Repaired script dialogue mismatch — aborting to protect verbatim spoken text!")

    worker = SingleGenerationWorker(settings=settings)
    pf_cached = worker.run_preflight(
        story_id=story_id,
        language=str(existing["language"] or "te"),
        mode="review",
        audio_mode="cached_only",
        api_authorized=False,
    )
    return {
        "backup": backup,
        "story_id": story_id,
        "previous_version": prev_version,
        "repaired_version": int(reg["story"]["story_version"]),
        "review_status": reg["story"]["review_status"],
        "replaced_actions": replaced_tags,
        "verbatim_lines_preserved": len(spoken_after),
        "scenes_count": len(bp["scenes"]),
        "dialogue_turns_count": len(spoken_after),
        "semantic_action_mappings": bp["capability_report"].get("semantic_action_mappings", []),
        "unsupported_actions": bp["capability_report"].get("unsupported_actions", []),
        "cached_only_preflight": pf_cached,
    }


def plan_story_from_script_safe(raw_text: str, language: str, db_path: Path | str) -> list[list[dict[str, Any]]]:
    from storytoon.automation.scene_planner import plan_story_from_script

    bp = plan_story_from_script(raw_text, language=language, analysis_mode="deterministic", db_path=db_path)
    return [sc["turns"] for sc in bp["scenes"]]


if __name__ == "__main__":
    print(json.dumps(repair_misregistered_telugu_story(), indent=2, ensure_ascii=False))
