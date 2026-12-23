"""Human Asset & Script Approval Workflow, Version/Checksum Invalidation & Ledger (Phase 9A)."""

from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import posixpath
import signal
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, compute_sha256, get_connection, utc_now_iso
from storytoon.automation.asset_registry import ACTION_CAPABILITY_REGISTRY_PATH

DEFAULT_APPROVAL_LEDGER_PATH = ROOT / "database" / "human_approval_ledger.json"

VALID_ASSET_REVIEW_STATUSES: tuple[str, ...] = (
    "approved",
    "rejected",
    "revision_required",
    "pending_review",
)
VALID_SCRIPT_STAGE_STATUSES: tuple[str, ...] = (
    "new_idea",
    "draft",
    "pending_review",
    "revision_requested",
    "approved",
    "rejected",
)

_CHAR_ASSET_STATUS_SQL = {
    "approved": "approved",
    "rejected": "rejected",
    "revision_required": "draft",
    "pending_review": "pending_review",
}
_VOICE_STATUS_SQL = {
    "approved": "approved",
    "rejected": "rejected",
    "revision_required": "pending_review",
    "pending_review": "pending_review",
}
_STORY_STATUS_SQL = {
    "new_idea": "concept_draft",
    "draft": "script_draft",
    "pending_review": "pending_review",
    "revision_requested": "script_draft",
    "approved": "approved",
    "rejected": "rejected",
}


class ApprovalWorkflowError(ValueError):
    """Raised when explicit interaction, reviewer identity, checksum, or status rules fail."""


def load_approval_ledger(ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH) -> dict[str, Any]:
    """Load persisted human review ledger without auto-approving any record."""
    if ledger_path.is_file():
        return json.loads(ledger_path.read_text(encoding="utf-8"))
    return {
        "schema_version": "1.0",
        "updated_at": utc_now_iso(),
        "assets": {},
        "scripts": {},
    }


def save_approval_ledger(ledger: dict[str, Any], ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH) -> None:
    ledger["updated_at"] = utc_now_iso()
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False), encoding="utf-8")


def _asset_key(asset_type: str, asset_id: str) -> str:
    return f"{asset_type}::{asset_id}"


