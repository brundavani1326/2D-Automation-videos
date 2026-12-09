"""Command-line interface for StoryToon centralized SQLite asset database."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT
from storytoon.asset_repository import AssetRepository
from storytoon.story_repository import StoryRepository

DEFAULT_PANCHATANTRA_THEME = (
    ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "theme.json"
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="storytoon.asset_cli",
        description="Manage StoryToon's centralized SQLite theme, asset, and story database.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help="Path to SQLite database (default: database/storytoon.db)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    init_cmd = sub.add_parser("init-db", help="Initialize database schema and optional Panchatantra defaults.")
    init_cmd.add_argument("--seed-panchatantra", action="store_true", help="Seed theme.json and 10 draft concepts.")

    sub.add_parser("list-themes", help="List registered themes.")

    lc = sub.add_parser("list-characters", help="List characters.")
    lc.add_argument("--theme", default=None)
    lc.add_argument("--species", default=None)
    lc.add_argument("--status", default=None)
    lc.add_argument("--ready-only", action="store_true")

    lb = sub.add_parser("list-backgrounds", help="List backgrounds.")
    lb.add_argument("--theme", default=None)
    lb.add_argument("--location", default=None)
    lb.add_argument("--status", default=None)
    lb.add_argument("--ready-only", action="store_true")

    lp = sub.add_parser("list-props", help="List props.")
    lp.add_argument("--theme", default=None)
    lp.add_argument("--status", default=None)
    lp.add_argument("--ready-only", action="store_true")

    sr = sub.add_parser("search", help="Search characters, backgrounds, and props.")
    sr.add_argument("--query", default=None)
    sr.add_argument("--tag", default=None)
    sr.add_argument("--species", default=None)
    sr.add_argument("--location", default=None)
    sr.add_argument("--theme", default=None)
    sr.add_argument("--status", default=None)
    sr.add_argument("--ready-only", action="store_true")

    ls = sub.add_parser("list-stories", help="List draft/reviewed stories.")
    ls.add_argument("--theme", default=None)
    ls.add_argument("--status", default=None)

    va = sub.add_parser("validate-assets", help="Validate registered asset paths and readiness.")
    va.add_argument("--theme", default=None)

    sub.add_parser("stats", help="Display SQLite table row counts and validation summary.")

    args = parser.parse_args(argv)
    asset_repo = AssetRepository(db_path=args.db)
    story_repo = StoryRepository(db_path=args.db)

    try:
        if args.command == "init-db":
            result: dict[str, Any] = {"database": asset_repo.init_db()}
            if args.seed_panchatantra and DEFAULT_PANCHATANTRA_THEME.is_file():
                theme_row = asset_repo.seed_theme_from_json(DEFAULT_PANCHATANTRA_THEME)
                concepts = story_repo.seed_initial_concepts(theme_id=theme_row["theme_id"])
                result["seeded_theme"] = theme_row["theme_id"]
                result["seeded_concepts_count"] = len(concepts)
            print(json.dumps(result, indent=2))
            return 0

        if args.command == "list-themes":
            print(json.dumps(asset_repo.list_themes(), indent=2))
            return 0

        if args.command == "list-characters":
            print(
                json.dumps(
                    asset_repo.list_characters(
                        theme_id=args.theme,
                        species=args.species,
                        approval_status=args.status,
                        ready_only=args.ready_only,
                    ),
                    indent=2,
                )
            )
            return 0

        if args.command == "list-backgrounds":
            print(
                json.dumps(
                    asset_repo.list_backgrounds(
                        theme_id=args.theme,
                        location_type=args.location,
                        approval_status=args.status,
                        ready_only=args.ready_only,
                    ),
                    indent=2,
                )
            )
            return 0

        if args.command == "list-props":
            print(
                json.dumps(
                    asset_repo.list_props(
                        theme_id=args.theme,
                        approval_status=args.status,
                        ready_only=args.ready_only,
                    ),
                    indent=2,
                )
            )
            return 0

        if args.command == "search":
            print(
                json.dumps(
                    asset_repo.search_assets(
                        query=args.query,
                        tag=args.tag,
                        species=args.species,
                        location_type=args.location,
                        theme_id=args.theme,
                        approval_status=args.status,
                        ready_only=args.ready_only,
                    ),
                    indent=2,
                )
            )
            return 0

        if args.command == "list-stories":
            print(
                json.dumps(
                    story_repo.list_stories(theme_id=args.theme, review_status=args.status),
                    indent=2,
                )
            )
            return 0

        if args.command == "validate-assets":
            print(json.dumps(asset_repo.validate_asset_references(theme_id=args.theme), indent=2))
            return 0

        if args.command == "stats":
            print(json.dumps(asset_repo.get_database_stats(), indent=2))
            return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
