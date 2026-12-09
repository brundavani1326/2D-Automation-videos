# StoryToon Generic Script-to-Cartoon Automation Architecture

**Phase:** Phase 1 Architecture Audit & Blueprint  
**Status:** Design Proposed (No engine implementation in Phase 1)  
**Target:** Parameterized, story-agnostic bilingual (English + Telugu) Full HD 30 FPS cartoon generator capable of producing arbitrary stories across any combination of registered characters without per-story Python code.

---

## 1. Architectural Principles

1. **Data-Driven over Code-Per-Story:** A new story requires only a structured story specification (or raw user prompt), not new `.py` scripts (`koko_story_builder.py`, `panchatantra_phase4_*`, etc.).
2. **Reuse Verified Core Modules:** Preserve and wrap proven modules rather than rewriting them:
   - SVG rigging & expression engine: `storytoon/animal_rig.py`, `storytoon/animal_rig_schema.py`, `storytoon/animal_expressions.py`, `storytoon/animal_animation.py`
   - Orientation, joint projection & acting primitives: `storytoon/character_orientation.py`, `storytoon/v2_animal_acting.py`, `storytoon/koko_story_builder.py` (`evaluate_koko_story_acting` refactored into generic actor registry)
   - Google Gemini TTS + batch silence splitter: `storytoon/gemini_tts_provider.py`, `storytoon/koko_tts_and_timeline.py` (`split_audio_by_text_proportions`)
   - Audio analysis & mixing: `storytoon/lip_sync.py`, `storytoon/panchatantra_audio_mixer.py`
   - Video rendering & FFmpeg verification: `storytoon/panchatantra_phase5_validator.py`, `storytoon/scene_video_encoder.py`
3. **Strict Asset Continuity & Gatekeeping:** Missing assets (`character`, `background`, `prop`, `voice_profile`) must halt or enter explicit asset creation before rendering; unrequested props and simultaneous prop duplication are rejected by schema validation.
4. **Gemini TTS Only (Zero Silent Edge-TTS Fallback):** Built-in prebuilt voices (`sulafat`, `achird`, `leda`, `puck`, plus verified DB voices) with automatic quota-aware batching (`MultiSpeakerVoiceConfig` + DP silence-valley segmentation).

---

## 2. End-to-End 14-Stage Automation Pipeline

```mermaid
flowchart TD
    A["1. Story Input (Prompt / Theme / Duration Target)"] --> B["2. AI Script Analysis (storytoon/automation/script_analyzer.py)"]
    B --> C["3. Structured Scene Generation (storytoon/automation/scene_generator.py)"]
    C --> D["4. Character Selection (storytoon/automation/asset_matcher.py)"]
    C --> E["5. Background Selection (storytoon/automation/asset_matcher.py)"]
    C --> F["6. Prop Selection & Continuity Map (storytoon/automation/prop_planner.py)"]
    D & E & F --> G["7. Missing Asset Detection Gate (storytoon/automation/gap_detector.py)"]
    G -->|Zero Missing| H["8. Character Action, Facing & Camera Planning (storytoon/automation/action_choreographer.py)"]
    G -->|Missing Found| G2["Report Exact Asset Gaps / Trigger Creation"]
    H --> I["9. Google Gemini TTS Synthesis (storytoon/automation/tts_orchestrator.py)"]
    I --> J["10. Actual Duration & Dialogue Timing (storytoon/automation/timeline_builder.py)"]
    J --> K["11. RMS Active-Speaker Lip-Sync (storytoon/lip_sync.py)"]
    K --> L["12. Unified Character & Prop Animation Evaluator (storytoon/automation/pose_evaluator.py)"]
    I & L --> M["13. 48kHz Multi-Layer Audio Mixing (storytoon/panchatantra_audio_mixer.py)"]
    L & M --> N["14. Parameterized Chromium + FFmpeg Renderer & Final Validation"]
```

---

## 3. Proposed Module Layout (`storytoon/automation/`)

