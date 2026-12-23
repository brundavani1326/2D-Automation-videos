"""Generic multi-format script ingestion supporting English, Telugu, TXT, Markdown, and JSON."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

_TELUGU_CHAR_RE = re.compile(r"[\u0C00-\u0C7F]")
_SCENE_HEADER_RE = re.compile(
    r"^(?:#{1,3}\s*|SCENE\s*\d*\s*[:\-–]\s*|దృశ్యం\s*\d*\s*[:\-–]\s*)(.+)$",
    re.IGNORECASE,
)
_TAG_LINE_RE = re.compile(r"^\[([A-Za-z_\u0C00-\u0C7F ]+)\s*:\s*([^\]]+)\]$")
_SPEAKER_LINE_RE = re.compile(
    r"^([^\n:()]{1,42}?)(?:\s*\(([^)]*)\))?\s*:\s*(.+)$"
)


@dataclass(frozen=True)
class ScriptLineItem:
    """Single parsed narration or dialogue line preserving exact verbatim spoken text."""

    line_index: int
    speaker_raw: str
    text: str
    emotion_hint: str | None = None
    action_hint: str | None = None
    prop_hint: str | None = None


@dataclass(frozen=True)
class RawSceneBlock:
    """Parsed scene boundary block from raw TXT, Markdown, or JSON input."""

    scene_number: int
    scene_title: str
    background_hint: str = ""
    lighting_hint: str = ""
    camera_hint: str = ""
    props_hint: list[str] = field(default_factory=list)
    lines: list[ScriptLineItem] = field(default_factory=list)


@dataclass(frozen=True)
class ParsedScriptInput:
    """Immutable canonical representation of an ingested story script with SHA-256 checksums."""

    story_id: str
    title: str
    moral: str
    language: str
    source_format: str
    source_path: str | None
    raw_text: str
    raw_sha256: str
    normalized_sha256: str
    scenes: list[RawSceneBlock]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_checksum_payload(self) -> dict[str, Any]:
        """Return canonical dictionary payload used by approval gate hashing."""
        return {
            "story_id": self.story_id,
            "title": self.title,
            "moral": self.moral,
            "language": self.language,
            "scenes": [asdict(sc) for sc in self.scenes],
        }


def detect_script_language(text: str, explicit: str | None = None) -> str:
    """Detect `'en'` or `'te'` cleanly using Telugu Unicode script ratio."""
    if explicit:
        norm = explicit.strip().lower()
        if norm not in ("en", "te"):
            raise ValueError(f"Unsupported language {explicit!r}; expected 'en' or 'te'")
        return norm
    te_chars = len(_TELUGU_CHAR_RE.findall(text or ""))
    return "te" if te_chars >= 6 else "en"


def _slugify_story_id(title: str, fallback: str = "custom_story") -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
    return slug[:64] if slug else fallback


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_TELUGU_EMOTION_HINTS: dict[str, str] = {
    "సంతోషం": "happy",
    "ఆనందం": "happy",
    "బాధ": "sad",
    "విచారం": "sad",
    "కోపం": "angry",
    "ఆశ్చర్యం": "surprised",
    "భయం": "scared",
    "ఆసక్తి": "curious",
    "ఉత్సాహం": "excited",
    "సిగ్గు": "shy",
    "సిగ్గుపడుతూ": "shy",
}

_TELUGU_ACTION_HINTS: dict[str, str] = {
    "నడక": "walking",
    "నడుస్తూ": "walking",
    "మాట": "talking",
    "మాట్లాడుతూ": "talking",
    "వింటూ": "listening",
}


def _parse_parenthetical_hints(hint_str: str | None) -> tuple[str | None, str | None, str | None]:
    if not hint_str:
        return None, None, None
    emo = act = prop = None
    for part in [p.strip().lower() for p in hint_str.split(",") if p.strip()]:
        if part.startswith("prop="):
            prop = part.split("=", 1)[1].strip()
        elif part in {"happy", "sad", "angry", "curious", "surprised", "scared", "excited", "shy", "neutral"}:
            emo = part
        elif part in _TELUGU_EMOTION_HINTS:
            emo = _TELUGU_EMOTION_HINTS[part]
        elif part in _TELUGU_ACTION_HINTS:
            act = _TELUGU_ACTION_HINTS[part]
        else:
            act = part
    return emo, act, prop


def _parse_text_or_markdown(raw_text: str, *, language: str) -> tuple[str, str, list[RawSceneBlock]]:
    lines = [ln.strip() for ln in raw_text.splitlines()]
    title = ""
    moral = "Kindness and wisdom always shine." if language == "en" else "దయ మరియు జ్ఞానం ఎల్లప్పుడూ గెలుస్తాయి."
    scenes: list[RawSceneBlock] = []
    cur_title = "Opening Scene" if language == "en" else "ప్రారంభ దృశ్యం"
    cur_bg = ""
    cur_light = ""
    cur_cam = ""
    cur_props: list[str] = []
    cur_items: list[ScriptLineItem] = []
    global_idx = 0

    def _flush_scene() -> None:
        if cur_items:
            scenes.append(
                RawSceneBlock(
                    scene_number=len(scenes) + 1,
                    scene_title=cur_title,
                    background_hint=cur_bg,
                    lighting_hint=cur_light,
                    camera_hint=cur_cam,
                    props_hint=list(cur_props),
                    lines=list(cur_items),
                )
            )
            cur_items.clear()

    for ln in lines:
        if not ln:
            continue
        if ln.startswith("# ") and not title:
            title = ln[2:].strip()
            continue
        if ln.lower().startswith("title:") or ln.startswith("శీర్షిక:"):
            title = ln.split(":", 1)[1].strip()
            continue
        if ln.lower().startswith("moral:") or ln.startswith("నీతి:"):
            moral = ln.split(":", 1)[1].strip()
            continue

        tag_m = _TAG_LINE_RE.match(ln)
        if tag_m:
            k = tag_m.group(1).strip().lower().replace(" ", "_")
            v = tag_m.group(2).strip()
            if k in ("background", "setting", "location", "నేపథ్యం", "స్థలం"):
                cur_bg = v
            elif k == "lighting":
                cur_light = v
            elif k == "camera":
                cur_cam = v
            elif k in ("prop", "props"):
                cur_props.extend([p.strip() for p in v.split(",") if p.strip()])
            continue

        sc_m = _SCENE_HEADER_RE.match(ln)
        if sc_m and not ln.startswith("# "):
            _flush_scene()
            cur_title = sc_m.group(1).strip()
            cur_bg = cur_light = cur_cam = ""
            cur_props = []
            continue

        spk_m = _SPEAKER_LINE_RE.match(ln)
        if spk_m:
            spk_raw = spk_m.group(1).strip()
            emo, act, prop = _parse_parenthetical_hints(spk_m.group(2))
            text = spk_m.group(3).strip()
            if text:
                global_idx += 1
                cur_items.append(
                    ScriptLineItem(
                        line_index=global_idx,
                        speaker_raw=spk_raw,
                        text=text,
                        emotion_hint=emo,
                        action_hint=act,
                        prop_hint=prop,
                    )
                )
            continue

        # Fallback plain prose sentence becomes narrator beat
        global_idx += 1
        cur_items.append(
            ScriptLineItem(
                line_index=global_idx,
                speaker_raw="narrator",
                text=ln,
            )
        )

    _flush_scene()
    if not title:
        title = scenes[0].scene_title if scenes else "Untitled StoryToon Script"
    return title, moral, scenes


def _parse_json_script(payload: dict[str, Any], *, language: str) -> tuple[str, str, str | None, list[RawSceneBlock]]:
    title = str(payload.get("title") or "Untitled StoryToon Script").strip()
    moral = str(
        payload.get("moral")
        or ("Kindness and wisdom guide our path." if language == "en" else "దయ మరియు జ్ఞానం మనకు మార్గదర్శకాలు.")
    ).strip()
    story_id = str(payload.get("story_id") or "").strip() or None
    raw_scenes = payload.get("scenes") or []
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ValueError("JSON script must include a non-empty 'scenes' list.")

    blocks: list[RawSceneBlock] = []
    line_counter = 0
    for s_idx, sc in enumerate(raw_scenes, start=1):
        if not isinstance(sc, dict):
            raise ValueError(f"Scene #{s_idx} must be a JSON object.")
        s_title = str(sc.get("scene_title") or sc.get("title") or f"Scene {s_idx}").strip()
        bg_hint = str(sc.get("background") or sc.get("background_id") or sc.get("setting") or "").strip()
        light_hint = str(sc.get("lighting") or sc.get("lighting_preset") or "").strip()
        cam_hint = str(sc.get("camera") or sc.get("camera_requirement") or "").strip()
        props_raw = sc.get("props") or []
        props_list = [str(p).strip() for p in props_raw if str(p).strip()]

        raw_lines = sc.get("dialogue") or sc.get("lines") or sc.get("beats") or []
        items: list[ScriptLineItem] = []
        for entry in raw_lines:
            line_counter += 1
            if isinstance(entry, str):
                items.append(ScriptLineItem(line_index=line_counter, speaker_raw="narrator", text=entry.strip()))
            elif isinstance(entry, dict):
                txt = str(entry.get("text") or entry.get("line") or "").strip()
                if not txt:
                    continue
                items.append(
                    ScriptLineItem(
                        line_index=line_counter,
                        speaker_raw=str(entry.get("speaker") or entry.get("speaker_id") or "narrator").strip(),
                        text=txt,
                        emotion_hint=entry.get("emotion"),
                        action_hint=entry.get("action"),
                        prop_hint=entry.get("prop"),
                    )
                )
        if items:
            blocks.append(
                RawSceneBlock(
                    scene_number=len(blocks) + 1,
                    scene_title=s_title,
                    background_hint=bg_hint,
                    lighting_hint=light_hint,
                    camera_hint=cam_hint,
                    props_hint=props_list,
                    lines=items,
                )
            )
    return title, moral, story_id, blocks


def load_script_input(
    source: Path | str | dict[str, Any],
    *,
    language: str | None = None,
    format_hint: str | None = None,
    story_id_override: str | None = None,
) -> ParsedScriptInput:
    """Ingest English or Telugu story script from TXT, Markdown, JSON file path, text string, or dict."""
    source_path: str | None = None
    extra_meta: dict[str, Any] = {}

    if isinstance(source, dict):
        src_fmt = "json"
        raw_text = json.dumps(source, indent=2, ensure_ascii=False)
        lang = detect_script_language(raw_text, explicit=language or source.get("language"))
        title, moral, sid_json, scenes = _parse_json_script(source, language=lang)
        sid = story_id_override or sid_json or _slugify_story_id(title)
        extra_meta = {k: v for k, v in source.items() if k not in ("scenes",)}
    else:
        maybe_path = Path(source) if isinstance(source, Path) else None
        if maybe_path is None and isinstance(source, str) and "\n" not in source and len(source) < 260:
            cand = Path(source)
            if cand.is_file():
                maybe_path = cand

        if maybe_path is not None:
            if not maybe_path.is_file():
                raise FileNotFoundError(f"Script file not found: {maybe_path}")
            source_path = maybe_path.as_posix()
            raw_text = maybe_path.read_text(encoding="utf-8")
            ext = (format_hint or maybe_path.suffix.lstrip(".") or "txt").lower()
        else:
            raw_text = str(source)
            ext = (format_hint or ("json" if raw_text.lstrip().startswith("{") else "md")).lower()

        if not raw_text.strip():
            raise ValueError("Script input is empty.")

        if ext == "json":
            src_fmt = "json"
            parsed = json.loads(raw_text)
            lang = detect_script_language(raw_text, explicit=language or parsed.get("language"))
            title, moral, sid_json, scenes = _parse_json_script(parsed, language=lang)
            sid = story_id_override or sid_json or _slugify_story_id(title)
            extra_meta = {k: v for k, v in parsed.items() if k not in ("scenes",)}
        elif ext in ("md", "markdown", "txt"):
            src_fmt = "md" if ext in ("md", "markdown") else "txt"
            lang = detect_script_language(raw_text, explicit=language)
            title, moral, scenes = _parse_text_or_markdown(raw_text, language=lang)
            sid = story_id_override or _slugify_story_id(title)
        else:
            raise ValueError(f"Unsupported script format {ext!r}; expected txt, md, or json.")

    if not scenes:
        raise ValueError("No valid scenes or dialogue lines found in script input.")

    raw_sha = _sha256_text(raw_text)
    canonical_obj = {
        "story_id": sid,
        "title": title,
        "moral": moral,
        "language": lang,
        "scenes": [asdict(sc) for sc in scenes],
    }
    norm_sha = _sha256_text(json.dumps(canonical_obj, sort_keys=True, ensure_ascii=False))

    return ParsedScriptInput(
        story_id=sid,
        title=title,
        moral=moral,
        language=lang,
        source_format=src_fmt,
        source_path=source_path,
        raw_text=raw_text,
        raw_sha256=raw_sha,
        normalized_sha256=norm_sha,
        scenes=scenes,
        metadata=extra_meta,
    )
