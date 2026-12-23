import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Cpu,
  Play,
  RotateCcw,
  Square,
  ShieldAlert,
  CheckCircle2,
  Film,
  RefreshCw,
} from "lucide-react";
import { ApiError, storytoonApi } from "../api/client";
import { useToast } from "../components/ToastProvider";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { ErrorAlert } from "../components/ErrorAlert";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState } from "../components/EmptyState";
import { formatShortDate } from "../utils/format";
import type { AudioMode, GenerationMode, PreflightResponse } from "../types/api";

export function GenerationStudioPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { notify } = useToast();

  const storiesQuery = useQuery({
    queryKey: ["stories"],
    queryFn: storytoonApi.listStories,
  });
  const jobsQuery = useQuery({
    queryKey: ["jobs"],
    queryFn: storytoonApi.listGenerationJobs,
    refetchInterval: 2500,
  });
  const quotaQuery = useQuery({
    queryKey: ["quotaStatus"],
    queryFn: () => storytoonApi.getQuotaStatus(),
    refetchInterval: 5000,
  });

  const stories = storiesQuery.data?.stories ?? [];
  const jobs = jobsQuery.data?.jobs ?? [];

  const urlStoryId = searchParams.get("storyId") || "";
  const [selectedStoryId, setSelectedStoryId] = useState<string>(urlStoryId);
  useEffect(() => {
    if (urlStoryId && urlStoryId !== selectedStoryId) {
      setSelectedStoryId(urlStoryId);
    }
  }, [urlStoryId]);

  const effectiveStoryId =
    selectedStoryId || (stories.length > 0 ? stories[0].story_id : "");

  const selectedStoryObj = useMemo(
    () => stories.find((s) => s.story_id === effectiveStoryId) || null,
    [stories, effectiveStoryId],
  );

  const [language, setLanguage] = useState<"en" | "te">(
    selectedStoryObj?.language ?? "en",
  );
  useEffect(() => {
    if (selectedStoryObj) {
      setLanguage(selectedStoryObj.language);
      setPreflight(null);
    }
  }, [selectedStoryObj?.story_id, selectedStoryObj?.language]);
  const [mode, setMode] = useState<GenerationMode>("review");
  const [audioMode, setAudioMode] = useState<AudioMode>("cached_only");
  const [apiAuthorized, setApiAuthorized] = useState(false);
  const [allowMidEpisodeFallback, setAllowMidEpisodeFallback] = useState(false);
  const [maxBudget, setMaxBudget] = useState<number>(62);
  const [maxFrames, setMaxFrames] = useState<string>("");
  const [preflight, setPreflight] = useState<PreflightResponse | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const activeSelectedJobId =
    searchParams.get("jobId") || (jobs.length > 0 ? jobs[0].job_id : "");

  const jobDetailQuery = useQuery({
    queryKey: ["jobDetail", activeSelectedJobId],
    queryFn: () => storytoonApi.getGenerationJob(activeSelectedJobId),
    enabled: Boolean(activeSelectedJobId),
    refetchInterval: (query) => {
      const st = query.state.data?.status;
      return st === "queued" || st === "running" ? 1500 : false;
    },
  });

  const preflightMutation = useMutation({
    mutationFn: () =>
      storytoonApi.runPreflight({
        story_id: effectiveStoryId,
        language,
        mode,
        audio_mode: audioMode,
        api_authorized: apiAuthorized,
        max_api_budget: maxBudget,
        allow_mid_episode_fallback: allowMidEpisodeFallback,
      }),
    onSuccess: (res) => {
      setActionError(null);
      setPreflight(res);
      queryClient.invalidateQueries({ queryKey: ["quotaStatus"] });
      notify(
        res.ready_to_generate ? "success" : "info",
        res.ready_to_generate ? "Preflight passed" : "Preflight found blockers",
        res.ready_to_generate
          ? `Ready to generate (${res.dialogue_turns_count} dialogue turns).`
          : `${res.blockers.length} blocker(s) identified by backend.`,
      );
    },
    onError: (err) => {
      const msg = err instanceof Error ? err.message : "Preflight failed.";
      setActionError(msg);
      notify("error", "Preflight error", msg);
    },
  });

  const createJobMutation = useMutation({
    mutationFn: () =>
      storytoonApi.createGenerationJob({
        story_id: effectiveStoryId,
        language,
        mode,
        audio_mode: audioMode,
        api_authorized: apiAuthorized,
        max_api_budget: maxBudget,
        allow_mid_episode_fallback: allowMidEpisodeFallback,
        workers: 1,
        max_frames: maxFrames.trim() ? Number(maxFrames) : undefined,
      }),
    onSuccess: (job) => {
      setActionError(null);
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["quotaStatus"] });
      setSearchParams({ storyId: effectiveStoryId, jobId: job.job_id });
      notify(
        job.status === "queued" || job.status === "running" ? "success" : "info",
        `Job ${job.job_id} (${job.status})`,
        job.error_details || "Persisted in SQLite job queue.",
      );
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 409 && typeof err.detail === "object" && err.detail !== null && "existing_job_id" in err.detail) {
        const existingId = String((err.detail as { existing_job_id: string }).existing_job_id);
        setSearchParams({ storyId: effectiveStoryId, jobId: existingId });
        setActionError(`Duplicate job prevented — active job ${existingId} is already running/queued.`);
        notify("info", "Focused active job", existingId);
        return;
      }
      const msg = err instanceof Error ? err.message : "Failed to create job.";
      setActionError(msg);
      notify("error", "Job creation rejected", msg);
    },
  });

  const cancelMutation = useMutation({
    mutationFn: (jobId: string) => storytoonApi.cancelGenerationJob(jobId),
    onSuccess: (job) => {
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
      queryClient.invalidateQueries({ queryKey: ["jobDetail", job.job_id] });
      notify("info", "Cancellation recorded", `Job ${job.job_id}: ${job.status}`);
    },
    onError: (err) => {
      notify("error", "Cancel failed", err instanceof Error ? err.message : "Unable to cancel job.");
    },
  });

  const resumeMutation = useMutation({
    mutationFn: (jobId: string) =>
      storytoonApi.resumeGenerationJob(jobId, {
        api_authorized: apiAuthorized,
        max_api_budget: maxBudget,
      }),
    onSuccess: (job) => {
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
      queryClient.invalidateQueries({ queryKey: ["jobDetail", job.job_id] });
      notify("success", "Job resume evaluated", `Job ${job.job_id}: ${job.status}`);
    },
    onError: (err) => {
      notify("error", "Resume rejected", err instanceof Error ? err.message : "Unable to resume job.");
    },
  });

  const hasDuplicateActive = jobs.some(
    (j) =>
      j.story_id === effectiveStoryId &&
      j.language === language &&
      j.mode === mode &&
      (j.status === "queued" || j.status === "running"),
  );

  if (storiesQuery.isLoading || jobsQuery.isLoading) {
    return <LoadingSkeleton cards={2} rows={4} />;
  }

  const selectedJob = jobDetailQuery.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-[#F8FAFC]">Generation Studio</h1>
        <p className="mt-1 text-sm text-[#94A3B8]">
          Run authoritative backend preflight validation, launch isolated 1920x1080 render jobs, monitor real SQLite pipeline events, and resume or cancel safely.
        </p>
      </div>

      {actionError ? <ErrorAlert title="Pipeline Notice" message={actionError} /> : null}

      {/* Job Configuration & Preflight */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5 space-y-4 lg:col-span-5">
          <div className="flex items-center gap-2">
            <Cpu className="h-5 w-5 text-[#8B5CF6]" />
            <h2 className="text-base font-semibold text-[#F8FAFC]">
              Configure Generation Run
            </h2>
          </div>

          <div>
            <label htmlFor="gen-story" className="block text-xs text-[#94A3B8]">
              Story
            </label>
            <select
              id="gen-story"
              value={effectiveStoryId}
              onChange={(e) => {
                const nextId = e.target.value;
                setSelectedStoryId(nextId);
                const found = stories.find((s) => s.story_id === nextId);
                if (found) setLanguage(found.language);
                setPreflight(null);
              }}
              className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
            >
              {stories.map((st) => (
                <option key={st.story_id} value={st.story_id}>
                  {st.title} ({st.language.toUpperCase()})
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="gen-lang" className="block text-xs text-[#94A3B8]">
                Language
              </label>
              <select
                id="gen-lang"
                value={language}
                onChange={(e) => {
                  setLanguage(e.target.value as "en" | "te");
                  setPreflight(null);
                }}
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
              >
                <option
                  value="en"
                  disabled={Boolean(selectedStoryObj && selectedStoryObj.language !== "en")}
                >
                  English (en)
                </option>
                <option
                  value="te"
                  disabled={Boolean(selectedStoryObj && selectedStoryObj.language !== "te")}
                >
                  Telugu (te)
                </option>
              </select>
              {selectedStoryObj ? (
                <p className="mt-1 text-[11px] text-[#94A3B8]">
                  Story language: {selectedStoryObj.language.toUpperCase()}
                </p>
              ) : null}
            </div>
            <div>
              <label htmlFor="gen-mode" className="block text-xs text-[#94A3B8]">
                Export Mode
              </label>
              <select
                id="gen-mode"
                value={mode}
                onChange={(e) => {
                  const m = e.target.value as GenerationMode;
                  setMode(m);
                  if (m === "test_fixture") setAudioMode("offline_fixture");
                  if (m === "production" && audioMode === "offline_fixture") {
                    setAudioMode("cached_only");
                  }
                  setPreflight(null);
                }}
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
              >
                <option value="review">Review Preview (review_only)</option>
                <option value="production">Production (strict approvals)</option>
                <option value="test_fixture">Technical Test Fixture (test_only)</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="gen-audio" className="block text-xs text-[#94A3B8]">
                Audio Policy
              </label>
              <select
                id="gen-audio"
                value={audioMode}
                onChange={(e) => {
                  setAudioMode(e.target.value as AudioMode);
                  setPreflight(null);
                }}
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
              >
                <option value="cached_only">Cached Gemini Audio Only</option>
                <option value="offline_fixture">Offline Test Fixture (non-prod)</option>
                <option value="authorized_live">Authorized Live Gemini TTS (Review)</option>
                <option value="production">Production Gemini TTS</option>
              </select>
              <p className="mt-1 text-[11px] text-[#94A3B8]">
                {audioMode === "cached_only"
                  ? "Cached only: never calls Gemini API; blocks if any line is uncached."
                  : audioMode === "authorized_live"
                    ? "Review live TTS: generates missing lines when explicitly authorized."
                    : audioMode === "production"
                      ? "Production TTS: requires full human approvals + cache or authorized live TTS."
                      : "Technical test fixture only (not for real cartoons)."}
              </p>
            </div>
            <div>
              <label htmlFor="gen-frames" className="block text-xs text-[#94A3B8]">
                Optional Frame Cap (min 15)
              </label>
              <input
                id="gen-frames"
                type="number"
                min={15}
                max={9000}
                value={maxFrames}
                onChange={(e) => setMaxFrames(e.target.value)}
                placeholder="Full duration"
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
              />
            </div>
          </div>

          <div className="rounded-xl border border-[#2B2B42] bg-[#0D0D17] p-3 space-y-2.5 text-xs">
            <label className="flex items-center gap-2 text-[#F8FAFC]">
              <input
                type="checkbox"
                checked={apiAuthorized}
                disabled={audioMode === "cached_only" || audioMode === "offline_fixture"}
                onChange={(e) => setApiAuthorized(e.target.checked)}
                className="accent-[#8B5CF6] disabled:opacity-50"
              />
              <span className={audioMode === "cached_only" ? "text-[#94A3B8]" : ""}>
                Explicitly authorize live Gemini TTS requests (if cache misses)
              </span>
            </label>
            <label className="flex items-center gap-2 text-[#F8FAFC]">
              <input
                type="checkbox"
                checked={allowMidEpisodeFallback}
                disabled={audioMode === "cached_only" || audioMode === "offline_fixture"}
                onChange={(e) => {
                  setAllowMidEpisodeFallback(e.target.checked);
                  setPreflight(null);
                }}
                className="accent-[#22D3EE] disabled:opacity-50"
              />
              <span className={audioMode === "cached_only" ? "text-[#94A3B8]" : ""}>
                Allow compatible fallback model on daily exhaustion (else pause for voice consistency)
              </span>
            </label>
            <div className="flex items-center justify-between gap-2">
              <span className="text-[#94A3B8]">Per-Job API Attempt Budget</span>
              <input
                type="number"
                min={0}
                max={250}
                value={maxBudget}
                onChange={(e) => setMaxBudget(Number(e.target.value))}
                className="w-24 rounded-lg border border-[#2B2B42] bg-[#171725] px-2.5 py-1 text-right font-mono text-xs text-[#22D3EE]"
              />
            </div>
          </div>

          <div className="flex flex-wrap gap-3 pt-1">
            <button
              type="button"
              disabled={!effectiveStoryId || preflightMutation.isPending}
              onClick={() => preflightMutation.mutate()}
              className="flex-1 rounded-xl border border-[#2B2B42] bg-[#202032] px-4 py-2.5 text-xs font-semibold text-[#F8FAFC] hover:border-[#22D3EE] disabled:opacity-50"
            >
              {preflightMutation.isPending ? "Checking..." : "Run Preflight"}
            </button>
            <button
              type="button"
              disabled={
                !effectiveStoryId ||
                createJobMutation.isPending ||
                hasDuplicateActive
              }
              onClick={() => createJobMutation.mutate()}
              className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-[#8B5CF6] px-4 py-2.5 text-xs font-semibold text-white shadow-glow hover:bg-[#7C3AED] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {hasDuplicateActive
                ? "Job Already Active"
                : createJobMutation.isPending
                  ? "Submitting..."
                  : "Queue Cartoon Job"}
            </button>
          </div>
        </section>

        {/* Preflight Readout & Selected Job Inspector */}
        <section className="space-y-5 lg:col-span-7">
          {preflight ? (
            <div className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  {preflight.ready_to_generate ? (
                    <CheckCircle2 className="h-5 w-5 text-[#22C55E]" />
                  ) : (
                    <ShieldAlert className="h-5 w-5 text-[#FBBF24]" />
                  )}
                  <h2 className="text-sm font-semibold text-[#F8FAFC]">
                    Preflight Result: {preflight.ready_to_generate ? "Ready to Execute" : `Blocked (${preflight.blocked_status})`}
                  </h2>
                </div>
                <span className="font-mono text-xs text-[#22D3EE]">
                  Cache {preflight.audio_cache_coverage.cached_hits}/
                  {preflight.dialogue_turns_count} • Budget{" "}
                  {preflight.effective_per_job_api_budget} (rec{" "}
                  {preflight.recommended_per_job_api_budget})
                </span>
              </div>

              {preflight.blockers.length > 0 ? (
                <div className="space-y-2">
                  <ul className="space-y-1.5 rounded-xl border border-[#EF4444]/30 bg-[#0D0D17] p-3 text-xs text-[#FCA5A5]">
                    {preflight.blockers.map((b, idx) => (
                      <li key={idx}>• [{b.asset_type}] {b.reason}</li>
                    ))}
                  </ul>
                  {preflight.audio_mode === "cached_only" &&
                  preflight.audio_cache_coverage.cache_misses > 0 ? (
                    <p className="rounded-xl border border-[#22D3EE]/30 bg-[#0D0D17] p-3 text-xs text-[#CBD5E1]">
                      Cached Gemini Audio Only cannot synthesize the{" "}
                      {preflight.audio_cache_coverage.cache_misses} uncached dialogue lines.
                      To generate missing Google Gemini speech for a review preview, select{" "}
                      <span className="font-semibold text-[#22D3EE]">
                        Authorized Live Gemini TTS (Review)
                      </span>{" "}
                      (or{" "}
                      <span className="font-semibold text-[#22D3EE]">
                        Production Gemini TTS
                      </span>{" "}
                      once scripts and assets are approved) and explicitly check live API authorization within your budget.
                    </p>
                  ) : null}
                </div>
              ) : (
                <p className="text-xs text-[#22C55E]">
                  Zero blockers found. All script, asset, audio, and budget checks passed.
                </p>
              )}
            </div>
          ) : null}

          {(() => {
            const quotaData = preflight?.quota_report ?? (quotaQuery.data?.models ? quotaQuery.data : null);
            const modelEntries = quotaData?.models ? Object.values(quotaData.models) : [];
            const allocation = preflight?.quota_report?.allocation ?? null;
            if (modelEntries.length === 0 && !allocation) return null;
            return (
              <div
                data-testid="gemini-quota-panel"
                className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5 space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-[#F8FAFC]">
                      Gemini TTS Quota &amp; Model Allocation
                    </h2>
                    <p className="text-[11px] text-[#94A3B8]">
                      PT Day: {quotaData?.quota_day_pt ?? "—"} • Resets {formatShortDate(quotaData?.next_daily_reset_utc)}
                    </p>
                  </div>
                  {allocation ? (
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                        allocation.feasible_in_current_window
                          ? "bg-[#22C55E]/15 text-[#22C55E]"
                          : "bg-[#FBBF24]/15 text-[#FBBF24]"
                      }`}
                    >
                      {allocation.feasible_in_current_window
                        ? `Plan Fits (${allocation.total_requests_required} req)`
                        : `Partial/Wait (${allocation.total_requests_required} req)`}
                    </span>
                  ) : null}
                </div>

                {quotaData?.notice ? (
                  <p className="rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-[11px] text-[#94A3B8]">
                    {quotaData.notice}
                  </p>
                ) : null}

                {allocation && Object.keys(allocation.character_details).length > 0 ? (
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {Object.values(allocation.character_details).map((ch) => (
                      <div
                        key={ch.speaker_id}
                        className="rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[#F8FAFC] capitalize">
                            {ch.speaker_id} ({ch.voice_id})
                          </span>
                          <span className="font-mono text-[11px] text-[#22D3EE]">
                            {ch.cache_misses} miss / {ch.cache_hits} hit
                          </span>
                        </div>
                        <p className="mt-1 font-mono text-[11px] text-[#94A3B8]">
                          {ch.assigned_model || "No eligible quota model"}
                        </p>
                      </div>
                    ))}
                  </div>
                ) : null}

                {allocation && allocation.warnings.length > 0 ? (
                  <ul className="space-y-1 rounded-xl border border-[#FBBF24]/30 bg-[#FBBF24]/10 p-2.5 text-[11px] text-[#FDE68A]">
                    {allocation.warnings.map((w, i) => (
                      <li key={i}>• {w}</li>
                    ))}
                  </ul>
                ) : null}

                {modelEntries.length > 0 ? (
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {modelEntries.map((m) => (
                      <div
                        key={m.model_id}
                        className="rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-[11px]"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate font-mono font-semibold text-[#F8FAFC]">
                            {m.model_id}
                          </span>
                          <span
                            className={`shrink-0 rounded px-1.5 py-0.5 font-semibold ${
                              m.provider_daily_exhausted
                                ? "bg-[#EF4444]/20 text-[#FCA5A5]"
                                : m.provider_cooldown_active
                                  ? "bg-[#FBBF24]/20 text-[#FDE68A]"
                                  : "bg-[#22C55E]/15 text-[#86EFAC]"
                            }`}
                          >
                            {m.provider_daily_exhausted
                              ? "RPD Exhausted"
                              : m.provider_cooldown_active
                                ? "Cooldown"
                                : `~${m.local_estimated_remaining_rpd}/${m.effective_rpd_limit} RPD`}
                          </span>
                        </div>
                        <p className="mt-1 text-[#94A3B8]">
                          {m.rpm_limit} RPM • {m.tpm_limit} TPM • Local today {m.local_requests_today}
                        </p>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            );
          })()}

          <div className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-[#F8FAFC]">
                Live Job Inspector
              </h2>
              {selectedJob ? (
                <div className="flex items-center gap-2">
                  <StatusBadge status={selectedJob.status} />
                  {selectedJob.is_test_only ? (
                    <StatusBadge status="test_only" />
                  ) : null}
                </div>
              ) : null}
            </div>

            {!selectedJob ? (
              <div className="mt-4">
                <EmptyState
                  icon={Cpu}
                  title="No generation job selected"
                  description="Select a job from the queue below or start a new run to inspect real backend stage progress."
                />
              </div>
            ) : (
              <div className="mt-4 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[#202032] p-3.5 text-xs">
                  <div>
                    <p className="font-mono font-semibold text-[#F8FAFC]">
                      {selectedJob.job_id}
                    </p>
                    <p className="mt-0.5 text-[#94A3B8]">
                      Story: {selectedJob.story_id} ({selectedJob.language.toUpperCase()}) • Mode:{" "}
                      {selectedJob.mode} • Audio: {selectedJob.audio_mode}
                    </p>
                  </div>
                  <div className="text-right font-mono">
                    <p className="text-sm font-bold text-[#22D3EE]">
                      {Math.round(selectedJob.progress_percent)}%
                    </p>
                    <p className="text-[11px] text-[#94A3B8]">
                      API {selectedJob.api_attempts_used}/{selectedJob.max_api_budget} (rem{" "}
                      {Math.max(0, selectedJob.max_api_budget - selectedJob.api_attempts_used)})
                    </p>
                  </div>
                </div>

                <div>
                  <div className="mb-1.5 flex justify-between text-xs text-[#94A3B8]">
                    <span>Stage: {selectedJob.current_stage.replace(/_/g, " ")}</span>
                    <span>Updated {formatShortDate(selectedJob.updated_at)}</span>
                  </div>
                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#0D0D17]">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-[#8B5CF6] to-[#22D3EE] transition-all duration-300"
                      style={{ width: `${Math.min(100, selectedJob.progress_percent)}%` }}
                    />
                  </div>
                </div>

                {selectedJob.error_details ? (
                  <div className="rounded-xl border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-xs text-[#FCA5A5] space-y-1.5">
                    <p>{selectedJob.error_details}</p>
                    {(() => {
                      const jobStory = stories.find((s) => s.story_id === selectedJob.story_id);
                      const langMismatch = Boolean(jobStory && jobStory.language !== selectedJob.language);
                      if (langMismatch || (selectedJob.status === "blocked_missing_assets" && selectedJob.audio_mode === "cached_only")) {
                        return (
                          <p className="text-[11px] text-[#CBD5E1]">
                            Blocked jobs lock their original language ({selectedJob.language.toUpperCase()}) and audio policy ({selectedJob.audio_mode}) and cannot switch on resume. Cancel this job and queue a corrected run (valid checkpoints &amp; cached audio remain intact).
                          </p>
                        );
                      }
                      return null;
                    })()}
                  </div>
                ) : null}

                {selectedJob.quota_state ? (
                  <div
                    data-testid="job-quota-state"
                    className="rounded-xl border border-[#22D3EE]/30 bg-[#0D0D17] p-3 text-xs space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-[#22D3EE]">
                        Dialogue Progress: {selectedJob.quota_state.completed_turns_count}/
                        {selectedJob.quota_state.total_turns_count} cached turns
                      </span>
                      <span className="font-mono text-[11px] text-[#94A3B8]">
                        Remaining turns: {selectedJob.quota_state.remaining_turn_ids.length}
                      </span>
                    </div>
                    {selectedJob.quota_state.blocked_model_id ? (
                      <p className="text-[11px] text-[#FDE68A]">
                        Paused on {selectedJob.quota_state.blocked_model_id} (
                        {selectedJob.quota_state.quota_category || "quota"})
                        {selectedJob.quota_state.next_eligible_retry_iso
                          ? ` • Next eligible retry: ${formatShortDate(selectedJob.quota_state.next_eligible_retry_iso)}`
                          : ""}
                      </p>
                    ) : null}
                    {Object.keys(selectedJob.quota_state.allocation || {}).length > 0 ? (
                      <p className="font-mono text-[11px] text-[#94A3B8]">
                        Locked models:{" "}
                        {Object.entries(selectedJob.quota_state.allocation)
                          .map(([sp, mid]) => `${sp}=${mid}`)
                          .join(" • ")}
                      </p>
                    ) : null}
                  </div>
                ) : null}

                <div className="flex flex-wrap gap-2">
                  {["queued", "running", "quota_wait", "pending_human_approval", "blocked_missing_assets"].includes(
                    selectedJob.status,
                  ) ? (
                    <button
                      type="button"
                      disabled={cancelMutation.isPending}
                      onClick={() => cancelMutation.mutate(selectedJob.job_id)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-[#EF4444]/40 bg-[#EF4444]/15 px-3.5 py-2 text-xs font-semibold text-[#FCA5A5] hover:bg-[#EF4444]/25"
                    >
                      <Square className="h-3.5 w-3.5" />
                      Cancel Job
                    </button>
                  ) : null}

                  {(() => {
                    const jobStory = stories.find((s) => s.story_id === selectedJob.story_id);
                    const langMismatch = Boolean(jobStory && jobStory.language !== selectedJob.language);
                    const canResume =
                      ["failed", "cancelled", "quota_wait", "pending_human_approval", "blocked_missing_assets"].includes(selectedJob.status) &&
                      !langMismatch;
                    return (
                      <>
                        {["failed", "cancelled", "quota_wait", "pending_human_approval", "blocked_missing_assets"].includes(
                          selectedJob.status,
                        ) ? (
                          <button
                            type="button"
                            disabled={resumeMutation.isPending || !canResume}
                            title={
                              langMismatch
                                ? `Cannot resume: job language (${selectedJob.language}) differs from story language (${jobStory?.language}). Cancel and create a corrected job.`
                                : undefined
                            }
                            onClick={() => resumeMutation.mutate(selectedJob.job_id)}
                            className="inline-flex items-center gap-1.5 rounded-xl border border-[#22D3EE]/40 bg-[#22D3EE]/15 px-3.5 py-2 text-xs font-semibold text-[#22D3EE] hover:bg-[#22D3EE]/25 disabled:cursor-not-allowed disabled:opacity-45"
                          >
                            <RotateCcw className="h-3.5 w-3.5" />
                            Resume From Checkpoint
                          </button>
                        ) : null}

                        {["pending_human_approval", "blocked_missing_assets", "failed"].includes(
                          selectedJob.status,
                        ) &&
                        (langMismatch || selectedJob.audio_mode === "cached_only") &&
                        jobStory ? (
                          <button
                            type="button"
                            disabled={cancelMutation.isPending}
                            onClick={async () => {
                              await cancelMutation.mutateAsync(selectedJob.job_id);
                              setSelectedStoryId(jobStory.story_id);
                              setLanguage(jobStory.language);
                              setMode(selectedJob.mode);
                              setAudioMode(
                                selectedJob.mode === "production"
                                  ? "production"
                                  : "authorized_live",
                              );
                              setApiAuthorized(false);
                              setPreflight(null);
                              setSearchParams({ storyId: jobStory.story_id });
                            }}
                            className="inline-flex items-center gap-1.5 rounded-xl border border-[#8B5CF6]/50 bg-[#8B5CF6]/20 px-3.5 py-2 text-xs font-semibold text-[#F8FAFC] hover:bg-[#8B5CF6]/35"
                          >
                            <RefreshCw className="h-3.5 w-3.5" />
                            Cancel &amp; Configure Corrected Job
                          </button>
                        ) : null}
                      </>
                    );
                  })()}

                  {selectedJob.video_export_id ? (
                    <Link
                      to={`/videos?videoId=${encodeURIComponent(selectedJob.video_export_id)}`}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-[#22C55E]/20 px-3.5 py-2 text-xs font-semibold text-[#22C55E] hover:bg-[#22C55E]/30"
                    >
                      <Film className="h-3.5 w-3.5" />
                      Open Exported Video ({selectedJob.video_export_id})
                    </Link>
                  ) : null}
                </div>

                {/* Real Backend Event Log */}
                <div>
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-[#94A3B8]">
                    Pipeline Events ({selectedJob.events?.length ?? 0})
                  </p>
                  <div className="studio-scrollbar max-h-56 space-y-1.5 overflow-y-auto rounded-xl border border-[#2B2B42] bg-[#0D0D17] p-3 text-xs">
                    {(selectedJob.events ?? []).map((ev) => (
                      <div
                        key={ev.event_id}
                        className="flex items-start justify-between gap-3 border-b border-[#2B2B42]/40 pb-1.5 last:border-b-0"
                      >
                        <div>
                          <span className="font-mono text-[#22D3EE]">{ev.stage}</span>
                          <span className="mx-1.5 text-[#94A3B8]">•</span>
                          <span className="text-[#F8FAFC]">{ev.message}</span>
                        </div>
                        <span className="shrink-0 font-mono text-[11px] text-[#94A3B8]">
                          {Math.round(ev.progress_percent)}%
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>
      </div>

      {/* Persistent Jobs Table */}
      <section className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold text-[#F8FAFC]">
            Generation Job History ({jobs.length})
          </h2>
          <button
            type="button"
            onClick={() => jobsQuery.refetch()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#2B2B42] bg-[#202032] px-3 py-1.5 text-xs text-[#F8FAFC]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#2B2B42] text-[#94A3B8]">
                <th className="py-2.5 pr-4">Job ID</th>
                <th className="py-2.5 pr-4">Story</th>
                <th className="py-2.5 pr-4">Mode / Audio</th>
                <th className="py-2.5 pr-4">Stage</th>
                <th className="py-2.5 pr-4">Progress</th>
                <th className="py-2.5 pr-4">Status</th>
                <th className="py-2.5">Updated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#2B2B42]/60">
              {jobs.map((job) => (
                <tr
                  key={job.job_id}
                  onClick={() =>
                    setSearchParams({ storyId: job.story_id, jobId: job.job_id })
                  }
                  className={`cursor-pointer transition hover:bg-[#202032] ${
                    selectedJob?.job_id === job.job_id ? "bg-[#202032]" : ""
                  }`}
                >
                  <td className="py-3 pr-4 font-mono text-[#22D3EE]">{job.job_id}</td>
                  <td className="py-3 pr-4 font-medium text-[#F8FAFC]">
                    {job.story_id} ({job.language.toUpperCase()})
                  </td>
                  <td className="py-3 pr-4 text-[#94A3B8]">
                    {job.mode} / {job.audio_mode}
                  </td>
                  <td className="py-3 pr-4 text-[#94A3B8]">
                    {job.current_stage.replace(/_/g, " ")}
                  </td>
                  <td className="py-3 pr-4 font-mono text-[#F8FAFC]">
                    {Math.round(job.progress_percent)}%
                  </td>
                  <td className="py-3 pr-4">
                    <StatusBadge status={job.status} />
                  </td>
                  <td className="py-3 text-[#94A3B8]">
                    {formatShortDate(job.updated_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
