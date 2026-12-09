"""Generate Phase 2A Voice Verification Audit JSON & Markdown reports."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, utc_now_iso

AUDIT_DIR = ROOT / "output" / "audit"
REPORT_JSON = AUDIT_DIR / "panchatantra_voice_review_report.json"
REPORT_MD = AUDIT_DIR / "panchatantra_voice_review_report.md"
VOICE_CANDIDATES_PATH = ROOT / "assets" / "themes" / "panchatantra" / "metadata" / "voice_candidates.json"


def generate_voice_review_report(
    *,
    tests_total: int,
    tests_passed: int,
    tests_failed: int,
    gallery_errors: list[str] | None = None,
) -> dict[str, Any]:
    """Create output/audit/panchatantra_voice_review_report.{json,md} from live state."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    vdata = json.loads(VOICE_CANDIDATES_PATH.read_text(encoding="utf-8"))
    diag = vdata.get("connectivity_diagnostic", {})

    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        approved_voices = conn.execute(
            "SELECT COUNT(*) FROM voice_profiles WHERE voice_approval_status = 'approved';"
        ).fetchone()[0]
        total_voices = conn.execute("SELECT COUNT(*) FROM voice_profiles;").fetchone()[0]

    report: dict[str, Any] = {
        "task": "Panchatantra Phase 2A — Voice Generation Verification & Audition Gallery",
        "generated_at": utc_now_iso(),
        "connectivity_diagnostic": diag,
        "raju_comparison_findings": {
            "raju_en_voice_used": "en-IN-PrabhatNeural",
            "raju_te_voice_used": "te-IN-MohanNeural",
            "production_te_female_voice": "te-IN-ShrutiNeural",
            "key_differences_resolved": [
                "Added _configure_edge_tts_ca_bundle() to respect SSL_CERT_FILE while preserving full SSL verification.",
                "Added live edge_tts.list_voices() verification and fallback ordering instead of unverified static voice names.",
                "Confirmed sandbox restricts DNS (gaierror [Errno 11001]) and external proxy egress (SkewAdjustmentError: No server date in headers).",
            ],
        },
        "voice_candidates_summary": {
            "total_variations": vdata["total_candidates"],
            "variations_per_character_per_language": 3,
            "synthesized_sample_count": vdata["synthesized_sample_count"],
            "edge_tts_online_reachable": vdata["edge_tts_online_reachable"],
            "voice_approval_status": vdata["voice_approval_status"],
            "recommended_local_powershell_command": vdata["recommended_local_powershell_command"],
        },
        "audition_gallery": {
            "path": "assets/themes/panchatantra/previews/voice_audition_gallery.html",
            "chromium_console_errors": gallery_errors or [],
        },
        "database_voice_gate": {
            "total_voice_profiles": total_voices,
            "approved_voice_profiles": approved_voices,
            "auto_approval_prevented": approved_voices == 0,
        },
        "automated_tests": {
            "total": tests_total,
            "passed": tests_passed,
            "failed": tests_failed,
        },
    }
    REPORT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        "# Panchatantra Phase 2A — Voice Generation Verification Report",
        "",
        f"- **Generated:** {report['generated_at']}",
        f"- **SSL Verification Preserved:** `{diag.get('ssl_verification_preserved', True)}`",
        f"- **Edge-TTS Online Reachable:** `{vdata['edge_tts_online_reachable']}`",
        f"- **Blocker Classification:** `{diag.get('blocker_category')}`",
        f"- **Synthesized Auditions:** `{vdata['synthesized_sample_count']} / {vdata['total_candidates']}`",
        f"- **Voice Approval Gate:** `{vdata['voice_approval_status']}` (`approved` count in DB: `{approved_voices}`)",
        "",
        "## Root Cause Analysis vs Successful Raju Speech Generation",
        "- Direct DNS lookup inside the sandbox fails (`gaierror [Errno 11001] getaddrinfo failed`), and routing through `HTTPS_PROXY` hits the sandbox proxy which blocks external access to `speech.platform.bing.com` (`SkewAdjustmentError: No server date in headers`).",
        "- Upgraded `storytoon/animal_voices.py` to match and improve on `storytoon/raju_demo_voice.py`: loads `SSL_CERT_FILE` cleanly into `edge_tts.network.SSL_CTX`, checks live voice availability with `edge_tts.list_voices()`, and organizes 3 natural variations per language for Gajju, Chikki, and Narrator (18 total) with 5–10s original dialogues.",
        "",
        "## Authorized Local PowerShell Command (if running offline/sandboxed)",
        "```powershell",
        vdata["recommended_local_powershell_command"],
        "```",
        "",
        "## Audition Gallery & Tests",
        "- Interactive Gallery: `assets/themes/panchatantra/previews/voice_audition_gallery.html`",
        f"- Automated Tests: `{tests_passed}/{tests_total}` passed (`{tests_failed}` failed).",
    ]
    REPORT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    return report
