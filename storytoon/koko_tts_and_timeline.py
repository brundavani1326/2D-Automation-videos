"""Gemini TTS batch synthesizer, DP silence splitter, lip-sync & timeline builder for Koko."""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
from google import genai
from google.genai import types

from storytoon.animal_rig import AnimalCharacterRig
from storytoon.character_orientation import compute_eye_gaze_offset, transform_joint_to_world
from storytoon.config import load_settings
from storytoon.gemini_tts_provider import (
    GeminiTTSUnavailableError,
    _inline_audio_to_wav_bytes,
    _transcode_to_story_formats,
    sanitize_spoken_text,
)
from storytoon.lip_sync import analyze_audio
from storytoon.panchatantra_audio_library import AMBIENCE_DIR, MUSIC_DIR, SFX_DIR, verify_mp3_with_ffmpeg
from storytoon.panchatantra_audio_mixer import mix_audio_layers
from storytoon.koko_story_builder import KOKO_OUT_DIR, KOKO_VOICES, build_koko_story_blueprint, evaluate_koko_story_acting

ROOT_DIR = Path(__file__).resolve().parent.parent
CHARS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "characters"
CACHE_DIR = KOKO_OUT_DIR / "audio_cache"

BATCH_TTS_MODELS: tuple[str, ...] = (
    "gemini-2.5-flash-preview-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-3.8-flash-tts",
)


def _create_client() -> genai.Client:
    settings = load_settings()
    return genai.Client(api_key=settings.gemini_api_key, http_options={"api_version": "v1beta"})


