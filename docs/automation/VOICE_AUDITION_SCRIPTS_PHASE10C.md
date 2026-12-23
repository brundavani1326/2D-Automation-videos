# Google AI Studio Voice Quality & Audition Guide (Phase 10C)

> **Exclusive Provider Policy:** StoryToon uses Google Gemini TTS (`sulafat`, `achird`, `leda`, `puck`) exclusively. Edge-TTS, browser speech synthesis, and offline fixtures are blocked from production videos. **Zero new live Gemini requests were executed during Phase 10C setup.**

## Audition Matrix Summary (English & Telugu)

| Character | Gemini Voice | Target Delivery | Verified Existing Samples | Missing Samples Requiring Authorized Run |
| :--- | :--- | :--- | :--- | :--- |
| **Narrator** | `sulafat` | Warm, soothing, expressive storyteller with natural pauses | EN: `neutral`, `excited`, `curious`, `happy`; TE: `neutral`, `excited`, `curious`, `happy` | EN & TE: `surprised`, `gentle_sadness`, `calm_conversation` |
| **Gajju** | `achird` | Calm, gentle, friendly, supportive young elephant | EN: `happy`, `excited`, `sad`, `neutral`; TE: `happy`, `excited`, `sad`, `neutral` | EN & TE: `curious`, `surprised`, `calm_conversation` |
| **Chikki** | `leda` | Cheerful, curious, articulate bright squirrel | EN: `happy`, `excited`, `angry`; TE: `happy`, `excited`, `angry` | EN & TE: `curious`, `surprised`, `gentle_sadness`, `calm_conversation` |
| **Koko** | `puck` | Playful, energetic, lovable young monkey | EN & TE: `happy`, `excited`, `sad`, `scared`, `selfish` (Koko story WAVs) | EN & TE: `curious`, `surprised`, `calm_conversation` |

## Expressive Style Instructions (`speech_metadata` / `emotional_speech.py`)

Audition prompts and exact EN/TE utterances for all **6 target emotions** (`happy`, `curious`, `surprised`, `gentle_sadness`, `excited`, `calm_conversation`) are stored in:
- [voice_audition_scripts_phase10c.json](file:///C:/Users/SAI%20TEJA/OneDrive/Documents/Desktop/2d-cartoon-website/assets/themes/panchatantra/metadata/voice_audition_scripts_phase10c.json)

### Authorized Listening Workflow
1. Audition existing verified English & Telugu samples right inside **Voice Studio** (`/voices` on `http://127.0.0.1:5173`).
2. When authorized to generate the missing emotion auditions (`curious`, `surprised`, `gentle_sadness`, `calm_conversation`), run only with an explicit per-job API attempt budget (`<= 30` clips for incremental gap-fill, or `48` for a full clean 4×2×6 matrix) and keep directions strictly out of spoken text via `sanitize_spoken_text()`.
