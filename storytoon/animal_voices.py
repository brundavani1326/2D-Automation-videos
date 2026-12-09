"""Panchatantra Phase 2A voice verification, 3x EN/TE audition generator, and HTML gallery."""

from __future__ import annotations

import asyncio
import json
import os
import socket
from pathlib import Path
from typing import Any

import edge_tts
from mutagen.mp3 import MP3

ROOT = Path(__file__).resolve().parent.parent
THEME_DIR = ROOT / "assets" / "themes" / "panchatantra"
METADATA_DIR = THEME_DIR / "metadata"
PREVIEWS_DIR = THEME_DIR / "previews"
VOICE_SAMPLES_DIR = THEME_DIR / "audio" / "voice_audition"
VOICE_CANDIDATES_PATH = METADATA_DIR / "voice_candidates.json"
VOICE_GALLERY_PATH = PREVIEWS_DIR / "voice_audition_gallery.html"
THEME_ID = "panchatantra_enchanted_forest_v1"

DIALOGUE_SCRIPTS: dict[str, dict[str, dict[str, str]]] = {
    "gajju_elephant": {
        "en": {
            "text": "Oh, how wonderful! Look at those glowing lotus buds beside the stream! I wonder—who planted them here today?",
            "emotions": "surprise, happiness, curiosity",
        },
        "te": {
            "text": "ఆహా, ఎంత బాగుందో! ఈ వాగు పక్కన మెరిసే తామర మొగ్గలు చూడండి! ఇంతకీ వీటిని ఇక్కడ ఎవరు నాటారబ్బా?",
            "emotions": "surprise, happiness, curiosity",
        },
    },
    "chikki_squirrel": {
        "en": {
            "text": "Yay! What a shiny golden acorn! Wait—why is it sparkling near the banyan roots? Come see this right now!",
            "emotions": "happiness, curiosity, surprise",
        },
        "te": {
            "text": "భలే భలే! ఎంత మెరిసే బంగారు విత్తనమో! ఆగు గజ్జూ—ఆ మర్రి వేళ్ళ దగ్గర ఎందుకు మెరుస్తోంది? త్వరగా వచ్చి చూడు!",
            "emotions": "happiness, curiosity, surprise",
        },
    },
    "narrator": {
        "en": {
            "text": "Step softly into the sunlit forest, little listeners! What cheerful surprise awaits Gajju and Chikki beneath the old banyan tree?",
            "emotions": "happiness, curiosity, surprise",
        },
        "te": {
            "text": "అందమైన ఎండలు నిండిన అడవిలోకి రండి చిన్నారులారా! ఆ మర్రి చెట్టు కింద గజ్జూ, చిక్కీల కోసం ఏ కొత్త ఆశ్చర్యం వేచి ఉందో చూద్దామా?",
            "emotions": "happiness, curiosity, surprise",
        },
    },
}

