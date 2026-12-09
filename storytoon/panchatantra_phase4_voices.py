"""Phase 4 speech synthesis for remaining 24 emotional auditions and 44 story lines.

Preserves existing audio assets untouched, uses provisional Variation 1 voice
profiles cleanly, keeps SSL verification active, and writes an honest manifest of
all synthesized durations (never generating fake speech when offline).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from mutagen.mp3 import MP3

from storytoon.animal_voices import _synthesize_one, diagnose_edge_tts_connectivity
from storytoon.emotion_engine import resolve_emotional_voice_params, shape_emotional_text

ROOT_DIR = Path(__file__).resolve().parent.parent
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
EMOTIONAL_AUDIO_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "audio" / "emotional_showcase"
CONV_MANIFEST_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "metadata" / "conversations"
DIALOGUE_AUDIO_DIR = PLAN_DIR / "audio" / "dialogue"

REMAINING_EMOTIONS: tuple[str, ...] = ("happy", "surprised", "scared", "curious")

EXTRA_EMOTIONAL_LINES: dict[str, dict[str, dict[str, str]]] = {
    "gajju_elephant": {
        "en": {
            "happy": "Haha! Working cleanly with friends makes the whole sunlit grove feel brighter and warmer today!",
            "surprised": "Whoa! Look at those sparkling golden petals opening up right before our very eyes!",
            "scared": "Oh dear... if my big clumsy feet slip closer, I might bruise the tender stems beneath!",
            "curious": "Hmm, tell me Chikki, how did you know a flat green leaf could cushion tiny flower roots?",
        },
        "te": {
            "happy": "హాహా! స్నేహితులతో కలిసి పనిచేస్తుంటే ఈ అడవి అంతా మరింత అందంగా, వెలుగుగా కనిపిస్తోంది!",
            "surprised": "అరే! చూడు చూడు, మన కళ్ళ ముందే బంగారు రేకులు ఎంత అద్భుతంగా విచ్చుకున్నాయో!",
            "scared": "అమ్మో... నా పెద్ద అడుగులు కాస్త జారినా, కింద ఉన్న సన్నని మొక్కలు నలిగిపోతాయేమో!",
            "curious": "ఏమిటి చిక్కీ, ఆ పచ్చని ఆకుతో వేర్లకు ఇంత సున్నితంగా మట్టి అద్దవచ్చని నీకెలా తెలిసింది?",
        },
    },
    "chikki_squirrel": {
        "en": {
            "happy": "Yay! Look how tall every colorful flower stands now after our gentle teamwork together!",
            "surprised": "Oh my goodness! The golden seed already sprouted two bright green leaves right away!",
            "scared": "Eek, slow down Gajju! Heavy branches crashing down could frighten all the forest birds!",
            "curious": "Wait a second... what happens if we pour just a tiny silver ribbon of cool water here?",
        },
        "te": {
            "happy": "భలే! మనం ఇద్దరం కలిసి మెల్లగా కాపాడటంతో మన రంగురంగుల పూలన్నీ మళ్ళీ నిటారుగా లేచాయి!",
            "surprised": "ఓహో! బంగారు విత్తనం నుంచి అప్పుడే రెండు చిన్ని పచ్చని ఆకులు ఎలా బయటకు వచ్చాయో చూడు!",
            "scared": "అయ్యో ఆగు గజ్జూ! అంత పెద్ద కొమ్మ గట్టిగా పడితే అడవిలో పక్షులన్నీ భయపడతాయి కదా!",
            "curious": "ఒక్క నిమిషం... మనం చల్లని నీటిని ఇలా సన్నని ధారగా పోస్తే ఏమవుతుందో చూద్దామా?",
        },
    },
    "narrator": {
        "en": {
            "happy": "Warm smiles bloomed beneath the golden afternoon sky as two woodland friends shared sweet mangoes.",
            "surprised": "To their joyful wonder, sparkling dewdrops lifted every bent flower petal toward the sun!",
            "scared": "Hushed wind rustled through the tall trees while young Gajju worried about his careless step.",
            "curious": "Whispered secrets danced beside the crystal brook as Chikki examined a glowing golden treasure.",
        },
        "te": {
            "happy": "సాయంత్రపు బంగారు వెలుగులో ఆ ఇద్దరు మిత్రులూ తీయని మామిడి పండ్లు పంచుకుంటూ ఆనందించారు.",
            "surprised": "వారిద్దరూ ఆశ్చర్యపోయేలా, చల్లని నీటి చినుకులతో వాడిన పూలన్నీ మళ్ళీ సూర్యుడి వైపు నవ్వాయి!",
            "scared": "పెద్ద చెట్ల ఆకులు మెల్లగా కదులుతుంటే, గజ్జూ తన తొందరపాటుకు భయపడుతూ నిలబడ్డాడు.",
            "curious": "మెరిసే వాగు పక్కన చిక్కీ ఆ బంగారు విత్తనాన్ని ఎంతో ఆసక్తిగా పరిశీలించసాగింది.",
        },
    },
}

INTRO_LINES: dict[str, dict[str, Any]] = {
    "en": {
        "line_id": "intro_en",
        "speaker_id": "narrator",
        "emotion": "happy",
        "intensity": 0.85,
        "text": "StoryToon presents: The Elephant Who Forgot His Strength.",
    },
    "te": {
        "line_id": "intro_te",
        "speaker_id": "narrator",
        "emotion": "happy",
        "intensity": 0.85,
        "text": "స్టోరీటూన్ సమర్పించు: తన బలాన్ని మరచిన ఏనుగు.",
    },
}


def _check_existing_mp3(path: Path) -> tuple[bool, float | None]:
    if not path.is_file() or path.stat().st_size < 1024:
        return False, None
    try:
        dur = round(float(MP3(str(path)).info.length), 3)
        return (dur > 0.2), dur
    except Exception:
        return False, None


def synthesize_phase4_speech(
    *,
    attempt_online_tts: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Synthesize missing 24 emotional auditions + intro + all EN/TE story dialogue MP3s."""
    EMOTIONAL_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    DIALOGUE_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    (DIALOGUE_AUDIO_DIR / "en").mkdir(parents=True, exist_ok=True)
    (DIALOGUE_AUDIO_DIR / "te").mkdir(parents=True, exist_ok=True)

    diag = (
        diagnose_edge_tts_connectivity()
        if attempt_online_tts
        else {
            "edge_tts_reachable": False,
            "ssl_verification_preserved": True,
            "blocker_category": "offline_skipped",
            "probe_error": "Online synthesis disabled",
            "_raw_voice_names": [],
        }
    )
    diag.pop("_raw_voice_names", None)
    can_synth = attempt_online_tts and diag.get("edge_tts_reachable", False)

    plan_en = json.loads((PLAN_DIR / "scene_plan_en.json").read_text(encoding="utf-8"))
    plan_te = json.loads((PLAN_DIR / "scene_plan_te.json").read_text(encoding="utf-8"))

    emotion_results: list[dict[str, Any]] = []
    dialogue_results: dict[str, list[dict[str, Any]]] = {"en": [], "te": []}
    intro_results: dict[str, dict[str, Any]] = {}

    async def _run_all() -> None:
        # 1. Remaining 24 emotional showcase samples
        for cid in ("gajju_elephant", "chikki_squirrel", "narrator"):
            for lang in ("en", "te"):
                for emo in REMAINING_EMOTIONS:
                    raw_text = EXTRA_EMOTIONAL_LINES[cid][lang][emo]
                    params = resolve_emotional_voice_params(cid, lang, emo, 0.9)
                    shaped = shape_emotional_text(raw_text, language=lang, emotion=emo, intensity=0.9)
                    out_mp3 = EMOTIONAL_AUDIO_DIR / f"{cid}_{lang}_{emo}.mp3"
                    rel = str(out_mp3.relative_to(ROOT_DIR)).replace("\\", "/")

                    exists_ok, existing_dur = _check_existing_mp3(out_mp3)
                    if exists_ok and not force:
                        ok, dur, err, st = True, existing_dur, None, "existing_verified"
                    elif can_synth:
                        ok, dur, err = await _synthesize_one(
                            text=shaped,
                            voice_id=params["voice_id"],
                            rate=params["rate"],
                            pitch=params["pitch"],
                            volume=params["volume"],
                            out_path=out_mp3,
                        )
                        st = "synthesized" if ok else "synthesis_failed"
                    else:
                        ok, dur, err, st = False, None, diag.get("probe_error"), "blocked_offline"

                    emotion_results.append({
                        "sample_id": f"{cid}_{lang}_{emo}",
                        "character_id": cid,
                        "language": lang,
                        "emotion": emo,
                        "intensity": 0.9,
                        "voice_params": params,
                        "text": raw_text,
                        "shaped_text": shaped,
                        "audio_path": rel if ok else None,
                        "duration_seconds": dur,
                        "status": st,
                        "error": err,
                    })

        # 2. Intro title audio & all 10-scene story lines in EN and TE
        for lang, plan in (("en", plan_en), ("te", plan_te)):
            intro = INTRO_LINES[lang]
            p_intro = resolve_emotional_voice_params(intro["speaker_id"], lang, intro["emotion"], intro["intensity"])
            sh_intro = shape_emotional_text(intro["text"], language=lang, emotion=intro["emotion"], intensity=intro["intensity"])
            intro_mp3 = DIALOGUE_AUDIO_DIR / lang / f"{intro['line_id']}.mp3"
            exists_ok, existing_dur = _check_existing_mp3(intro_mp3)
            if exists_ok and not force:
                ok, dur, err, st = True, existing_dur, None, "existing_verified"
            elif can_synth:
                ok, dur, err = await _synthesize_one(
                    text=sh_intro,
                    voice_id=p_intro["voice_id"],
                    rate=p_intro["rate"],
                    pitch=p_intro["pitch"],
                    volume=p_intro["volume"],
                    out_path=intro_mp3,
                )
                st = "synthesized" if ok else "synthesis_failed"
            else:
                ok, dur, err, st = False, None, diag.get("probe_error"), "blocked_offline"
            intro_results[lang] = {
                **intro,
                "voice_params": p_intro,
                "shaped_text": sh_intro,
                "audio_path": str(intro_mp3.relative_to(ROOT_DIR)).replace("\\", "/") if ok else None,
                "duration_seconds": dur,
                "status": st,
                "error": err,
            }

            for sc in plan["scenes"]:
                sid = sc["scene_id"]
                for dl in sc["dialogue_sequence"]:
                    lid = dl["line_id"]
                    spk = dl["speaker_id"]
                    emo = dl["emotion"]
                    intens = float(dl.get("emotion_intensity", 0.85))
                    txt = dl["text"]
                    vparams = resolve_emotional_voice_params(spk, lang, emo, intens)
                    shaped = shape_emotional_text(txt, language=lang, emotion=emo, intensity=intens)
                    out_mp3 = DIALOGUE_AUDIO_DIR / lang / f"{lid}.mp3"
                    rel = str(out_mp3.relative_to(ROOT_DIR)).replace("\\", "/")

                    exists_ok, existing_dur = _check_existing_mp3(out_mp3)
                    if exists_ok and not force:
                        ok, dur, err, st = True, existing_dur, None, "existing_verified"
                    elif can_synth:
                        ok, dur, err = await _synthesize_one(
                            text=shaped,
                            voice_id=vparams["voice_id"],
                            rate=vparams["rate"],
                            pitch=vparams["pitch"],
                            volume=vparams["volume"],
                            out_path=out_mp3,
                        )
                        st = "synthesized" if ok else "synthesis_failed"
                    else:
                        ok, dur, err, st = False, None, diag.get("probe_error"), "blocked_offline"

                    dialogue_results[lang].append({
                        "scene_id": sid,
                        "scene_number": sc["scene_number"],
                        "line_id": lid,
                        "speaker_id": spk,
                        "language": lang,
                        "emotion": emo,
                        "intensity": intens,
                        "text": txt,
                        "shaped_text": shaped,
                        "voice_profile_id": vparams["voice_profile_id"],
                        "voice_approval_status": vparams["voice_approval_status"],
                        "voice_id": vparams["voice_id"],
                        "audio_path": rel if ok else None,
                        "duration_seconds": dur,
                        "pause_after_s": dl.get("pause_after_s", 0.6),
                        "status": st,
                        "error": err,
                    })

    asyncio.run(_run_all())

    # Update showcase manifest preserving all earlier entries + adding missing 24 emotions cleanly
    sh_manifest_path = CONV_MANIFEST_DIR / "emotional_showcase_manifest.json"
    if sh_manifest_path.is_file():
        old_sh = json.loads(sh_manifest_path.read_text(encoding="utf-8"))
        by_id = {it["sample_id"]: it for it in old_sh.get("emotional_showcase", [])}
        for rec in emotion_results:
            by_id[rec["sample_id"]] = rec
        old_sh["emotional_showcase"] = list(by_id.values())
        sh_manifest_path.write_text(json.dumps(old_sh, indent=2, ensure_ascii=False), encoding="utf-8")

    manifest = {
        "story_id": "panchatantra_001_elephant_strength",
        "connectivity": diag,
        "remaining_emotions_target": 24,
        "remaining_emotions_synthesized": sum(1 for r in emotion_results if r["audio_path"]),
        "en_dialogue_total": len(dialogue_results["en"]),
        "en_dialogue_synthesized": sum(1 for r in dialogue_results["en"] if r["audio_path"]),
        "te_dialogue_total": len(dialogue_results["te"]),
        "te_dialogue_synthesized": sum(1 for r in dialogue_results["te"] if r["audio_path"]),
        "intros": intro_results,
        "emotional_samples_added": emotion_results,
        "dialogues": dialogue_results,
    }
    (PLAN_DIR / "audio").mkdir(parents=True, exist_ok=True)
    (PLAN_DIR / "audio" / "dialogue_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return manifest


if __name__ == "__main__":
    res = synthesize_phase4_speech()
    print(json.dumps({
        "edge_tts_reachable": res["connectivity"].get("edge_tts_reachable"),
        "blocker": res["connectivity"].get("blocker_category"),
        "emotions_ready": f"{res['remaining_emotions_synthesized']}/{res['remaining_emotions_target']}",
        "en_lines_ready": f"{res['en_dialogue_synthesized']}/{res['en_dialogue_total']}",
        "te_lines_ready": f"{res['te_dialogue_synthesized']}/{res['te_dialogue_total']}",
    }, indent=2))
