export type ReviewStatus =
  | "approved"
  | "rejected"
  | "revision_required"
  | "pending_review";

export type ScriptStageStatus =
  | "new_idea"
  | "draft"
  | "pending_review"
  | "revision_requested"
  | "approved"
  | "rejected";

export type GenerationMode = "review" | "production" | "test_fixture";
export type AudioMode =
  | "cached_only"
  | "offline_fixture"
  | "authorized_live"
  | "production";

export interface HealthResponse {
  ok: boolean;
  service: string;
  host: string;
  port: number;
  worker_running: boolean;
  active_job_id: string | null;
  database_integrity: string;
  live_gemini_calls_during_boot: number;
}

export interface MagnificCapabilities {
  live_image_generation_implemented: boolean;
  external_api_endpoints_configured: boolean;
  import_interface_ready: boolean;
  supported_asset_kinds: Array<"background" | "character" | "prop">;
  supported_extensions: string[];
  default_approval_status: string;
  note: string;
}

export interface DashboardResponse {
  assets: {
    total: number;
    summary_counts: Record<string, number>;
  };
  stories: {
    total: number;
    approved: number;
  };
  videos: {
    total_exports: number;
  };
  generation_jobs_by_status: Record<string, number>;
  worker: {
    running: boolean;
    active_job_id: string | null;
  };
  gemini: {
    api_key_configured: boolean;
    text_generation_model: string;
    primary_tts_model: string;
    edge_tts_fallback_disabled: boolean;
    preserved_voices: Record<string, string>;
  };
  magnific_extension: MagnificCapabilities;
}

export interface AssetLedgerRecord {
  asset_type: string;
  asset_id: string;
  review_status: ReviewStatus;
  reviewer: string;
  reviewed_at: string;
  comments: string;
  asset_checksum?: string;
  version?: number;
  history?: Array<{
    review_status: string;
    reviewer: string;
    reviewed_at: string;
    comments: string;
    asset_checksum?: string;
    version?: number;
  }>;
}

export interface ApprovalInventoryItem {
  asset_type: string;
  asset_id: string;
  character_id?: string;
  display_name: string;
  version: number;
  asset_path: string;
  file_exists: boolean;
  current_checksum: string;
  db_status: string;
  effective_status: ReviewStatus;
  stale_invalidated?: boolean;
  language?: string;
  voice_id?: string;
  ledger_record: AssetLedgerRecord | null;
}

export interface AssetInventoryResponse {
  total_assets: number;
  summary_counts: Record<string, number>;
  items: ApprovalInventoryItem[];
}

export interface CharacterExpression {
  expression_id: string;
  character_id: string;
  emotion_name: string;
  asset_path: string;
  approval_status: string;
}

export interface CharacterAnimation {
  animation_id: string;
  character_id: string;
  animation_name: string;
  category?: string;
  duration_seconds?: number;
  approval_status: string;
}

export interface CharacterRecord {
  character_id: string;
  display_name: string;
  species: string;
  character_category: string;
  rig_type: string;
  personality: string;
  theme_id: string;
  asset_path: string;
  width: number;
  height: number;
  supported_emotions: string[];
  supported_animations: string[];
  en_voice_profile_id: string | null;
  te_voice_profile_id: string | null;
  approval_status: string;
  version: number;
  source_attribution: string;
  expressions: CharacterExpression[];
  animations: CharacterAnimation[];
}

export interface BackgroundRecord {
  background_id: string;
  theme_id: string;
  display_name: string;
  location_type: string;
  scene_description: string;
  time_of_day: string;
  lighting: string;
  weather: string;
  width: number;
  height: number;
  ground_alignment_y: number;
  asset_path: string;
  approval_status: string;
  version: number;
  source_attribution: string;
  licensing_info: string;
}

export interface VoiceProfileRecord {
  voice_profile_id: string;
  theme_id: string;
  character_id: string | null;
  role: string;
  language: string;
  voice_id: string;
  voice_provider: string;
  voice_personality: string;
  supported_emotions: string[];
  supported_models: string[];
  preview_audio_path: string | null;
  sample_available: boolean;
  sample_url: string | null;
  voice_approval_status: string;
  version: number;
  is_active: number;
}

export interface ThemeRecord {
  theme_id: string;
  theme_name: string;
  description: string;
  target_audience: string;
  minimum_age: number;
  maximum_age: number;
  target_duration_seconds: number;
  maximum_duration_seconds: number;
  version: string;
}

