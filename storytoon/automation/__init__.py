"""StoryToon Automation Engine — Phase 2 & Phase 3 Generic Animation & Registry Modules."""

from storytoon.automation.action_resolver import resolve_actions_and_expressions_for_scene
from storytoon.automation.audio_synthesis import (
    TTSAuthorizationError,
    UnsupportedTTSProviderError,
    VALID_SYNTHESIS_MODES,
    synthesize_story_dialogue_audio,
)
from storytoon.automation.audio_validation import (
    validate_audio_manifest_and_mix,
    validate_master_timeline_integrity,
)
from storytoon.automation.automatic_lip_sync import (
    RMS_LIP_SYNC_LIMITATION_NOTE,
    compute_dialogue_lip_sync_tracks,
)
from storytoon.automation.animation_state_machine import (
    VALID_ANIMATION_STATES,
    StateSegment,
    blend_poses,
    evaluate_character_track,
)
from storytoon.automation.animation_validator import (
    validate_conversation_timeline,
    validate_walking_frames,
)
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.automation_backup import (
    audit_end_to_end_automation_pipeline,
    create_automation_checkpoint_backup,
)
from storytoon.automation.asset_scoring import (
    score_background_candidate,
    score_character_candidate,
    score_voice_candidate,
)
from storytoon.automation.background_assets_v2 import (
    V2_BACKGROUND_SPECS,
    generate_v2_backgrounds,
)
from storytoon.automation.background_engine import (
    compute_background_cast_slots,
    enforce_walkable_position,
    evaluate_environmental_layer_transforms,
    evaluate_ground_y,
    find_obstacle_collisions,
    load_all_v2_background_metadata,
    validate_walk_path,
)
from storytoon.automation.background_resolver import resolve_backgrounds_for_blueprint
from storytoon.automation.capability_validator import validate_story_capabilities
from storytoon.automation.camera_engine import (
    VALID_SHOT_TYPES,
    CameraShotSpec,
    check_character_framing_bounds,
    compute_background_transition,
    compute_layer_parallax_offsets,
    evaluate_camera_shot,
    validate_shot_sequence_continuity,
)
from storytoon.automation.character_resolver import resolve_characters_for_blueprint
from storytoon.automation.render_readiness import build_missing_and_readiness_reports
from storytoon.automation.resolved_scene_schema import (
    RESOLVED_SCENE_PLAN_SCHEMA,
    validate_resolved_scene_plan,
)
from storytoon.automation.scene_planner import plan_story_from_script
from storytoon.automation.script_analyzer import (
    analyze_script_to_outline,
    check_gemini_model_compatibility,
)
from storytoon.automation.script_input import (
    ParsedScriptInput,
    detect_script_language,
    load_script_input,
)
from storytoon.automation.story_blueprint_schema import (
    GENERIC_STORY_BLUEPRINT_SCHEMA,
    enforce_blueprint_approval_gate,
    validate_story_blueprint,
)
from storytoon.automation.story_complexity import evaluate_story_complexity
from storytoon.automation.voice_resolver import resolve_gemini_voices_for_blueprint
from storytoon.automation.speech_cache import (
    AUTOMATION_AUDIO_CACHE_DIR,
    find_exact_matching_cached_gemini_audio,
    inspect_wav_integrity,
    verify_cached_audio_entry,
)
from storytoon.automation.story_audio_mixer import (
    mix_story_audio_track,
    select_scene_ambience_and_music,
)
from storytoon.automation.subtitle_engine import (
    generate_subtitles_from_timing,
    write_subtitle_files,
)
from storytoon.automation.asset_registry import (
    ACTION_CAPABILITY_REGISTRY_PATH,
    BACKGROUNDS_REGISTRY_PATH,
    analyze_legacy_duplicate_voices,
    build_action_capability_registry,
    build_background_configuration_registry,
    lookup_generic_assets,
    verify_all_preserved_mp4_checksums,
)
from storytoon.automation.config_schemas import (
    DEFAULT_AUTOMATION_CONFIG_PATH,
    AutomationRegistryConfig,
    ScriptApprovalGateError,
    ScriptApprovalRecord,
    load_automation_config,
    verify_script_approval,
)
from storytoon.automation.conversation_engine import (
    ConversationParticipant,
    ConversationTurn,
    build_conversation_timeline,
    load_cached_gemini_turn_audio,
)
from storytoon.automation.dialogue_timing import (
    MAX_COMPLETE_DURATION_S,
    DurationLimitExceededError,
    compute_actual_dialogue_timings,
)
from storytoon.automation.emotional_speech import (
    build_emotional_style_direction,
    prepare_spoken_utterance,
)
from storytoon.automation.human_approval_workflow import (
    ApprovalWorkflowError,
    DEFAULT_APPROVAL_LEDGER_PATH,
    VALID_ASSET_REVIEW_STATUSES,
    VALID_SCRIPT_STAGE_STATUSES,
    build_asset_approval_inventory,
    record_asset_review,
    record_script_review,
    start_local_approval_server,
    verify_script_review_validity,
)
from storytoon.automation.db_sync import (
    ARCHIVE_THEME_ID,
    PHASE2_GEMINI_VOICE_SPECS,
    apply_phase2_db_migration,
    create_sqlite_backup,
    inspect_database_snapshot,
    rollback_phase2_db_migration,
)
from storytoon.automation.generic_video_renderer import render_master_timeline_to_mp4
from storytoon.automation.locomotion_profiles import (
    LOCOMOTION_PROFILES,
    LocomotionProfile,
    get_locomotion_profile,
    list_locomotion_profiles,
)
from storytoon.automation.master_timeline_builder import build_master_timeline_bundle
from storytoon.automation.master_timeline_schema import (
    MASTER_TIMELINE_SCHEMA,
    validate_master_timeline_schema,
)
from storytoon.automation.movement_engine import (
    WalkSample,
    build_background_aware_walk_trajectory,
    build_walk_trajectory,
    compute_stride_locked_phase,
    evaluate_walk_segment,
    integrate_smooth_travel,
)
from storytoon.automation.production_preflight import (
    inspect_gemini_api_readiness,
    run_production_preflight,
)
from storytoon.automation.render_checkpoint import (
    capture_phase7_preservation_manifest,
    check_disk_space,
    load_or_init_checkpoint,
    partition_timeline_segments,
    verify_resumable_segments,
)
from storytoon.automation.scene_composer import (
    build_generic_stage_html,
    clamp_safe_camera_pan,
    compose_scene_assets_payload,
    evaluate_deterministic_frame,
)
from storytoon.automation.video_export_validator import (
    register_phase8_video_export,
    validate_rendered_mp4_comprehensive,
)
from storytoon.automation.video_generation_pipeline import (
    PIPELINE_STAGES,
    run_script_to_video_pipeline,
)

