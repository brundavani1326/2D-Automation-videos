import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck, Search, History, AlertTriangle } from "lucide-react";
import { ApiError, mediaUrls, storytoonApi } from "../api/client";
import { useToast } from "../components/ToastProvider";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { ErrorAlert } from "../components/ErrorAlert";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState } from "../components/EmptyState";
import { formatShortDate } from "../utils/format";
import type { ApprovalInventoryItem, ReviewStatus } from "../types/api";

export function AssetApprovalPage() {
  const queryClient = useQueryClient();
  const { notify } = useToast();

  const [statusFilter, setStatusFilter] = useState<string>("pending_review");
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [reviewer, setReviewer] = useState("Art Director");
  const [commentsMap, setCommentsMap] = useState<Record<string, string>>({});
  const [confirmMap, setConfirmMap] = useState<Record<string, boolean>>({});
  const [historyOpenKey, setHistoryOpenKey] = useState<string | null>(null);

  const inventoryQuery = useQuery({
    queryKey: ["assetsInventory"],
    queryFn: storytoonApi.getAssetsInventory,
  });

  const reviewMutation = useMutation({
    mutationFn: (vars: { item: ApprovalInventoryItem; status: ReviewStatus }) => {
      const key = `${vars.item.asset_type}::${vars.item.asset_id}`;
      return storytoonApi.reviewAsset({
        asset_type: vars.item.asset_type,
        asset_id: vars.item.asset_id,
        review_status: vars.status,
        reviewer: reviewer.trim(),
        comments: (commentsMap[key] || "").trim(),
        confirm_human_review: Boolean(confirmMap[key]),
      });
    },
    onSuccess: (_res, vars) => {
      const key = `${vars.item.asset_type}::${vars.item.asset_id}`;
      setConfirmMap((m) => ({ ...m, [key]: false }));
      queryClient.invalidateQueries({ queryKey: ["assetsInventory"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["characters"] });
      queryClient.invalidateQueries({ queryKey: ["backgrounds"] });
      queryClient.invalidateQueries({ queryKey: ["voices"] });
      notify(
        vars.status === "approved" ? "success" : "info",
        `Updated ${vars.item.asset_id}`,
        `Status set to ${vars.status.replace(/_/g, " ")} in SQLite & approval ledger.`,
      );
    },
    onError: (err) => {
      notify(
        "error",
        "Approval rejected",
        err instanceof ApiError || err instanceof Error ? err.message : "Could not record asset review.",
      );
    },
  });

  const items = inventoryQuery.data?.items ?? [];
  const counts = inventoryQuery.data?.summary_counts ?? {};

  const assetTypes = useMemo(
    () => Array.from(new Set(items.map((i) => i.asset_type))).sort(),
    [items],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((item) => {
      if (statusFilter !== "all" && item.effective_status !== statusFilter) {
        return false;
      }
      if (typeFilter !== "all" && item.asset_type !== typeFilter) {
        return false;
      }
      if (!q) return true;
      return (
        item.display_name.toLowerCase().includes(q) ||
        item.asset_id.toLowerCase().includes(q) ||
        item.asset_type.toLowerCase().includes(q)
      );
    });
  }, [items, statusFilter, typeFilter, search]);

  if (inventoryQuery.isLoading) {
    return <LoadingSkeleton cards={4} rows={5} />;
  }
  if (inventoryQuery.isError) {
    return (
      <ErrorAlert
        title="Unable to load approval inventory"
        message={
          inventoryQuery.error instanceof Error
            ? inventoryQuery.error.message
            : "Inventory endpoint failed."
        }
        onRetry={() => inventoryQuery.refetch()}
      />
    );
  }

  const tabs: Array<{ id: string; label: string; count: number }> = [
    { id: "pending_review", label: "Pending Review", count: counts.pending_review ?? 0 },
    { id: "approved", label: "Approved", count: counts.approved ?? 0 },
    { id: "revision_required", label: "Revision Required", count: counts.revision_required ?? 0 },
    { id: "rejected", label: "Rejected", count: counts.rejected ?? 0 },
    { id: "all", label: "All Assets", count: inventoryQuery.data?.total_assets ?? items.length },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div>
          <h1 className="text-2xl font-bold text-[#F8FAFC]">Human Asset Approval</h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Inspect database asset previews, checksums, and approval history. No asset is ever approved automatically.
          </p>
        </div>
        <div>
          <label className="block text-[11px] text-[#94A3B8]">Reviewer Identity</label>
          <input
            type="text"
            value={reviewer}
            onChange={(e) => setReviewer(e.target.value)}
            className="mt-1 rounded-xl border border-[#2B2B42] bg-[#171725] px-3.5 py-2 text-xs text-[#F8FAFC]"
          />
        </div>
      </div>

      {/* Status Tabs */}
      <div className="flex flex-wrap gap-2">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setStatusFilter(tab.id)}
            className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
              statusFilter === tab.id
                ? "border-[#8B5CF6] bg-[#8B5CF6]/20 text-[#F8FAFC]"
                : "border-[#2B2B42] bg-[#171725] text-[#94A3B8] hover:text-[#F8FAFC]"
            }`}
          >
            <span>{tab.label}</span>
            <span className="rounded-md bg-[#0D0D17] px-1.5 py-0.5 font-mono text-[11px] text-[#22D3EE]">
              {tab.count}
            </span>
          </button>
        ))}
      </div>

      {/* Search & Type Filter */}
      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#94A3B8]" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by asset name, ID, or type..."
            className="w-full rounded-xl border border-[#2B2B42] bg-[#171725] py-2 pl-9 pr-3 text-xs text-[#F8FAFC]"
          />
        </div>
        <select
          aria-label="Filter by asset category"
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="rounded-xl border border-[#2B2B42] bg-[#171725] px-3 py-2 text-xs text-[#F8FAFC]"
        >
          <option value="all">All Asset Categories</option>
          {assetTypes.map((t) => (
            <option key={t} value={t}>
              {t.replace(/_/g, " ")}
            </option>
          ))}
        </select>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          icon={ShieldCheck}
          title="No assets in this review queue"
          description="Select another tab or category to inspect other assets."
        />
      ) : (
        <div className="space-y-4">
          {filtered.map((item) => {
            const key = `${item.asset_type}::${item.asset_id}`;
            const isVisual =
              item.asset_path &&
              item.asset_path.startsWith("assets/") &&
              /\.(svg|png|jpg|jpeg|webp)$/i.test(item.asset_path);
            const isVoice = item.asset_type === "voice_profile";
            const confirmed = Boolean(confirmMap[key]);
            const hist = item.ledger_record?.history ?? [];

            return (
              <article
                key={key}
                className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-4 sm:p-5"
              >
                <div className="grid grid-cols-1 gap-4 lg:grid-cols-12 lg:items-center">
                  {/* Preview box */}
                  <div className="lg:col-span-3">
                    {isVisual ? (
                      <div className="flex aspect-video items-center justify-center overflow-hidden rounded-xl border border-[#2B2B42] bg-[#0D0D17] p-2">
                        <img
                          src={mediaUrls.assetPreview(item.asset_path)}
                          alt={item.display_name}
                          loading="lazy"
                          className="max-h-full max-w-full object-contain"
                        />
                      </div>
                    ) : isVoice ? (
                      <div className="rounded-xl border border-[#2B2B42] bg-[#0D0D17] p-3">
                        <p className="mb-1.5 text-[11px] font-medium text-[#22D3EE]">
                          Voice Sample Preview
                        </p>
                        <audio
                          controls
                          preload="none"
                          src={mediaUrls.voiceSample(item.asset_id)}
                          className="h-8 w-full"
                        />
                      </div>
                    ) : (
                      <div className="flex aspect-video items-center justify-center rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 text-center text-xs text-[#94A3B8]">
                        {item.asset_type.replace(/_/g, " ")} handler
                      </div>
                    )}
                  </div>

                  {/* Details */}
                  <div className="space-y-2 lg:col-span-5">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-sm font-bold text-[#F8FAFC]">
                        {item.display_name}
                      </h2>
                      <StatusBadge status={item.effective_status} />
                    </div>
                    <p className="font-mono text-[11px] text-[#94A3B8]">
                      {item.asset_type} • {item.asset_id} • v{item.version} • SHA{" "}
                      {item.current_checksum.slice(0, 12)}
                    </p>
                    {item.stale_invalidated ? (
                      <p className="inline-flex items-center gap-1.5 text-xs text-[#FBBF24]">
                        <AlertTriangle className="h-3.5 w-3.5" />
                        Previous approval invalidated due to updated asset version/checksum.
                      </p>
                    ) : null}
                    {item.ledger_record ? (
                      <p className="text-xs text-[#94A3B8]">
                        Last reviewed by{" "}
                        <span className="text-[#F8FAFC]">{item.ledger_record.reviewer}</span>{" "}
                        ({formatShortDate(item.ledger_record.reviewed_at)})
                        {item.ledger_record.comments
                          ? ` — "${item.ledger_record.comments}"`
                          : ""}
                      </p>
                    ) : null}
                    {hist.length > 0 ? (
                      <button
                        type="button"
                        onClick={() =>
                          setHistoryOpenKey((cur) => (cur === key ? null : key))
                        }
                        className="inline-flex items-center gap-1 text-[11px] text-[#22D3EE] hover:underline"
                      >
                        <History className="h-3 w-3" />
                        {historyOpenKey === key
                          ? "Hide review history"
                          : `Show history (${hist.length})`}
                      </button>
                    ) : null}
                    {historyOpenKey === key && hist.length > 0 ? (
                      <ul className="space-y-1 rounded-lg bg-[#0D0D17] p-2.5 text-[11px] text-[#94A3B8]">
                        {hist.map((h, i) => (
                          <li key={i}>
                            {h.review_status} by {h.reviewer} ({formatShortDate(h.reviewed_at)})
                            {h.comments ? `: ${h.comments}` : ""}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </div>

                  {/* Review Action Controls */}
                  <div className="space-y-2 rounded-xl border border-[#2B2B42] bg-[#202032] p-3 lg:col-span-4">
                    <input
                      type="text"
                      value={commentsMap[key] || ""}
                      onChange={(e) =>
                        setCommentsMap((m) => ({ ...m, [key]: e.target.value }))
                      }
                      placeholder="Review comments..."
                      className="w-full rounded-lg border border-[#2B2B42] bg-[#0D0D17] px-2.5 py-1.5 text-xs text-[#F8FAFC]"
                    />
                    <label className="flex items-center gap-2 text-xs text-[#F8FAFC]">
                      <input
                        type="checkbox"
                        checked={confirmed}
                        onChange={(e) =>
                          setConfirmMap((m) => ({ ...m, [key]: e.target.checked }))
                        }
                        className="accent-[#8B5CF6]"
                      />
                      <span>Confirm explicit human review</span>
                    </label>
                    <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
                      <button
                        type="button"
                        disabled={!confirmed || reviewMutation.isPending}
                        onClick={() =>
                          reviewMutation.mutate({ item, status: "approved" })
                        }
                        className="rounded-lg bg-[#22C55E]/20 py-1.5 text-[11px] font-semibold text-[#22C55E] disabled:opacity-40"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        disabled={!confirmed || reviewMutation.isPending}
                        onClick={() =>
                          reviewMutation.mutate({ item, status: "revision_required" })
                        }
                        className="rounded-lg bg-[#F59E0B]/20 py-1.5 text-[11px] font-semibold text-[#FBBF24] disabled:opacity-40"
                      >
                        Revision
                      </button>
                      <button
                        type="button"
                        disabled={!confirmed || reviewMutation.isPending}
                        onClick={() =>
                          reviewMutation.mutate({ item, status: "rejected" })
                        }
                        className="rounded-lg bg-[#EF4444]/20 py-1.5 text-[11px] font-semibold text-[#EF4444] disabled:opacity-40"
                      >
                        Reject
                      </button>
                      <button
                        type="button"
                        disabled={!confirmed || reviewMutation.isPending}
                        onClick={() =>
                          reviewMutation.mutate({ item, status: "pending_review" })
                        }
                        className="rounded-lg bg-[#171725] py-1.5 text-[11px] font-semibold text-[#94A3B8] disabled:opacity-40"
                      >
                        Pending
                      </button>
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