AUDITION_SPECS: list[dict[str, Any]] = [
    # --- GAJJU EN (3 variations) ---
    {
        "voice_profile_id": "gajju_en_v1",
        "variation_number": 1,
        "variation_label": "Variation 1 — Warm Calm Friend",
        "character_id": "gajju_elephant",
        "role": "character",
        "language": "en",
        "preferred_voices": ["en-IN-PrabhatNeural", "en-US-AndrewNeural"],
        "voice_id": "en-IN-PrabhatNeural",
        "speaking_rate": "-6%",
        "pitch": "-6Hz",
        "volume": "+0%",
        "pause_duration": 0.6,
        "voice_personality": "Gentle, friendly, slightly deep and reassuring young Indian elephant",
    },
    {
        "voice_profile_id": "gajju_en_v2",
        "variation_number": 2,
        "variation_label": "Variation 2 — Deep Storybook Companion",
        "character_id": "gajju_elephant",
        "role": "character",
        "language": "en",
        "preferred_voices": ["en-IN-PrabhatNeural", "en-US-GuyNeural"],
        "voice_id": "en-IN-PrabhatNeural",
        "speaking_rate": "-9%",
        "pitch": "-9Hz",
        "volume": "+0%",
        "pause_duration": 0.65,
        "voice_personality": "Unhurried, slightly fuller warm tone suitable for calm kindness",
    },
    {
        "voice_profile_id": "gajju_en_v3",
        "variation_number": 3,
        "variation_label": "Variation 3 — Expressive Kind Elephant",
        "character_id": "gajju_elephant",
        "role": "character",
        "language": "en",
        "preferred_voices": ["en-US-AndrewMultilingualNeural", "en-US-AndrewNeural", "en-IN-PrabhatNeural"],
        "voice_id": "en-US-AndrewNeural",
        "speaking_rate": "-5%",
        "pitch": "-5Hz",
        "volume": "+0%",
        "pause_duration": 0.55,
        "voice_personality": "Expressive natural phrasing with soft gentle warmth",
    },
    # --- GAJJU TE (3 variations) ---
    {
        "voice_profile_id": "gajju_te_v1",
        "variation_number": 1,
        "variation_label": "Variation 1 — Gentle Forest Companion",
        "character_id": "gajju_elephant",
        "role": "character",
        "language": "te",
        "preferred_voices": ["te-IN-MohanNeural"],
        "voice_id": "te-IN-MohanNeural",
        "speaking_rate": "-6%",
        "pitch": "-5Hz",
        "volume": "+0%",
        "pause_duration": 0.6,
        "voice_personality": "Gentle, clear, slightly deep Telugu companion tone",
    },
    {
        "voice_profile_id": "gajju_te_v2",
        "variation_number": 2,
        "variation_label": "Variation 2 — Warm Deep Brother",
        "character_id": "gajju_elephant",
        "role": "character",
        "language": "te",
        "preferred_voices": ["te-IN-MohanNeural"],
        "voice_id": "te-IN-MohanNeural",
        "speaking_rate": "-9%",
        "pitch": "-8Hz",
        "volume": "+0%",
        "pause_duration": 0.65,
        "voice_personality": "Softer unhurried deep Telugu voice without artificial distortion",
    },
    {
        "voice_profile_id": "gajju_te_v3",
        "variation_number": 3,
        "variation_label": "Variation 3 — Cheerful Kind Friend",
        "character_id": "gajju_elephant",
        "role": "character",
        "language": "te",
        "preferred_voices": ["te-IN-MohanNeural"],
        "voice_id": "te-IN-MohanNeural",
        "speaking_rate": "-3%",
        "pitch": "-3Hz",
        "volume": "+0%",
        "pause_duration": 0.55,
        "voice_personality": "Natural conversational Telugu warmth with mild depth",
    },
    # --- CHIKKI EN (3 variations) ---
    {
        "voice_profile_id": "chikki_en_v1",
        "variation_number": 1,
        "variation_label": "Variation 1 — Sunny Palm Squirrel",
        "character_id": "chikki_squirrel",
        "role": "character",
        "language": "en",
        "preferred_voices": ["en-IN-NeerjaNeural", "en-US-JennyNeural"],
        "voice_id": "en-IN-NeerjaNeural",
        "speaking_rate": "+5%",
        "pitch": "+6Hz",
        "volume": "+0%",
        "pause_duration": 0.4,
        "voice_personality": "Bright, cheerful, playful Indian-English squirrel cadence",
    },
    {
        "voice_profile_id": "chikki_en_v2",
        "variation_number": 2,
        "variation_label": "Variation 2 — Cute Youthful Critter",
        "character_id": "chikki_squirrel",
        "role": "character",
        "language": "en",
        "preferred_voices": ["en-US-AnaNeural", "en-IN-NeerjaNeural"],
        "voice_id": "en-US-AnaNeural",
        "speaking_rate": "+3%",
        "pitch": "+4Hz",
        "volume": "+0%",
        "pause_duration": 0.4,
        "voice_personality": "Naturally youthful, cute kid-voiced energy without chipmunk pitch",
    },
    {
        "voice_profile_id": "chikki_en_v3",
        "variation_number": 3,
        "variation_label": "Variation 3 — Curious Peppy Scout",
        "character_id": "chikki_squirrel",
        "role": "character",
        "language": "en",
        "preferred_voices": ["en-IN-NeerjaNeural", "en-US-AriaNeural"],
        "voice_id": "en-IN-NeerjaNeural",
        "speaking_rate": "+7%",
        "pitch": "+8Hz",
        "volume": "+0%",
        "pause_duration": 0.38,
        "voice_personality": "Nimble, inquisitive and playful rhythm for curious discoveries",
    },
    # --- CHIKKI TE (3 variations) ---
    {
        "voice_profile_id": "chikki_te_v1",
        "variation_number": 1,
        "variation_label": "Variation 1 — Cheerful Chikki",
        "character_id": "chikki_squirrel",
        "role": "character",
        "language": "te",
        "preferred_voices": ["te-IN-ShrutiNeural"],
        "voice_id": "te-IN-ShrutiNeural",
        "speaking_rate": "+5%",
        "pitch": "+6Hz",
        "volume": "+0%",
        "pause_duration": 0.4,
        "voice_personality": "Cheerful, cute and clear Telugu squirrel energy",
    },
    {
        "voice_profile_id": "chikki_te_v2",
        "variation_number": 2,
        "variation_label": "Variation 2 — Playful Energetic Buddy",
        "character_id": "chikki_squirrel",
        "role": "character",
        "language": "te",
        "preferred_voices": ["te-IN-ShrutiNeural"],
        "voice_id": "te-IN-ShrutiNeural",
        "speaking_rate": "+7%",
        "pitch": "+8Hz",
        "volume": "+0%",
        "pause_duration": 0.38,
        "voice_personality": "Energetic, excited Telugu delivery keeping natural consonants",
    },
    {
        "voice_profile_id": "chikki_te_v3",
        "variation_number": 3,
        "variation_label": "Variation 3 — Sweet Curious Friend",
        "character_id": "chikki_squirrel",
        "role": "character",
        "language": "te",
        "preferred_voices": ["te-IN-ShrutiNeural"],
        "voice_id": "te-IN-ShrutiNeural",
        "speaking_rate": "+3%",
        "pitch": "+4Hz",
        "volume": "+0%",
        "pause_duration": 0.45,
        "voice_personality": "Gentle upbeat Telugu clarity ideal for ages 4-12",
    },
    # --- NARRATOR EN (3 variations) ---
    {
        "voice_profile_id": "narrator_en_v1",
        "variation_number": 1,
        "variation_label": "Variation 1 — Warm Indian Storyteller",
        "character_id": None,
        "role": "narrator",
        "language": "en",
        "preferred_voices": ["en-IN-NeerjaNeural", "en-US-JennyNeural"],
        "voice_id": "en-IN-NeerjaNeural",
        "speaking_rate": "-4%",
        "pitch": "+0Hz",
        "volume": "+0%",
        "pause_duration": 0.65,
        "voice_personality": "Warm, soothing, rhythmic Indian-English children's storyteller",
    },
    {
        "voice_profile_id": "narrator_en_v2",
        "variation_number": 2,
        "variation_label": "Variation 2 — Expressive Folklore Host",
        "character_id": None,
        "role": "narrator",
        "language": "en",
        "preferred_voices": ["en-IN-NeerjaExpressiveNeural", "en-US-AvaMultilingualNeural", "en-US-JennyNeural", "en-IN-NeerjaNeural"],
        "voice_id": "en-IN-NeerjaExpressiveNeural",
        "speaking_rate": "-4%",
        "pitch": "+0Hz",
        "volume": "+0%",
        "pause_duration": 0.65,
        "voice_personality": "Expressive bedtime-story inflection with warm pacing",
    },
    {
        "voice_profile_id": "narrator_en_v3",
        "variation_number": 3,
        "variation_label": "Variation 3 — Gentle Elder Narrator",
        "character_id": None,
        "role": "narrator",
        "language": "en",
        "preferred_voices": ["en-IN-PrabhatNeural", "en-GB-RyanNeural"],
        "voice_id": "en-IN-PrabhatNeural",
        "speaking_rate": "-5%",
        "pitch": "+0Hz",
        "volume": "+0%",
        "pause_duration": 0.7,
        "voice_personality": "Poised, grandfatherly storybook voice for Indian fables",
    },
    # --- NARRATOR TE (3 variations) ---
    {
        "voice_profile_id": "narrator_te_v1",
        "variation_number": 1,
        "variation_label": "Variation 1 — Warm Grandmotherly Tales",
        "character_id": None,
        "role": "narrator",
        "language": "te",
        "preferred_voices": ["te-IN-ShrutiNeural"],
        "voice_id": "te-IN-ShrutiNeural",
        "speaking_rate": "-5%",
        "pitch": "+0Hz",
        "volume": "+0%",
        "pause_duration": 0.7,
        "voice_personality": "Warm, inviting classical Telugu Panchatantra narration",
    },
    {
        "voice_profile_id": "narrator_te_v2",
        "variation_number": 2,
        "variation_label": "Variation 2 — Grounded Forest Storyteller",
        "character_id": None,
        "role": "narrator",
        "language": "te",
        "preferred_voices": ["te-IN-ShrutiNeural"],
        "voice_id": "te-IN-ShrutiNeural",
        "speaking_rate": "-2%",
        "pitch": "-2Hz",
        "volume": "+0%",
        "pause_duration": 0.65,
        "voice_personality": "Calm, steady conversational Telugu narration",
    },
    {
        "voice_profile_id": "narrator_te_v3",
        "variation_number": 3,
        "variation_label": "Variation 3 — Warm Elder Storyteller",
        "character_id": None,
        "role": "narrator",
        "language": "te",
        "preferred_voices": ["te-IN-MohanNeural"],
        "voice_id": "te-IN-MohanNeural",
        "speaking_rate": "-5%",
        "pitch": "+0Hz",
        "volume": "+0%",
        "pause_duration": 0.7,
        "voice_personality": "Kind, clear male Telugu narrator option for evening fables",
    },
]

