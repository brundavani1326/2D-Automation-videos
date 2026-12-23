"""Strict Pydantic schemas for the StoryToon Phase 10A FastAPI backend."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _StrictModel(BaseModel):
    """Base schema rejecting unrequested privilege/timeline fields (never trusts client readiness)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProfileOverrideSpec(_StrictModel):
    min_dialogue_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    max_principal_characters: int | None = Field(default=None, ge=1, le=6)
    recommended_scenes_min: int | None = Field(default=None, ge=1, le=12)
    recommended_scenes_max: int | None = Field(default=None, ge=1, le=15)
    target_duration_min_seconds: float | None = Field(default=None, ge=10.0, le=300.0)
    target_duration_max_seconds: float | None = Field(default=None, ge=10.0, le=300.0)
    max_props_per_scene: int | None = Field(default=None, ge=0, le=3)


class StoryCreateRequest(_StrictModel):
    story_id: str | None = Field(default=None, min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    title: str = Field(..., min_length=2, max_length=160)
    story_text: str = Field(..., min_length=10, max_length=50000)
    moral: str = Field(default="Kindness and friendship bring lasting joy.", min_length=3, max_length=400)
    language: Literal["en", "te"] = "en"
    theme_id: str = Field(default="panchatantra_enchanted_forest_v1", min_length=2, max_length=80)
    target_duration_seconds: float = Field(default=210.0, gt=0.0, le=300.0)
    profile_overrides: ProfileOverrideSpec | None = None
    auto_analyze: bool = True


class StoryAnalyzeRequest(_StrictModel):
    analysis_mode: Literal["deterministic", "gemini_live"] = "deterministic"
    api_authorized: bool = False
    consolidate_backgrounds: bool = True
    prune_unnecessary_props: bool = True
    force_reanalyze: bool = False
    profile_overrides: ProfileOverrideSpec | None = None


class StoryApproveRequest(_StrictModel):
    stage_status: Literal["new_idea", "draft", "pending_review", "revision_requested", "approved", "rejected"]
    reviewer: str = Field(..., min_length=1, max_length=100)
    script_checksum: str = Field(..., min_length=64, max_length=64, pattern=r"^[a-fA-F0-9]{64}$")
    comments: str = Field(default="", max_length=1000)
    script_version: int = Field(default=1, ge=1)
    confirm_human_review: bool = False


class AssetReviewRequest(_StrictModel):
    asset_type: str = Field(..., min_length=2, max_length=60)
    asset_id: str = Field(..., min_length=1, max_length=120)
    review_status: Literal["approved", "rejected", "revision_required", "pending_review"]
    reviewer: str = Field(..., min_length=1, max_length=100)
    comments: str = Field(default="", max_length=1000)
    confirm_human_review: bool = False


class PreflightRequest(_StrictModel):
    story_id: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    language: Literal["en", "te"] = "en"
    mode: Literal["review", "production", "test_fixture"] = "production"
    audio_mode: Literal["cached_only", "offline_fixture", "authorized_live", "production"] = "cached_only"
    api_authorized: bool = False
    max_api_budget: int | None = Field(default=None, ge=0, le=250)
    allow_mid_episode_fallback: bool = False
    headroom_rpd: int | None = Field(default=None, ge=0, le=10)


class GenerationJobCreateRequest(_StrictModel):
    story_id: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    language: Literal["en", "te"] = "en"
    mode: Literal["review", "production", "test_fixture"] = "review"
    audio_mode: Literal["cached_only", "offline_fixture", "authorized_live", "production"] = "cached_only"
    api_authorized: bool = False
    max_api_budget: int | None = Field(default=None, ge=0, le=250)
    workers: int = Field(default=1, ge=1, le=4)
    max_frames: int | None = Field(default=None, ge=15, le=9000)
    allow_start_when_blocked: bool = False
    allow_mid_episode_fallback: bool = False
    headroom_rpd: int | None = Field(default=None, ge=0, le=10)


class JobResumeRequest(_StrictModel):
    api_authorized: bool = False
    max_api_budget: int | None = Field(default=None, ge=0, le=250)


class MagnificAssetBundleRequest(_StrictModel):
    asset_kind: Literal["background", "character", "prop"] = "background"
    asset_id: str = Field(..., min_length=2, max_length=80, pattern=r"^[a-z0-9_]+$")
    display_name: str = Field(..., min_length=2, max_length=160)
    theme_id: str = Field(default="panchatantra_enchanted_forest_v1", min_length=2, max_length=80)
    relative_asset_path: str = Field(..., min_length=5, max_length=260)
    location_type: str = Field(default="forest_clearing", max_length=80)
    scene_description: str = Field(default="", max_length=500)
    width: int = Field(default=1920, ge=64, le=7680)
    height: int = Field(default=1080, ge=64, le=4320)
    ground_alignment_y: int = Field(default=940, ge=0, le=4320)
    source_prompt_notes: str = Field(default="", max_length=1000)
    licensing_info: str = Field(default="magnific_ai_artist_imported_pending_review", max_length=300)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MagnificUploadRequest(_StrictModel):
    asset_kind: Literal["background", "character", "prop"] = "background"
    asset_id: str = Field(..., min_length=2, max_length=80, pattern=r"^[a-z0-9_]+$")
    display_name: str = Field(..., min_length=2, max_length=160)
    theme_id: str = Field(default="panchatantra_enchanted_forest_v1", min_length=2, max_length=80)
    filename: str = Field(..., min_length=3, max_length=180)
    content_base64: str = Field(..., min_length=4, max_length=20_000_000)
    location_type: str = Field(default="forest_clearing", max_length=80)
    scene_description: str = Field(default="", max_length=500)
    ground_alignment_y: int = Field(default=940, ge=0, le=4320)
    source_prompt_notes: str = Field(default="", max_length=1000)
    licensing_info: str = Field(default="magnific_ai_artist_imported_pending_review", max_length=300)
    register_asset: bool = True
