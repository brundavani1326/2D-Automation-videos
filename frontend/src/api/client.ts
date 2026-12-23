import type {
  AssetInventoryResponse,
  BackgroundRecord,
  CharacterRecord,
  DashboardResponse,
  GenerationJobRecord,
  HealthResponse,
  MagnificCapabilities,
  PreflightResponse,
  QuotaStatusResponse,
  ReviewStatus,
  ScriptStageStatus,
  StoryboardResponse,
  StoryRecord,
  ThemeRecord,
  VideoExportRecord,
  VoiceProfileRecord,
} from "../types/api";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(message: string, status: number, detail: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    throw new ApiError(
      err instanceof Error
        ? `Backend unreachable (${err.message}). Verify FastAPI server is running on 127.0.0.1:8000.`
        : "Backend unreachable on 127.0.0.1:8000.",
      0,
      null,
    );
  }

  let data: unknown = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    const detail =
      typeof data === "object" && data !== null && "detail" in data
        ? (data as { detail: unknown }).detail
        : data;
    const msg =
      typeof detail === "string"
        ? detail
        : typeof detail === "object" && detail !== null && "message" in detail
          ? String((detail as { message: unknown }).message)
          : `API error (${response.status})`;
    throw new ApiError(msg, response.status, detail);
  }

  return data as T;
}

export const mediaUrls = {
  assetPreview: (relativePath: string) =>
    `/api/assets/media?path=${encodeURIComponent(relativePath)}`,
  voiceSample: (voiceProfileId: string) =>
    `/api/assets/voices/${encodeURIComponent(voiceProfileId)}/sample`,
  videoStream: (videoId: string) =>
    `/api/videos/${encodeURIComponent(videoId)}/stream`,
  videoThumbnail: (videoId: string) =>
    `/api/videos/${encodeURIComponent(videoId)}/thumbnail`,
  videoDownload: (videoId: string) =>
    `/api/videos/${encodeURIComponent(videoId)}/download`,
};

