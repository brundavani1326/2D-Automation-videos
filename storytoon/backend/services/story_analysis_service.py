"""Story ingestion, plain-story parsing, Gemini analysis reuse, & dialogue cartoon profile validation."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection, utc_now_iso
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.config_schemas import ScriptApprovalRecord
from storytoon.automation.human_approval_workflow import (
    DEFAULT_APPROVAL_LEDGER_PATH,
    build_asset_approval_inventory,
    verify_script_review_validity,
)
from storytoon.automation.scene_planner import plan_story_from_script
from storytoon.automation.script_analyzer import (
    BACKGROUND_KEYWORDS,
    SPEAKER_ALIASES,
    _infer_action,
    _infer_emotion,
    resolve_background_requirement,
    resolve_speaker_identifier,
)
from storytoon.automation.script_input import detect_script_language, load_script_input
from storytoon.backend.config import DialogueCartoonProfile
from storytoon.backend.schemas import ProfileOverrideSpec, StoryCreateRequest
from storytoon.config import load_settings
from storytoon.gemini_client import GeminiScriptClient
from storytoon.story_repository import StoryRepository, compute_script_checksum, normalize_title

_STRUCTURED_SCRIPT_RE = re.compile(
    r"(?m)^(?:#{1,3}\s*(?:Scene|దృశ్యం)|(?:SCENE|దృశ్యం)\s*\d+|\[(?:Background|Setting|Location|నేపథ్యం|స్థలం)\s*:|(?:Narrator|Gajju|Chikki|Koko|గజ్జు|గజ్జూ|చిక్కీ|కోకో|కథకుడు|సూత్రధారుడు)[^:\n]{0,30}:)"
)
_FILE_PATH_LIKE_RE = re.compile(r"^[^\s\"']+\.(?:md|markdown|txt|json)$", re.IGNORECASE)
_QUOTED_SPEECH_RE = re.compile(r"[\"“'‘]([^\"”'’]{3,})[\"”'’]")

_LIVE_STORY_ANALYSIS_PROMPT = """You are converting a children's Panchatantra story (ages 4-12) into a dialogue-focused 2D cartoon scene JSON matching the required schema.
Guidelines:
- Prefer 5-6 scenes, 180-240s total, >=80% natural dialogue, max 3 principal characters (gajju_elephant, chikki_squirrel, koko_monkey) plus narrator.
- Allowed simple actions only: walking, talking, listening, idle, turning, smiling, blinking, head_nodding. Avoid climbing, jumping, fighting, flying, or swimming.
- Use registered background hints (forest_clearing_v2, forest_pathway_v2, bamboo_forest_v2, peaceful_riverbank_v2, forest_waterfall_v2, sunset_hill_v2).
- Omit unnecessary props unless strictly required by the plot.
- Preserve spoken dialogue faithfully in the story's language (English or Telugu)."""


def _merge_profile(
    base: DialogueCartoonProfile,
    overrides: ProfileOverrideSpec | dict[str, Any] | None,
) -> DialogueCartoonProfile:
    if not overrides:
        return base
    raw = overrides.model_dump(exclude_none=True) if hasattr(overrides, "model_dump") else dict(overrides)
    valid = {k: v for k, v in raw.items() if hasattr(base, k) and v is not None}
    return replace(base, **valid) if valid else base


def _detect_speaker_in_fragment(text: str, default_speaker: str = "narrator") -> str:
    low = text.lower()
    for alias, cid in SPEAKER_ALIASES.items():
        if alias in low:
            return cid
    return default_speaker


