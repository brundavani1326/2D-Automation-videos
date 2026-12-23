import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Mic, Volume2, ShieldCheck } from "lucide-react";
import { ApiError, storytoonApi } from "../api/client";
import { useToast } from "../components/ToastProvider";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { ErrorAlert } from "../components/ErrorAlert";
import { StatusBadge } from "../components/StatusBadge";
import type { ReviewStatus, VoiceProfileRecord } from "../types/api";

const TARGET_PERSONA: Record<string, string> = {
  sulafat: "Narrator target: warm, expressive storyteller",
  achird: "Gajju target: gentle, friendly young elephant",
  leda: "Chikki target: cheerful, curious bright squirrel",
  puck: "Koko target: playful, energetic young monkey",
};

export function VoiceStudioPage() {
  const queryClient = useQueryClient();
  const { notify } = useToast();

  const [langFilter, setLangFilter] = useState("all");
  const [roleFilter, setRoleFilter] = useState("all");
  const [reviewer, setReviewer] = useState("Voice Director");
  const [commentMap, setCommentMap] = useState<Record<string, string>>({});
  const [confirmMap, setConfirmMap] = useState<Record<string, boolean>>({});

  const voicesQuery = useQuery({
    queryKey: ["voices"],
    queryFn: () => storytoonApi.getVoices(),
  });
  const inventoryQuery = useQuery({
    queryKey: ["assetsInventory"],
    queryFn: storytoonApi.getAssetsInventory,
  });

  const ledgerById = useMemo(() => {
    const map = new Map<string, string>();
    for (const item of inventoryQuery.data?.items ?? []) {
      if (item.asset_type === "voice_profile") {
        map.set(item.asset_id, item.effective_status);
      }
    }
    return map;
  }, [inventoryQuery.data]);

  const filtered = useMemo(() => {
    return (voicesQuery.data?.voices ?? []).filter((v) => {
      if (langFilter !== "all" && v.language !== langFilter) return false;
      if (roleFilter !== "all" && v.role !== roleFilter) return false;
      return true;
    });
  }, [voicesQuery.data, langFilter, roleFilter]);

  const reviewMutation = useMutation({
    mutationFn: (vars: { voice: VoiceProfileRecord; status: ReviewStatus }) =>
      storytoonApi.reviewAsset({
        asset_type: "voice_profile",
        asset_id: vars.voice.voice_profile_id,
        review_status: vars.status,
        reviewer: reviewer.trim(),
        comments: (commentMap[vars.voice.voice_profile_id] || "").trim(),
        confirm_human_review: Boolean(confirmMap[vars.voice.voice_profile_id]),
      }),
    onSuccess: (_res, vars) => {
      setConfirmMap((m) => ({ ...m, [vars.voice.voice_profile_id]: false }));
      queryClient.invalidateQueries({ queryKey: ["voices"] });
      queryClient.invalidateQueries({ queryKey: ["assetsInventory"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      notify(
        vars.status === "approved" ? "success" : "info",
        `Voice review saved (${vars.status})`,
        `${vars.voice.voice_profile_id} updated after listening review.`,
      );
    },
    onError: (err) => {
      notify(
        "error",
        "Voice review rejected",
        err instanceof ApiError || err instanceof Error ? err.message : "Could not record voice review.",
      );
    },
  });

  if (voicesQuery.isLoading) {
    return <LoadingSkeleton cards={2} rows={4} />;
  }
  if (voicesQuery.isError) {
    return (
      <ErrorAlert
        title="Unable to load Voice Studio"
        message={
          voicesQuery.error instanceof Error
            ? voicesQuery.error.message
            : "Voices endpoint failed."
        }
        onRetry={() => voicesQuery.refetch()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div>
          <h1 className="text-2xl font-bold text-[#F8FAFC]">
            Google Gemini Voice Studio
          </h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Audition verified pre-generated Google AI Studio character samples across English &amp; Telugu and record human listening approvals.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <input
            type="text"
            aria-label="Listening reviewer name"
            value={reviewer}
            onChange={(e) => setReviewer(e.target.value)}
            placeholder="Reviewer name"
            className="rounded-xl border border-[#2B2B42] bg-[#171725] px-3 py-2 text-xs text-[#F8FAFC]"
          />
          <select
            aria-label="Filter voices by language"
            value={langFilter}
            onChange={(e) => setLangFilter(e.target.value)}
            className="rounded-xl border border-[#2B2B42] bg-[#171725] px-3 py-2 text-xs text-[#F8FAFC]"
          >
            <option value="all">All Languages (EN &amp; TE)</option>
            <option value="en">English Only</option>
            <option value="te">Telugu Only</option>
          </select>
          <select
            aria-label="Filter voices by role"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            className="rounded-xl border border-[#2B2B42] bg-[#171725] px-3 py-2 text-xs text-[#F8FAFC]"
          >
            <option value="all">All Roles</option>
            <option value="narrator">Narrator</option>
            <option value="character">Characters</option>
          </select>
        </div>
      </div>

      <div className="rounded-2xl border border-[#22D3EE]/30 bg-[#171725] px-4 py-3 text-xs text-[#94A3B8]">
        Exclusive Provider: <span className="font-semibold text-[#22D3EE]">google_gemini_tts</span> — Edge-TTS and browser Web Speech synthesis are disabled for StoryToon production audio. Playing samples streams stored backend recordings with zero live Gemini API calls.
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {filtered.map((voice) => {
          const effectiveStatus =
            ledgerById.get(voice.voice_profile_id) || voice.voice_approval_status;
          const targetDesc =
            TARGET_PERSONA[voice.voice_id.toLowerCase()] || voice.voice_personality;
          const confirmed = Boolean(confirmMap[voice.voice_profile_id]);

          return (
            <article
              key={voice.voice_profile_id}
              className="flex flex-col justify-between gap-4 rounded-2xl border border-[#2B2B42] bg-[#171725] p-5"
            >
              <div className="space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex items-center gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#8B5CF6]/20 text-[#C4B5FD]">
                      <Mic className="h-5 w-5" />
                    </div>
                    <div>
                      <h2 className="text-base font-bold capitalize text-[#F8FAFC]">
                        {voice.voice_id}{" "}
                        <span className="text-xs font-normal uppercase text-[#22D3EE]">
                          • {voice.language}
                        </span>
                      </h2>
                      <p className="font-mono text-[11px] text-[#94A3B8]">
                        {voice.voice_profile_id} ({voice.character_id || "narrator"})
                      </p>
                    </div>
                  </div>
                  <StatusBadge status={effectiveStatus} />
                </div>

                <p className="text-xs font-medium text-[#C4B5FD]">{targetDesc}</p>
                <p className="text-xs text-[#94A3B8]">{voice.voice_personality}</p>

                <div className="flex flex-wrap gap-1.5">
                  {voice.supported_models.map((m) => (
                    <span
                      key={m}
                      className="rounded-md bg-[#202032] px-2 py-0.5 font-mono text-[11px] text-[#22D3EE]"
                    >
                      {m}
                    </span>
                  ))}
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {voice.supported_emotions.map((em) => (
                    <span
                      key={em}
                      className="rounded-md border border-[#2B2B42] bg-[#0D0D17] px-2 py-0.5 text-[11px] capitalize text-[#94A3B8]"
                    >
                      {em}
                    </span>
                  ))}
                </div>

                {/* Audio Sample Player */}
                <div className="rounded-xl border border-[#2B2B42] bg-[#0D0D17] p-3">
                  <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-[#F8FAFC]">
                    <Volume2 className="h-4 w-4 text-[#22D3EE]" />
                    <span>Verified Gemini Sample Recording</span>
                  </div>
                  {voice.sample_available && voice.sample_url ? (
                    <audio
                      controls
                      preload="none"
                      src={voice.sample_url}
                      className="h-9 w-full"
                    />
                  ) : (
                    <p className="text-xs text-[#94A3B8]">
                      No verified cached sample file registered yet for this profile.
                    </p>
                  )}
                </div>
              </div>

              {/* Listening Review Controls */}
              <div className="space-y-2.5 rounded-xl border border-[#2B2B42] bg-[#202032] p-3.5">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[#F8FAFC]">
                  <ShieldCheck className="h-4 w-4 text-[#8B5CF6]" />
                  <span>Human Listening Evaluation</span>
                </div>
                <input
                  type="text"
                  value={commentMap[voice.voice_profile_id] || ""}
                  onChange={(e) =>
                    setCommentMap((m) => ({
                      ...m,
                      [voice.voice_profile_id]: e.target.value,
                    }))
                  }
                  placeholder="Listening notes (tone, pronunciation, child warmth...)"
                  className="w-full rounded-lg border border-[#2B2B42] bg-[#0D0D17] px-3 py-1.5 text-xs text-[#F8FAFC]"
                />
                <label className="flex items-center gap-2 text-xs text-[#F8FAFC]">
                  <input
                    type="checkbox"
                    checked={confirmed}
                    onChange={(e) =>
                      setConfirmMap((m) => ({
                        ...m,
                        [voice.voice_profile_id]: e.target.checked,
                      }))
                    }
                    className="accent-[#8B5CF6]"
                  />
                  <span>I listened to this sample and confirm review status</span>
                </label>
                <div className="grid grid-cols-3 gap-2">
                  <button
                    type="button"
                    disabled={!confirmed || reviewMutation.isPending}
                    onClick={() => reviewMutation.mutate({ voice, status: "approved" })}
                    className="rounded-lg bg-[#22C55E]/20 py-1.5 text-xs font-semibold text-[#22C55E] hover:bg-[#22C55E]/30 disabled:opacity-40"
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    disabled={!confirmed || reviewMutation.isPending}
                    onClick={() =>
                      reviewMutation.mutate({ voice, status: "revision_required" })
                    }
                    className="rounded-lg bg-[#F59E0B]/20 py-1.5 text-xs font-semibold text-[#FBBF24] hover:bg-[#F59E0B]/30 disabled:opacity-40"
                  >
                    Revision
                  </button>
                  <button
                    type="button"
                    disabled={!confirmed || reviewMutation.isPending}
                    onClick={() => reviewMutation.mutate({ voice, status: "rejected" })}
                    className="rounded-lg bg-[#EF4444]/20 py-1.5 text-xs font-semibold text-[#EF4444] hover:bg-[#EF4444]/30 disabled:opacity-40"
                  >
                    Reject
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
