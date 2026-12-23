"""Structured script analyzer integrating Gemini client compatibility checks & EN/TE deterministic analysis."""

from __future__ import annotations

import os
import re
from typing import Any

from storytoon.config import DEFAULT_GEMINI_MODEL, Settings
from storytoon.gemini_client import GeminiScriptClient
from storytoon.panchatantra_duration_estimator import (
    LANGUAGE_BASE_WPS,
    EMOTION_PACE_FACTOR,
    CHARACTER_RATE_FACTOR,
)
from storytoon.automation.script_input import ParsedScriptInput, load_script_input

COMPATIBLE_GEMINI_TEXT_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-1.5-flash",
)

SPEAKER_ALIASES: dict[str, str] = {
    "narrator": "narrator",
    "storyteller": "narrator",
    "కథకుడు": "narrator",
    "సూత్రధారుడు": "narrator",
    "gajju": "gajju_elephant",
    "gajju elephant": "gajju_elephant",
    "gajju_elephant": "gajju_elephant",
    "elephant": "gajju_elephant",
    "గజ్జు": "gajju_elephant",
    "గజ్జూ": "gajju_elephant",
    "ఏనుగు": "gajju_elephant",
    "chikki": "chikki_squirrel",
    "chikki squirrel": "chikki_squirrel",
    "chikki_squirrel": "chikki_squirrel",
    "squirrel": "chikki_squirrel",
    "చిక్కీ": "chikki_squirrel",
    "చిక్కి": "chikki_squirrel",
    "ఉడుత": "chikki_squirrel",
    "koko": "koko_monkey",
    "koko monkey": "koko_monkey",
    "koko_monkey": "koko_monkey",
    "monkey": "koko_monkey",
    "కోకో": "koko_monkey",
    "కొకో": "koko_monkey",
    "కోతి": "koko_monkey",
    "meenu": "meenu_deer",
    "meenu deer": "meenu_deer",
    "meenu the deer": "meenu_deer",
    "meenu_deer": "meenu_deer",
    "deer": "meenu_deer",
    "spotted deer": "meenu_deer",
    "chital": "meenu_deer",
    "మీనూ": "meenu_deer",
    "మీను": "meenu_deer",
    "జింక": "meenu_deer",
}

BACKGROUND_KEYWORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("bamboo", "వెదురు"), "bamboo_forest_v2"),
    (("waterfall", "cascade", "జలపాతం"), "forest_waterfall_v2"),
    (("sunset", "hill", "hilltop", "viewpoint", "సూర్యాస్తమయం", "కొండ"), "sunset_hill_v2"),
    (("pathway", "trail", "path", "బాట", "దారి"), "forest_pathway_v2"),
    (("river", "riverbank", "stream", "నది", "తీరం"), "peaceful_riverbank_v2"),
    (("flower", "garden", "పూల", "తోట"), "chikki_flower_garden"),
    (("clearing", "banyan", "grove", "forest", "అడవి", "మర్రి"), "forest_clearing_v2"),
)

EMOTION_KEYWORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("excited", "hurray", "wow", "amazing", "ఆహా", "సూపర్", "అద్భుతం"), "excited"),
    (("happy", "joy", "smile", "glad", "laugh", "friend", "ఆనందం", "సంతోషం", "నవ్వు", "స్నేహం"), "happy"),
    (("curious", "wonder", "why", "look", "ఎందుకు", "చూడు", "ఆశ్చర్యం"), "curious"),
    (("sad", "sorry", "cry", "tears", "బాధ", "క్షమించండి"), "sad"),
    (("angry", "scold", "stop", "కోపం", "ఆగు"), "angry"),
    (("scared", "afraid", "fear", "భయం"), "scared"),
    (("surprised", "whoa", "oh no", "అమ్మో"), "surprised"),
    (("shy", "timid", "bashful", "సిగ్గు"), "shy"),
)

COMPLICATED_ACTION_KEYWORDS: tuple[str, ...] = (
    "backflip",
    "somersault",
    "fly",
    "flying",
    "swim",
    "swimming",
    "surf",
    "drive",
    "driving",
    "magic_spell",
    "teleport",
    "breakdance",
)

