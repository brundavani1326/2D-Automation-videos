"""Command-line interface for StoryToon Phase 1 (Script-to-JSON)."""

import argparse
import json
from pathlib import Path
import sys

from storytoon.catalog import BACKGROUNDS, CHARACTERS
from storytoon.exceptions import InputValidationError, StoryToonError
from storytoon.generator import generate_scenes_from_story
from storytoon.schema import validate_scene_script


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="storytoon",
        description="StoryToon Phase 1: Convert a short story into validated cartoon scene JSON.",
    )
    input_group = parser.add_mutually_exclusive_group()
    input_group.add_argument(
        "-f",
        "--file",
        type=Path,
        help="Path to a UTF-8 text file containing the short story.",
    )
    input_group.add_argument(
        "-s",
        "--story",
        type=str,
        help="Short story text passed directly on the command line.",
    )
    input_group.add_argument(
        "--validate-json",
        type=Path,
        help="Validate an existing JSON file against the schema and asset catalog.",
    )
    input_group.add_argument(
        "--show-catalog",
        action="store_true",
        help="Print the fixed catalog of allowed characters and backgrounds.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Optional file path to save the generated JSON output.",
    )
    return parser


def _print_catalog() -> None:
    payload = {
        "characters": [
            {"id": char.id, "name": char.name, "description": char.description}
            for char in CHARACTERS.values()
        ],
        "backgrounds": [
            {"id": bg.id, "name": bg.name, "description": bg.description}
            for bg in BACKGROUNDS.values()
        ],
    }
    print(json.dumps(payload, indent=2))


def _read_story_file(path: Path) -> str:
    if not path.is_file():
        raise InputValidationError(f"Story file not found: {path}")
    return path.read_text(encoding="utf-8")


def _validate_existing_json(path: Path) -> None:
    if not path.is_file():
        raise InputValidationError(f"JSON file not found: {path}")
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputValidationError(
            f"File '{path}' is not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})."
        ) from exc

    validated = validate_scene_script(parsed)
    print(f"VALID: '{path}' passed schema and catalog validation ({len(validated['scenes'])} scenes).")


def main(argv: list[str] | None = None) -> int:
    """Run the StoryToon CLI and return a process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.show_catalog:
            _print_catalog()
            return 0

        if args.validate_json is not None:
            _validate_existing_json(args.validate_json)
            return 0

        if args.file is not None:
            story_text = _read_story_file(args.file)
        elif args.story is not None:
            story_text = args.story
        else:
            parser.print_help()
            return 2

        result = generate_scenes_from_story(story_text)
        formatted_json = json.dumps(result, indent=2, ensure_ascii=False)

        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(formatted_json + "\n", encoding="utf-8")

        print(formatted_json)
        return 0
    except StoryToonError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
