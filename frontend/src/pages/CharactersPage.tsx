import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search, Users, Mic, Sparkles, Activity } from "lucide-react";
import { mediaUrls, storytoonApi } from "../api/client";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { ErrorAlert } from "../components/ErrorAlert";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState } from "../components/EmptyState";

export function CharactersPage() {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [selectedExprMap, setSelectedExprMap] = useState<Record<string, string>>({});

  const charsQuery = useQuery({
    queryKey: ["characters"],
    queryFn: () => storytoonApi.getCharacters(),
  });
  const voicesQuery = useQuery({
    queryKey: ["voices"],
    queryFn: () => storytoonApi.getVoices(),
  });

  const voicesByChar = useMemo(() => {
    const map = new Map<string, Array<{ language: string; voice_id: string; voice_profile_id: string }>>();
    for (const v of voicesQuery.data?.voices ?? []) {
      if (!v.character_id) continue;
      const list = map.get(v.character_id) ?? [];
      list.push({
        language: v.language,
        voice_id: v.voice_id,
        voice_profile_id: v.voice_profile_id,
      });
      map.set(v.character_id, list);
    }
    return map;
  }, [voicesQuery.data]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (charsQuery.data?.characters ?? []).filter((c) => {
      if (statusFilter !== "all" && c.approval_status !== statusFilter) {
        return false;
      }
      if (!q) return true;
      return (
        c.display_name.toLowerCase().includes(q) ||
        c.character_id.toLowerCase().includes(q) ||
        c.species.toLowerCase().includes(q)
      );
    });
  }, [charsQuery.data, search, statusFilter]);

  if (charsQuery.isLoading) {
    return <LoadingSkeleton cards={3} rows={2} />;
  }
  if (charsQuery.isError) {
    return (
      <ErrorAlert
        title="Unable to load characters"
        message={
          charsQuery.error instanceof Error
            ? charsQuery.error.message
            : "Characters query failed."
        }
        onRetry={() => charsQuery.refetch()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="text-2xl font-bold text-[#F8FAFC]">Character Library</h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Rigged 2D SVG characters, facial expression variants, animation capabilities, and Gemini voice pairings from SQLite.
          </p>
        </div>

        <div className="flex flex-wrap gap-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#94A3B8]" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search characters or species..."
              className="rounded-xl border border-[#2B2B42] bg-[#171725] py-2 pl-9 pr-3 text-xs text-[#F8FAFC] placeholder-[#94A3B8]/60 focus:border-[#8B5CF6] focus:outline-none"
            />
          </div>
          <select
            aria-label="Filter characters by approval status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-[#2B2B42] bg-[#171725] px-3 py-2 text-xs text-[#F8FAFC]"
          >
            <option value="all">All Statuses</option>
            <option value="approved">Approved</option>
            <option value="pending_review">Pending Review</option>
            <option value="revision_required">Revision Required</option>
            <option value="rejected">Rejected</option>
          </select>
        </div>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          icon={Users}
          title="No matching characters"
          description="Try clearing the search query or status filter."
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
          {filtered.map((c) => {
            const activeExprPath = selectedExprMap[c.character_id] || c.asset_path;
            const voices = voicesByChar.get(c.character_id) ?? [];
            return (
              <article
                key={c.character_id}
                className="overflow-hidden rounded-2xl border border-[#2B2B42] bg-[#171725]"
              >
                <div className="grid grid-cols-1 sm:grid-cols-12">
                  {/* Real SVG Character Render */}
                  <div className="flex flex-col items-center justify-center border-b border-[#2B2B42] bg-[#0D0D17] p-5 sm:col-span-5 sm:border-b-0 sm:border-r">
                    <div className="flex h-56 w-full items-center justify-center rounded-xl bg-gradient-to-b from-[#171725] to-[#0D0D17] p-3">
                      <img
                        src={mediaUrls.assetPreview(activeExprPath)}
                        alt={c.display_name}
                        className="max-h-48 w-auto object-contain"
                      />
                    </div>
                    <div className="mt-3 flex flex-wrap justify-center gap-1.5">
                      <button
                        type="button"
                        onClick={() =>
                          setSelectedExprMap((m) => ({
                            ...m,
                            [c.character_id]: c.asset_path,
                          }))
                        }
                        className={`rounded-lg px-2 py-1 text-[11px] font-medium ${
                          activeExprPath === c.asset_path
                            ? "bg-[#8B5CF6] text-white"
                            : "bg-[#202032] text-[#94A3B8]"
                        }`}
                      >
                        Base Rig
                      </button>
                      {c.expressions.slice(0, 6).map((ex) => (
                        <button
                          key={ex.expression_id}
                          type="button"
                          onClick={() =>
                            setSelectedExprMap((m) => ({
                              ...m,
                              [c.character_id]: ex.asset_path,
                            }))
                          }
                          className={`rounded-lg px-2 py-1 text-[11px] capitalize ${
                            activeExprPath === ex.asset_path
                              ? "bg-[#22D3EE] font-semibold text-[#0D0D17]"
                              : "bg-[#202032] text-[#94A3B8] hover:text-[#F8FAFC]"
                          }`}
                        >
                          {ex.emotion_name}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Metadata Details */}
                  <div className="space-y-3.5 p-5 sm:col-span-7">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <h2 className="text-lg font-bold text-[#F8FAFC]">
                          {c.display_name}
                        </h2>
                        <p className="text-xs text-[#94A3B8]">
                          Species: <span className="capitalize text-[#F8FAFC]">{c.species}</span> •{" "}
                          {c.rig_type.replace(/_/g, " ")} • v{c.version}
                        </p>
                      </div>
                      <StatusBadge status={c.approval_status} />
                    </div>

                    <p className="text-xs leading-relaxed text-[#94A3B8]">
                      {c.personality}
                    </p>

                    <div className="flex flex-wrap gap-2 text-[11px]">
                      <span className="rounded-lg bg-[#202032] px-2.5 py-1 text-[#94A3B8]">
                        ID: <span className="font-mono text-[#22D3EE]">{c.character_id}</span>
                      </span>
                      <span className="rounded-lg bg-[#202032] px-2.5 py-1 text-[#94A3B8]">
                        Source: <span className="text-[#F8FAFC]">{c.source_attribution}</span>
                      </span>
                    </div>

                    <div>
                      <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#94A3B8]">
                        <Sparkles className="h-3.5 w-3.5 text-[#8B5CF6]" />
                        Expressions ({c.expressions.length})
                      </p>
                      <div className="mt-1.5 flex flex-wrap gap-1.5">
                        {c.expressions.map((ex) => (
                          <span
                            key={ex.expression_id}
                            className="rounded-md border border-[#2B2B42] bg-[#0D0D17] px-2 py-0.5 text-[11px] capitalize text-[#F8FAFC]"
                          >
                            {ex.emotion_name}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div>
                      <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#94A3B8]">
                        <Activity className="h-3.5 w-3.5 text-[#22D3EE]" />
                        Animations ({c.animations.length})
                      </p>
                      <div className="mt-1.5 flex flex-wrap gap-1.5">
                        {c.animations.map((anim) => (
                          <span
                            key={anim.animation_id}
                            className="rounded-md border border-[#2B2B42] bg-[#202032] px-2 py-0.5 text-[11px] text-[#C4B5FD]"
                          >
                            {anim.animation_name.replace(/_/g, " ")}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div>
                      <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#94A3B8]">
                        <Mic className="h-3.5 w-3.5 text-[#22C55E]" />
                        Gemini Voice Profiles
                      </p>
                      <div className="mt-1.5 flex flex-wrap gap-2">
                        {voices.length > 0 ? (
                          voices.map((v) => (
                            <span
                              key={v.voice_profile_id}
                              className="rounded-lg border border-[#22D3EE]/30 bg-[#22D3EE]/10 px-2.5 py-1 text-xs font-medium text-[#22D3EE]"
                            >
                              {v.language.toUpperCase()}: {v.voice_id}
                            </span>
                          ))
                        ) : (
                          <span className="text-xs text-[#94A3B8]">
                            No active voice profiles mapped
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