LEGACY_PRIMARY_MAP = {
    "gajju_en_v1": "gajju_en_in_candidate",
    "gajju_te_v1": "gajju_te_in_candidate",
    "chikki_en_v1": "chikki_en_in_candidate",
    "chikki_te_v1": "chikki_te_in_candidate",
    "narrator_en_v1": "narrator_en_in_candidate",
    "narrator_te_v1": "narrator_te_in_candidate",
}


def _configure_edge_tts_ca_bundle() -> str | None:
    """Load `SSL_CERT_FILE` cleanly into edge_tts's verifying SSL context when provided."""
    cert_file = os.environ.get("SSL_CERT_FILE", "").strip()
    if cert_file and Path(cert_file).is_file():
        import edge_tts.network as edge_net

        edge_net.SSL_CTX.load_verify_locations(cafile=cert_file)
        return cert_file
    return None


def diagnose_edge_tts_connectivity() -> dict[str, Any]:
    """Check DNS resolution, environment CA/proxy settings, and Edge-TTS catalog availability."""
    cert_file = _configure_edge_tts_ca_bundle()
    proxy_url = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    dns_ok = False
    dns_info = ""
    try:
        resolved = socket.getaddrinfo("speech.platform.bing.com", 443)
        dns_ok = len(resolved) > 0
        dns_info = f"Resolved {len(resolved)} address(es)"
    except Exception as exc:
        dns_info = f"{type(exc).__name__}: {exc}"

    async def _probe() -> tuple[list[dict[str, Any]], str | None]:
        try:
            voices = await asyncio.wait_for(edge_tts.list_voices(), timeout=8.0)
            return voices, None
        except Exception as exc_direct:
            if proxy_url:
                try:
                    voices = await asyncio.wait_for(edge_tts.list_voices(proxy=proxy_url), timeout=8.0)
                    return voices, None
                except Exception as exc_proxy:
                    return [], (
                        f"Direct failed ({type(exc_direct).__name__}: {exc_direct}); "
                        f"Proxy ({proxy_url}) failed ({type(exc_proxy).__name__}: {exc_proxy})"
                    )
            return [], f"{type(exc_direct).__name__}: {exc_direct}"

    voices, probe_err = asyncio.run(_probe())

    en_in_voices = sorted([v["ShortName"] for v in voices if v.get("Locale") == "en-IN"])
    en_us_sample = sorted(
        [v["ShortName"] for v in voices if v.get("Locale") == "en-US" and v["ShortName"] in {
            "en-US-AnaNeural", "en-US-AndrewNeural", "en-US-AndrewMultilingualNeural",
            "en-US-AriaNeural", "en-US-AvaMultilingualNeural", "en-US-GuyNeural", "en-US-JennyNeural"
        }]
    )
    te_in_voices = sorted([v["ShortName"] for v in voices if v.get("Locale") == "te-IN"])

    if voices:
        blocker_category = "none"
    elif not dns_ok and proxy_url:
        blocker_category = "sandbox_network_and_dns_restriction"
    elif not dns_ok:
        blocker_category = "dns_or_internet_unavailable"
    else:
        blocker_category = "edge_tts_endpoint_blocked"

    return {
        "dns_host": "speech.platform.bing.com:443",
        "dns_resolved": dns_ok,
        "dns_detail": dns_info,
        "https_proxy_present": bool(proxy_url),
        "ssl_cert_file_loaded": bool(cert_file),
        "ssl_verification_preserved": True,
        "edge_tts_reachable": len(voices) > 0,
        "total_voices_discovered": len(voices),
        "available_en_in_voices": en_in_voices,
        "available_en_us_selected": en_us_sample,
        "available_te_in_voices": te_in_voices,
        "blocker_category": blocker_category,
        "probe_error": probe_err,
        "_raw_voice_names": sorted([v["ShortName"] for v in voices]),
    }