| Proposed Module | Primary Responsibility | Reused Existing Dependencies |
|---|---|---|
| `storytoon/automation/config_schemas.py` | Pydantic / JSON-Schema definitions for Story Request, Canonical Story Script, Scene Plan, Asset Resolution, and Master Timeline | `jsonschema`, `animal_rig_schema.py` |
| `storytoon/automation/script_analyzer.py` | Normalizes raw story text or prompt via Gemini text model into beats, cast list, moral, emotions, and target durations (EN & TE) | `storytoon/config.py`, `gemini_client.py` |
| `storytoon/automation/scene_generator.py` | Partitions beats into sequential scenes enforcing single coherent environments, prop ownership windows, and pacing bounds (`<= 300s`) | `storytoon/v2_story_planner.py` continuity rules |
| `storytoon/automation/asset_matcher.py` | Queries `database/storytoon.db` + disk registries via tags, species, moods, and locations; selects `characters`, `backgrounds`, `props`, `music`, `sfx`, and Gemini `voice_profiles` | `storytoon/asset_database.py`, `panchatantra_db_resolver.py` |
| `storytoon/automation/gap_detector.py` | Compares required cast/props/expressions/actions/voices against verified on-disk & DB capabilities; outputs structured missing-asset checklist | `animal_rig_schema.py`, `character_capability_matrix.json` |
| `storytoon/automation/action_choreographer.py` | Computes collision-free stage placements (`x`, `y`, `scale`), automatic left/right facing (`character_orientation.py`), gaze targets, multi-phase actions, and prop attachment coordinates | `storytoon/character_orientation.py` |
| `storytoon/automation/tts_orchestrator.py` | Plans optimal single-speaker and `MultiSpeakerVoiceConfig` Gemini TTS batches, tracks quota/models, executes DP silence splitting & WAV/MP3 normalization | `storytoon/gemini_tts_provider.py`, `storytoon/koko_tts_and_timeline.py` |
| `storytoon/automation/timeline_builder.py` | Builds deterministic `master_timeline_{lang}.json` synced to actual WAV durations, calculates inter-beat scenic pauses, schedules SFX/music/ambience, runs `lip_sync.py` strictly on active speakers | `storytoon/lip_sync.py`, `storytoon/panchatantra_audio_mixer.py` |
| `storytoon/automation/pose_evaluator.py` | Unified data-driven pose & action evaluator dispatching `quadruped`, `small_mammal`, and `biped` rigs using `rig.json` capabilities (eliminates per-character hardcoded `if/elif` chains) | `storytoon/animal_animation.py`, `storytoon/v2_animal_acting.py` |
| `storytoon/automation/universal_studio.py` | Generates parameterized HTML/JS stage dynamically for N arbitrary characters, M backgrounds, and K props directly from timeline JSON (replaces `koko_studio.html` & `full_story_studio.html`) | `storytoon/koko_renderer.py`, `storytoon/panchatantra_phase4_studio.py` |
| `storytoon/automation/video_pipeline.py` | End-to-end resumable scene-chunked Chromium capture -> FFmpeg H.264/AAC encoding -> comprehensive A/V validation -> SQLite `video_exports` registration | `storytoon/panchatantra_phase5_validator.py`, `storytoon/scene_video_encoder.py` |

---

## 4. Core JSON Contracts (Input / Output Schemas)

### A. Pipeline Input (`StoryAutomationRequest`)
```json
{
  "story_id": "string (slug)",
  "title": {"en": "string", "te": "string"},
  "prompt_or_synopsis": "string",
  "languages": ["en", "te"],
  "target_duration_range_sec": [180, 240],
  "max_duration_sec": 300,
  "cast_override": ["gajju_elephant", "chikki_squirrel", "koko_monkey"],
  "require_approved_assets": false,
  "tts_policy": {
    "provider": "google_gemini_tts",
    "allow_edge_tts_fallback": false,
    "batch_multi_speaker": true
  },
  "output_root": "output/stories/{story_id}"
}
```

### B. Canonical Scene Plan (`GenericScenePlan`)
Each scene explicitly declares:
- `scene_id`, `background_id`, `music_track`, `ambience_track`, `camera_keyframes[]`
- `participants[]`: `{character_id, rig_scale, ground_y, entry_x, exit_x, facing}`
- `prop_timeline[]`: `{instance_id, prop_id, state, visible_window: [t0, t1], location_mode: "ground"|"attached_to_joint", attached_character, attached_joint, x, y, scale}`
- `dialogue_beats[]`: `{line_id, speaker_id, emotion, intensity, style_direction, text_by_lang, actor_actions: {char_id: {action, target_x, target_y}}, sfx}`

### C. Canonical Frame Timeline (`GenericMasterTimeline`)
Identical to the verified architecture proven in `koko_timeline_{lang}.json`, parameterized cleanly over `characters: dict[character_id, FramePose]`, `props: list[FrameProp]`, `environments: list[FrameEnv]`, `camera`, `subtitle`, and `audio` paths so **one single HTML stage and renderer can render any story with 1, 2, 3, or N characters**.

---

## 5. Multi-Animal Scalability & Validation Rules

1. **Rig-Agnostic Joint Dispatch:** Animations read `rig.json` (`character_category`, `joint_pivots`, `rotation_limits`, `ground_alignment`) instead of switching on literal `"gajju_elephant"` or `"koko_monkey"` names.
2. **Spatial Slot Allocator:** Given `N` characters in a scene (`width=1920`), `action_choreographer.py` distributes horizontal ground positions smoothly (avoiding character overlap & ensuring `facing_direction` points toward the active visual focus or partner).
3. **Exclusive Prop Continuity:** Any prop marked `"exclusive": true` (such as `golden_seed` or a picked `mango_fruit`) is validated not to have overlapping `visible_window` intervals across different coordinates or holders.
4. **Strict Gemini Voice Binding:** Voice assignments are loaded from an authoritative `gemini_voice_profiles` registry inside `database/storytoon.db` (replacing legacy Edge-TTS defaults while preserving `Narrator=sulafat`, `Gajju=achird`, `Chikki=leda`, `Koko=puck`).
