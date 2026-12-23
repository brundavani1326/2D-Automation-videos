import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Film, Download, Play, Search, X, Clock } from "lucide-react";
import { mediaUrls, storytoonApi } from "../api/client";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { ErrorAlert } from "../components/ErrorAlert";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState } from "../components/EmptyState";
import { formatDuration, formatShortDate } from "../utils/format";

export function VideosPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const [langFilter, setLangFilter] = useState("all");
  const [tierFilter, setTierFilter] = useState("all");

  const videosQuery = useQuery({
    queryKey: ["videos"],
    queryFn: () => storytoonApi.listVideos(),
  });

  const activeVideoId = searchParams.get("videoId") || "";
  const videos = videosQuery.data?.videos ?? [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return videos.filter((v) => {
      if (langFilter !== "all" && v.language !== langFilter) return false;
      if (tierFilter === "test_only" && !v.is_test_only) return false;
      if (tierFilter === "review_only" && (v.is_test_only || v.review_status === "production_approved")) {
        return false;
      }
      if (tierFilter === "production_approved" && v.review_status !== "production_approved") {
        return false;
      }
      if (!q) return true;
      return (
        v.title.toLowerCase().includes(q) ||
        v.video_id.toLowerCase().includes(q) ||
        v.story_id.toLowerCase().includes(q)
      );
    });
  }, [videos, search, langFilter, tierFilter]);

  const activeVideo =
    videos.find((v) => v.video_id === activeVideoId) || null;

  if (videosQuery.isLoading) {
    return <LoadingSkeleton cards={4} rows={2} />;
  }
  if (videosQuery.isError) {
    return (
      <ErrorAlert
        title="Unable to load videos"
        message={
          videosQuery.error instanceof Error
            ? videosQuery.error.message
            : "Videos API failed."
        }
        onRetry={() => videosQuery.refetch()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div>
          <h1 className="text-2xl font-bold text-[#F8FAFC]">My Videos</h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Preview and download validated Full HD MP4 exports through allowlisted backend Range-streaming endpoints.
          </p>
        </div>

        <div className="flex flex-wrap gap-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#94A3B8]" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search videos..."
              className="rounded-xl border border-[#2B2B42] bg-[#171725] py-2 pl-9 pr-3 text-xs text-[#F8FAFC]"
            />
          </div>
          <select
            aria-label="Filter videos by language"
            value={langFilter}
            onChange={(e) => setLangFilter(e.target.value)}
            className="rounded-xl border border-[#2B2B42] bg-[#171725] px-3 py-2 text-xs text-[#F8FAFC]"
          >
            <option value="all">All Languages</option>
            <option value="en">English</option>
            <option value="te">Telugu</option>
          </select>
          <select
            aria-label="Filter videos by export classification"
            value={tierFilter}
            onChange={(e) => setTierFilter(e.target.value)}
            className="rounded-xl border border-[#2B2B42] bg-[#171725] px-3 py-2 text-xs text-[#F8FAFC]"
          >
            <option value="all">All Classifications</option>
            <option value="production_approved">Production Ready</option>
            <option value="review_only">Review Only</option>
            <option value="test_only">Test Only</option>
          </select>
        </div>
      </div>

      {/* Inline Video Player Stage when a video is selected */}
      {activeVideo ? (
        <section className="overflow-hidden rounded-3xl border border-[#8B5CF6]/50 bg-[#171725]">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#2B2B42] px-5 py-3.5">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-bold text-[#F8FAFC]">
                  {activeVideo.title}
                </h2>
                <StatusBadge
                  status={activeVideo.is_test_only ? "test_only" : activeVideo.review_status}
                />
                <StatusBadge status={activeVideo.export_status} />
              </div>
              <p className="mt-0.5 text-xs text-[#94A3B8]">
                {activeVideo.language.toUpperCase()} • {activeVideo.resolution} @{" "}
                {activeVideo.fps} FPS • {formatDuration(activeVideo.duration_seconds)}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <a
                href={mediaUrls.videoDownload(activeVideo.video_id)}
                download={`${activeVideo.video_id}.mp4`}
                className="inline-flex items-center gap-2 rounded-xl bg-[#8B5CF6] px-4 py-2 text-xs font-semibold text-white hover:bg-[#7C3AED]"
              >
                <Download className="h-4 w-4" />
                Download MP4
              </a>
              <button
                type="button"
                aria-label="Close video preview"
                onClick={() => setSearchParams({})}
                className="rounded-xl border border-[#2B2B42] bg-[#202032] p-2 text-[#94A3B8] hover:text-[#F8FAFC]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div className="bg-black">
            <video
              key={activeVideo.video_id}
              controls
              preload="metadata"
              poster={mediaUrls.videoThumbnail(activeVideo.video_id)}
              src={mediaUrls.videoStream(activeVideo.video_id)}
              className="mx-auto max-h-[540px] w-full"
            />
          </div>
        </section>
      ) : null}

      {filtered.length === 0 ? (
        <EmptyState
          icon={Film}
          title="No videos match your filter"
          description="Try clearing filters or generate a new video in Generation Studio."
        />
      ) : (
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {filtered.map((vid) => (
            <article
              key={vid.video_id}
              className="flex flex-col overflow-hidden rounded-2xl border border-[#2B2B42] bg-[#171725] transition hover:border-[#8B5CF6]/60"
            >
              <div className="relative aspect-video bg-[#0D0D17]">
                {vid.file_exists ? (
                  <img
                    src={mediaUrls.videoThumbnail(vid.video_id)}
                    alt={vid.title}
                    loading="lazy"
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <div className="flex h-full items-center justify-center text-xs text-[#94A3B8]">
                    <Film className="h-6 w-6 text-[#94A3B8]/50" />
                  </div>
                )}
                <div className="absolute left-2.5 top-2.5 flex gap-1.5 rounded-full bg-[#0D0D17]/85 backdrop-blur-sm">
                  <StatusBadge
                    status={vid.is_test_only ? "test_only" : vid.review_status}
                  />
                </div>
                <div className="absolute right-2.5 top-2.5 rounded-full bg-[#0D0D17]/85 backdrop-blur-sm">
                  <StatusBadge status={vid.export_status} />
                </div>
              </div>

              <div className="flex flex-1 flex-col justify-between p-4 space-y-3">
                <div>
                  <h2 className="truncate text-sm font-bold text-[#F8FAFC]">
                    {vid.title}
                  </h2>
                  <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-xs text-[#94A3B8]">
                    <span>
                      {vid.language.toUpperCase()} • {vid.resolution} @ {vid.fps}fps
                    </span>
                    <span className="inline-flex items-center gap-1 text-[#22D3EE]">
                      <Clock className="h-3.5 w-3.5" />
                      {formatDuration(vid.duration_seconds)}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-[#94A3B8]">
                    Created {formatShortDate(vid.created_at)}
                  </p>
                </div>

                <div className="grid grid-cols-2 gap-2 pt-1">
                  <button
                    type="button"
                    disabled={!vid.file_exists}
                    onClick={() => setSearchParams({ videoId: vid.video_id })}
                    className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-[#202032] px-3 py-2 text-xs font-semibold text-[#F8FAFC] hover:bg-[#8B5CF6]/20 disabled:opacity-40"
                  >
                    <Play className="h-3.5 w-3.5 text-[#22D3EE]" />
                    Preview Video
                  </button>
                  <a
                    href={mediaUrls.videoDownload(vid.video_id)}
                    download={`${vid.video_id}.mp4`}
                    className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-[#8B5CF6] px-3 py-2 text-xs font-semibold text-white hover:bg-[#7C3AED]"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Download MP4
                  </a>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
