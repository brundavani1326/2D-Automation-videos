"""UTF-8 English and Telugu subtitle generator with SRT and WebVTT export."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _fmt_srt_time(sec: float) -> str:
    ms = max(0, int(round(float(sec) * 1000.0)))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms_rem = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms_rem:03d}"


def _fmt_vtt_time(sec: float) -> str:
    ms = max(0, int(round(float(sec) * 1000.0)))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms_rem = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms_rem:03d}"


def generate_subtitles_from_timing(
    *,
    dialogue_timing: dict[str, Any],
    language: str,
) -> dict[str, Any]:
    """Build exact UTF-8 audio-timed subtitle cues plus formatted SRT & WebVTT documents."""
    lang = "te" if str(language).lower().startswith("te") else "en"
    font_family = (
        "Noto Sans Telugu, Nirmala UI, sans-serif"
        if lang == "te"
        else "Nunito, Segoe UI, Arial, sans-serif"
    )
    cues: list[dict[str, Any]] = []
    srt_blocks: list[str] = []
    vtt_blocks: list[str] = ["WEBVTT", ""]

    for idx, ev in enumerate(dialogue_timing.get("events", []), start=1):
        start_s = float(ev["start_s"])
        end_s = float(ev["end_s"])
        text = str(ev["text"]).strip()
        spk = ev["speaker_id"]

        cues.append({
            "index": idx,
            "scene_id": ev["scene_id"],
            "turn_id": ev["turn_id"],
            "speaker_id": spk,
            "start_s": start_s,
            "end_s": end_s,
            "text": text,
        })
        srt_blocks.append(f"{idx}\n{_fmt_srt_time(start_s)} --> {_fmt_srt_time(end_s)}\n{text}\n")
        vtt_blocks.append(f"{_fmt_vtt_time(start_s)} --> {_fmt_vtt_time(end_s)}\n{text}\n")

    return {
        "language": lang,
        "font_family": font_family,
        "cue_count": len(cues),
        "cues": cues,
        "srt_text": "\n".join(srt_blocks),
        "vtt_text": "\n".join(vtt_blocks),
    }


def write_subtitle_files(
    subtitle_bundle: dict[str, Any],
    *,
    srt_path: Path,
    vtt_path: Path,
) -> dict[str, str]:
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    vtt_path.parent.mkdir(parents=True, exist_ok=True)
    srt_path.write_text(subtitle_bundle["srt_text"], encoding="utf-8")
    vtt_path.write_text(subtitle_bundle["vtt_text"], encoding="utf-8")
    return {"srt_path": srt_path.as_posix(), "vtt_path": vtt_path.as_posix()}
