# StoryToon Automation Development Roadmap

**Baseline:** Phase 1 Complete (Preservation, Inventory, Backup, DB Audit & Architecture Design)  
**Verified Baseline:** `218` passing automated tests, `36/36` original files preserved, EN/TE videos for *The Mysterious Compass*, *Raju Demo*, *The Elephant Who Forgot His Strength (V1)*, *Gajju and the Little Seed (V2 Demo)*, and *Koko and the Mango Promise*.

---

## Priority Remediation Before Automation Engine Build

1. **Synchronize SQLite Database (`database/storytoon.db`):**
   - Register `koko_monkey` (base SVG, `rig.json`, 9 expressions including `selfish.svg`, 8 animations) and `mango_tree` (3 states + `prop.json`).
   - Deduplicate the `voice_profiles` table (7 duplicate Edge-TTS `(character_id, language, voice_id)` groups currently exist across 26 rows).
   - Add a schema-clean Gemini TTS voice profile tier preserving `narrator=sulafat`, `gajju_elephant=achird`, `chikki_squirrel=leda`, `koko_monkey=puck`.
   - Register `gajju_and_the_little_seed` and `koko_and_the_mango_promise` stories + export records in `video_exports`.
2. **Formal Asset Review Promotion:**
   - Currently `0` individual assets in `database/storytoon.db` have `approval_status='approved'` (all are `pending_review`). Establish a clean CLI review-approval command after human playback sign-off on Koko & V2 demos.

---

## Phased Rollout Plan

### Phase 2 — Database Sync & Generic Configuration Registry
- **Goal:** Eliminate hardcoded dictionaries (`KOKO_VOICES`, `DEFAULT_V2_VOICE_MAP`, prop lists, output paths).
- **Deliverables:**
  - `storytoon/automation/db_sync.py`: Idempotent registration & deduplication for characters, props, Gemini voices, stories, and `video_exports`.
  - `storytoon/automation/config_schemas.py`: Strict JSON schemas for `StoryAutomationRequest`, `GenericScenePlan`, and `GenericMasterTimeline`.
  - Unit tests verifying Koko, Mango Tree, and deduplicated Gemini voice resolution via SQLite.

### Phase 3 — Unified Rig-Agnostic Acting & Universal HTML Studio
- **Goal:** Replace separate per-story renderers (`panchatantra_phase4_studio.py`, `v2_quality_demo.py`, `koko_renderer.py`) with one parameterized stage & action engine.
- **Deliverables:**
  - `storytoon/automation/pose_evaluator.py`: Unified dispatcher supporting `quadruped`, `small_mammal`, and `biped` categories plus missing actions (e.g., Gajju `running`/`trunk_holding`, Chikki `climbing`, Koko `picking_up`/`sharing`, general multi-character `hugging`/`waving`).
  - `storytoon/automation/action_choreographer.py`: Automatic N-character spatial layout, `character_orientation.py` speaker-facing enforcement, camera focus tracking, and world-space joint prop attachment.
  - `storytoon/automation/universal_studio.py`: Parameterized HTML/Playwright stage mounting arbitrary casts, backgrounds, and exclusive prop lifecycles from timeline JSON.

### Phase 4 — AI Script Analysis, Asset Matching & Gap Detection
- **Goal:** Accept arbitrary Panchatantra / children's story prompts or scripts and automatically generate validated bilingual scene plans.
- **Deliverables:**
  - `storytoon/automation/script_analyzer.py` & `scene_generator.py`: Bilingual EN/TE story structuring, moral extraction, pacing estimation (`180–240s` or user target), and emotion progression checks.
  - `storytoon/automation/asset_matcher.py` & `gap_detector.py`: Tag/semantic DB lookup + pre-flight gap report before speech synthesis or rendering starts.

### Phase 5 — Quota-Resilient Gemini TTS & End-to-End Automated CLI
- **Goal:** Run `storytoon generate --story <file_or_prompt> --langs en,te` cleanly with zero manual scripts per story.
- **Deliverables:**
  - `storytoon/automation/tts_orchestrator.py`: Automatic single/multi-speaker Gemini batching, SHA-256 caching, `PerDay` model failover (`3.8-flash-tts` -> `3.8-flash-lite-tts` -> `2.5-flash-preview-tts` / `3.1-flash-tts-preview`), and DP silence-valley splitting.
  - `storytoon/automation/timeline_builder.py` & `video_pipeline.py`: End-to-end sample-exact timeline assembly, RMS active-speaker lip-sync, 48 kHz audio mixing, resumable scene-chunked MP4 encoding, and automatic FFmpeg validation + visual verification frames.