__all__ = [
    "ACTION_CAPABILITY_REGISTRY_PATH",
    "ApprovalWorkflowError",
    "ARCHIVE_THEME_ID",
    "AUTOMATION_AUDIO_CACHE_DIR",
    "AutomationRegistryConfig",
    "BACKGROUNDS_REGISTRY_PATH",
    "CameraShotSpec",
    "ConversationParticipant",
    "ConversationTurn",
    "DEFAULT_APPROVAL_LEDGER_PATH",
    "DEFAULT_AUTOMATION_CONFIG_PATH",
    "DurationLimitExceededError",
    "GENERIC_STORY_BLUEPRINT_SCHEMA",
    "LOCOMOTION_PROFILES",
    "LocomotionProfile",
    "MASTER_TIMELINE_SCHEMA",
    "MAX_COMPLETE_DURATION_S",
    "PHASE2_GEMINI_VOICE_SPECS",
    "PIPELINE_STAGES",
    "ParsedScriptInput",
    "RESOLVED_SCENE_PLAN_SCHEMA",
    "RMS_LIP_SYNC_LIMITATION_NOTE",
    "ScriptApprovalGateError",
    "ScriptApprovalRecord",
    "StateSegment",
    "TTSAuthorizationError",
    "UnsupportedTTSProviderError",
    "V2_BACKGROUND_SPECS",
    "VALID_ANIMATION_STATES",
    "VALID_ASSET_REVIEW_STATUSES",
    "VALID_SCRIPT_STAGE_STATUSES",
    "VALID_SHOT_TYPES",
    "VALID_SYNTHESIS_MODES",
    "WalkSample",
    "analyze_legacy_duplicate_voices",
    "analyze_script_to_outline",
    "apply_phase2_db_migration",
    "audit_end_to_end_automation_pipeline",
    "blend_poses",
    "build_action_capability_registry",
    "build_asset_approval_inventory",
    "build_background_aware_walk_trajectory",
    "build_background_configuration_registry",
    "build_conversation_timeline",
    "build_emotional_style_direction",
    "build_generic_stage_html",
    "build_master_timeline_bundle",
    "build_missing_and_readiness_reports",
    "build_walk_trajectory",
    "capture_phase7_preservation_manifest",
    "check_character_framing_bounds",
    "check_disk_space",
    "check_gemini_model_compatibility",
    "clamp_safe_camera_pan",
    "compose_scene_assets_payload",
    "compute_actual_dialogue_timings",
    "compute_background_cast_slots",
    "compute_background_transition",
    "compute_dialogue_lip_sync_tracks",
    "compute_layer_parallax_offsets",
    "compute_stride_locked_phase",
    "create_automation_checkpoint_backup",
    "create_sqlite_backup",
    "detect_script_language",
    "enforce_blueprint_approval_gate",
    "enforce_walkable_position",
    "evaluate_camera_shot",
    "evaluate_character_track",
    "evaluate_deterministic_frame",
    "evaluate_environmental_layer_transforms",
    "evaluate_ground_y",
    "evaluate_story_complexity",
    "evaluate_walk_segment",
    "find_exact_matching_cached_gemini_audio",
    "find_obstacle_collisions",
    "generate_subtitles_from_timing",
    "generate_v2_backgrounds",
    "get_locomotion_profile",
    "inspect_database_snapshot",
    "inspect_gemini_api_readiness",
    "inspect_wav_integrity",
    "integrate_smooth_travel",
    "list_locomotion_profiles",
    "load_all_v2_background_metadata",
    "load_automation_config",
    "load_cached_gemini_turn_audio",
    "load_or_init_checkpoint",
    "load_script_input",
    "lookup_generic_assets",
    "mix_story_audio_track",
    "partition_timeline_segments",
    "plan_story_from_script",
    "prepare_spoken_utterance",
    "record_asset_review",
    "record_script_review",
    "register_phase8_video_export",
    "render_master_timeline_to_mp4",
    "resolve_actions_and_expressions_for_scene",
    "resolve_backgrounds_for_blueprint",
    "resolve_blueprint_assets",
    "resolve_characters_for_blueprint",
    "resolve_gemini_voices_for_blueprint",
    "rollback_phase2_db_migration",
    "run_production_preflight",
    "run_script_to_video_pipeline",
    "score_background_candidate",
    "score_character_candidate",
    "score_voice_candidate",
    "select_scene_ambience_and_music",
    "start_local_approval_server",
    "synthesize_story_dialogue_audio",
    "validate_audio_manifest_and_mix",
    "validate_conversation_timeline",
    "validate_master_timeline_integrity",
    "validate_master_timeline_schema",
    "validate_rendered_mp4_comprehensive",
    "validate_resolved_scene_plan",
    "validate_shot_sequence_continuity",
    "validate_story_blueprint",
    "validate_story_capabilities",
    "validate_walk_path",
    "validate_walking_frames",
    "verify_all_preserved_mp4_checksums",
    "verify_cached_audio_entry",
    "verify_resumable_segments",
    "verify_script_approval",
    "verify_script_review_validity",
    "write_subtitle_files",
]
