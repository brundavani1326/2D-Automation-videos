"""Command-line tests for StoryToon Phase 1 (Script-to-JSON scene generation)."""

from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import main as cli_main
from storytoon.config import DEFAULT_GEMINI_MODEL, Settings, load_settings
from storytoon.exceptions import (
    ConfigurationError,
    GeminiAPIError,
    InputValidationError,
    InvalidModelOutputError,
    SchemaValidationError,
)
from storytoon.gemini_client import GeminiScriptClient, extract_json_payload
from storytoon.generator import generate_scenes_from_story
from storytoon.schema import get_gemini_response_schema, validate_scene_script
import test_gemini_connection

SAMPLE_STORY_PATH = PROJECT_ROOT / "examples" / "sample_story.txt"
EXPECTED_OUTPUT_PATH = PROJECT_ROOT / "examples" / "expected_output.json"


class _FakeAnalyzer:
    """Stub analyzer that returns a canned dictionary without calling Gemini."""

    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.captured_system_prompt = ""
        self.captured_user_prompt = ""

    def analyze_story(self, system_prompt: str, user_prompt: str) -> dict:
        self.captured_system_prompt = system_prompt
        self.captured_user_prompt = user_prompt
        return deepcopy(self.payload)


class _FakeGeminiModels:
    """Fake google-genai client.models namespace for unit tests."""

    def __init__(self, response_text: str | None = None, error: Exception | None = None) -> None:
        self.response_text = response_text
        self.error = error
        self.last_call: dict = {}

    def generate_content(self, **kwargs) -> object:
        self.last_call = kwargs
        if self.error is not None:
            raise self.error
        return type("FakeResponse", (), {"text": self.response_text})()


class _FakeGeminiSDKClient:
    """Fake google.genai.Client wrapper."""

    def __init__(self, response_text: str | None = None, error: Exception | None = None) -> None:
        self.models = _FakeGeminiModels(response_text=response_text, error=error)


