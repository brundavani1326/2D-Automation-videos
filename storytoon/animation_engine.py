"""Unified multilingual scene animation engine."""

import argparse
import json
import math

from pathlib import Path

from storytoon.idle_animation import get_idle_state

from storytoon.blink_animation import (
    get_blink_schedule,
    get_eye_openness,
)

from storytoon.gesture_animation import (
    get_gesture_state,
    select_gesture,
)

from storytoon.locomotion_animation import (
    get_motion_state,
)

from storytoon.body_animation import (
    get_body_state,
    select_body_action,
)

from storytoon.prop_animation import (
    get_prop_state,
    PROP_MOTIONS,
)

from storytoon.prop_engine import get_scene_props

ROOT = Path(__file__).resolve().parent.parent

OUTPUT = ROOT / "output"

TIMELINE_DIR = (
    OUTPUT / "animation" / "timelines"
)

AUDIO_TIMING_DIR = (
    OUTPUT / "audio" / "timing"
)

LIMBS = (
    "left_arm",
    "right_arm",
    "left_leg",
    "right_leg",
)


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8-sig")
    )


def load_inputs(language):

    if language not in ("en", "te"):
        raise ValueError("Unsupported language")

    story_file = (
        "resolved_scenes.json"
        if language == "en"
        else "resolved_scenes_te.json"
    )

    story = read_json(
        OUTPUT / story_file
    )

    timing = read_json(
        AUDIO_TIMING_DIR
        / f"timeline_{language}.json"
    )

    lip_sync = read_json(
        TIMELINE_DIR
        / f"lip_sync_{language}.json"
    )

    audio = read_json(
        OUTPUT / "audio" / "scenes" / language
        / "scene_audio_manifest.json"
    )

    for manifest in (timing, lip_sync, audio):

        if manifest["language"] != language:
            raise ValueError("Language mismatch")

    if timing["fps"] != lip_sync["fps"]:
        raise ValueError("FPS mismatch")

    if len(story["scenes"]) != len(timing["scenes"]):
        raise ValueError("Scene count mismatch")

    return story, timing, lip_sync, audio


def build_speech_lookup(lip_scene, duration_frames):

    lookup = {}

    for dialogue in lip_scene["dialogues"]:

        speaker = dialogue["speaker_id"]

        start = dialogue["start_frame"]
        end = dialogue["end_frame"]

        if not 0 <= start < end <= duration_frames:
            raise ValueError("Invalid speech timing")

        frames = dialogue["mouth_frames"]

        if len(frames) != end - start:
            raise ValueError("Mouth frame count mismatch")

        for index, mouth in enumerate(frames):

            frame = start + index

            if frame in lookup:
                raise ValueError("Overlapping dialogue")

            lookup[frame] = {
                "speaker_id": speaker,
                "speaker_name": dialogue["speaker_name"],
                "text": dialogue["text"],
                "openness": mouth["openness"],
                "mouth_shape": mouth["mouth_shape"],
            }

    return lookup


