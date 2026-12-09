"""Synchronized emotional voice, lip-sync, expression, and multi-character animation engine."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import wave
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

import imageio_ffmpeg
from mutagen.mp3 import MP3

from storytoon.animal_expressions import _mouth_svg_elements
from storytoon.animal_rig import AnimalCharacterRig
from storytoon.animal_rig_schema import STANDARD_ANIMAL_EMOTIONS, STANDARD_MOUTH_SHAPES
from storytoon.animal_voices import _synthesize_one, diagnose_edge_tts_connectivity
from storytoon.audio_mixer import CHANNELS, SAMPLE_RATE, SAMPLE_WIDTH, decode_audio
from storytoon.emotion_engine import (
    resolve_character_animation_plan,
    resolve_emotional_voice_params,
    shape_emotional_text,
)
from storytoon.lip_sync import analyze_audio

ROOT = Path(__file__).resolve().parent.parent
THEME_DIR = ROOT / "assets" / "themes" / "panchatantra"
CHARS_DIR = THEME_DIR / "characters"
PREVIEWS_DIR = THEME_DIR / "previews"
EMOTIONAL_AUDIO_DIR = THEME_DIR / "audio" / "emotional_showcase"
CONV_AUDIO_DIR = THEME_DIR / "audio" / "conversations"
CONV_MANIFEST_DIR = THEME_DIR / "metadata" / "conversations"
STUDIO_HTML_PATH = PREVIEWS_DIR / "emotional_voice_animation_studio.html"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

EMOTIONAL_SHOWCASE_LINES: dict[str, dict[str, dict[str, str]]] = {
    "gajju_elephant": {
        "en": {
            "excited": "Hurray! Look at all the golden blossoms shining across the river, let us celebrate together!",
            "sad": "Oh dear... the tiny lotus bud looks hurt in the mud, we must handle it gently.",
            "angry": "Stop right there, little fox. Knocking down nests is wrong and hurts our forest friends.",
        },
        "te": {
            "excited": "భలే భలే! వాగు పక్కన బంగారు పూలు ఎంత బాగా మెరుస్తున్నాయో చూడు, అందరం సంతోషిద్దాం!",
            "sad": "అయ్యో పాపం... ఆ చిన్న తామర మొగ్గ బురదలో వాడిపోయింది, మనం దానిని మెల్లగా కాపాడదాం.",
            "angry": "ఇక్కడే ఆగు నేస్తం. గూళ్ళను కూల్చడం తప్పు, మన అడవి మిత్రులను బాధించకూడదు.",
        },
    },
    "chikki_squirrel": {
        "en": {
            "excited": "Woohoo! I found three sparkling acorns right under the rainbow branch, come look now!",
            "sad": "Oh no... my little leaf boat drifted away down the stream, what should I do now?",
            "angry": "Hey! Leave those berries alone right now, we saved them kindly for the baby sparrows!",
        },
        "te": {
            "excited": "యాహూ! ఆ కొమ్మ కింద మెరిసే విత్తనాలు దొరికాయి గజ్జూ, త్వరగా వచ్చి చూడు!",
            "sad": "అయ్యో... నా చిన్న ఆకు పడవ నీటిలో కొట్టుకుపోయింది, ఇప్పుడేం చేయాలి గజ్జూ?",
            "angry": "ఆగండి! ఆ పండ్లను ముట్టుకోవద్దు, వాటిని చిన్న పిచ్చుకల కోసం దాచి ఉంచాము.",
        },
    },
    "narrator": {
        "en": {
            "excited": "What a joyful cheer echoed through the emerald canopy as every forest friend began to dance!",
            "sad": "Softly fell the evening rain... leaving young Gajju quiet and worried beside the mossy bank.",
            "angry": "Enough, boomed wise Gajju firmly, stepping forward so no small creature would be mistreated again.",
        },
        "te": {
            "excited": "అడవి అంతా సంతోషంతో మారుమోగిపోయింది, మిత్రులంతా కలిసి ఆనందంగా నృత్యం చేశారు!",
            "sad": "సాయంత్రం వాన మెల్లగా కురుస్తుండగా... గజ్జూ వాగు ఒడ్డున దిగులుగా కూర్చున్నాడు.",
            "angry": "ఇక ఆపండి అని గజ్జూ గంభీరంగా చెప్పాడు, చిన్న ప్రాణులకు ఎప్పుడూ అన్యాయం జరగకూడదు.",
        },
    },
}

DEFAULT_CONVERSATIONS: dict[str, list[dict[str, Any]]] = {
    "en": [
        {
            "turn": 1,
            "speaker": "narrator",
            "listener": "gajju_elephant",
            "emotion": "curious",
            "intensity": 0.85,
            "text": "Deep inside the sunlit grove, what sparkling secret did Chikki just discover near the water?",
        },
        {
            "turn": 2,
            "speaker": "chikki_squirrel",
            "listener": "gajju_elephant",
            "emotion": "excited",
            "intensity": 0.95,
            "text": "Woohoo, Gajju! Come quickly! Glowing fireflies are dancing right over the crystal stream!",
        },
        {
            "turn": 3,
            "speaker": "gajju_elephant",
            "listener": "chikki_squirrel",
            "emotion": "sad",
            "intensity": 0.90,
            "text": "Wait, Chikki... look gently beneath that stone, a tiny lotus stem is trapped and bending low.",
        },
        {
            "turn": 4,
            "speaker": "chikki_squirrel",
            "listener": "gajju_elephant",
            "emotion": "angry",
            "intensity": 0.85,
            "text": "Hey! Throwing heavy pebbles into the lotus pool is careless. Nobody should harm our pond!",
        },
        {
            "turn": 5,
            "speaker": "gajju_elephant",
            "listener": "chikki_squirrel",
            "emotion": "happy",
            "intensity": 0.95,
            "text": "There we go! Together we lifted the stone cleanly. Look how brightly the pond smiles now!",
        },
    ],
    "te": [
        {
            "turn": 1,
            "speaker": "narrator",
            "listener": "gajju_elephant",
            "emotion": "curious",
            "intensity": 0.85,
            "text": "ఎండలు నిండిన మర్రి అడవిలో, వాగు దగ్గర చిక్కీకి ఏ మెరిసే రహస్యం కనిపించిందో చూద్దామా?",
        },
        {
            "turn": 2,
            "speaker": "chikki_squirrel",
            "listener": "gajju_elephant",
            "emotion": "excited",
            "intensity": 0.95,
            "text": "భలే గజ్జూ! త్వరగా చూడు! వాగు మీద మిణుగురు పురుగులు ఎంత అందంగా నాట్యం చేస్తున్నాయో!",
        },
        {
            "turn": 3,
            "speaker": "gajju_elephant",
            "listener": "chikki_squirrel",
            "emotion": "sad",
            "intensity": 0.90,
            "text": "ఆగు చిక్కీ... ఆ రాయి కింద చూడు, ఒక చిన్న తామర మొగ్గ నలిగిపోయి బాధపడుతోంది.",
        },
        {
            "turn": 4,
            "speaker": "chikki_squirrel",
            "listener": "gajju_elephant",
            "emotion": "angry",
            "intensity": 0.85,
            "text": "ఇది తప్పు! చెరువులో పెద్ద రాళ్ళు వేసి పూలను పాడుచేయకూడదు, మనమంతా ప్రకృతిని కాపాడాలి.",
        },
        {
            "turn": 5,
            "speaker": "gajju_elephant",
            "listener": "chikki_squirrel",
            "emotion": "happy",
            "intensity": 0.95,
            "text": "ఇదిగో మన ఇద్దరి స్నేహంతో రాయిని మెల్లగా పక్కకు తీశాం. చూడు తామర పూలు ఎలా నవ్వుతున్నాయో!",
        },
    ],
}


def build_conversation_timeline(
    turns: list[dict[str, Any]],
    language: str,
    audio_paths: list[Path],
    *,
    fps: int = 30,
    mixed_audio_out: Path | None = None,
) -> dict[str, Any]:
    """Assemble sample-accurate conversation audio, RMS lip-sync, and multi-character timelines."""
    if len(turns) != len(audio_paths):
        raise ValueError("turns and audio_paths must have identical lengths")

    pcm_chunks: list[bytes] = []
    timeline_turns: list[dict[str, Any]] = []
    viseme_frames: list[dict[str, Any]] = []
    cursor_samples = 0

    for idx, (turn, a_path) in enumerate(zip(turns, audio_paths)):
        speaker = str(turn["speaker"])
        listener = str(turn.get("listener", "chikki_squirrel" if speaker == "gajju_elephant" else "gajju_elephant"))
        emotion = str(turn.get("emotion", "neutral"))
        intensity = float(turn.get("intensity", 0.85))
        text = str(turn["text"])

        v_params = resolve_emotional_voice_params(speaker, language, emotion, intensity)
        sp_plan = resolve_character_animation_plan(speaker, emotion, intensity, is_speaking=True)
        ls_plan = resolve_character_animation_plan(listener, emotion, intensity, is_speaking=False)

        pcm = decode_audio(a_path)
        n_samples = len(pcm) // SAMPLE_WIDTH
        dur_sec = round(n_samples / SAMPLE_RATE, 6)
        start_sec = round(cursor_samples / SAMPLE_RATE, 6)
        end_sec = round((cursor_samples + n_samples) / SAMPLE_RATE, 6)

        start_frame = round(start_sec * fps)
        expected_frames = max(1, round(dur_sec * fps))
        lip_states = analyze_audio(a_path, fps=fps, frame_count=expected_frames)
        for st in lip_states:
            viseme_frames.append(
                {
                    "frame": start_frame + st["frame"],
                    "time": round(start_sec + st["time_seconds"], 4),
                    "speaker": speaker,
                    "viseme": st["mouth_shape"],
                    "openness": st["openness"],
                }
            )

        pcm_chunks.append(pcm)
        cursor_samples += n_samples

        pause_sec = v_params["pause_seconds"] if idx < len(turns) - 1 else 0.35
        pause_samples = round(pause_sec * SAMPLE_RATE)
        pcm_chunks.append(b"\x00\x00" * pause_samples)
        cursor_samples += pause_samples

        timeline_turns.append(
            {
                "turn": int(turn.get("turn", idx + 1)),
                "speaker": speaker,
                "listener": listener,
                "emotion": emotion,
                "intensity": round(intensity, 3),
                "text": text,
                "shaped_text": shape_emotional_text(text, language=language, emotion=emotion, intensity=intensity),
                "start_seconds": start_sec,
                "end_seconds": end_sec,
                "duration_seconds": dur_sec,
                "voice_params": v_params,
                "speaker_animation": sp_plan,
                "listener_animation": ls_plan,
                "lip_sync_frame_count": len(lip_states),
            }
        )

    total_seconds = round(cursor_samples / SAMPLE_RATE, 6)
    mixed_rel: str | None = None
    if mixed_audio_out is not None:
        mixed_audio_out.parent.mkdir(parents=True, exist_ok=True)
        tmp_wav = mixed_audio_out.with_suffix(".tmp.wav")
        with wave.open(str(tmp_wav), "wb") as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(SAMPLE_WIDTH)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(b"".join(pcm_chunks))
        tmp_mp3 = mixed_audio_out.with_suffix(".tmp.mp3")
        subprocess.run(
            [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_wav), "-c:a", "libmp3lame", "-q:a", "3", str(tmp_mp3)],
            check=True,
        )
        tmp_wav.unlink(missing_ok=True)
        tmp_mp3.replace(mixed_audio_out)
        mixed_rel = os.path.relpath(mixed_audio_out, ROOT).replace(os.sep, "/")

    return {
        "theme_id": "panchatantra_enchanted_forest_v1",
        "language": language,
        "fps": fps,
        "total_duration_seconds": total_seconds,
        "mixed_audio_path": mixed_rel,
        "turns": timeline_turns,
        "lip_sync_frames": viseme_frames,
    }


def synthesize_emotional_showcase_and_conversations(
    *,
    attempt_online_tts: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Generate emotional voice showcase MP3s, EN/TE conversations, RMS lip-sync, and HTML studio."""
    EMOTIONAL_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    CONV_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    CONV_MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)

    diag = diagnose_edge_tts_connectivity() if attempt_online_tts else {
        "edge_tts_reachable": False,
        "ssl_verification_preserved": True,
        "blocker_category": "offline_skipped",
        "probe_error": "Online synthesis skipped",
        "_raw_voice_names": [],
    }
    diag.pop("_raw_voice_names", None)
    can_synth = attempt_online_tts and diag.get("edge_tts_reachable", False)

    showcase_entries: list[dict[str, Any]] = []
    conv_results: dict[str, Any] = {}

    async def _run() -> None:
        # 1. Synthesize focused emotional comparison clips (excited, sad, angry) + reuse neutral v1
        for char_id in ("gajju_elephant", "chikki_squirrel", "narrator"):
            for lang in ("en", "te"):
                # Neutral baseline reference from existing v1 audition
                base_params = resolve_emotional_voice_params(char_id, lang, "neutral", 1.0)
                neutral_rel = f"assets/themes/panchatantra/audio/voice_audition/{base_params['voice_profile_id']}.mp3"
                neutral_abs = ROOT / neutral_rel
                showcase_entries.append(
                    {
                        "sample_id": f"{char_id}_{lang}_neutral",
                        "character_id": char_id,
                        "language": lang,
                        "emotion": "neutral",
                        "intensity": 1.0,
                        "voice_params": base_params,
                        "text": "Baseline provisional Variation 1 sample.",
                        "audio_path": neutral_rel if neutral_abs.is_file() else None,
                        "duration_seconds": round(float(MP3(str(neutral_abs)).info.length), 3) if neutral_abs.is_file() else None,
                        "status": "reused_v1_baseline" if neutral_abs.is_file() else "missing",
                    }
                )

                for emotion in ("excited", "sad", "angry"):
                    raw_text = EMOTIONAL_SHOWCASE_LINES[char_id][lang][emotion]
                    params = resolve_emotional_voice_params(char_id, lang, emotion, 0.95)
                    shaped = shape_emotional_text(raw_text, language=lang, emotion=emotion, intensity=0.95)
                    out_mp3 = EMOTIONAL_AUDIO_DIR / f"{char_id}_{lang}_{emotion}.mp3"
                    rel_mp3 = out_mp3.relative_to(ROOT).as_posix()

                    if out_mp3.is_file() and out_mp3.stat().st_size >= 1024 and not force:
                        ok, dur, err = True, round(float(MP3(str(out_mp3)).info.length), 3), None
                    elif can_synth:
                        ok, dur, err = await _synthesize_one(
                            text=shaped,
                            voice_id=params["voice_id"],
                            rate=params["rate"],
                            pitch=params["pitch"],
                            volume=params["volume"],
                            out_path=out_mp3,
                        )
                    else:
                        ok, dur, err = False, None, diag.get("probe_error")

                    showcase_entries.append(
                        {
                            "sample_id": f"{char_id}_{lang}_{emotion}",
                            "character_id": char_id,
                            "language": lang,
                            "emotion": emotion,
                            "intensity": 0.95,
                            "voice_params": params,
                            "text": raw_text,
                            "shaped_text": shaped,
                            "audio_path": rel_mp3 if ok else None,
                            "duration_seconds": dur,
                            "status": "synthesized" if ok else "unavailable_offline",
                            "error": err,
                        }
                    )

        # 2. Synthesize EN and TE 5-turn multi-character conversations + audio-driven lip sync
        for lang in ("en", "te"):
            turns = DEFAULT_CONVERSATIONS[lang]
            turn_paths: list[Path] = []
            turn_ok = True
            for t_spec in turns:
                p = resolve_emotional_voice_params(
                    t_spec["speaker"], lang, t_spec["emotion"], t_spec["intensity"]
                )
                shaped = shape_emotional_text(
                    t_spec["text"], language=lang, emotion=t_spec["emotion"], intensity=t_spec["intensity"]
                )
                mp3_p = CONV_AUDIO_DIR / f"conv_{lang}_turn_{t_spec['turn']:02d}.mp3"
                if mp3_p.is_file() and mp3_p.stat().st_size >= 1024 and not force:
                    ok = True
                elif can_synth:
                    ok, _, _ = await _synthesize_one(
                        text=shaped,
                        voice_id=p["voice_id"],
                        rate=p["rate"],
                        pitch=p["pitch"],
                        volume=p["volume"],
                        out_path=mp3_p,
                    )
                else:
                    ok = False
                if ok and mp3_p.is_file():
                    turn_paths.append(mp3_p)
                else:
                    turn_ok = False
                    break

            if turn_ok and len(turn_paths) == len(turns):
                mixed_out = CONV_AUDIO_DIR / f"conversation_{lang}.mp3"
                tl = build_conversation_timeline(turns, lang, turn_paths, fps=30, mixed_audio_out=mixed_out)
                tl_path = CONV_MANIFEST_DIR / f"conversation_{lang}_timeline.json"
                tl_path.write_text(json.dumps(tl, indent=2, ensure_ascii=False), encoding="utf-8")
                conv_results[lang] = tl

    asyncio.run(_run())

    manifest = {
        "theme_id": "panchatantra_enchanted_forest_v1",
        "voice_approval_status": "pending_review",
        "connectivity": diag,
        "emotional_showcase": showcase_entries,
        "conversations": {
            lang: {
                "mixed_audio_path": tl["mixed_audio_path"],
                "total_duration_seconds": tl["total_duration_seconds"],
                "turn_count": len(tl["turns"]),
                "lip_sync_frame_count": len(tl["lip_sync_frames"]),
            }
            for lang, tl in conv_results.items()
        },
    }
    (CONV_MANIFEST_DIR / "emotional_showcase_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    build_emotional_studio_html(manifest, conv_results)
    return manifest


def _strip_xml_decl(svg_text: str) -> str:
    import re

    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def build_emotional_studio_html(
    manifest: dict[str, Any] | None = None,
    conv_timelines: dict[str, Any] | None = None,
) -> Path:
    """Build interactive emotional voice + multi-character synchronized conversation preview HTML."""
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    if manifest is None:
        manifest = json.loads(
            (CONV_MANIFEST_DIR / "emotional_showcase_manifest.json").read_text(encoding="utf-8")
        )
    if conv_timelines is None:
        conv_timelines = {}
        for lang in ("en", "te"):
            p = CONV_MANIFEST_DIR / f"conversation_{lang}_timeline.json"
            if p.is_file():
                conv_timelines[lang] = json.loads(p.read_text(encoding="utf-8"))

    # Prepare showcase relative URLs from previews/
    showcase_cards = []
    for item in manifest.get("emotional_showcase", []):
        copy_item = dict(item)
        ap = item.get("audio_path")
        copy_item["audio_rel"] = (
            os.path.relpath(ROOT / ap, PREVIEWS_DIR).replace(os.sep, "/") if ap else None
        )
        showcase_cards.append(copy_item)

    conv_payload = {}
    for lang, tl in conv_timelines.items():
        tl_copy = dict(tl)
        mp = tl.get("mixed_audio_path")
        tl_copy["audio_rel"] = (
            os.path.relpath(ROOT / mp, PREVIEWS_DIR).replace(os.sep, "/") if mp else None
        )
        enh_rel_p = ROOT / "assets" / "themes" / "panchatantra" / "audio" / "conversations" / f"conversation_{lang}_enhanced.mp3"
        tl_copy["enhanced_audio_rel"] = (
            os.path.relpath(enh_rel_p, PREVIEWS_DIR).replace(os.sep, "/") if enh_rel_p.is_file() else None
        )
        conv_payload[lang] = tl_copy

    from storytoon.panchatantra_prop_assets import load_prop_svg
    from storytoon.panchatantra_env_assets import render_env_asset_svg

    phase2c_media = {
        "music": {
            tid: os.path.relpath(
                ROOT / "assets" / "themes" / "panchatantra" / "music" / f"{tid}.mp3",
                PREVIEWS_DIR,
            ).replace(os.sep, "/")
            for tid in (
                "happy_forest_morning",
                "curious_adventure",
                "gentle_sadness",
                "light_suspense",
                "friendship_happy_ending",
            )
        },
        "ambience": {
            aid: os.path.relpath(
                ROOT / "assets" / "themes" / "panchatantra" / "audio" / "ambience" / f"{aid}.mp3",
                PREVIEWS_DIR,
            ).replace(os.sep, "/")
            for aid in (
                "forest_garden_ambience",
                "peaceful_forest",
                "flowing_river",
                "gentle_wind_leaves",
            )
        },
        "sfx": {
            sid: os.path.relpath(
                ROOT / "assets" / "themes" / "panchatantra" / "sound_effects" / f"{sid}.mp3",
                PREVIEWS_DIR,
            ).replace(os.sep, "/")
            for sid in (
                "magical_discovery_chime",
                "squirrel_jumping",
                "elephant_footsteps",
                "water_pouring",
                "flower_restoration_chime",
                "happy_achievement_effect",
            )
        },
        "prop_svgs": {
            "flower_healthy": _strip_xml_decl(load_prop_svg("colorful_flower_plant", "healthy")),
            "flower_damaged": _strip_xml_decl(load_prop_svg("colorful_flower_plant", "damaged")),
            "flower_restored": _strip_xml_decl(load_prop_svg("colorful_flower_plant", "restored")),
            "golden_seed_glowing": _strip_xml_decl(load_prop_svg("golden_seed", "glowing")),
            "watering_pot_standing": _strip_xml_decl(load_prop_svg("watering_pot", "standing")),
            "watering_pot_pouring": _strip_xml_decl(load_prop_svg("watering_pot", "pouring_water")),
            "forest_stone": _strip_xml_decl(load_prop_svg("forest_stone", "normal")),
        },
        "env_svgs": {
            "butterfly": _strip_xml_decl(render_env_asset_svg("butterfly")),
            "magical_sparkles": _strip_xml_decl(render_env_asset_svg("magical_sparkles")),
            "flower_petals": _strip_xml_decl(render_env_asset_svg("flower_petals")),
            "water_droplets": _strip_xml_decl(render_env_asset_svg("water_droplets")),
        },
    }

    chars_payload = {}
    for cid in ("gajju_elephant", "chikki_squirrel"):
        rig = AnimalCharacterRig(CHARS_DIR / cid)
        emotion_svgs = {}
        for emo in STANDARD_ANIMAL_EMOTIONS:
            ep = CHARS_DIR / cid / "expressions" / f"{emo}.svg"
            if ep.is_file():
                emotion_svgs[emo] = _strip_xml_decl(ep.read_text(encoding="utf-8"))
        visemes = {
            vis: [
                {"tag": tag, "attrs": attrs}
                for tag, attrs in _mouth_svg_elements(rig.metadata["mouth_config"], vis)
            ]
            for vis in STANDARD_MOUTH_SHAPES
        }
        chars_payload[cid] = {
            "metadata": rig.metadata,
            "base_svg": _strip_xml_decl(rig.source_svg.read_text(encoding="utf-8")),
            "emotion_svgs": emotion_svgs,
            "visemes": visemes,
        }

    from storytoon.background_animation import load_background

    bg_payload = {}
    for bid in (
        "chikki_flower_garden",
        "enchanted_forest_clearing",
        "forest_riverbank",
        "forest_pathway",
    ):
        bg_root, bg_meta = load_background(bid)
        variants = {}
        for st_name, rel_p in bg_meta.get("editable_assets", {}).get("states", {}).items():
            vp = ROOT / rel_p
            if vp.is_file():
                variants[st_name] = _strip_xml_decl(vp.read_text(encoding="utf-8"))
        bg_payload[bid] = {
            "metadata": bg_meta,
            "svg": _strip_xml_decl(ET.tostring(bg_root, encoding="unicode")),
            "flower_variants": variants,
        }

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Panchatantra — Emotional Voice &amp; Multi-Character Conversation Studio</title>
  <style>
    :root {{ --bg:#0f172a; --card:#1e293b; --border:#334155; --text:#f8fafc; --muted:#94a3b8; --accent:#38bdf8; --ok:#4ade80; --warn:#fbbf24; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:system-ui,-apple-system,Segoe UI,sans-serif; background:var(--bg); color:var(--text); padding:22px; }}
    .wrap {{ max-width:1320px; margin:0 auto; }}
    h1 {{ margin:0 0 6px; font-size:22px; }}
    .sub {{ color:var(--muted); font-size:13px; margin-bottom:16px; }}
    .pill {{ display:inline-block; padding:3px 10px; border-radius:999px; font-size:11px; font-weight:700; margin-right:8px; background:rgba(251,191,36,0.16); color:var(--warn); border:1px solid rgba(251,191,36,0.35); }}
    .panel {{ background:var(--card); border:1px solid var(--border); border-radius:14px; padding:16px; margin-bottom:18px; }}
    .stage {{ position:relative; width:100%; aspect-ratio:16/9; max-height:610px; border-radius:12px; overflow:hidden; border:1px solid var(--border); background:#000; }}
    .stage svg#stageSvg {{ width:100%; height:100%; display:block; }}
    .hud {{ position:absolute; top:12px; left:14px; right:14px; display:flex; justify-content:space-between; background:rgba(15,23,42,0.82); padding:8px 12px; border-radius:8px; font-size:12px; z-index:2; }}
    .subtitle {{ position:absolute; left:50%; transform:translateX(-50%); bottom:12px; max-width:84%; background:rgba(15,23,42,0.88); color:#fffdf7; padding:8px 16px; border-radius:8px; font-size:15px; line-height:1.35; text-align:center; z-index:2; }}
    .conv-controls {{ display:flex; flex-wrap:wrap; gap:12px; align-items:center; margin-top:12px; }}
    select {{ padding:8px 10px; border-radius:8px; border:1px solid var(--border); background:#0b1220; color:var(--text); font-size:13px; }}
    audio {{ height:36px; }}
    .grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(280px, 1fr)); gap:12px; }}
    .ecard {{ background:#0f172a; border:1px solid var(--border); border-radius:10px; padding:12px; font-size:12px; }}
    .ecard h4 {{ margin:0 0 6px; font-size:14px; color:var(--accent); text-transform:capitalize; }}
    .ecard audio {{ width:100%; margin-top:8px; }}
    .astatus {{ font-size:11px; color:var(--muted); margin-top:4px; }}
  </style>
</head>
<body>
<div class="wrap">
  <h1>Panchatantra Emotional Voice &amp; Multi-Character Conversation Studio</h1>
  <div class="sub">
    <span class="pill">PROVISIONAL BASE: VARIATION 1 (PENDING REVIEW)</span>
    Real Edge-TTS emotional delivery (Excited, Sad, Angry, Curious, Happy) synchronized with audio-driven RMS lip-sync, facial expressions, and dual-character body motion.
  </div>

  <div class="panel">
    <h3 style="margin:0 0 10px; font-size:16px;">1. Synchronized Multi-Character Conversation Stage (Audio-Driven Lip-Sync)</h3>
    <div class="stage">
      <div class="hud">
        <span id="hudTurn">Select EN or TE conversation and press Play</span>
        <span id="hudViseme">Lip-Sync: closed | Sync: 0.00s</span>
      </div>
      <svg id="stageSvg" viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg"></svg>
      <div id="subtitleBox" class="subtitle">Ready to play multi-character conversation...</div>
    </div>
    <div class="conv-controls">
      <label for="convLang" style="font-size:13px;color:var(--muted);">Conversation:</label>
      <select id="convLang">
        <option value="en">English (5-turn Gajju, Chikki &amp; Narrator)</option>
        <option value="te">Telugu (5-turn Gajju, Chikki &amp; Narrator)</option>
      </select>
      <label for="bgSelect" style="font-size:13px;color:var(--muted);">Background:</label>
      <select id="bgSelect">
        <option value="chikki_flower_garden" selected>BG04 — Chikki's Flower Garden (Default)</option>
        <option value="enchanted_forest_clearing">BG01 — Enchanted Forest Clearing</option>
        <option value="forest_riverbank">BG02 — Forest Riverbank</option>
        <option value="forest_pathway">BG03 — Forest Pathway</option>
      </select>
      <label for="bgLightSel" style="font-size:13px;color:var(--muted);">Lighting:</label>
      <select id="bgLightSel">
        <option value="morning">Morning</option>
        <option value="day" selected>Day</option>
        <option value="sunset">Sunset</option>
      </select>
      <label style="font-size:12px;color:var(--text);display:flex;align-items:center;gap:4px;">
        <input type="checkbox" id="envAnimCheck" checked /> Env Motion
      </label>
      <label style="font-size:12px;color:var(--text);display:flex;align-items:center;gap:4px;">
        <input type="checkbox" id="propsFxCheck" checked /> Props &amp; Fx
      </label>
      <label style="font-size:12px;color:var(--text);display:flex;align-items:center;gap:4px;">
        <input type="checkbox" id="musicCheck" checked /> Music
      </label>
      <input type="range" id="musicVolSlider" min="0" max="0.6" step="0.02" value="0.16" title="Music volume" style="width:74px;" />
      <label style="font-size:12px;color:var(--text);display:flex;align-items:center;gap:4px;">
        <input type="checkbox" id="ambienceCheck" checked /> Ambience
      </label>
      <input type="range" id="ambienceVolSlider" min="0" max="0.5" step="0.02" value="0.10" title="Ambience volume" style="width:74px;" />
      <label style="font-size:12px;color:var(--text);display:flex;align-items:center;gap:4px;">
        <input type="checkbox" id="sfxCheck" checked /> SFX
      </label>
      <label for="audioModeSel" style="font-size:12px;color:var(--muted);">Mix:</label>
      <select id="audioModeSel">
        <option value="layered" selected>Live Layers (Dialogue + Independent Controls)</option>
        <option value="enhanced">Pre-Mixed Ducking MP3</option>
      </select>
      <audio id="convAudio" controls preload="metadata" style="flex:1;min-width:240px;"></audio>
      <audio id="layerMusicAudio" preload="metadata" loop style="display:none;"></audio>
      <audio id="layerAmbienceAudio" preload="metadata" loop style="display:none;"></audio>
      <audio id="layerSfxAudio" preload="metadata" style="display:none;"></audio>
      <div id="convStatus" class="astatus"></div>
      <div id="layerStatus" class="astatus" style="width:100%;color:#38bdf8;"></div>
    </div>
  </div>

  <div class="panel">
    <h3 style="margin:0 0 10px; font-size:16px;">2. Emotional Delivery Showcase (Neutral vs Excited, Sad &amp; Angry)</h3>
    <div class="conv-controls" style="margin-bottom:12px;">
      <label for="shChar" style="font-size:13px;color:var(--muted);">Character:</label>
      <select id="shChar">
        <option value="gajju_elephant">Gajju the Young Indian Elephant</option>
        <option value="chikki_squirrel">Chikki the Palm Squirrel</option>
        <option value="narrator">Panchatantra Narrator</option>
      </select>
      <label for="shLang" style="font-size:13px;color:var(--muted);">Language:</label>
      <select id="shLang">
        <option value="en">English</option>
        <option value="te">Telugu</option>
      </select>
    </div>
    <div id="showcaseGrid" class="grid"></div>
  </div>
</div>

<script>
const CHARS = {json.dumps(chars_payload)};
const BACKGROUNDS = {json.dumps(bg_payload)};
const CONVS = {json.dumps(conv_payload, ensure_ascii=False)};
const SHOWCASE = {json.dumps(showcase_cards, ensure_ascii=False)};
const PHASE2C = {json.dumps(phase2c_media)};
const SVG_NS = "http://www.w3.org/2000/svg";

const convLang = document.getElementById("convLang");
const bgSelect = document.getElementById("bgSelect");
const bgLightSel = document.getElementById("bgLightSel");
const envAnimCheck = document.getElementById("envAnimCheck");
const propsFxCheck = document.getElementById("propsFxCheck");
const musicCheck = document.getElementById("musicCheck");
const musicVolSlider = document.getElementById("musicVolSlider");
const ambienceCheck = document.getElementById("ambienceCheck");
const ambienceVolSlider = document.getElementById("ambienceVolSlider");
const sfxCheck = document.getElementById("sfxCheck");
const audioModeSel = document.getElementById("audioModeSel");
const convAudio = document.getElementById("convAudio");
const layerMusicAudio = document.getElementById("layerMusicAudio");
const layerAmbienceAudio = document.getElementById("layerAmbienceAudio");
const layerSfxAudio = document.getElementById("layerSfxAudio");
const convStatus = document.getElementById("convStatus");
const layerStatus = document.getElementById("layerStatus");
const hudTurn = document.getElementById("hudTurn");
const hudViseme = document.getElementById("hudViseme");
const subtitleBox = document.getElementById("subtitleBox");
const stageSvg = document.getElementById("stageSvg");

let curExpr = {{ gajju_elephant: "neutral", chikki_squirrel: "neutral" }};
let curFlowerState = "healthy";
let lastTurnMusic = "";
let lastTurnSfxTurn = -1;
let curPropSignature = "";

function mountBackgroundStage() {{
  const bid = bgSelect.value;
  const entry = BACKGROUNDS[bid];
  const meta = entry.metadata;
  const parser = new DOMParser();
  const bgDoc = parser.parseFromString(entry.svg, "image/svg+xml");

  stageSvg.innerHTML = "";
  Array.from(bgDoc.documentElement.children).forEach(ch => stageSvg.appendChild(document.importNode(ch, true)));

  const charLayer = document.createElementNS(SVG_NS, "g");
  charLayer.setAttribute("id", "stage_characters");
  const lightOrFg = stageSvg.querySelector("#lighting") || stageSvg.querySelector("#foreground");
  if (lightOrFg) stageSvg.insertBefore(charLayer, lightOrFg);
  else stageSvg.appendChild(charLayer);

  ["gajju_elephant", "chikki_squirrel"].forEach(cid => {{
    const g = document.createElementNS(SVG_NS, "g");
    g.setAttribute("id", "placed_" + cid);
    const slotKey = cid === "gajju_elephant" ? "left" : "right";
    const zone = meta.placement_zones[slotKey] || meta.placement_zones.center;
    const rig = CHARS[cid].metadata;
    const baseH = (meta.character_scaling[cid] || {{}}).base_stage_height_px || rig.target_stage_height_px;
    const svgScale = (baseH * (zone.perspective_scale || 1.0)) / rig.canvas_size.height;
    const dx = zone.x - rig.ground_alignment.anchor_x * svgScale;
    const dy = zone.y - rig.ground_alignment.ground_y * svgScale;
    g.setAttribute("transform", `translate(${{dx.toFixed(1)}} ${{dy.toFixed(1)}}) scale(${{svgScale.toFixed(4)}})`);
    charLayer.appendChild(g);
  }});
  curExpr = {{ gajju_elephant: "", chikki_squirrel: "" }};
  curFlowerState = "healthy";
  curPropSignature = "";
  const propLayer = document.createElementNS(SVG_NS, "g");
  propLayer.setAttribute("id", "stage_phase2c_props");
  const envFxLayer = document.createElementNS(SVG_NS, "g");
  envFxLayer.setAttribute("id", "stage_phase2c_env");
  if (lightOrFg) {{
    stageSvg.insertBefore(propLayer, lightOrFg);
    stageSvg.insertBefore(envFxLayer, lightOrFg);
  }} else {{
    stageSvg.appendChild(propLayer);
    stageSvg.appendChild(envFxLayer);
  }}
  mountSvg("gajju_elephant", "neutral");
  mountSvg("chikki_squirrel", "neutral");
  applyBgLighting();
  updatePhase2CStageProps(1, 0);
  syncAmbienceTrackSource();
}}

function injectWrappedSvg(parent, rawXml, tx, ty, sc) {{
  const doc = new DOMParser().parseFromString("<svg xmlns='http://www.w3.org/2000/svg'>" + rawXml + "</svg>", "image/svg+xml");
  const g = document.createElementNS(SVG_NS, "g");
  g.setAttribute("transform", `translate(${{tx}} ${{ty}}) scale(${{sc}})`);
  Array.from(doc.documentElement.children).forEach(ch => {{
    if (ch.tagName !== "svg") g.appendChild(document.importNode(ch, true));
    else Array.from(ch.children).forEach(sub => g.appendChild(document.importNode(sub, true)));
  }});
  parent.appendChild(g);
}}

function updatePhase2CStageProps(turnNum, tSec) {{
  const propLayer = stageSvg.querySelector("#stage_phase2c_props");
  const envLayer = stageSvg.querySelector("#stage_phase2c_env");
  if (!propLayer || !envLayer) return;
  if (!propsFxCheck.checked) {{
    propLayer.innerHTML = "";
    envLayer.innerHTML = "";
    curPropSignature = "off";
    return;
  }}
  const stateKey = `${{turnNum || 1}}_${{bgSelect.value}}`;
  if (curPropSignature !== stateKey) {{
    propLayer.innerHTML = "";
    envLayer.innerHTML = "";
    curPropSignature = stateKey;
    const potSvg = turnNum === 4 ? PHASE2C.prop_svgs.watering_pot_pouring : PHASE2C.prop_svgs.watering_pot_standing;
    const flowerSvg = (turnNum === 3 || turnNum === 4)
      ? PHASE2C.prop_svgs.flower_damaged
      : (turnNum === 5 ? PHASE2C.prop_svgs.flower_restored : PHASE2C.prop_svgs.flower_healthy);
    // Placed in non-overlapping side & ground zones well above subtitle strip
    injectWrappedSvg(propLayer, PHASE2C.prop_svgs.forest_stone, 90, 745, 0.72);
    injectWrappedSvg(propLayer, potSvg, 815, 720, 0.65);
    injectWrappedSvg(propLayer, flowerSvg, 1615, 705, 0.76);
    if (turnNum === 1 || turnNum === 2) {{
      injectWrappedSvg(propLayer, PHASE2C.prop_svgs.golden_seed_glowing, 895, 765, 0.48);
    }}
    if (turnNum === 5 || turnNum === 1) {{
      injectWrappedSvg(envLayer, PHASE2C.env_svgs.magical_sparkles, 830, 560, 0.9);
      injectWrappedSvg(envLayer, PHASE2C.env_svgs.flower_petals, 1460, 520, 0.85);
    }} else if (turnNum === 4) {{
      injectWrappedSvg(envLayer, PHASE2C.env_svgs.water_droplets, 845, 620, 0.8);
    }} else {{
      injectWrappedSvg(envLayer, PHASE2C.env_svgs.butterfly, 1490, 390, 0.85);
    }}
  }}
  // Subtle deterministic motion on env overlay
  envLayer.setAttribute("transform", `translate(${{(Math.sin(tSec * 1.4) * 14).toFixed(1)}} ${{(Math.cos(tSec * 1.8) * 9).toFixed(1)}})`);
}}

function syncAmbienceTrackSource() {{
  const map = {{
    chikki_flower_garden: "forest_garden_ambience",
    enchanted_forest_clearing: "peaceful_forest",
    forest_riverbank: "flowing_river",
    forest_pathway: "gentle_wind_leaves",
  }};
  const aid = map[bgSelect.value] || "forest_garden_ambience";
  const srcUrl = PHASE2C.ambience[aid];
  if (srcUrl && layerAmbienceAudio.getAttribute("data-src") !== srcUrl) {{
    layerAmbienceAudio.innerHTML = `<source src="${{srcUrl}}" type="audio/mpeg" />`;
    layerAmbienceAudio.setAttribute("data-src", srcUrl);
    layerAmbienceAudio.load();
  }}
  layerAmbienceAudio.volume = parseFloat(ambienceVolSlider.value || "0.10");
}}

function syncAudioLayers(activeTurn, isPlaying) {{
  const enhanced = audioModeSel.value === "enhanced";
  if (enhanced || !isPlaying) {{
    layerMusicAudio.pause();
    layerAmbienceAudio.pause();
    return;
  }}
  const turnMusicMap = {{ 1: "curious_adventure", 2: "happy_forest_morning", 3: "gentle_sadness", 4: "light_suspense", 5: "friendship_happy_ending" }};
  const turnSfxMap = {{ 1: "magical_discovery_chime", 2: "squirrel_jumping", 3: "elephant_footsteps", 4: "water_pouring", 5: "flower_restoration_chime" }};
  const tid = activeTurn ? (turnMusicMap[activeTurn.turn] || "happy_forest_morning") : "happy_forest_morning";
  const mSrc = PHASE2C.music[tid];
  if (musicCheck.checked && mSrc) {{
    if (lastTurnMusic !== tid) {{
      lastTurnMusic = tid;
      layerMusicAudio.innerHTML = `<source src="${{mSrc}}" type="audio/mpeg" />`;
      layerMusicAudio.load();
    }}
    const baseVol = parseFloat(musicVolSlider.value || "0.16");
    layerMusicAudio.volume = activeTurn ? baseVol * 0.45 : baseVol;
    if (layerMusicAudio.paused) layerMusicAudio.play().catch(() => {{}});
  }} else {{
    layerMusicAudio.pause();
  }}

  if (ambienceCheck.checked) {{
    layerAmbienceAudio.volume = parseFloat(ambienceVolSlider.value || "0.10");
    if (layerAmbienceAudio.paused) layerAmbienceAudio.play().catch(() => {{}});
  }} else {{
    layerAmbienceAudio.pause();
  }}

  if (sfxCheck.checked && activeTurn && lastTurnSfxTurn !== activeTurn.turn) {{
    lastTurnSfxTurn = activeTurn.turn;
    const sid = turnSfxMap[activeTurn.turn];
    const sSrc = sid && PHASE2C.sfx[sid];
    if (sSrc) {{
      layerSfxAudio.innerHTML = `<source src="${{sSrc}}" type="audio/mpeg" />`;
      layerSfxAudio.volume = 0.28;
      layerSfxAudio.load();
      layerSfxAudio.play().catch(() => {{}});
    }}
  }}
  layerStatus.textContent = `Active layers: Music=${{musicCheck.checked ? tid : 'off'}} | Ambience=${{ambienceCheck.checked ? 'on' : 'off'}} | Props=${{propsFxCheck.checked ? 'on' : 'off'}}`;
}}

function applyBgLighting() {{
  const meta = BACKGROUNDS[bgSelect.value].metadata;
  const lp = meta.lighting_presets[bgLightSel.value] || meta.lighting_presets.day;
  const skyOv = stageSvg.querySelector("#sky_tint_overlay");
  const ambOv = stageSvg.querySelector("#lighting_ambient_overlay");
  if (skyOv) {{ skyOv.setAttribute("fill", lp.sky_tint); skyOv.setAttribute("opacity", String(lp.sky_tint_opacity)); }}
  if (ambOv) {{ ambOv.setAttribute("fill", lp.ambient_tint); ambOv.setAttribute("opacity", String(lp.ambient_opacity)); }}
}}

function setGardenFlowerState(stateName) {{
  if (bgSelect.value !== "chikki_flower_garden" || curFlowerState === stateName) return;
  const entry = BACKGROUNDS.chikki_flower_garden;
  const xmlTxt = (entry.flower_variants || {{}})[stateName];
  if (!xmlTxt) return;
  const doc = new DOMParser().parseFromString(xmlTxt, "image/svg+xml");
  const newF = doc.getElementById("flowers");
  const oldF = stageSvg.querySelector("#flowers");
  if (newF && oldF) {{
    oldF.innerHTML = "";
    Array.from(newF.children).forEach(c => oldF.appendChild(document.importNode(c, true)));
    curFlowerState = stateName;
  }}
}}

function mountSvg(cid, expr) {{
  const box = stageSvg.querySelector("#placed_" + cid);
  if (!box) return;
  const ch = CHARS[cid];
  const xmlTxt = ch.emotion_svgs[expr] || ch.base_svg;
  const doc = new DOMParser().parseFromString(xmlTxt, "image/svg+xml");
  box.innerHTML = "";
  Array.from(doc.documentElement.children).forEach(node => box.appendChild(document.importNode(node, true)));
  curExpr[cid] = expr;
}}

function applyViseme(cid, viseme) {{
  const box = stageSvg.querySelector("#placed_" + cid);
  if (!box) return;
  const mouth = box.querySelector("#mouth");
  if (!mouth) return;
  mouth.innerHTML = "";
  const items = (CHARS[cid].visemes || {{}})[viseme] || [];
  for (const it of items) {{
    const el = document.createElementNS(SVG_NS, it.tag);
    for (const [k, v] of Object.entries(it.attrs || {{}})) el.setAttribute(k, v);
    mouth.appendChild(el);
  }}
}}

function setRot(box, meta, pid, rot, ty=0) {{
  const el = box.querySelector("#" + CSS.escape(pid));
  if (!el) return;
  const pv = (meta.joint_pivots || {{}})[pid] || meta.ground_alignment;
  const px = pv.x !== undefined ? pv.x : pv.anchor_x;
  const py = pv.y !== undefined ? pv.y : pv.ground_y;
  el.setAttribute("transform", `translate(0 ${{ty}}) rotate(${{rot}} ${{px}} ${{py}})`);
}}

function animateChar(cid, motion, t, viseme) {{
  const box = stageSvg.querySelector("#placed_" + cid);
  if (!box) return;
  const meta = CHARS[cid].metadata;
  Object.keys(meta.joint_pivots || {{}}).forEach(pid => {{
    const el = box.querySelector("#" + CSS.escape(pid));
    if (el) el.removeAttribute("transform");
  }});
  const wrap = box.querySelector("#" + CSS.escape(meta.body_wrapper_id));
  if (wrap) wrap.removeAttribute("transform");

  if (motion === "happy_reaction") {{
    const b = -Math.abs(Math.sin(t * 6)) * (cid === "chikki_squirrel" ? 16 : 9);
    setRot(box, meta, meta.body_wrapper_id, 0, b);
    setRot(box, meta, "head", Math.sin(t * 6) * 6);
    setRot(box, meta, "tail", Math.sin(t * 7) * 12);
  }} else if (motion === "trunk_movement" && cid === "gajju_elephant") {{
    setRot(box, meta, "trunk_base", -12 + Math.sin(t * 3.5) * 14);
    setRot(box, meta, "trunk_mid", -8 + Math.sin(t * 3.5 - 0.5) * 15);
    setRot(box, meta, "head", Math.sin(t * 2.5) * 4);
  }} else if (motion === "paw_gestures" && cid === "chikki_squirrel") {{
    setRot(box, meta, "right_foreleg", -18 + Math.sin(t * 5.2) * 14);
    setRot(box, meta, "head", Math.sin(t * 4.5) * 4.5);
  }} else if (motion === "head_nodding") {{
    setRot(box, meta, "head", -3 + Math.sin(t * 4.2) * 8);
  }} else if (motion === "talking") {{
    setRot(box, meta, "head", Math.sin(t * 4.0) * 4);
    setRot(box, meta, "tail", Math.sin(t * 3.0) * 6);
  }} else {{
    setRot(box, meta, "head", Math.sin(t * 1.5) * 2);
    setRot(box, meta, "tail", Math.sin(t * 2.0) * 5);
  }}
  if (viseme) applyViseme(cid, viseme);
}}

function animateEnvLayers(ts) {{
  const meta = BACKGROUNDS[bgSelect.value].metadata;
  const on = envAnimCheck.checked;
  const tSec = ts / 1000;
  for (const [k, spec] of Object.entries(meta.environmental_animations || {{}})) {{
    const el = stageSvg.querySelector("#" + CSS.escape(spec.target_id));
    if (!el) continue;
    if (!on) {{ el.removeAttribute("transform"); continue; }}
    const phase = 2 * Math.PI * (tSec / (spec.period_s || 8));
    const trs = [];
    if (spec.max_dx) trs.push(`translate(${{(Math.sin(phase) * spec.max_dx).toFixed(2)}} 0)`);
    if (spec.max_deg) {{
      const pv = spec.pivot || [960, 540];
      trs.push(`rotate(${{(Math.sin(phase) * spec.max_deg).toFixed(2)}} ${{pv[0]}} ${{pv[1]}})`);
    }}
    if (trs.length) el.setAttribute("transform", trs.join(" "));
  }}
}}

function loadConv() {{
  const tl = CONVS[convLang.value];
  convAudio.innerHTML = "";
  lastTurnMusic = "";
  lastTurnSfxTurn = -1;
  const chosenRel = (audioModeSel && audioModeSel.value === "enhanced" && tl && tl.enhanced_audio_rel)
    ? tl.enhanced_audio_rel
    : (tl && tl.audio_rel);
  if (tl && chosenRel) {{
    const src = document.createElement("source");
    src.src = chosenRel;
    src.type = "audio/mpeg";
    convAudio.appendChild(src);
    convAudio.load();
    convStatus.textContent = `Duration: ${{tl.total_duration_seconds.toFixed(2)}} s | ${{tl.turns.length}} turns | Source: ${{chosenRel.split("/").pop()}}`;
  }} else {{
    convStatus.textContent = "Conversation audio not synthesized yet.";
  }}
}}

function syncLoop(ts) {{
  animateEnvLayers(ts || 0);
  const tl = CONVS[convLang.value];
  const t = convAudio.currentTime || 0;
  const isPlaying = !convAudio.paused && !convAudio.ended;
  if (tl && tl.turns) {{
    const active = tl.turns.find(tr => t >= tr.start_seconds && t <= tr.end_seconds);
    updatePhase2CStageProps(active ? active.turn : 1, (ts || 0) / 1000);
    syncAudioLayers(active, isPlaying);
    if (active) {{
      subtitleBox.textContent = active.text;
      hudTurn.textContent = `BG: ${{bgSelect.value}} | Turn ${{active.turn}}: ${{active.speaker}} (${{active.emotion}} @ ${{active.intensity}})`;
      const frame = Math.round(t * (tl.fps || 30));
      const ls = tl.lip_sync_frames.find(f => f.frame === frame) || tl.lip_sync_frames.find(f => Math.abs(f.time - t) < 0.05);
      const vis = (ls && active.speaker !== "narrator") ? ls.viseme : "closed";
      hudViseme.textContent = `Lip-Sync: ${{vis}} | Time: ${{t.toFixed(2)}} s`;

      if (active.turn === 3 || active.turn === 4) setGardenFlowerState("damaged");
      else if (active.turn === 5) setGardenFlowerState("restored");
      else setGardenFlowerState("healthy");

      ["gajju_elephant", "chikki_squirrel"].forEach(cid => {{
        const isSpk = active.speaker === cid;
        const plan = isSpk ? active.speaker_animation : (active.listener === cid ? active.listener_animation : null);
        const expr = (plan && plan.facial_expression) || "neutral";
        if (curExpr[cid] !== expr) mountSvg(cid, expr);
        animateChar(cid, (plan && plan.body_animation) || "idle", t, isSpk ? vis : null);
      }});
    }} else {{
      hudViseme.textContent = `Lip-Sync: closed | Time: ${{t.toFixed(2)}} s`;
      animateChar("gajju_elephant", "idle", performance.now() / 1000, null);
      animateChar("chikki_squirrel", "idle", performance.now() / 1000, null);
    }}
  }}
  requestAnimationFrame(syncLoop);
}}

const shChar = document.getElementById("shChar");
const shLang = document.getElementById("shLang");
const showcaseGrid = document.getElementById("showcaseGrid");
function renderShowcase() {{
  const rows = SHOWCASE.filter(x => x.character_id === shChar.value && x.language === shLang.value);
  showcaseGrid.innerHTML = "";
  rows.forEach(r => {{
    const d = document.createElement("div");
    d.className = "ecard";
    const vp = r.voice_params;
    const aud = r.audio_rel
      ? `<audio controls preload="metadata" data-sample="${{r.sample_id}}"><source src="${{r.audio_rel}}" type="audio/mpeg" /></audio><div class="astatus">Ready check...</div>`
      : `<div class="astatus" style="color:var(--warn);">Unavailable offline</div>`;
    d.innerHTML = `<h4>${{r.emotion}} (Intensity ${{r.intensity}})</h4>
      <div><strong>Voice:</strong> ${{vp.voice_id}} (${{vp.voice_profile_id}})</div>
      <div><strong>Rate:</strong> ${{vp.rate}} (base ${{vp.base_rate}}) | <strong>Pitch:</strong> ${{vp.pitch}} (base ${{vp.base_pitch}}) | <strong>Vol:</strong> ${{vp.volume}}</div>
      <div style="margin-top:6px;color:#e2e8f0;">"${{r.text}}"</div>
      ${{aud}}`;
    showcaseGrid.appendChild(d);
    const ae = d.querySelector("audio"), st = d.querySelector(".astatus");
    if (ae && st) {{
      ae.addEventListener("loadedmetadata", () => {{ if (ae.duration > 0) {{ st.style.color = "#4ade80"; st.textContent = `Ready (${{ae.duration.toFixed(2)}} s)`; }} }});
      ae.addEventListener("error", () => {{ st.style.color = "#fca5a5"; st.textContent = `Error loading ${{r.audio_rel}}`; }});
    }}
  }});
}}

mountBackgroundStage();
bgSelect.addEventListener("change", mountBackgroundStage);
bgLightSel.addEventListener("change", applyBgLighting);
convLang.addEventListener("change", loadConv);
audioModeSel.addEventListener("change", loadConv);
propsFxCheck.addEventListener("change", () => updatePhase2CStageProps(1, performance.now() / 1000));
musicVolSlider.addEventListener("input", () => {{ layerMusicAudio.volume = parseFloat(musicVolSlider.value || "0.16"); }});
ambienceVolSlider.addEventListener("input", () => {{ layerAmbienceAudio.volume = parseFloat(ambienceVolSlider.value || "0.10"); }});
shChar.addEventListener("change", renderShowcase);
shLang.addEventListener("change", renderShowcase);
loadConv();
renderShowcase();
requestAnimationFrame(syncLoop);
</script>
</body>
</html>"""
    STUDIO_HTML_PATH.write_text(html, encoding="utf-8")
    return STUDIO_HTML_PATH


if __name__ == "__main__":
    print(json.dumps(synthesize_emotional_showcase_and_conversations(), indent=2, ensure_ascii=False))
