# StoryToon Phase 10B — Frontend Studio Documentation

## Architecture

Located in `frontend/`, built with **React 18**, **TypeScript**, **Vite**, **Tailwind CSS**, **React Router**, **Lucide Icons**, and **TanStack Query**.

- `frontend/src/api/client.ts`: Strict typed REST client calling relative `/api/*` endpoints (proxied by Vite to `http://127.0.0.1:8000`), keeping all Gemini API keys strictly on the backend.
- `frontend/src/layouts/StudioLayout.tsx`: Responsive dark AI studio shell (`#0D0D17` background, `#171725` surface, `#202032` elevated panels, `#8B5CF6` primary violet, `#22D3EE` cyan accent) with collapsible desktop sidebar, mobile drawer, and live `/api/health` badge.
- `frontend/src/pages/`:
  1. `DashboardPage.tsx` (`/`): Live database counts (`GET /api/dashboard`, characters, backgrounds, voices, active jobs, recent exports).
  2. `CreateCartoonPage.tsx` (`/create`): Story title, large prose/script editor, `.txt`/`.md`/`.json` upload, English / Telugu / paired Bilingual workflow, target duration slider, DB theme picker, and `Analyze Story`.
  3. `StoryboardPage.tsx` (`/storyboard`): Deterministic scene-by-scene blueprint view with background image previews, dialogues, emotions/actions, missing-asset warnings, script revision & reanalysis, and explicit human script approval (`POST /api/stories/{story_id}/approve`).
  4. `CharactersPage.tsx` (`/characters`): Registered SQLite characters with live SVG rig/expression switcher, animation capabilities, and Gemini voice pairings.
  5. `BackgroundsPage.tsx` (`/backgrounds`): 1920x1080 environment gallery clearly distinguishing Programmatic SVG from Magnific AI imports, plus local Magnific upload (`POST /api/assets/magnific/upload`) & manifest registration (`POST /api/assets/magnific/import-manifest`).
  6. `VoiceStudioPage.tsx` (`/voices`): Google Gemini voice profiles (`sulafat`, `achird`, `leda`, `puck`) across English and Telugu with real sample audio playback (`GET /api/assets/voices/{id}/sample`) and human listening evaluation controls.
  7. `GenerationStudioPage.tsx` (`/generation`): Preflight validation, job creation with duplicate-submission guard, real SQLite stage progress & event logs, cooperative cancellation, and checkpoint resume.
  8. `VideosPage.tsx` (`/videos`): Export gallery with real FFmpeg thumbnails (`/api/videos/{id}/thumbnail`), Range-capable HTML5 `<video>` streaming (`/api/videos/{id}/stream`), MP4 downloads (`/api/videos/{id}/download`), and explicit `test_only` / `review_only` / `production_approved` badges.
  9. `AssetApprovalPage.tsx` (`/approvals`): Unified human review workbench backed by SQLite & `database/human_approval_ledger.json` with explicit human confirmation gates and review history.

## Startup Commands

Recommended full-stack launcher on Windows PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start_storytoon.ps1
```

Manual development startup:

```powershell
# Terminal 1 — FastAPI Backend
.venv\Scripts\python.exe -W error::RuntimeWarning -m storytoon.backend.server --host 127.0.0.1 --port 8000

# Terminal 2 — React Vite Frontend
cd frontend
npm run dev
```