export interface StoryRecord {
  story_id: string;
  title: string;
  origin_type: string;
  original_script: string;
  script_checksum_sha256: string | null;
  language: "en" | "te";
  moral: string;
  genre: string;
  target_audience: string;
  minimum_age: number;
  maximum_age: number;
  theme_id: string;
  target_duration_seconds: number;
  maximum_duration_seconds: number;
  estimated_duration_seconds: number | null;
  actual_duration_seconds: number | null;
  required_characters: string[];
  required_environments: string[];
  required_props: string[];
  story_version: number;
  review_status: string;
  created_at: string;
  updated_at: string;
}

export interface DialogueProfileReport {
  target_audience: string;
  dialogue_turns: number;
  narration_turns: number;
  total_turns: number;
  dialogue_ratio: number;
  min_dialogue_ratio: number;
  dialogue_duration_seconds: number;
  estimated_duration_seconds: number;
  target_duration_range_seconds: [number, number];
  hard_max_duration_seconds: number;
  principal_characters_count: number;
  max_principal_characters: number;
  scenes_count: number;
  recommended_scenes_range: [number, number];
  disallowed_actions: Array<{
    scene_id: string;
    turn_id: string;
    speaker_id: string;
    action: string;
  }>;
  unsupported_actions: Array<Record<string, unknown>>;
  excessive_prop_scenes: string[];
  within_hard_duration_cap: boolean;
  simple_actions_only: boolean;
  meets_all_guidelines: boolean;
  recommendations: string[];
}

export interface BlueprintTurn {
  turn_id: string;
  speaker_id: string;
  speaker_display_name?: string;
  narration_or_dialogue: "narration" | "dialogue";
  text: string;
  emotion: string;
  action: string;
  estimated_duration_seconds: number;
}

export interface BlueprintScene {
  scene_id: string;
  scene_number: number;
  scene_title: string;
  background_id?: string;
  background_status?: string;
  lighting_preset?: string;
  participants?: Array<{
    character_id: string;
    x?: number;
    y?: number;
    initial_facing?: string;
  }>;
  props: Array<Record<string, unknown>>;
  estimated_duration_seconds: number;
  turns: BlueprintTurn[];
}

export interface ResolvedSceneSummary {
  scene_id: string;
  scene_number: number;
  scene_title: string;
  selected_background?: {
    background_id: string;
    asset_path?: string;
    preview_path?: string;
    approval_status?: string;
    narrative_reason?: string;
    selection_reason?: string;
  };
  character_positions?: Record<string, Record<string, unknown>>;
  necessary_props?: Array<Record<string, unknown>>;
}

export interface StoryApprovalCheck {
  approved: boolean;
  status: string;
  reason?: string;
  record?: {
    story_id: string;
    stage_status: string;
    reviewer: string;
    reviewed_at: string;
    comments: string;
    script_checksum: string;
  };
}

export interface MissingAssetsReport {
  missing_characters: string[];
  missing_backgrounds: string[];
  missing_props: string[];
  missing_voices: string[];
  unsupported_actions: Array<{
    character_id: string;
    action: string;
    scene_id?: string;
  }>;
  has_missing_assets: boolean;
}

export interface StoryboardResponse {
  story_id: string;
  title: string;
  language: "en" | "te";
  theme_id?: string;
  story_version?: number;
  review_status?: string;
  target_duration_seconds?: number;
  original_script?: string;
  blueprint_id: string;
  script_checksum: string;
  script_approval?: StoryApprovalCheck;
  moral: string;
  scenes: BlueprintScene[];
  resolved_scenes: ResolvedSceneSummary[];
  selected_assets: {
    characters: Record<string, Record<string, unknown>>;
    backgrounds: Record<string, Record<string, unknown>>;
    props: Record<string, Record<string, unknown>>;
    voices: Record<string, Record<string, unknown>>;
  };
  missing_assets_report: MissingAssetsReport;
  pending_approvals: Array<{
    asset_type: string;
    asset_id: string;
    status: string;
    reason: string;
  }>;
  dialogue_profile_report: DialogueProfileReport;
}

export interface PreflightBlocker {
  asset_type: string;
  asset_id?: string;
  reason: string;
}

