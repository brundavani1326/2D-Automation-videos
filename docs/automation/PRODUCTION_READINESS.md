# StoryToon Production Readiness & Human Approval Guide (Phase 9A)

## Current Readiness Summary

The generic 12-stage script-to-video pipeline (Phases 1–8) is functionally complete and tested for technical `review_only` previews using registered assets and verified cached Google Gemini voices. **Full production releases remain strictly blocked until human approvals are explicitly recorded and live Gemini TTS verification runs with explicit authorization.**

### Implemented Phase 9A Modules (`storytoon/automation/`)

1. **`automation_backup.py`**:
   - Creates verified timestamped backups (`backups/phase9a_checkpoint_<timestamp>`) preserving source code, characters, backgrounds, voice profiles, SQLite DB, scripts, tests, docs, audit reports, and all completed/demo MP4 videos while excluding `.venv`, `.env` secrets, and temporary render frames.
   - Audits all 12 generic stages and measures Phase 8 CPU `libx264` capture performance (`193.1s` for `1,036` frames = `5.37 FPS` across 2 workers; `7.675s` on checkpointed resume).
2. **`human_approval_workflow.py`**:
   - Tracks explicit human reviewer decisions (`approved`, `rejected`, `revision_required`, `pending_review`) alongside `version` and `checksum_sha256` in `database/human_approval_ledger.json`, mirrored safely into SQLite (`database/storytoon.db`).
   - Invalidates approvals automatically whenever an asset's file checksum/version or an approved script's normalized checksum changes.
   - Exposes `serve` (`127.0.0.1:8765`) for live UI submissions in `production_readiness_studio.html` plus explicit CLI `review-asset` and `review-script` (`--confirm-human-review`). Zero automatic approvals are ever performed.
3. **`production_preflight.py`**:
   - `inspect_gemini_api_readiness()` audits `google-genai` (`3.6.1`), `gemini-3.5-flash-lite` text analysis, `gemini-3.8-flash-tts` / `gemini-2.5-flash-preview-tts` voice support, 8 active registered Google Gemini voice profiles (`Sulafat`, `Achird`, `Leda`, `Puck` across `en`/`te`), bounded 429/503 retries, Edge-TTS exclusion, and key configuration without printing credentials.
   - `run_production_preflight()` checks all 15 mandatory & optional gates (script approval + checksum, character/expression/animation/background/voice approvals, asset files & checksums, duration `<= 300s`, cache coverage vs `api_authorized`, free disk `>= 1.5 GB`, FFmpeg, Chromium, `1920x1080` `30 FPS`).

## Prepared Live Gemini Verification Plan (Not Yet Executed)

To verify live Gemini connectivity once explicitly authorized (estimated **5 total API requests**: 1 minimal text-analysis ping + 2 English TTS samples + 2 Telugu TTS samples; zero Edge-TTS fallback, zero billing changes):

```powershell
# Inspect dry plan & API readiness without making any live API requests
.venv\Scripts\python.exe -m storytoon.automation.production_preflight live-verify-dry-plan --confirm-plan-only
```

## Exact Human Review & Studio Commands

```powershell
# Run Phase 9A checkpoint backup, pipeline audit, inventory & studio generation
.venv\Scripts\python.exe -m storytoon.automation.phase9a_studio_and_reports

# Serve interactive Production Readiness Review Studio with live local approval saving
.venv\Scripts\python.exe -m storytoon.automation.human_approval_workflow serve --port 8765

# Explicit CLI approval example (requires --confirm-human-review)
.venv\Scripts\python.exe -m storytoon.automation.human_approval_workflow review-asset --asset-type character --asset-id gajju_elephant --status approved --reviewer "Creative Director" --comments "Natural 4-leg walk verified" --confirm-human-review

# Run Production Preflight Check on a script before generation
.venv\Scripts\python.exe -m storytoon.automation.production_preflight check --input stories\automation_phase5_samples\the_echoing_bamboo_trail.md
```
