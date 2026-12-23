"""Generic Chromium -> FFmpeg Full HD 1920x1080 30 FPS Video Renderer (Phase 8)."""

from __future__ import annotations

import base64
import concurrent.futures
import http.server
import subprocess
import tempfile
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from storytoon.asset_database import ROOT, compute_sha256, utc_now_iso
from storytoon.automation.fs_safety import (
    atomic_write_bytes,
    resolve_render_scratch_root,
    safe_cleanup_temp_frames,
    safe_replace,
    safe_rmtree_best_effort,
    safe_unlink,
    write_bytes_with_retry,
)
from storytoon.automation.human_approval_workflow import _ReusableThreadingHTTPServer, _classify_static_request_path
from storytoon.automation.render_checkpoint import (
    check_disk_space,
    load_or_init_checkpoint,
    mark_segment_completed,
    partition_timeline_segments,
    verify_resumable_segments,
)
from storytoon.automation.scene_composer import build_generic_stage_html
from storytoon.frame_renderer import validate_png
from storytoon.panchatantra_phase5_validator import RENDER_CONFIG
from storytoon.scene_video_encoder import validate_video
from storytoon.video_config import get_ffmpeg


def _start_root_http(
    base_root: Path,
    *,
    allowed_stage_html: Path | None = None,
) -> tuple[_ReusableThreadingHTTPServer, int]:
    """Bind a loopback-only HTTP server restricted to assets/, output/, and the active stage HTML."""
    root_resolved = Path(base_root).resolve()
    stage_resolved = Path(allowed_stage_html).resolve() if allowed_stage_html is not None else None

    class _RestrictedRendererHandler(http.server.SimpleHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(root_resolved), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def handle_one_request(self) -> None:
            try:
                super().handle_one_request()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True

        def finish(self) -> None:
            try:
                super().finish()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def copyfile(self, source: Any, outputfile: Any) -> None:
            try:
                super().copyfile(source, outputfile)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def _resolve_target(self) -> tuple[str, Path | None]:
            kind, candidate = _classify_static_request_path(self.path, root_resolved)
            if kind in ("ok", "no_content") and (candidate is not None or kind == "no_content"):
                return kind, candidate
            if stage_resolved is not None and stage_resolved.is_file():
                req_path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path or "").lstrip("/")
                if "\x00" not in req_path and "\\" not in req_path and ".." not in req_path.split("/"):
                    cand = (root_resolved / req_path).resolve()
                    if cand == stage_resolved:
                        return "ok", cand
            return kind, candidate

        def do_GET(self) -> None:  # noqa: N802
            kind, safe_file = self._resolve_target()
            if kind == "no_content":
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if kind == "forbidden":
                self.send_error(403, "Access denied: private project files are restricted")
                return
            if kind != "ok" or safe_file is None:
                self.send_error(404, "Not found")
                return
            self.path = "/" + safe_file.relative_to(root_resolved).as_posix()
            super().do_GET()

        def do_HEAD(self) -> None:  # noqa: N802
            kind, safe_file = self._resolve_target()
            if kind == "no_content":
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if kind == "forbidden":
                self.send_error(403, "Access denied")
                return
            if kind != "ok" or safe_file is None:
                self.send_error(404, "Not found")
                return
            self.path = "/" + safe_file.relative_to(root_resolved).as_posix()
            super().do_HEAD()

    httpd = _ReusableThreadingHTTPServer(("127.0.0.1", 0), _RestrictedRendererHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port


def _render_segment_group_on_browser(
    *,
    stage_url: str,
    segments: list[dict[str, Any]],
    seg_dir: Path,
    tmp_frames_root: Path,
    fps: int,
    ffmpeg: str,
    checkpoint: dict[str, Any],
    checkpoint_path: Path,
    ckpt_lock: threading.Lock,
    keep_temp: bool = False,
) -> list[dict[str, Any]]:
    """Capture & encode one or more scene segments deterministically using an isolated Playwright page."""
    results: list[dict[str, Any]] = []
    worker_token = uuid.uuid4().hex[:8]
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page = ctx.new_page()
        cdp = ctx.new_cdp_session(page)
        page.goto(stage_url, wait_until="load", timeout=60000)
        page.wait_for_function("() => typeof window.__storyRenderFrame === 'function'", timeout=30000)
        page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")

        for seg in segments:
            seg_id = seg["seg_id"]
            f0 = int(seg["start_frame"])
            f1 = int(seg["end_frame"])
            seg_n = int(seg["frame_count"])
            seg_mp4 = seg_dir / f"{seg_id}.mp4"
            sc_frames_dir = tmp_frames_root / seg_id
            sc_frames_dir.mkdir(parents=True, exist_ok=True)
            safe_cleanup_temp_frames(sc_frames_dir, remove_dir_tree=False)

            seg_t0 = time.perf_counter()
            for local_i, global_i in enumerate(range(f0, f1)):
                page.evaluate(f"window.__storyRenderFrame({global_i})")
                if local_i == 0:
                    shot_png = cdp.send("Page.captureScreenshot", {"format": "png"})
                    p0 = sc_frames_dir / "frame_000000.png"
                    atomic_write_bytes(p0, base64.b64decode(shot_png["data"]))
                    validate_png(p0, 1920, 1080)
                shot = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 98})
                write_bytes_with_retry(sc_frames_dir / f"frame_{local_i:06d}.jpg", base64.b64decode(shot["data"]))

            tmp_seg = seg_mp4.with_name(f"{seg_id}.{worker_token}.tmp.mp4")
            try:
                subprocess.run(
                    [
                        ffmpeg, "-y", "-v", "error",
                        "-framerate", str(fps),
                        "-i", str(sc_frames_dir / "frame_%06d.jpg"),
                        "-c:v", RENDER_CONFIG["video_codec"],
                        "-pix_fmt", RENDER_CONFIG["pixel_format"],
                        "-crf", str(RENDER_CONFIG["crf"]),
                        "-preset", RENDER_CONFIG["preset"],
                        str(tmp_seg),
                    ],
                    stdin=subprocess.DEVNULL,
                    check=True,
                )
                vchk = validate_video(tmp_seg, seg_n)
                safe_replace(tmp_seg, seg_mp4)
            finally:
                if tmp_seg.exists():
                    safe_unlink(tmp_seg, ignore_persistent_lock=True)

            seg_elapsed = max(0.001, time.perf_counter() - seg_t0)

            # Persist verified segment checkpoint BEFORE cleaning transient scratch frames
            with ckpt_lock:
                mark_segment_completed(
                    checkpoint,
                    checkpoint_path,
                    seg_id=seg_id,
                    mp4_path=seg_mp4,
                    decoded_frames=vchk["decoded_frames"],
                )

            if not keep_temp:
                safe_cleanup_temp_frames(sc_frames_dir, remove_dir_tree=True)

            results.append({
                "seg_id": seg_id,
                "frame_count": seg_n,
                "elapsed_seconds": round(seg_elapsed, 3),
                "fps": round(seg_n / seg_elapsed, 2),
                "resumed": False,
            })

        ctx.close()
        browser.close()
    return results


