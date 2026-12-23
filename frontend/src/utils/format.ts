export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) {
    return "—";
  }
  const total = Math.max(0, Math.round(seconds));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${secs.toString().padStart(2, "0")} (${seconds.toFixed(1)}s)`;
}

export function formatShortDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function slugifyStoryId(title: string, suffix = ""): string {
  const base = title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 44);
  const core = base || "story";
  return suffix ? `${core}_${suffix}`.slice(0, 64) : core;
}

export function statusTone(status: string): "success" | "error" | "warning" | "info" | "neutral" {
  const s = status.toLowerCase();
  if (s === "approved" || s === "completed" || s === "production_approved") {
    return "success";
  }
  if (s === "rejected" || s === "failed" || s === "blocked_missing_assets") {
    return "error";
  }
  if (
    s === "pending_review" ||
    s === "pending_human_approval" ||
    s === "quota_wait" ||
    s === "revision_required" ||
    s === "revision_requested" ||
    s === "test_only" ||
    s === "review_only"
  ) {
    return "warning";
  }
  if (s === "running" || s === "queued" || s === "validated") {
    return "info";
  }
  return "neutral";
}
