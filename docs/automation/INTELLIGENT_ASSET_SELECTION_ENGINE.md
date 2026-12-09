# StoryToon Intelligent Asset Selection & Scene Resolution Engine (Phase 6)

## Architecture Overview (`storytoon/automation/`)
Phase 6 converts any Phase 5 `StoryBlueprint` into a complete, deterministic `ResolvedScenePlan` without story-specific Python code:

1. **`asset_scoring.py`** — Hard-constraint gate + transparent deterministic ranking weights (narrative relevance, theme match, continuity, version quality, approval status) with explicit selection/rejection reasons.
2. **`character_resolver.py`** — SQLite + `rig.json` + expression SVG resolver supporting IDs, species, EN/TE aliases, emotion checks, and identity locks (zero silent animal substitution).
3. **`background_resolver.py`** — Location/theme/walkability/continuity resolver preferring V2 backgrounds for authorized review previews without auto-approving.
4. **`voice_resolver.py`** — Exclusive Google Gemini TTS voice selector (`Sulafat`, `Achird`, `Leda`, `Puck`, EN/TE) forbidding Edge-TTS fallbacks.
5. **`action_resolver.py`** — Capability-registry action + expression SVG resolver forbidding silent substitution of unsupported actions with `idle`, while keeping narrator beats mouth-closed.
6. **`resolved_scene_schema.py`** — Draft-2020-12 JSON schema validating all resolved scene fields and forbidding invented final audio timings prior to Phase 7 TTS.
7. **`render_readiness.py`** — Classifies gaps into `mandatory_blockers`, `optional_missing_capabilities`, `pending_human_approval`, and `recommended_improvements`, enforcing **Review Mode** vs **Production Mode**.
8. **`asset_resolver.py`** — Orchestrator + generic CLI (`python -m storytoon.automation.asset_resolver resolve ...`) writing `resolved_scene_plan.json`, `selected_assets.json`, `asset_selection_report.json`, `missing_assets_report.json`, and `render_readiness_report.json`.

---

## Generic CLI Commands (PowerShell)
```powershell
.venv\Scripts\python.exe -m storytoon.automation.asset_resolver resolve --input stories\automation_phase5_samples\the_echoing_bamboo_trail.md --mode review --out-dir output\automation_phase6\cli_en_review
.venv\Scripts\python.exe -m storytoon.automation.asset_resolver resolve --input stories\automation_phase5_samples\waterfall_friendship_te.txt --mode review --dry-run
.venv\Scripts\python.exe -m storytoon.automation.asset_resolver resolve --input stories\automation_phase5_samples\the_echoing_bamboo_trail.md --mode production --dry-run
```

## Review Studio
- `assets/themes/panchatantra/previews/intelligent_asset_selection_studio.html`
