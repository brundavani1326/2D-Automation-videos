"""Step 8 & 9: Encode and validate Raju Full HD English & Telugu MP4 videos."""

from __future__ import annotations

from array import array
import json
import math
from pathlib import Path
import subprocess
from typing import Any

from storytoon.scene_video_encoder import validate_scene_frames, validate_video
from storytoon.video_audio_sync import validate_audio_stream, validate_source_audio
from storytoon.video_config import get_ffmpeg, load_config
from storytoon.video_validator import inspect_video, sha256_file

ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT / "output" / "custom_character_demo" / "raju"


def _concat_escape(path: Path) -> str:
    return path.resolve().as_posix().replace("'", "'\\''")


def _check_audio_has_speech(mp4_path: Path, config: dict[str, Any]) -> dict[str, Any]:
    """Decode audio track from MP4 and verify non-silent speech energy."""
    res = subprocess.run(
        [
            get_ffmpeg(),
            "-hide_banner",
            "-v",
            "error",
            "-i",
            str(mp4_path),
            "-map",
            "0:a:0",
            "-vn",
            "-ac",
            str(config["audio_channels"]),
            "-ar",
            str(config["audio_sample_rate"]),
            "-f",
            "s16le",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )
    samples = array("h")
    samples.frombytes(res.stdout)
    if not samples:
        raise ValueError(f"Decoded audio is empty: {mp4_path}")
    rms = math.sqrt(sum((s / 32768.0) ** 2 for s in samples) / len(samples))
    peak = max(abs(s) for s in samples) / 32768.0
    if rms < 0.005 or peak < 0.05:
        raise ValueError(f"Audio track appears silent in {mp4_path}: rms={rms:.5f}, peak={peak:.4f}")
    return {"rms": round(rms, 5), "peak": round(peak, 4)}


def encode_and_validate_language(language: str, demo_dir: Path = DEMO_DIR) -> dict[str, Any]:
    """Encode silent scenes, mux dialogue & enhanced MP4s, and validate everything."""
    config = load_config()
    ffmpeg = get_ffmpeg()

    frames_manifest = json.loads(
        (demo_dir / "manifests" / f"frames_{language}.json").read_text(encoding="utf-8")
    )
    audio_manifest = json.loads(
        (demo_dir / "audio" / language / "scenes" / "scene_audio_manifest.json").read_text(encoding="utf-8")
    )

    videos_dir = demo_dir / "videos"
    temp_dir = videos_dir / "_temp" / language
    logs_dir = demo_dir / "logs"
    for d in (videos_dir, temp_dir, logs_dir):
        d.mkdir(parents=True, exist_ok=True)

    silent_scene_paths: list[Path] = []
    for scene in frames_manifest["scenes"]:
        s_num = scene["scene_number"]
        frame_dir = validate_scene_frames(scene, config)
        silent_mp4 = temp_dir / f"scene_{s_num:03d}_silent.mp4"

        cmd = [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-framerate",
            str(config["fps"]),
            "-start_number",
            str(scene["start_number"]),
            "-i",
            str(frame_dir / scene["frame_pattern"]),
            "-c:v",
            config["video_codec"],
            "-crf",
            str(config["crf"]),
            "-preset",
            config["preset"],
            "-pix_fmt",
            config["pixel_format"],
            "-r",
            str(config["fps"]),
            "-an",
            str(silent_mp4),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        (logs_dir / f"ffmpeg_encode_{language}_s{s_num}.log").write_text(
            proc.stdout + "\n" + proc.stderr, encoding="utf-8"
        )
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg scene encode failed ({language} S{s_num}):\n{proc.stderr}")

        validate_video(silent_mp4, scene["frame_count"])
        silent_scene_paths.append(silent_mp4)

    concat_txt = temp_dir / f"concat_{language}.txt"
    concat_lines = ["ffconcat version 1.0"] + [f"file '{_concat_escape(p)}'" for p in silent_scene_paths]
    concat_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    total_frames = frames_manifest["total_frames"]
    expected_duration = frames_manifest["total_duration_seconds"]

    # Encode both dialogue-only MP4 and enhanced (music + ambience) MP4
    variants = [
        ("dialogue", ROOT / audio_manifest["complete_dialogue_wav"], videos_dir / f"raju_demo_{language}.mp4"),
        ("enhanced", ROOT / audio_manifest["complete_enhanced_wav"], videos_dir / f"raju_demo_{language}_enhanced.mp4"),
    ]

    outputs: dict[str, Any] = {}
    for label, wav_path, out_mp4 in variants:
        src_dur = validate_source_audio(wav_path, total_frames, config)
        tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")

        cmd = [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-i",
            str(wav_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            config["audio_codec"],
            "-b:a",
            config["audio_bitrate"],
            "-ar",
            str(config["audio_sample_rate"]),
            "-ac",
            str(config["audio_channels"]),
            "-movflags",
            "+faststart",
            str(tmp_mp4),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        (logs_dir / f"ffmpeg_mux_{language}_{label}.log").write_text(
            proc.stdout + "\n" + proc.stderr, encoding="utf-8"
        )
        if proc.returncode != 0:
            tmp_mp4.unlink(missing_ok=True)
            raise RuntimeError(f"FFmpeg mux failed ({language} {label}):\n{proc.stderr}")

        tmp_mp4.replace(out_mp4)

        # Full validation
        stream_info = inspect_video(out_mp4, config)
        video_check = validate_video(out_mp4, total_frames)
        audio_sync = validate_audio_stream(out_mp4, src_dur, config)
        speech_energy = _check_audio_has_speech(out_mp4, config)

        outputs[label] = {
            "path": out_mp4.relative_to(ROOT).as_posix(),
            "file_size_bytes": out_mp4.stat().st_size,
            "sha256": sha256_file(out_mp4),
            "decoded_frames": video_check["decoded_frames"],
            "expected_frames": total_frames,
            "expected_duration_seconds": round(expected_duration, 6),
            "source_audio_duration_seconds": round(src_dur, 6),
            "decoded_audio_duration_seconds": round(audio_sync["decoded_audio_duration"], 6),
            "av_duration_difference_seconds": round(audio_sync["duration_difference"], 6),
            "stream_info": stream_info,
            "audio_energy": speech_energy,
        }
        print(
            f"[OK] {out_mp4.name} | {video_check['decoded_frames']} frames | "
            f"{audio_sync['decoded_audio_duration']:.3f}s | {out_mp4.stat().st_size / (1024*1024):.2f} MiB"
        )

    return outputs


def build_all_demo_videos(demo_dir: Path = DEMO_DIR) -> dict[str, Any]:
    """Encode and validate English and Telugu dialogue + enhanced MP4 videos."""
    results = {
        "en": encode_and_validate_language("en", demo_dir),
        "te": encode_and_validate_language("te", demo_dir),
    }
    report_path = demo_dir / "manifests" / "video_validation_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    build_all_demo_videos()
