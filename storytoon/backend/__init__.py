"""StoryToon Phase 10A FastAPI Backend & Persistent Generation Worker."""

from __future__ import annotations

__all__ = ["create_app"]


def create_app(*args, **kwargs):
    from storytoon.backend.app import create_app as _create_app

    return _create_app(*args, **kwargs)