def get_character_state(
    character,
    time_seconds,
    speech,
    blink_events,
):

    character_id = character["character_id"]

    action = character.get(
        "action", "standing"
    )

    emotion = character.get(
        "emotion", "neutral"
    )

    speaking = (
        speech is not None
        and speech["speaker_id"] == character_id
    )

    idle = get_idle_state(
        character_id,
        time_seconds
    )

    eye_openness = get_eye_openness(
        time_seconds,
        blink_events
    )

    state = {
        "character_id": character_id,
        "position": character["position"],
        "action": action,
        "emotion": emotion,
        "speaking": speaking,
        "eye_openness": eye_openness,
        "mouth_openness": (
            speech["openness"]
            if speaking else 0.0
        ),
        "mouth_shape": (
            speech["mouth_shape"]
            if speaking else "closed"
        ),
        "translate_x": idle["translate_x"],
        "translate_y": 0.0,
        "scale_x": idle["scale_x"],
        "scale_y": idle["scale_y"],
        "left_arm": 0.0,
        "right_arm": 0.0,
        "left_leg": 0.0,
        "right_leg": 0.0,
    }

    # Point toward the approximate scene center.
    direction = (
        -1 if character["position"] == "right"
        else 1
    )

    # Locomotion has priority over ordinary gestures.
    if action in ("walking", "running"):

        motion = get_motion_state(
            action,
            time_seconds,
            direction=direction,
        )

        for part in LIMBS:
            state[part] = motion[part]

        state["translate_y"] += motion["body_y"]

        state["motion_type"] = action

        # Walk in place for now.
        # Scene-specific travel will be added later.

    else:

        body_action = select_body_action(
            action,
            emotion
        )

        # Explicit story gestures take priority
        # over emotion-based full-body reactions.
        if action in (
            "pointing",
            "waving",
            "thinking",
            "talking",
        ):
            body_action = "standing"

        body = get_body_state(
            body_action,
            time_seconds
        )

        state["translate_y"] += body["body_y"]

        state["scale_x"] *= body["scale_x"]
        state["scale_y"] *= body["scale_y"]

        for part in LIMBS:
            state[part] = body[part]

        # Preserve jumping and sitting poses.
        if body_action in (
            "jumping",
            "sitting",
            "excited",
            "surprised",
        ):

            state["motion_type"] = body_action

        else:

            effective_action = action

            # Avoid continuously talking gestures
            # when a character has no active speech.
            if action == "talking" and not speaking:
                effective_action = "standing"

            gesture = select_gesture(
                effective_action,
                emotion,
                speaking=speaking,
            )

            movement = get_gesture_state(
                gesture,
                time_seconds,
                direction=direction,
            )

            state["left_arm"] = movement["left_arm"]
            state["right_arm"] = movement["right_arm"]

            state["motion_type"] = gesture

    for key, value in state.items():

        if isinstance(value, float):

            if not math.isfinite(value):
                raise ValueError(
                    f"Invalid animation value: {key}"
                )

            state[key] = round(value, 5)

    return state


def get_animated_props(props, time_seconds):

    results = []

    for prop in props:

        prop_id = prop.get("prop_id") or prop.get("id")

        if not prop_id:
            raise ValueError(
                f"Prop ID missing: {prop}"
            )

        # Unknown animation types remain static.
        if prop_id in PROP_MOTIONS:

            motion = get_prop_state(
                prop_id,
                time_seconds
            )

        else:

            motion = {
                "rotation": 0.0,
                "translate_x": 0.0,
                "translate_y": 0.0,
                "glow": 0.0,
            }

        results.append({
            "prop_id": prop_id,
            **motion,
        })

    return results


def animate_scene(
    scene,
    timing,
    lip_scene,
    audio,
    title,
    fps,
):

    number = scene["scene_number"]

    frame_count = timing["duration_frames"]

    if frame_count <= 0:
        raise ValueError("Invalid scene duration")

    if lip_scene["duration_frames"] != frame_count:
        raise ValueError("Lip-sync duration mismatch")

    if audio["duration_frames"] != frame_count:
        raise ValueError("Scene audio duration mismatch")

    audio_path = ROOT / audio["audio_path"]

    if not audio_path.is_file():
        raise FileNotFoundError(audio_path)

    character_ids = [
        character["character_id"]
        for character in scene["characters"]
    ]

    if len(character_ids) != len(set(character_ids)):
        raise ValueError("Duplicate character IDs")

    speech_lookup = build_speech_lookup(
        lip_scene,
        frame_count
    )

    for speech in speech_lookup.values():

        if speech["speaker_id"] not in character_ids:
            raise ValueError(
                "Speaking character missing from scene"
            )

    blink_schedules = {}

    for character_id in character_ids:

        blink_schedules[character_id] = (
            get_blink_schedule(
                character_id,
                frame_count / fps,
                seed=42 + number,
            )
        )

    props = get_scene_props(
        scene,
        story_title=title
    )

    result = {
        "scene_number": number,
        "background_id": scene["background_id"],
        "background_asset": scene.get("background_asset"),
        "audio_path": audio["audio_path"],
        "duration_frames": frame_count,
        "duration_seconds": frame_count / fps,
        "global_start_frame": timing["global_start_frame"],
        "characters": scene["characters"],
        "props": props,
        "frames": [],
    }

    for frame in range(frame_count):

        time_seconds = frame / fps

        speech = speech_lookup.get(frame)

        characters = []

        for character in scene["characters"]:

            character_id = character["character_id"]

            state = get_character_state(
                character,
                time_seconds,
                speech,
                blink_schedules[character_id],
            )

            characters.append(state)

        result["frames"].append({
            "frame": frame,
            "global_frame": (
                timing["global_start_frame"] + frame
            ),
            "time_seconds": round(time_seconds, 6),
            "characters": characters,
            "props": get_animated_props(
                props,
                time_seconds
            ),
            "subtitle": (
                {
                    "speaker_id": speech["speaker_id"],
                    "speaker_name": speech["speaker_name"],
                    "text": speech["text"],
                }
                if speech else None
            ),
        })

    return result