def _canonical_sha256(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def build_asset_approval_inventory(
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Inventory all characters, expressions, animations, backgrounds & Gemini voices with checksums & review state."""
    ledger = load_approval_ledger(ledger_path)
    recorded_assets = ledger.get("assets", {})
    cap_reg = (
        json.loads(ACTION_CAPABILITY_REGISTRY_PATH.read_text(encoding="utf-8"))
        if ACTION_CAPABILITY_REGISTRY_PATH.is_file()
        else {"capabilities": []}
    )

    items: list[dict[str, Any]] = []
    with get_connection(db_path) as conn:
        # 1. Characters
        for r in conn.execute("SELECT * FROM characters ORDER BY character_id;").fetchall():
            cid = r["character_id"]
            ap = r["asset_path"]
            fp = base_root / ap if ap else None
            exists = bool(fp and fp.is_file())
            sha = compute_sha256(fp) if exists else ""
            rec = recorded_assets.get(_asset_key("character", cid))
            items.append({
                "asset_type": "character",
                "asset_id": cid,
                "display_name": r["display_name"],
                "version": int(r["version"]),
                "asset_path": ap,
                "file_exists": exists,
                "current_checksum": sha,
                "db_status": r["approval_status"],
                "ledger_record": rec,
            })

        # 2. Character Expressions
        for r in conn.execute("SELECT * FROM character_expressions ORDER BY character_id, emotion_name;").fetchall():
            eid = r["expression_id"]
            ap = r["asset_path"]
            fp = base_root / ap if ap else None
            exists = bool(fp and fp.is_file())
            sha = compute_sha256(fp) if exists else ""
            rec = recorded_assets.get(_asset_key("character_expression", eid))
            items.append({
                "asset_type": "character_expression",
                "asset_id": eid,
                "character_id": r["character_id"],
                "display_name": f"{r['character_id']}:{r['emotion_name']}",
                "version": int(r["version"]),
                "asset_path": ap,
                "file_exists": exists,
                "current_checksum": sha,
                "db_status": r["approval_status"],
                "ledger_record": rec,
            })

        # 3. Character Animations (DB rows + Phase 3 generic capabilities)
        seen_anim_ids: set[str] = set()
        for r in conn.execute("SELECT * FROM character_animations ORDER BY character_id, animation_name;").fetchall():
            aid = r["animation_id"]
            seen_anim_ids.add(aid)
            cfg = json.loads(r["config_json"] or "{}")
            sha = _canonical_sha256({"character_id": r["character_id"], "animation": r["animation_name"], "config": cfg, "version": r["version"]})
            rec = recorded_assets.get(_asset_key("character_animation", aid))
            atype = (
                "walking_animation"
                if "walk" in r["animation_name"]
                else ("conversation_animation" if r["animation_name"] in ("talking", "listening") else "character_animation")
            )
            items.append({
                "asset_type": atype,
                "asset_id": aid,
                "character_id": r["character_id"],
                "display_name": f"{r['character_id']}:{r['animation_name']}",
                "version": int(r["version"]),
                "asset_path": cfg.get("handler", ""),
                "file_exists": True,
                "current_checksum": sha,
                "db_status": r["approval_status"],
                "ledger_record": rec,
            })
        for c_entry in cap_reg.get("capabilities", []):
            cid = c_entry["character_id"]
            act = c_entry["action"]
            aid = f"{cid}_{act}"
            if aid in seen_anim_ids or c_entry.get("implementation_status") != "implemented":
                continue
            sha = _canonical_sha256(c_entry)
            atype = "walking_animation" if "walk" in act else ("conversation_animation" if act in ("talking", "listening") else "character_animation")
            rec = recorded_assets.get(_asset_key(atype, aid)) or recorded_assets.get(_asset_key("character_animation", aid))
            items.append({
                "asset_type": atype,
                "asset_id": aid,
                "character_id": cid,
                "display_name": f"{cid}:{act}",
                "version": 1,
                "asset_path": c_entry.get("animation_handler", ""),
                "file_exists": True,
                "current_checksum": sha,
                "db_status": c_entry.get("review_status", "pending_review"),
                "ledger_record": rec,
            })

        # 4. Backgrounds
        for r in conn.execute("SELECT * FROM backgrounds ORDER BY background_id;").fetchall():
            bid = r["background_id"]
            ap = r["asset_path"]
            fp = base_root / ap if ap else None
            exists = bool(fp and fp.is_file())
            sha = compute_sha256(fp) if exists else ""
            rec = recorded_assets.get(_asset_key("background", bid))
            items.append({
                "asset_type": "background",
                "asset_id": bid,
                "display_name": r["display_name"] or bid,
                "version": int(r["version"]),
                "asset_path": ap,
                "file_exists": exists,
                "current_checksum": sha,
                "db_status": r["approval_status"],
                "ledger_record": rec,
            })

        # 5. Active Google Gemini Voice Profiles
        for r in conn.execute(
            "SELECT * FROM voice_profiles WHERE voice_provider='google_gemini_tts' AND is_active=1 ORDER BY voice_profile_id;"
        ).fetchall():
            vid = r["voice_profile_id"]
            sha = _canonical_sha256({
                "voice_profile_id": vid,
                "voice_id": r["voice_id"],
                "language": r["language"],
                "provider": r["voice_provider"],
                "version": r["version"],
            })
            rec = recorded_assets.get(_asset_key("voice_profile", vid))
            items.append({
                "asset_type": "voice_profile",
                "asset_id": vid,
                "character_id": r["character_id"] or "narrator",
                "language": r["language"],
                "voice_id": r["voice_id"],
                "display_name": f"{r['voice_id']} ({r['character_id'] or 'narrator'}, {r['language']})",
                "version": int(r["version"]),
                "asset_path": r["preview_audio_path"] or "",
                "file_exists": bool(r["preview_audio_path"] and (base_root / r["preview_audio_path"]).is_file()),
                "current_checksum": sha,
                "db_status": r["voice_approval_status"],
                "ledger_record": rec,
            })

    # Compute effective approval status including checksum & version drift invalidation
    counts = {"approved": 0, "rejected": 0, "revision_required": 0, "pending_review": 0, "stale_version_or_checksum": 0}
    for it in items:
        rec = it.get("ledger_record")
        eff = it["db_status"]
        stale = False
        if rec:
            rec_st = rec["review_status"]
            if rec_st == "approved":
                ver_ok = int(rec.get("version", -1)) == int(it["version"])
                sha_ok = str(rec.get("checksum_sha256", "")) == str(it["current_checksum"])
                if ver_ok and sha_ok and it["file_exists"]:
                    eff = "approved"
                else:
                    eff = "revision_required"
                    stale = True
            else:
                eff = rec_st
        it["effective_status"] = eff
        it["stale_invalidated"] = stale
        if stale:
            counts["stale_version_or_checksum"] += 1
        if eff in counts:
            counts[eff] += 1
        else:
            counts["pending_review"] += 1

    return {
        "generated_at": utc_now_iso(),
        "total_assets": len(items),
        "summary_counts": counts,
        "items": items,
    }


def record_asset_review(
    *,
    asset_type: str,
    asset_id: str,
    review_status: str,
    reviewer: str,
    comments: str = "",
    explicit_user_action: bool = False,
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Explicitly record a human asset approval/rejection/revision decision into ledger & SQLite."""
    if not explicit_user_action:
        raise ApprovalWorkflowError("Asset approvals require explicit_user_action=True (no automatic approvals).")
    if review_status not in VALID_ASSET_REVIEW_STATUSES:
        raise ApprovalWorkflowError(f"Invalid review_status {review_status!r}; expected {VALID_ASSET_REVIEW_STATUSES}")
    if not str(reviewer or "").strip():
        raise ApprovalWorkflowError("Reviewer identity must be non-empty.")

    inv = build_asset_approval_inventory(db_path=db_path, ledger_path=ledger_path, base_root=base_root)
    match = next(
        (it for it in inv["items"] if it["asset_id"] == asset_id and it["asset_type"] == asset_type),
        None,
    )
    if match is None:
        # Allow character_animation umbrella match if subtype passed or vice versa
        match = next((it for it in inv["items"] if it["asset_id"] == asset_id), None)
    if match is None:
        raise FileNotFoundError(f"Unknown asset '{asset_type}::{asset_id}' in database/registry.")

    if review_status == "approved" and not match["file_exists"] and match["asset_type"] in ("character", "character_expression", "background"):
        raise FileNotFoundError(f"Cannot approve missing asset file for '{asset_id}': {match['asset_path']}")

    now = utc_now_iso()
    rec = {
        "asset_type": match["asset_type"],
        "asset_id": asset_id,
        "version": int(match["version"]),
        "checksum_sha256": match["current_checksum"],
        "reviewer": str(reviewer).strip(),
        "reviewed_at": now,
        "review_status": review_status,
        "comments": str(comments).strip(),
    }

    ledger = load_approval_ledger(ledger_path)
    ledger.setdefault("assets", {})[_asset_key(match["asset_type"], asset_id)] = rec
    save_approval_ledger(ledger, ledger_path)

    # Mirror safely into SQLite tables when backed by a DB row
    with get_connection(db_path) as conn:
        t = match["asset_type"]
        sql_st = _CHAR_ASSET_STATUS_SQL[review_status]
        if t == "character":
            conn.execute("UPDATE characters SET approval_status=?, updated_at=? WHERE character_id=?;", (sql_st, now, asset_id))
        elif t == "character_expression":
            conn.execute("UPDATE character_expressions SET approval_status=?, updated_at=? WHERE expression_id=?;", (sql_st, now, asset_id))
        elif t in ("character_animation", "walking_animation", "conversation_animation"):
            conn.execute("UPDATE character_animations SET approval_status=?, updated_at=? WHERE animation_id=?;", (sql_st, now, asset_id))
        elif t == "background":
            conn.execute("UPDATE backgrounds SET approval_status=?, updated_at=? WHERE background_id=?;", (sql_st, now, asset_id))
        elif t == "voice_profile":
            conn.execute(
                "UPDATE voice_profiles SET voice_approval_status=?, updated_at=? WHERE voice_profile_id=?;",
                (_VOICE_STATUS_SQL[review_status], now, asset_id),
            )
    return rec


def record_script_review(
    *,
    story_id: str,
    script_checksum: str,
    stage_status: str,
    reviewer: str,
    language: str = "en",
    comments: str = "",
    script_version: int = 1,
    explicit_user_action: bool = False,
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
) -> dict[str, Any]:
    """Record explicit human review decision & revision history entry for a story script."""
    if not explicit_user_action:
        raise ApprovalWorkflowError("Script approval requires explicit_user_action=True (no automatic approvals).")
    if stage_status not in VALID_SCRIPT_STAGE_STATUSES:
        raise ApprovalWorkflowError(f"Invalid script stage_status {stage_status!r}; expected {VALID_SCRIPT_STAGE_STATUSES}")
    if not str(reviewer or "").strip():
        raise ApprovalWorkflowError("Reviewer identity must be non-empty.")
    if len(str(script_checksum or "")) != 64:
        raise ApprovalWorkflowError("Valid 64-char SHA-256 script_checksum is required.")

    now = utc_now_iso()
    ledger = load_approval_ledger(ledger_path)
    scripts = ledger.setdefault("scripts", {})
    prev = scripts.get(story_id, {})
    history = list(prev.get("revision_history", []))
    event = {
        "story_id": story_id,
        "language": language,
        "script_version": int(script_version),
        "script_checksum": script_checksum,
        "stage_status": stage_status,
        "reviewer": str(reviewer).strip(),
        "reviewed_at": now,
        "comments": str(comments).strip(),
    }
    history.append(event)
    entry = {
        **event,
        "revision_history": history,
    }
    scripts[story_id] = entry
    save_approval_ledger(ledger, ledger_path)

    with get_connection(db_path) as conn:
        if conn.execute("SELECT 1 FROM stories WHERE story_id=?;", (story_id,)).fetchone():
            conn.execute(
                "UPDATE stories SET review_status=?, updated_at=? WHERE story_id=?;",
                (_STORY_STATUS_SQL[stage_status], now, story_id),
            )
    return entry


def verify_script_review_validity(
    *,
    story_id: str,
    current_script_checksum: str,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
) -> dict[str, Any]:
    """Check whether story_id has a valid un-invalidated management approval matching current checksum."""
    ledger = load_approval_ledger(ledger_path)
    rec = (ledger.get("scripts") or {}).get(story_id)
    if not rec:
        return {"approved": False, "status": "pending_review", "reason": "No human script review recorded.", "record": None}
    if rec.get("stage_status") != "approved":
        return {"approved": False, "status": rec.get("stage_status"), "reason": f"Script stage is '{rec.get('stage_status')}', not 'approved'.", "record": rec}
    if rec.get("script_checksum") != current_script_checksum:
        return {
            "approved": False,
            "status": "revision_requested",
            "reason": "Script checksum changed after approval; fresh approval required.",
            "record": rec,
        }
    return {"approved": True, "status": "approved", "reason": "Approved script checksum matches.", "record": rec}


_ALLOWED_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
_ALLOWED_STATIC_ROOT_DIRS: frozenset[str] = frozenset({"assets", "output"})
_BLOCKED_STATIC_EXTENSIONS: frozenset[str] = frozenset({
    ".env",
    ".py",
    ".pyc",
    ".pyo",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".key",
    ".pem",
    ".p12",
    ".pfx",
    ".ps1",
    ".bat",
    ".cmd",
    ".sh",
})


class _ReusableThreadingHTTPServer(http.server.ThreadingHTTPServer):
    """Multi-threaded loopback HTTP server with fast socket reuse and non-blocking cleanup."""

    allow_reuse_address = True
    daemon_threads = True


def _classify_static_request_path(raw_target: str, base_root: Path) -> tuple[str, Path | None]:
    """Validate HTTP static file request against a strict allowlist (never serving .env/DB/source)."""
    parsed = urllib.parse.urlparse(raw_target)
    unquoted = urllib.parse.unquote(parsed.path or "/")
    if "\x00" in unquoted or "\\" in unquoted:
        return "forbidden", None

    rel = unquoted.lstrip("/")
    if not rel:
        return "root_redirect", None
    if rel == "favicon.ico":
        return "no_content", None

    parts = [p for p in rel.split("/") if p]
    if not parts or any(p in (".", "..") or p.startswith(".") for p in parts):
        return "forbidden", None

    top_dir = parts[0].lower()
    if top_dir not in _ALLOWED_STATIC_ROOT_DIRS:
        return "forbidden", None

    ext = Path(parts[-1]).suffix.lower()
    if ext in _BLOCKED_STATIC_EXTENSIONS or parts[-1].lower().startswith(".env"):
        return "forbidden", None

    clean_rel = posixpath.normpath("/".join(parts))
    allowed_base = (base_root / top_dir).resolve()
    candidate = (base_root / clean_rel).resolve()
    try:
        if not candidate.is_relative_to(allowed_base):
            return "forbidden", None
    except ValueError:
        return "forbidden", None

    if not candidate.is_file():
        return "not_found", None
    return "ok", candidate


def start_local_approval_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
    base_root: Path = ROOT,
) -> tuple[http.server.ThreadingHTTPServer, int]:
    """Serve allowlisted studio previews + JSON /api/approvals & /api/review endpoints on loopback only."""
    if host not in _ALLOWED_LOOPBACK_HOSTS:
        raise ValueError(f"Refusing non-loopback bind host {host!r}; allowed: {sorted(_ALLOWED_LOOPBACK_HOSTS)}")

    root_resolved = Path(base_root).resolve()
    studio_rel = "/assets/themes/panchatantra/previews/production_readiness_studio.html"

    class _ApprovalHandler(http.server.SimpleHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(root_resolved), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status_code: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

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

        def do_GET(self) -> None:  # noqa: N802
            req_path = urllib.parse.urlparse(self.path).path
            if req_path == "/api/health":
                studio_file = root_resolved / studio_rel.lstrip("/")
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "host": host,
                        "port": self.server.server_address[1],
                        "studio_html_exists": studio_file.is_file(),
                    },
                )
                return
            if req_path == "/api/approvals":
                inv = build_asset_approval_inventory(db_path=db_path, ledger_path=ledger_path, base_root=root_resolved)
                led = load_approval_ledger(ledger_path)
                self._send_json(200, {"inventory": inv, "scripts": led.get("scripts", {})})
                return

            kind, safe_file = _classify_static_request_path(self.path, root_resolved)
            if kind == "root_redirect":
                self.send_response(302)
                self.send_header("Location", studio_rel)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if kind == "no_content":
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if kind == "forbidden":
                self.send_error(403, "Access denied: path outside allowlisted preview directories")
                return
            if kind == "not_found" or safe_file is None:
                self.send_error(404, "Preview asset not found")
                return

            # Normalize self.path cleanly to safe allowlisted relative path (query stripped)
            rel_url = "/" + safe_file.relative_to(root_resolved).as_posix()
            self.path = rel_url
            super().do_GET()

        def do_HEAD(self) -> None:  # noqa: N802
            req_path = urllib.parse.urlparse(self.path).path
            if req_path in ("/api/health", "/api/approvals"):
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            kind, safe_file = _classify_static_request_path(self.path, root_resolved)
            if kind == "forbidden":
                self.send_error(403, "Access denied")
                return
            if kind == "not_found" or safe_file is None:
                self.send_error(404, "Not found")
                return
            self.path = "/" + safe_file.relative_to(root_resolved).as_posix()
            super().do_HEAD()

        def do_POST(self) -> None:  # noqa: N802
            req_path = urllib.parse.urlparse(self.path).path
            ln = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(ln) if ln > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
                if req_path == "/api/review-asset":
                    out = record_asset_review(
                        asset_type=payload["asset_type"],
                        asset_id=payload["asset_id"],
                        review_status=payload["review_status"],
                        reviewer=payload["reviewer"],
                        comments=payload.get("comments", ""),
                        explicit_user_action=True,
                        db_path=db_path,
                        ledger_path=ledger_path,
                        base_root=root_resolved,
                    )
                elif req_path == "/api/review-script":
                    out = record_script_review(
                        story_id=payload["story_id"],
                        script_checksum=payload["script_checksum"],
                        stage_status=payload["stage_status"],
                        reviewer=payload["reviewer"],
                        language=payload.get("language", "en"),
                        comments=payload.get("comments", ""),
                        script_version=int(payload.get("script_version", 1)),
                        explicit_user_action=True,
                        db_path=db_path,
                        ledger_path=ledger_path,
                    )
                else:
                    self._send_json(404, {"ok": False, "error": "Unknown endpoint"})
                    return
                self._send_json(200, {"ok": True, "record": out})
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})

    httpd = _ReusableThreadingHTTPServer((host, port), _ApprovalHandler)
    actual_port = int(httpd.server_address[1])
    httpd._startup_error = None  # type: ignore[attr-defined]

    def _serve_loop() -> None:
        try:
            httpd.serve_forever(poll_interval=0.25)
        except Exception as exc:  # noqa: BLE001
            httpd._startup_error = exc  # type: ignore[attr-defined]

    srv_thread = threading.Thread(target=_serve_loop, name=f"approval-http-{actual_port}", daemon=True)
    srv_thread.start()
    httpd._serve_thread = srv_thread  # type: ignore[attr-defined]
    return httpd, actual_port


