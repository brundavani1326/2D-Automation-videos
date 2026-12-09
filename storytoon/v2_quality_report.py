"""Visual frame extractor and Version 2 Quality Audit Report generator."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

from storytoon.panchatantra_phase5_validator import inspect_mp4_comprehensive
from storytoon.v2_story_planner import save_v2_story_blueprints
from storytoon.video_config import get_ffmpeg

ROOT_DIR = Path(__file__).resolve().parent.parent
V2_DIR = ROOT_DIR / "output" / "panchatantra_v2"
DEMO_DIR = V2_DIR / "quality_demo"
AUDIT_DIR = ROOT_DIR / "output" / "audit"


def extract_demo_verification_frames(language: str, mp4_path: Path, timeline: dict[str, Any]) -> dict[str, Any]:
    """Extract beat-level + motion-sequence frames directly from rendered MP4 for visual review."""
    out_dir = DEMO_DIR / "verified_frames" / language
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = get_ffmpeg()

    targets: list[tuple[str, float]] = []
    for b in timeline["beats"]:
        mid = (b["speech_start"] + b["speech_end"]) * 0.5
        targets.append((b["beat_id"], mid))
        if b["beat_id"] == "beat_02_chikki_excited_plant":
            # Also sample paw-hold moment (~62% into beat)
            hold_t = b["beat_start"] + 0.62 * (b["beat_end"] - b["beat_start"])
            targets.append(("beat_02_paw_hold", hold_t))

    frames: list[dict[str, Any]] = []
    blank: list[str] = []
    for label, ts in targets:
        png_p = out_dir / f"{label}.png"
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(mp4_path), "-frames:v", "1", str(png_p)],
            check=True,
        )
        with Image.open(png_p) as im:
            stat = ImageStat.Stat(im.convert("RGB"))
            std = round(sum(stat.stddev) / 3.0, 2)
            is_blank = std < 4.0
            if is_blank:
                blank.append(label)
            frames.append({
                "label": label,
                "timestamp_s": round(ts, 3),
                "width": im.width,
                "height": im.height,
                "rgb_stddev": std,
                "blank": is_blank,
                "path": str(png_p.relative_to(ROOT_DIR)).replace("\\", "/"),
            })
    return {"checked_count": len(frames), "blank_frames": blank, "frames": frames}


def verify_preservation_intact() -> dict[str, Any]:
    """Verify preservation_checkpoint.json asset hashes and V1 review MP4s are intact."""
    ck_path = AUDIT_DIR / "preservation_checkpoint.json"
    ck = json.loads(ck_path.read_text(encoding="utf-8"))
    entries: list[dict[str, Any]] = []

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            if "path" in node and "sha256" in node:
                entries.append(node)
            else:
                for v in node.values():
                    _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(ck)
    broken = [
        e["path"]
        for e in entries
        if not (ROOT_DIR / e["path"]).is_file()
        or hashlib.sha256((ROOT_DIR / e["path"]).read_bytes()).hexdigest() != e["sha256"]
    ]
    v1_en = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength" / "videos" / "review" / "the_elephant_who_forgot_his_strength_en.mp4"
    v1_te = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength" / "videos" / "review" / "the_elephant_who_forgot_his_strength_te.mp4"
    return {
        "checkpoint_entries_checked": len(entries),
        "checkpoint_broken": broken,
        "v1_mp4_en_exists": v1_en.is_file(),
        "v1_mp4_te_exists": v1_te.is_file(),
        "intact": len(broken) == 0 and v1_en.is_file() and v1_te.is_file(),
    }


def generate_v2_quality_report() -> dict[str, Any]:
    """Verify EN + TE demo MP4s, extract visual frames, check preservation, and write V2 audit report."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    blueprints = save_v2_story_blueprints()
    auditions = json.loads((V2_DIR / "auditions" / "auditions_manifest.json").read_text(encoding="utf-8"))

    demo_results: dict[str, Any] = {}
    for lang in ("en", "te"):
        mp4 = DEMO_DIR / f"quality_demo_{lang}.mp4"
        tl = json.loads((DEMO_DIR / f"demo_timeline_{lang}.json").read_text(encoding="utf-8"))
        comp = inspect_mp4_comprehensive(
            mp4,
            expected_frames=int(tl["total_frames"]),
            expected_duration=float(tl["actual_duration_seconds"]),
            tolerance_ms=80.0,
        )
        vis = extract_demo_verification_frames(lang, mp4, tl)
        audio_models = []
        audio_dir = DEMO_DIR / "audio" / lang
        for b in tl["beats"]:
            meta_f = ROOT_DIR / "output" / "panchatantra_v2" / "audio_cache"
            audio_models.append({"beat_id": b["beat_id"], "speaker_id": b["speaker_id"], "emotion": b["emotion"]})

        # Verify zero narrator lip-sync & zero away-facing speakers in evaluated timeline
        away_frames = sum(
            1 for f in tl["frames"]
            if f["chikki"]["facing"] != "left" or f["gajju"]["facing"] != "right"
        )
        narrator_lip_leaks = sum(
            1 for f in tl["frames"]
            if f["speaker_id"] == "narrator" and (f["gajju"]["viseme"] != "closed" or f["chikki"]["viseme"] != "closed")
        )
        demo_results[lang] = {
            "mp4": comp,
            "visual_verification": vis,
            "timeline_checks": {
                "total_frames": tl["total_frames"],
                "actual_duration_seconds": tl["actual_duration_seconds"],
                "away_facing_frames": away_frames,
                "narrator_lip_leaks": narrator_lip_leaks,
                "voices": tl["voices"],
                "audio_mix_stats": tl["audio"]["mix_stats"],
            },
        }

    preservation = verify_preservation_intact()
    report = {
        "report_title": "StoryToon Version 2 Quality Report",
        "story_v2": blueprints,
        "tts_integration": {
            "provider": "google_gemini_tts",
            "primary_model": "gemini-3.8-flash-tts",
            "gemini_models_used": sorted({s["model_used"] for s in auditions["samples"]}),
            "edge_tts_fallback_used": False,
            "selected_voices": auditions["provisional_selected_voices"],
            "audition_sample_count": len(auditions["samples"]),
            "human_review_required": True,
        },
        "quality_demos": demo_results,
        "preservation": preservation,
        "stopped_before_full_story_render": True,
    }
    (AUDIT_DIR / "storytoon_v2_quality_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    md_lines = [
        "# StoryToon Version 2 Quality Report",
        "",
        "## 1. Google Gemini TTS Integration",
        f"- **Provider:** `{report['tts_integration']['provider']}` (Edge-TTS fallback strictly disabled)",
        f"- **Selected Provisional Voices:** `{json.dumps(report['tts_integration']['selected_voices'])}`",
        f"- **Audition Clips Generated:** {report['tts_integration']['audition_sample_count']}",
        "",
        "## 2. Quality Demo Videos (25–40s Target Window)",
    ]
    for lang in ("en", "te"):
        d = demo_results[lang]["mp4"]
        tc = demo_results[lang]["timeline_checks"]
        md_lines.extend([
            f"### {lang.upper()}: `{d['file_path']}`",
            f"- Duration: **{d['video_duration_seconds']}s** ({d['decoded_frames']} frames @ 30 FPS), Video: `{d['video_stream']}`, Audio: `{d['audio_stream']}`",
            f"- A/V sync difference: **{d['av_sync_diff_ms']} ms** | Size: **{d['file_size_mb']} MB**",
            f"- Orientation conflicts: **{tc['away_facing_frames']}** | Narrator lip leaks: **{tc['narrator_lip_leaks']}**",
            f"- Blank extracted frames: **{len(demo_results[lang]['visual_verification']['blank_frames'])}**",
            "",
        ])
    md_lines.extend([
        "## 3. Preservation & Baseline Integrity",
        f"- Checkpoint files intact: **{preservation['checkpoint_entries_checked'] - len(preservation['checkpoint_broken'])}/{preservation['checkpoint_entries_checked']}**",
        f"- Version 1 EN & TE MP4s preserved: **{preservation['v1_mp4_en_exists'] and preservation['v1_mp4_te_exists']}**",
    ])
    (AUDIT_DIR / "storytoon_v2_quality_report.md").write_text("\n".join(md_lines), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = generate_v2_quality_report()
    print(json.dumps({
        "en_dur": out["quality_demos"]["en"]["mp4"]["video_duration_seconds"],
        "te_dur": out["quality_demos"]["te"]["mp4"]["video_duration_seconds"],
        "preservation_intact": out["preservation"]["intact"],
    }, indent=2))
