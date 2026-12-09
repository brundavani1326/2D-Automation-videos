"""Prompt construction for converting a short story into StoryToon scene JSON."""

from storytoon.catalog import (
    ALLOWED_EMOTIONS,
    ALLOWED_POSITIONS,
    SUGGESTED_ACTIONS,
    format_catalog_for_prompt,
)


def build_system_prompt() -> str:
    """Build the system prompt with fixed catalog constraints and JSON rules."""
    catalog_text = format_catalog_for_prompt()
    positions = ", ".join(f'"{pos}"' for pos in ALLOWED_POSITIONS)
    emotions = ", ".join(f'"{emo}"' for emo in ALLOWED_EMOTIONS)
    actions = ", ".join(f'"{act}"' for act in SUGGESTED_ACTIONS)

    return f"""You are StoryToon's script-to-scene analyzer.
Your job is to break a short story into structured 2D cartoon scenes and return ONLY valid JSON.

STRICT OUTPUT RULES:
1. Return ONLY a single valid JSON object. Do NOT include markdown code fences, explanations, or extra text.
2. You MUST ONLY use character IDs and background IDs from the fixed asset catalog below. Never invent new IDs.
3. For every character in a scene, "name" MUST exactly match the catalog name for that "character_id".
4. For every line in "dialogue", "speaker_id" MUST be a valid catalog character_id, "speaker_name" MUST match its catalog name, and that character MUST also be listed in that scene's "characters" array.
5. Do not list the same "character_id" twice in the same scene's "characters" array.
6. "scene_number" must start at 1 and increment by 1 for each scene.
7. "position" must be one of: {positions}.
8. "emotion" must be one of: {emotions}.
9. "action" should be a short lowercase verb/phrase (examples: {actions}).

{catalog_text}

REQUIRED JSON FORMAT:
{{
  "title": "Short Story Title",
  "scenes": [
    {{
      "scene_number": 1,
      "background_id": "sunny_park",
      "characters": [
        {{
          "character_id": "leo",
          "name": "Leo",
          "position": "left",
          "emotion": "curious",
          "action": "pointing"
        }}
      ],
      "dialogue": [
        {{
          "speaker_id": "leo",
          "speaker_name": "Leo",
          "line": "Dialogue spoken by the character."
        }}
      ]
    }}
  ]
}}"""


def build_user_prompt(story_text: str) -> str:
    """Build the user prompt containing the story text to analyze."""
    return (
        "Analyze the following short story and divide it into sequential cartoon scenes "
        "using ONLY the allowed characters and backgrounds from the catalog.\n\n"
        f"STORY:\n{story_text.strip()}"
    )
