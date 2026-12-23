import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Image as ImageIcon, Search, Upload, Sparkles, Info } from "lucide-react";
import { ApiError, mediaUrls, storytoonApi } from "../api/client";
import { useToast } from "../components/ToastProvider";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { ErrorAlert } from "../components/ErrorAlert";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState } from "../components/EmptyState";

export function BackgroundsPage() {
  const queryClient = useQueryClient();
  const { notify } = useToast();

  const [search, setSearch] = useState("");
  const [themeFilter, setThemeFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [showImportPanel, setShowImportPanel] = useState(false);

  // Magnific local upload / manifest form state
  const [importMode, setImportMode] = useState<"upload" | "manifest">("upload");
  const [assetKind, setAssetKind] = useState<"background" | "prop">("background");
  const [assetId, setAssetId] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [locationType, setLocationType] = useState("forest_clearing");
  const [themeId, setThemeId] = useState("panchatantra_enchanted_forest_v1");
  const [groundY, setGroundY] = useState(940);
  const [promptNotes, setPromptNotes] = useState("");
  const [relativePath, setRelativePath] = useState("assets/themes/panchatantra/magnific_imports/backgrounds/");
  const [uploadFilename, setUploadFilename] = useState("");
  const [uploadBase64, setUploadBase64] = useState("");

  const bgsQuery = useQuery({
    queryKey: ["backgrounds"],
    queryFn: () => storytoonApi.getBackgrounds(),
  });
  const themesQuery = useQuery({
    queryKey: ["themes"],
    queryFn: storytoonApi.getThemes,
  });
  const magnificQuery = useQuery({
    queryKey: ["magnific"],
    queryFn: storytoonApi.getMagnificCapabilities,
  });

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (bgsQuery.data?.backgrounds ?? []).filter((bg) => {
      const isMagnific = bg.source_attribution.toLowerCase().includes("magnific");
      if (themeFilter !== "all" && bg.theme_id !== themeFilter) return false;
      if (statusFilter !== "all" && bg.approval_status !== statusFilter) return false;
      if (sourceFilter === "magnific" && !isMagnific) return false;
      if (sourceFilter === "svg" && isMagnific) return false;
      if (!q) return true;
      return (
        bg.display_name.toLowerCase().includes(q) ||
        bg.background_id.toLowerCase().includes(q) ||
        bg.location_type.toLowerCase().includes(q) ||
        bg.scene_description.toLowerCase().includes(q)
      );
    });
  }, [bgsQuery.data, search, themeFilter, statusFilter, sourceFilter]);

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (importMode === "upload") {
        if (!uploadFilename || !uploadBase64) {
          throw new Error("Choose a PNG, JPG, WEBP, or SVG file exported from Magnific AI.");
        }
        return storytoonApi.uploadMagnificFile({
          asset_kind: assetKind,
          asset_id: assetId.trim(),
          display_name: displayName.trim(),
          theme_id: themeId,
          filename: uploadFilename,
          content_base64: uploadBase64,
          location_type: locationType,
          scene_description: promptNotes.trim() || `${displayName.trim()} imported artwork`,
          ground_alignment_y: groundY,
          source_prompt_notes: promptNotes.trim(),
          licensing_info: "magnific_ai_artist_imported_pending_review",
          register_asset: true,
        });
      }
      return storytoonApi.importMagnificManifest(
        {
          asset_kind: assetKind,
          asset_id: assetId.trim(),
          display_name: displayName.trim(),
          theme_id: themeId,
          relative_asset_path: relativePath.trim(),
          location_type: locationType,
          scene_description: promptNotes.trim(),
          width: 1920,
          height: 1080,
          ground_alignment_y: groundY,
          source_prompt_notes: promptNotes.trim(),
          licensing_info: "magnific_ai_artist_imported_pending_review",
        },
        true,
      );
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["backgrounds"] });
      queryClient.invalidateQueries({ queryKey: ["assetsInventory"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      setShowImportPanel(false);
      setAssetId("");
      setDisplayName("");
      setUploadFilename("");
      setUploadBase64("");
      notify(
        "success",
        "Magnific artwork registered as pending_review",
        "Human review is required before production rendering.",
      );
    },
    onError: (err) => {
      notify(
        "error",
        "Import failed",
        err instanceof ApiError || err instanceof Error ? err.message : "Could not register Magnific artwork.",
      );
    },
  });

  const handleFilePick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (!f) return;
    setUploadFilename(f.name);
    if (!displayName.trim()) {
      setDisplayName(f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " "));
    }
    if (!assetId.trim()) {
      setAssetId(
        f.name
          .replace(/\.[^.]+$/, "")
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, "_")
          .replace(/^_+|_+$/g, "")
          .slice(0, 64),
      );
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setUploadBase64(reader.result);
      }
    };
    reader.readAsDataURL(f);
  };

  if (bgsQuery.isLoading) {
    return <LoadingSkeleton cards={3} rows={3} />;
  }
  if (bgsQuery.isError) {
    return (
      <ErrorAlert
        title="Unable to load backgrounds"
        message={
          bgsQuery.error instanceof Error
            ? bgsQuery.error.message
            : "Backgrounds query failed."
        }
        onRetry={() => bgsQuery.refetch()}
      />
    );
  }

  const mag = magnificQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div>
          <h1 className="text-2xl font-bold text-[#F8FAFC]">Background Library</h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Explore 1920x1080 Panchatantra storybook environments, ground placement metadata, and local Magnific AI artwork imports.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setShowImportPanel((v) => !v)}
          className="inline-flex items-center gap-2 rounded-xl bg-[#8B5CF6] px-4 py-2.5 text-xs font-semibold text-white shadow-glow hover:bg-[#7C3AED]"
        >
          <Upload className="h-4 w-4" />
          {showImportPanel ? "Close Magnific Import" : "Import Magnific AI Artwork"}
        </button>
      </div>

      {/* Magnific AI Extension Honesty Notice */}
      {mag ? (
        <div className="flex items-start gap-3 rounded-2xl border border-[#22D3EE]/30 bg-[#171725] p-4 text-xs">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#22D3EE]" />
          <div className="space-y-1">
            <p className="font-semibold text-[#F8FAFC]">
              Magnific AI Import Extension ({mag.live_image_generation_implemented ? "Live" : "Local Import Only"})
            </p>
            <p className="text-[#94A3B8]">{mag.note}</p>
          </div>
        </div>
      ) : null}

      {/* Magnific Import Form */}
      {showImportPanel ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            uploadMutation.mutate();
          }}
          className="rounded-2xl border border-[#8B5CF6]/40 bg-[#171725] p-5 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-base font-semibold text-[#F8FAFC]">
              Import &amp; Register Magnific Artwork (Always Pending Human Review)
            </h2>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setImportMode("upload")}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
                  importMode === "upload"
                    ? "bg-[#8B5CF6] text-white"
                    : "bg-[#202032] text-[#94A3B8]"
                }`}
              >
                Upload File
              </button>
              <button
                type="button"
                onClick={() => setImportMode("manifest")}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
                  importMode === "manifest"
                    ? "bg-[#8B5CF6] text-white"
                    : "bg-[#202032] text-[#94A3B8]"
                }`}
              >
                Existing Disk Path Manifest
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label className="block text-xs text-[#94A3B8]">Asset Kind</label>
              <select
                value={assetKind}
                onChange={(e) => setAssetKind(e.target.value as "background" | "prop")}
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
              >
                <option value="background">Background (min 1920x1080)</option>
                <option value="prop">Prop</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8]">Asset ID (`[a-z0-9_]+`)</label>
              <input
                type="text"
                required
                value={assetId}
                onChange={(e) => setAssetId(e.target.value)}
                placeholder="magnific_lotus_glade_v1"
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 font-mono text-xs text-[#22D3EE]"
              />
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8]">Display Name</label>
              <input
                type="text"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="Lotus Glade Clearing"
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
              />
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8]">Theme</label>
              <select
                value={themeId}
                onChange={(e) => setThemeId(e.target.value)}
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
              >
                {(themesQuery.data?.themes ?? []).map((t) => (
                  <option key={t.theme_id} value={t.theme_id}>
                    {t.theme_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8]">Location Type</label>
              <input
                type="text"
                value={locationType}
                onChange={(e) => setLocationType(e.target.value)}
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
              />
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8]">Ground Y (px)</label>
              <input
                type="number"
                value={groundY}
                onChange={(e) => setGroundY(Number(e.target.value))}
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
              />
            </div>
          </div>

          {importMode === "upload" ? (
            <div>
              <label className="block text-xs text-[#94A3B8]">
                Artwork File (.png, .jpg, .jpeg, .webp, .svg — max 12 MB)
              </label>
              <input
                type="file"
                accept=".png,.jpg,.jpeg,.webp,.svg"
                onChange={handleFilePick}
                className="mt-1.5 block w-full text-xs text-[#94A3B8] file:mr-4 file:rounded-xl file:border-0 file:bg-[#202032] file:px-4 file:py-2 file:text-xs file:font-semibold file:text-[#F8FAFC]"
              />
              {uploadFilename ? (
                <p className="mt-1 text-xs text-[#22C55E]">Selected: {uploadFilename}</p>
              ) : null}
            </div>
          ) : (
            <div>
              <label className="block text-xs text-[#94A3B8]">
                Relative Path Under `assets/`
              </label>
              <input
                type="text"
                required
                value={relativePath}
                onChange={(e) => setRelativePath(e.target.value)}
                className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 font-mono text-xs text-[#F8FAFC]"
              />
            </div>
          )}

          <div>
            <label className="block text-xs text-[#94A3B8]">Scene Description / Artist Prompt Notes</label>
            <input
              type="text"
              value={promptNotes}
              onChange={(e) => setPromptNotes(e.target.value)}
              placeholder="Sunlit Panchatantra forest background imported for manual review"
              className="mt-1 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2 text-xs text-[#F8FAFC]"
            />
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={uploadMutation.isPending}
              className="rounded-xl bg-[#8B5CF6] px-5 py-2 text-xs font-semibold text-white hover:bg-[#7C3AED] disabled:opacity-50"
            >
              {uploadMutation.isPending
                ? "Validating & Registering..."
                : "Register Imported Asset (Pending Review)"}
            </button>
          </div>
        </form>
      ) : null}

      {/* Filter Bar */}
      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#94A3B8]" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search backgrounds (forest clearing, bamboo, waterfall, hill...)"
            className="w-full rounded-xl border border-[#2B2B42] bg-[#171725] py-2 pl-9 pr-3 text-xs text-[#F8FAFC]"
          />
        </div>
        <select
          aria-label="Filter backgrounds by source"
          value={sourceFilter}
          onChange={(e) => setSourceFilter(e.target.value)}
          className="rounded-xl border border-[#2B2B42] bg-[#171725] px-3 py-2 text-xs text-[#F8FAFC]"
        >
          <option value="all">All Artwork Sources</option>
          <option value="svg">Programmatic SVG</option>
          <option value="magnific">Magnific AI Imported</option>
        </select>
        <select
          aria-label="Filter backgrounds by theme"
          value={themeFilter}
          onChange={(e) => setThemeFilter(e.target.value)}
          className="rounded-xl border border-[#2B2B42] bg-[#171725] px-3 py-2 text-xs text-[#F8FAFC]"
        >
          <option value="all">All Themes</option>
          {(themesQuery.data?.themes ?? []).map((t) => (
            <option key={t.theme_id} value={t.theme_id}>
              {t.theme_name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter backgrounds by approval status"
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

      {filtered.length === 0 ? (
        <EmptyState
          icon={ImageIcon}
          title="No matching backgrounds"
          description="Adjust your search term or filters to inspect registered environments."
        />
      ) : (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
          {filtered.map((bg) => {
            const isMagnific = bg.source_attribution.toLowerCase().includes("magnific");
            return (
              <article
                key={bg.background_id}
                className="overflow-hidden rounded-2xl border border-[#2B2B42] bg-[#171725] transition hover:border-[#8B5CF6]/50"
              >
                <div className="relative aspect-video bg-[#0D0D17]">
                  <img
                    src={mediaUrls.assetPreview(bg.asset_path)}
                    alt={bg.display_name}
                    loading="lazy"
                    className="h-full w-full object-cover"
                  />
                  <div className="absolute left-2.5 top-2.5">
                    <span
                      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                        isMagnific
                          ? "border-[#8B5CF6]/50 bg-[#8B5CF6]/30 text-[#F8FAFC]"
                          : "border-[#22D3EE]/40 bg-[#0D0D17]/85 text-[#22D3EE]"
                      }`}
                    >
                      <Sparkles className="h-3 w-3" />
                      {isMagnific ? "Magnific AI Import" : "Programmatic SVG"}
                    </span>
                  </div>
                  <div className="absolute right-2.5 top-2.5 rounded-full bg-[#0D0D17]/85 backdrop-blur-sm">
                    <StatusBadge status={bg.approval_status} />
                  </div>
                </div>

                <div className="space-y-2.5 p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-bold text-[#F8FAFC]">
                        {bg.display_name}
                      </h2>
                      <p className="font-mono text-[11px] text-[#94A3B8]">
                        {bg.background_id} • v{bg.version}
                      </p>
                    </div>
                    <span className="rounded-lg bg-[#202032] px-2 py-1 font-mono text-[11px] text-[#94A3B8]">
                      {bg.width}x{bg.height}
                    </span>
                  </div>

                  <p className="line-clamp-2 text-xs text-[#94A3B8]">
                    {bg.scene_description}
                  </p>

                  <div className="flex flex-wrap gap-1.5 text-[11px] text-[#94A3B8]">
                    <span className="rounded bg-[#202032] px-2 py-0.5 capitalize">
                      {bg.location_type.replace(/_/g, " ")}
                    </span>
                    <span className="rounded bg-[#202032] px-2 py-0.5 capitalize">
                      {bg.time_of_day}
                    </span>
                    <span className="rounded bg-[#202032] px-2 py-0.5">
                      Ground Y={bg.ground_alignment_y}
                    </span>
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
