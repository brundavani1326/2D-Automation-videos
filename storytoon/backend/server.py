"""Loopback-only Uvicorn server entry point for StoryToon Phase 10A Backend."""

from __future__ import annotations

import argparse
import sys

import uvicorn

from storytoon.backend.app import create_app
from storytoon.backend.config import ALLOWED_LOOPBACK_HOSTS, BackendSettings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m storytoon.backend.server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    if args.host not in ALLOWED_LOOPBACK_HOSTS:
        print(
            f"ERROR: Refusing non-loopback host {args.host!r}; allowed: {sorted(ALLOWED_LOOPBACK_HOSTS)}",
            file=sys.stderr,
            flush=True,
        )
        return 2

    base = BackendSettings.from_env()
    cfg = BackendSettings(
        host=args.host,
        port=args.port,
        db_path=base.db_path,
        ledger_path=base.ledger_path,
        base_root=base.base_root,
        jobs_output_root=base.jobs_output_root,
        speech_cache_dir=base.speech_cache_dir,
        cors_origins=base.cors_origins,
        allow_live_gemini_analysis=base.allow_live_gemini_analysis,
        default_per_job_api_budget=base.default_per_job_api_budget,
        max_per_job_api_budget=base.max_per_job_api_budget,
        cartoon_profile=base.cartoon_profile,
    )
    app = create_app(cfg, start_worker=True, create_migration_backup=True)
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
