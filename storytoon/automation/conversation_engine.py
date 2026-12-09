"""Generic N-character conversation choreography, directional eye-contact, and audio lip-sync engine."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from storytoon.asset_database import ROOT
from storytoon.automation.animation_state_machine import StateSegment, evaluate_character_track
from storytoon.automation.locomotion_profiles import get_locomotion_profile
from storytoon.character_orientation import compute_eye_gaze_offset, compute_facing_direction, normalize_facing
from storytoon.lip_sync import analyze_audio

# Character head eye-line offsets above ground (in world stage pixels approx. at default scale)
_HEAD_HEIGHT_OFFSET_PX: dict[str, float] = {
    "gajju_elephant": 340.0,
    "chikki_squirrel": 165.0,
    "koko_monkey": 235.0,
}

_BLINK_PERIODS_S: dict[str, tuple[float, float]] = {
    "gajju_elephant": (3.7, 0.45),
    "chikki_squirrel": (2.9, 1.15),
    "koko_monkey": (3.3, 1.85),
}


@dataclass
class ConversationParticipant:
    """Participant configuration inside a multi-character conversation scene."""

    character_id: str
    start_x: float
    ground_y: float = 935.0
    scale: float | None = None
    initial_facing: str = "right"
    walk_in_to_x: float | None = None
    walk_in_duration_s: float = 0.0

    def effective_scale(self) -> float:
        return float(get_locomotion_profile(self.character_id).default_scale if self.scale is None else self.scale)


@dataclass
class ConversationTurn:
    """Single dialogue or narration beat inside a generic multi-character conversation."""

    turn_id: str
    speaker_id: str
    text: str
    duration_s: float
    target_character_id: str | None = None
    emotion: str = "neutral"
    intensity: float = 0.78
    audio_path: str | Path | None = None
    move_to: dict[str, float] = field(default_factory=dict)
    pre_walk_s: float = 0.0
    listener_reactions: dict[str, dict[str, Any]] = field(default_factory=dict)
    language: str = "en"


def is_blinking_at_time(character_id: str, time_s: float) -> bool:
    """Return staggered per-character natural eye blink state (never identical across cast)."""
    period, offset = _BLINK_PERIODS_S.get(character_id, (3.4, 0.2))
    phase = (float(time_s) + offset) % period
    return phase < 0.14


def compute_conversational_gaze(
    *,
    actor_id: str,
    actor_x: float,
    actor_y: float,
    actor_facing: str,
    target_id: str | None,
    target_x: float | None,
    target_y: float | None,
) -> list[float]:
    """Compute crisp conversational eye-gaze iris offset looking naturally toward target's head."""
    if target_x is None:
        return [0.0, 0.0]
    actor_head_y = float(actor_y) - _HEAD_HEIGHT_OFFSET_PX.get(actor_id, 220.0)
    tgt_head_y = float(target_y if target_y is not None else actor_y) - _HEAD_HEIGHT_OFFSET_PX.get(
        target_id or "", 220.0
    )
    gx, gy = compute_eye_gaze_offset(
        actor_x=actor_x,
        actor_y=actor_head_y,
        facing_direction=actor_facing,
        target_x=target_x,
        target_y=tgt_head_y,
    )
    return [round(float(gx), 2), round(float(gy), 2)]


