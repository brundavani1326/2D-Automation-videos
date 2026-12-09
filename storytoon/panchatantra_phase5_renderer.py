"""Resumable Full HD 1920x1080 30 FPS Playwright Chromium -> FFmpeg renderer for Phase 5.

Features:
- Captures strictly #storyStageContainer at 1920x1080 with HUD & browser controls hidden
- Deterministic frame timestamps (`frame_index / 30.0`) via `window.__storyRenderAtTime`
- Short 6-second test clip rendering before committing full multi-thousand-frame renders
- Segment-level checkpointing (`intro`, `scene_01`..`scene_10`, `ending`) so interrupted
  renders resume from the exact uncompleted segment/frame without duplicating work
- Bounded disk usage: verifies each encoded silent segment via FFmpeg before cleaning up
  temporary PNG frames, then concatenates & muxes audio with -c:a aac -b:a 192k -ar 48000
"""

from __future__ import annotations

import base64
import concurrent.futures
import functools
import http.server
import json
import os
import socketserver
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from storytoon.asset_database import compute_sha256, utc_now_iso
from storytoon.frame_renderer import validate_png
from storytoon.panchatantra_phase5_validator import (
    RENDER_CONFIG,
    check_export_mode_allowed,
    inspect_mp4_comprehensive,
    verify_phase5_inputs,
)
from storytoon.scene_video_encoder import validate_video
from storytoon.video_config import get_ffmpeg

ROOT_DIR = Path(__file__).resolve().parent.parent
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
REVIEW_VIDEO_DIR = PLAN_DIR / "videos" / "review"

STAGE_ONLY_CSS = """
html, body {
  margin: 0 !important;
  padding: 0 !important;
  width: 1920px !important;
  height: 1080px !important;
  overflow: hidden !important;
  background: #000000 !important;
}
.top, .seek-row, .controls-bar, .audio-status, .scene-strip {
  display: none !important;
}
.wrap, .stage-card {
  margin: 0 !important;
  padding: 0 !important;
  border: none !important;
  max-width: none !important;
  width: 1920px !important;
  height: 1080px !important;
  background: transparent !important;
}
#storyStageContainer {
  position: fixed !important;
  inset: 0 !important;
  width: 1920px !important;
  height: 1080px !important;
  border: none !important;
  border-radius: 0 !important;
  z-index: 999999 !important;
}
#storyStageContainer .hud {
  display: none !important;
}
#subtitleBar {
  font-family: "Noto Sans Telugu", "Nirmala UI", "Segoe UI", Arial, sans-serif !important;
  font-size: 35px !important;
  line-height: 1.45 !important;
  padding: 14px 28px !important;
  bottom: 28px !important;
}
#titleOverlay h2 {
  font-family: "Noto Sans Telugu", "Nirmala UI", "Segoe UI", Arial, sans-serif !important;
  font-size: 62px !important;
}
#titleOverlay p {
  font-family: "Noto Sans Telugu", "Nirmala UI", "Segoe UI", Arial, sans-serif !important;
  font-size: 34px !important;
}
"""


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def _start_http() -> tuple[socketserver.TCPServer, int]:
    httpd = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(_QuietHandler, directory=str(ROOT_DIR)))
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port


def compute_timeline_segments(timeline: dict[str, Any]) -> list[dict[str, Any]]:
    """Partition `[0, total_frames)` into exact contiguous frame ranges matching scenes."""
    fps = int(RENDER_CONFIG["fps"])
    total_frames = int(timeline["total_frames"])
    scenes = timeline["scenes"]

    segments: list[dict[str, Any]] = []
    cursor = 0

    intro_end = max(1, min(total_frames, round(float(timeline["intro"]["end_seconds"]) * fps)))
    segments.append({
        "seg_index": 0,
        "seg_id": "seg_00_intro",
        "label": "Title Introduction",
        "start_frame": cursor,
        "end_frame": intro_end,
        "frame_count": intro_end - cursor,
    })
    cursor = intro_end

    for idx, sc in enumerate(scenes):
        if idx == len(scenes) - 1:
            end_f = total_frames
        else:
            end_f = max(cursor + 1, min(total_frames, round(float(sc["end_seconds"]) * fps)))
        segments.append({
            "seg_index": idx + 1,
            "seg_id": f"seg_{idx + 1:02d}_{sc['scene_id']}",
            "label": sc["scene_title"],
            "start_frame": cursor,
            "end_frame": end_f,
            "frame_count": end_f - cursor,
        })
        cursor = end_f

    assert sum(s["frame_count"] for s in segments) == total_frames
    return segments


