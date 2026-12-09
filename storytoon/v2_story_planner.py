"""StoryToon Version 2 Story Planner, Asset Continuity Validator, & Excerpt Builder.

Defines the new Version 2 Panchatantra story *Gajju and the Little Seed*
with clean single-responsibility scenes, strict story-justified props,
object location continuity tracking (never duplicating the same prop in two
places simultaneously), automatic character orientation validation, and a
dedicated 25-40s Quality Demonstration Excerpt builder.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storytoon.character_orientation import compute_facing_direction, validate_speaker_facing
from storytoon.gemini_tts_provider import DEFAULT_V2_VOICE_MAP, V2_OUTPUT_DIR
from storytoon.v2_animal_acting import SUPPORTED_V2_ACTIONS

ROOT_DIR = Path(__file__).resolve().parent.parent
STORY_V2_DIR = ROOT_DIR / "stories" / "panchatantra_v2" / "gajju_and_the_little_seed"

# Strict allowed background pool for this story (NO unnecessary background switching)
STORY_ALLOWED_BACKGROUNDS: tuple[str, ...] = (
    "enchanted_forest_clearing",
    "chikki_flower_garden",
    "forest_riverbank",
)

# Props explicitly banned from appearing unless explicitly story-justified
UNREQUESTED_PROPS_BLOCKLIST: frozenset[str] = frozenset({
    "wooden_basket",
    "mango_fruit",
    "forest_stone",
    "fallen_branch",
    "large_green_leaf",
})


def build_full_story_blueprint(language: str = "en") -> dict[str, Any]:
    """Return the complete 5-scene bilingual *Gajju and the Little Seed* V2 blueprint (120-180s target)."""
    is_te = language.lower().startswith("te")
    voices = DEFAULT_V2_VOICE_MAP["te" if is_te else "en"]

    scenes: list[dict[str, Any]] = [
        {
            "scene_id": "scene_01_discovery",
            "title": "బంగారు విత్తనం దొరికింది" if is_te else "A Golden Seed in the Grass",
            "background_id": "enchanted_forest_clearing",
            "music_track": "happy_forest_morning",
            "ambience_track": "peaceful_forest",
            "estimated_duration_seconds": 28.0,
            "allowed_props": ["golden_seed"],
            "props": [
                {
                    "instance_id": "golden_seed_ground",
                    "prop_id": "golden_seed",
                    "state": "glowing",
                    "location": "ground",
                    "x": 980,
                    "y": 828,
                    "scale": 1.15,
                    "visible_window": [0.0, 28.0],
                }
            ],
            "characters": [
                {
                    "character_id": "gajju_elephant",
                    "start_x": 300,
                    "end_x": 540,
                    "y": 825,
                    "scale": 0.62,
                    "facing": "right",
                    "action": "walk_four_leg",
                },
                {
                    "character_id": "chikki_squirrel",
                    "start_x": 1220,
                    "end_x": 1140,
                    "y": 830,
                    "scale": 0.48,
                    "facing": "left",
                    "action": "point_discovery",
                },
            ],
            "dialogue": [
                {
                    "line_id": "s1_l1",
                    "speaker_id": "narrator",
                    "emotion": "neutral",
                    "intensity": 0.68,
                    "action_gajju": "walk_four_leg",
                    "action_chikki": "hop_and_walk",
                    "text": (
                        "పచ్చని పంచతంత్ర అడవిలో ఒక చల్లని ఉదయం, చిన్నారి చిక్కీ గడ్డిలో ఒక అద్భుతమైన విత్తనాన్ని చూసింది."
                        if is_te
                        else "On a bright breezy morning in the green Panchatantra forest, little Chikki spotted something glowing in the soft grass."
                    ),
                },
                {
                    "line_id": "s1_l2",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "excited",
                    "intensity": 0.88,
                    "action_gajju": "stop_and_look_partner",
                    "action_chikki": "point_discovery",
                    "target_x": 980,
                    "text": (
                        "గజ్జూ, గజ్జూ! ఇటు చూడు! ఈ చిన్న బంగారు విత్తనం ఎంత అందంగా మెరుస్తుందో!"
                        if is_te
                        else "Gajju, Gajju! Look down here! I found a tiny golden seed sparkling in the grass!"
                    ),
                },
                {
                    "line_id": "s1_l3",
                    "speaker_id": "gajju_elephant",
                    "emotion": "curious",
                    "intensity": 0.78,
                    "action_gajju": "curious_lean_inspect",
                    "action_chikki": "listening_attentive",
                    "target_x": 980,
                    "text": (
                        "వావ్ చిక్కీ! ఇది చాలా అరుదైన విత్తనంలా ఉంది. మనం దీన్ని నీ తోటలో నాటి పెంచుదామా?"
                        if is_te
                        else "Oh, look at that warm golden glow, Chikki! Should we plant it carefully in your sunlit garden?"
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_02_planting",
            "title": "తోటలో నాటడం" if is_te else "Planting in the Sunlit Garden",
            "background_id": "chikki_flower_garden",
            "music_track": "curious_adventure",
            "ambience_track": "forest_garden_ambience",
            "estimated_duration_seconds": 30.0,
            "allowed_props": ["golden_seed", "soil_pile"],
            "props": [
                {
                    "instance_id": "soil_bed_main",
                    "prop_id": "soil_pile",
                    "state": "normal",
                    "location": "ground",
                    "x": 960,
                    "y": 842,
                    "scale": 1.05,
                    "visible_window": [0.0, 30.0],
                },
                {
                    "instance_id": "golden_seed_ground",
                    "prop_id": "golden_seed",
                    "state": "glowing",
                    "location": "ground",
                    "x": 1030,
                    "y": 825,
                    "scale": 1.05,
                    "visible_window": [0.0, 7.0],
                },
                {
                    "instance_id": "golden_seed_held",
                    "prop_id": "golden_seed",
                    "state": "normal",
                    "location": "chikki_paw",
                    "attached_character": "chikki_squirrel",
                    "attached_joint": "left_paw",
                    "scale": 0.92,
                    "visible_window": [7.0, 18.0],
                },
                {
                    "instance_id": "golden_seed_planted",
                    "prop_id": "golden_seed",
                    "state": "planted",
                    "location": "soil_bed",
                    "x": 960,
                    "y": 830,
                    "scale": 0.95,
                    "visible_window": [18.0, 30.0],
                },
            ],
            "characters": [
                {
                    "character_id": "gajju_elephant",
                    "start_x": 520,
                    "end_x": 540,
                    "y": 825,
                    "scale": 0.62,
                    "facing": "right",
                    "action": "listening_attentive",
                },
                {
                    "character_id": "chikki_squirrel",
                    "start_x": 1160,
                    "end_x": 1100,
                    "y": 832,
                    "scale": 0.48,
                    "facing": "left",
                    "action": "bend_and_pick_seed",
                },
            ],
            "dialogue": [
                {
                    "line_id": "s2_l1",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "happy",
                    "intensity": 0.80,
                    "action_gajju": "curious_lean_inspect",
                    "action_chikki": "bend_and_pick_seed",
                    "target_x": 960,
                    "text": (
                        "నేను ఈ చిట్టి విత్తనాన్ని మెత్తని మట్టిలో జాగ్రత్తగా పెడతాను!"
                        if is_te
                        else "Let me scoop up our shiny seed and tuck it softly inside this warm soil bed!"
                    ),
                },
                {
                    "line_id": "s2_l2",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "happy",
                    "intensity": 0.76,
                    "action_gajju": "listening_attentive",
                    "action_chikki": "plant_and_pat_soil",
                    "target_x": 960,
                    "text": (
                        "థాప్ థాప్! మట్టితో మెత్తగా కప్పేశాను. ఇప్పుడు దీనికి కొంచెం నీళ్లు కావాలి గజ్జూ!"
                        if is_te
                        else "Pat, pat! Snug as a blanket! Now all it needs is a gentle sip of cool water."
                    ),
                },
                {
                    "line_id": "s2_l3",
                    "speaker_id": "gajju_elephant",
                    "emotion": "excited",
                    "intensity": 0.86,
                    "action_gajju": "talking_warm",
                    "action_chikki": "listening_attentive",
                    "text": (
                        "ఆ పని నాకు వదిలెయ్ చిక్కీ! నేను ఇప్పుడే నది దగ్గర నుండి మంచి నీళ్లు తెస్తాను!"
                        if is_te
                        else "Leave that to me, Chikki! I will run down to the river and bring back fresh water!"
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_03_river_splash",
            "title": "ఉత్సాహంతో జరిగిన పొరపాటు" if is_te else "A Big Splash Mistake",
            "background_id": "chikki_flower_garden",
            "music_track": "light_suspense",
            "ambience_track": "forest_garden_ambience",
            "estimated_duration_seconds": 32.0,
            "allowed_props": ["soil_pile", "watering_pot"],
            "props": [
                {
                    "instance_id": "soil_bed_main",
                    "prop_id": "soil_pile",
                    "state": "normal",
                    "location": "ground",
                    "x": 960,
                    "y": 842,
                    "scale": 1.05,
                    "visible_window": [0.0, 32.0],
                },
                {
                    "instance_id": "watering_pot_side",
                    "prop_id": "watering_pot",
                    "state": "standing",
                    "location": "ground",
                    "x": 1350,
                    "y": 845,
                    "scale": 0.90,
                    "visible_window": [0.0, 32.0],
                },
            ],
            "characters": [
                {
                    "character_id": "gajju_elephant",
                    "start_x": 500,
                    "end_x": 580,
                    "y": 825,
                    "scale": 0.62,
                    "facing": "right",
                    "action": "trunk_reach_and_water",
                },
                {
                    "character_id": "chikki_squirrel",
                    "start_x": 1130,
                    "end_x": 1160,
                    "y": 832,
                    "scale": 0.48,
                    "facing": "left",
                    "action": "scold_controlled_angry",
                },
            ],
            "dialogue": [
                {
                    "line_id": "s3_l1",
                    "speaker_id": "gajju_elephant",
                    "emotion": "excited",
                    "intensity": 0.85,
                    "action_gajju": "trunk_reach_and_water",
                    "action_chikki": "scold_controlled_angry",
                    "target_x": 960,
                    "text": (
                        "ఇదిగో నీళ్లు వస్తున్నాయి! మన విత్తనం ఇప్పుడే పెద్ద మొక్క అయిపోవాలి!"
                        if is_te
                        else "Here comes a great big splash! Grow fast, little seed, grow fast!"
                    ),
                },
                {
                    "line_id": "s3_l2",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "angry",
                    "intensity": 0.78,
                    "action_gajju": "bend_head_apologetic",
                    "action_chikki": "scold_controlled_angry",
                    "text": (
                        "అయ్యో గజ్జూ, ఆగు! అంత గట్టిగా నీళ్లు కొడితే చిన్న విత్తనం కొట్టుకుపోతుంది!"
                        if is_te
                        else "Gajju, wait! Stop! Too much water at once will wash our tiny seed right away!"
                    ),
                },
                {
                    "line_id": "s3_l3",
                    "speaker_id": "gajju_elephant",
                    "emotion": "sad",
                    "intensity": 0.75,
                    "action_gajju": "bend_head_apologetic",
                    "action_chikki": "sad_worried_watch",
                    "text": (
                        "అయ్యో, నన్ను క్షమించు చిక్కీ... నేను తొందరపడ్డాను. బలం కన్నా ఓపిక ముఖ్యం కదా!"
                        if is_te
                        else "Oh no... I am truly sorry, Chikki. I got too carried away. Little things need gentle care, not big splashes."
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_04_patient_days",
            "title": "సహనంతో ఎదురుచూపు" if is_te else "Warm Days and Gentle Care",
            "background_id": "chikki_flower_garden",
            "music_track": "gentle_sadness",
            "ambience_track": "peaceful_forest",
            "estimated_duration_seconds": 30.0,
            "time_passage_caption": "Three patient mornings later..." if not is_te else "మూడు ఓపికైన ఉదయాలు గడిచాక...",
            "allowed_props": ["soil_pile", "watering_pot", "growing_plant"],
            "props": [
                {
                    "instance_id": "soil_bed_main",
                    "prop_id": "soil_pile",
                    "state": "normal",
                    "location": "ground",
                    "x": 960,
                    "y": 842,
                    "scale": 1.05,
                    "visible_window": [0.0, 30.0],
                },
                {
                    "instance_id": "watering_pot_pour",
                    "prop_id": "watering_pot",
                    "state": "pouring_water",
                    "location": "ground",
                    "x": 850,
                    "y": 830,
                    "scale": 0.90,
                    "visible_window": [4.0, 14.0],
                },
                {
                    "instance_id": "sprout_seedling",
                    "prop_id": "growing_plant",
                    "state": "seedling",
                    "location": "soil_bed",
                    "x": 960,
                    "y": 835,
                    "scale": 1.0,
                    "visible_window": [18.0, 30.0],
                },
            ],
            "characters": [
                {
                    "character_id": "gajju_elephant",
                    "start_x": 540,
                    "end_x": 540,
                    "y": 825,
                    "scale": 0.62,
                    "facing": "right",
                    "action": "curious_lean_inspect",
                },
                {
                    "character_id": "chikki_squirrel",
                    "start_x": 1140,
                    "end_x": 1140,
                    "y": 832,
                    "scale": 0.48,
                    "facing": "left",
                    "action": "talking_lively",
                },
            ],
            "dialogue": [
                {
                    "line_id": "s4_l1",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "happy",
                    "intensity": 0.72,
                    "action_gajju": "listening_attentive",
                    "action_chikki": "talking_lively",
                    "text": (
                        "ఫర్వాలేదు గజ్జూ! మనం ఈ చిన్న నీళ్ల డబ్బాతో మెల్లగా చుక్క చుక్క పోసి ఎదురుచూద్దాం."
                        if is_te
                        else "It is okay, dear Gajju. Let us use this little watering pot softly and give our seed quiet time."
                    ),
                },
                {
                    "line_id": "s4_l2",
                    "speaker_id": "narrator",
                    "emotion": "neutral",
                    "intensity": 0.70,
                    "action_gajju": "curious_lean_inspect",
                    "action_chikki": "listening_attentive",
                    "text": (
                        "మూడు రోజుల వెచ్చని ఎండ, చిక్కీ గజ్జూల మృదువైన ప్రేమతో, మట్టిలో నుండి ఒక చిట్టి ఆకుపచ్చ మొలక తొంగి చూసింది!"
                        if is_te
                        else "After three warm mornings of sunshine and gentle drops, a tiny green sprout finally peeked above the soil!"
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_05_bloom_moral",
            "title": "పువ్వుల చిరునవ్వు" if is_te else "A Golden Bloom & Gentle Lesson",
            "background_id": "chikki_flower_garden",
            "music_track": "friendship_happy_ending",
            "ambience_track": "forest_garden_ambience",
            "estimated_duration_seconds": 28.0,
            "time_passage_caption": "Weeks of sunlight and patience later..." if not is_te else "కొన్ని వారాల ఆప్యాయత తర్వాత...",
            "allowed_props": ["soil_pile", "growing_plant"],
            "props": [
                {
                    "instance_id": "soil_bed_main",
                    "prop_id": "soil_pile",
                    "state": "normal",
                    "location": "ground",
                    "x": 960,
                    "y": 842,
                    "scale": 1.05,
                    "visible_window": [0.0, 28.0],
                },
                {
                    "instance_id": "sprout_bloom",
                    "prop_id": "growing_plant",
                    "state": "fully_grown",
                    "location": "soil_bed",
                    "x": 960,
                    "y": 835,
                    "scale": 1.15,
                    "visible_window": [0.0, 28.0],
                },
            ],
            "characters": [
                {
                    "character_id": "gajju_elephant",
                    "start_x": 540,
                    "end_x": 540,
                    "y": 825,
                    "scale": 0.62,
                    "facing": "right",
                    "action": "excited_celebrate",
                },
                {
                    "character_id": "chikki_squirrel",
                    "start_x": 1140,
                    "end_x": 1140,
                    "y": 832,
                    "scale": 0.48,
                    "facing": "left",
                    "action": "joyful_celebrate_hop",
                },
            ],
            "dialogue": [
                {
                    "line_id": "s5_l1",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "excited",
                    "intensity": 0.90,
                    "action_gajju": "excited_celebrate",
                    "action_chikki": "joyful_celebrate_hop",
                    "text": (
                        "చూడు గజ్జూ! మన చిట్టి విత్తనం ఎంత అందమైన బంగారు పువ్వులుగా వికసించిందో!"
                        if is_te
                        else "Hurray, Gajju! Look how bright and tall our little golden seed has blossomed!"
                    ),
                },
                {
                    "line_id": "s5_l2",
                    "speaker_id": "gajju_elephant",
                    "emotion": "happy",
                    "intensity": 0.85,
                    "action_gajju": "excited_celebrate",
                    "action_chikki": "joyful_celebrate_hop",
                    "text": (
                        "నిజమే చిక్కీ! ప్రేమ, ఓపికతో చేసిన చిన్న సహాయం కూడా అద్భుతాలు సృష్టిస్తుంది!"
                        if is_te
                        else "I learned something wonderful today, Chikki! Kindness and patience make every little effort bloom!"
                    ),
                },
            ],
        },
    ]

    return {
        "story_id": "gajju_and_the_little_seed",
        "version": "2.0",
        "language": "te" if is_te else "en",
        "title": "గజ్జూ మరియు చిట్టి విత్తనం" if is_te else "Gajju and the Little Seed",
        "moral": (
            "పెద్ద బలాన్ని ఓపిక, మృదుత్వంతో ఉపయోగిస్తేనే అందమైన ఫలితాలు వస్తాయి."
            if is_te
            else "True strength shines brightest when guided by patience and gentle care."
        ),
        "tts_provider": "google_gemini_tts",
        "tts_model": "gemini-3.8-flash-tts",
        "voices": voices,
        "target_duration_seconds": {"min": 120.0, "max": 180.0, "hard_cap": 300.0},
        "total_estimated_duration_seconds": sum(s["estimated_duration_seconds"] for s in scenes),
        "scenes": scenes,
    }


def validate_v2_scene_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """Validate story asset continuity, character facing, supported acting, and duration cap."""
    errors: list[str] = []
    warnings: list[str] = []

    total_est = float(plan.get("total_estimated_duration_seconds") or 0.0)
    if total_est > 300.0:
        errors.append(f"Estimated duration {total_est}s exceeds strict 300s maximum cap.")

    for sc in plan.get("scenes", []):
        sid = sc["scene_id"]
        bg = sc.get("background_id")
        if bg not in STORY_ALLOWED_BACKGROUNDS:
            errors.append(f"{sid}: unapproved background '{bg}'")

        allowed_props = set(sc.get("allowed_props") or [])
        by_prop_id: dict[str, list[dict[str, Any]]] = {}
        for pr in sc.get("props", []):
            pid = pr["prop_id"]
            if pid in UNREQUESTED_PROPS_BLOCKLIST and pid not in allowed_props:
                errors.append(f"{sid}: blocked unrequested prop '{pid}'")
            if pid not in allowed_props:
                errors.append(f"{sid}: prop '{pid}' not listed in scene allowed_props")
            by_prop_id.setdefault(pid, []).append(pr)

        # Exclusive prop continuity check: no identical prop_id visible simultaneously in 2 locations
        for pid, instances in by_prop_id.items():
            if len(instances) > 1:
                sorted_inst = sorted(instances, key=lambda p: p.get("visible_window", [0.0, 999.0])[0])
                for a, b in zip(sorted_inst, sorted_inst[1:]):
                    a_win = a.get("visible_window", [0.0, 999.0])
                    b_win = b.get("visible_window", [0.0, 999.0])
                    if a_win[1] > b_win[0] + 0.02:
                        errors.append(
                            f"{sid}: prop '{pid}' duplicated simultaneously ({a['instance_id']} {a_win} vs {b['instance_id']} {b_win})"
                        )

        chars = {c["character_id"]: c for c in sc.get("characters", [])}
        for cid, c in chars.items():
            partner = [p for k, p in chars.items() if k != cid]
            partner_x = partner[0]["end_x"] if partner else None
            facing = compute_facing_direction(
                actor_x=c["end_x"],
                partner_x=partner_x,
                explicit_facing=c.get("facing"),
            )
            chk = validate_speaker_facing(
                speaker_id=cid,
                speaker_x=c["end_x"],
                facing_direction=facing,
                partner_x=partner_x,
                allow_away=bool(c.get("allow_away", False)),
            )
            if not chk["ok"]:
                errors.append(f"{sid}: {chk['reason']}")

            act = c.get("action", "listening_attentive")
            if act not in SUPPORTED_V2_ACTIONS.get(cid, ()):
                errors.append(f"{sid}: unsupported action '{act}' for {cid}")

        for dl in sc.get("dialogue", []):
            for cid, key in (("gajju_elephant", "action_gajju"), ("chikki_squirrel", "action_chikki")):
                act = dl.get(key)
                if act and act not in SUPPORTED_V2_ACTIONS.get(cid, ()):
                    errors.append(f"{sid}:{dl['line_id']}: invalid {key}='{act}'")

    return {
        "valid": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
        "warnings": warnings,
    }


def build_quality_demo_script(language: str = "en") -> dict[str, Any]:
    """Return the cohesive 25-40s V2 Quality Demonstration Excerpt blueprint."""
    is_te = language.lower().startswith("te")
    voices = DEFAULT_V2_VOICE_MAP["te" if is_te else "en"]

    return {
        "demo_id": f"gajju_and_the_little_seed_quality_demo_{'te' if is_te else 'en'}",
        "story_id": "gajju_and_the_little_seed",
        "language": "te" if is_te else "en",
        "title": "గజ్జూ మరియు చిట్టి విత్తనం" if is_te else "Gajju and the Little Seed",
        "subtitle_header": "Version 2 Quality Demo • Gemini TTS" if not is_te else "వర్షన్ 2 క్వాలిటీ డెమో • Gemini TTS",
        "background_id": "chikki_flower_garden",
        "music_track": "happy_forest_morning",
        "ambience_track": "forest_garden_ambience",
        "tts_provider": "google_gemini_tts",
        "tts_model": "gemini-3.8-flash-tts",
        "voices": voices,
        "target_window_seconds": [25.0, 40.0],
        "allowed_props": ["golden_seed", "soil_pile", "growing_plant"],
        "beats": [
            {
                "beat_id": "beat_01_intro_discover",
                "speaker_id": "narrator",
                "emotion": "neutral",
                "intensity": 0.68,
                "pad_before": 0.5,
                "pad_after": 0.35,
                "camera": {"zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0},
                "gajju": {"x0": 320, "x1": 520, "y": 830, "facing": "right", "action": "walk_four_leg"},
                "chikki": {"x0": 1280, "x1": 1160, "y": 834, "facing": "left", "action": "hop_and_walk"},
                "seed_state": "ground_glowing",
                "plant_state": "none",
                "water_fx": False,
                "sparkles_fx": False,
                "sfx": "squirrel_footsteps",
                "text": (
                    "సూర్యోదయపు వెలుగులో పచ్చని తోటలో చిక్కీకి ఒక మెరిసే బంగారు విత్తనం కనిపించింది."
                    if is_te
                    else "One sunny morning in the forest garden, little Chikki spotted a tiny glowing seed."
                ),
            },
            {
                "beat_id": "beat_02_chikki_excited_plant",
                "speaker_id": "chikki_squirrel",
                "emotion": "excited",
                "intensity": 0.88,
                "pad_before": 0.15,
                "pad_after": 0.25,
                "camera": {"zoom": 1.07, "pan_x": -25.0, "pan_y": -12.0},
                "gajju": {"x0": 520, "x1": 545, "y": 830, "facing": "right", "action": "curious_lean_inspect", "target_x": 960, "target_y": 835},
                "chikki": {"x0": 1150, "x1": 1065, "y": 834, "facing": "left", "action": "point_discovery", "target_x": 960, "target_y": 830, "phase_actions": ["point_discovery", "bend_and_pick_seed", "plant_and_pat_soil"]},
                "seed_state": "pick_then_plant",
                "plant_state": "none",
                "water_fx": False,
                "sparkles_fx": True,
                "sfx": "magical_discovery_chime",
                "text": (
                    "గజ్జూ, చూడు! ఈ చిట్టి విత్తనాన్ని మెత్తని మట్టిలో జాగ్రత్తగా పెడదాం!"
                    if is_te
                    else "Gajju, look! Let us tuck this tiny seed softly into the soil!"
                ),
            },
            {
                "beat_id": "beat_03_gajju_splash_mistake",
                "speaker_id": "gajju_elephant",
                "emotion": "excited",
                "intensity": 0.86,
                "pad_before": 0.15,
                "pad_after": 0.20,
                "camera": {"zoom": 1.05, "pan_x": 20.0, "pan_y": -8.0},
                "gajju": {"x0": 545, "x1": 615, "y": 830, "facing": "right", "action": "trunk_reach_and_water", "target_x": 960, "target_y": 835},
                "chikki": {"x0": 1065, "x1": 1165, "y": 834, "facing": "left", "action": "listening_attentive"},
                "seed_state": "planted",
                "plant_state": "none",
                "water_fx": True,
                "sparkles_fx": False,
                "sfx": "water_splash",
                "text": (
                    "హుర్రే! నేను ఇప్పుడే తొండంతో పెద్ద నీళ్ల జల్లు చల్లేస్తాను!"
                    if is_te
                    else "Hurray! Let me give our seed a huge splash of water!"
                ),
            },
            {
                "beat_id": "beat_04_chikki_scold_warning",
                "speaker_id": "chikki_squirrel",
                "emotion": "angry",
                "intensity": 0.78,
                "pad_before": 0.15,
                "pad_after": 0.20,
                "camera": {"zoom": 1.08, "pan_x": -50.0, "pan_y": -10.0},
                "gajju": {"x0": 615, "x1": 570, "y": 830, "facing": "right", "action": "bend_head_apologetic"},
                "chikki": {"x0": 1165, "x1": 1190, "y": 834, "facing": "left", "action": "scold_controlled_angry"},
                "seed_state": "planted",
                "plant_state": "none",
                "water_fx": False,
                "sparkles_fx": False,
                "sfx": "gentle_surprise_effect",
                "text": (
                    "అయ్యో గజ్జూ, ఆగు! అంత గట్టిగా చల్లితే విత్తనం కొట్టుకుపోతుంది!"
                    if is_te
                    else "Gajju, wait! Be gentle—too much water will wash the seed away!"
                ),
            },
            {
                "beat_id": "beat_05_gajju_apology",
                "speaker_id": "gajju_elephant",
                "emotion": "sad",
                "intensity": 0.76,
                "pad_before": 0.15,
                "pad_after": 0.25,
                "camera": {"zoom": 1.04, "pan_x": 35.0, "pan_y": -5.0},
                "gajju": {"x0": 570, "x1": 555, "y": 830, "facing": "right", "action": "bend_head_apologetic"},
                "chikki": {"x0": 1190, "x1": 1150, "y": 834, "facing": "left", "action": "sad_worried_watch"},
                "seed_state": "planted",
                "plant_state": "none",
                "water_fx": False,
                "sparkles_fx": False,
                "sfx": None,
                "text": (
                    "అయ్యో, నన్ను క్షమించు చిక్కీ! ఇకపై చాలా మెల్లగా చేస్తాను."
                    if is_te
                    else "Oh no, I am sorry, Chikki! I will sprinkle gently."
                ),
            },
            {
                "beat_id": "beat_06_teamwork_sprout",
                "speaker_id": "chikki_squirrel",
                "emotion": "happy",
                "intensity": 0.88,
                "pad_before": 0.20,
                "pad_after": 1.15,
                "camera": {"zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0},
                "gajju": {"x0": 560, "x1": 560, "y": 830, "facing": "right", "action": "excited_celebrate"},
                "chikki": {"x0": 1150, "x1": 1135, "y": 834, "facing": "left", "action": "joyful_celebrate_hop"},
                "seed_state": "planted",
                "plant_state": "seedling",
                "water_fx": False,
                "sparkles_fx": True,
                "sfx": "flower_restoration_chime",
                "text": (
                    "భలే! ఓపిక, ప్రేమతో చూడగానే మన చిట్టి మొలక నవ్వుతూ పైకి వచ్చింది!"
                    if is_te
                    else "Hooray! With patience and gentle care, our tiny green sprout is smiling back!"
                ),
            },
        ],
    }


def save_v2_story_blueprints() -> dict[str, Any]:
    """Write validated EN & TE blueprints for *Gajju and the Little Seed* to disk."""
    STORY_V2_DIR.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {}
    for lang in ("en", "te"):
        bp = build_full_story_blueprint(lang)
        val = validate_v2_scene_plan(bp)
        if not val["valid"]:
            raise ValueError(f"V2 scene plan validation failed ({lang}): {val['errors']}")
        out = STORY_V2_DIR / f"story_blueprint_{lang}.json"
        out.write_text(json.dumps(bp, indent=2, ensure_ascii=False), encoding="utf-8")
        summary[lang] = {
            "path": str(out.relative_to(ROOT_DIR)).replace("\\", "/"),
            "scene_count": len(bp["scenes"]),
            "estimated_duration_seconds": bp["total_estimated_duration_seconds"],
            "valid": val["valid"],
        }
    return summary


if __name__ == "__main__":
    res = save_v2_story_blueprints()
    print(json.dumps(res, indent=2))