async def _synthesize_one(
    text: str,
    voice_id: str,
    rate: str,
    pitch: str,
    volume: str,
    out_path: Path,
    retries: int = 3,
) -> tuple[bool, float | None, str | None]:
    _configure_edge_tts_ca_bundle()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp.mp3")
    last_err: str | None = None
    for attempt in range(1, retries + 1):
        try:
            comm = edge_tts.Communicate(
                text=text,
                voice=voice_id,
                rate=rate,
                pitch=pitch,
                volume=volume,
            )
            await asyncio.wait_for(comm.save(str(tmp)), timeout=15.0)
            if tmp.is_file() and tmp.stat().st_size >= 1024:
                dur = round(float(MP3(str(tmp)).info.length), 3)
                if dur > 0.2:
                    tmp.replace(out_path)
                    return True, dur, None
            last_err = "Synthesized MP3 was empty or too short"
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
        tmp.unlink(missing_ok=True)
        if attempt < retries:
            await asyncio.sleep(1.2 * attempt)
    return False, None, last_err


def prepare_voice_candidates(*, attempt_online_tts: bool = True) -> dict[str, Any]:
    """Diagnose connectivity, verify EN/TE voices, generate up to 18 auditions, and build gallery."""
    METADATA_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    VOICE_SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    diag = diagnose_edge_tts_connectivity() if attempt_online_tts else {
        "dns_host": "speech.platform.bing.com:443",
        "dns_resolved": False,
        "dns_detail": "Online check skipped",
        "https_proxy_present": bool(os.environ.get("HTTPS_PROXY")),
        "ssl_cert_file_loaded": bool(os.environ.get("SSL_CERT_FILE")),
        "ssl_verification_preserved": True,
        "edge_tts_reachable": False,
        "total_voices_discovered": 0,
        "available_en_in_voices": [],
        "available_en_us_selected": [],
        "available_te_in_voices": [],
        "blocker_category": "not_attempted",
        "probe_error": "Online synthesis skipped",
        "_raw_voice_names": [],
    }
    raw_names = set(diag.pop("_raw_voice_names", []))
    can_synth = attempt_online_tts and diag["edge_tts_reachable"]

    results: list[dict[str, Any]] = []
    synthesized_count = 0
    errors: list[str] = []

    async def _run_synthesis() -> None:
        nonlocal synthesized_count
        for spec in AUDITION_SPECS:
            char_key = spec["character_id"] or "narrator"
            script = DIALOGUE_SCRIPTS[char_key][spec["language"]]
            chosen_voice = spec["voice_id"]
            if raw_names:
                chosen_voice = next(
                    (v for v in spec["preferred_voices"] if v in raw_names),
                    spec["voice_id"],
                )

            rel_audio = f"assets/themes/panchatantra/audio/voice_audition/{spec['voice_profile_id']}.mp3"
            abs_audio = ROOT / rel_audio
            entry = {
                "voice_profile_id": spec["voice_profile_id"],
                "legacy_profile_id": LEGACY_PRIMARY_MAP.get(spec["voice_profile_id"]),
                "theme_id": THEME_ID,
                "character_id": spec["character_id"],
                "character_label": char_key,
                "role": spec["role"],
                "language": spec["language"],
                "variation_number": spec["variation_number"],
                "variation_label": spec["variation_label"],
                "voice_id": chosen_voice,
                "voice_verified_available": chosen_voice in raw_names,
                "voice_personality": spec["voice_personality"],
                "speaking_rate": spec["speaking_rate"],
                "pitch": spec["pitch"],
                "volume": spec["volume"],
                "pause_duration": spec["pause_duration"],
                "supported_emotions": ["neutral", "happy", "sad", "angry", "surprised", "scared", "curious", "excited"],
                "voice_approval_status": "pending_review",
                "sample_text": script["text"],
                "emotions_demonstrated": script["emotions"],
                "preview_audio_path": None,
                "audio_duration_seconds": None,
                "file_size_bytes": None,
                "sample_status": "unavailable_offline",
                "synthesis_error": None,
            }

            if can_synth and chosen_voice in raw_names:
                ok, dur, err = await _synthesize_one(
                    text=script["text"],
                    voice_id=chosen_voice,
                    rate=spec["speaking_rate"],
                    pitch=spec["pitch"],
                    volume=spec["volume"],
                    out_path=abs_audio,
                )
                if ok and abs_audio.is_file():
                    entry["preview_audio_path"] = rel_audio
                    entry["audio_duration_seconds"] = dur
                    entry["file_size_bytes"] = abs_audio.stat().st_size
                    entry["sample_status"] = "synthesized"
                    synthesized_count += 1
                else:
                    entry["sample_status"] = "synthesis_failed"
                    entry["synthesis_error"] = err
                    if err:
                        errors.append(f"{spec['voice_profile_id']}: {err}")
            else:
                if not attempt_online_tts and abs_audio.is_file() and abs_audio.stat().st_size >= 1024:
                    entry["preview_audio_path"] = rel_audio
                    entry["audio_duration_seconds"] = round(float(MP3(str(abs_audio)).info.length), 3)
                    entry["file_size_bytes"] = abs_audio.stat().st_size
                    entry["sample_status"] = "synthesized"
                    synthesized_count += 1
                else:
                    abs_audio.unlink(missing_ok=True)
                    entry["synthesis_error"] = diag.get("probe_error")

            results.append(entry)

    asyncio.run(_run_synthesis())

    local_command = (
        "Set-Location 'C:\\Users\\SAI TEJA\\OneDrive\\Documents\\Desktop\\2d-cartoon-website'; "
        ".\\.venv\\Scripts\\python.exe -m storytoon.animal_voices --generate-audition"
    )

    payload = {
        "theme_id": THEME_ID,
        "approval_required": True,
        "voice_approval_status": "pending_review",
        "edge_tts_online_reachable": diag["edge_tts_reachable"],
        "synthesized_sample_count": synthesized_count,
        "total_candidates": len(results),
        "connectivity_diagnostic": diag,
        "recommended_local_powershell_command": local_command,
        "candidates": results,
        "notes": (
            f"Successfully verified Edge-TTS voices and generated {synthesized_count}/{len(results)} audition MP3 files (pending human review)."
            if synthesized_count == len(results)
            else (
                "Edge-TTS remote synthesis could not reach speech.platform.bing.com from the current sandboxed environment "
                f"({diag['blocker_category']}). SSL verification remains strictly enabled; run the recommended PowerShell command "
                "in an authorized local terminal to synthesize all 18 EN/TE audition MP3 clips without generating fake audio."
            )
        ),
        "sample_errors": errors[:6],
    }

    VOICE_CANDIDATES_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    build_voice_audition_gallery(payload)
    return payload


