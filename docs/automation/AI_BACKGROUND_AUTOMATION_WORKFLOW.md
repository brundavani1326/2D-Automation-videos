# StoryToon Reusable AI Background Automation Workflow

This document defines the reusable, non-story-specific pipeline for analyzing background visual requirements from any story script, auditing existing assets, preparing generation prompts, validating/registering newly created backgrounds, and automatically selecting them during rendering.

> **Status & Governance Note:** External paid live image-generation HTTP APIs are **not** invoked automatically. Missing artwork is generated either through an explicitly authorized tool/workflow (such as the `image-generator` subagent or an artist-exported local file under `assets/`) and always enters SQLite as `pending_review` until explicitly approved by a human reviewer.

---

## Stage 1 — Extracting Visual Requirements

1. **Script Ingestion & Structured Outline (`storytoon/automation/script_input.py`, `storytoon/automation/script_analyzer.py`)**
   - Load English, Telugu, Markdown, TXT, or JSON scripts via `load_script_input`.
   - Identify per-scene background hints (`[Background: ...]` tags or keyword inference via `BACKGROUND_KEYWORDS`), time-of-day/lighting presets (`morning`, `day`, `sunset`), narrative action requirements (`walking` vs conversation), and scenic look targets (`water`, `waterfall`, `horizon_view`).
2. **Blueprint Planning (`storytoon/automation/scene_planner.py`)**
   - `plan_story_from_script` produces a validated `StoryBlueprint` containing `requirements.backgrounds`, `scenes[].background_id`, `lighting_preset`, `participants`, and `turns`.

---

## Stage 2 — Searching Existing Backgrounds

1. **Canonical Environment Taxonomy & Registry (`storytoon/automation/raster_background_registry.py`, `storytoon/automation/asset_scoring.py`)**
   - Query the SQLite `backgrounds` table (`database/storytoon.db`) and `backgrounds_registry.json`.
   - Normalize environment aliases cleanly via `canonicalize_location_type` / `canonicalize_environment_type` (for example mapping `peaceful_riverbank` -> `riverbank` without splitting SQLite taxonomy).
2. **Catalog Inspection (`storytoon/automation/background_resolver.py`)**
   - Load each candidate's `.metadata.json` and SQLite record (`width`, `height`, `time_of_day`, `lighting`, `ground_alignment_y`, `walkable_area`, `obstacle_areas`, `landmarks`, `style_consistency`, `approval_status`, `version`).

---

## Stage 3 — Identifying Missing Visual Features

1. **Real Asset Feature Audit (`storytoon/automation/background_relevance.py`)**
   - `inspect_actual_background_features(background_id)` and `audit_story_backgrounds_relevance(background_ids)` inspect actual SVG layer geometry or verified raster metadata rather than relying on filenames.
   - `REQUIRED_ENVIRONMENT_FEATURES` lists concrete per-environment visual requirements (e.g., `visible_pathway`, `small_stones_on_path`, `fallen_leaves_on_path` for pathways; `waterfall_cascade`, `plunge_pool`, `mossy_basalt_rocks_and_mist` for waterfalls).
   - Programmatic SVGs missing required details (for example an empty `<g id="water"/>` or missing walking trail) are flagged with `replacement_recommended = True` and concrete `missing_visual_details`.

---

## Stage 4 — Creating Image-Generation Prompts

1. **Style-Locked Prompt Construction (`assets/themes/panchatantra/magnific_imports/backgrounds/`)**
   - Anchor all prompts to an approved/reference style baseline (e.g., `forest_pathway_morning_1920x1080.png`) specifying:
     - 2D hand-painted children's storybook cartoon style, warm dark-brown ink outlines, soft cel shading, rich Indian tropical forest palette.
     - Landscape 16:9 side-view perspective with consistent ground plane alignment (`y ≈ 935–950` at `1920x1080`) and unobstructed flat walking foreground.
     - Required landmarks kept clear of main foreground conversation corridor (`x ≈ 320–1600`).
     - Strict negatives: zero characters, animals, humans, text, logos, watermarks, 3D rendering, or photorealism.

---

## Stage 5 — Generating Missing Artwork Through an Authorized Provider

1. **Controlled Generation / Local Import**
   - Generate or import artwork using an authorized provider (e.g., StoryToon's `image-generator` subagent or locally exported artwork placed under `assets/themes/panchatantra/magnific_imports/backgrounds/`).
   - Export clean Full HD (`1920x1080`) PNGs (and optional `3840x2160` 4K masters) via Lanczos resampling without aspect distortion.
   - Record **truthful provenance** (`generation_provider = "image-generator-subagent"`, `source_attribution`) and never label assets as Magnific AI unless generated/exported through Magnific AI.

---

## Stage 6 — Validating and Registering Artwork

1. **Safety Backup & Validation (`storytoon/automation/raster_background_registry.py`)**
   - Create a transactionally consistent SQLite `backup()` snapshot before schema or asset updates.
   - Run `validate_raster_background_image` to verify readable PNG decoding, minimum `1920x1080` dimensions, `16:9` aspect ratio, file byte size, and SHA-256 checksum.
   - Verify `location_type` against `EXISTING_LOCATION_TAXONOMY`.
   - Enforce duplicate protection by checking `background_id` and `checksum_sha256`. Register one Full HD row per environment (referencing any 4K master in metadata rather than duplicating DB rows) and preserve all earlier SVG versions.
2. **Metadata Persistence & Approval Gate (`storytoon/background_animation.py`, `storytoon/automation/human_approval_workflow.py`)**
   - Write `.metadata.json` and SQLite `placement_zones_json` containing `ground_anchors`, `walkable_area`, `obstacle_areas`, `landmarks`, `environmental_features`, and `style_consistency`.
   - Register every new background strictly as `approval_status = "pending_review"` (zero auto-approvals).
   - Rebuild `assets/themes/panchatantra/metadata/backgrounds_registry.json`.

---

## Stage 7 — Automatic Background Selection & Placement Verification

1. **Deterministic Scoring (`storytoon/automation/asset_scoring.py`, `storytoon/automation/background_resolver.py`)**
   - `score_background_candidate` rejects missing files, theme mismatches, wrong canonical environment types, non-walkable scenes, and unapproved assets in `mode="production"`.
   - Eligible candidates are ranked generically on: environment match, version quality (`v3` raster > `v2` SVG > `v1` SVG), verified visual feature coverage, time-of-day match, storybook art style consistency, walkable/conversation ground suitability, location continuity, and approval tier.
2. **Ground & Landmark-Safe Placement (`storytoon/automation/background_engine.py`, `storytoon/automation/asset_resolver.py`)**
   - `compute_background_cast_slots` snaps characters onto `ground_profile` within `walkable_area`, avoids `obstacle_areas` (such as river water or side banyan roots), and keeps tall characters (`gajju_elephant`) out of primary scenic landmark cones (`keep_tall_characters_clear`).
   - Before approving for full production rendering, run short scene-level visual preview renders under `output/previews/` (`mode="review"`, `audio_mode="cached_only"`) and visually verify PNG frames before advancing assets through human review in the Production Readiness Studio.