export const storytoonApi = {
  getHealth: () => requestJson<HealthResponse>("/api/health"),
  getDashboard: () => requestJson<DashboardResponse>("/api/dashboard"),
  getAssetsInventory: () => requestJson<AssetInventoryResponse>("/api/assets"),
  getCharacters: (approvalStatus?: string) => {
    const q = approvalStatus
      ? `?approval_status=${encodeURIComponent(approvalStatus)}`
      : "";
    return requestJson<{ count: number; characters: CharacterRecord[] }>(
      `/api/assets/characters${q}`,
    );
  },
  getBackgrounds: (approvalStatus?: string) => {
    const q = approvalStatus
      ? `?approval_status=${encodeURIComponent(approvalStatus)}`
      : "";
    return requestJson<{ count: number; backgrounds: BackgroundRecord[] }>(
      `/api/assets/backgrounds${q}`,
    );
  },
  getVoices: (language?: string) => {
    const q = language ? `?language=${encodeURIComponent(language)}` : "";
    return requestJson<{
      count: number;
      provider: string;
      voices: VoiceProfileRecord[];
    }>(`/api/assets/voices${q}`);
  },
  getThemes: () =>
    requestJson<{ count: number; themes: ThemeRecord[] }>("/api/assets/themes"),
  reviewAsset: (payload: {
    asset_type: string;
    asset_id: string;
    review_status: ReviewStatus;
    reviewer: string;
    comments: string;
    confirm_human_review: boolean;
  }) =>
    requestJson<{ ok: boolean; record: Record<string, unknown> }>(
      "/api/assets/review",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),
  getMagnificCapabilities: () =>
    requestJson<MagnificCapabilities>("/api/assets/magnific"),
  importMagnificManifest: (
    payload: {
      asset_kind: "background" | "character" | "prop";
      asset_id: string;
      display_name: string;
      theme_id: string;
      relative_asset_path: string;
      location_type: string;
      scene_description: string;
      width: number;
      height: number;
      ground_alignment_y: number;
      source_prompt_notes: string;
      licensing_info: string;
    },
    register: boolean,
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/assets/magnific/import-manifest?register=${register ? "true" : "false"}`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),
  uploadMagnificFile: (payload: {
    asset_kind: "background" | "character" | "prop";
    asset_id: string;
    display_name: string;
    theme_id: string;
    filename: string;
    content_base64: string;
    location_type: string;
    scene_description: string;
    ground_alignment_y: number;
    source_prompt_notes: string;
    licensing_info: string;
    register_asset: boolean;
  }) =>
    requestJson<Record<string, unknown>>("/api/assets/magnific/upload", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listStories: () =>
    requestJson<{ count: number; stories: StoryRecord[] }>("/api/stories"),
  getStory: (storyId: string) =>
    requestJson<{
      story: StoryRecord;
      latest_blueprint_id: string | null;
      dialogue_profile_report: Record<string, unknown> | null;
      asset_readiness: Record<string, unknown> | null;
    }>(`/api/stories/${encodeURIComponent(storyId)}`),
  createOrUpdateStory: (payload: {
    story_id?: string;
    title: string;
    story_text: string;
    moral: string;
    language: "en" | "te";
    theme_id: string;
    target_duration_seconds: number;
    auto_analyze: boolean;
  }) =>
    requestJson<{ story: StoryRecord; analysis: Record<string, unknown> | null }>(
      "/api/stories",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),
  analyzeStory: (
    storyId: string,
    payload: {
      analysis_mode: "deterministic" | "gemini_live";
      api_authorized: boolean;
      consolidate_backgrounds: boolean;
      prune_unnecessary_props: boolean;
      force_reanalyze: boolean;
    },
  ) =>
    requestJson<Record<string, unknown>>(
      `/api/stories/${encodeURIComponent(storyId)}/analyze`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),
  getStoryboard: (storyId: string) =>
    requestJson<StoryboardResponse>(
      `/api/stories/${encodeURIComponent(storyId)}/storyboard`,
    ),
  approveStory: (
    storyId: string,
    payload: {
      stage_status: ScriptStageStatus;
      reviewer: string;
      script_checksum: string;
      comments: string;
      script_version: number;
      confirm_human_review: boolean;
    },
  ) =>
    requestJson<{ ok: boolean; record: Record<string, unknown> }>(
      `/api/stories/${encodeURIComponent(storyId)}/approve`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),

  getQuotaStatus: (headroomRpd = 0) =>
    requestJson<QuotaStatusResponse>(
      `/api/generation/quota?headroom_rpd=${encodeURIComponent(String(headroomRpd))}`,
    ),
  runPreflight: (payload: {
    story_id: string;
    language: "en" | "te";
    mode: "review" | "production" | "test_fixture";
    audio_mode: "cached_only" | "offline_fixture" | "authorized_live" | "production";
    api_authorized: boolean;
    max_api_budget?: number;
    allow_mid_episode_fallback?: boolean;
    headroom_rpd?: number;
  }) =>
    requestJson<PreflightResponse>("/api/generation/preflight", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createGenerationJob: (payload: {
    story_id: string;
    language: "en" | "te";
    mode: "review" | "production" | "test_fixture";
    audio_mode: "cached_only" | "offline_fixture" | "authorized_live" | "production";
    api_authorized: boolean;
    max_api_budget?: number;
    allow_mid_episode_fallback?: boolean;
    headroom_rpd?: number;
    workers: number;
    max_frames?: number;
  }) =>
    requestJson<GenerationJobRecord>("/api/generation/jobs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listGenerationJobs: () =>
    requestJson<{ count: number; jobs: GenerationJobRecord[] }>(
      "/api/generation/jobs",
    ),
  getGenerationJob: (jobId: string) =>
    requestJson<GenerationJobRecord>(
      `/api/generation/jobs/${encodeURIComponent(jobId)}`,
    ),
  resumeGenerationJob: (
    jobId: string,
    payload?: { api_authorized: boolean; max_api_budget?: number },
  ) =>
    requestJson<GenerationJobRecord>(
      `/api/generation/jobs/${encodeURIComponent(jobId)}/resume`,
      {
        method: "POST",
        body: payload ? JSON.stringify(payload) : undefined,
      },
    ),
  cancelGenerationJob: (jobId: string) =>
    requestJson<GenerationJobRecord>(
      `/api/generation/jobs/${encodeURIComponent(jobId)}/cancel`,
      { method: "POST" },
    ),

  listVideos: (filters?: { language?: string; test_only?: boolean }) => {
    const params = new URLSearchParams();
    if (filters?.language) params.set("language", filters.language);
    if (typeof filters?.test_only === "boolean") {
      params.set("test_only", String(filters.test_only));
    }
    const qs = params.toString();
    return requestJson<{ count: number; videos: VideoExportRecord[] }>(
      `/api/videos${qs ? `?${qs}` : ""}`,
    );
  },
  getVideo: (videoId: string) =>
    requestJson<VideoExportRecord>(`/api/videos/${encodeURIComponent(videoId)}`),
};
