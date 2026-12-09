"""Read-only StoryToon architecture audit."""

import ast
import json
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent.parent

SOURCE = ROOT / "storytoon"

REPORT_DIR = ROOT / "output" / "audit"

REQUIRED_MODULES = [
    "catalog",
    "config",
    "schema",
    "generator",
    "gemini_client",
    "prompt_builder",
    "asset_registry",
    "asset_validator",
    "expression_engine",
    "action_engine",
    "scene_composer",
    "dialogue_engine",
    "prop_engine",
    "batch_renderer",
    "png_exporter",
    "audio_engine",
    "story_audio_generator",
    "story_translator",
    "timing_engine",
    "audio_mixer",
    "character_rig",
    "idle_animation",
    "blink_animation",
    "mouth_animation",
    "lip_sync",
    "locomotion_animation",
    "gesture_animation",
    "body_animation",
    "prop_animation",
    "animation_engine",
    "animated_preview",
    "video_config",
    "frame_renderer",
    "scene_video_encoder",
    "video_audio_sync",
    "video_concatenator",
    "sound_library",
    "sound_mixer",
    "enhanced_video",
    "video_exporter",
    "video_validator",
]

PATH_MARKERS = {
    "output",
    "assets",
    "scenes.json",
    "resolved_scenes.json",
    "resolved_scenes_te.json",
    "complete_cartoon.html",
    "complete_story.wav",
    "latest_export.json",
}

SAMPLE_MARKERS = (
    "the mysterious compass",
    "sample_story",
    "sample_story_props",
)

PATH_VARIABLES = (
    "ROOT",
    "OUTPUT",
    "OUTPUT_DIR",
    "PROJECT_ROOT",
    "VIDEO_DIR",
    "AUDIO_DIR",
    "TIMELINE_DIR",
    "PREVIEW_DIR",
    "DESTINATION",
    "DEFAULT_STORY",
    "MANIFEST_DIR",
    "EXPORT_DIR",
    "PREVIEW_PATH",
)


def inspect_file(path):

    source = path.read_text(
        encoding="utf-8-sig"
    )

    result = {
        "file": path.relative_to(ROOT).as_posix(),
        "lines": len(source.splitlines()),
        "syntax_valid": True,
        "functions": [],
        "classes": [],
        "internal_imports": [],
        "external_imports": [],
        "path_variables": [],
        "path_references": [],
        "sample_references": [],
        "possible_fixed_scene_counts": [],
        "has_cli": False,
    }

    try:

        tree = ast.parse(source)

    except SyntaxError as error:

        result["syntax_valid"] = False

        result["syntax_error"] = {
            "line": error.lineno,
            "message": error.msg,
        }

        return result

    for node in ast.walk(tree):

        if isinstance(
            node,
            (ast.FunctionDef, ast.AsyncFunctionDef)
        ):

            if node in tree.body:

                result["functions"].append({
                    "name": node.name,
                    "line": node.lineno,
                    "signature": ast.unparse(node.args),
                    "async": isinstance(
                        node, ast.AsyncFunctionDef
                    ),
                })

        elif isinstance(node, ast.ClassDef):

            result["classes"].append({
                "name": node.name,
                "line": node.lineno,
            })

        elif isinstance(node, ast.ImportFrom):

            module = node.module or ""

            if module.startswith("storytoon"):

                result["internal_imports"].append({
                    "module": module,
                    "names": [
                        alias.name
                        for alias in node.names
                    ],
                })

            elif node.level:

                result["internal_imports"].append({
                    "module": "." * node.level + module,
                    "names": [
                        alias.name
                        for alias in node.names
                    ],
                })

            elif module:

                result["external_imports"].append(
                    module
                )

        elif isinstance(node, ast.Import):

            for alias in node.names:

                if alias.name.startswith("storytoon"):

                    result["internal_imports"].append({
                        "module": alias.name,
                        "names": [],
                    })

                else:

                    result["external_imports"].append(
                        alias.name
                    )

        elif isinstance(node, ast.Assign):

            for target in node.targets:

                if (
                    isinstance(target, ast.Name)
                    and target.id in PATH_VARIABLES
                ):

                    result["path_variables"].append({
                        "name": target.id,
                        "line": node.lineno,
                        "expression": ast.unparse(
                            node.value
                        ),
                    })

        elif isinstance(node, ast.Constant):

            if isinstance(node.value, str):

                value = node.value

                lowered = value.lower()

                normalized = lowered.replace("\\", "/")

                if (
                    normalized in PATH_MARKERS
                    or normalized.startswith("output/")
                    or normalized.startswith("assets/")
                    or normalized.startswith("/output/")
                ):

                    result["path_references"].append({
                        "line": node.lineno,
                        "value": value[:200],
                    })

                if any(
                    marker in lowered
                    for marker in SAMPLE_MARKERS
                ):

                    result["sample_references"].append({
                        "line": node.lineno,
                        "value": value[:200],
                    })

        elif isinstance(node, ast.Name):

            if any(
                marker in node.id.lower()
                for marker in SAMPLE_MARKERS
            ):

                result["sample_references"].append({
                    "line": node.lineno,
                    "value": node.id,
                })

        elif isinstance(node, ast.Call):

            if (
                isinstance(node.func, ast.Name)
                and node.func.id == "range"
                and len(node.args) == 1
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value == 4
            ):

                result["possible_fixed_scene_counts"].append({
                    "line": node.lineno,
                    "expression": "range(4)",
                })

        elif isinstance(node, ast.If):

            expression = ast.unparse(node.test)

            if "__name__" in expression and "__main__" in expression:

                result["has_cli"] = True

    result["external_imports"] = sorted(
        set(result["external_imports"])
    )

    return result


