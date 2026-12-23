import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Clapperboard,
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
  Edit3,
  Cpu,
  ShieldCheck,
  MessageSquare,
} from "lucide-react";
import { ApiError, mediaUrls, storytoonApi } from "../api/client";
import { useToast } from "../components/ToastProvider";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { ErrorAlert } from "../components/ErrorAlert";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState } from "../components/EmptyState";

export function StoryboardPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { notify } = useToast();

  const storiesQuery = useQuery({
    queryKey: ["stories"],
    queryFn: storytoonApi.listStories,
  });

  const stories = storiesQuery.data?.stories ?? [];
  const urlStoryId = searchParams.get("storyId") || "";
  const companionId = searchParams.get("companionId") || "";
  const selectedStoryId =
    urlStoryId || (stories.length > 0 ? stories[0].story_id : "");

  const storyboardQuery = useQuery({
    queryKey: ["storyboard", selectedStoryId],
    queryFn: () => storytoonApi.getStoryboard(selectedStoryId),
    enabled: Boolean(selectedStoryId),
  });

  const [reviewer, setReviewer] = useState("Studio Producer");
  const [comments, setComments] = useState("");
  const [confirmHumanReview, setConfirmHumanReview] = useState(false);
  const [editingScript, setEditingScript] = useState(false);
  const [revisedText, setRevisedText] = useState("");

  useEffect(() => {
    if (storyboardQuery.data?.original_script !== undefined) {
      setRevisedText(storyboardQuery.data.original_script);
    }
  }, [storyboardQuery.data?.story_id, storyboardQuery.data?.original_script]);

  const reanalyzeMutation = useMutation({
    mutationFn: () =>
      storytoonApi.analyzeStory(selectedStoryId, {
        analysis_mode: "deterministic",
        api_authorized: false,
        consolidate_backgrounds: true,
        prune_unnecessary_props: true,
        force_reanalyze: true,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["storyboard", selectedStoryId] });
      notify("success", "Storyboard reanalyzed", "Deterministic scene plan updated.");
    },
    onError: (err) => {
      notify(
        "error",
        "Reanalysis failed",
        err instanceof Error ? err.message : "Could not reanalyze story.",
      );
    },
  });

  const saveRevisionMutation = useMutation({
    mutationFn: async () => {
      const sb = storyboardQuery.data;
      if (!sb) throw new Error("No storyboard loaded.");
      return storytoonApi.createOrUpdateStory({
        story_id: sb.story_id,
        title: sb.title,
        story_text: revisedText,
        moral: sb.moral,
        language: sb.language,
        theme_id: sb.theme_id || "panchatantra_enchanted_forest_v1",
        target_duration_seconds: sb.target_duration_seconds || 210,
        auto_analyze: true,
      });
    },
    onSuccess: () => {
      setEditingScript(false);
      setConfirmHumanReview(false);
      queryClient.invalidateQueries({ queryKey: ["stories"] });
      queryClient.invalidateQueries({ queryKey: ["storyboard", selectedStoryId] });
      notify(
        "info",
        "Script revision saved as draft",
        "Version incremented and previous approval invalidated cleanly.",
      );
    },
    onError: (err) => {
      notify(
        "error",
        "Revision save failed",
        err instanceof Error ? err.message : "Unable to save revision.",
      );
    },
  });

  const approveMutation = useMutation({
    mutationFn: (stageStatus: "approved" | "revision_requested" | "rejected") => {
      const sb = storyboardQuery.data;
      if (!sb) throw new Error("Storyboard not loaded.");
      return storytoonApi.approveStory(sb.story_id, {
        stage_status: stageStatus,
        reviewer: reviewer.trim(),
        script_checksum: sb.script_checksum,
        comments: comments.trim(),
        script_version: sb.story_version ?? 1,
        confirm_human_review: confirmHumanReview,
      });
    },
    onSuccess: (_res, status) => {
      setConfirmHumanReview(false);
      queryClient.invalidateQueries({ queryKey: ["stories"] });
      queryClient.invalidateQueries({ queryKey: ["storyboard", selectedStoryId] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      notify(
        status === "approved" ? "success" : "info",
        `Script marked ${status.replace(/_/g, " ")}`,
        `Recorded against checksum ${storyboardQuery.data?.script_checksum.slice(0, 12)}.`,
      );
    },
    onError: (err) => {
      notify(
        "error",
        "Approval action rejected",
        err instanceof ApiError || err instanceof Error ? err.message : "Error saving review.",
      );
    },
  });

  if (storiesQuery.isLoading) {
    return <LoadingSkeleton rows={4} />;
  }

  if (stories.length === 0) {
    return (
      <EmptyState
        icon={Clapperboard}
        title="No stories available yet"
        description="Create and analyze a story first to inspect its scene-by-scene storyboard."
        action={
          <Link
            to="/create"
            className="inline-flex items-center gap-2 rounded-xl bg-[#8B5CF6] px-4 py-2 text-sm font-semibold text-white"
          >
            Create Cartoon
          </Link>
        }
      />
    );
  }

  const sb = storyboardQuery.data;
  const resolvedMap = new Map(
    (sb?.resolved_scenes ?? []).map((rs) => [rs.scene_id, rs]),
  );

  return (
    <div className="space-y-6">
      {/* Header & Story Selector */}
      <div className="flex flex-col justify-between gap-4 rounded-2xl border border-[#2B2B42] bg-[#171725] p-5 lg:flex-row lg:items-center">
        <div>
          <h1 className="text-2xl font-bold text-[#F8FAFC]">Storyboard &amp; Blueprint Review</h1>
          <p className="mt-1 text-xs text-[#94A3B8]">
            Inspect deterministic scene breakdown, background selections, dialogue profile checks, and human script approvals.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <select
            aria-label="Select story"
            value={selectedStoryId}
            onChange={(e) => setSearchParams({ storyId: e.target.value })}
            className="rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3.5 py-2 text-sm text-[#F8FAFC] focus:border-[#8B5CF6] focus:outline-none"
          >
            {stories.map((st) => (
              <option key={st.story_id} value={st.story_id}>
                {st.title} ({st.language.toUpperCase()} • v{st.story_version})
              </option>
            ))}
          </select>

          {companionId ? (
            <button
              type="button"
              onClick={() => setSearchParams({ storyId: companionId, companionId: selectedStoryId })}
              className="rounded-xl border border-[#22D3EE]/40 bg-[#22D3EE]/10 px-3 py-2 text-xs font-semibold text-[#22D3EE]"
            >
              Switch to Paired Language
            </button>
          ) : null}

          <button
            type="button"
            onClick={() => navigate(`/generation?storyId=${encodeURIComponent(selectedStoryId)}`)}
            className="inline-flex items-center gap-2 rounded-xl bg-[#8B5CF6] px-4 py-2 text-xs font-semibold text-white hover:bg-[#7C3AED]"
          >
            <Cpu className="h-4 w-4" />
            Send to Generation Studio
          </button>
        </div>
      </div>

      {storyboardQuery.isLoading ? (
        <LoadingSkeleton rows={5} />
      ) : storyboardQuery.isError || !sb ? (
        <ErrorAlert
          title="Unable to load storyboard"
          message={
            storyboardQuery.error instanceof Error
              ? storyboardQuery.error.message
              : "Storyboard request failed."
          }
          onRetry={() => storyboardQuery.refetch()}
        />
      ) : (
        <>
          {/* Summary & Profile Bar */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <div className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5 lg:col-span-2">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-lg font-bold text-[#F8FAFC]">{sb.title}</h2>
                    <StatusBadge
                      status={sb.script_approval?.approved ? "approved" : sb.review_status || "pending_review"}
                      label={sb.script_approval?.approved ? "Script Approved" : (sb.review_status || "Draft").replace(/_/g, " ")}
                    />
                  </div>
                  <p className="mt-1 text-xs text-[#94A3B8]">
                    Moral: <span className="text-[#F8FAFC]">{sb.moral}</span>
                  </p>
                  <p className="mt-1 font-mono text-[11px] text-[#94A3B8]">
                    Blueprint {sb.blueprint_id} • SHA-256 {sb.script_checksum.slice(0, 16)}…
                  </p>
                </div>

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => setEditingScript((v) => !v)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[#2B2B42] bg-[#202032] px-3 py-1.5 text-xs font-medium text-[#F8FAFC] hover:border-[#8B5CF6]"
                  >
                    <Edit3 className="h-3.5 w-3.5 text-[#22D3EE]" />
                    {editingScript ? "Cancel Edit" : "Revise Script"}
                  </button>
                  <button
                    type="button"
                    onClick={() => reanalyzeMutation.mutate()}
                    disabled={reanalyzeMutation.isPending}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[#2B2B42] bg-[#202032] px-3 py-1.5 text-xs font-medium text-[#F8FAFC] hover:border-[#8B5CF6]"
                  >
                    <RefreshCw
                      className={`h-3.5 w-3.5 text-[#8B5CF6] ${
                        reanalyzeMutation.isPending ? "animate-spin" : ""
                      }`}
                    />
                    Reanalyze
                  </button>
                </div>
              </div>

              {editingScript ? (
                <div className="mt-4 space-y-3 rounded-xl border border-[#F59E0B]/40 bg-[#0D0D17] p-4">
                  <p className="text-xs text-[#FBBF24]">
                    Revising an existing script increments its version (`v{(sb.story_version ?? 1) + 1}`) and resets approval status so no approved dialogue can change silently.
                  </p>
                  <textarea
                    rows={10}
                    value={revisedText}
                    onChange={(e) => setRevisedText(e.target.value)}
                    className="studio-scrollbar w-full rounded-xl border border-[#2B2B42] bg-[#171725] p-3 text-sm text-[#F8FAFC]"
                  />
                  <div className="flex justify-end">
                    <button
                      type="button"
                      disabled={saveRevisionMutation.isPending || revisedText.trim().length < 10}
                      onClick={() => saveRevisionMutation.mutate()}
                      className="rounded-xl bg-[#8B5CF6] px-4 py-2 text-xs font-semibold text-white hover:bg-[#7C3AED] disabled:opacity-50"
                    >
                      {saveRevisionMutation.isPending
                        ? "Saving & Reanalyzing..."
                        : "Save Revision as Draft"}
                    </button>
                  </div>
                </div>
              ) : null}

              {/* Dialogue Profile Metrics */}
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-xl bg-[#202032] p-3">
                  <p className="text-[11px] text-[#94A3B8]">Scenes</p>
                  <p className="mt-1 text-lg font-bold text-[#F8FAFC]">
                    {sb.dialogue_profile_report.scenes_count}
                  </p>
                </div>
                <div className="rounded-xl bg-[#202032] p-3">
                  <p className="text-[11px] text-[#94A3B8]">Dialogue Share</p>
                  <p className="mt-1 text-lg font-bold text-[#22D3EE]">
                    {Math.round(sb.dialogue_profile_report.dialogue_ratio * 100)}%
                  </p>
                </div>
                <div className="rounded-xl bg-[#202032] p-3">
                  <p className="text-[11px] text-[#94A3B8]">Est. Duration</p>
                  <p className="mt-1 text-lg font-bold text-[#F8FAFC]">
                    {sb.dialogue_profile_report.estimated_duration_seconds.toFixed(1)}s
                  </p>
                </div>
                <div className="rounded-xl bg-[#202032] p-3">
                  <p className="text-[11px] text-[#94A3B8]">Simple Actions</p>
                  <p className="mt-1 text-lg font-bold text-[#22C55E]">
                    {sb.dialogue_profile_report.simple_actions_only ? "Pass" : "Flagged"}
                  </p>
                </div>
              </div>

              {sb.dialogue_profile_report.recommendations.length > 0 ? (
                <ul className="mt-3 space-y-1 rounded-xl border border-[#2B2B42] bg-[#0D0D17] p-3 text-xs text-[#94A3B8]">
                  {sb.dialogue_profile_report.recommendations.map((rec, i) => (
                    <li key={i}>• {rec}</li>
                  ))}
                </ul>
              ) : null}
            </div>

            {/* Human Script Approval Card */}
            <div className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5 space-y-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-5 w-5 text-[#8B5CF6]" />
                <h3 className="text-sm font-semibold text-[#F8FAFC]">
                  Human Script Approval Gate
                </h3>
              </div>

              {sb.script_approval?.approved ? (
                <div className="rounded-xl border border-[#22C55E]/40 bg-[#22C55E]/10 p-3 text-xs text-[#DCFCE7]">
                  Approved by {sb.script_approval.record?.reviewer} for current checksum.
                </div>
              ) : (
                <div className="rounded-xl border border-[#F59E0B]/40 bg-[#F59E0B]/10 p-3 text-xs text-[#FDE68A]">
                  {sb.script_approval?.reason || "Explicit human review required before production generation."}
                </div>
              )}

              <div>
                <label className="block text-xs text-[#94A3B8]">Reviewer Name</label>
                <input
                  type="text"
                  value={reviewer}
                  onChange={(e) => setReviewer(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
                />
              </div>
              <div>
                <label className="block text-xs text-[#94A3B8]">Review Notes</label>
                <input
                  type="text"
                  value={comments}
                  onChange={(e) => setComments(e.target.value)}
                  placeholder="Dialogue pacing & moral verified"
                  className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
                />
              </div>

              <label className="flex items-start gap-2 rounded-xl bg-[#202032] p-2.5 text-xs text-[#F8FAFC]">
                <input
                  type="checkbox"
                  checked={confirmHumanReview}
                  onChange={(e) => setConfirmHumanReview(e.target.checked)}
                  className="mt-0.5 accent-[#8B5CF6]"
                />
                <span>Confirm explicit human review for SHA {sb.script_checksum.slice(0, 10)}</span>
              </label>

              <div className="grid grid-cols-3 gap-2 pt-1">
                <button
                  type="button"
                  disabled={!confirmHumanReview || approveMutation.isPending}
                  onClick={() => approveMutation.mutate("approved")}
                  className="rounded-xl bg-[#22C55E]/20 py-2 text-xs font-semibold text-[#22C55E] hover:bg-[#22C55E]/30 disabled:opacity-40"
                >
                  Approve
                </button>
                <button
                  type="button"
                  disabled={!confirmHumanReview || approveMutation.isPending}
                  onClick={() => approveMutation.mutate("revision_requested")}
                  className="rounded-xl bg-[#F59E0B]/20 py-2 text-xs font-semibold text-[#FBBF24] hover:bg-[#F59E0B]/30 disabled:opacity-40"
                >
                  Revise
                </button>
                <button
                  type="button"
                  disabled={!confirmHumanReview || approveMutation.isPending}
                  onClick={() => approveMutation.mutate("rejected")}
                  className="rounded-xl bg-[#EF4444]/20 py-2 text-xs font-semibold text-[#EF4444] hover:bg-[#EF4444]/30 disabled:opacity-40"
                >
                  Reject
                </button>
              </div>
            </div>
          </div>

          {/* Missing & Pending Assets Warnings */}
          {sb.missing_assets_report.has_missing_assets || sb.pending_approvals.length > 0 ? (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {sb.missing_assets_report.has_missing_assets ? (
                <div className="rounded-2xl border border-[#EF4444]/40 bg-[#EF4444]/10 p-4 text-xs">
                  <div className="flex items-center gap-2 font-semibold text-[#FCA5A5]">
                    <AlertTriangle className="h-4 w-4 text-[#EF4444]" />
                    <span>Missing Assets / Unsupported Actions Detected</span>
                  </div>
                  <ul className="mt-2 space-y-1 text-[#F8FAFC]">
                    {sb.missing_assets_report.missing_characters.map((c) => (
                      <li key={c}>• Missing character: {c}</li>
                    ))}
                    {sb.missing_assets_report.missing_backgrounds.map((b) => (
                      <li key={b}>• Missing background: {b}</li>
                    ))}
                    {sb.missing_assets_report.missing_voices.map((v) => (
                      <li key={v}>• Missing voice: {v}</li>
                    ))}
                    {sb.missing_assets_report.unsupported_actions.map((a, idx) => (
                      <li key={idx}>
                        • Unsupported action `{a.action}` for `{a.character_id}`
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {sb.pending_approvals.length > 0 ? (
                <div className="rounded-2xl border border-[#F59E0B]/40 bg-[#F59E0B]/10 p-4 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#FDE68A]">
                      {sb.pending_approvals.length} Selected Assets Pending Human Approval
                    </span>
                    <Link
                      to="/approvals"
                      className="font-semibold text-[#22D3EE] hover:underline"
                    >
                      Open Asset Approval →
                    </Link>
                  </div>
                  <p className="mt-1.5 text-[#FDE68A]/80">
                    Technical review previews can run immediately, while full production requires explicit human asset approval.
                  </p>
                </div>
              ) : null}
            </div>
          ) : (
            <div className="flex items-center gap-2 rounded-2xl border border-[#22C55E]/40 bg-[#22C55E]/10 px-4 py-3 text-xs text-[#DCFCE7]">
              <CheckCircle2 className="h-4 w-4 text-[#22C55E]" />
              <span>All required database characters, backgrounds, and voices are available and approved.</span>
            </div>
          )}

          {/* Scene-by-scene Cards */}
          <div className="space-y-4">
            {sb.scenes.map((scene) => {
              const resScene = resolvedMap.get(scene.scene_id);
              const bg = resScene?.selected_background;
              const bgPath = bg?.asset_path;
              const castList = (scene.participants ?? [])
                .map((p) => p.character_id)
                .filter(Boolean);
              const bgReason = bg?.narrative_reason || bg?.selection_reason || "";
              return (
                <article
                  key={scene.scene_id}
                  className="overflow-hidden rounded-2xl border border-[#2B2B42] bg-[#171725]"
                >
                  <div className="grid grid-cols-1 lg:grid-cols-12">
                    {/* Background visual preview */}
                    <div className="border-b border-[#2B2B42] bg-[#0D0D17] p-4 lg:col-span-4 lg:border-b-0 lg:border-r">
                      <div className="aspect-video overflow-hidden rounded-xl border border-[#2B2B42] bg-[#171725]">
                        {bgPath ? (
                          <img
                            src={mediaUrls.assetPreview(bgPath)}
                            alt={bg?.background_id || scene.scene_title}
                            className="h-full w-full object-cover"
                          />
                        ) : (
                          <div className="flex h-full items-center justify-center text-xs text-[#94A3B8]">
                            Background not resolved
                          </div>
                        )}
                      </div>
                      <div className="mt-3 space-y-1.5 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[#F8FAFC]">
                            {bg?.background_id || scene.background_id || "Unknown Background"}
                          </span>
                          {bg?.approval_status ? (
                            <StatusBadge status={bg.approval_status} />
                          ) : null}
                        </div>
                        {bgReason ? (
                          <p className="text-[11px] text-[#94A3B8]">{bgReason}</p>
                        ) : null}
                        <p className="text-[11px] text-[#22D3EE]">
                          Est. {scene.estimated_duration_seconds.toFixed(1)}s • Cast:{" "}
                          {castList.length > 0 ? castList.join(", ") : "Narrator only"}
                        </p>
                      </div>
                    </div>

                    {/* Scene turns / dialogue */}
                    <div className="p-5 lg:col-span-8">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h3 className="text-base font-bold text-[#F8FAFC]">
                          {scene.scene_title.toLowerCase().startsWith(`scene ${scene.scene_number}`)
                            ? scene.scene_title
                            : `Scene ${scene.scene_number}: ${scene.scene_title}`}
                        </h3>
                        <span className="inline-flex items-center gap-1 rounded-full bg-[#202032] px-2.5 py-0.5 text-xs text-[#94A3B8]">
                          <MessageSquare className="h-3 w-3 text-[#8B5CF6]" />
                          {scene.turns.length} turns
                        </span>
                      </div>

                      <div className="mt-3 space-y-2.5">
                        {scene.turns.map((turn) => (
                          <div
                            key={turn.turn_id}
                            className="rounded-xl border border-[#2B2B42] bg-[#202032] px-3.5 py-2.5"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-xs font-semibold text-[#F8FAFC]">
                                  {turn.speaker_display_name || turn.speaker_id}
                                </span>
                                <span className="rounded bg-[#171725] px-2 py-0.5 text-[11px] text-[#22D3EE]">
                                  {turn.narration_or_dialogue}
                                </span>
                                <span className="rounded bg-[#8B5CF6]/15 px-2 py-0.5 text-[11px] text-[#C4B5FD]">
                                  {turn.emotion}
                                </span>
                                <span className="rounded bg-[#171725] px-2 py-0.5 text-[11px] text-[#94A3B8]">
                                  {turn.action}
                                </span>
                              </div>
                              <span className="font-mono text-[11px] text-[#94A3B8]">
                                ~{turn.estimated_duration_seconds.toFixed(1)}s
                              </span>
                            </div>
                            <p className="mt-1.5 text-sm leading-relaxed text-[#F8FAFC]">
                              {turn.text}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
