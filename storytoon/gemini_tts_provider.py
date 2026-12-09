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
import re
import subprocess
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google import genai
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
        "narrator": ["sulafat", "gacrux", "despina"],
    },
    "te": {
        "gajju_elephant": ["achird", "puck", "enceladus"],
        "chikki_squirrel": ["leda", "zephyr", "aoede"],
        "narrator": ["sulafat", "gacrux", "despina"],
    },
}

DEFAULT_V2_VOICE_MAP: dict[str, dict[str, str]] = {
    "en": {
        "gajju_elephant": "achird",
        "chikki_squirrel": "leda",
        "narrator": "sulafat",
    },
    "te": {
        "gajju_elephant": "achird",
        "chikki_squirrel": "leda",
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
}

CHARACTER_STYLE_PREFIX: dict[str, dict[str, str]] = {
    "en": {
        "gajju_elephant": "Warm, gentle, lovable big-hearted young elephant speaking in natural Indian English for children",
        "chikki_squirrel": "Playful, bright, nimble little squirrel speaking with crisp lively energy in natural Indian English for children",
        "narrator": "Warm, expressive, clear traditional Indian children's storybook narrator",
    },
    "te": {
        "gajju_elephant": "Warm, gentle, lovable young elephant speaking natural expressive colloquial Telugu for children",
        "chikki_squirrel": "Playful, lively, cheerful little squirrel speaking natural expressive colloquial Telugu for children",
        "narrator": "Warm, soothing, rhythmic traditional Telugu children's storybook narrator",
    },
}


class GeminiTTSUnavailableError(RuntimeError):
    """Raised when Google Gemini TTS cannot complete without falling back to non-Gemini TTS."""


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


def _transcode_to_story_formats(
    raw_wav_bytes: bytes,
    wav_48k_path: Path,
    mp3_path: Path,
) -> tuple[float, float]:
    """Convert raw Gemini WAV bytes -> normalized 48kHz mono WAV + 192k MP3."""
    import numpy as np

    wav_48k_path.parent.mkdir(parents=True, exist_ok=True)
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_raw = wav_48k_path.with_suffix(".raw.wav")
    tmp_raw.write_bytes(raw_wav_bytes)
    ffmpeg = get_ffmpeg()
    try:
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-v",
                "error",
                "-i",
                str(tmp_raw),
                "-af",
                "highpass=f=70,acompressor=threshold=-20dB:ratio=2.2:attack=10:release=120,alimiter=limit=0.92",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(wav_48k_path),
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
                str(wav_48k_path),
                "-c:a",
                "libmp3lame",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-ac",
                "1",
                str(mp3_path),
            ],
            check=True,
        )
    finally:
        tmp_raw.unlink(missing_ok=True)

    if not verify_mp3_with_ffmpeg(mp3_path):
        raise RuntimeError(f"FFmpeg verification failed for generated MP3: {mp3_path}")

    with wave.open(str(wav_48k_path), "rb") as wf:
        dur = round(wf.getnframes() / float(wf.getframerate()), 3)
        frames = wf.readframes(wf.getnframes())

    samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(samples**2))) if len(samples) > 0 else 0.0
    if dur <= 0.15 or rms < 0.002:
        raise ValueError(f"Generated Gemini audio appears silent or truncated (dur={dur}s, rms={rms:.5f}).")
    return dur, round(rms, 5)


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
                msg = f"{candidate_model} attempt {attempt}: {type(exc).__name__}: {err_txt[:220]}"
                errors.append(msg)
                if "PerDay" in err_txt or "RetryInfo" in err_txt and "86" in err_txt:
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

    dur, rms = _transcode_to_story_formats(audio_bytes, c_wav, c_mp3)
    if wav_p != c_wav:
        wav_p.parent.mkdir(parents=True, exist_ok=True)
        wav_p.write_bytes(c_wav.read_bytes())
    if mp3_p != c_mp3:
        mp3_p.parent.mkdir(parents=True, exist_ok=True)
        mp3_p.write_bytes(c_mp3.read_bytes())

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
