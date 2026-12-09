"""Original Panchatantra-inspired bilingual story builder & repository registration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH
from storytoon.story_repository import (
    StoryRepository,
    compute_script_checksum,
    normalize_title,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
STORY_DIR = ROOT_DIR / "stories" / "panchatantra" / "the_elephant_who_forgot_his_strength"
THEME_ID = "panchatantra_enchanted_forest_v1"
STORY_ID = "panchatantra_001_elephant_strength"


def build_elephant_strength_story_bundle() -> dict[str, Any]:
    """Return structured EN and TE story definitions for our first Panchatantra tale."""
    title_en = "The Elephant Who Forgot His Strength"
    title_te = "తన బలాన్ని మరచిన ఏనుగు"
    moral_en = "True strength comes from kindness, intelligence and helping others."
    moral_te = "నిజమైన బలం దయ, తెలివి మరియు ఇతరులకు సహాయం చేయడంలోనే ఉంటుంది."

    scenes: list[dict[str, Any]] = [
        {
            "scene_id": "scene_01",
            "scene_number": 1,
            "scene_title_en": "Morning Boast in the Forest Clearing",
            "scene_title_te": "అడవిలో ఉదయపు గొప్పలు",
            "narrative_purpose": "Opening hook inside first 15 seconds introducing Gajju's pride in raw muscle and Chikki's playful curiosity.",
            "location": "enchanted_forest_clearing",
            "background_id": "enchanted_forest_clearing",
            "lighting_preset": "morning",
            "camera": {"shot": "wide_establishing", "zoom": 1.0, "pan": "slow_right"},
            "transition_in": "fade_in",
            "characters": [
                {"character_id": "gajju_elephant", "slot": "left", "entry_action": "walk_in_proud", "exit_action": "stay"},
                {"character_id": "chikki_squirrel", "slot": "right", "entry_action": "hop_in", "exit_action": "stay"},
            ],
            "props": [
                {"prop_id": "forest_stone", "state": "normal", "placement": "mid_left", "interaction": "push"},
                {"prop_id": "wooden_basket", "state": "filled", "placement": "near_chikki", "interaction": "place"},
                {"prop_id": "mango_fruit", "state": "normal", "placement": "near_chikki", "interaction": "reveal"},
            ],
            "environmental_effects": ["dust_particles", "butterfly"],
            "music_mood": "happy",
            "ambience": "peaceful_forest",
            "sfx": ["elephant_footsteps", "soft_object_drop"],
            "lines": [
                {
                    "line_id": "s01_l01",
                    "speaker_id": "narrator",
                    "emotion": "curious",
                    "intensity": 0.75,
                    "action": "narrate_opening",
                    "listenerReaction": "head_nodding",
                    "pause_after_s": 0.7,
                    "en": "Golden morning light wakes the banyan forest, where young Gajju thinks big muscles solve every single puzzle.",
                    "te": "ఉదయపు బంగారు ఎండలో మర్రి అడవి మెరిసిపోతోంది. తన బలమే అన్ని సమస్యలకూ పరిష్కారమని చిన్న ఏనుగు గజ్జూ నమ్మేవాడు.",
                },
                {
                    "line_id": "s01_l02",
                    "speaker_id": "gajju_elephant",
                    "emotion": "happy",
                    "intensity": 0.85,
                    "action": "trunk_movement",
                    "listener_reaction": "head_nodding",
                    "pause_after_s": 0.6,
                    "en": "Watch closely, Chikki! One gentle nudge with my trunk rolls heavy boulders like little pebbles!",
                    "te": "చూడు చిక్కీ! నా తొండంతో ఒక్క తోపు తోస్తే, ఈ పెద్ద బండరాయి కూడా చిన్న గులకరాయిలా దొర్లుతుంది!",
                },
                {
                    "line_id": "s01_l03",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "curious",
                    "intensity": 0.8,
                    "action": "paw_gestures",
                    "listener_reaction": "idle",
                    "pause_after_s": 0.6,
                    "en": "Whoa, Gajju, you really are mighty! Still, do big muscles help with tiny delicate treasures too?",
                    "te": "అబ్బా గజ్జూ, నీకు నిజంగా చాలా బలం ఉంది! కానీ చిన్న, సున్నితమైన పనులకూ అంత బలం సరిపోతుందా?",
                },
            ],
        },
        {
            "scene_id": "scene_02",
            "scene_number": 2,
            "scene_title_en": "Chikki's Sparkling Golden Seed",
            "scene_title_te": "చిక్కీకి దొరికిన బంగారు విత్తనం",
            "narrative_purpose": "Introduce Chikki's flower garden and the magical golden seed goal that drives teamwork.",
            "location": "chikki_flower_garden",
            "background_id": "chikki_flower_garden",
            "lighting_preset": "morning",
            "camera": {"shot": "medium_two_shot", "zoom": 1.08, "pan": "center"},
            "transition_in": "crossfade",
            "characters": [
                {"character_id": "gajju_elephant", "slot": "left", "entry_action": "walk_in", "exit_action": "stay"},
                {"character_id": "chikki_squirrel", "slot": "right", "entry_action": "scamper_in", "exit_action": "stay"},
            ],
            "props": [
                {"prop_id": "colorful_flower_plant", "state": "healthy", "placement": "garden_right", "interaction": "place"},
                {"prop_id": "golden_seed", "state": "glowing", "placement": "chikki_paw", "interaction": "reveal"},
                {"prop_id": "soil_pile", "state": "normal", "placement": "garden_center", "interaction": "plant"},
            ],
            "environmental_effects": ["magical_sparkles", "flower_petals"],
            "music_mood": "curious",
            "ambience": "forest_garden_ambience",
            "sfx": ["magical_discovery_chime", "squirrel_footsteps"],
            "lines": [
                {
                    "line_id": "s02_l01",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "excited",
                    "intensity": 0.9,
                    "action": "happy_reaction",
                    "listener_reaction": "head_nodding",
                    "pause_after_s": 0.6,
                    "en": "Come see my garden! Look at this glowing golden seed waiting for soft soil and cool water!",
                    "te": "నా పూల తోట చూడటానికి రా గజ్జూ! మెత్తటి మట్టి, చల్లని నీరు కోసం ఎదురుచూస్తున్న ఈ బంగారు విత్తనాన్ని చూడు!",
                },
                {
                    "line_id": "s02_l02",
                    "speaker_id": "gajju_elephant",
                    "emotion": "happy",
                    "intensity": 0.8,
                    "action": "trunk_movement",
                    "listener_reaction": "happy_reaction",
                    "pause_after_s": 0.6,
                    "en": "Leave the hard work to me! I will march to the trail, fetch water fast, and make it sprout!",
                    "te": "కష్టమైన పనంతా నాకు వదిలేయ్! నేను త్వరగా వెళ్లి నీళ్లు తెస్తాను, ఇది ఇప్పుడే మొలకెత్తేలా చేస్తాను!",
                },
            ],
        },
        {
            "scene_id": "scene_03",
            "scene_number": 3,
            "scene_title_en": "A Fallen Branch Blocks the Way",
            "scene_title_te": "దారికి అడ్డుపడిన పెద్ద కొమ్మ",
            "narrative_purpose": "Show physical strength succeeding easily on a sturdy obstacle while foreshadowing careless speed.",
            "location": "forest_pathway",
            "background_id": "forest_pathway",
            "lighting_preset": "day",
            "camera": {"shot": "wide_action", "zoom": 1.0, "pan": "left_to_right"},
            "transition_in": "crossfade",
            "characters": [
                {"character_id": "gajju_elephant", "slot": "left", "entry_action": "walk_in", "exit_action": "walk_out_right"},
                {"character_id": "chikki_squirrel", "slot": "right", "entry_action": "hop_in", "exit_action": "scamper_out"},
            ],
            "props": [
                {"prop_id": "fallen_branch", "state": "normal", "placement": "center_path", "interaction": "push"},
                {"prop_id": "large_green_leaf", "state": "normal", "placement": "foreground_right", "interaction": "place"},
                {"prop_id": "forest_stone", "state": "normal", "placement": "mid_left", "interaction": "place"},
            ],
            "environmental_effects": ["falling_leaves", "dust_particles"],
            "music_mood": "curious",
            "ambience": "gentle_wind_leaves",
            "sfx": ["branch_movement", "leaf_rustling"],
            "lines": [
                {
                    "line_id": "s03_l01",
                    "speaker_id": "narrator",
                    "emotion": "surprised",
                    "intensity": 0.75,
                    "action": "narrate_transition",
                    "listener_reaction": "idle",
                    "pause_after_s": 0.6,
                    "en": "Halfway down the forest pathway, a crooked fallen branch stretched right across their road.",
                    "te": "అడవి దారి మధ్యలో ఒక పెద్ద విరిగిన చెట్టు కొమ్మ అడ్డంగా పడిపోయింది.",
                },
                {
                    "line_id": "s03_l02",
                    "speaker_id": "gajju_elephant",
                    "emotion": "excited",
                    "intensity": 0.85,
                    "action": "trunk_movement",
                    "listener_reaction": "head_nodding",
                    "pause_after_s": 0.55,
                    "en": "Stand back, little friend! Heave-ho, away goes this thorny log in a flash!",
                    "te": "పక్కకు తప్పుకో చిన్న నేస్తం! ఒక్క ఊపుతో ఈ బరువైన కొమ్మను పక్కకు తీసేస్తాను!",
                },
                {
                    "line_id": "s03_l03",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "scared",
                    "intensity": 0.7,
                    "action": "paw_gestures",
                    "listener_reaction": "idle",
                    "pause_after_s": 0.6,
                    "en": "Careful, Gajju! Leaves went flying everywhere! Slow steps keep the forest safe.",
                    "te": "జాగ్రత్త గజ్జూ! ఆకులన్నీ ఎగిరిపడ్డాయి! మెల్లగా అడుగు వేస్తేనే అడవి క్షేమంగా ఉంటుంది.",
                },
            ],
        },
        {
            "scene_id": "scene_04",
            "scene_number": 4,
            "scene_title_en": "Oops! Trouble in Chikki's Garden",
            "scene_title_te": "అయ్యో! పూల తోటలో జరిగిన పొరపాటు",
            "narrative_purpose": "Deliver the central child-friendly conflict: Gajju's careless strength damages Chikki's flowers.",
            "location": "chikki_flower_garden",
            "background_id": "chikki_flower_garden",
            "lighting_preset": "day",
            "camera": {"shot": "medium_dramatic", "zoom": 1.12, "pan": "center"},
            "transition_in": "crossfade",
            "characters": [
                {"character_id": "gajju_elephant", "slot": "left", "entry_action": "rush_in", "exit_action": "stay"},
                {"character_id": "chikki_squirrel", "slot": "right", "entry_action": "jump_in", "exit_action": "stay"},
            ],
            "props": [
                {"prop_id": "colorful_flower_plant", "state": "damaged", "placement": "garden_right", "interaction": "damage"},
                {"prop_id": "watering_pot", "state": "tilted", "placement": "garden_center", "interaction": "drop"},
                {"prop_id": "forest_stone", "state": "normal", "placement": "garden_right", "interaction": "push"},
                {"prop_id": "golden_seed", "state": "planted", "placement": "garden_center", "interaction": "plant"},
            ],
            "environmental_effects": ["dust_particles"],
            "music_mood": "suspense",
            "ambience": "forest_garden_ambience",
            "sfx": ["elephant_footsteps", "soft_object_drop"],
            "lines": [
                {
                    "line_id": "s04_l01",
                    "speaker_id": "narrator",
                    "emotion": "surprised",
                    "intensity": 0.85,
                    "action": "narrate_conflict",
                    "listener_reaction": "idle",
                    "pause_after_s": 0.65,
                    "en": "Hurrying back with full speed, Gajju tripped near the garden rim and nudged a heavy stone onto Chikki's blossoms.",
                    "te": "వేగంగా తిరిగి వస్తూ, గజ్జూ కాలు జారి తోటలోని బండరాయిని తోశాడు. అది చిక్కీ పూల మొక్కల మీద పడింది.",
                },
                {
                    "line_id": "s04_l02",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "angry",
                    "intensity": 0.78,
                    "action": "paw_gestures",
                    "listener_reaction": "sad_droop",
                    "pause_after_s": 0.65,
                    "en": "Oh no, Gajju! You hurried without looking, and now the heavy stone bent my blooming flowers!",
                    "te": "అయ్యో గజ్జూ! చూడకుండా తొందరపడ్డావు. ఇప్పుడు ఆ పెద్ద రాయి నా అందమైన పూలన్నీ వంచేసింది!",
                },
            ],
        },
        {
            "scene_id": "scene_05",
            "scene_number": 5,
            "scene_title_en": "Where Strength Alone Cannot Help",
            "scene_title_te": "బలం మాత్రమే సరిపోని వేళ",
            "narrative_purpose": "Emotional turning point: Gajju realizes brute strength alone risks snapping fragile stems.",
            "location": "chikki_flower_garden",
            "background_id": "chikki_flower_garden",
            "lighting_preset": "day",
            "camera": {"shot": "close_emotional", "zoom": 1.18, "pan": "left"},
            "transition_in": "crossfade",
            "characters": [
                {"character_id": "gajju_elephant", "slot": "left", "entry_action": "stay", "exit_action": "stay"},
                {"character_id": "chikki_squirrel", "slot": "right", "entry_action": "stay", "exit_action": "stay"},
            ],
            "props": [
                {"prop_id": "colorful_flower_plant", "state": "damaged", "placement": "garden_right", "interaction": "damage"},
                {"prop_id": "forest_stone", "state": "normal", "placement": "garden_right", "interaction": "place"},
                {"prop_id": "soil_pile", "state": "normal", "placement": "garden_center", "interaction": "place"},
            ],
            "environmental_effects": ["falling_leaves"],
            "music_mood": "sad",
            "ambience": "gentle_wind_leaves",
            "sfx": ["gentle_surprise_effect"],
            "lines": [
                {
                    "line_id": "s05_l01",
                    "speaker_id": "gajju_elephant",
                    "emotion": "sad",
                    "intensity": 0.9,
                    "action": "head_nodding",
                    "listener_reaction": "head_nodding",
                    "pause_after_s": 0.75,
                    "en": "I am truly sorry, Chikki... Whenever my thick trunk tugs this rock, tiny stems tremble beneath it.",
                    "te": "నన్ను క్షమించు చిక్కీ... నా పెద్ద తొండంతో ఈ రాయిని లాగబోతే, కింద ఉన్న సన్నని కొమ్మలు వణికిపోతున్నాయి.",
                },
                {
                    "line_id": "s05_l02",
                    "speaker_id": "gajju_elephant",
                    "emotion": "scared",
                    "intensity": 0.75,
                    "action": "idle",
                    "listener_reaction": "head_nodding",
                    "pause_after_s": 0.7,
                    "en": "My strength feels too clumsy right now. If I pull alone, I might bruise your golden seed too.",
                    "te": "ఇప్పుడు నా బలమే నాకు భారంగా అనిపిస్తోంది. నేనొక్కడినే లాగితే నీ బంగారు విత్తనం కూడా దెబ్బతింటుందేమో.",
                },
            ],
        },
        {
            "scene_id": "scene_06",
            "scene_number": 6,
            "scene_title_en": "Chikki's Clever Gentle Plan",
            "scene_title_te": "చిక్కీ చెప్పిన తెలివైన ఉపాయం",
            "narrative_purpose": "Problem-solving turning point: Chikki pairs clever gentle care with Gajju's steady strength.",
            "location": "chikki_flower_garden",
            "background_id": "chikki_flower_garden",
            "lighting_preset": "day",
            "camera": {"shot": "medium_two_shot", "zoom": 1.1, "pan": "center"},
            "transition_in": "crossfade",
            "characters": [
                {"character_id": "gajju_elephant", "slot": "left", "entry_action": "stay", "exit_action": "stay"},
                {"character_id": "chikki_squirrel", "slot": "right", "entry_action": "step_closer", "exit_action": "stay"},
            ],
            "props": [
                {"prop_id": "large_green_leaf", "state": "normal", "placement": "chikki_paw", "interaction": "carry"},
                {"prop_id": "soil_pile", "state": "normal", "placement": "garden_center", "interaction": "place"},
                {"prop_id": "forest_stone", "state": "normal", "placement": "garden_right", "interaction": "pick_up"},
                {"prop_id": "colorful_flower_plant", "state": "damaged", "placement": "garden_right", "interaction": "place"},
            ],
            "environmental_effects": ["butterfly"],
            "music_mood": "curious",
            "ambience": "forest_garden_ambience",
            "sfx": ["squirrel_footsteps", "leaf_rustling"],
            "lines": [
                {
                    "line_id": "s06_l01",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "curious",
                    "intensity": 0.8,
                    "action": "paw_gestures",
                    "listener_reaction": "head_nodding",
                    "pause_after_s": 0.65,
                    "en": "Wait, Gajju! Do not fret! Together we can lift cleanly if your trunk holds the stone from above.",
                    "te": "ఆగు గజ్జూ, బాధపడకు! నీ తొండంతో రాయిని పైనుంచి మెల్లగా ఎత్తి పట్టుకుంటే, మనం కలిసి జాగ్రత్తగా తీయగలం.",
                },
                {
                    "line_id": "s06_l02",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "happy",
                    "intensity": 0.85,
                    "action": "paw_gestures",
                    "listener_reaction": "happy_reaction",
                    "pause_after_s": 0.6,
                    "en": "My tiny paws will tuck cool soft soil around each root with this smooth green leaf!",
                    "te": "నా చిన్న చేతులతో ఈ ఆకు సహాయంతో ప్రతి వేరు చుట్టూ మెత్తని మట్టిని సున్నితంగా అద్దుతాను!",
                },
                {
                    "line_id": "s06_l03",
                    "speaker_id": "gajju_elephant",
                    "emotion": "neutral",
                    "intensity": 0.7,
                    "action": "head_nodding",
                    "listener_reaction": "head_nodding",
                    "pause_after_s": 0.6,
                    "en": "That makes complete sense, Chikki. Steady strength guided by clever kindness will keep every stem safe.",
                    "te": "నీ ఆలోచన చాలా బాగుంది చిక్కీ. దయ, తెలివితో కూడిన నిలకడైన బలమే ప్రతి కొమ్మనూ కాపాడుతుంది.",
                },
            ],
        },
        {
            "scene_id": "scene_07",
            "scene_number": 7,
            "scene_title_en": "Collecting Pure River Water",
            "scene_title_te": "వాగు దగ్గర స్వచ్ఛమైన నీరు",
            "narrative_purpose": "Scenic teamwork moment at the riverbank filling the watering pot together.",
            "location": "forest_riverbank",
            "background_id": "forest_riverbank",
            "lighting_preset": "day",
            "camera": {"shot": "wide_pan", "zoom": 1.0, "pan": "slow_left"},
            "transition_in": "crossfade",
            "characters": [
                {"character_id": "gajju_elephant", "slot": "left", "entry_action": "walk_in", "exit_action": "walk_out_left"},
                {"character_id": "chikki_squirrel", "slot": "right", "entry_action": "hop_in", "exit_action": "hop_out"},
            ],
            "props": [
                {"prop_id": "watering_pot", "state": "standing", "placement": "gajju_trunk", "interaction": "carry"},
                {"prop_id": "forest_stone", "state": "normal", "placement": "riverbank_stone", "interaction": "place"},
                {"prop_id": "wooden_basket", "state": "empty", "placement": "near_chikki", "interaction": "place"},
            ],
            "environmental_effects": ["water_droplets", "butterfly"],
            "music_mood": "happy",
            "ambience": "flowing_river",
            "sfx": ["water_splash", "elephant_footsteps"],
            "lines": [
                {
                    "line_id": "s07_l01",
                    "speaker_id": "narrator",
                    "emotion": "happy",
                    "intensity": 0.75,
                    "action": "narrate_journey",
                    "listener_reaction": "idle",
                    "pause_after_s": 0.6,
                    "en": "Side by side by the singing stream, small paws balanced the copper pot while a gentle trunk lifted it full.",
                    "te": "పాటలు పాడే వాగు ఒడ్డున, చిక్కీ చిన్న చేతులు రాగి కుండను సరిగ్గా ఉంచగా గజ్జూ మెల్లగా నీటిని ముంచాడు.",
                },
                {
                    "line_id": "s07_l02",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "excited",
                    "intensity": 0.85,
                    "action": "happy_reaction",
                    "listener_reaction": "happy_reaction",
                    "pause_after_s": 0.55,
                    "en": "Not one splash on the mossy pebbles! Hurry gently back to the flowers, Gajju!",
                    "te": "నాచు రాళ్ల మీద ఒక్క చుక్క కూడా పడలేదు! ఇప్పుడు మెల్లగా పూల దగ్గరకు వెళ్దాం గజ్జూ!",
                },
            ],
        },
        {
            "scene_id": "scene_08",
            "scene_number": 8,
            "scene_title_en": "Kindness Restores the Garden",
            "scene_title_te": "దయతో చిగురించిన పూల తోట",
            "narrative_purpose": "Warm payoff: slow pouring water and careful tending restore flowers and sprout the golden seed.",
            "location": "chikki_flower_garden",
            "background_id": "chikki_flower_garden",
            "lighting_preset": "sunset",
            "camera": {"shot": "medium_two_shot", "zoom": 1.1, "pan": "center"},
            "transition_in": "crossfade",
            "characters": [
                {"character_id": "gajju_elephant", "slot": "left", "entry_action": "walk_in", "exit_action": "stay"},
                {"character_id": "chikki_squirrel", "slot": "right", "entry_action": "scamper_in", "exit_action": "stay"},
            ],
            "props": [
                {"prop_id": "watering_pot", "state": "pouring_water", "placement": "gajju_trunk", "interaction": "water"},
                {"prop_id": "colorful_flower_plant", "state": "restored", "placement": "garden_right", "interaction": "restore"},
                {"prop_id": "growing_plant", "state": "growing", "placement": "garden_center", "interaction": "restore"},
                {"prop_id": "golden_seed", "state": "planted", "placement": "garden_center", "interaction": "plant"},
            ],
            "environmental_effects": ["water_droplets", "magical_sparkles"],
            "music_mood": "uplifting",
            "ambience": "forest_garden_ambience",
            "sfx": ["water_pouring", "flower_restoration_chime"],
            "lines": [
                {
                    "line_id": "s08_l01",
                    "speaker_id": "gajju_elephant",
                    "emotion": "curious",
                    "intensity": 0.8,
                    "action": "trunk_movement",
                    "listener_reaction": "head_nodding",
                    "pause_after_s": 0.65,
                    "en": "Steady now... just a soft silver sprinkle like gentle spring rain... Look at the leaves drinking!",
                    "te": "మెల్లగా, నిలకడగా... వసంత కాలపు చినుకుల్లా సన్నని నీటి ధార... చూడు, ఆకులు ఎంత హాయిగా తాగుతున్నాయో!",
                },
                {
                    "line_id": "s08_l02",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "surprised",
                    "intensity": 0.9,
                    "action": "happy_reaction",
                    "listener_reaction": "happy_reaction",
                    "pause_after_s": 0.6,
                    "en": "Oh wow, Gajju! Our flowers are standing tall again, and the golden seed is already sprouting green!",
                    "te": "ఆహా గజ్జూ! మన పూలన్నీ మళ్ళీ నిటారుగా లేచాయి, మన బంగారు విత్తనం కూడా అప్పుడే చిగురిస్తోంది!",
                },
            ],
        },
        {
            "scene_id": "scene_09",
            "scene_number": 9,
            "scene_title_en": "Sharing Harvest & Joy in Sunset Glow",
            "scene_title_te": "సాయంత్రపు వేళ స్నేహపు పండుగ",
            "narrative_purpose": "Joyful celebration showcasing friendship, fully grown blossoms, and sharing mangoes.",
            "location": "enchanted_forest_clearing",
            "background_id": "enchanted_forest_clearing",
            "lighting_preset": "sunset",
            "camera": {"shot": "wide_warm", "zoom": 1.0, "pan": "center"},
            "transition_in": "crossfade",
            "characters": [
                {"character_id": "gajju_elephant", "slot": "left", "entry_action": "walk_in", "exit_action": "stay"},
                {"character_id": "chikki_squirrel", "slot": "right", "entry_action": "hop_in", "exit_action": "stay"},
            ],
            "props": [
                {"prop_id": "growing_plant", "state": "fully_grown", "placement": "garden_center", "interaction": "reveal"},
                {"prop_id": "wooden_basket", "state": "filled", "placement": "center_ground", "interaction": "place"},
                {"prop_id": "mango_fruit", "state": "normal", "placement": "chikki_paw", "interaction": "carry"},
            ],
            "environmental_effects": ["flower_petals", "magical_sparkles"],
            "music_mood": "uplifting",
            "ambience": "peaceful_forest",
            "sfx": ["squirrel_jumping", "happy_achievement_effect"],
            "lines": [
                {
                    "line_id": "s09_l01",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "happy",
                    "intensity": 0.9,
                    "action": "happy_reaction",
                    "listener_reaction": "happy_reaction",
                    "pause_after_s": 0.6,
                    "en": "Sweet forest mangoes for my strongest, kindest helper! Even a little squirrel's plan shines with a good friend.",
                    "te": "నా బలమైన, దయగల నేస్తానికి తీయని అడవి మామిడి పండ్లు! మంచి స్నేహితుడుంటే చిన్ని ఉడుత ఆలోచన కూడా అద్భుతమే అవుతుంది.",
                },
                {
                    "line_id": "s09_l02",
                    "speaker_id": "gajju_elephant",
                    "emotion": "excited",
                    "intensity": 0.85,
                    "action": "trunk_movement",
                    "listener_reaction": "happy_reaction",
                    "pause_after_s": 0.65,
                    "en": "Haha! Today I discovered something grander than moving rocks: thoughtful care makes strength truly shine!",
                    "te": "హాహా! రాళ్లను కదపడం కంటే గొప్ప సత్యాన్ని ఈరోజు నేర్చుకున్నాను. ఆలోచన, దయ కలిస్తేనే బలానికి నిజమైన అందం!",
                },
            ],
        },
        {
            "scene_id": "scene_10",
            "scene_number": 10,
            "scene_title_en": "The Moral — True Strength",
            "scene_title_te": "నీతి — నిజమైన బలం",
            "narrative_purpose": "Warm, memorable closing moral framed over the restored flower garden at sunset.",
            "location": "chikki_flower_garden",
            "background_id": "chikki_flower_garden",
            "lighting_preset": "sunset",
            "camera": {"shot": "wide_closing", "zoom": 1.0, "pan": "slow_pull_back"},
            "transition_in": "crossfade",
            "transition_out": "fade_out",
            "characters": [
                {"character_id": "gajju_elephant", "slot": "left", "entry_action": "stay", "exit_action": "wave_goodbye"},
                {"character_id": "chikki_squirrel", "slot": "right", "entry_action": "stay", "exit_action": "wave_goodbye"},
            ],
            "props": [
                {"prop_id": "colorful_flower_plant", "state": "restored", "placement": "garden_right", "interaction": "glow"},
                {"prop_id": "growing_plant", "state": "fully_grown", "placement": "garden_center", "interaction": "glow"},
            ],
            "environmental_effects": ["magical_sparkles", "flower_petals"],
            "music_mood": "uplifting",
            "ambience": "forest_garden_ambience",
            "sfx": ["happy_achievement_effect"],
            "lines": [
                {
                    "line_id": "s10_l01",
                    "speaker_id": "narrator",
                    "emotion": "happy",
                    "intensity": 0.85,
                    "action": "narrate_moral",
                    "listener_reaction": "happy_reaction",
                    "pause_after_s": 1.0,
                    "en": "And so Gajju remembered forever: true strength comes from kindness, intelligence, and helping others together.",
                    "te": "అలా గజ్జూ ఎప్పటికీ గుర్తుంచుకునే పాఠం నేర్చుకున్నాడు: నిజమైన బలం దయ, తెలివి మరియు ఇతరులకు సహాయం చేయడంలోనే ఉంటుంది.",
                }
            ],
        },
    ]

    return {
        "story_id": STORY_ID,
        "theme_id": THEME_ID,
        "title_en": title_en,
        "title_te": title_te,
        "moral_en": moral_en,
        "moral_te": moral_te,
        "target_audience": "children_aged_4_to_12",
        "age_range": {"min": 4, "max": 12},
        "target_duration_seconds": {"min": 180.0, "max": 270.0, "hard_max": 300.0},
        "characters": ["gajju_elephant", "chikki_squirrel", "narrator"],
        "scenes": scenes,
        "originality_note": (
            "Local normalized-title and SHA-256 checksum deduplication verified against existing "
            "records in database/storytoon.db; local deduplication does not constitute a claim of "
            "guaranteed worldwide originality."
        ),
    }


def _build_language_script_doc(bundle: dict[str, Any], language: str) -> tuple[dict[str, Any], str]:
    key = "en" if language == "en" else "te"
    title = bundle[f"title_{key}"]
    moral = bundle[f"moral_{key}"]

    plain_lines: list[str] = [title, "=" * len(title), ""]
    json_scenes: list[dict[str, Any]] = []
    word_count = 0

    speaker_names = {
        "en": {"narrator": "Narrator", "gajju_elephant": "Gajju", "chikki_squirrel": "Chikki"},
        "te": {"narrator": "కథకుడు", "gajju_elephant": "గజ్జూ", "chikki_squirrel": "చిక్కీ"},
    }[key]

    for sc in bundle["scenes"]:
        sc_title = sc[f"scene_title_{key}"]
        plain_lines.append(f"[Scene {sc['scene_number']}] {sc_title} ({sc['background_id']}, {sc['lighting_preset']})")
        dialogue_lines = []
        for ln in sc["lines"]:
            text = ln[key].strip()
            word_count += len(text.split())
            spk_label = speaker_names[ln["speaker_id"]]
            plain_lines.append(f"{spk_label} [{ln['emotion']}]: {text}")
            dialogue_lines.append({
                "line_id": ln["line_id"],
                "speaker_id": ln["speaker_id"],
                "speaker_label": spk_label,
                "language": key,
                "text": text,
                "emotion": ln["emotion"],
                "intensity": ln["intensity"],
                "action": ln["action"],
                "listener_reaction": ln.get("listener_reaction") or ln.get("listenerReaction", "idle"),
                "pause_after_s": ln["pause_after_s"],
                "word_count": len(text.split()),
            })
        plain_lines.append("")
        json_scenes.append({
            "scene_id": sc["scene_id"],
            "scene_number": sc["scene_number"],
            "scene_title": sc_title,
            "narrative_purpose": sc["narrative_purpose"],
            "location": sc["location"],
            "background_id": sc["background_id"],
            "lighting_preset": sc["lighting_preset"],
            "camera": sc["camera"],
            "transition_in": sc["transition_in"],
            "transition_out": sc.get("transition_out", "crossfade"),
            "characters": sc["characters"],
            "props": sc["props"],
            "environmental_effects": sc["environmental_effects"],
            "music_mood": sc["music_mood"],
            "ambience": sc["ambience"],
            "sfx": sc["sfx"],
            "dialogue": dialogue_lines,
        })

    plain_lines.append(f"Moral: {moral}" if key == "en" else f"నీతి: {moral}")
    script_text = "\n".join(plain_lines).strip() + "\n"
    doc = {
        "story_id": bundle["story_id"],
        "theme_id": bundle["theme_id"],
        "language": key,
        "title": title,
        "moral": moral,
        "target_audience": bundle["target_audience"],
        "scene_count": len(json_scenes),
        "word_count": word_count,
        "checksum_sha256": compute_script_checksum(script_text),
        "scenes": json_scenes,
    }
    return doc, script_text


def write_story_files_and_register(
    *,
    story_dir: Path | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Write all 6 story artifacts and register draft cleanly in SQLite StoryRepository."""
    target_dir = story_dir or STORY_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    bundle = build_elephant_strength_story_bundle()

    en_doc, en_txt = _build_language_script_doc(bundle, "en")
    te_doc, te_txt = _build_language_script_doc(bundle, "te")

    (target_dir / "story_en.txt").write_text(en_txt, encoding="utf-8")
    (target_dir / "story_te.txt").write_text(te_txt, encoding="utf-8")
    (target_dir / "story_en.json").write_text(json.dumps(en_doc, indent=2, ensure_ascii=False), encoding="utf-8")
    (target_dir / "story_te.json").write_text(json.dumps(te_doc, indent=2, ensure_ascii=False), encoding="utf-8")

    # Markdown storyboard summary
    sb_lines = [
        f"# Storyboard: {bundle['title_en']} ({bundle['title_te']})",
        "",
        f"- **Moral (EN):** {bundle['moral_en']}",
        f"- **Moral (TE):** {bundle['moral_te']}",
        f"- **Scenes:** {len(bundle['scenes'])}",
        f"- **Word Count:** EN={en_doc['word_count']} words | TE={te_doc['word_count']} words",
        "",
    ]
    for sc in bundle["scenes"]:
        sb_lines.extend([
            f"## Scene {sc['scene_number']}: {sc['scene_title_en']} / {sc['scene_title_te']}",
            f"- **Background:** `{sc['background_id']}` (`{sc['lighting_preset']}`)",
            f"- **Characters:** " + ", ".join(f"`{c['character_id']}` ({c['slot']})" for c in sc["characters"]),
            f"- **Props:** " + ", ".join(f"`{p['prop_id']}:{p['state']}`" for p in sc["props"]),
            f"- **Audio:** music=`{sc['music_mood']}`, ambience=`{sc['ambience']}`, sfx={sc['sfx']}",
            f"- **Purpose:** {sc['narrative_purpose']}",
            "",
        ])
    (target_dir / "storyboard.md").write_text("\n".join(sb_lines), encoding="utf-8")

    metadata = {
        "story_id": bundle["story_id"],
        "theme_id": bundle["theme_id"],
        "title_en": bundle["title_en"],
        "title_te": bundle["title_te"],
        "normalized_title": normalize_title(bundle["title_en"]),
        "moral_en": bundle["moral_en"],
        "moral_te": bundle["moral_te"],
        "target_audience": bundle["target_audience"],
        "scene_count": len(bundle["scenes"]),
        "word_counts": {"en": en_doc["word_count"], "te": te_doc["word_count"]},
        "script_checksums": {"en": en_doc["checksum_sha256"], "te": te_doc["checksum_sha256"]},
        "characters": bundle["characters"],
        "environments": sorted({sc["background_id"] for sc in bundle["scenes"]}),
        "props": sorted({p["prop_id"] for sc in bundle["scenes"] for p in sc["props"]}),
        "environmental_assets": sorted({e for sc in bundle["scenes"] for e in sc["environmental_effects"]}),
        "emotions_used": sorted({ln["emotion"] for sc in bundle["scenes"] for ln in sc["lines"]}),
        "originality_note": bundle["originality_note"],
    }
    (target_dir / "story_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    repo = StoryRepository(db_path or DEFAULT_DB_PATH)
    story_row = repo.register_story(
        story_id=bundle["story_id"],
        title=bundle["title_en"],
        moral=bundle["moral_en"],
        theme_id=bundle["theme_id"],
        origin_type="original_panchatantra_inspired_draft",
        original_script=en_txt,
        language="bilingual",
        genre="moral_fable",
        target_audience=bundle["target_audience"],
        minimum_age=4,
        maximum_age=12,
        target_duration_seconds=225.0,
        maximum_duration_seconds=300.0,
        estimated_duration_seconds=215.0,
        narrator_voice_id="narrator_en_v1",
        character_voice_profiles={
            "gajju_elephant": {"en": "gajju_en_v1", "te": "gajju_te_v1"},
            "chikki_squirrel": {"en": "chikki_en_v1", "te": "chikki_te_v1"},
            "narrator": {"en": "narrator_en_v1", "te": "narrator_te_v1"},
        },
        required_characters=["gajju_elephant", "chikki_squirrel"],
        required_environments=metadata["environments"],
        required_props=metadata["props"],
        review_status="script_draft",
        upsert=True,
    )

    return {
        "story_dir": str(target_dir),
        "metadata": metadata,
        "db_story": story_row,
    }


if __name__ == "__main__":
    out = write_story_files_and_register()
    print(json.dumps({"story_dir": out["story_dir"], "word_counts": out["metadata"]["word_counts"], "review_status": out["db_story"]["review_status"]}, indent=2))
