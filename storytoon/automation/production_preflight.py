"""Production Readiness Preflight Validator, Gemini API Readiness & CLI (Phase 9A)."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection, utc_now_iso
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.config_schemas import ScriptApprovalRecord
from storytoon.automation.human_approval_workflow import (
    DEFAULT_APPROVAL_LEDGER_PATH,
    build_asset_approval_inventory,
    verify_script_review_validity,
)
from storytoon.automation.render_checkpoint import check_disk_space
from storytoon.automation.scene_planner import plan_story_from_script
from storytoon.automation.speech_cache import AUTOMATION_AUDIO_CACHE_DIR, find_exact_matching_cached_gemini_audio
from storytoon.automation.emotional_speech import build_emotional_style_direction, prepare_spoken_utterance
from storytoon.config import load_settings
from storytoon.gemini_tts_provider import (
    ALLOWED_GEMINI_TTS_MODELS,
    PRIMARY_GEMINI_TTS_MODEL,
)
from storytoon.panchatantra_phase5_validator import RENDER_CONFIG
from storytoon.video_config import get_ffmpeg


def inspect_gemini_api_readiness(
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Securely inspect Gemini configuration, SDK version, voices & live verification plan without API spend."""
    api_configured = False
    text_model = None
    max_tokens = None
    cfg_error = None
    try:
        st = load_settings()
        api_configured = bool(st.gemini_api_key)
        text_model = st.gemini_model
        max_tokens = st.max_output_tokens
    except Exception as exc:
        cfg_error = str(exc)

    try:
        sdk_ver = importlib.metadata.version("google-genai")
    except Exception:
        sdk_ver = "not_installed"

    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT voice_profile_id, role, character_id, language, voice_id, voice_provider,
                   supported_models_json, voice_approval_status, is_active
            FROM voice_profiles
            WHERE voice_provider='google_gemini_tts' AND is_active=1
            ORDER BY voice_profile_id;
            """
        ).fetchall()

    voices = [
        {
            "voice_profile_id": r["voice_profile_id"],
            "role": r["role"],
            "character_id": r["character_id"] or "narrator",
            "language": r["language"],
            "voice_id": r["voice_id"],
            "compatible_models": json.loads(r["supported_models_json"] or "[]"),
            "approval_status": r["voice_approval_status"],
        }
        for r in rows
    ]

    live_plan = {
        "schema_version": "1.0",
        "executed": False,
        "authorization_required": "Explicit api_authorized=True AND --confirm-live-api flag",
        "billing_enabled": False,
        "edge_tts_fallback_allowed": False,
        "planned_requests_count": 5,
        "planned_requests": [
            {
                "step": 1,
                "kind": "text_analysis_ping",
                "model": text_model or "gemini-3.5-flash-lite",
                "estimated_calls": 1,
                "purpose": "Verify live structured JSON scene extraction schema.",
            },
            {
                "step": 2,
                "kind": "tts_sample_en",
                "model": PRIMARY_GEMINI_TTS_MODEL,
                "voice_id": "sulafat",
                "language": "en",
                "estimated_calls": 1,
                "text": "Good morning friends, the sunlit forest path awaits.",
            },
            {
                "step": 3,
                "kind": "tts_sample_en",
                "model": PRIMARY_GEMINI_TTS_MODEL,
                "voice_id": "achird",
                "language": "en",
                "estimated_calls": 1,
                "text": "Let us walk kindly together.",
            },
            {
                "step": 4,
                "kind": "tts_sample_te",
                "model": PRIMARY_GEMINI_TTS_MODEL,
                "voice_id": "leda",
                "language": "te",
                "estimated_calls": 1,
                "text": "శుభోదయం మిత్రమా, ఈ అడవి దారి ఎంతో అందంగా ఉంది.",
            },
            {
                "step": 5,
                "kind": "tts_sample_te",
                "model": PRIMARY_GEMINI_TTS_MODEL,
                "voice_id": "puck",
                "language": "te",
                "estimated_calls": 1,
                "text": "రండి, మనమంతా కలిసి ఆనందంగా నడుద్దాం!",
            },
        ],
        "prepared_cli_command": (
            ".venv\\Scripts\\python.exe -m storytoon.automation.production_preflight "
            "live-verify-dry-plan --confirm-plan-only"
        ),
    }

    return {
        "generated_at": utc_now_iso(),
        "api_key_configured": api_configured,
        "configuration_error": cfg_error,
        "google_genai_sdk_version": sdk_ver,
        "text_generation_model": text_model,
        "max_output_tokens": max_tokens,
        "primary_tts_model": PRIMARY_GEMINI_TTS_MODEL,
        "allowed_tts_models": list(ALLOWED_GEMINI_TTS_MODELS),
        "preserved_voice_identities": {"narrator": "sulafat", "gajju_elephant": "achird", "chikki_squirrel": "leda", "koko_monkey": "puck"},
        "registered_active_voices": voices,
        "edge_tts_fallback_disabled": True,
        "retry_protection": {"retryable_http_codes": [429, 503], "default_max_retries": 3, "exponential_backoff": True},
        "cache_protection": "SHA-256(model, voice, lang, emotion, intensity, style, text) + WAV header/RMS check",
        "authorization_gate_enforced": True,
        "live_verification_executed": False,
        "live_verification_plan": live_plan,
    }


def _check_chromium_available() -> tuple[bool, str]:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            exe = p.chromium.executable_path
        return bool(exe and Path(exe).is_file()), str(exe)
    except Exception as exc:
        return False, str(exc)


def run_production_preflight(
    source_input: Path | str | dict[str, Any],
    *,
    approval_record: ScriptApprovalRecord | dict[str, Any] | None = None,
    api_authorized: bool = False,
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
    cache_dir: Path = AUTOMATION_AUDIO_CACHE_DIR,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Comprehensive preflight check separating mandatory production blockers from optional recommendations."""
    mandatory_blockers: list[dict[str, Any]] = []
    optional_recommendations: list[dict[str, Any]] = []

    blueprint = (
        source_input
        if isinstance(source_input, dict) and "capability_report" in source_input and "scenes" in source_input
        else plan_story_from_script(source_input, db_path=db_path)
    )
    story_id = blueprint["story_id"]
    script_sha = blueprint["script_checksums"]["normalized_sha256"]

    # 1. Script approval & checksum validity (both explicit approval_record AND human ledger)
    ledger_script_chk = verify_script_review_validity(
        story_id=story_id,
        current_script_checksum=script_sha,
        ledger_path=ledger_path,
    )
    effective_approval = approval_record
    if effective_approval is None and ledger_script_chk["approved"]:
        rec = ledger_script_chk["record"]
        effective_approval = ScriptApprovalRecord(
            story_id=story_id,
            language=blueprint["language"],
            approved=True,
            approved_by=rec["reviewer"],
            approved_at=rec["reviewed_at"],
            script_sha256=rec["script_checksum"],
            notes=rec.get("comments", ""),
        )

    # 2. Asset & capability resolution in strict production mode
    resolved = resolve_blueprint_assets(
        blueprint,
        mode="production",
        approval_record=effective_approval,
        db_path=db_path,
        base_root=base_root,
    )
    plan = resolved["resolved_scene_plan"]
    rr = plan["rendering_readiness"]
    for b in rr.get("mandatory_blockers", []):
        norm = dict(b)
        if not norm.get("asset_type"):
            if "requested_character" in norm or "canonical_id" in norm:
                norm["asset_type"] = "character"
            elif "requested_background" in norm:
                norm["asset_type"] = "background"
            elif "role_key" in norm:
                norm["asset_type"] = "voice_profile"
            elif "action" in norm:
                norm["asset_type"] = "character_animation"
            else:
                norm["asset_type"] = "blocker"
        mandatory_blockers.append(norm)
    if not ledger_script_chk["approved"] and effective_approval is None:
        # Ensure explicit script approval blocker present clearly once
        if not any(b.get("asset_type") == "script_approval_gate" for b in mandatory_blockers):
            mandatory_blockers.append({
                "asset_type": "script_approval_gate",
                "asset_id": story_id,
                "reason": ledger_script_chk["reason"],
            })

    # 3. Cross-check human ledger version/checksum invalidations (stale approvals)
    inv = build_asset_approval_inventory(db_path=db_path, ledger_path=ledger_path, base_root=base_root)
    inv_map = {(it["asset_type"], it["asset_id"]): it for it in inv["items"]}
    # Resolve voice & character/bg checksums too via review mode cleanly if production mode dropped unapproved ones
    review_plan = resolve_blueprint_assets(blueprint, mode="review", db_path=db_path, base_root=base_root)["resolved_scene_plan"]

    for cid in review_plan.get("selected_characters", {}):
        it = inv_map.get(("character", cid))
        if it and it["stale_invalidated"]:
            mandatory_blockers.append({"asset_type": "character", "asset_id": cid, "reason": "Approved character file checksum/version changed; re-review required."})
        elif not it or it["effective_status"] != "approved":
            # Count clear approval requirement if not already reported by resolve_blueprint_assets
            if not any(b.get("asset_id") == cid for b in mandatory_blockers):
                mandatory_blockers.append({"asset_type": "character_approval", "asset_id": cid, "reason": f"Character '{cid}' approval is '{it['effective_status'] if it else 'missing'}'."})

    for sc in review_plan.get("scenes", []):
        bid = sc["selected_background"].get("background_id")
        if bid:
            it = inv_map.get(("background", bid))
            if not it or it["effective_status"] != "approved":
                mandatory_blockers.append({"asset_type": "background_approval", "asset_id": bid, "reason": f"Background '{bid}' approval is '{it['effective_status'] if it else 'missing'}'."})

    for vk, vinfo in review_plan.get("selected_voices", {}).items():
        vid = vinfo["voice_profile_id"]
        it = inv_map.get(("voice_profile", vid))
        if not it or it["effective_status"] != "approved":
            mandatory_blockers.append({"asset_type": "voice_approval", "asset_id": vid, "reason": f"Voice profile '{vid}' ({vk}) approval is '{it['effective_status'] if it else 'missing'}'."})

    # 4. Duration check (<= 300s)
    est_dur = float(blueprint["duration_summary"]["total_estimated_seconds"])
    if est_dur > 300.0:
        mandatory_blockers.append({"asset_type": "duration", "asset_id": story_id, "reason": f"Estimated duration {est_dur:.2f}s exceeds 300.0s cap."})

    # 5. Speech cache coverage vs live API authorization gate
    lang = review_plan["language"]
    voices = review_plan.get("selected_voices", {})
    cached_hits = 0
    cache_misses = 0
    for sc in review_plan.get("scenes", []):
        for ev in sc.get("dialogue_events", []):
            spk = ev["speaker_id"]
            vinfo = voices.get(spk)
            if not vinfo:
                continue
            spoken = prepare_spoken_utterance(ev["text"])
            style = build_emotional_style_direction(character_id=spk, language=lang, emotion=ev.get("emotion", "neutral"))
            hit = find_exact_matching_cached_gemini_audio(
                text=spoken,
                voice_name=vinfo["voice_id"],
                language=lang,
                emotion=ev.get("emotion", "neutral"),
                model=PRIMARY_GEMINI_TTS_MODEL,
                style_direction=style,
                cache_dir=cache_dir,
            )
            if hit and not hit["metadata"].get("is_mocked"):
                cached_hits += 1
            else:
                cache_misses += 1

    gemini_ready = inspect_gemini_api_readiness(db_path=db_path)
    if cache_misses > 0:
        if not api_authorized:
            mandatory_blockers.append({
                "asset_type": "api_authorization",
                "asset_id": story_id,
                "reason": f"{cache_misses} dialogue lines lack verified non-mocked Gemini cache and api_authorized=False.",
            })
        elif not gemini_ready["api_key_configured"]:
            mandatory_blockers.append({
                "asset_type": "api_configuration",
                "asset_id": story_id,
                "reason": gemini_ready["configuration_error"] or "GEMINI_API_KEY unavailable.",
            })

    # 6. Environment checks: Disk space, FFmpeg, Playwright Chromium, Render Config
    try:
        disk = check_disk_space(base_root, min_free_gb=1.5)
    except Exception as exc:
        disk = {"sufficient": False, "free_gb": 0.0, "error": str(exc)}
        mandatory_blockers.append({"asset_type": "disk_space", "asset_id": "system", "reason": str(exc)})

    try:
        ffmpeg_path = get_ffmpeg()
        ffmpeg_ok = bool(ffmpeg_path)
    except Exception as exc:
        ffmpeg_path = str(exc)
        ffmpeg_ok = False
        mandatory_blockers.append({"asset_type": "ffmpeg", "asset_id": "system", "reason": f"FFmpeg unavailable: {exc}"})

    chromium_ok, chromium_path = _check_chromium_available()
    if not chromium_ok:
        mandatory_blockers.append({"asset_type": "chromium", "asset_id": "system", "reason": f"Playwright Chromium unavailable: {chromium_path}"})

    if not review_plan.get("complexity_report", {}).get("passed", True):
        optional_recommendations.append({"category": "complexity", "reason": "Simplify non-walking/talking actions where appropriate."})
    if cache_misses > 0:
        optional_recommendations.append({"category": "tts_cache", "reason": f"{cache_misses} lines will require authorized Google Gemini TTS calls (or pre-caching)."})

    ready_for_production = len(mandatory_blockers) == 0
    return {
        "story_id": story_id,
        "language": lang,
        "script_sha256": script_sha,
        "ready_for_production": ready_for_production,
        "readiness_status": "ready_for_production" if ready_for_production else "blocked_pending_approvals_or_gates",
        "mandatory_blockers_count": len(mandatory_blockers),
        "mandatory_blockers": mandatory_blockers,
        "optional_recommendations": optional_recommendations,
        "audio_cache_coverage": {"cached_hits": cached_hits, "cache_misses": cache_misses},
        "environment": {
            "disk": disk,
            "ffmpeg_ok": ffmpeg_ok,
            "ffmpeg_path": ffmpeg_path,
            "chromium_ok": chromium_ok,
            "chromium_path": chromium_path,
            "render_config": RENDER_CONFIG,
        },
        "api_authorized": api_authorized,
        "gemini_api_configured": gemini_ready["api_key_configured"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m storytoon.automation.production_preflight")
    sub = parser.add_subparsers(dest="command", required=True)
    p_pre = sub.add_parser("check", help="Run production preflight check on a script or blueprint.")
    p_pre.add_argument("--input", required=True)
    p_pre.add_argument("--api-authorized", action="store_true")
    p_live = sub.add_parser("live-verify-dry-plan", help="Display prepared live verification plan without executing paid API calls.")
    p_live.add_argument("--confirm-plan-only", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "check":
        res = run_production_preflight(Path(args.input), api_authorized=args.api_authorized)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["ready_for_production"] else 2
    if args.command == "live-verify-dry-plan":
        print(json.dumps(inspect_gemini_api_readiness(), indent=2, ensure_ascii=False))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