def inspect_outputs():

    paths = [
        "output/scenes.json",
        "output/resolved_scenes.json",
        "output/resolved_scenes_te.json",
        "output/audio/audio_manifest_en.json",
        "output/audio/audio_manifest_te.json",
        "output/audio/timing/timeline_en.json",
        "output/audio/timing/timeline_te.json",
        "output/animation/timelines/animation_en.json",
        "output/animation/timelines/animation_te.json",
        "output/animation/previews/complete_cartoon.html",
        "output/video/manifests/frames_en.json",
        "output/video/manifests/frames_te.json",
        "output/video/manifests/complete_video_en.json",
        "output/video/manifests/complete_video_te.json",
        "output/video/manifests/enhanced_video_en.json",
        "output/video/manifests/enhanced_video_te.json",
        "output/video/manifests/final_validation_report.json",
        "output/exports/manifests/latest_export.json",
    ]

    return [
        {
            "path": item,
            "exists": (ROOT / item).is_file(),
            "size_bytes": (
                (ROOT / item).stat().st_size
                if (ROOT / item).is_file()
                else 0
            ),
        }
        for item in paths
    ]


def run_audit():

    if not SOURCE.is_dir():

        raise FileNotFoundError(SOURCE)

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    files = sorted(
        SOURCE.rglob("*.py")
    )

    main = ROOT / "main.py"

    if main.is_file():

        files.append(main)

    modules = [
        inspect_file(path)
        for path in files
    ]

    missing = [
        name
        for name in REQUIRED_MODULES
        if not (SOURCE / f"{name}.py").is_file()
    ]

    dependencies = Counter()

    for module in modules:

        for dependency in module["external_imports"]:

            dependencies[dependency] += 1

    test_files = sorted(
        (ROOT / "tests").glob("test_*.py")
    )

    output_files = inspect_outputs()

    report = {
        "python_files": len(modules),
        "total_lines": sum(
            module["lines"]
            for module in modules
        ),
        "total_functions": sum(
            len(module["functions"])
            for module in modules
        ),
        "total_classes": sum(
            len(module["classes"])
            for module in modules
        ),
        "syntax_errors": [
            module["file"]
            for module in modules
            if not module["syntax_valid"]
        ],
        "missing_required_modules": missing,
        "path_reference_count": sum(
            len(module["path_references"])
            for module in modules
        ),
        "sample_reference_count": sum(
            len(module["sample_references"])
            for module in modules
        ),
        "test_files": [
            path.name
            for path in test_files
        ],
        "imported_modules": dict(dependencies),
        "existing_outputs": output_files,
        "modules": modules,
    }

    destination = (
        REPORT_DIR / "architecture_audit.json"
    )

    destination.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 55)
    print("STORYTOON ARCHITECTURE AUDIT")
    print("=" * 55)

    print("Python files:", report["python_files"])
    print("Total lines:", report["total_lines"])
    print("Functions:", report["total_functions"])
    print("Classes:", report["total_classes"])
    print("Test files:", len(test_files))
    print("Syntax errors:", len(report["syntax_errors"]))
    print("Missing required modules:", len(missing))

    print(
        "Path references:",
        report["path_reference_count"]
    )

    print(
        "Sample-story references:",
        report["sample_reference_count"]
    )

    print("\nMODULES REQUIRING PATH REVIEW")

    for module in modules:

        variables = len(module["path_variables"])

        references = len(module["path_references"])

        if variables or references:

            print(
                f"{module['file']} | "
                f"Path variables: {variables} | "
                f"References: {references}"
            )

    print("\nSAMPLE-STORY REFERENCES")

    for module in modules:

        for item in module["sample_references"]:

            print(
                f"{module['file']}:"
                f"{item['line']} | "
                f"{item['value']}"
            )

    print("\nEXISTING GENERATED OUTPUTS")

    for item in output_files:

        status = (
            "OK" if item["exists"]
            else "MISSING"
        )

        print(f"[{status}] {item['path']}")

    if missing:

        print("\nMISSING MODULES")

        for name in missing:

            print("[MISSING]", name)

    print("\n[REPORT]", destination)

    print("[OK] Existing source files unchanged")

    print("[SUCCESS] Architecture audit completed")

    return report


if __name__ == "__main__":

    run_audit()