def convert_plain_story_to_structured_script(
    *,
    title: str,
    moral: str,
    raw_text: str,
    language: str,
) -> str:
    """Convert plain narrative prose into structured Scene/Speaker script if not already formatted."""
    txt = str(raw_text or "").strip()
    if not txt:
        raise ValueError("Story text cannot be empty.")
    if "\n" not in txt and _FILE_PATH_LIKE_RE.match(txt):
        raise ValueError(
            "Story text looks like a file path rather than script content. Upload the file using 'Upload TXT / MD / JSON' or paste the full script."
        )

    # Preserve structured TXT/MD/JSON scripts verbatim
    if txt.startswith("{") or _STRUCTURED_SCRIPT_RE.search(txt):
        return txt

    # Plain prose fallback: split paragraphs / sentences cleanly into scenes & dialogue beats
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", txt) if p.strip()]
    if len(paragraphs) == 1:
        # Split dense single-paragraph story into 1-2 sentence chunks
        sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", paragraphs[0]) if s.strip()]
        chunks: list[str] = []
        buf: list[str] = []
        for sent in sentences:
            buf.append(sent)
            if len(buf) >= 2:
                chunks.append(" ".join(buf))
                buf.clear()
        if buf:
            chunks.append(" ".join(buf))
        paragraphs = chunks or [txt]

    lines_out: list[str] = [f"# {title}", f"Moral: {moral}", ""]
    last_bg = "forest_clearing_v2"
    cast_seen: list[str] = []

    for sc_idx, para in enumerate(paragraphs, start=1):
        bg_id, _ = resolve_background_requirement("", text_context=para)
        # Keep location continuity if paragraph doesn't explicitly mention a setting
        if not any(kw in para.lower() for kws, _ in BACKGROUND_KEYWORDS for kw in kws):
            bg_id = last_bg
        last_bg = bg_id

        lines_out.append(f"## Scene {sc_idx}: Story Moment {sc_idx}")
        lines_out.append(f"[Background: {bg_id}]")

        # Extract sentences within paragraph cleanly
        sents = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", para) if s.strip()]
        for sent in sents:
            quote_m = _QUOTED_SPEECH_RE.search(sent)
            if quote_m:
                spoken = quote_m.group(1).strip()
                surrounding = (sent[: quote_m.start()] + " " + sent[quote_m.end() :]).strip()
                spk = _detect_speaker_in_fragment(surrounding, default_speaker=(cast_seen[0] if cast_seen else "gajju_elephant"))
                if spk == "narrator":
                    spk = "gajju_elephant"
                if spk not in cast_seen:
                    cast_seen.append(spk)
                emo = _infer_emotion(sent, None)
                act = _infer_action(spk, sent, None)
                if act not in ("walking", "talking", "listening", "idle"):
                    act = "talking"
                disp = spk.split("_")[0].title()
                lines_out.append(f"{disp} ({emo}, {act}): {spoken}")
            else:
                spk_hint = _detect_speaker_in_fragment(sent, default_speaker="narrator")
                if spk_hint != "narrator" and spk_hint not in cast_seen:
                    cast_seen.append(spk_hint)
                lines_out.append(f"Narrator: {sent}")
        lines_out.append("")

    return "\n".join(lines_out).strip() + "\n"


def _gemini_payload_to_script_dict(
    *,
    story_id: str,
    title: str,
    moral: str,
    language: str,
    gemini_payload: dict[str, Any],
) -> dict[str, Any]:
    """Normalize Gemini JSON output into load_script_input JSON schema cleanly."""
    scenes_out: list[dict[str, Any]] = []
    for idx, sc in enumerate(gemini_payload.get("scenes") or [], start=1):
        turns_in = sc.get("dialogue") or sc.get("lines") or sc.get("turns") or []
        norm_lines: list[dict[str, Any]] = []
        for ln in turns_in:
            if isinstance(ln, str):
                norm_lines.append({"speaker": "narrator", "text": ln.strip()})
                continue
            txt = str(ln.get("text") or ln.get("line") or "").strip()
            if not txt:
                continue
            spk = str(ln.get("speaker") or ln.get("speaker_name") or ln.get("speaker_id") or "narrator").strip()
            norm_lines.append({
                "speaker": resolve_speaker_identifier(spk),
                "text": txt,
                "emotion": ln.get("emotion"),
                "action": ln.get("action"),
            })
        if norm_lines:
            scenes_out.append({
                "scene_title": str(sc.get("scene_title") or sc.get("title") or f"Scene {idx}"),
                "background": str(sc.get("background_id") or sc.get("setting") or sc.get("background") or ""),
                "props": list(sc.get("props") or []),
                "dialogue": norm_lines,
            })
    if not scenes_out:
        raise ValueError("Gemini structured analysis returned zero valid scenes.")
    return {
        "story_id": story_id,
        "title": str(gemini_payload.get("title") or title),
        "moral": str(gemini_payload.get("moral") or moral),
        "language": language,
        "scenes": scenes_out,
    }


