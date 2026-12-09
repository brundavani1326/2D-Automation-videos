# Generic End-to-End Cartoon Video Generation Engine (Phase 8)

## Architecture Overview

Phase 8 connects StoryToon Automation Phases 1–7 into one unified, reusable pipeline that transforms any supported script (`.txt`, `.md`, `.json`), story blueprint, or `master_timeline.json` into a validated `1920x1080` `30 FPS` H.264/AAC MP4 without writing story-specific Python rendering modules.

### Implemented Modules (`storytoon/automation/`)

1. **`scene_composer.py`**: Dynamically loads and caches only the referenced character rigs (`AnimalCharacterRig`), base & expression SVGs, precomputed viseme mouths (`_mouth_svg_elements`), layered 2D backgrounds (`load_background`), and necessary props (supporting zero-prop scenes cleanly). Evaluates deterministic frame states (`evaluate_deterministic_frame`) with clamped camera zoom/pan (preventing viewport-edge exposure), static ground invariants, smooth opening/scene/closing transitions, title & moral overlays, narrator/listener mouth suppression, and builds deterministic Chromium HTML (`window.__storyRenderFrame(idx)`).
2. **`render_checkpoint.py`**: Captures SHA-256 preservation manifests for Phase 7 outputs, checks available free disk space (`>= 1.5 GB`), partitions timelines into scene segments supporting partial scene/clip rendering (`selected_scenes`, `max_frames`), and maintains verified segment checksums in `render_checkpoint.json` for resumable execution.
3. **`generic_video_renderer.py`**: Captures exact frames (`1920x1080`, `device_scale_factor=1`, waiting for `document.fonts.ready`) across sequential or controlled multi-worker Chromium instances (`software_libx264_cpu`, `hardware_gpu_used=False`), validates every PNG/segment via `validate_png` and `validate_video`, deletes transient frame images immediately, concatenates silent H.264 segments without re-encoding (`-c copy`), and muxes 48 kHz AAC audio (`-c:a aac -b:a 192k -ar 48000 -ac 1 -movflags +faststart`).
4. **`video_export_validator.py`**: Reuses FFmpeg inspection (`inspect_mp4_comprehensive`), checks A/V sync (`<= 50 ms`), extracts representative & sequential moving frames to check non-blank variance and zero border blackout, flags human visual review requirements honestly, and registers `review_only` exports in SQLite (`video_exports` + `projects`) without altering existing exports or approving assets.
5. **`video_generation_pipeline.py`**: One generic staged pipeline + CLI (`python -m storytoon.automation.video_generation_pipeline generate ...`) recording persistent stage statuses (`pending`, `running`, `completed`, `blocked`, `failed`) across:
   `script_input` → `script_analysis` → `blueprint_validation` → `asset_resolution` → `capability_validation` → `approval_validation` → `audio_synthesis` → `master_timeline` → `scene_rendering` → `video_encoding` → `final_validation` → `export_registration`.

## Real vs. Mocked Audio & Strict Mode Gates

- **`cached_only` (Review Demo):** Uses strictly verified exact-matching real Google Gemini TTS WAV files (`Sulafat`, `Leda`, `Achird`, `Puck`) with zero live API calls (`review_only`).
- **`offline_fixture` (Technical Tests Only):** Saves separated `test_only` artifacts with explicit mocked audio attribution (`never production_ready`).
- **`authorized_live` / `production`:** Strictly enforces `api_authorized=True`, script approval, asset approval, non-mocked Gemini speech, and zero mandatory capability blockers. Never auto-approves scripts or assets.

## Remaining Human Review Items

- Human aesthetic & emotional timing review of rendered MP4 motion, transitions, and Telugu/English subtitle readability.
- Formal script & asset approval before enabling `production` exports (including `The Secret of the Whispering Forest`, still at `concept_draft`).

## Exact CLI Commands

```powershell
# Generate MP4 from cached real Gemini speech script
.venv\Scripts\python.exe -m storytoon.automation.video_generation_pipeline generate --input stories\automation_phase7_samples\cached_real_speech_demo.md --mode review --audio-mode cached_only --workers 2 --register-export --out-dir output\automation_phase8\cli_cached --out-mp4 output\automation_phase8\demos\generic_cached_speech_demo.mp4

# Dry-run generic validation without rendering
.venv\Scripts\python.exe -m storytoon.automation.video_generation_pipeline generate --input stories\automation_phase5_samples\the_echoing_bamboo_trail.md --mode review --audio-mode offline_fixture --dry-run --out-dir output\automation_phase8\dry_run

# Render selected scene preview with resume enabled
.venv\Scripts\python.exe -m storytoon.automation.video_generation_pipeline generate --input output\automation_phase7\cached_real_speech_demo\master_timeline.json --scenes scene_01 --max-frames 90 --out-dir output\automation_phase8\scene_preview
```