export interface QuotaModelStatus {
  model_id: string;
  enabled: boolean;
  rpm_limit: number;
  tpm_limit: number;
  rpd_limit: number;
  headroom_rpd: number;
  effective_rpd_limit: number;
  min_interval_seconds: number;
  local_requests_today: number;
  local_succeeded_today: number;
  local_estimated_remaining_rpd: number;
  rolling_rpm_used: number;
  rolling_tpm_used: number;
  provider_daily_exhausted: boolean;
  provider_cooldown_active: boolean;
  next_eligible_retry_iso: string | null;
  last_error_category: string | null;
  last_error_message: string | null;
  availability_source: string;
}

export interface QuotaStatusResponse {
  quota_day_pt: string;
  quota_timezone: string;
  next_daily_reset_utc: string;
  notice: string;
  models: Record<string, QuotaModelStatus>;
}

export interface QuotaCharacterAllocationDetail {
  speaker_id: string;
  voice_profile_id?: string;
  voice_id: string;
  assigned_model: string | null;
  compatible_models: string[];
  total_turns: number;
  cache_hits: number;
  cache_misses: number;
  requests_required: number;
  pinned_from_checkpoint?: boolean;
  supports_speech_metadata?: boolean;
}

export interface QuotaModelSummaryRow {
  model_id: string;
  assigned_speakers: string[];
  requests_required: number;
  rpm_limit: number;
  tpm_limit: number;
  rpd_limit: number;
  local_requests_today: number;
  local_estimated_remaining_rpd: number;
  retry_headroom_after_run?: number;
}

export interface QuotaAllocationSummary {
  per_character: Record<string, string>;
  character_details: Record<string, QuotaCharacterAllocationDetail>;
  per_model_summary: QuotaModelSummaryRow[];
  total_requests_required: number;
  feasible_in_current_window: boolean;
  warnings: string[];
}

export interface QuotaReport extends QuotaStatusResponse {
  allocation: QuotaAllocationSummary;
  allow_mid_episode_fallback: boolean;
}

export interface JobQuotaState {
  allocation: Record<string, string>;
  completed_turns_count: number;
  total_turns_count: number;
  completed_turn_ids: string[];
  remaining_turn_ids: string[];
  blocked_model_id: string | null;
  quota_category: string | null;
  next_eligible_retry_iso: string | null;
  pause_reason: string | null;
  updated_at: string;
}

export interface PreflightResponse {
  story_id: string;
  story_version: number;
  language: "en" | "te";
  mode: GenerationMode;
  audio_mode: AudioMode;
  script_checksum: string;
  ready_to_generate: boolean;
  blocked_status: string | null;
  blockers: PreflightBlocker[];
  dialogue_turns_count: number;
  audio_cache_coverage: {
    cached_hits: number;
    cache_misses: number;
    misses_by_speaker?: Record<string, number>;
  };
  recommended_per_job_api_budget: number;
  effective_per_job_api_budget: number;
  missing_assets_report: MissingAssetsReport;
  pending_approvals: Array<{
    asset_type: string;
    asset_id: string;
    status: string;
    reason: string;
  }>;
  quota_report?: QuotaReport;
  blueprint_id: string;
}

export interface GenerationJobEvent {
  event_id: number;
  job_id: string;
  stage: string;
  status: string;
  progress_percent: number;
  message: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface GenerationJobRecord {
  job_id: string;
  story_id: string;
  story_version: number;
  script_checksum_sha256: string;
  language: "en" | "te";
  mode: GenerationMode;
  audio_mode: AudioMode;
  api_authorized: boolean;
  max_api_budget: number;
  api_attempts_used: number;
  status:
    | "queued"
    | "running"
    | "quota_wait"
    | "pending_human_approval"
    | "blocked_missing_assets"
    | "failed"
    | "completed"
    | "cancelled";
  current_stage: string;
  progress_percent: number;
  is_test_only: boolean;
  error_details: string | null;
  video_export_id: string | null;
  output_file_path: string | null;
  output_dir: string;
  checkpoint_path: string | null;
  quota_state?: JobQuotaState | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
  events?: GenerationJobEvent[];
}

export interface VideoExportRecord {
  video_id: string;
  export_id: string;
  project_id: string;
  story_id: string;
  title: string;
  language: string;
  resolution: string;
  fps: number;
  output_path: string;
  file_exists: boolean;
  duration_seconds: number;
  checksum_sha256: string;
  export_status: string;
  review_status: string;
  is_test_only: boolean;
  audio_source: string | null;
  job_id: string | null;
  stream_url: string;
  thumbnail_url: string;
  download_url: string;
  created_at: string;
  updated_at: string;
}