def load_cached_gemini_turn_audio(audio_rel_or_abs: str | Path, *, base_root: Path = ROOT) -> dict[str, Any]:
    """Load an already-synthesized Google Gemini TTS WAV & companion JSON metadata (ZERO API calls)."""
    ap = Path(audio_rel_or_abs)
    if not ap.is_absolute():
        ap = base_root / ap
    if not ap.is_file():
        raise FileNotFoundError(f"Cached Gemini audio WAV missing: {ap}")

    meta_path = ap.with_suffix(".json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    provider = str(meta.get("provider", "google_gemini_tts")).lower()
    if "edge" in provider:
        raise ValueError(f"Forbidden Edge-TTS audio metadata rejected: {meta_path}")

    frames_30 = analyze_audio(ap, fps=30)
    duration_s = round(len(frames_30) / 30.0, 4)
    return {
        "audio_path": ap.relative_to(base_root).as_posix() if ap.is_relative_to(base_root) else str(ap),
        "provider": meta.get("provider", "google_gemini_tts"),
        "voice_name": meta.get("voice_name", ""),
        "speaker_id": meta.get("speaker_id", ""),
        "language": meta.get("language", "en"),
        "emotion": meta.get("emotion", "neutral"),
        "text": meta.get("text", ""),
        "duration_s": duration_s,
        "lip_sync_frames": frames_30,
    }


def _resolve_target_partner(
    actor_id: str,
    speaker_id: str,
    target_character_id: str | None,
    positions: dict[str, float],
    active_ids: list[str],
) -> str | None:
    """Determine who `actor_id` should face and look toward during a beat."""
    others = [cid for cid in active_ids if cid != actor_id]
    if not others:
        return None
    if actor_id == speaker_id:
        if target_character_id and target_character_id in positions and target_character_id != actor_id:
            return target_character_id
        # Pick nearest partner on stage
        return min(others, key=lambda cid: abs(positions[cid] - positions[actor_id]))
    if speaker_id in positions:
        return speaker_id
    # Narrator beat: each animal faces center/nearest companion naturally
    return min(others, key=lambda cid: abs(positions[cid] - positions[actor_id]))


def build_conversation_timeline(
    *,
    participants: list[ConversationParticipant],
    turns: list[ConversationTurn],
    background_id: str = "enchanted_forest_clearing",
    fps: int = 30,
    pause_between_turns_s: float = 0.25,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Compile a deterministic N-character conversation + walk-in timeline at exact FPS."""
    if not participants:
        raise ValueError("Conversation requires at least 1 character participant.")
    if not turns:
        raise ValueError("Conversation requires at least 1 turn.")

    part_map: dict[str, ConversationParticipant] = {p.character_id: p for p in participants}
    active_ids = [p.character_id for p in participants]
    cur_pos: dict[str, float] = {p.character_id: float(p.start_x) for p in participants}
    cur_facing: dict[str, str] = {p.character_id: normalize_facing(p.initial_facing) for p in participants}
    tracks: dict[str, list[StateSegment]] = {cid: [] for cid in active_ids}

    t_cursor = 0.0
    turn_windows: list[dict[str, Any]] = []

    # Optional initial walk-in entrance where characters arrive & settle cleanly before speaking
    max_walk_in = max((float(p.walk_in_duration_s) for p in participants if p.walk_in_to_x is not None), default=0.0)
    if max_walk_in > 0.0:
        for p in participants:
            cid = p.character_id
            w_dur = float(p.walk_in_duration_s)
            dest_x = float(p.walk_in_to_x if p.walk_in_to_x is not None else cur_pos[cid])
            if p.walk_in_to_x is not None and w_dur > 0.0 and abs(dest_x - cur_pos[cid]) > 2.0:
                walk_dir = "right" if dest_x > cur_pos[cid] else "left"
                tracks[cid].append(
                    StateSegment(
                        state="walking",
                        start_s=t_cursor,
                        end_s=t_cursor + w_dur,
                        x0=cur_pos[cid],
                        x1=dest_x,
                        y=p.ground_y,
                        facing=walk_dir,
                        emotion="happy",
                        intensity=0.72,
                    )
                )
                cur_pos[cid] = dest_x
                cur_facing[cid] = walk_dir
                if w_dur < max_walk_in:
                    tracks[cid].append(
                        StateSegment(
                            state="idle",
                            start_s=t_cursor + w_dur,
                            end_s=t_cursor + max_walk_in,
                            x0=dest_x,
                            x1=dest_x,
                            y=p.ground_y,
                            facing=walk_dir,
                            emotion="neutral",
                        )
                    )
            else:
                tracks[cid].append(
                    StateSegment(
                        state="idle",
                        start_s=t_cursor,
                        end_s=t_cursor + max_walk_in,
                        x0=cur_pos[cid],
                        x1=cur_pos[cid],
                        y=p.ground_y,
                        facing=cur_facing[cid],
                        emotion="neutral",
                    )
                )
        t_cursor += max_walk_in

    # Process each dialogue / narrator turn cleanly
    for turn in turns:
        # Step A: Optional pre-turn character reposition walk (stops BEFORE speaking!)
        if turn.move_to and turn.pre_walk_s > 0.0:
            pw = float(turn.pre_walk_s)
            for cid in active_ids:
                if cid in turn.move_to and abs(float(turn.move_to[cid]) - cur_pos[cid]) > 2.0:
                    dest_x = float(turn.move_to[cid])
                    w_dir = "right" if dest_x > cur_pos[cid] else "left"
                    tracks[cid].append(
                        StateSegment(
                            state="walking",
                            start_s=t_cursor,
                            end_s=t_cursor + pw,
                            x0=cur_pos[cid],
                            x1=dest_x,
                            y=part_map[cid].ground_y,
                            facing=w_dir,
                            emotion=turn.emotion,
                            intensity=0.75,
                        )
                    )
                    cur_pos[cid] = dest_x
                    cur_facing[cid] = w_dir
                else:
                    tracks[cid].append(
                        StateSegment(
                            state="idle",
                            start_s=t_cursor,
                            end_s=t_cursor + pw,
                            x0=cur_pos[cid],
                            x1=cur_pos[cid],
                            y=part_map[cid].ground_y,
                            facing=cur_facing[cid],
                            emotion="neutral",
                        )
                    )
            t_cursor += pw

        # Step B: Smoothly load cached Gemini lip-sync frames when WAV audio is attached
        audio_info: dict[str, Any] | None = None
        turn_dur = float(turn.duration_s)
        lip_frames: list[dict[str, Any]] = []
        if turn.audio_path:
            audio_info = load_cached_gemini_turn_audio(turn.audio_path, base_root=base_root)
            turn_dur = max(turn_dur, float(audio_info["duration_s"]))
            lip_frames = audio_info["lip_sync_frames"]

        # Step C: Resolve target facing & smooth turns for all participants
        desired_facing: dict[str, str] = {}
        target_ids: dict[str, str | None] = {}
        for cid in active_ids:
            tgt = _resolve_target_partner(cid, turn.speaker_id, turn.target_character_id, cur_pos, active_ids)
            target_ids[cid] = tgt
            tgt_x = cur_pos[tgt] if tgt else None
            desired_facing[cid] = compute_facing_direction(
                actor_x=cur_pos[cid],
                partner_x=tgt_x,
                fallback=cur_facing[cid],
            )

        any_turn = any(desired_facing[cid] != cur_facing[cid] for cid in active_ids)
        turn_lead_s = 0.24 if any_turn and turn_dur > 0.6 else 0.0
        if turn_lead_s > 0.0:
            for cid in active_ids:
                state_name = "turning" if desired_facing[cid] != cur_facing[cid] else "listening"
                tracks[cid].append(
                    StateSegment(
                        state=state_name,
                        start_s=t_cursor,
                        end_s=t_cursor + turn_lead_s,
                        x0=cur_pos[cid],
                        x1=cur_pos[cid],
                        y=part_map[cid].ground_y,
                        facing=desired_facing[cid],
                        turn_from_facing=cur_facing[cid],
                        target_facing=desired_facing[cid],
                        emotion=turn.emotion if cid == turn.speaker_id else "neutral",
                    )
                )
                cur_facing[cid] = desired_facing[cid]
            t_cursor += turn_lead_s

        # Step D: Dialogue / Narration hold window
        speak_start_s = t_cursor
        speak_end_s = speak_start_s + turn_dur
        for cid in active_ids:
            tgt = target_ids[cid]
            tgt_x = cur_pos[tgt] if tgt else None
            tgt_y = part_map[tgt].ground_y if tgt else None
            if cid == turn.speaker_id:
                st = "talking"
                emo = turn.emotion
                gest = "default"
            elif cid in turn.listener_reactions:
                rc = turn.listener_reactions[cid]
                st = str(rc.get("state", "reacting"))
                emo = str(rc.get("emotion", "curious"))
                gest = str(rc.get("gesture", "happy_nod"))
            else:
                st = "listening"
                emo = "happy" if turn.emotion in ("happy", "excited") else "neutral"
                gest = "default"
            tracks[cid].append(
                StateSegment(
                    state=st,
                    start_s=speak_start_s,
                    end_s=speak_end_s,
                    x0=cur_pos[cid],
                    x1=cur_pos[cid],
                    y=part_map[cid].ground_y,
                    facing=cur_facing[cid],
                    emotion=emo,
                    intensity=turn.intensity if cid == turn.speaker_id else 0.65,
                    gesture=gest,
                    look_target_x=tgt_x,
                    look_target_y=tgt_y,
                )
            )

        turn_windows.append({
            "turn_id": turn.turn_id,
            "speaker_id": turn.speaker_id,
            "target_character_id": turn.target_character_id,
            "text": turn.text,
            "language": turn.language,
            "emotion": turn.emotion,
            "start_s": round(speak_start_s, 4),
            "end_s": round(speak_end_s, 4),
            "audio_path": audio_info["audio_path"] if audio_info else None,
            "voice_name": audio_info["voice_name"] if audio_info else None,
            "lip_sync_frames": lip_frames,
            "target_ids": target_ids,
        })
        t_cursor = speak_end_s

        # Step E: Brief natural listening pause beat between turns
        if pause_between_turns_s > 0.0:
            for cid in active_ids:
                tracks[cid].append(
                    StateSegment(
                        state="listening",
                        start_s=t_cursor,
                        end_s=t_cursor + pause_between_turns_s,
                        x0=cur_pos[cid],
                        x1=cur_pos[cid],
                        y=part_map[cid].ground_y,
                        facing=cur_facing[cid],
                        emotion="neutral",
                    )
                )
            t_cursor += pause_between_turns_s

    total_duration_s = round(t_cursor, 4)
    total_frames = max(1, int(round(total_duration_s * fps)))
    timeline_frames: list[dict[str, Any]] = []

    for frame_idx in range(total_frames):
        t = frame_idx / float(fps)
        active_win = next(
            (w for w in turn_windows if w["start_s"] <= t < w["end_s"]),
            None,
        )
        speaker_id = active_win["speaker_id"] if active_win else "narrator"
        subtitle = active_win["text"] if active_win else ""

        chars_frame: dict[str, Any] = {}
        evaluated: dict[str, dict[str, Any]] = {}
        for cid in active_ids:
            p = part_map[cid]
            evaluated[cid] = evaluate_character_track(
                character_id=cid,
                segments=tracks[cid],
                time_s=t,
                scale=p.effective_scale(),
            )

        for cid in active_ids:
            pose = evaluated[cid]
            is_spk = bool(active_win is not None and speaker_id == cid and speaker_id != "narrator")
            if is_spk:
                lip_list = active_win["lip_sync_frames"]
                if lip_list:
                    local_f = min(len(lip_list) - 1, max(0, int(round((t - active_win["start_s"]) * fps))))
                    viseme = lip_list[local_f]["mouth_shape"]
                    openness = lip_list[local_f]["openness"]
                else:
                    osc = abs(math.sin(t * 14.0))
                    viseme = "open" if osc > 0.5 else ("mid" if osc > 0.25 else "small")
                    openness = round(osc * 0.7, 3)
            else:
                # Strict Narrator & Listener Mouth Suppression!
                viseme = "closed"
                openness = 0.0

            # Eye contact vector toward resolved partner
            tgt_cid = None
            if active_win and cid in active_win["target_ids"]:
                tgt_cid = active_win["target_ids"][cid]
            else:
                tgt_cid = _resolve_target_partner(
                    cid, speaker_id, None, {k: evaluated[k]["x"] for k in active_ids}, active_ids
                )
            gaze = compute_conversational_gaze(
                actor_id=cid,
                actor_x=pose["x"],
                actor_y=pose["y"],
                actor_facing=pose["facing"],
                target_id=tgt_cid,
                target_x=evaluated[tgt_cid]["x"] if tgt_cid else None,
                target_y=evaluated[tgt_cid]["y"] if tgt_cid else None,
            )

            chars_frame[cid] = {
                "visible": True,
                "x": pose["x"],
                "y": pose["y"],
                "scale": pose["scale"],
                "scale_x_mult": pose["scale_x_mult"],
                "facing": pose["facing"],
                "body_dx": pose["body_dx"],
                "body_dy": pose["body_dy"],
                "tilt_deg": pose["tilt_deg"],
                "state": pose["state"],
                "emotion": pose["emotion"],
                "joint_rotations": pose["joint_rotations"],
                "viseme": viseme,
                "mouth_openness": openness,
                "is_speaking": is_spk,
                "blink": is_blinking_at_time(cid, t),
                "gaze": gaze,
                "looking_at": tgt_cid,
                "estimated_foot_slide_px": pose["estimated_foot_slide_px"],
                "velocity_px_per_sec": pose["velocity_px_per_sec"],
            }

        timeline_frames.append({
            "frame": frame_idx,
            "time_seconds": round(t, 4),
            "background_id": background_id,
            "speaker_id": speaker_id,
            "subtitle": subtitle,
            "camera": {"zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0},
            "characters": chars_frame,
        })

    return {
        "schema_version": "1.0",
        "background_id": background_id,
        "fps": fps,
        "total_frames": total_frames,
        "duration_seconds": total_duration_s,
        "participants": [p.character_id for p in participants],
        "turn_windows": [
            {k: v for k, v in w.items() if k != "lip_sync_frames"} for w in turn_windows
        ],
        "frames": timeline_frames,
    }
