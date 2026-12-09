"""Missing asset classifier and Review vs. Production rendering readiness gates."""

from __future__ import annotations

from typing import Any

from storytoon.automation.config_schemas import ScriptApprovalGateError, ScriptApprovalRecord
from storytoon.automation.story_blueprint_schema import enforce_blueprint_approval_gate


def build_missing_and_readiness_reports(
    *,
    blueprint: dict[str, Any],
    mode: str,
    approval_record: ScriptApprovalRecord | dict[str, Any] | None,
    char_res: dict[str, Any],
    bg_res: dict[str, Any],
    voice_res: dict[str, Any],
    action_blockers: list[dict[str, Any]],
    missing_expressions: list[dict[str, Any]],
    prop_issues: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Classify all detected gaps into 4 clear buckets & evaluate review vs. production gate readiness."""
    if mode not in ("review", "production"):
        raise ValueError(f"Unsupported resolver mode {mode!r}; expected 'review' or 'production'")

    mandatory_blockers: list[dict[str, Any]] = []
    optional_missing: list[dict[str, Any]] = []
    pending_approval: list[dict[str, Any]] = []
    recommended_improvements: list[dict[str, Any]] = []

    for m in char_res.get("missing_characters", []):
        mandatory_blockers.append(m)
    for b in bg_res.get("missing_or_blocked_backgrounds", []):
        mandatory_blockers.append(b)
    for v in voice_res.get("missing_voices", []):
        mandatory_blockers.append(v)
    for a in action_blockers:
        mandatory_blockers.append(a)
    for p in prop_issues:
        mandatory_blockers.append(p)

    for e in missing_expressions:
        if e.get("classification") == "mandatory_blocker":
            mandatory_blockers.append(e)
        else:
            optional_missing.append(e)

    # Collect pending human approvals transparently (zero auto-approvals!)
    for cid, cinfo in char_res.get("resolved_characters", {}).items():
        if cinfo.get("approval_status") != "approved":
            pending_approval.append({"asset_type": "character", "asset_id": cid, "status": cinfo.get("approval_status")})
    for sid, binfo in bg_res.get("scene_backgrounds", {}).items():
        if binfo.get("resolved") and binfo.get("approval_status") != "approved":
            pending_approval.append({
                "asset_type": "background",
                "asset_id": binfo["background_id"],
                "scene_id": sid,
                "status": binfo.get("approval_status"),
            })
    for vk, vinfo in voice_res.get("selected_voices", {}).items():
        if vinfo.get("approval_status") != "approved":
            pending_approval.append({
                "asset_type": "voice_profile",
                "asset_id": vinfo["voice_profile_id"],
                "role": vk,
                "status": vinfo.get("approval_status"),
            })

    if not blueprint.get("complexity_report", {}).get("passed", True):
        for rec in blueprint.get("complexity_report", {}).get("recommendations", []):
            recommended_improvements.append({"category": "story_complexity", "message": rec})

    # Script approval gate verification (strictly required in production mode!)
    script_approved = False
    script_approval_error: str | None = None
    try:
        enforce_blueprint_approval_gate(blueprint, approval_record)
        script_approved = True
    except ScriptApprovalGateError as exc:
        script_approval_error = str(exc)
        if mode == "production":
            mandatory_blockers.append({
                "asset_type": "script_approval_gate",
                "asset_id": blueprint["story_id"],
                "classification": "mandatory_blocker",
                "reason": script_approval_error,
            })

    if mode == "production" and pending_approval:
        mandatory_blockers.append({
            "asset_type": "asset_review_gate",
            "asset_id": blueprint["story_id"],
            "classification": "mandatory_blocker",
            "reason": f"{len(pending_approval)} mandatory asset(s) remain unapproved for production mode.",
        })

    if mode == "review":
        ready = len(mandatory_blockers) == 0
        production_ready = False
        readiness_label = "ready_for_technical_review_preview" if ready else "blocked_in_review_mode"
    else:
        ready = len(mandatory_blockers) == 0 and script_approved and len(pending_approval) == 0
        production_ready = ready
        readiness_label = "ready_for_production" if ready else "blocked_in_production_mode"

    missing_report = {
        "story_id": blueprint["story_id"],
        "mode": mode,
        "counts": {
            "mandatory_blockers": len(mandatory_blockers),
            "optional_missing_capabilities": len(optional_missing),
            "pending_human_approval": len(pending_approval),
            "recommended_improvements": len(recommended_improvements),
        },
        "mandatory_blockers": mandatory_blockers,
        "optional_missing_capabilities": optional_missing,
        "pending_human_approval": pending_approval,
        "recommended_improvements": recommended_improvements,
    }

    readiness_report = {
        "story_id": blueprint["story_id"],
        "mode": mode,
        "readiness_status": readiness_label,
        "ready": ready,
        "ready_for_review_preview": len([b for b in mandatory_blockers if b.get("asset_type") not in ("script_approval_gate", "asset_review_gate")]) == 0,
        "ready_for_production": production_ready,
        "script_approved": script_approved,
        "script_approval_error": script_approval_error,
        "mandatory_blockers": mandatory_blockers,
        "pending_human_approval": pending_approval,
    }
    return missing_report, readiness_report
