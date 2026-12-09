"""StoryToon Script, 8-Scene Plan, & Expressive Acting Engine for 'Koko and the Mango Promise'.

Clean 2D Panchatantra children's cartoon featuring 4 roles:
- Narrator (warm, engaging storyteller; leaves character mouths closed)
- Gajju the Elephant (calm, supportive; walking, trunk lifting mangoes, nodding, sitting)
- Chikki the Squirrel (cheerful, kind; running, hopping, gathering mangoes, smiling; always faces naturally)
- Koko the Monkey (jumping, climbing, plucking, selfish -> worried -> sorry -> happy)
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from storytoon.character_orientation import compute_facing_direction, validate_speaker_facing
from storytoon.v2_animal_acting import evaluate_chikki_acting, evaluate_gajju_acting

ROOT_DIR = Path(__file__).resolve().parent.parent
KOKO_STORY_DIR = ROOT_DIR / "stories" / "panchatantra_v2" / "koko_and_the_mango_promise"
KOKO_OUT_DIR = ROOT_DIR / "output" / "koko_story"

KOKO_VOICES: dict[str, str] = {
    "narrator": "sulafat",
    "gajju_elephant": "achird",
    "chikki_squirrel": "leda",
    "koko_monkey": "puck",
}


def _ease_in_out(u: float) -> float:
    u = max(0.0, min(1.0, float(u)))
    return u * u * (3.0 - 2.0 * u)


def _envelope(u: float, *, peak_start: float = 0.2, peak_end: float = 0.8) -> float:
    u = max(0.0, min(1.0, float(u)))
    if u < peak_start:
        return _ease_in_out(u / max(1e-5, peak_start))
    if u > peak_end:
        return _ease_in_out((1.0 - u) / max(1e-5, 1.0 - peak_end))
    return 1.0


def evaluate_koko_story_acting(
    character_id: str,
    *,
    action: str,
    progress: float,
    time_s: float,
    emotion: str = "neutral",
    intensity: float = 0.72,
    is_speaking: bool = False,
) -> dict[str, Any]:
    """Unified expressive acting evaluator across Gajju, Chikki, and Koko."""
    u = max(0.0, min(1.0, float(progress)))
    scale = 0.68 + 0.42 * max(0.0, min(1.0, float(intensity)))

    if character_id == "gajju_elephant":
        if action == "trunk_lifting_mangoes":
            pose = evaluate_gajju_acting(
                action="trunk_reach_and_water",
                progress=u,
                time_s=time_s,
                emotion=emotion,
                intensity=intensity,
                is_speaking=is_speaking,
            )
            # Curl tip gently upward as if cradling ripe mango in trunk tip
            if u >= 0.45:
                lift = _ease_in_out((u - 0.45) / 0.55)
                pose["joint_rotations"]["trunk_base"] = round(14.0 - 24.0 * lift, 2)
                pose["joint_rotations"]["trunk_mid"] = round(10.0 - 18.0 * lift, 2)
                pose["joint_rotations"]["trunk_tip"] = round(-18.0 * lift, 2)
            return {**pose, "action": "trunk_lifting_mangoes"}
        if action == "nodding":
            nod = math.sin(time_s * 5.2) * 8.0 * _envelope(u)
            return {
                "action": "nodding",
                "joint_rotations": {
                    "head": round(4.0 + nod, 2),
                    "left_ear": round(-5.0 + nod * 0.5, 2),
                    "right_ear": round(4.0 - nod * 0.4, 2),
                    "trunk_base": round(-4.0 + nod * 0.4, 2),
                    "trunk_mid": 4.0,
                    "trunk_tip": 6.0,
                    "tail": round(math.sin(time_s * 2.0) * 4.0, 2),
                    "front_left_leg": 0.0,
                    "front_right_leg": 0.0,
                    "back_left_leg": 0.0,
                    "back_right_leg": 0.0,
                },
                "body_dx": 0.0,
                "body_dy": 0.0,
                "tilt_deg": 0.0,
            }
        if action == "sitting":
            sway = math.sin(time_s * 2.6) * 3.0 if is_speaking else math.sin(time_s * 1.4) * 1.2
            return {
                "action": "sitting",
                "joint_rotations": {
                    "head": round(sway, 2),
                    "left_ear": round(-6.0 + sway, 2),
                    "right_ear": round(5.0 - sway, 2),
                    "trunk_base": round(-8.0 + sway * 1.4, 2),
                    "trunk_mid": 10.0,
                    "trunk_tip": 14.0,
                    "tail": round(math.sin(time_s * 2.4) * 5.0, 2),
                    "front_left_leg": 6.0,
                    "front_right_leg": 8.0,
                    "back_left_leg": -12.0,
                    "back_right_leg": -14.0,
                },
                "body_dx": 0.0,
                "body_dy": 18.0,
                "tilt_deg": -4.0,
            }
        mapped = {
            "walking": "walk_four_leg",
            "smiling": "talking_warm",
        }.get(action, action)
        return evaluate_gajju_acting(
            action=mapped, progress=u, time_s=time_s, emotion=emotion, intensity=intensity, is_speaking=is_speaking
        )

    if character_id == "chikki_squirrel":
        if action == "running":
            phase = time_s * 11.5
            hop = abs(math.sin(phase))
            return {
                "action": "running",
                "joint_rotations": {
                    "head": round(-4.0 + math.cos(phase) * 4.0, 2),
                    "tail": round(-14.0 + hop * 16.0, 2),
                    "tail_tip": round(-16.0 + math.sin(phase) * 14.0, 2),
                    "left_foreleg": round(-20.0 + math.sin(phase) * 20.0, 2),
                    "right_foreleg": round(-16.0 - math.sin(phase) * 20.0, 2),
                    "left_paw": -12.0,
                    "right_paw": -12.0,
                    "left_hindleg": round(math.sin(phase) * 24.0, 2),
                    "right_hindleg": round(-math.sin(phase) * 24.0, 2),
                    "left_ear": 0.0,
                    "right_ear": 0.0,
                },
                "body_dx": 0.0,
                "body_dy": round(-hop * 28.0, 2),
                "tilt_deg": round(5.5 * hop, 2),
            }
        if action == "gathering_mangoes":
            return evaluate_chikki_acting(
                action="bend_and_pick_seed",
                progress=u,
                time_s=time_s,
                emotion="happy",
                intensity=intensity,
                is_speaking=is_speaking,
            )
        if action == "sitting":
            bob = math.sin(time_s * 4.2) * 3.0 if is_speaking else math.sin(time_s * 1.8) * 1.0
            return {
                "action": "sitting",
                "joint_rotations": {
                    "head": round(bob * 1.3, 2),
                    "tail": round(-8.0 + bob, 2),
                    "tail_tip": round(-10.0 + math.cos(time_s * 3.0) * 6.0, 2),
                    "left_foreleg": -22.0,
                    "right_foreleg": -18.0,
                    "left_paw": -16.0,
                    "right_paw": -14.0,
                    "left_hindleg": 22.0,
                    "right_hindleg": 22.0,
                    "left_ear": 0.0,
                    "right_ear": 0.0,
                },
                "body_dx": 0.0,
                "body_dy": 22.0,
                "tilt_deg": 0.0,
            }
        mapped = {
            "hopping": "hop_and_walk",
            "smiling": "talking_lively",
        }.get(action, action)
        return evaluate_chikki_acting(
            action=mapped, progress=u, time_s=time_s, emotion=emotion, intensity=intensity, is_speaking=is_speaking
        )

    # KOKO THE MONKEY acting library
    breath = math.sin(time_s * 2.2) * 1.5
    joints: dict[str, float] = {
        "head": 0.0,
        "tail": round(breath * 2.5, 2),
        "tail_tip": round(math.sin(time_s * 2.8) * 5.0, 2),
        "left_foreleg": 0.0,
        "right_foreleg": 0.0,
        "left_paw": 0.0,
        "right_paw": 0.0,
        "left_hindleg": 0.0,
        "right_hindleg": 0.0,
        "left_ear": 0.0,
        "right_ear": 0.0,
    }
    body_dx = 0.0
    body_dy = 0.0
    tilt_deg = 0.0

    if action == "jumping":
        arc = abs(math.sin(u * math.pi * 2.0))
        body_dy = -56.0 * arc
        joints["left_foreleg"] = -48.0 * arc
        joints["right_foreleg"] = -44.0 * arc
        joints["left_hindleg"] = 22.0 * arc
        joints["right_hindleg"] = 24.0 * arc
        joints["tail"] = -18.0 * arc
        joints["tail_tip"] = 20.0 * arc
        tilt_deg = -6.0 * math.cos(u * math.pi * 2.0)
    elif action == "climbing":
        climb_cycle = math.sin(time_s * 9.0)
        joints["left_foreleg"] = -42.0 + climb_cycle * 24.0
        joints["right_foreleg"] = -38.0 - climb_cycle * 24.0
        joints["left_hindleg"] = climb_cycle * 24.0
        joints["right_hindleg"] = -climb_cycle * 24.0
        joints["tail"] = -14.0
        joints["tail_tip"] = climb_cycle * 16.0
        tilt_deg = -8.0
    elif action == "plucking_mangoes":
        env = _envelope(u, peak_start=0.18, peak_end=0.82)
        reach = math.sin(u * math.pi * 3.0)
        joints["head"] = -10.0 * env
        joints["left_foreleg"] = (-52.0 + reach * 16.0) * env
        joints["left_paw"] = -25.0 * env
        joints["right_foreleg"] = -28.0 * env
        joints["tail"] = -16.0 * env
        body_dy = -abs(reach) * 8.0 * env
    elif action == "looking_selfish":
        env = _envelope(u, peak_start=0.15, peak_end=0.88)
        talk = math.sin(time_s * 5.0) * 4.0 if is_speaking else 0.0
        joints["head"] = -8.0 * env + talk
        joints["left_foreleg"] = -24.0 * env
        joints["right_foreleg"] = -32.0 * env
        joints["left_paw"] = 18.0 * env
        joints["right_paw"] = 18.0 * env
        joints["tail"] = 14.0 * env
        tilt_deg = -4.5 * env
    elif action == "looking_worried":
        wobble = math.sin(time_s * 10.5) * 9.0
        body_dx = wobble * 0.8
        tilt_deg = wobble * 0.9
        joints["head"] = wobble * 0.6
        joints["left_foreleg"] = -45.0 + wobble * 1.4
        joints["right_foreleg"] = -40.0 - wobble * 1.4
        joints["tail"] = 20.0
        joints["tail_tip"] = -22.0
    elif action == "apologizing":
        env = _envelope(u, peak_start=0.20, peak_end=0.88)
        body_dy = 8.0 * env
        tilt_deg = 7.0 * env
        joints["head"] = 16.0 * env
        joints["left_ear"] = 10.0 * env
        joints["right_ear"] = 10.0 * env
        joints["left_foreleg"] = 18.0 * env
        joints["right_foreleg"] = 18.0 * env
        joints["tail"] = 16.0 * env
    elif action == "sitting":
        sway = math.sin(time_s * 4.5) * 4.5 if is_speaking else math.sin(time_s * 2.0) * 1.5
        body_dy = 26.0
        joints["head"] = sway
        joints["left_foreleg"] = -26.0
        joints["right_foreleg"] = -20.0
        joints["left_hindleg"] = 26.0
        joints["right_hindleg"] = 26.0
        joints["tail"] = -10.0 + sway
    elif action == "smiling":
        bounce = abs(math.sin(time_s * 5.8)) * (1.0 if is_speaking else 0.35)
        body_dy = -16.0 * bounce * scale
        joints["head"] = math.sin(time_s * 5.0) * 6.0 * scale
        joints["left_foreleg"] = -30.0 * bounce
        joints["right_foreleg"] = -24.0 * bounce
        joints["tail"] = -14.0
        joints["tail_tip"] = math.sin(time_s * 7.5) * 18.0

    return {
        "action": action,
        "joint_rotations": {k: round(float(v), 2) for k, v in joints.items()},
        "body_dx": round(body_dx, 2),
        "body_dy": round(body_dy, 2),
        "tilt_deg": round(tilt_deg, 2),
    }


def build_koko_story_blueprint(language: str = "en") -> dict[str, Any]:
    """Construct complete 8-scene bilingual blueprint for 'Koko and the Mango Promise' (target 180-240s)."""
    is_te = language.lower().startswith("te")

    scenes: list[dict[str, Any]] = [
        {
            "scene_id": "scene_01_friends_intro",
            "title": "అడవి మరియు ముగ్గురు స్నేహితులు" if is_te else "Three Friends in the Forest",
            "background_id": "forest_pathway",
            "music_track": "happy_forest_morning",
            "ambience_track": "peaceful_forest",
            "tree_visible": False,
            "tree_state": "full_of_mangoes",
            "pre_pause_s": 0.9,
            "post_pause_s": 1.1,
            "camera": {"zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0},
            "dialogue": [
                {
                    "line_id": "s1_l1",
                    "batch_group": "narrator",
                    "speaker_id": "narrator",
                    "emotion": "neutral",
                    "intensity": 0.72,
                    "gajju": {"x0": 260, "x1": 450, "y": 835, "facing": "right", "action": "walking", "emotion": "happy"},
                    "chikki": {"x0": 1350, "x1": 1150, "y": 838, "facing": "left", "action": "running", "emotion": "happy"},
                    "koko": {"x0": 820, "x1": 860, "y": 834, "facing": "right", "action": "jumping", "emotion": "happy"},
                    "text": (
                        "పచ్చని పంచతంత్ర అడవిలో, మంచి మనసున్న గజ్జు ఏనుగు, ఉత్సాహవంతమైన చిక్కీ ఉడుత, ఇంకా అల్లరి కోకో కోతి మంచి స్నేహితులుగా కలిసి తిరిగేవారు."
                        if is_te
                        else "In a bright green Panchatantra forest lived three cheerful friends: calm Gajju the elephant, kind Chikki the squirrel, and playful Koko the monkey."
                    ),
                },
                {
                    "line_id": "s1_l2",
                    "batch_group": "friends_pair_1",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "happy",
                    "intensity": 0.84,
                    "gajju": {"x0": 450, "x1": 470, "y": 835, "facing": "right", "action": "nodding", "emotion": "happy"},
                    "chikki": {"x0": 1150, "x1": 1130, "y": 838, "facing": "left", "action": "hopping", "emotion": "happy"},
                    "koko": {"x0": 860, "x1": 850, "y": 834, "facing": "right", "action": "smiling", "emotion": "happy"},
                    "text": (
                        "శుభోదయం గజ్జూ, శుభోదయం కోకో! ఈరోజు అడవిలో ఎండ చాలా ఆనందంగా ఉంది కదూ! మనమంతా కలిసి ఆడుకుందామా?"
                        if is_te
                        else "Good morning, Gajju and Koko! The forest sunshine feels so sweet today—shall we explore the shady clearing together?"
                    ),
                },
                {
                    "line_id": "s1_l3",
                    "batch_group": "friends_pair_1",
                    "speaker_id": "gajju_elephant",
                    "emotion": "happy",
                    "intensity": 0.78,
                    "gajju": {"x0": 470, "x1": 490, "y": 835, "facing": "right", "action": "nodding", "emotion": "happy"},
                    "chikki": {"x0": 1130, "x1": 1130, "y": 838, "facing": "left", "action": "smiling", "emotion": "happy"},
                    "koko": {"x0": 850, "x1": 870, "y": 834, "facing": "left", "action": "smiling", "emotion": "curious"},
                    "text": (
                        "తప్పకుండా చిక్కీ! ఎటు వెళ్లినా మన ముగ్గురం కలిసి ఉంటే ప్రతి రోజు ఒక అందమైన పండుగలా ఉంటుంది."
                        if is_te
                        else "Of course, Chikki! Whenever the three of us walk together, every forest path feels warm and joyful."
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_02_koko_finds_tree",
            "title": "కోకో మామిడి చెట్టును చూశాడు" if is_te else "Koko Discovers the Mango Tree",
            "background_id": "enchanted_forest_clearing",
            "music_track": "curious_adventure",
            "ambience_track": "forest_garden_ambience",
            "tree_visible": True,
            "tree_pos": [1260, 848],
            "tree_state": "full_of_mangoes",
            "pre_pause_s": 0.8,
            "post_pause_s": 1.2,
            "camera": {"zoom": 1.04, "pan_x": -55.0, "pan_y": -10.0},
            "dialogue": [
                {
                    "line_id": "s2_l1",
                    "batch_group": "narrator",
                    "speaker_id": "narrator",
                    "emotion": "excited",
                    "intensity": 0.76,
                    "gajju": {"x0": 320, "x1": 320, "y": 835, "facing": "right", "action": "walking", "emotion": "neutral", "visible": False},
                    "chikki": {"x0": 380, "x1": 380, "y": 838, "facing": "right", "action": "hopping", "emotion": "happy", "visible": False},
                    "koko": {"x0": 720, "x1": 1030, "y": 834, "facing": "right", "action": "jumping", "emotion": "excited"},
                    "sfx": "squirrel_jumping",
                    "text": (
                        "అంతలో ముందుగా పరుగెత్తిన కోకోకి, బంగారు పండ్లతో నిండిన ఒక పెద్ద మామిడి చెట్టు కనిపించింది!"
                        if is_te
                        else "Scampering ahead into a sunlit clearing, Koko spotted a magnificent mango tree heavy with golden fruit!"
                    ),
                },
                {
                    "line_id": "s2_l2",
                    "batch_group": "koko_eager",
                    "speaker_id": "koko_monkey",
                    "emotion": "excited",
                    "intensity": 0.90,
                    "gajju": {"x0": 320, "x1": 320, "y": 835, "facing": "right", "action": "walking", "emotion": "neutral", "visible": False},
                    "chikki": {"x0": 380, "x1": 380, "y": 838, "facing": "right", "action": "hopping", "emotion": "happy", "visible": False},
                    "koko": {"x0": 1030, "x1": 1245, "y": 605, "facing": "right", "action": "climbing", "emotion": "excited"},
                    "sfx": "magical_discovery_chime",
                    "text": (
                        "ఆహా! ఎన్ని తియ్యని బంగారు మామిడి పండ్లో! వీటి వాసనే ఇంత మధురంగా ఉందే!"
                        if is_te
                        else "Ooh-la-la! Look at all these juicy golden mangoes! I have never seen a sweeter feast!"
                    ),
                },
                {
                    "line_id": "s2_l3",
                    "batch_group": "koko_eager",
                    "speaker_id": "koko_monkey",
                    "emotion": "selfish",
                    "intensity": 0.82,
                    "gajju": {"x0": 320, "x1": 320, "y": 835, "facing": "right", "action": "walking", "emotion": "neutral", "visible": False},
                    "chikki": {"x0": 380, "x1": 380, "y": 838, "facing": "right", "action": "hopping", "emotion": "happy", "visible": False},
                    "koko": {"x0": 1245, "x1": 1245, "y": 545, "facing": "left", "action": "looking_selfish", "emotion": "selfish"},
                    "text": (
                        "హుమ్... నేను ముందే చెట్టు చూశాను కాబట్టి ఈ మామిడి పండ్లన్నీ నాకే సొంతం! ఎవ్వరికీ ఇవ్వను!"
                        if is_te
                        else "Hmm! I found this tree first—every single ripe mango belongs only to me!"
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_03_refuses_to_share",
            "title": "కోకో పంచుకోవడానికి నిరాకరించాడు" if is_te else "Koko Refuses to Share",
            "background_id": "enchanted_forest_clearing",
            "music_track": "light_suspense",
            "ambience_track": "peaceful_forest",
            "tree_visible": True,
            "tree_pos": [1320, 848],
            "tree_state": "full_of_mangoes",
            "pre_pause_s": 0.8,
            "post_pause_s": 1.0,
            "camera": {"zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0},
            "dialogue": [
                {
                    "line_id": "s3_l1",
                    "batch_group": "friends_pair_1",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "happy",
                    "intensity": 0.82,
                    "gajju": {"x0": 300, "x1": 480, "y": 835, "facing": "right", "action": "walking", "emotion": "happy"},
                    "chikki": {"x0": 620, "x1": 800, "y": 838, "facing": "right", "action": "hopping", "emotion": "happy"},
                    "koko": {"x0": 1160, "x1": 1160, "y": 834, "facing": "left", "action": "looking_selfish", "emotion": "selfish"},
                    "text": (
                        "వావ్ కోకో, ఈ మామిడి చెట్టు ఎంత బాగుందో! మనమంతా ఒక్కొక్క పండు పంచుకొని తిందామా?"
                        if is_te
                        else "Wow, Koko, what a lovely mango tree! May Gajju and I share a couple of mangoes with you?"
                    ),
                },
                {
                    "line_id": "s3_l2",
                    "batch_group": "koko_eager",
                    "speaker_id": "koko_monkey",
                    "emotion": "selfish",
                    "intensity": 0.88,
                    "gajju": {"x0": 480, "x1": 480, "y": 835, "facing": "right", "action": "listening_attentive", "emotion": "surprised"},
                    "chikki": {"x0": 800, "x1": 800, "y": 838, "facing": "right", "action": "listening_attentive", "emotion": "sad"},
                    "koko": {"x0": 1160, "x1": 1185, "y": 834, "facing": "left", "action": "looking_selfish", "emotion": "selfish"},
                    "text": (
                        "ఉహుఁ, కుదరదు! ఈ తియ్యని పండ్లన్నీ నాకే! నా కోసమే దాచుకుంటాను, మీరు వేరే చెట్టు చూసుకోండి!"
                        if is_te
                        else "No way! All these mangoes are mine! Every single one! Go find your own tree!"
                    ),
                },
                {
                    "line_id": "s3_l3",
                    "batch_group": "friends_pair_1",
                    "speaker_id": "gajju_elephant",
                    "emotion": "neutral",
                    "intensity": 0.74,
                    "gajju": {"x0": 480, "x1": 470, "y": 835, "facing": "right", "action": "nodding", "emotion": "sad"},
                    "chikki": {"x0": 800, "x1": 790, "y": 838, "facing": "right", "action": "listening_attentive", "emotion": "sad"},
                    "koko": {"x0": 1185, "x1": 1240, "y": 834, "facing": "right", "action": "plucking_mangoes", "emotion": "selfish"},
                    "text": (
                        "సరే కోకో, నీ ఇష్టం. కానీ జాగ్రత్త మిత్రమా, ఒక్కడే అన్ని మోయడం కష్టం అవుతుందేమో చూసుకో."
                        if is_te
                        else "Alright, Koko, if you wish. Just be careful climbing alone—those branches hold a heavy load."
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_04_koko_fails",
            "title": "కోకో పండ్లను జారవిడిచాడు" if is_te else "Too Many Mangoes, Big Tumble",
            "background_id": "enchanted_forest_clearing",
            "music_track": "light_suspense",
            "ambience_track": "gentle_wind_leaves",
            "tree_visible": True,
            "tree_pos": [1260, 848],
            "tree_state": "half_plucked",
            "ground_mangoes": 5,
            "pre_pause_s": 0.8,
            "post_pause_s": 1.6,
            "camera": {"zoom": 1.06, "pan_x": -45.0, "pan_y": -10.0},
            "dialogue": [
                {
                    "line_id": "s4_l1",
                    "batch_group": "narrator",
                    "speaker_id": "narrator",
                    "emotion": "curious",
                    "intensity": 0.78,
                    "gajju": {"x0": 320, "x1": 320, "y": 835, "facing": "right", "action": "listening_attentive", "emotion": "neutral", "visible": False},
                    "chikki": {"x0": 420, "x1": 420, "y": 838, "facing": "right", "action": "listening_attentive", "emotion": "neutral", "visible": False},
                    "koko": {"x0": 1150, "x1": 1120, "y": 605, "facing": "right", "action": "plucking_mangoes", "emotion": "excited"},
                    "sfx": "branch_movement",
                    "text": (
                        "కోకో ఎవ్వరికీ దక్కకూడదని ఆశతో ఒకేసారి చాలా మామిడి పండ్లు కోయడం మొదలుపెట్టాడు."
                        if is_te
                        else "Determined to keep every fruit, Koko scrambled high and stuffed his arms with far too many mangoes."
                    ),
                },
                {
                    "line_id": "s4_l2",
                    "batch_group": "koko_worried",
                    "speaker_id": "koko_monkey",
                    "emotion": "scared",
                    "intensity": 0.88,
                    "gajju": {"x0": 320, "x1": 320, "y": 835, "facing": "right", "action": "listening_attentive", "emotion": "neutral", "visible": False},
                    "chikki": {"x0": 420, "x1": 420, "y": 838, "facing": "right", "action": "listening_attentive", "emotion": "neutral", "visible": False},
                    "koko": {"x0": 1120, "x1": 960, "y": 834, "facing": "left", "action": "looking_worried", "emotion": "scared"},
                    "sfx": "soft_object_drop",
                    "tree_state_override": "few_left",
                    "text": (
                        "అయ్యయ్యో! ఇవి చాలా బరువుగా ఉన్నాయి! నా చేతులు జారిపోతున్నాయి... పడిపోతున్నా!"
                        if is_te
                        else "Whoa—oops! They are too heavy! Watch out—all my mangoes are slipping and tumbling down!"
                    ),
                },
                {
                    "line_id": "s4_l3",
                    "batch_group": "koko_worried",
                    "speaker_id": "koko_monkey",
                    "emotion": "sad",
                    "intensity": 0.80,
                    "gajju": {"x0": 320, "x1": 320, "y": 835, "facing": "right", "action": "listening_attentive", "emotion": "neutral", "visible": False},
                    "chikki": {"x0": 420, "x1": 420, "y": 838, "facing": "right", "action": "listening_attentive", "emotion": "neutral", "visible": False},
                    "koko": {"x0": 960, "x1": 980, "y": 834, "facing": "left", "action": "looking_worried", "emotion": "sad"},
                    "text": (
                        "అయ్యో, మామిడి పండ్లన్నీ నేల మీద చెల్లాచెదురుగా పడిపోయాయి! నేను ఒంటరిగా వీటన్నింటినీ ఎలా ఎత్తగలను?"
                        if is_te
                        else "Oh no! The ripe mangoes rolled everywhere across the grass! I can never gather all of these by myself!"
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_05_friends_help",
            "title": "గజ్జు, చిక్కీ సాయం చేశారు" if is_te else "Gajju and Chikki Rush to Help",
            "background_id": "enchanted_forest_clearing",
            "music_track": "happy_forest_morning",
            "ambience_track": "peaceful_forest",
            "tree_visible": True,
            "tree_pos": [1320, 848],
            "tree_state": "few_left",
            "ground_mangoes": 5,
            "pre_pause_s": 0.8,
            "post_pause_s": 1.2,
            "camera": {"zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0},
            "dialogue": [
                {
                    "line_id": "s5_l1",
                    "batch_group": "friends_pair_2",
                    "speaker_id": "gajju_elephant",
                    "emotion": "happy",
                    "intensity": 0.78,
                    "gajju": {"x0": 360, "x1": 520, "y": 835, "facing": "right", "action": "trunk_lifting_mangoes", "emotion": "happy"},
                    "chikki": {"x0": 1060, "x1": 930, "y": 838, "facing": "left", "action": "gathering_mangoes", "emotion": "happy"},
                    "koko": {"x0": 1160, "x1": 1140, "y": 834, "facing": "left", "action": "listening_attentive", "emotion": "surprised"},
                    "text": (
                        "బాధపడకు కోకో! మేము ఇంకా ఇక్కడే ఉన్నాము. నా తొండంతో ఈ పండ్లన్నింటినీ జాగ్రత్తగా ఏరి పెడతాను!"
                        if is_te
                        else "Do not worry, Koko! Friends always help friends—let my strong trunk lift these golden mangoes gently!"
                    ),
                },
                {
                    "line_id": "s5_l2",
                    "batch_group": "friends_pair_2",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "happy",
                    "intensity": 0.85,
                    "gajju": {"x0": 520, "x1": 520, "y": 835, "facing": "right", "action": "nodding", "emotion": "happy"},
                    "chikki": {"x0": 930, "x1": 890, "y": 838, "facing": "left", "action": "gathering_mangoes", "emotion": "happy"},
                    "koko": {"x0": 1140, "x1": 1120, "y": 834, "facing": "left", "action": "listening_attentive", "emotion": "surprised"},
                    "sfx": "squirrel_footsteps",
                    "text": (
                        "నేను కూడా ఇక్కడున్న చిట్టి మామిడి పండ్లన్నీ త్వరగా తీసుకొస్తాను! మనమంతా కలిసి చేస్తే ఇది చాలా సులువు!"
                        if is_te
                        else "I will hop right over and gather the mangoes in the grass! Working together makes every big job light and cheerful!"
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_06_koko_apologizes",
            "title": "కోకో క్షమాపణ కోరాడు" if is_te else "Koko's Heartfelt Apology",
            "background_id": "enchanted_forest_clearing",
            "music_track": "gentle_sadness",
            "ambience_track": "peaceful_forest",
            "tree_visible": True,
            "tree_pos": [1320, 848],
            "tree_state": "few_left",
            "ground_mangoes": 3,
            "pre_pause_s": 0.9,
            "post_pause_s": 1.3,
            "camera": {"zoom": 1.05, "pan_x": 0.0, "pan_y": -6.0},
            "dialogue": [
                {
                    "line_id": "s6_l1",
                    "batch_group": "koko_worried",
                    "speaker_id": "koko_monkey",
                    "emotion": "sad",
                    "intensity": 0.82,
                    "gajju": {"x0": 520, "x1": 520, "y": 835, "facing": "right", "action": "nodding", "emotion": "neutral"},
                    "chikki": {"x0": 820, "x1": 820, "y": 838, "facing": "right", "action": "smiling", "emotion": "happy"},
                    "koko": {"x0": 1120, "x1": 1060, "y": 834, "facing": "left", "action": "apologizing", "emotion": "sad"},
                    "text": (
                        "గజ్జూ, చిక్కీ... నన్ను క్షమించండి! నేను స్వార్థంగా ప్రవర్తించినా మీరు నాకు ఎంతో ప్రేమతో సాయం చేశారు."
                        if is_te
                        else "Gajju, Chikki... I am truly sorry. I acted selfishly earlier, yet both of you helped me with such kind hearts."
                    ),
                },
                {
                    "line_id": "s6_l2",
                    "batch_group": "koko_worried",
                    "speaker_id": "koko_monkey",
                    "emotion": "happy",
                    "intensity": 0.78,
                    "gajju": {"x0": 520, "x1": 520, "y": 835, "facing": "right", "action": "nodding", "emotion": "happy"},
                    "chikki": {"x0": 820, "x1": 820, "y": 838, "facing": "right", "action": "smiling", "emotion": "happy"},
                    "koko": {"x0": 1060, "x1": 1040, "y": 834, "facing": "left", "action": "apologizing", "emotion": "happy"},
                    "text": (
                        "ఇప్పటి నుండి నేను మాట ఇస్తున్నాను—నాకు దొరికిన ప్రతి మంచి వస్తువునూ మీతో ఆనందంగా పంచుకుంటాను!"
                        if is_te
                        else "I make a promise today: from now on, I will always share every sweet treat with my dear friends!"
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_07_sharing_happily",
            "title": "ముగ్గురూ ఆనందంగా పంచుకున్నారు" if is_te else "Sharing Sweet Mangoes Together",
            "background_id": "enchanted_forest_clearing",
            "music_track": "friendship_happy_ending",
            "ambience_track": "forest_garden_ambience",
            "tree_visible": True,
            "tree_pos": [1340, 848],
            "tree_state": "few_left",
            "ground_mangoes": 3,
            "pre_pause_s": 0.9,
            "post_pause_s": 1.3,
            "camera": {"zoom": 1.03, "pan_x": 0.0, "pan_y": -10.0},
            "dialogue": [
                {
                    "line_id": "s7_l1",
                    "batch_group": "friends_pair_2",
                    "speaker_id": "gajju_elephant",
                    "emotion": "happy",
                    "intensity": 0.80,
                    "gajju": {"x0": 500, "x1": 510, "y": 835, "facing": "right", "action": "sitting", "emotion": "happy"},
                    "chikki": {"x0": 800, "x1": 800, "y": 838, "facing": "right", "action": "sitting", "emotion": "happy"},
                    "koko": {"x0": 1060, "x1": 1040, "y": 834, "facing": "left", "action": "sitting", "emotion": "happy"},
                    "sfx": "happy_achievement_effect",
                    "text": (
                        "భలే కోకో! చల్లని చెట్టు నీడలో మనమంతా కలిసి కూర్చుని తింటుంటే ఈ మామిడి పండ్లు రెట్టింపు తియ్యగా ఉన్నాయి!"
                        if is_te
                        else "Welcome back, friend Koko! Sitting side by side in the shade makes these golden mangoes taste twice as sweet!"
                    ),
                },
                {
                    "line_id": "s7_l2",
                    "batch_group": "friends_pair_2",
                    "speaker_id": "chikki_squirrel",
                    "emotion": "excited",
                    "intensity": 0.86,
                    "gajju": {"x0": 510, "x1": 510, "y": 835, "facing": "right", "action": "sitting", "emotion": "happy"},
                    "chikki": {"x0": 800, "x1": 800, "y": 838, "facing": "right", "action": "smiling", "emotion": "excited"},
                    "koko": {"x0": 1040, "x1": 1040, "y": 834, "facing": "left", "action": "smiling", "emotion": "happy"},
                    "text": (
                        "నిజమే గజ్జూ! ఒక్కరే తిన్నప్పుడు కన్నా స్నేహితులతో పంచుకున్నప్పుడే మనసు నిండా నిజమైన సంతోషం ఉంటుంది!"
                        if is_te
                        else "Yes! A feast eaten alone disappears fast, but a feast shared with friends fills the whole forest with laughter!"
                    ),
                },
            ],
        },
        {
            "scene_id": "scene_08_moral_ending",
            "title": "కథ నీతి: పంచుకుంటే ఆనందం పెరుగుతుంది" if is_te else "Moral: Happiness Grows When We Share",
            "background_id": "enchanted_forest_clearing",
            "music_track": "friendship_happy_ending",
            "ambience_track": "peaceful_forest",
            "tree_visible": True,
            "tree_pos": [1340, 848],
            "tree_state": "few_left",
            "ground_mangoes": 3,
            "pre_pause_s": 0.9,
            "post_pause_s": 2.2,
            "camera": {"zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0},
            "dialogue": [
                {
                    "line_id": "s8_l1",
                    "batch_group": "narrator",
                    "speaker_id": "narrator",
                    "emotion": "happy",
                    "intensity": 0.78,
                    "gajju": {"x0": 510, "x1": 510, "y": 835, "facing": "right", "action": "sitting", "emotion": "happy"},
                    "chikki": {"x0": 800, "x1": 800, "y": 838, "facing": "right", "action": "smiling", "emotion": "happy"},
                    "koko": {"x0": 1040, "x1": 1040, "y": 834, "facing": "left", "action": "smiling", "emotion": "happy"},
                    "sfx": "flower_restoration_chime",
                    "text": (
                        "ఆ రోజు కోకో ఒక అందమైన జీవిత సత్యాన్ని నేర్చుకున్నాడు: మనం మన వద్ద ఉన్నదాన్ని ప్రేమతో పంచుకున్నప్పుడే, నిజమైన ఆనందం మరింతగా పెరుగుతుంది!"
                        if is_te
                        else "That sunny afternoon, little Koko kept his promise and learned the sweetest lesson of all: true happiness grows brighter whenever we share with friends."
                    ),
                },
            ],
        },
    ]

    # Validate directional facing invariant across every dialogue beat automatically
    for sc in scenes:
        for dl in sc["dialogue"]:
            vis = {}
            for cid, sk in (("gajju_elephant", "gajju"), ("chikki_squirrel", "chikki"), ("koko_monkey", "koko")):
                c = dl[sk]
                if c.get("visible", True):
                    vis[cid] = c
            spk = dl["speaker_id"]
            if spk in vis:
                others = [v["x1"] for k, v in vis.items() if k != spk]
                if others:
                    allow_away = spk == "koko_monkey" and sc["scene_id"] in ("scene_02_koko_finds_tree", "scene_04_koko_fails")
                    any_ok = any(
                        validate_speaker_facing(
                            speaker_id=spk,
                            speaker_x=vis[spk]["x1"],
                            facing_direction=vis[spk]["facing"],
                            partner_x=px,
                            allow_away=allow_away,
                        )["ok"]
                        for px in others
                    )
                    if not any_ok:
                        raise ValueError(
                            f"{sc['scene_id']}:{dl['line_id']}: {spk} at x={vis[spk]['x1']} facing {vis[spk]['facing']} away from all partners {others}"
                        )

    return {
        "story_id": "koko_and_the_mango_promise",
        "version": "1.0",
        "language": "te" if is_te else "en",
        "title": "కోకో మరియు మామిడి వాగ్దానం" if is_te else "Koko and the Mango Promise",
        "moral": (
            "పంచుకున్నప్పుడే నిజమైన ఆనందం పెరుగుతుంది."
            if is_te
            else "Happiness grows when we share."
        ),
        "tts_provider": "google_gemini_tts",
        "voices": KOKO_VOICES,
        "target_duration_seconds": {"min": 180.0, "max": 240.0, "hard_cap": 300.0},
        "scenes": scenes,
    }


def save_koko_blueprints() -> dict[str, str]:
    """Validate and save EN & TE blueprints to stories/panchatantra_v2/koko_and_the_mango_promise/."""
    KOKO_STORY_DIR.mkdir(parents=True, exist_ok=True)
    out = {}
    for lang in ("en", "te"):
        bp = build_koko_story_blueprint(lang)
        p = KOKO_STORY_DIR / f"story_blueprint_{lang}.json"
        p.write_text(json.dumps(bp, indent=2, ensure_ascii=False), encoding="utf-8")
        out[lang] = str(p.relative_to(ROOT_DIR)).replace("\\", "/")
    return out


if __name__ == "__main__":
    print(json.dumps(save_koko_blueprints(), indent=2))