def _encode_pngs_to_silent_mp4(png_dir: Path, frame_count: int, out_mp4: Path, log_path: Path) -> None:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")
    cmd = [
        get_ffmpeg(),
        "-hide_banner",
        "-y",
        "-framerate",
        str(RENDER_CONFIG["fps"]),
        "-start_number",
        "0",
        "-i",
        str(png_dir / "frame_%06d.png"),
        "-frames:v",
        str(frame_count),
        "-c:v",
        RENDER_CONFIG["video_codec"],
        "-preset",
        RENDER_CONFIG["preset"],
        "-crf",
        str(RENDER_CONFIG["crf"]),
        "-pix_fmt",
        RENDER_CONFIG["pixel_format"],
        "-r",
        str(RENDER_CONFIG["fps"]),
        "-an",
        "-movflags",
        "+faststart",
        str(tmp_mp4),
    ]
    with log_path.open("w", encoding="utf-8") as lf:
        res = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, check=False)
    if res.returncode != 0:
        tmp_mp4.unlink(missing_ok=True)
        raise RuntimeError(f"FFmpeg encode failed for {out_mp4}; see {log_path}")
    validate_video(tmp_mp4, frame_count)
    tmp_mp4.replace(out_mp4)


def _concat_silent_segments_and_mux_audio(
    segment_mp4s: list[Path],
    audio_mp3: Path,
    out_mp4: Path,
    expected_frames: int,
    log_path: Path,
) -> None:
    """Concatenate encoded silent MP4 segments and mux AAC 48kHz audio cleanly."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    concat_txt = out_mp4.with_suffix(".concat.txt")
    silent_joined = out_mp4.with_suffix(".silent.tmp.mp4")
    muxed_tmp = out_mp4.with_suffix(".mux.tmp.mp4")

    concat_txt.write_text(
        "".join(f"file '{p.resolve().as_posix()}'\n" for p in segment_mp4s),
        encoding="utf-8",
    )
    ffmpeg = get_ffmpeg()
    try:
        with log_path.open("w", encoding="utf-8") as lf:
            r1 = subprocess.run(
                [ffmpeg, "-hide_banner", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(silent_joined)],
                stdout=lf,
                stderr=subprocess.STDOUT,
                check=False,
            )
            if r1.returncode != 0:
                raise RuntimeError(f"FFmpeg concat failed; check {log_path}")
            validate_video(silent_joined, expected_frames)

            r2 = subprocess.run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-y",
                    "-i",
                    str(silent_joined),
                    "-i",
                    str(audio_mp3),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-c:v",
                    "copy",
                    "-c:a",
                    RENDER_CONFIG["audio_codec"],
                    "-b:a",
                    RENDER_CONFIG["audio_bitrate"],
                    "-ar",
                    str(RENDER_CONFIG["audio_sample_rate"]),
                    "-ac",
                    str(RENDER_CONFIG["audio_channels"]),
                    "-movflags",
                    "+faststart",
                    "-shortest",
                    str(muxed_tmp),
                ],
                stdout=lf,
                stderr=subprocess.STDOUT,
                check=False,
            )
            if r2.returncode != 0:
                raise RuntimeError(f"FFmpeg audio-video mux failed; check {log_path}")
        muxed_tmp.replace(out_mp4)
    finally:
        concat_txt.unlink(missing_ok=True)
        silent_joined.unlink(missing_ok=True)
        muxed_tmp.unlink(missing_ok=True)


def render_short_test_clip(
    language: str,
    *,
    start_seconds: float | None = None,
    duration_seconds: float = 6.0,
) -> dict[str, Any]:
    """Render and verify a short 6s Full HD MP4 test clip from Scene 8 (dialogue + props + lip-sync)."""
    p_dir = PLAN_DIR
    tl = json.loads((p_dir / "timelines" / f"master_timeline_{language}.json").read_text(encoding="utf-8"))
    # Default start at Scene 8 water-pouring interaction with both characters + dialogue + props
    t0 = float(start_seconds if start_seconds is not None else tl["scenes"][7]["dialogue"][0]["start_seconds"])
    fps = int(RENDER_CONFIG["fps"])
    n_frames = round(duration_seconds * fps)

    test_dir = p_dir / "videos" / "test_clips" / language
    frames_dir = Path(tempfile.gettempdir()) / "storytoon_phase5_test_frames" / language
    frames_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = test_dir / f"test_clip_{language}.mp4"
    silent_mp4 = test_dir / f"test_clip_{language}_silent.mp4"
    log_p = test_dir / "encode.log"

    httpd, port = _start_http()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
            page = ctx.new_page()
            cdp = ctx.new_cdp_session(page)
            page.goto(f"http://127.0.0.1:{port}/assets/themes/panchatantra/previews/full_story_animation_studio.html", wait_until="networkidle")
            page.add_style_tag(content=STAGE_ONLY_CSS)
            page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            for local_i in range(n_frames):
                t = t0 + local_i / float(fps)
                page.evaluate(f"window.__storyRenderAtTime({t:.6f}, '{language}')")
                shot = cdp.send("Page.captureScreenshot", {"format": "png"})
                png_p = frames_dir / f"frame_{local_i:06d}.png"
                png_p.write_bytes(base64.b64decode(shot["data"]))
            ctx.close()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    _encode_pngs_to_silent_mp4(frames_dir, n_frames, silent_mp4, log_p)

    # Extract exact audio slice from mixed MP3 and mux
    aud_slice = test_dir / "audio_slice.aac"
    muxed_tmp = out_mp4.with_suffix(".tmp.mp4")
    ffmpeg = get_ffmpeg()
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-ss",
            f"{t0:.3f}",
            "-t",
            f"{duration_seconds:.3f}",
            "-i",
            str(ROOT_DIR / tl["audio"]["complete_mixed_path"]),
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "1",
            str(aud_slice),
        ],
        check=True,
    )
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-i",
            str(silent_mp4),
            "-i",
            str(aud_slice),
            "-c:v",
            "copy",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            "-shortest",
            str(muxed_tmp),
        ],
        check=True,
    )
    muxed_tmp.replace(out_mp4)
    metrics = inspect_mp4_comprehensive(out_mp4, expected_frames=n_frames, expected_duration=duration_seconds)

    # Save first & mid sample PNG before cleanup
    sample_png = test_dir / "sample_frame.png"
    (frames_dir / f"frame_{n_frames // 2:06d}.png").replace(sample_png)
    for f in frames_dir.glob("frame_*.png"):
        f.unlink()
    silent_mp4.unlink(missing_ok=True)
    aud_slice.unlink(missing_ok=True)

    return {"language": language, "start_seconds": round(t0, 3), "sample_frame": str(sample_png), **metrics}


def _render_single_segment_worker(task: dict[str, Any]) -> dict[str, Any]:
    """Worker process rendering one contiguous timeline segment -> silent MP4 with resume support."""
    language: str = task["language"]
    seg: dict[str, Any] = task["seg"]
    base_url: str = task["base_url"]
    tl_hash: str = task["timeline_sha256"]
    resume: bool = task["resume"]
    cleanup: bool = task["cleanup"]
    fps: int = int(RENDER_CONFIG["fps"])

    p_dir = PLAN_DIR
    work_dir = p_dir / "videos" / "work" / language
    seg_dir = work_dir / "segments"
    log_dir = work_dir / "logs"
    ckpt_dir = p_dir / "videos" / "checkpoints" / language
    frames_root = Path(tempfile.gettempdir()) / "storytoon_phase5_frames" / language
    for d in (seg_dir, log_dir, ckpt_dir, frames_root):
        d.mkdir(parents=True, exist_ok=True)

    sid = seg["seg_id"]
    cnt = int(seg["frame_count"])
    seg_mp4 = seg_dir / f"{sid}.mp4"
    seg_ckpt_p = ckpt_dir / f"{sid}.json"

    if resume and seg_ckpt_p.is_file() and seg_mp4.is_file():
        try:
            saved = json.loads(seg_ckpt_p.read_text(encoding="utf-8"))
            if saved.get("validated") and saved.get("timeline_sha256") == tl_hash:
                validate_video(seg_mp4, cnt)
                return saved
        except Exception:
            pass

    s_frames_dir = frames_root / sid
    s_frames_dir.mkdir(parents=True, exist_ok=True)

    missing_indices: list[int] = []
    for local_i in range(cnt):
        png_p = s_frames_dir / f"frame_{local_i:06d}.png"
        if resume and png_p.is_file():
            try:
                validate_png(png_p, 1920, 1080)
                continue
            except Exception:
                png_p.unlink(missing_ok=True)
        missing_indices.append(local_i)

    if missing_indices:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
            page = ctx.new_page()
            page.route("**/*.mp3", lambda route: route.abort())
            cdp = ctx.new_cdp_session(page)
            page.goto(base_url, wait_until="networkidle")
            page.add_style_tag(content=STAGE_ONLY_CSS)
            page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            page.evaluate(f"window.__storyRenderAtTime(0, '{language}')")

            for local_i in missing_indices:
                global_f = seg["start_frame"] + local_i
                t = global_f / float(fps)
                page.evaluate(f"window.__storyRenderAtTime({t:.6f}, '{language}')")
                shot = cdp.send("Page.captureScreenshot", {"format": "png"})
                png_p = s_frames_dir / f"frame_{local_i:06d}.png"
                png_p.write_bytes(base64.b64decode(shot["data"]))
            ctx.close()
            browser.close()

    _encode_pngs_to_silent_mp4(s_frames_dir, cnt, seg_mp4, log_dir / f"{sid}.log")
    seg_record = {
        "seg_id": sid,
        "seg_index": seg["seg_index"],
        "start_frame": seg["start_frame"],
        "end_frame": seg["end_frame"],
        "completed_frames": cnt,
        "expected_frames": cnt,
        "timeline_sha256": tl_hash,
        "segment_mp4": str(seg_mp4.relative_to(ROOT_DIR)).replace("\\", "/"),
        "validated": True,
        "updated_at": utc_now_iso(),
    }
    seg_ckpt_p.write_text(json.dumps(seg_record, indent=2), encoding="utf-8")

    if cleanup:
        for f in s_frames_dir.glob("frame_*.png"):
            f.unlink()
        try:
            s_frames_dir.rmdir()
        except OSError:
            pass
    return seg_record


def render_full_story_review_mp4(
    language: str,
    *,
    production_mode: bool = False,
    cleanup_frames_after_segment_verify: bool = True,
    resume: bool = True,
    workers: int | None = None,
) -> dict[str, Any]:
    """Resumable Full HD 1920x1080 30 FPS parallel rendering and A/V muxing for EN or TE."""
    export_approval = check_export_mode_allowed(production_mode=production_mode)
    verify_phase5_inputs()

    p_dir = PLAN_DIR
    tl_path = p_dir / "timelines" / f"master_timeline_{language}.json"
    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    tl_hash = compute_sha256(tl_path)
    segments = compute_timeline_segments(tl)
    total_frames = int(tl["total_frames"])
    fps = int(RENDER_CONFIG["fps"])

    work_dir = p_dir / "videos" / "work" / language
    seg_dir = work_dir / "segments"
    ckpt_dir = p_dir / "videos" / "checkpoints" / language
    log_dir = work_dir / "logs"
    for d in (seg_dir, ckpt_dir, log_dir, REVIEW_VIDEO_DIR):
        d.mkdir(parents=True, exist_ok=True)

    ckpt_path = ckpt_dir / "render_checkpoint.json"
    n_workers = max(1, min(workers or min(4, os.cpu_count() or 2), len(segments)))

    httpd, port = _start_http()
    base_url = f"http://127.0.0.1:{port}/assets/themes/panchatantra/previews/full_story_animation_studio.html"
    try:
        tasks = [
            {
                "language": language,
                "seg": seg,
                "base_url": base_url,
                "timeline_sha256": tl_hash,
                "resume": resume,
                "cleanup": cleanup_frames_after_segment_verify,
            }
            for seg in segments
        ]
        seg_results: dict[str, Any] = {}
        with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as pool:
            for rec in pool.map(_render_single_segment_worker, tasks):
                seg_results[rec["seg_id"]] = rec
    finally:
        httpd.shutdown()
        httpd.server_close()

    ckpt_state = {
        "language": language,
        "timeline_sha256": tl_hash,
        "total_frames": total_frames,
        "render_settings": RENDER_CONFIG,
        "workers_used": n_workers,
        "segments": {s["seg_id"]: seg_results[s["seg_id"]] for s in segments},
        "updated_at": utc_now_iso(),
    }
    ckpt_path.write_text(json.dumps(ckpt_state, indent=2), encoding="utf-8")

    # Concatenate all verified segments and mux with complete mixed audio track
    out_mp4 = REVIEW_VIDEO_DIR / f"the_elephant_who_forgot_his_strength_{language}.mp4"
    seg_mp4s = [seg_dir / f"{seg['seg_id']}.mp4" for seg in segments]
    audio_mp3 = ROOT_DIR / tl["audio"]["complete_mixed_path"]
    _concat_silent_segments_and_mux_audio(
        seg_mp4s,
        audio_mp3,
        out_mp4,
        total_frames,
        log_dir / f"final_mux_{language}.log",
    )

    metrics = inspect_mp4_comprehensive(
        out_mp4,
        expected_frames=total_frames,
        expected_duration=float(tl["actual_duration_seconds"]),
    )

    # Extract crisp 1920x1080 thumbnail PNG from mid-story Scene 8 / Scene 2
    thumb_png = REVIEW_VIDEO_DIR / f"the_elephant_who_forgot_his_strength_{language}_thumbnail.png"
    thumb_t = tl["scenes"][7]["dialogue"][0]["start_seconds"] + 0.6
    subprocess.run(
        [get_ffmpeg(), "-y", "-v", "error", "-ss", f"{thumb_t:.3f}", "-i", str(out_mp4), "-frames:v", "1", str(thumb_png)],
        check=True,
    )

    manifest = {
        "story_id": tl["story_id"],
        "title": tl["title"],
        "language": language,
        "approval_status": export_approval,
        "production_approved": False,
        "resolution": "1920x1080",
        "fps": fps,
        "video_codec": RENDER_CONFIG["video_codec"],
        "audio_codec": RENDER_CONFIG["audio_codec"],
        "thumbnail_path": str(thumb_png.relative_to(ROOT_DIR)).replace("\\", "/"),
        "checkpoint_path": str(ckpt_path.relative_to(ROOT_DIR)).replace("\\", "/"),
        **metrics,
    }
    manifest_path = REVIEW_VIDEO_DIR / f"the_elephant_who_forgot_his_strength_{language}_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--test-clips", action="store_true")
    parser.add_argument("--lang", choices=["en", "te", "both"], default="both")
    args = parser.parse_args()

    langs = ["en", "te"] if args.lang == "both" else [args.lang]
    if args.test_clips:
        out = [render_short_test_clip(lg) for lg in langs]
        print(json.dumps(out, indent=2))
    else:
        out = [render_full_story_review_mp4(lg) for lg in langs]
        print(json.dumps(out, indent=2))
