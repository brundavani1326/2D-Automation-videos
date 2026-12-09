"""Fixed asset catalog of allowed characters and backgrounds for Phase 1.

Only IDs defined here may be referenced in generated scene JSON.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class CharacterAsset:
    """Represents a fixed character asset available for cartoon scenes."""

    id: str
    name: str
    description: str


@dataclass(frozen=True)
class BackgroundAsset:
    """Represents a fixed background asset available for cartoon scenes."""

    id: str
    name: str
    description: str


CHARACTERS: dict[str, CharacterAsset] = {
    "leo": CharacterAsset(
        id="leo",
        name="Leo",
        description="A curious 10-year-old boy wearing a red hoodie and backpack.",
    ),
    "maya": CharacterAsset(
        id="maya",
        name="Maya",
        description="A clever 10-year-old girl wearing glasses and a blue jacket.",
    ),
    "pip": CharacterAsset(
        id="pip",
        name="Pip",
        description="A cheerful small orange fox wearing a green scarf.",
    ),
    "professor_oakley": CharacterAsset(
        id="professor_oakley",
        name="Professor Oakley",
        description="A friendly elderly inventor with white hair and a lab coat.",
    ),
}

BACKGROUNDS: dict[str, BackgroundAsset] = {
    "sunny_park": BackgroundAsset(
        id="sunny_park",
        name="Sunny Park",
        description="A bright green city park with walking paths, benches, and tall trees.",
    ),
    "school_classroom": BackgroundAsset(
        id="school_classroom",
        name="School Classroom",
        description="A cozy classroom with wooden desks, a chalkboard, and sunny windows.",
    ),
    "forest_clearing": BackgroundAsset(
        id="forest_clearing",
        name="Forest Clearing",
        description="A quiet clearing surrounded by tall pine trees, moss, and wildflowers.",
    ),
    "science_lab": BackgroundAsset(
        id="science_lab",
        name="Science Lab",
        description="A colorful workshop filled with glowing flasks, gears, and blueprints.",
    ),
    "cozy_living_room": BackgroundAsset(
        id="cozy_living_room",
        name="Cozy Living Room",
        description="A warm living room with a sofa, bookshelf, and soft lamp light.",
    ),
}

ALLOWED_POSITIONS: tuple[str, ...] = ("left", "center", "right")
ALLOWED_EMOTIONS: tuple[str, ...] = (
    "neutral",
    "happy",
    "sad",
    "angry",
    "surprised",
    "curious",
    "scared",
    "excited",
)
SUGGESTED_ACTIONS: tuple[str, ...] = (
    "standing",
    "walking",
    "waving",
    "pointing",
    "talking",
    "sitting",
    "thinking",
    "jumping",
)


def format_catalog_for_prompt() -> str:
    """Return a readable catalog summary to embed in the AI system prompt."""
    lines: list[str] = ["ALLOWED CHARACTERS (use exact 'id' and 'name'):"]
    for char in CHARACTERS.values():
        lines.append(f'- id: "{char.id}" | name: "{char.name}" | {char.description}')

    lines.append("")
    lines.append("ALLOWED BACKGROUNDS (use exact 'id'):")
    for bg in BACKGROUNDS.values():
        lines.append(f'- id: "{bg.id}" | name: "{bg.name}" | {bg.description}')

    return "\n".join(lines)
