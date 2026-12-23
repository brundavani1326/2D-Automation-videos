"""Windows-safe file I/O, bounded WinError 32 retries, atomic writes, and non-OneDrive scratch workspace."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any


def is_onedrive_path(path: Path | str) -> bool:
    """Return True if any path component belongs to a OneDrive-synced folder."""
    parts = [p.lower() for p in Path(path).resolve().parts]
    return any("onedrive" in p for p in parts)


def _is_transient_windows_lock(exc: OSError) -> bool:
    """Return True for transient Windows file sharing/lock errors (WinError 32 / 33 / EACCES)."""
    winerr = getattr(exc, "winerror", None)
    if winerr in (5, 32, 33):
        return True
    return isinstance(exc, PermissionError)


def resolve_render_scratch_root(
    render_work: Path,
    *,
    scratch_root_override: Path | str | None = None,
) -> tuple[Path, bool]:
    """Resolve scratch directory for high-frequency temporary frames outside OneDrive sync when possible.

    Returns (scratch_dir, isolated_outside_onedrive).
    """
    env_override = os.getenv("STORYTOON_RENDER_SCRATCH_DIR", "").strip()
    raw_override = scratch_root_override or env_override
    key = hashlib.sha256(str(render_work.resolve()).encode("utf-8")).hexdigest()[:12]
    dir_name = f"{render_work.parent.name}_{key}"

    candidates: list[tuple[Path, bool]] = []
    if raw_override:
        candidates.append((Path(raw_override).resolve() / dir_name, True))
    if is_onedrive_path(render_work):
        temp_base = Path(tempfile.gettempdir()) / "StoryToon" / "render_scratch" / dir_name
        if not is_onedrive_path(temp_base):
            candidates.append((temp_base, True))
        local_app = os.getenv("LOCALAPPDATA", "").strip()
        if local_app:
            app_base = Path(local_app) / "StoryToon" / "render_scratch" / dir_name
            if not is_onedrive_path(app_base):
                candidates.append((app_base, True))

    for cand, is_isolated in candidates:
        try:
            cand.mkdir(parents=True, exist_ok=True)
            probe = cand / f".write_probe_{os.getpid()}.tmp"
            probe.write_bytes(b"ok")
            probe.unlink(missing_ok=True)
            return cand, is_isolated
        except OSError:
            continue

    dest = render_work / "_frames"
    dest.mkdir(parents=True, exist_ok=True)
    return dest, False


def safe_replace(
    src: Path,
    dst: Path,
    *,
    max_attempts: int = 10,
    initial_delay_s: float = 0.08,
) -> None:
    """Atomically replace dst with src, retrying boundedly on transient Windows WinError 32 locks."""
    last_exc: OSError | None = None
    delay = float(initial_delay_s)
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        try:
            src.replace(dst)
            return
        except OSError as exc:
            if not _is_transient_windows_lock(exc) or attempt >= max_attempts:
                raise
            last_exc = exc
            time.sleep(delay)
            delay = min(1.5, delay * 1.6)
    if last_exc is not None:
        raise last_exc


def safe_unlink(
    path: Path,
    *,
    max_attempts: int = 8,
    initial_delay_s: float = 0.05,
    ignore_persistent_lock: bool = False,
) -> bool:
    """Delete path with bounded retry on WinError 32; return True if gone, False if persistently locked."""
    delay = float(initial_delay_s)
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        try:
            path.unlink(missing_ok=True)
            return True
        except FileNotFoundError:
            return True
        except OSError as exc:
            if not _is_transient_windows_lock(exc):
                raise
            if attempt >= max_attempts:
                if ignore_persistent_lock:
                    return False
                raise
            time.sleep(delay)
            delay = min(1.0, delay * 1.6)
    return not path.exists()


def atomic_write_bytes(path: Path, data: bytes, *, max_attempts: int = 8) -> None:
    """Write bytes to a unique temp file in path.parent and atomically swap into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with tmp.open("wb") as fh:
            fh.write(data)
            fh.flush()
        safe_replace(tmp, path, max_attempts=max_attempts)
    finally:
        if tmp.exists():
            safe_unlink(tmp, max_attempts=4, ignore_persistent_lock=True)


def atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8", max_attempts: int = 8) -> None:
    """Atomically write UTF-8 text using temp file + bounded safe_replace."""
    atomic_write_bytes(path, text.encode(encoding), max_attempts=max_attempts)


def write_bytes_with_retry(path: Path, data: bytes, *, max_attempts: int = 8, initial_delay_s: float = 0.05) -> None:
    """Write binary file cleanly with closed handle and bounded retry on transient Windows locks."""
    path.parent.mkdir(parents=True, exist_ok=True)
    delay = float(initial_delay_s)
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        try:
            with path.open("wb") as fh:
                fh.write(data)
            return
        except OSError as exc:
            if not _is_transient_windows_lock(exc) or attempt >= max_attempts:
                raise
            time.sleep(delay)
            delay = min(1.0, delay * 1.6)


def safe_cleanup_temp_frames(
    frames_dir: Path,
    *,
    remove_dir_tree: bool = True,
) -> dict[str, Any]:
    """Remove temporary rendered frame files safely without aborting completed segment exports on AV/OneDrive locks."""
    removed = 0
    locked_paths: list[str] = []
    if not frames_dir.exists():
        return {"removed_files": 0, "locked_files": []}

    for item in sorted(frames_dir.rglob("*"), reverse=True):
        if item.is_file():
            ok = safe_unlink(item, max_attempts=8, initial_delay_s=0.05, ignore_persistent_lock=True)
            if ok:
                removed += 1
            else:
                locked_paths.append(str(item))
        elif item.is_dir() and remove_dir_tree:
            try:
                item.rmdir()
            except OSError:
                pass

    if remove_dir_tree and not locked_paths:
        try:
            if frames_dir.exists() and not any(frames_dir.iterdir()):
                frames_dir.rmdir()
        except OSError:
            pass

    return {"removed_files": removed, "locked_files": locked_paths}


def safe_rmtree_best_effort(path: Path) -> None:
    """Remove temporary directory tree cleanly with WinError 32 resilience."""
    if not path.exists():
        return
    res = safe_cleanup_temp_frames(path, remove_dir_tree=True)
    if not res["locked_files"] and path.exists():
        shutil.rmtree(path, ignore_errors=True)
