import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { AppRoutes } from "../App";
import { ToastProvider } from "../components/ToastProvider";

function renderWithRoute(initialRoute = "/") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter
          initialEntries={[initialRoute]}
          future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
        >
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("StoryToon Phase 10B Frontend", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders dashboard using live backend response counts without hardcoded mock numbers", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/health")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              ok: true,
              service: "storytoon-phase10a-backend",
              host: "127.0.0.1",
              port: 8000,
              worker_running: true,
              active_job_id: null,
              database_integrity: "ok",
              live_gemini_calls_during_boot: 0,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/dashboard")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              assets: { total: 74, summary_counts: { approved: 3, pending_review: 71 } },
              stories: { total: 14, approved: 2 },
              videos: { total_exports: 40 },
              generation_jobs_by_status: { completed: 2 },
              worker: { running: true, active_job_id: null },
              gemini: {
                api_key_configured: true,
                text_generation_model: "gemini-2.5-flash",
                primary_tts_model: "gemini-2.5-flash-preview-tts",
                edge_tts_fallback_disabled: true,
                preserved_voices: { narrator: "sulafat", gajju: "achird" },
              },
              magnific_extension: {
                live_image_generation_implemented: false,
                external_api_endpoints_configured: false,
                import_interface_ready: true,
                supported_asset_kinds: ["background", "character", "prop"],
                supported_extensions: [".png", ".jpg", ".jpeg", ".webp", ".svg"],
                default_approval_status: "pending_review",
                note: "Local import only",
              },
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/assets/characters")) {
        return Promise.resolve(new Response(JSON.stringify({ count: 3, characters: [] }), { status: 200 }));
      }
      if (url.includes("/api/assets/backgrounds")) {
        return Promise.resolve(new Response(JSON.stringify({ count: 10, backgrounds: [] }), { status: 200 }));
      }
      if (url.includes("/api/assets/voices")) {
        return Promise.resolve(new Response(JSON.stringify({ count: 8, provider: "google_gemini_tts", voices: [] }), { status: 200 }));
      }
      if (url.includes("/api/generation/jobs")) {
        return Promise.resolve(new Response(JSON.stringify({ count: 0, jobs: [] }), { status: 200 }));
      }
      if (url.includes("/api/videos")) {
        return Promise.resolve(new Response(JSON.stringify({ count: 0, videos: [] }), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
    });

    renderWithRoute("/");

    await waitFor(() => {
      expect(screen.getByText("14")).toBeInTheDocument();
      expect(screen.getByText("40")).toBeInTheDocument();
      expect(screen.getByText("3 / 74")).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalled();
  });

  it("renders Create Cartoon page with English, Telugu, and Bilingual options", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          ok: true,
          count: 1,
          themes: [
            {
              theme_id: "panchatantra_enchanted_forest_v1",
              theme_name: "Panchatantra – Enchanted Indian Forest",
              description: "",
              target_audience: "children_aged_4_to_12",
              minimum_age: 4,
              maximum_age: 12,
              target_duration_seconds: 225,
              maximum_duration_seconds: 300,
              version: "1.0",
            },
          ],
        }),
        { status: 200 },
      ),
    );

    renderWithRoute("/create");
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Create New Cartoon" })).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "English" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Telugu" })).toBeInTheDocument();
    const biBtn = screen.getByRole("button", { name: "Bilingual" });
    expect(biBtn).toBeInTheDocument();
    fireEvent.click(biBtn);
    expect(screen.getByText(/Paired Telugu Script/i)).toBeInTheDocument();
  });

  it("enforces explicit human confirmation before asset approval actions can be clicked", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/health")) {
        return Promise.resolve(new Response(JSON.stringify({ ok: true, service: "storytoon-phase10a-backend", host: "127.0.0.1", port: 8000, worker_running: true, active_job_id: null, database_integrity: "ok", live_gemini_calls_during_boot: 0 }), { status: 200 }));
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            total_assets: 1,
            summary_counts: { pending_review: 1, approved: 0, revision_required: 0, rejected: 0 },
            items: [
              {
                asset_type: "background",
                asset_id: "bamboo_forest_v2",
                display_name: "Bamboo Forest V2",
                version: 2,
                asset_path: "assets/themes/panchatantra/backgrounds/bamboo_forest_v2.svg",
                file_exists: true,
                current_checksum: "abcdef1234567890",
                db_status: "pending_review",
                effective_status: "pending_review",
                ledger_record: null,
              },
            ],
          }),
          { status: 200 },
        ),
      );
    });

    renderWithRoute("/approvals");
    await waitFor(() => {
      expect(screen.getByText("Bamboo Forest V2")).toBeInTheDocument();
    });
    const approveBtn = screen.getByRole("button", { name: "Approve" });
    expect(approveBtn).toBeDisabled();
    const checkbox = screen.getByLabelText(/Confirm explicit human review/i);
    fireEvent.click(checkbox);
    expect(approveBtn).toBeEnabled();
  });

  it("displays useful error alert when backend is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    renderWithRoute("/");
    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
    expect(screen.getByText(/Backend unreachable/i)).toBeInTheDocument();
  });

  it("accepts Telugu title and shows Open Existing Story banner on duplicate 409 conflict", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/assets/themes")) {
        return Promise.resolve(new Response(JSON.stringify({ ok: true, count: 0, themes: [] }), { status: 200 }));
      }
      if (url.includes("/api/stories")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              detail: {
                message: "Duplicate story title detected (matches existing 'river_never_complained_te_video02').",
                existing_story_id: "river_never_complained_te_video02",
                existing_title: "ఎన్నడూ ఫిర్యాదు చేయని నది",
                conflict_field: "title",
              },
            }),
            { status: 409 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    });

    renderWithRoute("/create");
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Create New Cartoon" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Telugu" }));
    fireEvent.change(screen.getByLabelText(/Story Title/i), {
      target: { value: "ఎన్నడూ ఫిర్యాదు చేయని నది" },
    });
    fireEvent.change(screen.getByLabelText(/Telugu Story \/ Script Text/i), {
      target: { value: "## దృశ్యం 1: నది ఒడ్డున\nగజ్జు (happy, walking): శుభోదయం కోకో!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Analyze Story/i }));

    await waitFor(() => {
      expect(screen.getByText(/Matching Existing Story Found/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /Open Existing Story/i })).toBeInTheDocument();
  });

  it("auto-selects Telugu in Generation Studio and explains cached_only blockers cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/stories")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              count: 1,
              stories: [
                {
                  story_id: "river_never_complained_te_video02",
                  title: "The River That Never Complained - Telugu",
                  language: "te",
                  review_status: "script_draft",
                  story_version: 2,
                },
              ],
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/generation/jobs")) {
        return Promise.resolve(new Response(JSON.stringify({ count: 0, jobs: [] }), { status: 200 }));
      }
      if (url.includes("/api/generation/preflight")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              story_id: "river_never_complained_te_video02",
              story_version: 2,
              language: "te",
              mode: "review",
              audio_mode: "cached_only",
              script_checksum: "abc",
              ready_to_generate: false,
              blocked_status: "blocked_missing_assets",
              blockers: [
                {
                  asset_type: "speech_cache",
                  reason: "31 dialogue lines are not cached under audio_mode='cached_only'.",
                },
              ],
              dialogue_turns_count: 31,
              audio_cache_coverage: { cached_hits: 0, cache_misses: 31 },
              recommended_per_job_api_budget: 62,
              effective_per_job_api_budget: 0,
              pending_approvals: [],
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    });

    renderWithRoute("/generation?storyId=river_never_complained_te_video02");
    await waitFor(() => {
      const langSelect = screen.getByLabelText("Language") as HTMLSelectElement;
      expect(langSelect.value).toBe("te");
    });

    fireEvent.click(screen.getByRole("button", { name: "Run Preflight" }));
    await waitFor(() => {
      expect(screen.getByText(/31 uncached dialogue lines/i)).toBeInTheDocument();
    });
  });

  it("displays Gemini TTS quota allocation and quota_wait resume controls in Generation Studio", async () => {
    const quotaModels = {
      "gemini-3.8-flash-tts": {
        model_id: "gemini-3.8-flash-tts",
        enabled: true,
        rpm_limit: 3,
        tpm_limit: 10000,
        rpd_limit: 10,
        headroom_rpd: 0,
        effective_rpd_limit: 10,
        min_interval_seconds: 21,
        local_requests_today: 0,
        local_succeeded_today: 0,
        local_estimated_remaining_rpd: 10,
        rolling_rpm_used: 0,
        rolling_tpm_used: 0,
        provider_daily_exhausted: false,
        provider_cooldown_active: false,
        next_eligible_retry_iso: null,
        last_error_category: null,
        last_error_message: null,
        availability_source: "local_estimate_unconfirmed_remote",
      },
      "gemini-3.8-flash-lite-tts": {
        model_id: "gemini-3.8-flash-lite-tts",
        enabled: true,
        rpm_limit: 3,
        tpm_limit: 10000,
        rpd_limit: 10,
        headroom_rpd: 0,
        effective_rpd_limit: 10,
        min_interval_seconds: 21,
        local_requests_today: 0,
        local_succeeded_today: 0,
        local_estimated_remaining_rpd: 10,
        rolling_rpm_used: 0,
        rolling_tpm_used: 0,
        provider_daily_exhausted: false,
        provider_cooldown_active: false,
        next_eligible_retry_iso: null,
        last_error_category: null,
        last_error_message: null,
        availability_source: "local_estimate_unconfirmed_remote",
      },
      "gemini-3.1-flash-tts-preview": {
        model_id: "gemini-3.1-flash-tts-preview",
        enabled: true,
        rpm_limit: 3,
        tpm_limit: 10000,
        rpd_limit: 10,
        headroom_rpd: 0,
        effective_rpd_limit: 10,
        min_interval_seconds: 21,
        local_requests_today: 0,
        local_succeeded_today: 0,
        local_estimated_remaining_rpd: 10,
        rolling_rpm_used: 0,
        rolling_tpm_used: 0,
        provider_daily_exhausted: false,
        provider_cooldown_active: false,
        next_eligible_retry_iso: null,
        last_error_category: null,
        last_error_message: null,
        availability_source: "local_estimate_unconfirmed_remote",
      },
      "gemini-2.5-flash-preview-tts": {
        model_id: "gemini-2.5-flash-preview-tts",
        enabled: true,
        rpm_limit: 3,
        tpm_limit: 10000,
        rpd_limit: 10,
        headroom_rpd: 0,
        effective_rpd_limit: 10,
        min_interval_seconds: 21,
        local_requests_today: 0,
        local_succeeded_today: 0,
        local_estimated_remaining_rpd: 10,
        rolling_rpm_used: 0,
        rolling_tpm_used: 0,
        provider_daily_exhausted: false,
        provider_cooldown_active: false,
        next_eligible_retry_iso: null,
        last_error_category: null,
        last_error_message: null,
        availability_source: "local_estimate_unconfirmed_remote",
      },
    };

    const quotaWaitJob = {
      job_id: "job_quotawait_01",
      story_id: "river_never_complained_te_video02",
      story_version: 2,
      script_checksum_sha256: "abc123",
      language: "te",
      mode: "review",
      audio_mode: "authorized_live",
      api_authorized: true,
      max_api_budget: 62,
      api_attempts_used: 21,
      status: "quota_wait",
      current_stage: "quota_wait",
      progress_percent: 45,
      is_test_only: false,
      error_details: "Gemini RPD exhausted on gemini-3.8-flash-lite-tts.",
      video_export_id: null,
      output_file_path: null,
      output_dir: "output/jobs/job_quotawait_01",
      checkpoint_path: null,
      quota_state: {
        allocation: {
          narrator: "gemini-3.1-flash-tts-preview",
          gajju_elephant: "gemini-3.8-flash-tts",
          chikki_squirrel: "gemini-3.8-flash-lite-tts",
          koko_monkey: "gemini-2.5-flash-preview-tts",
        },
        completed_turns_count: 20,
        total_turns_count: 31,
        completed_turn_ids: [],
        remaining_turn_ids: ["s4_t1", "s4_t2"],
        blocked_model_id: "gemini-3.8-flash-lite-tts",
        quota_category: "daily_quota_exhausted",
        next_eligible_retry_iso: "2026-12-17T08:00:00+00:00",
        pause_reason: "Paused to preserve voice consistency.",
        updated_at: "2026-12-16T10:00:00+00:00",
      },
      created_at: "2026-12-16T09:50:00+00:00",
      started_at: "2026-12-16T09:50:05+00:00",
      completed_at: null,
      updated_at: "2026-12-16T10:00:00+00:00",
      events: [],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/stories")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              count: 1,
              stories: [
                {
                  story_id: "river_never_complained_te_video02",
                  title: "The River That Never Complained - Telugu",
                  language: "te",
                  review_status: "script_draft",
                  story_version: 2,
                },
              ],
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/generation/quota")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              quota_day_pt: "2026-12-16",
              quota_timezone: "America/Los_Angeles (Pacific Time)",
              next_daily_reset_utc: "2026-12-17T08:00:00+00:00",
              notice: "Local tracked usage cannot confirm remote project quota.",
              models: quotaModels,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/generation/jobs/job_quotawait_01")) {
        return Promise.resolve(new Response(JSON.stringify(quotaWaitJob), { status: 200 }));
      }
      if (url.includes("/api/generation/jobs")) {
        return Promise.resolve(
          new Response(JSON.stringify({ count: 1, jobs: [quotaWaitJob] }), { status: 200 }),
        );
      }
      return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    });

    renderWithRoute("/generation?storyId=river_never_complained_te_video02&jobId=job_quotawait_01");

    await waitFor(() => {
      expect(screen.getByTestId("gemini-quota-panel")).toBeInTheDocument();
      expect(screen.getByTestId("job-quota-state")).toBeInTheDocument();
    });
    expect(screen.getByText(/Dialogue Progress: 20\/31 cached turns/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Resume From Checkpoint/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Cancel Job/i })).toBeInTheDocument();
  });
});