def main(argv: list[str] | None = None) -> int:
    """Explicit CLI for human asset/script review recording or launching local review server."""
    parser = argparse.ArgumentParser(prog="python -m storytoon.automation.human_approval_workflow")
    sub = parser.add_subparsers(dest="command", required=True)

    pa = sub.add_parser("review-asset", help="Explicitly record asset review decision.")
    pa.add_argument("--asset-type", required=True)
    pa.add_argument("--asset-id", required=True)
    pa.add_argument("--status", choices=VALID_ASSET_REVIEW_STATUSES, required=True)
    pa.add_argument("--reviewer", required=True)
    pa.add_argument("--comments", default="")
    pa.add_argument("--confirm-human-review", action="store_true")

    ps = sub.add_parser("review-script", help="Explicitly record script stage review decision.")
    ps.add_argument("--story-id", required=True)
    ps.add_argument("--checksum", required=True)
    ps.add_argument("--status", choices=VALID_SCRIPT_STAGE_STATUSES, required=True)
    ps.add_argument("--reviewer", required=True)
    ps.add_argument("--language", default="en")
    ps.add_argument("--version", type=int, default=1)
    ps.add_argument("--comments", default="")
    ps.add_argument("--confirm-human-review", action="store_true")

    pv = sub.add_parser("serve", help="Serve local Production Readiness Review Studio + live approval API.")
    pv.add_argument("--host", default="127.0.0.1")
    pv.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)
    if args.command == "review-asset":
        res = record_asset_review(
            asset_type=args.asset_type,
            asset_id=args.asset_id,
            review_status=args.status,
            reviewer=args.reviewer,
            comments=args.comments,
            explicit_user_action=args.confirm_human_review,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if args.command == "review-script":
        res = record_script_review(
            story_id=args.story_id,
            script_checksum=args.checksum,
            stage_status=args.status,
            reviewer=args.reviewer,
            language=args.language,
            script_version=args.version,
            comments=args.comments,
            explicit_user_action=args.confirm_human_review,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if args.command == "serve":
        try:
            httpd, port = start_local_approval_server(host=args.host, port=args.port)
        except OSError as exc:
            print(
                f"ERROR: Could not bind approval studio server to http://{args.host}:{args.port} ({exc}). "
                f"Another process may already be using port {args.port}.",
                file=sys.stderr,
                flush=True,
            )
            return 2

        url = f"http://{args.host}:{port}/assets/themes/panchatantra/previews/production_readiness_studio.html"
        stop_event = threading.Event()

        def _request_stop(_signum: int, _frame: Any) -> None:
            stop_event.set()

        for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
            if sig is not None:
                try:
                    signal.signal(sig, _request_stop)
                except (ValueError, OSError):
                    pass

        print(f"Serving Production Readiness Studio & Approval API at {url} (Ctrl+C to stop)", flush=True)
        try:
            srv_thread = getattr(httpd, "_serve_thread", None)
            while not stop_event.is_set():
                if srv_thread is not None and not srv_thread.is_alive():
                    err = getattr(httpd, "_startup_error", None)
                    print(f"ERROR: Approval server thread exited unexpectedly: {err}", file=sys.stderr, flush=True)
                    return 3
                stop_event.wait(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            httpd.shutdown()
            httpd.server_close()
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