def generate_animation(language):

    story, timing, lip_sync, audio = (
        load_inputs(language)
    )

    fps = timing["fps"]

    timing_map = {
        scene["scene_number"]: scene
        for scene in timing["scenes"]
    }

    lip_map = {
        scene["scene_number"]: scene
        for scene in lip_sync["scenes"]
    }

    audio_map = {
        scene["scene_number"]: scene
        for scene in audio["scenes"]
    }

    result = {
        "title": story["title"],
        "language": language,
        "fps": fps,
        "resolution": {
            "width": 1920,
            "height": 1080,
        },
        "scenes": [],
    }

    total_frames = 0
    total_character_states = 0
    total_prop_states = 0

    for scene in story["scenes"]:

        number = scene["scene_number"]

        print(f"\n[ANIMATING SCENE {number}]")

        animated = animate_scene(
            scene,
            timing_map[number],
            lip_map[number],
            audio_map[number],
            story["title"],
            fps,
        )

        frame_count = animated["duration_frames"]

        result["scenes"].append(animated)

        total_frames += frame_count

        total_character_states += (
            frame_count * len(scene["characters"])
        )

        total_prop_states += (
            frame_count * len(animated["props"])
        )

        print(
            f"[OK] Characters: "
            f"{len(scene['characters'])}"
        )

        print(
            f"[OK] Props: {len(animated['props'])}"
        )

        print(f"[OK] Frames: {frame_count}")

        print(
            f"[OK] Duration: "
            f"{frame_count / fps:.3f}s"
        )

    if total_frames != timing["total_frames"]:
        raise ValueError("Total frame count mismatch")

    result["total_scenes"] = len(result["scenes"])
    result["total_frames"] = total_frames
    result["total_duration_seconds"] = total_frames / fps
    result["total_character_states"] = total_character_states
    result["total_prop_states"] = total_prop_states

    TIMELINE_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = (
        TIMELINE_DIR
        / f"animation_{language}.json"
    )

    destination.write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 45)
    print("UNIFIED ANIMATION SUMMARY")
    print("=" * 45)

    print(f"Language: {language.upper()}")
    print(f"Scenes: {result['total_scenes']}")
    print(f"Frame rate: {fps}")
    print(f"Total frames: {total_frames}")
    print(f"Character states: {total_character_states}")
    print(f"Prop states: {total_prop_states}")
    print(f"Duration: {total_frames / fps:.3f}s")
    print(f"Output: {destination}")

    print("[SUCCESS] Unified animation generated")

    return result


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--language",
        choices=["en", "te", "all"],
        default="all",
    )

    args = parser.parse_args()

    languages = (
        ("en", "te")
        if args.language == "all"
        else (args.language,)
    )

    for language in languages:
        generate_animation(language)
