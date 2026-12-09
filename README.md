# StoryToon — Phase 1: Script-to-JSON Scene Generator

StoryToon is an AI-powered script-to-cartoon generator. **Phase 1** implements the backend prototype that accepts a short story as plain text, sends it to the **Google Gemini API** (free tier via the official `google-genai` SDK with structured JSON output), and returns strictly validated scene JSON constrained to a fixed asset catalog.

## Phase 1 Scope

**Included in Phase 1:**
- Modular Python backend (`storytoon/` package)
- Fixed asset catalog of characters and backgrounds (`storytoon/catalog.py`)
- Google Gemini API integration with `.env` credential management (`storytoon/gemini_client.py`, `storytoon/config.py`)
- JSON Schema + asset catalog validation and clear error handling (`storytoon/schema.py`, `storytoon/exceptions.py`)
- Standalone Gemini API connection test (`test_gemini_connection.py`)
- Command-line interface (`main.py`), sample story & expected output (`examples/`), and automated unit tests (`tests/test_phase1.py`)

**Not included yet (planned for later phases):**
- Frontend UI
- Text-to-speech (TTS)
- Video rendering or animation
- User authentication or database

---

## Project Structure

```text
2d-cartoon-website/
├── .env.example                 # Template for GEMINI_API_KEY and GEMINI_MODEL
├── .gitignore                   # Ignores .env, .venv, caches, and output/
├── README.md
├── requirements.txt
├── main.py                      # CLI entry point
├── test_gemini_connection.py    # Standalone Gemini API connectivity check
├── storytoon/
│   ├── __init__.py
│   ├── catalog.py               # Fixed characters & backgrounds catalog
│   ├── config.py                # Loads .env credentials & model safely
│   ├── exceptions.py            # Clear custom error classes
│   ├── gemini_client.py         # Google GenAI SDK wrapper & JSON extraction
│   ├── generator.py             # Core story -> validated scene JSON pipeline
│   ├── prompt_builder.py        # System & user prompts enforcing catalog IDs
│   └── schema.py                # JSON Schema + Gemini schema + catalog validation
├── examples/
│   ├── sample_story.txt         # Sample short story
│   └── expected_output.json     # Example validated JSON output
└── tests/
    ├── __init__.py
    └── test_phase1.py           # Offline unit and CLI verification tests
```

---

## Windows PowerShell Setup

1. **Open PowerShell in the project root:**
   ```powershell
   cd "C:\Users\SAI TEJA\OneDrive\Documents\Desktop\2d-cartoon-website"
   ```

2. **Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   > If PowerShell blocks script activation, run:
   > `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`

3. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

4. **Configure your `.env` file:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Open `.env` and set your Google AI Studio key and free-tier model:
   ```env
   GEMINI_API_KEY=your_actual_gemini_api_key
   GEMINI_MODEL=gemini-3.5-flash-lite
   ```
   Never commit `.env` to Git or print your key in terminal output.

---

## Testing & Running Phase 1 (PowerShell)

### 1. Run the offline unit test suite (no API calls)
```powershell
python -m unittest discover -s tests -v
```

### 2. Run the standalone Gemini API connection test
```powershell
python test_gemini_connection.py
```

### 3. View the fixed asset catalog
```powershell
python main.py --show-catalog
```

### 4. Generate scenes from the sample story (live Gemini API)
```powershell
python main.py --file examples\sample_story.txt
```

To also save the generated JSON to a file:
```powershell
python main.py --file examples\sample_story.txt --output output\scenes.json
```

### 5. Pass a story directly on the command line
```powershell
python main.py --story "Leo and Maya met Pip in Sunny Park. Leo smiled and asked, 'Ready for an adventure?'"
```

### 6. Validate an existing JSON output file
```powershell
python main.py --validate-json examples\expected_output.json
```

### What Successful Output Looks Like

- **Unit tests:** `Ran 15 tests ... OK`.
- **Connection test (`test_gemini_connection.py`):**
  ```text
  SUCCESS: Connected to Google Gemini model 'gemini-3.5-flash-lite'. Structured JSON response: {"status": "ok"}
  ```
- **JSON validation (`--validate-json`):**
  ```text
  VALID: 'examples\expected_output.json' passed schema and catalog validation (3 scenes).
  ```
- **Live generation (`--file examples\sample_story.txt`):** Prints valid JSON containing `"title"` and `"scenes"`, where every scene has `scene_number`, `background_id`, `characters` (`character_id`, `name`, `position`, `emotion`, `action`), and `dialogue` (`speaker_id`, `speaker_name`, `line`) using only IDs from `storytoon/catalog.py`.
