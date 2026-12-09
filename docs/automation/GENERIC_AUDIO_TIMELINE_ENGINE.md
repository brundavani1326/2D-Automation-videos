# Generic Audio & 30 FPS Master Timeline Engine (Phase 7)

## Architecture Overview

Phase 7 transforms any resolved Phase 6 scene plan (`RESOLVED_SCENE_PLAN_SCHEMA`)—or raw script/blueprint routed automatically through Phases 5 and 6—into a synchronized, render-ready `30 FPS` master timeline without story-specific Python code.

### Core Modules (`storytoon/automation/`)

1. **`emotional_speech.py`**: Normalizes EN/TE dialogue text cleanly and builds child-friendly Panchatantra emotional delivery style directions per registered speaker (`narrator`, `gajju_elephant`, `chikki_squirrel`, `koko_monkey`), plus explicit safety checks disallowing non-Gemini providers.
2. **`speech_cache.py`**: Validates WAV headers, sample rates, PCM channels, duration (`> 0.15 s`), RMS loudness (`>= 0.002`), MP3 checks (if referenced), and SHA-256 checksums. Scans both the automation cache (`output/automation_cache/audio/`) and existing verified Gemini audio archives (`output/koko_story/audio/{en,te}`) for exact spoken-text + voice + language cache matches.
3. **`audio_synthesis.py`**: Synthesizes dialogue exclusively through Google Gemini TTS (`gemini-3.8-flash-tts`, fallback `gemini-2.5-flash-preview-tts` / `gemini-2.5-pro-preview-tts`; **zero Edge-TTS fallback**). Enforces explicit `api_authorized=True` before live calls, deduplicates identical requests, handles bounded `429`/`503` retries with exponential backoff, and separates synthesis modes strictly:
   - `offline_fixture`: deterministic synthetic tone/silence-gated test fixtures (`contains_mocked_audio=True`, `ready_for_production=False`).
   - `cached_only`: reuses verified exact-match cached Gemini audio only; reports explicit `cache_misses` instead of fabricating audio or spending API quota.
   - `authorized_live` / `production`: requires explicit authorization and verified non-mocked plans.
4. **`dialogue_timing.py`**: Computes `start_s`, `end_s`, `start_frame`, `end_frame`, walk-in windows, and scene boundaries from **actual decoded WAV durations** (`measure_audio_duration_ffmpeg`), enforcing the hard `300.0 s` (`9,000 frames`) maximum story duration without truncating dialogue.
5. **`automatic_lip_sync.py`**: Reuses `storytoon.lip_sync.analyze_audio` to map RMS energy envelopes into viseme mouth shapes (`closed`, `narrow`, `wide`, `rounded`, `open`). Forces closed mouths on `narrator` turns and non-speaking listeners, and snaps mouths closed cleanly at dialogue boundaries.
6. **`subtitle_engine.py`**: Emits UTF-8 `.srt` and `.vtt` subtitles directly from dialogue timing with verbatim spoken text (`Noto Sans Telugu` / `Segoe UI`).
7. **`story_audio_mixer.py`**: Mixes dialogue clips cleanly into a `48 kHz` 16-bit mono PCM `mixed_audio.wav`, paired with context-matched background music/ambience layers, smooth dialogue ducking, and peak limiting (`<= 0.99`).
8. **`master_timeline_schema.py` & `audio_validation.py`**: Draft-2020-12 JSON schema and integrity validator verifying `30 FPS` continuity, zero overlapping dialogue, zero walk/talk jitter conflicts, facing target alignment, WAV integrity, `48 kHz` mix validation, and strict blocking of mocked/unapproved timelines in production mode.
9. **`master_timeline_builder.py`**: End-to-end orchestrator integrating Phase 3 locomotion/conversation state machines, Phase 4 camera/ground/obstacle/environment engines, and CLI (`python -m storytoon.automation.master_timeline_builder build ...`).

## RMS Lip-Sync Approximation Note

Frame-level lip-sync currently estimates mouth openness and coarse visemes (`closed`, `narrow`, `wide`, `rounded`, `open`) from **short-window audio RMS amplitude (`storytoon.lip_sync.analyze_audio`)**, not phoneme-forced alignment. While frame boundaries, speaker gating, and turn-end mouth closure are strictly deterministic and auditable, sustained vowels vs bilabial stops (`p`/`b`/`m`) cannot yet be distinguished purely from RMS energy without future phoneme-level timing metadata.
