"""Google Gemini TTS provider for StoryToon Version 2.

Uses exclusively Google Gemini TTS models (primary: `gemini-3.8-flash-tts`)
and verified built-in prebuilt voices via the `google-genai` SDK (`v1beta`).
Never falls back silently to Edge-TTS or non-Gemini engines, never uses paid
Voice Design/Replication features, and never exposes API keys.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import time
import uuid
import wave
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from storytoon.config import load_settings
from storytoon.panchatantra_audio_library import verify_mp3_with_ffmpeg
from storytoon.video_config import get_ffmpeg

ROOT_DIR = Path(__file__).resolve().parent.parent
V2_OUTPUT_DIR = ROOT_DIR / "output" / "panchatantra_v2"
DEFAULT_CACHE_DIR = V2_OUTPUT_DIR / "audio_cache"
DEFAULT_CATALOG_PATH = V2_OUTPUT_DIR / "gemini_prebuilt_voices.json"

PRIMARY_GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"
SPEECH_METADATA_CAPABLE_MODELS: frozenset[str] = frozenset({
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
})
ALLOWED_GEMINI_TTS_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
)

# Curated prebuilt voice recommendations verified against Google Gemini v1beta voices.list()
V2_CHARACTER_VOICE_CANDIDATES: dict[str, dict[str, list[str]]] = {
    "en": {
        "gajju_elephant": ["achird", "puck", "enceladus"],
        "chikki_squirrel": ["leda", "zephyr", "aoede"],
        "meenu_deer": ["aoede", "zephyr", "leda"],
        "narrator": ["sulafat", "gacrux", "despina"],
    },
    "te": {
        "gajju_elephant": ["achird", "puck", "enceladus"],
        "chikki_squirrel": ["leda", "zephyr", "aoede"],
        "meenu_deer": ["aoede", "zephyr", "leda"],
        "narrator": ["sulafat", "gacrux", "despina"],
    },
}

DEFAULT_V2_VOICE_MAP: dict[str, dict[str, str]] = {
    "en": {
        "gajju_elephant": "achird",
        "chikki_squirrel": "leda",
        "meenu_deer": "aoede",
        "narrator": "sulafat",
    },
    "te": {
        "gajju_elephant": "achird",
        "chikki_squirrel": "leda",
        "meenu_deer": "aoede",
        "narrator": "sulafat",
    },
}

EMOTION_STYLE_DESCRIPTORS: dict[str, str] = {
    "neutral": "warm, calm, natural conversational storytelling tone for children",
    "happy": "bright, smiling, cheerful and affectionate tone for children",
    "excited": "high-energy, enthusiastic, sparkling wonder and joyful pacing for children",
    "sad": "soft, gentle, tender and sorrowful tone without sounding harsh",
    "angry": "firm, frustrated yet child-friendly controlled tone, never harsh or screaming",
    "curious": "inquisitive, bright, lifted questioning inflection full of wonder",
    "surprised": "wide-eyed delighted astonishment with lively pitch rise",
    "scared": "gentle, hesitant, slightly trembling cautious whisper for children",
    "apologetic": "sincere, soft-spoken, remorseful and caring tone",
    "encouraging": "warm, uplifting, confident and supportive friend tone",
    "shy": "soft, tender, bashful yet sweet and endearing gentle tone for children",
}

CHARACTER_STYLE_PREFIX: dict[str, dict[str, str]] = {
    "en": {
        "gajju_elephant": "Warm, gentle, lovable big-hearted young elephant speaking in natural Indian English for children",
        "chikki_squirrel": "Playful, bright, nimble little squirrel speaking with crisp lively energy in natural Indian English for children",
        "meenu_deer": "Gentle, sweet, cheerful young spotted deer speaking warm natural Indian English for children with soft conversational rhythm and natural pauses",
        "narrator": "Warm, expressive, clear traditional Indian children's storybook narrator",
    },
    "te": {
        "gajju_elephant": "Warm, gentle, lovable young elephant speaking natural expressive colloquial Telugu for children",
        "chikki_squirrel": "Playful, lively, cheerful little squirrel speaking natural expressive colloquial Telugu for children",
        "meenu_deer": "Gentle, sweet, cheerful young spotted deer speaking clear natural expressive colloquial Telugu for children, warm conversational rhythm with natural pauses, not robotic or overly high-pitched",
        "narrator": "Warm, soothing, rhythmic traditional Telugu children's storybook narrator",
    },
}


class GeminiTTSUnavailableError(RuntimeError):
    """Raised when Google Gemini TTS cannot complete without falling back to non-Gemini TTS."""


class LocalAudioProcessingError(RuntimeError):
    """Raised when local FFmpeg or filesystem audio processing fails (distinct from API errors)."""

    def __init__(
        self,
        message: str,
        *,
        category: str = "local_audio_processing_failure",
        returncode: int | None = None,
        raw_wav_path: Path | None = None,
        target_path: Path | None = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.returncode = returncode
        self.raw_wav_path = str(raw_wav_path) if raw_wav_path else None
        self.target_path = str(target_path) if target_path else None


class LockedOutputFileError(LocalAudioProcessingError):
    """Raised when an existing audio output path is locked by another process (e.g., media player)."""

    def __init__(
        self,
        message: str,
        *,
        returncode: int | None = None,
        raw_wav_path: Path | None = None,
        target_path: Path | None = None,
    ) -> None:
        super().__init__(
            message,
            category="locked_output_file",
            returncode=returncode,
            raw_wav_path=raw_wav_path,
            target_path=target_path,
        )


@dataclass(frozen=True)
class GeminiVoiceInfo:
    """Metadata for a built-in Gemini prebuilt voice."""

    voice_id: str
    display_name: str
    gender: str
    accent: str


def sanitize_spoken_text(text: str) -> str:
    """Ensure dialogue text contains only speakable words and no leaked stage instructions."""
    cleaned = str(text or "").strip()
    cleaned = re.sub(r"\[[^\]]*\]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        raise ValueError("Spoken text must not be empty after sanitization.")
    return cleaned


def build_speech_style_direction(
    *,
    character_id: str,
    language: str,
    emotion: str = "neutral",
    intensity: float = 0.7,
    extra_direction: str | None = None,
) -> str:
    """Build unspoken SpeechMetadata.style guidance for Gemini TTS."""
    lang = "te" if language.lower().startswith("te") else "en"
    char_key = character_id if character_id in CHARACTER_STYLE_PREFIX[lang] else "narrator"
    emo_key = (emotion or "neutral").lower()
    emo_desc = EMOTION_STYLE_DESCRIPTORS.get(emo_key, EMOTION_STYLE_DESCRIPTORS["neutral"])
    clamped = max(0.0, min(1.0, float(intensity)))
    strength = "subtle" if clamped < 0.35 else ("vivid and expressive" if clamped >= 0.72 else "clear")
    parts = [
        CHARACTER_STYLE_PREFIX[lang][char_key],
        f"with {strength} {emo_desc}",
    ]
    if extra_direction:
        parts.append(str(extra_direction).strip())
    return "; ".join(p for p in parts if p)


def _create_client() -> genai.Client:
    """Create authenticated v1beta Google GenAI client without logging credentials."""
    settings = load_settings()
    return genai.Client(api_key=settings.gemini_api_key, http_options={"api_version": "v1beta"})


def list_prebuilt_voices(
    *,
    refresh: bool = False,
    catalog_path: Path | None = None,
) -> dict[str, GeminiVoiceInfo]:
    """Return built-in prebuilt Gemini voices from cache or live `voices.list()`."""
    target = catalog_path or DEFAULT_CATALOG_PATH
    if target.is_file() and not refresh:
        raw = json.loads(target.read_text(encoding="utf-8"))
        return {
            item["voice_id"]: GeminiVoiceInfo(
                voice_id=item["voice_id"],
                display_name=item.get("display_name") or item["voice_id"],
                gender=item.get("gender") or "unknown",
                accent=item.get("accent") or "unknown",
            )
            for item in raw.get("voices", [])
        }

    client = _create_client()
    voices: list[GeminiVoiceInfo] = []
    page_token: str | None = None
    while True:
        res = client.voices.list(type_=["prebuilt"], page_size=100, page_token=page_token)
        for v in res.voices or []:
            voices.append(
                GeminiVoiceInfo(
                    voice_id=str(v.id),
                    display_name=str(getattr(v, "display_name", None) or v.id),
                    gender=str(getattr(v, "gender", None) or "unknown"),
                    accent=str(getattr(v, "accent", None) or "unknown"),
                )
            )
        page_token = res.next_page_token
        if not page_token:
            break

    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "source": "google.genai.v1beta.voices.list(type_=['prebuilt'])",
        "count": len(voices),
        "voices": [
            {
                "voice_id": v.voice_id,
                "display_name": v.display_name,
                "gender": v.gender,
                "accent": v.accent,
            }
            for v in sorted(voices, key=lambda x: x.voice_id)
        ],
    }
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {v.voice_id: v for v in voices}


def validate_prebuilt_voice(voice_name: str, catalog_path: Path | None = None) -> str:
    """Validate that `voice_name` is an official built-in prebuilt Gemini voice."""
    name = str(voice_name or "").strip().lower()
    if not name:
        raise ValueError("Voice name cannot be empty.")
    catalog = list_prebuilt_voices(refresh=False, catalog_path=catalog_path)
    if name not in catalog:
        catalog = list_prebuilt_voices(refresh=True, catalog_path=catalog_path)
    if name not in catalog:
        raise ValueError(
            f"Voice '{voice_name}' is not an available built-in prebuilt Gemini voice. "
            f"Paid Voice Design/Replication is prohibited."
        )
    return name


def _inline_audio_to_wav_bytes(data: bytes, mime_type: str | None) -> bytes:
    """Normalize inline Gemini audio bytes (WAV or raw L16 PCM) to valid RIFF WAV bytes."""
    mime = (mime_type or "").lower()
    if data[:4] == b"RIFF":
        with wave.open(io.BytesIO(data), "rb") as wf:
            if wf.getnframes() <= 0:
                raise ValueError("Gemini returned empty WAV audio.")
        return data

    if "l16" in mime or "pcm" in mime or mime == "":
        rate_match = re.search(r"rate=(\d+)", mime)
        rate = int(rate_match.group(1)) if rate_match else 24000
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(data)
        return buf.getvalue()

    raise ValueError(f"Unsupported Gemini inline audio mime_type: {mime_type}")


def measure_audio_duration_ffmpeg(audio_path: Path) -> float:
    """Measure exact audio duration in seconds using ffprobe or WAV header."""
    ffmpeg = Path(get_ffmpeg())
    ffprobe = ffmpeg.with_name("ffprobe.exe" if ffmpeg.name.endswith(".exe") else "ffprobe")
    if ffprobe.is_file():
        res = subprocess.run(
            [
                str(ffprobe),
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return round(float(res.stdout.strip()), 3)

    if audio_path.suffix.lower() == ".wav":
        with wave.open(str(audio_path), "rb") as wf:
            return round(wf.getnframes() / float(wf.getframerate()), 3)

    raise RuntimeError(f"Could not determine duration for {audio_path}")


def _signed_exit_code(returncode: int | None) -> int | None:
    if returncode is None:
        return None
    rc = int(returncode)
    return rc - 0x100000000 if rc >= 0x80000000 else rc


def _is_lock_or_permission_oserror(exc: BaseException) -> tuple[bool, bool]:
    """Return `(is_locked, is_permission_denied)` without mutating files."""
    winerror = getattr(exc, "winerror", None)
    errno_val = getattr(exc, "errno", None)
    msg = str(exc).lower()
    if winerror in (32, 33) or "being used by another process" in msg or "sharing violation" in msg:
        return True, True
    if isinstance(exc, PermissionError) or winerror == 5 or errno_val == 13 or "permission denied" in msg or "access is denied" in msg:
        return False, True
    return False, False


def _is_ffmpeg_lock_or_permission_failure(returncode: int | None, stderr_text: str = "") -> tuple[bool, bool]:
    """Interpret FFmpeg/Windows exit status cleanly (`4294967283` unsigned == `-13` EACCES)."""
    signed = _signed_exit_code(returncode)
    low = (stderr_text or "").lower()
    is_locked = "being used by another process" in low or "sharing violation" in low
    is_perm = (
        signed in (-13, 13)
        or returncode == 4294967283
        or "permission denied" in low
        or "access is denied" in low
        or "could not open" in low and "permission" in low
    )
    return is_locked, is_perm


def is_file_locked(path: Path) -> tuple[bool, str | None]:
    """Non-destructively probe whether `path` is currently locked or unwritable by another process."""
    if not path.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            probe = path.parent / f".{path.name}.access.{uuid.uuid4().hex[:8]}.tmp"
            probe.write_bytes(b"")
            probe.unlink(missing_ok=True)
            return False, None
        except OSError as exc:
            return True, f"{type(exc).__name__}: {exc}"

    if not path.is_file():
        return True, f"Target path is not a regular file: {path}"

    # 1. Probe OS read/write open without truncating a single byte
    try:
        fd = os.open(str(path), os.O_RDWR)
        os.close(fd)
    except OSError as exc:
        return True, f"{type(exc).__name__} (winerror={getattr(exc, 'winerror', None)}, errno={getattr(exc, 'errno', None)}): {exc}"

    # 2. On Windows, a media player may allow read-write but forbid delete/rename-over-open
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            GENERIC_READ = 0x80000000
            DELETE = 0x00010000
            FILE_SHARE_READ = 0x00000001
            FILE_SHARE_WRITE = 0x00000002
            FILE_SHARE_DELETE = 0x00000004
            OPEN_EXISTING = 3
            INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

            handle = kernel32.CreateFileW(
                str(path),
                GENERIC_READ | DELETE,
                FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                None,
                OPEN_EXISTING,
                0x00000080,
                None,
            )
            if handle == INVALID_HANDLE_VALUE or handle == 0:
                err_code = ctypes.get_last_error()
                return True, f"Windows lock probe failed (winerror={err_code}) on {path}"
            kernel32.CloseHandle(handle)
        except OSError as exc:
            return True, f"{type(exc).__name__}: {exc}"

    return False, None


def resolve_non_destructive_versioned_path(target_path: Path) -> Path:
    """Return first non-existent unlocked sibling path (`name_v2.ext`, `name_v3.ext`, ...)."""
    idx = 2
    while True:
        cand = target_path.with_name(f"{target_path.stem}_v{idx}{target_path.suffix}")
        if not cand.exists():
            return cand
        idx += 1


def resolve_safe_output_triplet(
    wav_path: Path,
    mp3_path: Path,
    meta_path: Path | None = None,
    *,
    allow_versioned_fallback: bool = True,
) -> dict[str, Any]:
    """Validate destination WAV/MP3/JSON accessibility; resolve non-destructive `_vN` targets if locked."""
    candidates = [wav_path, mp3_path]
    if meta_path is not None:
        candidates.append(meta_path)

    locked_items: list[dict[str, str]] = []
    for p in candidates:
        locked, reason = is_file_locked(p)
        if locked:
            locked_items.append({"path": str(p), "reason": reason or "locked"})

    if not locked_items:
        return {
            "locked": False,
            "locked_paths": [],
            "fallback_used": False,
            "wav_path": wav_path,
            "mp3_path": mp3_path,
            "meta_path": meta_path,
        }

    if not allow_versioned_fallback:
        raise LockedOutputFileError(
            f"Destination audio file(s) locked or inaccessible: {[x['path'] for x in locked_items]}. "
            f"Details: {locked_items[0]['reason']}",
            target_path=Path(locked_items[0]["path"]),
        )

    idx = 2
    while True:
        w_cand = wav_path.with_name(f"{wav_path.stem}_v{idx}{wav_path.suffix}")
        m_cand = mp3_path.with_name(f"{mp3_path.stem}_v{idx}{mp3_path.suffix}")
        j_cand = meta_path.with_name(f"{meta_path.stem}_v{idx}{meta_path.suffix}") if meta_path is not None else None
        checks = [w_cand, m_cand] + ([j_cand] if j_cand is not None else [])
        if all((not p.exists()) or (not is_file_locked(p)[0]) for p in checks):
            if all(not p.exists() for p in checks):
                return {
                    "locked": True,
                    "locked_paths": locked_items,
                    "fallback_used": True,
                    "wav_path": w_cand,
                    "mp3_path": m_cand,
                    "meta_path": j_cand,
                }
        idx += 1


def validate_audio_output_accessibility(
    paths: list[Path],
    *,
    allow_versioned_fallback: bool = True,
) -> dict[str, Any]:
    """Validate accessibility for arbitrary audio output paths before API generation."""
    locked_items: list[dict[str, str]] = []
    resolved: dict[str, Path] = {}
    fallback_used = False
    for p in paths:
        locked, reason = is_file_locked(p)
        if locked:
            locked_items.append({"path": str(p), "reason": reason or "locked"})
            if not allow_versioned_fallback:
                raise LockedOutputFileError(
                    f"Destination file is locked or inaccessible by another process: {p} ({reason})",
                    target_path=p,
                )
            resolved[str(p)] = resolve_non_destructive_versioned_path(p)
            fallback_used = True
        else:
            resolved[str(p)] = p
    return {
        "accessible": len(locked_items) == 0,
        "locked_paths": locked_items,
        "fallback_used": fallback_used,
        "resolved_paths": resolved,
    }


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.tmp.{uuid.uuid4().hex[:10]}")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, target)
    except OSError as exc:
        is_locked, is_perm = _is_lock_or_permission_oserror(exc)
        if is_locked:
            raise LockedOutputFileError(f"Output file is locked by another process: {target}: {exc}", target_path=target) from exc
        if is_perm:
            raise LocalAudioProcessingError(
                f"Windows permission denied while writing {target}: {exc}",
                category="windows_permission_denied",
                target_path=target,
            ) from exc
        raise LocalAudioProcessingError(f"Local write failure for {target}: {exc}", target_path=target) from exc
    finally:
        tmp.unlink(missing_ok=True)


def save_raw_audio_with_provenance(
    raw_wav_bytes: bytes,
    raw_wav_path: Path,
    *,
    provenance: dict[str, Any],
    raw_meta_path: Path | None = None,
) -> dict[str, Any]:
    """Persist raw Gemini WAV bytes + request provenance atomically before FFmpeg normalization."""
    _atomic_write_bytes(raw_wav_path, raw_wav_bytes)
    raw_sha = hashlib.sha256(raw_wav_bytes).hexdigest()
    meta_target = raw_meta_path or raw_wav_path.with_suffix(".json")
    payload = {
        **provenance,
        "raw_wav_path": str(raw_wav_path.relative_to(ROOT_DIR)).replace("\\", "/")
        if raw_wav_path.is_relative_to(ROOT_DIR)
        else str(raw_wav_path),
        "raw_wav_sha256": raw_sha,
        "raw_saved_at": provenance.get("generated_at") or datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _atomic_write_bytes(meta_target, json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"))
    return {
        "raw_wav_path": raw_wav_path,
        "raw_meta_path": meta_target,
        "raw_wav_sha256": raw_sha,
        "provenance": payload,
    }


def _safe_replace_with_local_retry(
    src_tmp: Path,
    dst: Path,
    *,
    raw_wav_path: Path | None = None,
    allow_versioned_fallback: bool = True,
    max_local_retries: int = 2,
    retry_delay_s: float = 0.2,
) -> tuple[Path, bool, list[str]]:
    """Replace `dst` from `src_tmp` with bounded local retries and optional `_vN` fallback if locked."""
    notes: list[str] = []
    last_exc: OSError | None = None
    for attempt in range(1, max_local_retries + 2):
        try:
            os.replace(src_tmp, dst)
            return dst, False, notes
        except OSError as exc:
            last_exc = exc
            notes.append(f"replace_attempt_{attempt}:{type(exc).__name__}:{exc}")
            if attempt <= max_local_retries:
                time.sleep(retry_delay_s)

    if allow_versioned_fallback:
        fallback = resolve_non_destructive_versioned_path(dst)
        os.replace(src_tmp, fallback)
        notes.append(f"fallback_used:{fallback.name}")
        return fallback, True, notes

    assert last_exc is not None
    is_locked, is_perm = _is_lock_or_permission_oserror(last_exc)
    if is_locked:
        raise LockedOutputFileError(
            f"Destination audio file '{dst}' is locked by another process (raw audio preserved at {raw_wav_path}).",
            raw_wav_path=raw_wav_path,
            target_path=dst,
        ) from last_exc
    raise LocalAudioProcessingError(
        f"Failed to write audio destination '{dst}': {last_exc} (raw audio preserved at {raw_wav_path}).",
        category="windows_permission_denied" if is_perm else "local_audio_processing_failure",
        raw_wav_path=raw_wav_path,
        target_path=dst,
    ) from last_exc


def transcode_audio_safely(
    raw_wav_bytes: bytes | None,
    wav_48k_path: Path,
    mp3_path: Path,
    *,
    raw_save_path: Path | None = None,
    meta_path: Path | None = None,
    preserve_raw: bool = True,
    allow_versioned_fallback: bool = True,
    max_local_retries: int = 2,
) -> dict[str, Any]:
    """Normalize raw WAV -> unique temp 48kHz mono WAV + 192k MP3, preserving raw audio and safe replacement."""
    import numpy as np

    wav_48k_path.parent.mkdir(parents=True, exist_ok=True)
    mp3_path.parent.mkdir(parents=True, exist_ok=True)

    raw_p = raw_save_path or wav_48k_path.with_suffix(".raw.wav")
    raw_was_ephemeral = not preserve_raw
    if raw_wav_bytes is not None:
        if preserve_raw:
            if not raw_p.is_file() or raw_p.read_bytes() != raw_wav_bytes:
                _atomic_write_bytes(raw_p, raw_wav_bytes)
        else:
            raw_p = wav_48k_path.with_name(f".{wav_48k_path.stem}.raw.{uuid.uuid4().hex[:10]}.wav")
            _atomic_write_bytes(raw_p, raw_wav_bytes)
    elif not raw_p.is_file():
        raise LocalAudioProcessingError(
            f"Cannot transcode audio: missing raw WAV file at {raw_p}.",
            category="local_audio_processing_failure",
            raw_wav_path=raw_p,
            target_path=wav_48k_path,
        )

    triplet = resolve_safe_output_triplet(
        wav_48k_path,
        mp3_path,
        meta_path=meta_path,
        allow_versioned_fallback=allow_versioned_fallback,
    )
    target_wav: Path = triplet["wav_path"]
    target_mp3: Path = triplet["mp3_path"]
    target_meta: Path | None = triplet["meta_path"]
    precheck_fallback = bool(triplet["fallback_used"])

    token = uuid.uuid4().hex[:10]
    tmp_wav = target_wav.with_name(f".{target_wav.stem}.tmp.{token}.wav")
    tmp_mp3 = target_mp3.with_name(f".{target_mp3.stem}.tmp.{token}.mp3")
    ffmpeg = get_ffmpeg()
    local_attempts = 0
    local_errors: list[str] = []

    try:
        for attempt in range(1, max_local_retries + 2):
            local_attempts = attempt
            tmp_wav.unlink(missing_ok=True)
            tmp_mp3.unlink(missing_ok=True)
            try:
                subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        "-i",
                        str(raw_p),
                        "-af",
                        "highpass=f=70,acompressor=threshold=-20dB:ratio=2.2:attack=10:release=120,alimiter=limit=0.92",
                        "-ar",
                        "48000",
                        "-ac",
                        "1",
                        "-c:a",
                        "pcm_s16le",
                        str(tmp_wav),
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        "-i",
                        str(tmp_wav),
                        "-c:a",
                        "libmp3lame",
                        "-b:a",
                        "192k",
                        "-ar",
                        "48000",
                        "-ac",
                        "1",
                        str(tmp_mp3),
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                if not verify_mp3_with_ffmpeg(tmp_mp3):
                    raise LocalAudioProcessingError(
                        f"FFmpeg verification failed for generated temp MP3: {tmp_mp3}",
                        category="local_audio_processing_failure",
                        raw_wav_path=raw_p if preserve_raw else None,
                        target_path=target_mp3,
                    )
                break
            except subprocess.CalledProcessError as exc:
                stderr_txt = (exc.stderr or "").strip()
                is_locked, is_perm = _is_ffmpeg_lock_or_permission_failure(exc.returncode, stderr_txt)
                msg = (
                    f"FFmpeg subprocess failed (exit={exc.returncode}, signed={_signed_exit_code(exc.returncode)}) "
                    f"while processing {raw_p.name}: {stderr_txt or exc}"
                )
                local_errors.append(msg)
                if attempt <= max_local_retries:
                    time.sleep(0.2 * attempt)
                    continue
                if is_locked:
                    raise LockedOutputFileError(
                        msg,
                        returncode=exc.returncode,
                        raw_wav_path=raw_p if preserve_raw else None,
                        target_path=target_wav,
                    ) from exc
                raise LocalAudioProcessingError(
                    msg,
                    category="windows_permission_denied" if is_perm else "ffmpeg_subprocess_failure",
                    returncode=exc.returncode,
                    raw_wav_path=raw_p if preserve_raw else None,
                    target_path=target_wav,
                ) from exc
            except OSError as exc:
                is_locked, is_perm = _is_lock_or_permission_oserror(exc)
                msg = f"Local audio processing OS error while normalizing {raw_p.name}: {exc}"
                local_errors.append(msg)
                if attempt <= max_local_retries:
                    time.sleep(0.2 * attempt)
                    continue
                if is_locked:
                    raise LockedOutputFileError(
                        msg,
                        raw_wav_path=raw_p if preserve_raw else None,
                        target_path=target_wav,
                    ) from exc
                raise LocalAudioProcessingError(
                    msg,
                    category="windows_permission_denied" if is_perm else "local_audio_processing_failure",
                    raw_wav_path=raw_p if preserve_raw else None,
                    target_path=target_wav,
                ) from exc

        with wave.open(str(tmp_wav), "rb") as wf:
            dur = round(wf.getnframes() / float(wf.getframerate()), 3)
            frames = wf.readframes(wf.getnframes())

        samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(samples**2))) if len(samples) > 0 else 0.0
        if dur <= 0.15 or rms < 0.002:
            raise LocalAudioProcessingError(
                f"Generated Gemini audio appears silent or truncated (dur={dur}s, rms={rms:.5f}).",
                category="local_audio_processing_failure",
                raw_wav_path=raw_p if preserve_raw else None,
                target_path=target_wav,
            )

        final_wav, fb_w, notes_w = _safe_replace_with_local_retry(
            tmp_wav,
            target_wav,
            raw_wav_path=raw_p if preserve_raw else None,
            allow_versioned_fallback=allow_versioned_fallback,
            max_local_retries=max_local_retries,
        )
        final_mp3, fb_m, notes_m = _safe_replace_with_local_retry(
            tmp_mp3,
            target_mp3,
            raw_wav_path=raw_p if preserve_raw else None,
            allow_versioned_fallback=allow_versioned_fallback,
            max_local_retries=max_local_retries,
        )
        return {
            "duration_seconds": dur,
            "rms": round(rms, 5),
            "wav_path": final_wav,
            "mp3_path": final_mp3,
            "meta_path": target_meta,
            "raw_wav_path": raw_p if preserve_raw else None,
            "fallback_used": precheck_fallback or fb_w or fb_m,
            "locked_paths": triplet["locked_paths"],
            "local_attempts": local_attempts,
            "local_notes": local_errors + notes_w + notes_m,
        }
    finally:
        tmp_wav.unlink(missing_ok=True)
        tmp_mp3.unlink(missing_ok=True)
        if raw_was_ephemeral:
            raw_p.unlink(missing_ok=True)


def _transcode_to_story_formats(
    raw_wav_bytes: bytes,
    wav_48k_path: Path,
    mp3_path: Path,
    *,
    raw_save_path: Path | None = None,
    preserve_raw: bool = False,
    allow_versioned_fallback: bool = False,
    max_local_retries: int = 1,
) -> tuple[float, float]:
    """Convert raw Gemini WAV bytes -> normalized 48kHz mono WAV + 192k MP3 via unique temp outputs."""
    res = transcode_audio_safely(
        raw_wav_bytes,
        wav_48k_path,
        mp3_path,
        raw_save_path=raw_save_path,
        preserve_raw=preserve_raw,
        allow_versioned_fallback=allow_versioned_fallback,
        max_local_retries=max_local_retries,
    )
    return float(res["duration_seconds"]), float(res["rms"])


def compute_tts_cache_key(
    *,
    model: str,
    voice_name: str,
    language: str,
    emotion: str,
    intensity: float,
    style_direction: str,
    spoken_text: str,
) -> str:
    """Compute deterministic SHA-256 cache key for a Gemini TTS request."""
    payload = json.dumps(
        {
            "provider": "google_gemini_tts_v2",
            "model": model,
            "voice_name": voice_name.lower(),
            "language": language.lower(),
            "emotion": emotion.lower(),
            "intensity": round(float(intensity), 2),
            "style_direction": style_direction.strip(),
            "spoken_text": spoken_text.strip(),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def synthesize_gemini_tts(
    *,
    text: str,
    voice_name: str,
    character_id: str = "narrator",
    language: str = "en",
    emotion: str = "neutral",
    intensity: float = 0.7,
    style_direction: str | None = None,
    extra_direction: str | None = None,
    model: str = PRIMARY_GEMINI_TTS_MODEL,
    fallback_models: tuple[str, ...] = ALLOWED_GEMINI_TTS_MODELS,
    cache_dir: Path | None = None,
    output_mp3: Path | None = None,
    output_wav: Path | None = None,
    use_cache: bool = True,
    catalog_path: Path | None = None,
    max_retries: int = 3,
) -> dict[str, Any]:
    """Synthesize expressive child-friendly speech using ONLY Google Gemini TTS."""
    spoken_text = sanitize_spoken_text(text)
    if model not in ALLOWED_GEMINI_TTS_MODELS:
        raise ValueError(f"Unsupported non-Gemini TTS model '{model}'. Allowed: {ALLOWED_GEMINI_TTS_MODELS}")
    validated_voice = validate_prebuilt_voice(voice_name, catalog_path=catalog_path)

    style = (
        style_direction.strip()
        if style_direction and style_direction.strip()
        else build_speech_style_direction(
            character_id=character_id,
            language=language,
            emotion=emotion,
            intensity=intensity,
            extra_direction=extra_direction,
        )
    )

    c_dir = cache_dir or DEFAULT_CACHE_DIR
    c_dir.mkdir(parents=True, exist_ok=True)
    key = compute_tts_cache_key(
        model=model,
        voice_name=validated_voice,
        language=language,
        emotion=emotion,
        intensity=intensity,
        style_direction=style,
        spoken_text=spoken_text,
    )
    meta_p = c_dir / f"{key}.json"
    c_wav = c_dir / f"{key}.wav"
    c_mp3 = c_dir / f"{key}.mp3"
    wav_p = output_wav or c_wav
    mp3_p = output_mp3 or c_mp3

    if use_cache and meta_p.is_file() and c_wav.is_file() and c_mp3.is_file() and verify_mp3_with_ffmpeg(c_mp3):
        if wav_p != c_wav:
            wav_p.parent.mkdir(parents=True, exist_ok=True)
            wav_p.write_bytes(c_wav.read_bytes())
        if mp3_p != c_mp3:
            mp3_p.parent.mkdir(parents=True, exist_ok=True)
            mp3_p.write_bytes(c_mp3.read_bytes())
        cached = json.loads(meta_p.read_text(encoding="utf-8"))
        cached["cache_hit"] = True
        cached["wav_path"] = str(wav_p.relative_to(ROOT_DIR)).replace("\\", "/") if wav_p.is_relative_to(ROOT_DIR) else str(wav_p)
        cached["mp3_path"] = str(mp3_p.relative_to(ROOT_DIR)).replace("\\", "/") if mp3_p.is_relative_to(ROOT_DIR) else str(mp3_p)
        return cached

    models_to_try = [model] + [m for m in fallback_models if m != model and m in ALLOWED_GEMINI_TTS_MODELS]
    client = _create_client()
    errors: list[str] = []
    audio_bytes: bytes | None = None
    used_model: str | None = None

    cfg = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=validated_voice)
            )
        ),
    )

    for candidate_model in models_to_try:
        use_meta = candidate_model in SPEECH_METADATA_CAPABLE_MODELS
        part = (
            types.Part(text=spoken_text, speech_metadata=types.SpeechMetadata(style=style))
            if use_meta
            else types.Part(text=spoken_text)
        )
        for attempt in range(1, max_retries + 1):
            try:
                resp = client.models.generate_content(
                    model=candidate_model,
                    contents=[types.Content(parts=[part])],
                    config=cfg,
                )
                candidates = getattr(resp, "candidates", None) or []
                if not candidates or not candidates[0].content or not candidates[0].content.parts:
                    raise RuntimeError(f"Empty response candidates from {candidate_model}")
                inline = None
                for p in candidates[0].content.parts:
                    if getattr(p, "inline_data", None) and getattr(p.inline_data, "data", None):
                        inline = p.inline_data
                        break
                if inline is None:
                    raise RuntimeError(f"No inline audio part returned by {candidate_model}")
                audio_bytes = _inline_audio_to_wav_bytes(inline.data, getattr(inline, "mime_type", None))
                used_model = candidate_model
                break
            except Exception as exc:  # noqa: BLE001
                err_txt = str(exc)
                err_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                msg = f"{candidate_model} attempt {attempt}: {type(exc).__name__}: {err_txt[:220]}"
                errors.append(msg)
                if err_code in (401, 403, 404) or "PerDay" in err_txt or ("RetryInfo" in err_txt and "86" in err_txt):
                    break
                if attempt < max_retries:
                    time.sleep(min(8.0, 1.5 * (2 ** (attempt - 1))))
        if audio_bytes is not None:
            break

    if audio_bytes is None or used_model is None:
        raise GeminiTTSUnavailableError(
            "Google Gemini TTS synthesis failed across all allowed Gemini TTS models "
            "(Edge-TTS fallback is strictly disabled in Version 2). Errors: " + " | ".join(errors[-4:])
        )

    raw_cache_p = c_dir / f"{key}.raw.wav"
    save_raw_audio_with_provenance(
        audio_bytes,
        raw_cache_p,
        provenance={
            "provider": "google_gemini_tts",
            "model_used": used_model,
            "voice_name": validated_voice,
            "character_id": character_id,
            "language": language,
            "emotion": emotion,
            "spoken_text": spoken_text,
            "cache_key": key,
        },
        raw_meta_path=c_dir / f"{key}.raw.json",
    )
    transcoded = transcode_audio_safely(
        audio_bytes,
        c_wav,
        c_mp3,
        raw_save_path=raw_cache_p,
        preserve_raw=True,
        allow_versioned_fallback=True,
    )
    dur, rms = float(transcoded["duration_seconds"]), float(transcoded["rms"])
    c_wav_eff = transcoded["wav_path"]
    c_mp3_eff = transcoded["mp3_path"]
    if wav_p != c_wav_eff:
        _atomic_write_bytes(wav_p, c_wav_eff.read_bytes())
    if mp3_p != c_mp3_eff:
        _atomic_write_bytes(mp3_p, c_mp3_eff.read_bytes())

    result = {
        "provider": "google_gemini_tts",
        "model_used": used_model,
        "voice_name": validated_voice,
        "character_id": character_id,
        "language": language,
        "emotion": emotion,
        "intensity": round(float(intensity), 2),
        "style_direction": style,
        "spoken_text": spoken_text,
        "duration_seconds": dur,
        "rms": rms,
        "sample_rate": 48000,
        "channels": 1,
        "cache_key": key,
        "cache_hit": False,
        "sha256_mp3": hashlib.sha256(mp3_p.read_bytes()).hexdigest(),
        "wav_path": str(wav_p.relative_to(ROOT_DIR)).replace("\\", "/") if wav_p.is_relative_to(ROOT_DIR) else str(wav_p),
        "mp3_path": str(mp3_p.relative_to(ROOT_DIR)).replace("\\", "/") if mp3_p.is_relative_to(ROOT_DIR) else str(mp3_p),
    }
    meta_p.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result