def evaluate_dialogue_cartoon_profile(
    blueprint: dict[str, Any],
    *,
    profile: DialogueCartoonProfile = DialogueCartoonProfile(),
) -> dict[str, Any]:
    """Check dialogue-focused children's cartoon rules (4-12 yrs, 180-240s, >=80% dialogue, simple actions)."""
    scenes = blueprint.get("scenes", [])
    total_turns = 0
    dialogue_turns = 0
    narration_turns = 0
    dialogue_dur = 0.0
    total_dur = float(blueprint.get("duration_summary", {}).get("total_estimated_seconds") or 0.0)
    disallowed_hits: list[dict[str, Any]] = []
    excessive_prop_scenes: list[str] = []

    allowed_set = set(profile.allowed_simple_actions)
    disallowed_set = set(profile.disallowed_complex_actions)

    for sc in scenes:
        props = sc.get("props", [])
        if len(props) > profile.max_props_per_scene:
            excessive_prop_scenes.append(sc["scene_id"])
        for t in sc.get("turns", []):
            total_turns += 1
            act = str(t.get("action") or "talking").strip().lower()
            tdur = float(t.get("estimated_duration_seconds") or 0.0)
            if t.get("narration_or_dialogue") == "dialogue":
                dialogue_turns += 1
                dialogue_dur += tdur
            else:
                narration_turns += 1
            if t.get("speaker_id") != "narrator" and (act in disallowed_set or act not in allowed_set):
                disallowed_hits.append({
                    "scene_id": sc["scene_id"],
                    "turn_id": t["turn_id"],
                    "speaker_id": t["speaker_id"],
                    "action": act,
                })

    ratio = round(dialogue_turns / max(1, total_turns), 3)
    chars_count = len([c for c in blueprint.get("cast", {}).get("character_ids", []) if c != "narrator"])
    scenes_count = len(scenes)
    unsupported = list(blueprint.get("capability_report", {}).get("unsupported_actions", []))

    recommendations: list[str] = []
    if ratio < profile.min_dialogue_ratio:
        recommendations.append(
            f"Dialogue share is {ratio:.0%}; children's profile recommends >= {profile.min_dialogue_ratio:.0%} dialogue."
        )
    if chars_count > profile.max_principal_characters:
        recommendations.append(
            f"{chars_count} principal characters found; keep <= {profile.max_principal_characters} for clean focus."
        )
    if not (profile.recommended_scenes_min <= scenes_count <= profile.recommended_scenes_max):
        recommendations.append(
            f"Scene count is {scenes_count}; recommended range is {profile.recommended_scenes_min}-{profile.recommended_scenes_max} scenes."
        )
    if not (profile.target_duration_min_seconds <= total_dur <= profile.target_duration_max_seconds):
        recommendations.append(
            f"Estimated duration is {total_dur:.1f}s; full-episode target is "
            f"{profile.target_duration_min_seconds:.0f}-{profile.target_duration_max_seconds:.0f}s (hard cap {profile.hard_max_duration_seconds:.0f}s)."
        )
    if disallowed_hits:
        recommendations.append(
            f"Complex physical actions flagged ({len(disallowed_hits)}); replace climbing/jumping/fighting with walking/talking/listening/head turns."
        )
    if excessive_prop_scenes:
        recommendations.append(f"Avoid unnecessary props in scenes: {excessive_prop_scenes}.")

    return {
        "target_audience": profile.target_audience,
        "min_age": profile.min_age,
        "max_age": profile.max_age,
        "dialogue_turns": dialogue_turns,
        "narration_turns": narration_turns,
        "total_turns": total_turns,
        "dialogue_ratio": ratio,
        "min_dialogue_ratio": profile.min_dialogue_ratio,
        "dialogue_duration_seconds": round(dialogue_dur, 2),
        "estimated_duration_seconds": total_dur,
        "target_duration_range_seconds": [profile.target_duration_min_seconds, profile.target_duration_max_seconds],
        "hard_max_duration_seconds": profile.hard_max_duration_seconds,
        "principal_characters_count": chars_count,
        "max_principal_characters": profile.max_principal_characters,
        "scenes_count": scenes_count,
        "recommended_scenes_range": [profile.recommended_scenes_min, profile.recommended_scenes_max],
        "disallowed_actions": disallowed_hits,
        "unsupported_actions": unsupported,
        "excessive_prop_scenes": excessive_prop_scenes,
        "within_hard_duration_cap": total_dur <= profile.hard_max_duration_seconds,
        "simple_actions_only": len(disallowed_hits) == 0 and len(unsupported) == 0,
        "meets_all_guidelines": (
            ratio >= profile.min_dialogue_ratio
            and chars_count <= profile.max_principal_characters
            and profile.recommended_scenes_min <= scenes_count <= profile.recommended_scenes_max
            and profile.target_duration_min_seconds <= total_dur <= profile.target_duration_max_seconds
            and not disallowed_hits
            and not unsupported
            and not excessive_prop_scenes
        ),
        "recommendations": recommendations,
    }