class TestStoryToonPhase1(unittest.TestCase):
    """Verify schema validation, catalog enforcement, Gemini integration, and CLI."""

    def setUp(self) -> None:
        self.valid_payload = json.loads(EXPECTED_OUTPUT_PATH.read_text(encoding="utf-8"))

    def test_expected_example_output_is_valid(self) -> None:
        validated = validate_scene_script(self.valid_payload)
        self.assertEqual(validated["title"], "The Lost Compass Mystery")
        self.assertEqual(len(validated["scenes"]), 3)

    def test_gemini_response_schema_strips_unsupported_keywords(self) -> None:
        gemini_schema = get_gemini_response_schema()
        self.assertNotIn("$schema", gemini_schema)
        self.assertNotIn("minLength", gemini_schema["properties"]["title"])
        self.assertIn("enum", gemini_schema["properties"]["scenes"]["items"]["properties"]["background_id"])

    def test_rejects_unknown_background_id(self) -> None:
        bad = deepcopy(self.valid_payload)
        bad["scenes"][0]["background_id"] = "outer_space"
        with self.assertRaises(SchemaValidationError):
            validate_scene_script(bad)

    def test_rejects_unknown_character_id(self) -> None:
        bad = deepcopy(self.valid_payload)
        bad["scenes"][0]["characters"][0]["character_id"] = "captain_zog"
        with self.assertRaises(SchemaValidationError):
            validate_scene_script(bad)

    def test_rejects_mismatched_character_name(self) -> None:
        bad = deepcopy(self.valid_payload)
        bad["scenes"][0]["characters"][0]["name"] = "Wrong Name"
        with self.assertRaises(SchemaValidationError):
            validate_scene_script(bad)

    def test_rejects_speaker_not_in_scene_characters(self) -> None:
        bad = deepcopy(self.valid_payload)
        bad["scenes"][0]["dialogue"].append(
            {
                "speaker_id": "professor_oakley",
                "speaker_name": "Professor Oakley",
                "line": "I am not in this scene yet!",
            }
        )
        with self.assertRaises(SchemaValidationError):
            validate_scene_script(bad)

    def test_rejects_non_sequential_scene_numbers(self) -> None:
        bad = deepcopy(self.valid_payload)
        bad["scenes"][1]["scene_number"] = 5
        with self.assertRaises(SchemaValidationError):
            validate_scene_script(bad)

    def test_extract_json_payload_handles_code_fences_and_errors(self) -> None:
        fenced = '```json\n{"title": "Test", "scenes": []}\n```'
        parsed = extract_json_payload(fenced)
        self.assertEqual(parsed["title"], "Test")

        with self.assertRaises(InvalidModelOutputError):
            extract_json_payload("This is not JSON at all.")

    def test_gemini_script_client_structured_output_and_secret_redaction(self) -> None:
        settings = Settings(gemini_api_key="AIzaFakeSecretKey12345", gemini_model="gemini-3.5-flash-lite")
        fake_sdk_client = _FakeGeminiSDKClient(response_text=json.dumps(self.valid_payload))
        client = GeminiScriptClient(settings=settings, client=fake_sdk_client)

        parsed = client.analyze_story(system_prompt="SYS", user_prompt="USER")
        self.assertEqual(parsed["title"], "The Lost Compass Mystery")
        self.assertEqual(fake_sdk_client.models.last_call["model"], "gemini-3.5-flash-lite")
        self.assertEqual(fake_sdk_client.models.last_call["contents"], "USER")

        failing_sdk = _FakeGeminiSDKClient(
            error=RuntimeError("Upstream failure for key AIzaFakeSecretKey12345")
        )
        failing_client = GeminiScriptClient(settings=settings, client=failing_sdk)
        with self.assertRaises(GeminiAPIError) as ctx:
            failing_client.analyze_story(system_prompt="SYS", user_prompt="USER")
        self.assertNotIn("AIzaFakeSecretKey12345", str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))

    def test_generate_scenes_from_story_with_fake_analyzer(self) -> None:
        story_text = SAMPLE_STORY_PATH.read_text(encoding="utf-8")
        fake_analyzer = _FakeAnalyzer(self.valid_payload)

        result = generate_scenes_from_story(story_text, analyzer=fake_analyzer)

        self.assertEqual(result["title"], "The Lost Compass Mystery")
        self.assertIn("ALLOWED CHARACTERS", fake_analyzer.captured_system_prompt)
        self.assertIn("sunny_park", fake_analyzer.captured_system_prompt)
        self.assertIn("Sunny Park", fake_analyzer.captured_user_prompt)

    def test_rejects_empty_or_short_story(self) -> None:
        with self.assertRaises(InputValidationError):
            generate_scenes_from_story("   too short   ", analyzer=_FakeAnalyzer(self.valid_payload))

    def test_missing_api_key_and_model_override_in_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            env_path = Path(tmp_dir) / ".env"
            env_path.write_text("GEMINI_API_KEY=your_gemini_api_key_here\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(ConfigurationError):
                    load_settings(env_file=str(env_path))

            env_path.write_text(
                "GEMINI_API_KEY=test-key-value\nGEMINI_MODEL=gemini-3.5-flash-lite\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                loaded = load_settings(env_file=str(env_path))
                self.assertEqual(loaded.gemini_model, "gemini-3.5-flash-lite")

            env_path.write_text("GEMINI_API_KEY=test-key-value\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                loaded_default = load_settings(env_file=str(env_path))
                self.assertEqual(loaded_default.gemini_model, DEFAULT_GEMINI_MODEL)

    def test_standalone_connection_check_with_fake_client(self) -> None:
        settings = Settings(gemini_api_key="AIzaFakeSecretKey12345", gemini_model="gemini-3.5-flash-lite")
        fake_sdk = _FakeGeminiSDKClient(response_text='{"status": "ok"}')
        result = test_gemini_connection.check_gemini_connection(settings=settings, client=fake_sdk)
        self.assertEqual(result["model"], "gemini-3.5-flash-lite")
        self.assertEqual(result["response"], {"status": "ok"})

    def test_cli_validate_json_and_show_catalog(self) -> None:
        stdout_buffer = StringIO()
        with patch("sys.stdout", stdout_buffer):
            exit_code = cli_main.main(["--validate-json", str(EXPECTED_OUTPUT_PATH)])
        self.assertEqual(exit_code, 0)
        self.assertIn("VALID:", stdout_buffer.getvalue())

        catalog_buffer = StringIO()
        with patch("sys.stdout", catalog_buffer):
            catalog_code = cli_main.main(["--show-catalog"])
        self.assertEqual(catalog_code, 0)
        catalog_data = json.loads(catalog_buffer.getvalue())
        self.assertIn("leo", [c["id"] for c in catalog_data["characters"]])
        self.assertIn("sunny_park", [b["id"] for b in catalog_data["backgrounds"]])

    def test_cli_file_execution_with_mocked_generator(self) -> None:
        stdout_buffer = StringIO()
        with patch("main.generate_scenes_from_story", return_value=self.valid_payload):
            with patch("sys.stdout", stdout_buffer):
                exit_code = cli_main.main(["--file", str(SAMPLE_STORY_PATH)])
        self.assertEqual(exit_code, 0)
        cli_output = json.loads(stdout_buffer.getvalue())
        self.assertEqual(len(cli_output["scenes"]), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
