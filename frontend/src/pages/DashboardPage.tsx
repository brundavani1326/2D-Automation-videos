import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  Film,
  Users,
  Image as ImageIcon,
  Mic,
  ShieldCheck,
  Activity,
  Plus,
  ArrowRight,
  Sparkles,
  CheckCircle2,
  Clock,
} from "lucide-react";
import { mediaUrls, storytoonApi } from "../api/client";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { ErrorAlert } from "../components/ErrorAlert";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState } from "../components/EmptyState";
import { formatDuration, formatShortDate } from "../utils/format";

export function DashboardPage() {
  const navigate = useNavigate();

  const dashQuery = useQuery({
    queryKey: ["dashboard"],
    queryFn: storytoonApi.getDashboard,
    refetchInterval: 10000,
  });
  const charsQuery = useQuery({
    queryKey: ["characters"],
    queryFn: () => storytoonApi.getCharacters(),
  });
  const bgsQuery = useQuery({
    queryKey: ["backgrounds"],
    queryFn: () => storytoonApi.getBackgrounds(),
  });
  const voicesQuery = useQuery({
    queryKey: ["voices"],
    queryFn: () => storytoonApi.getVoices(),
  });
  const jobsQuery = useQuery({
    queryKey: ["jobs"],
    queryFn: storytoonApi.listGenerationJobs,
    refetchInterval: 5000,
  });
  const videosQuery = useQuery({
    queryKey: ["videos"],
    queryFn: () => storytoonApi.listVideos(),
  });

  if (dashQuery.isLoading) {
    return <LoadingSkeleton cards={4} rows={4} />;
  }

  if (dashQuery.isError || !dashQuery.data) {
    return (
      <ErrorAlert
        title="Unable to load studio dashboard"
        message={
          dashQuery.error instanceof Error
            ? dashQuery.error.message
            : "Backend dashboard request failed."
        }
        onRetry={() => dashQuery.refetch()}
      />
    );
  }

  const dash = dashQuery.data;
  const approvedAssets = dash.assets.summary_counts.approved ?? 0;
  const pendingAssets = dash.assets.summary_counts.pending_review ?? 0;
  const allJobs = jobsQuery.data?.jobs ?? [];
  const activeJobs = allJobs.filter((j) =>
    ["queued", "running", "pending_human_approval", "blocked_missing_assets"].includes(
      j.status,
    ),
  );
  const recentVideos = (videosQuery.data?.videos ?? []).slice(0, 4);

  const stats = [
    {
      label: "Total Stories",
      value: dash.stories.total,
      sub: `${dash.stories.approved} approved`,
      icon: BookOpen,
      accent: "text-[#8B5CF6]",
      to: "/storyboard",
    },
    {
      label: "Generated Videos",
      value: dash.videos.total_exports,
      sub: "Verified MP4 exports",
      icon: Film,
      accent: "text-[#22D3EE]",
      to: "/videos",
    },
    {
      label: "Registered Characters",
      value: charsQuery.data?.count ?? "—",
      sub: "Rigged Panchatantra cast",
      icon: Users,
      accent: "text-[#8B5CF6]",
      to: "/characters",
    },
    {
      label: "Available Backgrounds",
      value: bgsQuery.data?.count ?? "—",
      sub: "1920x1080 layered scenes",
      icon: ImageIcon,
      accent: "text-[#22D3EE]",
      to: "/backgrounds",
    },
    {
      label: "Gemini Voice Profiles",
      value: voicesQuery.data?.count ?? "—",
      sub: "English & Telugu active",
      icon: Mic,
      accent: "text-[#8B5CF6]",
      to: "/voices",
    },
    {
      label: "Asset Review Status",
      value: `${approvedAssets} / ${dash.assets.total}`,
      sub: `${pendingAssets} pending review`,
      icon: ShieldCheck,
      accent: approvedAssets > 0 ? "text-[#22C55E]" : "text-[#FBBF24]",
      to: "/approvals",
    },
  ];

  return (
    <div className="space-y-8">
      {/* Studio Hero Banner */}
      <section className="relative overflow-hidden rounded-3xl border border-[#2B2B42] bg-gradient-to-br from-[#171725] via-[#171725] to-[#202032] p-6 sm:p-8">
        <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-2 rounded-full border border-[#8B5CF6]/40 bg-[#8B5CF6]/15 px-3 py-1 text-xs font-medium text-[#C4B5FD]">
              <Sparkles className="h-3.5 w-3.5" />
              <span>StoryToon Automation Studio • Local FastAPI Connected</span>
            </div>
            <h1 className="mt-3 text-2xl font-bold tracking-tight text-[#F8FAFC] sm:text-3xl">
              Turn Children&apos;s Stories into Full HD 2D Cartoons
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-[#94A3B8]">
              Write or upload a story, analyze dialogue &amp; scene pacing, review
              database assets, approve the storyboard, and render Full HD
              English or Telugu MP4 episodes.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => navigate("/create")}
              className="inline-flex items-center gap-2 rounded-xl bg-[#8B5CF6] px-5 py-3 text-sm font-semibold text-white shadow-glow transition hover:bg-[#7C3AED]"
            >
              <Plus className="h-4 w-4" />
              Create New Cartoon
            </button>
            <button
              type="button"
              onClick={() => navigate("/approvals")}
              className="inline-flex items-center gap-2 rounded-xl border border-[#2B2B42] bg-[#202032] px-4 py-3 text-sm font-medium text-[#F8FAFC] transition hover:border-[#8B5CF6]/60"
            >
              <ShieldCheck className="h-4 w-4 text-[#22D3EE]" />
              Review Queue ({pendingAssets})
            </button>
          </div>
        </div>
      </section>

      {/* Real Database Metrics Grid */}
      <section aria-label="Studio metrics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {stats.map((s) => {
          const Icon = s.icon;
          return (
            <Link
              key={s.label}
              to={s.to}
              className="group rounded-2xl border border-[#2B2B42] bg-[#171725] p-5 transition hover:border-[#8B5CF6]/60 hover:bg-[#202032]"
            >
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium uppercase tracking-wider text-[#94A3B8]">
                    {s.label}
                  </p>
                  <p className="mt-2 text-3xl font-bold text-[#F8FAFC]">
                    {s.value}
                  </p>
                  <p className="mt-1 text-xs text-[#94A3B8]">{s.sub}</p>
                </div>
                <div className={`rounded-xl bg-[#202032] p-2.5 ${s.accent}`}>
                  <Icon className="h-5 w-5" />
                </div>
              </div>
            </Link>
          );
        })}
      </section>

      {/* Active Jobs & Engine Capabilities */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <section className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5 lg:col-span-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Activity className="h-5 w-5 text-[#22D3EE]" />
              <h2 className="text-base font-semibold text-[#F8FAFC]">
                Active &amp; Attention Generation Jobs
              </h2>
            </div>
            <Link
              to="/generation"
              className="inline-flex items-center gap-1 text-xs font-medium text-[#22D3EE] hover:underline"
            >
              Generation Studio <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          <div className="mt-4 space-y-3">
            {activeJobs.length === 0 ? (
              <EmptyState
                icon={CheckCircle2}
                title="No active or blocked jobs right now"
                description="Start a preflight check or queue a new generation job from any analyzed storyboard."
                action={
                  <Link
                    to="/generation"
                    className="inline-flex items-center gap-2 rounded-xl bg-[#202032] px-4 py-2 text-xs font-semibold text-[#F8FAFC] hover:bg-[#8B5CF6]/20"
                  >
                    Open Generation Studio
                  </Link>
                }
              />
            ) : (
              activeJobs.slice(0, 5).map((job) => (
                <Link
                  key={job.job_id}
                  to={`/generation?jobId=${encodeURIComponent(job.job_id)}`}
                  className="block rounded-xl border border-[#2B2B42] bg-[#202032] p-4 transition hover:border-[#8B5CF6]/60"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-sm font-semibold text-[#F8FAFC]">
                        {job.story_id} ({job.language.toUpperCase()})
                      </p>
                      <p className="mt-0.5 text-xs text-[#94A3B8]">
                        Stage: {job.current_stage.replace(/_/g, " ")} • Mode:{" "}
                        {job.mode}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={job.status} />
                      <span className="font-mono text-xs text-[#22D3EE]">
                        {Math.round(job.progress_percent)}%
                      </span>
                    </div>
                  </div>
                  <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-[#0D0D17]">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-[#8B5CF6] to-[#22D3EE] transition-all"
                      style={{ width: `${Math.min(100, job.progress_percent)}%` }}
                    />
                  </div>
                </Link>
              ))
            )}
          </div>
        </section>

        <section className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5">
          <h2 className="text-base font-semibold text-[#F8FAFC]">
            Pipeline &amp; AI Configuration
          </h2>
          <dl className="mt-4 space-y-3 text-xs">
            <div className="flex items-center justify-between rounded-xl bg-[#202032] px-3 py-2.5">
              <dt className="text-[#94A3B8]">Background Worker</dt>
              <dd className="font-medium text-[#F8FAFC]">
                {dash.worker.running ? "Running (1 slot)" : "Stopped"}
              </dd>
            </div>
            <div className="flex items-center justify-between rounded-xl bg-[#202032] px-3 py-2.5">
              <dt className="text-[#94A3B8]">Gemini Key Status</dt>
              <dd
                className={`font-medium ${
                  dash.gemini.api_key_configured
                    ? "text-[#22C55E]"
                    : "text-[#FBBF24]"
                }`}
              >
                {dash.gemini.api_key_configured ? "Configured (Backend)" : "Missing"}
              </dd>
            </div>
            <div className="flex items-center justify-between rounded-xl bg-[#202032] px-3 py-2.5">
              <dt className="text-[#94A3B8]">Text Model</dt>
              <dd className="font-mono text-[#22D3EE]">
                {dash.gemini.text_generation_model}
              </dd>
            </div>
            <div className="flex items-center justify-between rounded-xl bg-[#202032] px-3 py-2.5">
              <dt className="text-[#94A3B8]">Primary TTS Model</dt>
              <dd className="font-mono text-[#22D3EE]">
                {dash.gemini.primary_tts_model}
              </dd>
            </div>
            <div className="flex items-center justify-between rounded-xl bg-[#202032] px-3 py-2.5">
              <dt className="text-[#94A3B8]">Edge-TTS Fallback</dt>
              <dd className="font-medium text-[#22C55E]">
                {dash.gemini.edge_tts_fallback_disabled ? "Disabled" : "Enabled"}
              </dd>
            </div>
            <div className="rounded-xl bg-[#202032] px-3 py-2.5">
              <dt className="text-[#94A3B8]">Magnific Extension</dt>
              <dd className="mt-1 text-[#F8FAFC]">
                Local import interface ready (live image API:{" "}
                {dash.magnific_extension.live_image_generation_implemented
                  ? "Enabled"
                  : "Not implemented"}
                )
              </dd>
            </div>
          </dl>
        </section>
      </div>

      {/* Recent Videos */}
      <section className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-[#F8FAFC]">
              Recent Video Exports
            </h2>
            <p className="text-xs text-[#94A3B8]">
              Latest MP4 outputs registered in SQLite with review classifications.
            </p>
          </div>
          <Link
            to="/videos"
            className="inline-flex items-center gap-1 text-xs font-medium text-[#22D3EE] hover:underline"
          >
            View All Videos <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        {recentVideos.length === 0 ? (
          <div className="mt-4">
            <EmptyState
              icon={Film}
              title="No video exports yet"
              description="Generate a test or review video in Generation Studio to see it listed here."
            />
          </div>
        ) : (
          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {recentVideos.map((vid) => (
              <Link
                key={vid.video_id}
                to={`/videos?videoId=${encodeURIComponent(vid.video_id)}`}
                className="group overflow-hidden rounded-2xl border border-[#2B2B42] bg-[#202032] transition hover:border-[#8B5CF6]/60"
              >
                <div className="relative aspect-video bg-[#0D0D17]">
                  <img
                    src={mediaUrls.videoThumbnail(vid.video_id)}
                    alt={vid.title}
                    className="h-full w-full object-cover transition duration-300 group-hover:scale-[1.03]"
                  />
                  <div className="absolute right-2 top-2 rounded-full bg-[#0D0D17]/85 backdrop-blur-sm">
                    <StatusBadge
                      status={vid.is_test_only ? "test_only" : vid.review_status}
                    />
                  </div>
                </div>
                <div className="p-3.5">
                  <p className="truncate text-sm font-semibold text-[#F8FAFC]">
                    {vid.title}
                  </p>
                  <div className="mt-1.5 flex items-center justify-between text-xs text-[#94A3B8]">
                    <span className="uppercase">{vid.language} • {vid.resolution}</span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3" />
                      {formatDuration(vid.duration_seconds)}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-[#94A3B8]">
                    {formatShortDate(vid.updated_at)}
                  </p>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