def _slugify_story_id(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
    base = slug[:50] if slug else "story"
    short_hash = hashlib.sha256(title.encode("utf-8")).hexdigest()[:6]
    return f"{base}_{short_hash}"


def register_or_update_story_from_api(
    req: StoryCreateRequest,
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
    profile_defaults: DialogueCartoonProfile = DialogueCartoonProfile(),
) -> dict[str, Any]:
    """Persist a user story (plain prose or structured script) safely at `script_draft` status."""
    repo = StoryRepository(db_path=db_path)
    lang = detect_script_language(req.story_text, explicit=req.language)
    if lang == "en" and len(re.findall(r"[\u0C00-\u0C7F]", req.story_text or "")) >= 20:
        raise ValueError(
            "Detected Telugu script content while language='en' was selected. Select Telugu ('te') to register Telugu stories."
        )
    sid = req.story_id or _slugify_story_id(req.title)
    profile = _merge_profile(profile_defaults, req.profile_overrides)

    with get_connection(db_path) as conn:
        prev_row = conn.execute(
            "SELECT language, script_checksum_sha256 FROM stories WHERE story_id = ?;",
            (sid,),
        ).fetchone()

    # Preview structure deterministically for metadata without auto-approving!
    structured = convert_plain_story_to_structured_script(
        title=req.title,
        moral=req.moral,
        raw_text=req.story_text,
        language=lang,
    )
    parsed_preview = load_script_input(structured, language=lang, story_id_override=sid)
    bp = plan_story_from_script(parsed_preview, language=lang, analysis_mode="deterministic", db_path=db_path)
    est_dur = min(299.0, max(1.0, float(bp["duration_summary"]["total_estimated_seconds"])))
    voices = bp.get("cast", {}).get("gemini_voices", {})
    narr_vid = (voices.get("narrator") or {}).get("voice_profile_id")

    # Never alter an already-approved story silently without resetting review_status -> script_draft
    row = repo.register_story(
        story_id=sid,
        title=req.title,
        moral=req.moral,
        theme_id=req.theme_id,
        origin_type="backend_api_user_story",
        original_script=req.story_text,
        language=lang,
        target_audience=profile.target_audience,
        minimum_age=profile.min_age,
        maximum_age=profile.max_age,
        target_duration_seconds=req.target_duration_seconds,
        maximum_duration_seconds=profile.hard_max_duration_seconds,
        estimated_duration_seconds=est_dur,
        narrator_voice_id=narr_vid,
        character_voice_profiles=voices,
        required_characters=bp["requirements"]["characters"],
        required_environments=bp["requirements"]["backgrounds"],
        required_props=bp["requirements"]["props"],
        review_status="script_draft",
        upsert=True,
    )
    new_sha = compute_script_checksum(req.story_text)
    if prev_row and (prev_row["language"] != lang or prev_row["script_checksum_sha256"] != new_sha):
        # Invalidate incompatible blueprints when story language or script changes across versions
        with get_connection(db_path) as conn:
            conn.execute(
                "DELETE FROM story_blueprints WHERE story_id = ? AND (language != ? OR script_checksum_sha256 != ?);",
                (sid, lang, new_sha or ""),
            )
    result: dict[str, Any] = {"story": row, "analysis": None}
    if req.auto_analyze:
        result["analysis"] = analyze_and_persist_story(
            sid,
            analysis_mode="deterministic",
            api_authorized=False,
            profile_overrides=req.profile_overrides,
            profile_defaults=profile_defaults,
            db_path=db_path,
        )
    return result


def inspect_story_asset_readiness(
    blueprint: dict[str, Any],
    *,
    story_id: str,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
    db_path: Path | str = DEFAULT_DB_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Compute DB asset selection, selected checksums, pending approvals, & explicit missing-assets report."""
    # Prefer review resolution to inspect full asset matches, then verify approval ledger + DB strictly
    review_res = resolve_blueprint_assets(blueprint, mode="review", db_path=db_path, base_root=base_root)
    resolved_plan = review_res["resolved_scene_plan"]
    inv = build_asset_approval_inventory(db_path=db_path, ledger_path=ledger_path, base_root=base_root)
    inv_map = {(it["asset_type"], it["asset_id"]): it for it in inv["items"]}

    script_sha = blueprint["script_checksums"]["normalized_sha256"]
    script_chk = verify_script_review_validity(
        story_id=story_id,
        current_script_checksum=script_sha,
        ledger_path=ledger_path,
    )

    cap = blueprint.get("capability_report", {})
    missing_assets = {
        "missing_characters": list(cap.get("missing_characters", [])),
        "missing_backgrounds": list(cap.get("missing_backgrounds", [])),
        "missing_props": list(cap.get("missing_props", [])),
        "missing_voices": list(cap.get("missing_voices", [])),
        "unsupported_actions": list(cap.get("unsupported_actions", [])),
    }
    has_missing_assets = any(bool(v) for v in missing_assets.values())

    selected_assets_summary: dict[str, Any] = {
        "characters": {},
        "backgrounds": {},
        "voices": {},
        "props": {},
    }
    pending_approvals: list[dict[str, str]] = []
    if not script_chk["approved"]:
        pending_approvals.append({
            "asset_type": "script",
            "asset_id": story_id,
            "status": str(script_chk["status"]),
            "reason": str(script_chk["reason"]),
        })

    for cid, cinfo in resolved_plan.get("selected_characters", {}).items():
        it = inv_map.get(("character", cid))
        eff = it["effective_status"] if it else cinfo.get("approval_status", "pending_review")
        selected_assets_summary["characters"][cid] = {
            "checksum_sha256": cinfo.get("checksum_sha256", ""),
            "approval_status": eff,
            "stale_invalidated": bool(it.get("stale_invalidated")) if it else False,
        }
        if eff != "approved":
            pending_approvals.append({"asset_type": "character", "asset_id": cid, "status": eff, "reason": f"Character '{cid}' is {eff}"})

    for sc in resolved_plan.get("scenes", []):
        bg = sc.get("selected_background", {})
        bid = bg.get("background_id")
        if bid and bid not in selected_assets_summary["backgrounds"]:
            it = inv_map.get(("background", bid))
            eff = it["effective_status"] if it else bg.get("approval_status", "pending_review")
            selected_assets_summary["backgrounds"][bid] = {
                "checksum_sha256": bg.get("checksum_sha256", ""),
                "approval_status": eff,
                "stale_invalidated": bool(it.get("stale_invalidated")) if it else False,
            }
            if eff != "approved":
                pending_approvals.append({"asset_type": "background", "asset_id": bid, "status": eff, "reason": f"Background '{bid}' is {eff}"})
        for pr in sc.get("props", []):
            pid = pr["prop_id"]
            if pid not in selected_assets_summary["props"]:
                selected_assets_summary["props"][pid] = {
                    "checksum_sha256": pr.get("checksum_sha256", ""),
                    "approval_status": pr.get("approval_status", "pending_review"),
                }

    for vk, vinfo in resolved_plan.get("selected_voices", {}).items():
        vpid = vinfo["voice_profile_id"]
        it = inv_map.get(("voice_profile", vpid))
        eff = it["effective_status"] if it else vinfo.get("approval_status", "pending_review")
        selected_assets_summary["voices"][vpid] = {
            "role": vk,
            "voice_id": vinfo.get("voice_id"),
            "language": resolved_plan.get("language"),
            "checksum_sha256": it.get("current_checksum", "") if it else "",
            "approval_status": eff,
        }
        if eff != "approved":
            pending_approvals.append({"asset_type": "voice_profile", "asset_id": vpid, "status": eff, "reason": f"Voice '{vpid}' is {eff}"})

    return {
        "script_checksum": script_sha,
        "script_approval": script_chk,
        "selected_assets": selected_assets_summary,
        "missing_assets_report": {**missing_assets, "has_missing_assets": has_missing_assets},
        "pending_approvals": pending_approvals,
        "all_assets_approved": len(pending_approvals) == 0 and not has_missing_assets,
        "resolved_scene_plan": resolved_plan,
    }


def analyze_and_persist_story(
    story_id: str,
    *,
    analysis_mode: str = "deterministic",
    api_authorized: bool = False,
    allow_live_setting: bool = False,
    consolidate_backgrounds: bool = True,
    prune_unnecessary_props: bool = True,
    force_reanalyze: bool = False,
    profile_overrides: ProfileOverrideSpec | dict[str, Any] | None = None,
    profile_defaults: DialogueCartoonProfile = DialogueCartoonProfile(),
    gemini_client: GeminiScriptClient | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Analyze story once, persist validated blueprint in SQLite (no duplicate LLM calls), & return readiness."""
    repo = StoryRepository(db_path=db_path)
    story = repo.get_story(story_id)
    lang = "te" if story["language"] == "te" else "en"
    raw_script = str(story.get("original_script") or "").strip()
    if not raw_script:
        raise ValueError(f"Story '{story_id}' has no script or story_text yet; cannot analyze empty concept draft.")

    mode_label = "gemini_live" if analysis_mode == "gemini_live" else "deterministic_parser"
    raw_sha = compute_script_checksum(raw_script) or hashlib.sha256(raw_script.encode("utf-8")).hexdigest()

    # Check persisted blueprint first to eliminate duplicate analysis API calls!
    if not force_reanalyze and profile_overrides is None:
        with get_connection(db_path) as conn:
            row = conn.execute(
                """
                SELECT * FROM story_blueprints
                WHERE story_id = ? AND script_checksum_sha256 = ? AND language = ? AND analysis_mode = ?
                ORDER BY updated_at DESC LIMIT 1;
                """,
                (story_id, raw_sha, lang, mode_label),
            ).fetchone()
        if row:
            blueprint = json.loads(row["blueprint_json"])
            profile_rep = json.loads(row["generation_profile_json"])
            readiness = inspect_story_asset_readiness(
                blueprint, story_id=story_id, ledger_path=ledger_path, db_path=db_path, base_root=base_root
            )
            return {
                "blueprint_id": row["blueprint_id"],
                "story_id": story_id,
                "language": lang,
                "analysis_mode": mode_label,
                "reused_persisted_blueprint": True,
                "live_api_calls": 0,
                "raw_script_checksum": raw_sha,
                "blueprint": blueprint,
                "dialogue_profile_report": profile_rep,
                "asset_readiness": readiness,
            }

    profile = _merge_profile(profile_defaults, profile_overrides)
    live_calls = 0

    if analysis_mode == "gemini_live":
        if not api_authorized:
            raise PermissionError("Live Gemini story analysis blocked: requires api_authorized=True.")
        if gemini_client is None:
            if not allow_live_setting:
                raise PermissionError(
                    "Live Gemini story analysis blocked by server config (STORYTOON_ALLOW_LIVE_GEMINI_ANALYSIS=false)."
                )
            settings = load_settings()
            gemini_client = GeminiScriptClient(settings)
        gem_payload = gemini_client.analyze_story(
            _LIVE_STORY_ANALYSIS_PROMPT,
            f"Title: {story['title']}\nMoral: {story['moral']}\nLanguage: {lang}\n\n{raw_script[:6000]}",
        )
        live_calls = 1
        structured_src: Any = _gemini_payload_to_script_dict(
            story_id=story_id,
            title=story["title"],
            moral=story["moral"],
            language=lang,
            gemini_payload=gem_payload,
        )
        blueprint = plan_story_from_script(
            structured_src,
            language=lang,
            analysis_mode="deterministic",
            db_path=db_path,
            consolidate_backgrounds=consolidate_backgrounds,
            prune_unnecessary_props=prune_unnecessary_props,
        )
        blueprint["analysis_mode"] = "gemini_live"
        blueprint["gemini_raw_outline"] = gem_payload
    else:
        structured_txt = convert_plain_story_to_structured_script(
            title=story["title"],
            moral=story["moral"],
            raw_text=raw_script,
            language=lang,
        )
        parsed = load_script_input(structured_txt, language=lang, story_id_override=story_id)
        blueprint = plan_story_from_script(
            parsed,
            language=lang,
            analysis_mode="deterministic",
            db_path=db_path,
            consolidate_backgrounds=consolidate_backgrounds,
            prune_unnecessary_props=prune_unnecessary_props,
        )

    # Pin story_id cleanly to the DB story_id & stamp canonical checksums
    blueprint["story_id"] = story_id
    profile_rep = evaluate_dialogue_cartoon_profile(blueprint, profile=profile)
    bp_id = f"{story_id}_v{int(story['story_version'])}_{raw_sha[:10]}_{mode_label[:4]}"
    now = utc_now_iso()

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO story_blueprints (
                blueprint_id, story_id, story_version, script_checksum_sha256, language,
                analysis_mode, generation_profile_json, blueprint_json,
                dialogue_ratio, scenes_count, estimated_duration_seconds, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (story_id, script_checksum_sha256, language, analysis_mode) DO UPDATE SET
                blueprint_id=excluded.blueprint_id,
                story_version=excluded.story_version,
                generation_profile_json=excluded.generation_profile_json,
                blueprint_json=excluded.blueprint_json,
                dialogue_ratio=excluded.dialogue_ratio,
                scenes_count=excluded.scenes_count,
                estimated_duration_seconds=excluded.estimated_duration_seconds,
                updated_at=excluded.updated_at;
            """,
            (
                bp_id,
                story_id,
                int(story["story_version"]),
                raw_sha,
                lang,
                mode_label,
                json.dumps(profile_rep, ensure_ascii=False),
                json.dumps(blueprint, ensure_ascii=False),
                float(profile_rep["dialogue_ratio"]),
                int(profile_rep["scenes_count"]),
                min(300.0, float(blueprint["duration_summary"]["total_estimated_seconds"])),
                now,
                now,
            ),
        )
        # Update estimated duration & requirements safely WITHOUT altering approval status!
        conn.execute(
            """
            UPDATE stories SET
                estimated_duration_seconds = ?,
                required_characters_json = ?,
                required_environments_json = ?,
                required_props_json = ?,
                updated_at = ?
            WHERE story_id = ?;
            """,
            (
                min(300.0, float(blueprint["duration_summary"]["total_estimated_seconds"])),
                json.dumps(blueprint["requirements"]["characters"]),
                json.dumps(blueprint["requirements"]["backgrounds"]),
                json.dumps(blueprint["requirements"]["props"]),
                now,
                story_id,
            ),
        )

    readiness = inspect_story_asset_readiness(
        blueprint, story_id=story_id, ledger_path=ledger_path, db_path=db_path, base_root=base_root
    )
    return {
        "blueprint_id": bp_id,
        "story_id": story_id,
        "language": lang,
        "analysis_mode": mode_label,
        "reused_persisted_blueprint": False,
        "live_api_calls": live_calls,
        "raw_script_checksum": raw_sha,
        "blueprint": blueprint,
        "dialogue_profile_report": profile_rep,
        "asset_readiness": readiness,
    }


def get_latest_persisted_blueprint(
    story_id: str,
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM story_blueprints WHERE story_id = ? ORDER BY updated_at DESC, rowid DESC LIMIT 1;",
            (story_id,),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["generation_profile"] = json.loads(item.pop("generation_profile_json"))
    item["blueprint"] = json.loads(item.pop("blueprint_json"))
    return item
