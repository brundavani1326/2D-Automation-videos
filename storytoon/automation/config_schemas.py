"""Generic Configuration Registry & Script Approval Gate for StoryToon Automation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection

DEFAULT_AUTOMATION_CONFIG_PATH = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "automation_config.json"


class ScriptApprovalGateError(PermissionError):
    """Raised when attempting full cartoon generation before explicit script approval."""


@dataclass(frozen=True)
class ScriptApprovalRecord:
    """Evidence-backed script approval record checked prior to TTS/video rendering."""

    story_id: str
    language: str
    approved: bool
    approved_by: str
    approved_at: str
    script_sha256: str
    notes: str = ""


@dataclass(frozen=True)
class AutomationRegistryConfig:
    """Loaded generic automation configuration & management policy constraints."""

    version: str
    theme_id: str
    video_standards: dict[str, Any]
    tts_policy: dict[str, Any]
    management_priorities: dict[str, Any]
    workflow_gates: dict[str, Any]
    gemini_voices: dict[str, str]
    raw: dict[str, Any] = field(repr=False)


def compute_script_sha256(script_payload: dict[str, Any]) -> str:
    """Return canonical SHA-256 hex digest of a script/blueprint payload."""
    canonical = json.dumps(script_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def verify_script_approval(
    *,
    script_payload: dict[str, Any],
    approval_record: ScriptApprovalRecord | dict[str, Any] | None,
    require_approval: bool = True,
) -> dict[str, Any]:
    """Enforce management requirement #10: script approval before full cartoon generation."""
    actual_sha = compute_script_sha256(script_payload)
    if not require_approval:
        return {"approved": True, "gate_enforced": False, "script_sha256": actual_sha}

    if approval_record is None:
        raise ScriptApprovalGateError(
            "Script approval required before full cartoon generation (no approval record provided)."
        )

    rec = (
        approval_record.__dict__
        if isinstance(approval_record, ScriptApprovalRecord)
        else dict(approval_record)
    )
    if not bool(rec.get("approved")):
        raise ScriptApprovalGateError(
            f"Script '{script_payload.get('story_id')}' is not approved yet (approved=False)."
        )
    expected_sha = str(rec.get("script_sha256") or "")
    if expected_sha != actual_sha:
        raise ScriptApprovalGateError(
            f"Script checksum mismatch after approval ({expected_sha[:12]} != {actual_sha[:12]}). Re-approve edited script."
        )
    if not str(rec.get("approved_by") or "").strip():
        raise ScriptApprovalGateError("Script approval record must include non-empty 'approved_by'.")

    return {
        "approved": True,
        "gate_enforced": True,
        "story_id": rec.get("story_id") or script_payload.get("story_id"),
        "approved_by": rec["approved_by"],
        "approved_at": rec.get("approved_at", ""),
        "script_sha256": actual_sha,
    }


def load_automation_config(
    config_path: Path | str = DEFAULT_AUTOMATION_CONFIG_PATH,
    *,
    db_path: Path | str | None = DEFAULT_DB_PATH,
) -> AutomationRegistryConfig:
    """Load generic automation config JSON and optionally cross-check active Gemini voices in SQLite."""
    p = Path(config_path)
    if not p.is_file():
        raise FileNotFoundError(f"Automation config registry not found: {p}")
    raw = json.loads(p.read_text(encoding="utf-8"))

    required_keys = (
        "schema_version",
        "theme_id",
        "video_standards",
        "tts_policy",
        "management_priorities",
        "workflow_gates",
        "gemini_voice_defaults",
    )
    missing = [k for k in required_keys if k not in raw]
    if missing:
        raise ValueError(f"Automation config missing required keys: {missing}")

    if raw["tts_policy"].get("provider") != "google_gemini_tts":
        raise ValueError("Automation TTS provider must be 'google_gemini_tts'.")
    if raw["tts_policy"].get("allow_edge_tts_fallback", False) is not False:
        raise ValueError("Edge-TTS fallback must remain disabled in automation config.")

    voices = dict(raw["gemini_voice_defaults"])
    if db_path and Path(db_path).is_file():
        with get_connection(db_path) as conn:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(voice_profiles);").fetchall()}
            if "voice_provider" in cols and "is_active" in cols:
                rows = conn.execute(
                    """
                    SELECT role, character_id, voice_id
                    FROM voice_profiles
                    WHERE voice_provider = 'google_gemini_tts' AND is_active = 1;
                    """
                ).fetchall()
                for r in rows:
                    key = r["character_id"] if r["character_id"] else r["role"]
                    voices[key] = r["voice_id"]

    return AutomationRegistryConfig(
        version=str(raw["schema_version"]),
        theme_id=str(raw["theme_id"]),
        video_standards=dict(raw["video_standards"]),
        tts_policy=dict(raw["tts_policy"]),
        management_priorities=dict(raw["management_priorities"]),
        workflow_gates=dict(raw["workflow_gates"]),
        gemini_voices=voices,
        raw=raw,
    )
