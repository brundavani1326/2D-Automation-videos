"""Story complexity validator enforcing natural walking/talking/listening over complicated actions & clutter."""

from __future__ import annotations

from typing import Any

from storytoon.automation.semantic_action_mapper import SEMANTIC_ACTION_SPECS

SIMPLE_PREFERRED_ACTIONS: frozenset[str] = frozenset({
    "idle",
    "walking",
    "turning",
    "talking",
    "listening",
    "reacting",
    "head_nodding",
    "happy_reaction",
    "blinking",
    "ear_movement",
    "tail_movement",
    "trunk_movement",
    "paw_gestures",
})


def evaluate_story_complexity(
    analyzed_story: dict[str, Any],
    *,
    max_props_per_scene: int = 1,
    min_simple_action_ratio: float = 0.70,
) -> dict[str, Any]:
    """Score script complexity, flag acrobatic/complicated actions, unnecessary props, & excessive bg hops."""
    scenes = analyzed_story.get("scenes", [])
    total_beats = 0
    simple_beats = 0
    complicated_actions: list[dict[str, Any]] = []
    unnecessary_bg_switches = 0
    excessive_prop_scenes: list[str] = []

    prev_bg = None
    for sc in scenes:
        bg = sc.get("background_id")
        turns = sc.get("turns") or sc.get("lines") or []
        # Flag very brief consecutive scene switches with different backgrounds
        if prev_bg is not None and bg != prev_bg and len(turns) <= 1:
            unnecessary_bg_switches += 1
        prev_bg = bg

        props = sc.get("props", [])
        if len(props) > max_props_per_scene:
            excessive_prop_scenes.append(str(sc.get("scene_id") or sc.get("scene_number")))

        for ln in turns:
            total_beats += 1
            act = str(ln.get("action") or "talking").strip().lower()
            if act in SIMPLE_PREFERRED_ACTIONS or act in SEMANTIC_ACTION_SPECS:
                simple_beats += 1
            else:
                complicated_actions.append({
                    "scene_number": sc.get("scene_number"),
                    "speaker_id": ln.get("speaker_id"),
                    "action": act,
                })

    simple_ratio = round(simple_beats / max(1, total_beats), 3)
    complexity_score = round(
        (1.0 - simple_ratio) * 60.0 + unnecessary_bg_switches * 15.0 + len(excessive_prop_scenes) * 12.0,
        2,
    )
    tier = "simple_natural" if complexity_score <= 15.0 else ("moderate" if complexity_score <= 35.0 else "high")
    recommendations: list[str] = []
    if complicated_actions:
        recommendations.append(
            f"Replace or simplify {len(complicated_actions)} non-standard actions toward walking/talking/listening."
        )
    if unnecessary_bg_switches > 0:
        recommendations.append("Consolidate single-line location jumps to preserve scene visual continuity.")
    if excessive_prop_scenes:
        recommendations.append("Remove decorative props not strictly referenced by dialogue or plot.")

    return {
        "total_beats": total_beats,
        "simple_action_beats": simple_beats,
        "simple_action_ratio": simple_ratio,
        "min_required_simple_ratio": min_simple_action_ratio,
        "complicated_actions_flagged": complicated_actions,
        "unnecessary_bg_switches": unnecessary_bg_switches,
        "excessive_prop_scenes": excessive_prop_scenes,
        "complexity_score": complexity_score,
        "complexity_tier": tier,
        "recommendations": recommendations,
        "passed": simple_ratio >= min_simple_action_ratio and not complicated_actions and unnecessary_bg_switches == 0,
    }