def render_master_timeline_to_mp4(
    master_timeline: dict[str, Any],
    out_mp4: Path,
    *,
    resolved_scene_plan: dict[str, Any] | None = None,
    selected_scenes: list[str] | tuple[str, ...] | None = None,
    max_frames: int | None = None,
    scene_frame_offsets: dict[str, int] | None = None,
    resume: bool = True,
    workers: int = 1,
    keep_temp: bool = False,
    work_dir: Path | None = None,
    scratch_root: Path | None = None,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Render any validated 30 FPS master timeline into a 1920x1080 H.264/AAC MP4 with checkpoints."""
    fps = int(master_timeline.get("fps", RENDER_CONFIG["fps"]))
    if fps != 30:
        raise ValueError(f"Expected 30 FPS timeline, got {fps}")

    total_wall_t0 = time.perf_counter()
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    disk_info = check_disk_space(out_mp4.parent, min_free_gb=1.5)

    render_work = Path(work_dir) if work_dir else (out_mp4.parent / f".work_{master_timeline['story_id']}")
    render_work.mkdir(parents=True, exist_ok=True)
    seg_dir = render_work / "segments"
    seg_dir.mkdir(parents=True, exist_ok=True)
    stage_html = render_work / "generic_stage.html"

    build_generic_stage_html(
        master_timeline,
        stage_html,
        resolved_scene_plan=resolved_scene_plan,
        base_root=base_root,
    )

    segments = partition_timeline_segments(
        master_timeline,
        selected_scenes=selected_scenes,
        max_frames=max_frames,
        scene_frame_offsets=scene_frame_offsets,
    )
    tl_checksum = str(master_timeline.get("resolved_plan_checksum") or compute_sha256(stage_html))
    ckpt_path = render_work / "render_checkpoint.json"
    checkpoint = load_or_init_checkpoint(ckpt_path, timeline_checksum=tl_checksum, segments=segments)
    completed_segs, pending_segs = verify_resumable_segments(checkpoint, seg_dir=seg_dir, resume=resume)

    ffmpeg = get_ffmpeg()
    seg_metrics: list[dict[str, Any]] = [
        {"seg_id": s["seg_id"], "frame_count": int(s["frame_count"]), "elapsed_seconds": 0.0, "fps": 0.0, "resumed": True}
        for s in completed_segs
    ]

    effective_workers = 1
    run_token = uuid.uuid4().hex[:8]
    scratch_base, isolated_outside_onedrive = resolve_render_scratch_root(
        render_work,
        scratch_root_override=scratch_root,
    )
    tmp_frames_root = scratch_base / f"run_{run_token}"
    tmp_frames_root.mkdir(parents=True, exist_ok=True)
    local_encode_work = (scratch_base / f"enc_{run_token}") if isolated_outside_onedrive else render_work
    local_encode_work.mkdir(parents=True, exist_ok=True)

    if pending_segs:
        httpd, port = _start_root_http(base_root, allowed_stage_html=stage_html)
        try:
            rel_html = stage_html.resolve().relative_to(base_root.resolve()).as_posix()
            stage_url = f"http://127.0.0.1:{port}/{rel_html}"
            ckpt_lock = threading.Lock()
            requested_w = max(1, min(int(workers), len(pending_segs), 4))
            effective_workers = requested_w
            if requested_w == 1:
                seg_metrics.extend(
                    _render_segment_group_on_browser(
                        stage_url=stage_url,
                        segments=pending_segs,
                        seg_dir=seg_dir,
                        tmp_frames_root=tmp_frames_root,
                        fps=fps,
                        ffmpeg=ffmpeg,
                        checkpoint=checkpoint,
                        checkpoint_path=ckpt_path,
                        ckpt_lock=ckpt_lock,
                        keep_temp=keep_temp,
                    )
                )
            else:
                buckets: list[list[dict[str, Any]]] = [[] for _ in range(requested_w)]
                for idx, seg in enumerate(pending_segs):
                    buckets[idx % requested_w].append(seg)
                with concurrent.futures.ThreadPoolExecutor(max_workers=requested_w) as pool:
                    futs = [
                        pool.submit(
                            _render_segment_group_on_browser,
                            stage_url=stage_url,
                            segments=bkt,
                            seg_dir=seg_dir,
                            tmp_frames_root=tmp_frames_root,
                            fps=fps,
                            ffmpeg=ffmpeg,
                            checkpoint=checkpoint,
                            checkpoint_path=ckpt_path,
                            ckpt_lock=ckpt_lock,
                            keep_temp=keep_temp,
                        )
                        for bkt in buckets
                        if bkt
                    ]
                    for fut in concurrent.futures.as_completed(futs):
                        seg_metrics.extend(fut.result())
        finally:
            httpd.shutdown()
            httpd.server_close()

    # Prepare aligned audio source matching rendered frame span (full WAV or exact slices)
    ordered_segs = checkpoint["segments"]
    total_rendered_frames = sum(int(s["frame_count"]) for s in ordered_segs)
    target_dur_s = total_rendered_frames / float(fps)

    mixed_rel = master_timeline["mixed_audio_path"]
    mixed_wav = Path(mixed_rel) if Path(mixed_rel).is_absolute() else (base_root / mixed_rel)
    if not mixed_wav.is_file():
        raise FileNotFoundError(f"Mixed audio WAV missing: {mixed_wav}")

    seg_mp4s = [seg_dir / f"{s['seg_id']}.mp4" for s in ordered_segs]
    concat_txt = local_encode_work / f"_concat_segments.{run_token}.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in seg_mp4s), encoding="utf-8")
    silent_joined = local_encode_work / f"_joined_silent.{run_token}.mp4"
    sliced_audio_wav = local_encode_work / f"_sliced_audio.{run_token}.wav"
    muxed_tmp = out_mp4.with_name(f"{out_mp4.stem}.{run_token}.tmp.mp4")

    is_full_timeline = (
        selected_scenes is None
        and max_frames is None
        and total_rendered_frames == int(master_timeline["total_frames"])
    )

    try:
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(silent_joined)],
            stdin=subprocess.DEVNULL,
            check=True,
        )
        validate_video(silent_joined, total_rendered_frames)

        if is_full_timeline:
            mux_audio = mixed_wav
        else:
            # Slice & concatenate exact audio spans matching the rendered scenes cleanly
            audio_slices: list[Path] = []
            for s in ordered_segs:
                sp_wav = local_encode_work / f"_aud_{s['seg_id']}.{run_token}.wav"
                subprocess.run(
                    [
                        ffmpeg, "-y", "-v", "error",
                        "-ss", f"{float(s['start_seconds']):.4f}",
                        "-t", f"{float(s['duration_seconds']):.4f}",
                        "-i", str(mixed_wav),
                        "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le",
                        str(sp_wav),
                    ],
                    stdin=subprocess.DEVNULL,
                    check=True,
                )
                audio_slices.append(sp_wav)
            if len(audio_slices) == 1:
                safe_replace(audio_slices[0], sliced_audio_wav)
            else:
                ac_txt = local_encode_work / f"_concat_audio.{run_token}.txt"
                ac_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in audio_slices), encoding="utf-8")
                subprocess.run(
                    [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(ac_txt), "-c", "copy", str(sliced_audio_wav)],
                    stdin=subprocess.DEVNULL,
                    check=True,
                )
                safe_unlink(ac_txt, ignore_persistent_lock=True)
                for p in audio_slices:
                    safe_unlink(p, ignore_persistent_lock=True)
            mux_audio = sliced_audio_wav

        subprocess.run(
            [
                ffmpeg, "-y", "-v", "error",
                "-i", str(silent_joined),
                "-i", str(mux_audio),
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy",
                "-c:a", RENDER_CONFIG["audio_codec"],
                "-b:a", RENDER_CONFIG["audio_bitrate"],
                "-ar", str(RENDER_CONFIG["audio_sample_rate"]),
                "-ac", str(RENDER_CONFIG["audio_channels"]),
                "-movflags", "+faststart",
                "-t", f"{target_dur_s:.4f}",
                str(muxed_tmp),
            ],
            stdin=subprocess.DEVNULL,
            check=True,
        )
        validate_video(muxed_tmp, total_rendered_frames)
        safe_replace(muxed_tmp, out_mp4)
    finally:
        if not keep_temp:
            safe_unlink(concat_txt, ignore_persistent_lock=True)
            safe_unlink(silent_joined, ignore_persistent_lock=True)
            safe_unlink(sliced_audio_wav, ignore_persistent_lock=True)
            safe_unlink(muxed_tmp, ignore_persistent_lock=True)
            safe_rmtree_best_effort(tmp_frames_root)
            if local_encode_work != render_work:
                safe_rmtree_best_effort(local_encode_work)
            legacy_frames = render_work / "_frames"
            if legacy_frames.exists():
                safe_rmtree_best_effort(legacy_frames)

    wall_s = max(0.001, round(time.perf_counter() - total_wall_t0, 3))
    newly_rendered = sum(m["frame_count"] for m in seg_metrics if not m["resumed"])
    resumed_skipped = sum(m["frame_count"] for m in seg_metrics if m["resumed"])
    avg_fps = round(newly_rendered / wall_s, 2) if newly_rendered > 0 else 0.0

    rel_mp4 = out_mp4.relative_to(base_root).as_posix() if out_mp4.is_relative_to(base_root) else out_mp4.as_posix()
    return {
        "rendered_at": utc_now_iso(),
        "story_id": master_timeline["story_id"],
        "output_mp4": rel_mp4,
        "checkpoint_path": ckpt_path.relative_to(base_root).as_posix() if ckpt_path.is_relative_to(base_root) else ckpt_path.as_posix(),
        "stage_html": stage_html.relative_to(base_root).as_posix() if stage_html.is_relative_to(base_root) else stage_html.as_posix(),
        "total_frames": total_rendered_frames,
        "expected_duration_seconds": round(target_dur_s, 3),
        "newly_rendered_frames": newly_rendered,
        "skipped_resumed_frames": resumed_skipped,
        "resumed_segments_count": sum(1 for m in seg_metrics if m["resumed"]),
        "rendered_segments_count": sum(1 for m in seg_metrics if not m["resumed"]),
        "render_wall_seconds": wall_s,
        "average_rendering_fps": avg_fps,
        "workers_used": effective_workers,
        "encoder_backend": "software_libx264_cpu",
        "hardware_gpu_used": False,
        "disk_info": disk_info,
        "segment_metrics": seg_metrics,
        "checksum_sha256": compute_sha256(out_mp4),
    }
