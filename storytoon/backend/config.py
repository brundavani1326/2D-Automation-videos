"""Configuration & dialogue-focused children's cartoon generation profile (Phase 10A)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.automation.human_approval_workflow import DEFAULT_APPROVAL_LEDGER_PATH
from storytoon.automation.speech_cache import AUTOMATION_AUDIO_CACHE_DIR

ALLOWED_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})

DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
    "http://127.0.0.1:8765",
    "http://localhost:8765",
)


@dataclass(frozen=True)
class DialogueCartoonProfile:
    """Configurable children's Panchatantra cartoon profile prioritizing dialogue and simple actions."""

    target_audience: str = "children_aged_4_to_12"
    min_age: int = 4
    max_age: int = 12
    target_duration_min_seconds: float = 180.0
    target_duration_max_seconds: float = 240.0
    hard_max_duration_seconds: float = 300.0
    min_dialogue_ratio: float = 0.80
    max_principal_characters: int = 3
    recommended_scenes_min: int = 5
    recommended_scenes_max: int = 6
    max_props_per_scene: int = 0
    allowed_simple_actions: tuple[str, ...] = (
        "idle",
        "walking",
        "turning",
        "talking",
        "listening",
        "blinking",
        "smiling",
        "head_nodding",
        "head_turning",
        "reacting",
        "happy_reaction",
        "ear_movement",
        "tail_movement",
        "trunk_movement",
        "paw_gestures",
    )
    disallowed_complex_actions: tuple[str, ...] = (
        "climbing",
        "jumping",
        "fighting",
        "backflip",
        "somersault",
        "flying",
        "swimming",
        "surfing",
        "driving",
        "teleport",
        "breakdance",
    )


@dataclass(frozen=True)
class BackendSettings:
    """Backend service configuration enforcing loopback binding, job isolation, and API budgets."""

    host: str = "127.0.0.1"
    port: int = 8000
    db_path: Path = DEFAULT_DB_PATH
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH
    base_root: Path = ROOT
    jobs_output_root: Path = field(default_factory=lambda: ROOT / "output" / "backend_jobs")
    speech_cache_dir: Path = AUTOMATION_AUDIO_CACHE_DIR
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    allow_live_gemini_analysis: bool = False
    default_per_job_api_budget: int = 60
    max_per_job_api_budget: int = 250
    cartoon_profile: DialogueCartoonProfile = field(default_factory=DialogueCartoonProfile)

    @classmethod
    def from_env(cls) -> "BackendSettings":
        host = os.getenv("STORYTOON_BACKEND_HOST", "127.0.0.1").strip() or "127.0.0.1"
        if host not in ALLOWED_LOOPBACK_HOSTS:
            raise ValueError(f"Backend host must be loopback ({sorted(ALLOWED_LOOPBACK_HOSTS)}), got {host!r}")
        port = int(os.getenv("STORYTOON_BACKEND_PORT", "8000"))
        allow_live = os.getenv("STORYTOON_ALLOW_LIVE_GEMINI_ANALYSIS", "false").strip().lower() in ("1", "true", "yes")
        db_override = os.getenv("STORYTOON_DB_PATH", "").strip()
        ledger_override = os.getenv("STORYTOON_LEDGER_PATH", "").strip()
        jobs_override = os.getenv("STORYTOON_JOBS_OUTPUT_ROOT", "").strip()
        return cls(
            host=host,
            port=port,
            db_path=Path(db_override) if db_override else DEFAULT_DB_PATH,
            ledger_path=Path(ledger_override) if ledger_override else DEFAULT_APPROVAL_LEDGER_PATH,
            jobs_output_root=Path(jobs_override) if jobs_override else (ROOT / "output" / "backend_jobs"),
            allow_live_gemini_analysis=allow_live,
        )