def _load_wav_48k(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        if wf.getframerate() != 48000 or wf.getnchannels() != 1:
            raise ValueError(f"Expected 48kHz mono WAV: {path}")
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _write_wav_48k(path: Path, samples: np.ndarray) -> float:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(np.rint(samples * 32767.0), -32767, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(48000)
        wf.writeframes(clipped.tobytes())
    return round(len(samples) / 48000.0, 3)


def find_silence_valleys(samples: np.ndarray, *, sr: int = 48000, min_pause_ms: int = 130) -> list[dict[str, float]]:
    """Detect contiguous quiet valleys in normalized [-1..1] audio."""
    hop = int(sr * 0.02)  # 20ms windows
    n_hops = len(samples) // hop
    if n_hops == 0:
        return []
    frames = samples[: n_hops * hop].reshape(n_hops, hop)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    thresh = max(0.008, float(np.percentile(rms, 18)) * 1.45)

    valleys: list[dict[str, float]] = []
    in_pause = False
    start_idx = 0
    for i, val in enumerate(rms):
        if val <= thresh and not in_pause:
            in_pause = True
            start_idx = i
        elif val > thresh and in_pause:
            in_pause = False
            dur_ms = (i - start_idx) * 20
            if dur_ms >= min_pause_ms and start_idx > 2 and i < n_hops - 2:
                valleys.append({
                    "mid_s": round(((start_idx + i) * 0.5) * 0.02, 3),
                    "dur_s": round(dur_ms / 1000.0, 3),
                })
    return valleys


def split_audio_by_text_proportions(
    samples: np.ndarray,
    texts: list[str],
    *,
    sr: int = 48000,
) -> list[np.ndarray]:
    """Split a multi-turn batch recording cleanly into `len(texts)` turn clips via silence valleys."""
    k = len(texts)
    if k <= 1:
        return [samples]

    total_s = len(samples) / float(sr)
    weights = [max(4, len(t)) for t in texts]
    w_sum = float(sum(weights))
    cum_ratios: list[float] = []
    acc = 0.0
    for w in weights[:-1]:
        acc += w / w_sum
        cum_ratios.append(acc * total_s)

    valleys = find_silence_valleys(samples, sr=sr, min_pause_ms=110)
    if len(valleys) < k - 1:
        valleys = find_silence_valleys(samples, sr=sr, min_pause_ms=60)

    # DP over valley indices [0..m-1] choosing strictly increasing splits matching expected cut timestamps
    cut_times: list[float] = []
    m = len(valleys)
    if m >= k - 1:
        # Pick subset of k-1 valleys minimizing squared relative deviation from cum_ratios minus pause bonus
        inf = 1e9
        dp = [[inf] * m for _ in range(k - 1)]
        parent = [[-1] * m for _ in range(k - 1)]

        for j in range(m):
            t_v = valleys[j]["mid_s"]
            if t_v >= 1.1:
                dp[0][j] = ((t_v - cum_ratios[0]) / max(1.0, total_s)) ** 2 * 14.0 - 0.06 * min(1.0, valleys[j]["dur_s"])

        for step in range(1, k - 1):
            target_t = cum_ratios[step]
            for j in range(step, m):
                t_v = valleys[j]["mid_s"]
                if total_s - t_v < 1.0:
                    continue
                best_cost = inf
                best_prev = -1
                for p in range(step - 1, j):
                    if t_v - valleys[p]["mid_s"] < 1.1:
                        continue
                    cost = (
                        dp[step - 1][p]
                        + ((t_v - target_t) / max(1.0, total_s)) ** 2 * 14.0
                        - 0.06 * min(1.0, valleys[j]["dur_s"])
                    )
                    if cost < best_cost:
                        best_cost = cost
                        best_prev = p
                dp[step][j] = best_cost
                parent[step][j] = best_prev

        last_idx = min(range(m), key=lambda j: dp[k - 2][j])
        if dp[k - 2][last_idx] < inf * 0.5:
            chosen = []
            cur = last_idx
            for step in range(k - 2, -1, -1):
                chosen.append(cur)
                cur = parent[step][cur]
            cut_times = [valleys[idx]["mid_s"] for idx in reversed(chosen)]

    if len(cut_times) != k - 1:
        cut_times = [round(t, 3) for t in cum_ratios]

    boundaries = [0] + [min(len(samples) - 1, max(1, int(round(ct * sr)))) for ct in cut_times] + [len(samples)]
    clips: list[np.ndarray] = []
    for a, b in zip(boundaries, boundaries[1:]):
        seg = samples[a:b]
        # Trim outer quiet silence > 0.08s cleanly
        nz = np.where(np.abs(seg) > 0.008)[0]
        if len(nz) > 0:
            s_i = max(0, int(nz[0]) - int(0.06 * sr))
            e_i = min(len(seg), int(nz[-1]) + int(0.10 * sr))
            seg = seg[s_i:e_i]
        clips.append(seg)
    return clips


def synthesize_koko_batch_tts(
    *,
    batch_id: str,
    language: str,
    turns: list[dict[str, Any]],
    multi_speaker: bool,
) -> list[dict[str, Any]]:
    """Synthesize a batch of turns in ONE Gemini TTS API call and return validated split clips."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    batch_wav = CACHE_DIR / f"{batch_id}.wav"
    batch_mp3 = CACHE_DIR / f"{batch_id}.mp3"
    batch_meta = CACHE_DIR / f"{batch_id}.json"

    lines_dir = KOKO_OUT_DIR / "audio" / language
    lines_dir.mkdir(parents=True, exist_ok=True)

    # Check if ALL split line files + batch metadata already cached
    split_ready = batch_meta.is_file() and all(
        (lines_dir / f"{t['line_id']}.wav").is_file() and (lines_dir / f"{t['line_id']}.json").is_file()
        for t in turns
    )
    if split_ready:
        return [
            json.loads((lines_dir / f"{t['line_id']}.json").read_text(encoding="utf-8"))
            for t in turns
        ]

    # Build spoken payload (ZERO stage directions read aloud)
    if multi_speaker:
        speaker_names = []
        seen_spk = set()
        prompt_lines = []
        for t in turns:
            s_label = {"chikki_squirrel": "Chikki", "gajju_elephant": "Gajju", "koko_monkey": "Koko"}.get(
                t["speaker_id"], "Narrator"
            )
            cleaned = sanitize_spoken_text(t["text"])
            prompt_lines.append(f"{s_label}: {cleaned}")
            if s_label not in seen_spk:
                seen_spk.add(s_label)
                speaker_names.append((s_label, KOKO_VOICES[t["speaker_id"]]))
        prompt_text = "\n\n".join(prompt_lines)
        speech_cfg = types.SpeechConfig(
            multi_speaker_voice_config=types.MultiSpeakerVoiceConfig(
                speaker_voice_configs=[
                    types.SpeakerVoiceConfig(
                        speaker=lbl,
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=vname)
                        ),
                    )
                    for lbl, vname in speaker_names
                ]
            )
        )
    else:
        prompt_text = "\n\n".join(sanitize_spoken_text(t["text"]) for t in turns)
        vname = KOKO_VOICES[turns[0]["speaker_id"]]
        speech_cfg = types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=vname)
            )
        )

    if not (batch_wav.is_file() and batch_mp3.is_file() and batch_meta.is_file()):
        client = _create_client()
        cfg = types.GenerateContentConfig(response_modalities=["AUDIO"], speech_config=speech_cfg)
        errors: list[str] = []
        raw_wav: bytes | None = None
        used_model: str | None = None

        for model_name in BATCH_TTS_MODELS:
            for attempt in range(1, 3):
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=prompt_text,
                        config=cfg,
                    )
                    cands = getattr(resp, "candidates", None) or []
                    if not cands or not cands[0].content or not cands[0].content.parts:
                        raise RuntimeError(f"Empty response from {model_name}")
                    inline = next(
                        (p.inline_data for p in cands[0].content.parts if getattr(p, "inline_data", None)),
                        None,
                    )
                    if inline is None or not inline.data:
                        raise RuntimeError(f"No audio inline_data from {model_name}")
                    raw_wav = _inline_audio_to_wav_bytes(inline.data, getattr(inline, "mime_type", None))
                    used_model = model_name
                    break
                except Exception as exc:  # noqa: BLE001
                    err_str = str(exc)
                    errors.append(f"{model_name}#{attempt}: {err_str[:220]}")
                    if "PerDay" in err_str or "INVALID_ARGUMENT" in err_str:
                        break
                    time.sleep(3.5 * attempt)
            if raw_wav is not None:
                break

        if raw_wav is None or used_model is None:
            raise GeminiTTSUnavailableError(
                f"Gemini TTS failed for batch {batch_id} (Edge-TTS fallback prohibited): " + " | ".join(errors[-4:])
            )

        dur, rms = _transcode_to_story_formats(raw_wav, batch_wav, batch_mp3)
        batch_meta.write_text(
            json.dumps(
                {
                    "batch_id": batch_id,
                    "provider": "google_gemini_tts",
                    "model_used": used_model,
                    "multi_speaker": multi_speaker,
                    "duration_seconds": dur,
                    "rms": rms,
                    "turn_ids": [t["line_id"] for t in turns],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    else:
        used_model = json.loads(batch_meta.read_text(encoding="utf-8"))["model_used"]

    full_samples = _load_wav_48k(batch_wav)
    clips = split_audio_by_text_proportions(full_samples, [t["text"] for t in turns], sr=48000)

    out_items: list[dict[str, Any]] = []
    for t, clip_arr in zip(turns, clips):
        lid = t["line_id"]
        clip_wav = lines_dir / f"{lid}.wav"
        clip_dur = _write_wav_48k(clip_wav, clip_arr)
        rms = float(np.sqrt(np.mean(clip_arr**2))) if len(clip_arr) > 0 else 0.0
        item = {
            "line_id": lid,
            "speaker_id": t["speaker_id"],
            "voice_name": KOKO_VOICES[t["speaker_id"]],
            "emotion": t["emotion"],
            "provider": "google_gemini_tts",
            "model_used": used_model,
            "batch_id": batch_id,
            "duration_seconds": clip_dur,
            "rms": round(rms, 5),
            "wav_path": str(clip_wav.relative_to(ROOT_DIR)).replace("\\", "/"),
            "text": t["text"],
        }
        (lines_dir / f"{lid}.json").write_text(json.dumps(item, indent=2, ensure_ascii=False), encoding="utf-8")
        out_items.append(item)
    return out_items


def synthesize_koko_language_speech(language: str, *, pace_seconds: float = 2.0) -> dict[str, Any]:
    """Synthesize all 19 dialogue/narration lines for one language in 5 Gemini TTS calls."""
    bp = build_koko_story_blueprint(language)
    lang = bp["language"]
    all_turns: list[dict[str, Any]] = []
    for sc in bp["scenes"]:
        all_turns.extend(sc["dialogue"])

    # Group strictly in 5 compatible batches matching voice & emotion polarity
    batches = [
        ("narrator", [t for t in all_turns if t["batch_group"] == "narrator"], False),
        ("koko_eager", [t for t in all_turns if t["batch_group"] == "koko_eager"], False),
        ("koko_worried", [t for t in all_turns if t["batch_group"] == "koko_worried"], False),
        ("friends_pair_1", [t for t in all_turns if t["batch_group"] == "friends_pair_1"], True),
        ("friends_pair_2", [t for t in all_turns if t["batch_group"] == "friends_pair_2"], True),
    ]
    results: dict[str, dict[str, Any]] = {}
    for bname, turns, is_ms in batches:
        items = synthesize_koko_batch_tts(
            batch_id=f"koko_{lang}_{bname}",
            language=lang,
            turns=turns,
            multi_speaker=is_ms,
        )
        for it in items:
            results[it["line_id"]] = it
        time.sleep(pace_seconds)

    total_speech = round(sum(v["duration_seconds"] for v in results.values()), 3)
    return {"language": lang, "line_count": len(results), "total_speech_seconds": total_speech, "lines": results}


def _lerp(a: float, b: float, u: float) -> float:
    return a + (b - a) * max(0.0, min(1.0, u))


def _ease_in_out(u: float) -> float:
    u = max(0.0, min(1.0, float(u)))
    return u * u * (3.0 - 2.0 * u)


def build_koko_timeline_and_audio(language: str) -> dict[str, Any]:
    """Build 180-240s master 30 FPS timeline, RMS active-speaker lip-sync, & mixed audio track."""
    bp = build_koko_story_blueprint(language)
    lang = bp["language"]
    lines_dir = KOKO_OUT_DIR / "audio" / lang
    fps = 30

    # Measure total pure speech across all 19 lines
    line_samples: dict[str, np.ndarray] = {}
    speech_sum = 0.0
    for sc in bp["scenes"]:
        for dl in sc["dialogue"]:
            arr = _load_wav_48k(lines_dir / f"{dl['line_id']}.wav")
            line_samples[dl["line_id"]] = arr
            speech_sum += len(arr) / 48000.0

    # Calibrate scene acting pauses so total story falls squarely in 185-230s (between 3 and 4 minutes!)
    base_gaps = sum(float(sc.get("pre_pause_s", 0.8)) + float(sc.get("post_pause_s", 1.2)) for sc in bp["scenes"]) + 18 * 0.45
    target_total = max(186.0, min(228.0, speech_sum + base_gaps))
    if speech_sum + base_gaps < 186.0:
        # Distribute natural scenic acting & mango-gathering showcase time evenly across scenes
        extra_needed = 190.0 - speech_sum
        gap_scale = max(1.0, extra_needed / max(1.0, base_gaps))
    elif speech_sum + base_gaps > 235.0:
        avail = max(4.0, 232.0 - speech_sum)
        gap_scale = avail / max(1.0, base_gaps)
    else:
        gap_scale = 1.0

    cur_t = 0.0
    dialogue_chunks: list[np.ndarray] = []
    music_segments: list[dict[str, Any]] = []
    sfx_events: list[dict[str, Any]] = []
    timeline_beats: list[dict[str, Any]] = []
    scene_spans: list[dict[str, Any]] = []

    for sc in bp["scenes"]:
        sc_start = round(cur_t, 3)
        pre_s = round(float(sc.get("pre_pause_s", 0.8)) * gap_scale, 3)
        post_s = round(float(sc.get("post_pause_s", 1.2)) * gap_scale, 3)

        n_dl = len(sc["dialogue"])
        for idx, dl in enumerate(sc["dialogue"]):
            lid = dl["line_id"]
            samples = line_samples[lid]
            speech_s = len(samples) / 48000.0
            pad_b = pre_s if idx == 0 else round(0.45 * gap_scale, 3)
            pad_a = post_s if idx == n_dl - 1 else round(0.35 * gap_scale, 3)

            b_start = round(cur_t, 3)
            sp_start = round(cur_t + pad_b, 3)
            sp_end = round(sp_start + speech_s, 3)
            b_end = round(sp_end + pad_a, 3)

            if round(pad_b * 48000) > 0:
                dialogue_chunks.append(np.zeros(round(pad_b * 48000), dtype=np.float32))
            dialogue_chunks.append(samples)
            if round(pad_a * 48000) > 0:
                dialogue_chunks.append(np.zeros(round(pad_a * 48000), dtype=np.float32))

            visemes: list[str] = []
            if dl["speaker_id"] in ("gajju_elephant", "chikki_squirrel", "koko_monkey"):
                n_sf = max(1, math.ceil(speech_s * fps))
                ls = analyze_audio(str(lines_dir / f"{lid}.wav"), fps=fps, frame_count=n_sf)
                visemes = [item["mouth_shape"] for item in ls]

            if dl.get("sfx"):
                sfx_p = SFX_DIR / f"{dl['sfx']}.mp3"
                if sfx_p.is_file():
                    sfx_events.append({"path": str(sfx_p), "time_seconds": round(sp_start + 0.15, 3), "gain": 0.85})

            timeline_beats.append({
                "scene_id": sc["scene_id"],
                "scene_title": sc["title"],
                "background_id": sc["background_id"],
                "tree_visible": sc.get("tree_visible", False),
                "tree_pos": sc.get("tree_pos", [1300, 848]),
                "tree_state": dl.get("tree_state_override") or sc.get("tree_state", "full_of_mangoes"),
                "ground_mangoes": sc.get("ground_mangoes", 0),
                "camera": sc["camera"],
                "beat_start": b_start,
                "speech_start": sp_start,
                "speech_end": sp_end,
                "beat_end": b_end,
                "speech_visemes": visemes,
                **dl,
            })
            cur_t = b_end

        sc_end = round(cur_t, 3)
        music_segments.append({
            "path": str(MUSIC_DIR / f"{sc['music_track']}.mp3"),
            "duration_seconds": round(sc_end - sc_start, 3),
        })
        scene_spans.append({"scene_id": sc["scene_id"], "start": sc_start, "end": sc_end, "title": sc["title"]})

    # Align audio length strictly to exact 1/30s multiple (1600 samples/frame @ 48kHz)
    dlg_raw = np.concatenate(dialogue_chunks)
    n_frames = max(1, math.ceil(len(dlg_raw) / 1600))
    aligned_len = n_frames * 1600
    if len(dlg_raw) < aligned_len:
        dlg_raw = np.concatenate([dlg_raw, np.zeros(aligned_len - len(dlg_raw), dtype=np.float32)])
    actual_dur = round(n_frames / float(fps), 3)
    if not (180.0 <= actual_dur <= 240.0):
        raise ValueError(f"Story {lang} duration {actual_dur}s must be strictly between 180s (3 min) and 240s (4 min)!")

    # Mix all audio layers with clean ducking
    mixed_mp3 = lines_dir / f"koko_complete_mixed_{lang}.mp3"
    mixed_wav = lines_dir / f"koko_complete_mixed_{lang}.wav"
    mix_stats = mix_audio_layers(
        dialogue_samples=dlg_raw,
        music_segments=music_segments,
        ambience_path=str(AMBIENCE_DIR / "peaceful_forest.mp3"),
        sfx_events=sfx_events,
        output_mp3=mixed_mp3,
        output_wav=mixed_wav,
        dialogue_volume=1.0,
        music_volume=0.10,
        ambience_volume=0.055,
        sfx_volume=0.22,
        duck_music_under_speech=0.35,
        duck_ambience_under_speech=0.60,
        total_duration_seconds=actual_dur,
    )
    if not verify_mp3_with_ffmpeg(mixed_mp3):
        raise RuntimeError(f"FFmpeg MP3 verification failed: {mixed_mp3}")

    # Evaluate exact 30 FPS frames
    metas = {
        cid: AnimalCharacterRig(CHARS_DIR / cid).metadata
        for cid in ("gajju_elephant", "chikki_squirrel", "koko_monkey")
    }
    frames: list[dict[str, Any]] = []
    for fi in range(n_frames):
        t = fi / float(fps)
        tb = timeline_beats[-1]
        for cand in timeline_beats:
            if cand["beat_start"] <= t <= cand["beat_end"] + 1e-6:
                tb = cand
                break

        span = max(0.05, tb["beat_end"] - tb["beat_start"])
        u = max(0.0, min(1.0, (t - tb["beat_start"]) / span))
        is_speech = tb["speech_start"] <= t <= tb["speech_end"]
        spk = tb["speaker_id"] if is_speech else "none"

        # Compute character states cleanly
        chars_frame: dict[str, Any] = {}
        char_specs = (("gajju_elephant", "gajju", 0.58), ("chikki_squirrel", "chikki", 0.45), ("koko_monkey", "koko", 0.50))

        # Pre-resolve positions for mutual gaze
        pos_map = {}
        for cid, sk, sc_val in char_specs:
            cs = tb[sk]
            px = _lerp(cs["x0"], cs["x1"], _ease_in_out(min(1.0, u * 1.18)))
            pos_map[cid] = (px, float(cs["y"]), cs["facing"], cs.get("visible", True))

        for cid, sk, c_scale in char_specs:
            cs = tb[sk]
            px, py, facing, visible = pos_map[cid]
            is_char_spk = is_speech and tb["speaker_id"] == cid
            pose = evaluate_koko_story_acting(
                cid,
                action=cs["action"],
                progress=u,
                time_s=t,
                emotion=cs["emotion"],
                intensity=float(tb.get("intensity", 0.78)),
                is_speaking=is_char_spk,
            )

            # Gaze toward active speaker or nearest partner ahead
            targets = [p for k, p in pos_map.items() if k != cid and p[3]]
            if is_speech and tb["speaker_id"] in pos_map and tb["speaker_id"] != cid and pos_map[tb["speaker_id"]][3]:
                tx, ty = pos_map[tb["speaker_id"]][0], pos_map[tb["speaker_id"]][1] - 130.0
            elif targets:
                tx, ty = targets[0][0], targets[0][1] - 130.0
            else:
                tx, ty = (tb["tree_pos"][0], 450.0) if tb["tree_visible"] else (px + 200.0, py - 120.0)

            gaze = compute_eye_gaze_offset(actor_x=px, actor_y=py, facing_direction=facing, target_x=tx, target_y=ty)
            blink_phase = {"gajju_elephant": 0.0, "chikki_squirrel": 1.1, "koko_monkey": 2.2}[cid]
            blink = 0.08 < ((t + blink_phase) % 3.35) < 0.20

            # Active speaker ONLY lip-sync (Narrator leaves ALL character mouths closed!)
            viseme = "closed"
            if is_char_spk and tb["speech_visemes"]:
                idx = min(len(tb["speech_visemes"]) - 1, max(0, int((t - tb["speech_start"]) * fps)))
                viseme = tb["speech_visemes"][idx]

            chars_frame[cid] = {
                "visible": visible,
                "x": round(px, 2),
                "y": py,
                "scale": c_scale,
                "facing": facing,
                "emotion": cs["emotion"],
                "viseme": viseme,
                "gaze": list(gaze),
                "blink": blink,
                **pose,
            }

        # Mango props state (strict continuity: falling in Scene 4, gathered cleanly in Scene 5/6/7)
        mangoes: list[dict[str, Any]] = []
        if tb["scene_id"] == "scene_04_koko_fails":
            kx = chars_frame["koko_monkey"]["x"]
            spots = [(kx - 90, 845), (kx - 35, 852), (kx + 25, 848), (kx + 80, 854), (kx + 135, 846)]
            for m_i, (mx, my) in enumerate(spots):
                start_y = 580.0 if tb["line_id"] == "s4_l2" else my
                cur_y = _lerp(start_y, my, min(1.0, max(0.0, (u - 0.15) / 0.55))) if tb["line_id"] == "s4_l2" else my
                mangoes.append({"x": round(mx, 1), "y": round(cur_y, 1), "scale": 0.45, "rot": (m_i * 19 - 25)})
        elif tb["scene_id"] == "scene_05_friends_help":
            # Gajju trunk cradles one lifted mango; others sit neatly in center clearing
            g_meta = metas["gajju_elephant"]
            tp = g_meta["joint_pivots"]["trunk_tip"]
            gga = g_meta["ground_alignment"]
            gc = chars_frame["gajju_elephant"]
            tx_w, ty_w = transform_joint_to_world(
                tp["x"], tp["y"], ground_x=gc["x"], ground_y=gc["y"], scale=gc["scale"],
                anchor_x=gga["anchor_x"], anchor_y=gga["ground_y"], facing_direction=gc["facing"],
                body_dx=gc["body_dx"], body_dy=gc["body_dy"]
            )
            mangoes.append({"x": round(tx_w + 10, 1), "y": round(ty_w - 8, 1), "scale": 0.44, "rot": -10})
            for m_i, (mx, my) in enumerate([(700, 848), (748, 854), (795, 850)]):
                mangoes.append({"x": mx, "y": my, "scale": 0.45, "rot": m_i * 15 - 15})
        elif tb["scene_id"] in ("scene_06_koko_apologizes", "scene_07_sharing_happily", "scene_08_moral_ending"):
            # Neatly gathered sharing mangoes between friends
            for m_i, (mx, my) in enumerate([(685, 850), (735, 854), (925, 850)]):
                mangoes.append({"x": mx, "y": my, "scale": 0.45, "rot": m_i * 12 - 12})

        title_alpha = max(0.0, 1.0 - max(0.0, t - 2.0) / 0.7) if t < 2.7 else 0.0
        moral_card = tb["scene_id"] == "scene_08_moral_ending"

        frames.append({
            "frame": fi,
            "t": round(t, 4),
            "scene_id": tb["scene_id"],
            "background_id": tb["background_id"],
            "speaker_id": spk,
            "subtitle": tb["text"] if is_speech else "",
            "camera": tb["camera"],
            "title_alpha": round(title_alpha, 3),
            "moral_card": moral_card,
            "tree": {
                "visible": tb["tree_visible"],
                "x": tb["tree_pos"][0],
                "y": tb["tree_pos"][1],
                "state": tb["tree_state"],
            },
            "mangoes": mangoes,
            "characters": chars_frame,
        })

    tl_obj = {
        "story_id": bp["story_id"],
        "language": lang,
        "title": bp["title"],
        "moral": bp["moral"],
        "fps": fps,
        "total_frames": n_frames,
        "actual_duration_seconds": actual_dur,
        "tts_provider": "google_gemini_tts",
        "voices": KOKO_VOICES,
        "scene_spans": scene_spans,
        "audio": {
            "mixed_mp3": str(mixed_mp3.relative_to(ROOT_DIR)).replace("\\", "/"),
            "mixed_wav": str(mixed_wav.relative_to(ROOT_DIR)).replace("\\", "/"),
            "mix_stats": mix_stats,
        },
        "frames": frames,
    }
    tl_path = KOKO_OUT_DIR / f"koko_timeline_{lang}.json"
    tl_path.parent.mkdir(parents=True, exist_ok=True)
    tl_path.write_text(json.dumps(tl_obj, indent=2, ensure_ascii=False), encoding="utf-8")
    return tl_obj