SIMPLE_WALK_KEYWORDS: tuple[str, ...] = (
    "walk",
    "walks",
    "walking",
    "stroll",
    "step",
    "steps",
    "arrive",
    "arrives",
    "నడవ",
    "నడుస్తూ",
    "వచ్చా",
)


def check_gemini_model_compatibility(model_name: str | None = None) -> dict[str, Any]:
    """Verify configured Gemini text-generation model compatibility cleanly without exposing API keys."""
    model = (model_name or os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    try:
        import google.genai  # noqa: F401
        sdk_installed = True
    except ImportError:
        sdk_installed = False

    compatible = any(model.startswith(prefix) for prefix in ("gemini-3", "gemini-2.5", "gemini-2.0", "gemini-1.5"))
    return {
        "configured_model": model,
        "compatible": compatible,
        "recommended_models": list(COMPATIBLE_GEMINI_TEXT_MODELS),
        "google_genai_sdk_installed": sdk_installed,
        "live_api_call_made": False,
    }


def resolve_speaker_identifier(speaker_raw: str) -> str:
    """Resolve English/Telugu character names to registered character IDs or slugified unknown IDs."""
    cleaned = str(speaker_raw or "narrator").strip().lower()
    if cleaned in SPEAKER_ALIASES:
        return SPEAKER_ALIASES[cleaned]
    for k, v in SPEAKER_ALIASES.items():
        if k in cleaned:
            return v
    slug = re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")
    return slug or "unknown_character"


def resolve_background_requirement(hint: str, *, text_context: str = "") -> tuple[str, bool]:
    """Resolve background setting description to registered v2 ID or preserve unknown hint cleanly."""
    combined = f"{hint} {text_context}".strip().lower()
    explicit = str(hint or "").strip().lower()
    known_ids = {
        "forest_clearing_v2",
        "forest_pathway_v2",
        "bamboo_forest_v2",
        "peaceful_riverbank_v2",
        "forest_waterfall_v2",
        "sunset_hill_v2",
        "forest_pathway_ai_v3",
        "peaceful_riverbank_ai_v3",
        "sunset_hill_ai_v3",
        "bamboo_forest_ai_v3",
        "forest_waterfall_ai_v3",
        "enchanted_forest_clearing",
        "forest_pathway",
        "forest_riverbank",
        "chikki_flower_garden",
    }
    if explicit in known_ids:
        return explicit, True
    search_str = explicit if explicit else combined
    for keywords, bg_id in BACKGROUND_KEYWORDS:
        if any(kw in search_str for kw in keywords):
            return bg_id, True
    if explicit:
        slug = re.sub(r"[^a-z0-9]+", "_", explicit).strip("_")
        return slug or "unknown_background", False
    return "forest_clearing_v2", True


def _infer_emotion(text: str, hint: str | None) -> str:
    if hint and hint.strip().lower() in EMOTION_PACE_FACTOR:
        return hint.strip().lower()
    low = text.lower()
    for words, emo in EMOTION_KEYWORDS:
        if any(w in low for w in words):
            return emo
    return "neutral"


def _infer_action(speaker_id: str, text: str, action_hint: str | None) -> str:
    if action_hint:
        ah = action_hint.strip().lower().replace(" ", "_")
        if ah in ("walk", "walks", "walking"):
            return "walking"
        if ah in ("talk", "talking", "speak", "speaking"):
            return "talking"
        if ah in ("listen", "listening"):
            return "listening"
        if ah in ("idle", "stand", "standing"):
            return "idle"
        return ah
    low = text.lower()
    for comp in COMPLICATED_ACTION_KEYWORDS:
        if re.search(rf"\b{re.escape(comp)}\b", low):
            return comp
    if any(w in low for w in SIMPLE_WALK_KEYWORDS):
        return "walking"
    return "idle" if speaker_id == "narrator" else "talking"


def _filter_justified_props(props_hint: list[str], combined_text: str, *, prune: bool) -> tuple[list[str], list[str]]:
    """Keep props explicitly grounded in scene dialogue/actions; remove decorative clutter when pruning."""
    low = combined_text.lower()
    kept: list[str] = []
    pruned: list[str] = []
    for p in props_hint:
        p_norm = re.sub(r"[^a-z0-9]+", "_", p.strip().lower()).strip("_")
        tokens = [t for t in p_norm.split("_") if len(t) >= 3]
        if not prune or any(tok in low for tok in tokens):
            if p_norm and p_norm not in kept:
                kept.append(p_norm)
        else:
            pruned.append(p_norm)
    return kept, pruned


def _estimate_turn_duration(text: str, *, speaker_id: str, language: str, emotion: str) -> float:
    words = [w for w in str(text).strip().split() if w]
    base_wps = LANGUAGE_BASE_WPS.get(language, 2.2)
    char_rate = CHARACTER_RATE_FACTOR.get(speaker_id, 1.05 if speaker_id == "koko_monkey" else 1.0)
    emo_rate = EMOTION_PACE_FACTOR.get(emotion, 1.0)
    speech_s = max(1.8, len(words) / max(0.8, base_wps * char_rate * emo_rate))
    return round(speech_s + 0.45, 2)


def _merge_unjustified_short_scenes(raw_scenes: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Prevent unnecessary single-line background switching by folding tiny transitions cleanly."""
    if len(raw_scenes) <= 1:
        return raw_scenes, 0
    merged: list[dict[str, Any]] = []
    removed_hops = 0
    for sc in raw_scenes:
        if (
            merged
            and len(sc["turns"]) == 1
            and sc["background_matched"]
            and merged[-1]["background_matched"]
            and sc["background_id"] != merged[-1]["background_id"]
            and len(raw_scenes) > 2
        ):
            # Fold isolated 1-beat hop into preceding scene cleanly to avoid jittery bg flips
            merged[-1]["turns"].extend(sc["turns"])
            for c in sc.get("characters", []):
                if c not in merged[-1]["characters"]:
                    merged[-1]["characters"].append(c)
            merged[-1]["props"] = sorted(set(merged[-1]["props"]) | set(sc["props"]))
            removed_hops += 1
        else:
            merged.append(sc)
    for idx, sc in enumerate(merged, start=1):
        sc["scene_number"] = idx
        sc["scene_id"] = f"scene_{idx:02d}"
    return merged, removed_hops


def analyze_script_to_outline(
    script_input: ParsedScriptInput | str | dict[str, Any],
    *,
    language: str | None = None,
    mode: str = "deterministic",
    gemini_client: GeminiScriptClient | None = None,
    consolidate_backgrounds: bool = True,
    prune_unnecessary_props: bool = True,
) -> dict[str, Any]:
    """Analyze TXT/MD/JSON EN/TE script into structured scene/character/action/camera outline."""
    parsed = (
        script_input
        if isinstance(script_input, ParsedScriptInput)
        else load_script_input(script_input, language=language)
    )
    model_compat = check_gemini_model_compatibility()

    if mode not in ("deterministic", "gemini_fixture", "gemini_live"):
        raise ValueError(f"Unsupported analysis mode {mode!r}")

    analysis_mode_label = "deterministic_parser"
    gemini_raw_payload: dict[str, Any] | None = None
    if mode == "gemini_fixture":
        if gemini_client is None:
            raise ValueError("gemini_fixture mode requires an injected GeminiScriptClient test instance.")
        gemini_raw_payload = gemini_client.analyze_story(
            "Return structured scene breakdown JSON without inventing asset IDs.",
            parsed.raw_text,
        )
        analysis_mode_label = "gemini_fixture"
    elif mode == "gemini_live":
        from storytoon.config import load_settings

        settings = load_settings()
        client = gemini_client or GeminiScriptClient(settings)
        gemini_raw_payload = client.analyze_story(
            "Return structured bilingual scene breakdown JSON.",
            parsed.raw_text[:4000],
        )
        analysis_mode_label = "gemini_live"

    all_cast: list[str] = []
    all_backgrounds: list[str] = []
    all_props: list[str] = []
    pruned_props_all: list[str] = []
    analyzed_scenes: list[dict[str, Any]] = []

    for sc in parsed.scenes:
        combined_text = " ".join(ln.text for ln in sc.lines)
        bg_id, bg_matched = resolve_background_requirement(sc.background_hint, text_context=combined_text)
        if bg_id not in all_backgrounds:
            all_backgrounds.append(bg_id)

        line_props = [ln.prop_hint for ln in sc.lines if ln.prop_hint]
        kept_props, pruned = _filter_justified_props(
            list(dict.fromkeys(sc.props_hint + line_props)),
            combined_text,
            prune=prune_unnecessary_props,
        )
        pruned_props_all.extend(pruned)
        for p in kept_props:
            if p not in all_props:
                all_props.append(p)

        turns: list[dict[str, Any]] = []
        scene_chars: list[str] = []
        for idx, ln in enumerate(sc.lines, start=1):
            spk_id = resolve_speaker_identifier(ln.speaker_raw)
            if spk_id != "narrator" and spk_id not in scene_chars:
                scene_chars.append(spk_id)
            if spk_id != "narrator" and spk_id not in all_cast:
                all_cast.append(spk_id)
            emo = _infer_emotion(ln.text, ln.emotion_hint)
            act = _infer_action(spk_id, ln.text, ln.action_hint)
            dur = _estimate_turn_duration(ln.text, speaker_id=spk_id, language=parsed.language, emotion=emo)
            turns.append({
                "turn_id": f"s{sc.scene_number}_t{idx}",
                "speaker_id": spk_id,
                "narration_or_dialogue": "narration" if spk_id == "narrator" else "dialogue",
                "text": ln.text,  # Preserve exact verbatim text
                "emotion": emo,
                "action": act,
                "estimated_duration_seconds": dur,
            })

        lighting = sc.lighting_hint.strip().lower() if sc.lighting_hint else (
            "sunset" if bg_id == "sunset_hill_v2" else ("day" if bg_id in ("forest_pathway_v2", "peaceful_riverbank_v2", "forest_waterfall_v2") else "morning")
        )
        if lighting not in ("morning", "day", "sunset"):
            lighting = "morning"

        cam_req = sc.camera_hint.strip().lower() if sc.camera_hint else (
            "establishing_pan" if any(t["action"] == "walking" for t in turns) else "medium_conversation"
        )
        if cam_req not in ("static_wide", "medium_conversation", "establishing_pan", "slow_zoom", "pan"):
            cam_req = "static_wide"

        analyzed_scenes.append({
            "scene_id": f"scene_{sc.scene_number:02d}",
            "scene_number": sc.scene_number,
            "scene_title": sc.scene_title,
            "background_id": bg_id,
            "background_matched": bg_matched,
            "lighting_preset": lighting,
            "camera_requirement": cam_req,
            "characters": scene_chars or ["gajju_elephant", "chikki_squirrel"],
            "props": kept_props,
            "turns": turns,
        })

    consolidated_hops = 0
    if consolidate_backgrounds:
        analyzed_scenes, consolidated_hops = _merge_unjustified_short_scenes(analyzed_scenes)

    return {
        "story_id": parsed.story_id,
        "title": parsed.title,
        "moral": parsed.moral,
        "language": parsed.language,
        "source_format": parsed.source_format,
        "script_checksums": {
            "raw_sha256": parsed.raw_sha256,
            "normalized_sha256": parsed.normalized_sha256,
        },
        "analysis_mode": analysis_mode_label,
        "model_compatibility": model_compat,
        "gemini_raw_outline": gemini_raw_payload,
        "cast_character_ids": all_cast or ["gajju_elephant", "chikki_squirrel"],
        "background_ids": sorted(set(sc["background_id"] for sc in analyzed_scenes)),
        "prop_ids": all_props,
        "pruned_unnecessary_props": sorted(set(pruned_props_all)),
        "consolidated_background_hops": consolidated_hops,
        "scenes": analyzed_scenes,
    }
