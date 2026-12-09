# StoryToon Generic Automatic Script Analysis Engine (Phase 5)

## Overview
Phase 5 enables **generic script-to-blueprint planning** across English (`en`) and Telugu (`te`) inputs in TXT, Markdown (`.md`), or JSON (`.json`) formats without writing bespoke Python modules for each new story.

---

## Core Modules (`storytoon/automation/`)
1. **`script_input.py`** — Multi-format ingestion (`load_script_input`) with Unicode Telugu detection (`detect_script_language`), raw dialogue preservation, and dual SHA-256 checksums (`raw_sha256`, `normalized_sha256`).
2. **`story_blueprint_schema.py`** — Draft-2020-12 JSON schema (`GENERIC_STORY_BLUEPRINT_SCHEMA`) and cryptographic approval gate (`enforce_blueprint_approval_gate`) ensuring any script modification invalidates prior approvals.
3. **`script_analyzer.py`** — Integrates `GeminiScriptClient` (`storytoon/gemini_client.py`) with model compatibility checking (`check_gemini_model_compatibility`), offline mockable fixture mode (`gemini_fixture`), explicit live mode (`gemini_live`), and safe offline EN/TE parser mode (`deterministic`). Automatically removes decorative clutter props and consolidates tiny unjustified single-beat background hops.
4. **`story_complexity.py`** — Evaluates story complexity (`evaluate_story_complexity`) enforcing priority on natural walking, talking, and listening over complicated acrobatic actions.
5. **`capability_validator.py`** — Connects to SQLite (`database/storytoon.db`), `backgrounds_registry.json`, `action_capability_registry.json`, and active Google Gemini `voice_profiles` to resolve assets and flag missing characters, missing backgrounds, unsupported actions, and unapproved assets.
6. **`scene_planner.py`** — Assembles validated `StoryBlueprint` plans with ground-aligned cast slots, directional facing maps, EN/TE duration estimation (`<= 300.0s`), conservative camera shot plans, and a generic CLI.

---

## Generic CLI Usage
```powershell
.venv\Scripts\python.exe -m storytoon.automation.scene_planner analyze --input stories\automation_phase5_samples\the_echoing_bamboo_trail.md --output output\audit\sample_blueprint.json
.venv\Scripts\python.exe -m storytoon.automation.scene_planner analyze --input stories\automation_phase5_samples\waterfall_friendship_te.txt --language te
```

## Review Studio
- `assets/themes/panchatantra/previews/automatic_story_planning_studio.html`