def build_voice_audition_gallery(payload: dict[str, Any] | None = None) -> Path:
    """Build assets/themes/panchatantra/previews/voice_audition_gallery.html."""
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    if payload is None:
        payload = json.loads(VOICE_CANDIDATES_PATH.read_text(encoding="utf-8"))

    cards_data = []
    for item in payload.get("candidates", []):
        copy_item = dict(item)
        ap = item.get("preview_audio_path")
        copy_item["audio_rel"] = (
            os.path.relpath(ROOT / ap, PREVIEWS_DIR).replace(os.sep, "/") if ap else None
        )
        cards_data.append(copy_item)

    diag = payload.get("connectivity_diagnostic", {})
    online = bool(payload.get("edge_tts_online_reachable"))
    synth_count = int(payload.get("synthesized_sample_count", 0))
    total_count = int(payload.get("total_candidates", 0))
    ps_cmd = payload.get("recommended_local_powershell_command", "")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Panchatantra Phase 2A — Voice Audition Gallery</title>
  <style>
    :root {{
      --bg: #0f172a; --card: #1e293b; --border: #334155; --text: #f8fafc; --muted: #94a3b8;
      --accent: #38bdf8; --ok: #4ade80; --warn: #fbbf24;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: system-ui, -apple-system, Segoe UI, sans-serif; background: var(--bg); color: var(--text); padding: 24px; }}
    .wrap {{ max-width: 1180px; margin: 0 auto; }}
    h1 {{ margin: 0 0 6px; font-size: 23px; }}
    .sub {{ color: var(--muted); font-size: 13px; margin-bottom: 16px; }}
    .pill {{ display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 700; margin-right: 8px; }}
    .pill-warn {{ background: rgba(251,191,36,0.16); color: var(--warn); border: 1px solid rgba(251,191,36,0.35); }}
    .pill-ok {{ background: rgba(74,222,128,0.16); color: var(--ok); border: 1px solid rgba(74,222,128,0.35); }}
    .controls {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 16px; margin-bottom: 18px; }}
    @media (max-width: 780px) {{ .controls {{ grid-template-columns: 1fr; }} }}
    label {{ display: block; font-size: 12px; color: var(--muted); margin-bottom: 5px; }}
    select {{ width: 100%; padding: 9px 10px; border-radius: 8px; border: 1px solid var(--border); background: #0b1220; color: var(--text); font-size: 13px; }}
    .status-box {{ background: #172033; border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; margin-bottom: 18px; font-size: 13px; line-height: 1.5; }}
    code {{ background: #0b1220; padding: 3px 6px; border-radius: 6px; color: #7dd3fc; font-size: 12px; word-break: break-all; }}
    .grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }}
    @media (max-width: 960px) {{ .grid {{ grid-template-columns: 1fr; }} }}
    .vcard {{ background: var(--card); border: 2px solid var(--border); border-radius: 14px; padding: 16px; display: flex; flex-direction: column; gap: 10px; }}
    .vcard.selected {{ border-color: var(--accent); box-shadow: 0 0 0 1px rgba(56,189,248,0.35); }}
    .vtitle {{ font-size: 15px; font-weight: 700; color: var(--accent); }}
    .meta-row {{ font-size: 12px; color: #cbd5e1; display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px; background: #0f172a; padding: 10px; border-radius: 8px; }}
    .dialogue {{ font-size: 13px; background: #0b1220; border-left: 3px solid var(--accent); padding: 10px 12px; border-radius: 6px; line-height: 1.45; }}
    audio {{ width: 100%; height: 36px; }}
    .note {{ font-size: 12px; color: var(--muted); }}
    .offline-tag {{ padding: 8px 10px; border-radius: 8px; background: rgba(251,191,36,0.12); color: var(--warn); font-size: 12px; }}
    .audio-status {{ font-size: 12px; padding: 6px 8px; border-radius: 6px; background: #0f172a; color: var(--muted); }}
    .audio-status.ready {{ color: var(--ok); }}
    .audio-status.err {{ color: #fca5a5; background: rgba(239,68,68,0.16); border: 1px solid rgba(239,68,68,0.35); }}
  </style>
</head>
<body>
<div class="wrap">
  <h1>Panchatantra Phase 2A — EN &amp; TE Voice Audition Gallery</h1>
  <div class="sub">
    <span class="pill pill-warn">VOICE APPROVAL: PENDING HUMAN LISTENING</span>
    <span class="pill {'pill-ok' if online else 'pill-warn'}">
      EDGE-TTS SAMPLES: {synth_count} / {total_count} GENERATED
    </span>
    Audition 3 natural variations per language for Gajju, Chikki, and Narrator before approving voices in Phase 2B.
  </div>

  <div class="status-box">
    <strong>Connectivity &amp; Security Check:</strong> {payload.get("notes", "")}<br/>
    <span class="note">SSL Verification Preserved: <code>{diag.get("ssl_verification_preserved", True)}</code> | DNS Host: <code>{diag.get("dns_host", "speech.platform.bing.com:443")}</code> | Blocker: <code>{diag.get("blocker_category", "unknown")}</code></span>
    {"" if synth_count == total_count else f'<div style="margin-top:8px;"><strong>Run locally in authorized PowerShell:</strong><br/><code>{ps_cmd}</code></div>'}
  </div>

  <div class="controls">
    <div>
      <label for="charSel">1. Character / Role</label>
      <select id="charSel">
        <option value="gajju_elephant">Gajju the Young Indian Elephant</option>
        <option value="chikki_squirrel">Chikki the Palm Squirrel</option>
        <option value="narrator">Panchatantra Storyteller Narrator</option>
      </select>
    </div>
    <div>
      <label for="langSel">2. Language</label>
      <select id="langSel">
        <option value="en">English (en-IN / natural neutral)</option>
        <option value="te">Telugu (te-IN)</option>
      </select>
    </div>
    <div>
      <label for="varSel">3. Highlight Voice Variation</label>
      <select id="varSel">
        <option value="1">Variation 1</option>
        <option value="2">Variation 2</option>
        <option value="3">Variation 3</option>
      </select>
    </div>
  </div>

  <div class="grid" id="cardsGrid"></div>
</div>

<script>
const CANDIDATES = {json.dumps(cards_data, ensure_ascii=False)};
const charSel = document.getElementById("charSel");
const langSel = document.getElementById("langSel");
const varSel = document.getElementById("varSel");
const grid = document.getElementById("cardsGrid");

function renderCards() {{
  const cKey = charSel.value;
  const lang = langSel.value;
  const selVar = parseInt(varSel.value, 10);
  const subset = CANDIDATES.filter(v => v.character_label === cKey && v.language === lang);

  grid.innerHTML = "";
  subset.forEach(v => {{
    const card = document.createElement("div");
    card.className = "vcard" + (v.variation_number === selVar ? " selected" : "");
    const durText = v.audio_duration_seconds ? (v.audio_duration_seconds + " s") : "Not synthesized yet";
    const audioBlock = v.audio_rel
      ? `<audio controls preload="metadata" data-profile="${{v.voice_profile_id}}">
           <source src="${{v.audio_rel}}" type="audio/mpeg" />
           Your browser does not support MP3 audio playback.
         </audio>
         <div class="audio-status" data-status-for="${{v.voice_profile_id}}">Loading audio metadata...</div>`
      : `<div class="offline-tag">Audio sample pending local Edge-TTS synthesis (no fake placeholder audio generated).</div>`;
    card.innerHTML = `
      <div class="vtitle">${{v.variation_label}}</div>
      <div class="note">${{v.voice_personality}}</div>
      <div class="meta-row">
        <div><strong>Profile ID:</strong><br/><code>${{v.voice_profile_id}}</code></div>
        <div><strong>Voice ID:</strong><br/><code>${{v.voice_id}}</code></div>
        <div><strong>Speed:</strong> ${{v.speaking_rate}}</div>
        <div><strong>Pitch:</strong> ${{v.pitch}}</div>
        <div><strong>Duration:</strong> ${{durText}}</div>
        <div><strong>Status:</strong> ${{v.voice_approval_status}}</div>
      </div>
      <div class="dialogue">
        <div class="note" style="margin-bottom:4px;">Emotions: ${{v.emotions_demonstrated}}</div>
        ${{v.sample_text}}
      </div>
      ${{audioBlock}}
    `;
    grid.appendChild(card);
    const audioEl = card.querySelector("audio");
    const sourceEl = card.querySelector("source");
    const statusEl = card.querySelector(".audio-status");
    if (audioEl && statusEl) {{
      const showErr = (msg) => {{
        statusEl.className = "audio-status err";
        statusEl.textContent = msg;
      }};
      audioEl.addEventListener("loadedmetadata", () => {{
        if (!Number.isNaN(audioEl.duration) && audioEl.duration > 0) {{
          statusEl.className = "audio-status ready";
          statusEl.textContent = `Ready (${{audioEl.duration.toFixed(2)}} s)`;
        }}
      }});
      audioEl.addEventListener("play", () => {{
        statusEl.className = "audio-status ready";
        statusEl.textContent = `Playing (${{audioEl.duration ? audioEl.duration.toFixed(2) + ' s' : '...'}})`;
      }});
      audioEl.addEventListener("pause", () => {{
        if (audioEl.duration > 0 && !audioEl.ended) {{
          statusEl.className = "audio-status ready";
          statusEl.textContent = `Paused at ${{audioEl.currentTime.toFixed(2)}} s / ${{audioEl.duration.toFixed(2)}} s`;
        }}
      }});
      audioEl.addEventListener("error", () => {{
        const code = audioEl.error ? audioEl.error.code : "unknown";
        showErr(`Audio playback error (code ${{code}}): failed to load ${{v.audio_rel}}`);
      }});
      if (sourceEl) {{
        sourceEl.addEventListener("error", () => {{
          showErr(`Audio source not found or unreadable: ${{v.audio_rel}}`);
        }});
      }}
      if (audioEl.readyState >= 1 && audioEl.duration > 0) {{
        statusEl.className = "audio-status ready";
        statusEl.textContent = `Ready (${{audioEl.duration.toFixed(2)}} s)`;
      }}
    }}
  }});
}}

charSel.addEventListener("change", renderCards);
langSel.addEventListener("change", renderCards);
varSel.addEventListener("change", renderCards);
renderCards();
</script>
</body>
</html>"""
    VOICE_GALLERY_PATH.write_text(html, encoding="utf-8")
    return VOICE_GALLERY_PATH


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Panchatantra Phase 2A voice verification & audition generator.")
    parser.add_argument("--generate-audition", action="store_true", help="Diagnose Edge-TTS, verify voices, and synthesize 18 EN/TE audition MP3s.")
    parser.add_argument("--rebuild-gallery", action="store_true", help="Regenerate voice_audition_gallery.html from existing voice_candidates.json without touching MP3s.")
    args = parser.parse_args()
    if args.rebuild_gallery:
        gallery_path = build_voice_audition_gallery()
        print(json.dumps({"voice_audition_gallery": gallery_path.relative_to(ROOT).as_posix()}, indent=2))
    else:
        out = prepare_voice_candidates(attempt_online_tts=True)
        if out.get("synthesized_sample_count", 0) > 0:
            from storytoon.panchatantra_db_phase2a import register_phase2a_database_assets

            register_phase2a_database_assets()
        print(json.dumps(out, indent=2, ensure_ascii=False))
