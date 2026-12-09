"""Translate StoryToon dialogue while preserving scene structure."""

import json
import os
import copy
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

PROJECT_ROOT = Path(__file__).resolve().parent.parent

SOURCE = PROJECT_ROOT / "output" / "resolved_scenes.json"

DESTINATION = (
    PROJECT_ROOT / "output" / "resolved_scenes_te.json"
)


def translate_story():

    load_dotenv(PROJECT_ROOT / ".env")

    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL")

    if not api_key or not model:
        raise ValueError("Gemini configuration missing")

    client = genai.Client(api_key=api_key)

    original = json.loads(
        SOURCE.read_text(encoding="utf-8")
    )

    translated = copy.deepcopy(original)

    dialogues = []

    for scene in original["scenes"]:

        for index, dialogue in enumerate(
            scene["dialogue"]
        ):

            dialogues.append({
                "id": f"{scene['scene_number']}_{index}",
                "speaker": dialogue["speaker_name"],
                "text": dialogue["line"],
            })

    if not dialogues:
        raise ValueError("No dialogue found")

    prompt = """
Translate the following cartoon dialogues into natural
conversational Telugu.

Rules:
1. Use Telugu script, not Roman Telugu.
2. Preserve the exact meaning of every dialogue.
3. Make the speech natural for cartoon characters.
4. Use simple, expressive, child-friendly Telugu.
5. Do not add or remove dialogue.
6. Preserve every dialogue ID exactly.
7. Keep character personalities consistent.
8. Return only the requested JSON structure.

Required output:
{
    "translations": [
        {
            "id": "1_0",
            "text": "Translated Telugu dialogue"
        }
    ]
}

Input dialogues:
""" + json.dumps(dialogues, ensure_ascii=False)

    print(
        f"[TRANSLATING] {len(dialogues)} dialogues",
        flush=True
    )

    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.2,
        ),
    )

    if not response.text:
        raise ValueError("Empty translation response")

    result = json.loads(response.text)

    items = result["translations"]

    translations = {
        item["id"]: item["text"]
        for item in items
    }

    expected_ids = {
        item["id"]
        for item in dialogues
    }

    if (
        len(items) != len(dialogues)
        or set(translations) != expected_ids
    ):
        raise ValueError(
            "Translation dialogue IDs do not match"
        )

    for scene in translated["scenes"]:

        for index, dialogue in enumerate(
            scene["dialogue"]
        ):

            key = f"{scene['scene_number']}_{index}"

            text = translations[key]

            if not isinstance(text, str):
                raise ValueError(
                    f"Invalid translation: {key}"
                )

            text = text.strip()

            if not text or not any(
                0x0C00 <= ord(char) <= 0x0C7F
                for char in text
            ):
                raise ValueError(
                    f"Telugu translation missing: {key}"
                )

            dialogue["line"] = text

            print(
                f"[OK] Scene {scene['scene_number']} "
                f"| {dialogue['speaker_name']}"
            )

    DESTINATION.write_text(
        json.dumps(
            translated,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 45)
    print("TELUGU TRANSLATION SUMMARY")
    print("=" * 45)

    print(f"Story: {original['title']}")
    print(f"Scenes: {len(translated['scenes'])}")
    print(f"Translated dialogues: {len(dialogues)}")

    print("[OK] Original English story preserved")
    print("[OK] Character identities preserved")
    print("[OK] Backgrounds and actions preserved")
    print(f"Output: {DESTINATION}")

    print("\n[SUCCESS] Telugu story generated")

    return translated


if __name__ == "__main__":

    translate_story()
