import React, { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Sparkles,
  Upload,
  Languages,
  Clock,
  Sliders,
  CheckCircle2,
  FileText,
  ArrowRight,
} from "lucide-react";
import { ApiError, storytoonApi } from "../api/client";
import { useToast } from "../components/ToastProvider";
import { ErrorAlert } from "../components/ErrorAlert";
import { slugifyStoryId } from "../utils/format";

type LanguageSelection = "en" | "te" | "bilingual";

const SAMPLE_PROSE_TEMPLATE = `## Scene 1: Morning Walk in Bamboo Trail
[Background: bamboo_forest_v2]
Narrator: Sunlight glows gently through the tall green bamboo stalks.
Gajju (happy, walking): Good morning, Chikki! Look how peaceful the bamboo trail feels today.
Chikki (excited, talking): Good morning, Gajju! Let us walk slowly and enjoy the fresh breeze.

## Scene 2: Sharing Kind Words
[Background: forest_clearing_v2]
Koko (curious, listening): Hello friends! Are you exploring the forest clearing together?
Gajju (happy, talking): Yes, Koko! Walking calmly and listening to each other makes every morning joyful.
Chikki (happy, talking): Come join our walk! Kindness makes the forest shine brighter.`;

export function CreateCartoonPage() {
  const navigate = useNavigate();
  const { notify } = useToast();

  const [title, setTitle] = useState("");
  const [storyIdInput, setStoryIdInput] = useState("");
  const [moral, setMoral] = useState("Kindness and friendship bring lasting joy.");
  const [languageMode, setLanguageMode] = useState<LanguageSelection>("en");
  const [storyText, setStoryText] = useState("");
  const [teluguStoryText, setTeluguStoryText] = useState("");
  const [teluguTitle, setTeluguTitle] = useState("");
  const [themeId, setThemeId] = useState("panchatantra_enchanted_forest_v1");
  const [targetDuration, setTargetDuration] = useState(210);
  const [uploadedFileName, setUploadedFileName] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicateMatch, setDuplicateMatch] = useState<{
    storyId: string;
    existingTitle?: string | null;
    conflictField?: string | null;
    message: string;
  } | null>(null);

  const themesQuery = useQuery({
    queryKey: ["themes"],
    queryFn: storytoonApi.getThemes,
  });

  const resolvedSlug = useMemo(() => {
    const manual = storyIdInput
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9_]+/g, "_")
      .replace(/^_+|_+$/g, "");
    if (manual.length >= 2) return manual;
    const hash = Math.abs(
      Array.from(title).reduce((acc, ch) => (acc * 31 + ch.charCodeAt(0)) | 0, 7),
    )
      .toString(36)
      .slice(0, 5);
    return slugifyStoryId(title || "new_story", hash);
  }, [storyIdInput, title]);

  const submitMutation = useMutation({
    mutationFn: async () => {
      setFormError(null);
      setDuplicateMatch(null);
      if (languageMode === "bilingual") {
        const enId = `${resolvedSlug}_en`.slice(0, 64);
        const teId = `${resolvedSlug}_te`.slice(0, 64);
        const enRes = await storytoonApi.createOrUpdateStory({
          story_id: enId,
          title: title.trim(),
          story_text: storyText.trim(),
          moral: moral.trim(),
          language: "en",
          theme_id: themeId,
          target_duration_seconds: targetDuration,
          auto_analyze: true,
        });
        const teRes = await storytoonApi.createOrUpdateStory({
          story_id: teId,
          title: (teluguTitle.trim() || `${title.trim()} (Telugu)`).slice(0, 160),
          story_text: teluguStoryText.trim(),
          moral: moral.trim(),
          language: "te",
          theme_id: themeId,
          target_duration_seconds: targetDuration,
          auto_analyze: true,
        });
        return { mode: "bilingual" as const, primaryId: enRes.story.story_id, secondaryId: teRes.story.story_id };
      }

      const res = await storytoonApi.createOrUpdateStory({
        story_id: resolvedSlug,
        title: title.trim(),
        story_text: storyText.trim(),
        moral: moral.trim(),
        language: languageMode,
        theme_id: themeId,
        target_duration_seconds: targetDuration,
        auto_analyze: true,
      });
      return { mode: "single" as const, primaryId: res.story.story_id, secondaryId: null };
    },
    onSuccess: (res) => {
      notify(
        "success",
        res.mode === "bilingual"
          ? "English & Telugu scripts analyzed"
          : "Story analyzed successfully",
        res.secondaryId
          ? `Created paired stories ${res.primaryId} & ${res.secondaryId}.`
          : `Saved blueprint & asset readiness for ${res.primaryId}.`,
      );
      const query = res.secondaryId
        ? `?storyId=${encodeURIComponent(res.primaryId)}&companionId=${encodeURIComponent(res.secondaryId)}`
        : `?storyId=${encodeURIComponent(res.primaryId)}`;
      navigate(`/storyboard${query}`);
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 409) {
        const d =
          typeof err.detail === "object" && err.detail !== null
            ? (err.detail as Record<string, unknown>)
            : null;
        const regexMatch = err.message.match(/existing ['"]([^'"]+)['"]/i);
        const existingStoryId =
          (d && typeof d.existing_story_id === "string" && d.existing_story_id) ||
          (regexMatch ? regexMatch[1] : "");
        if (existingStoryId) {
          setFormError(null);
          setDuplicateMatch({
            storyId: existingStoryId,
            existingTitle:
              d && typeof d.existing_title === "string" ? d.existing_title : null,
            conflictField:
              d && typeof d.conflict_field === "string" ? d.conflict_field : null,
            message: err.message,
          });
          notify(
            "info",
            "Matching story already exists",
            `Open existing story '${existingStoryId}' to continue.`,
          );
          return;
        }
      }
      const msg =
        err instanceof ApiError || err instanceof Error
          ? err.message
          : "Story analysis failed.";
      setFormError(msg);
      notify("error", "Could not analyze story", msg);
    },
  });

  const handleScriptUpload = async (
    event: React.ChangeEvent<HTMLInputElement>,
    target: "primary" | "telugu" = "primary",
  ) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
    if (!["txt", "md", "markdown", "json"].includes(ext)) {
      setFormError("Only .txt, .md, and .json script files are supported.");
      return;
    }
    const content = await file.text();
    let detectedTeluguSwitch = false;
    if (ext === "json") {
      try {
        const parsed = JSON.parse(content) as Record<string, unknown>;
        if (typeof parsed.title === "string" && !title.trim()) {
          setTitle(parsed.title);
        }
        if (typeof parsed.moral === "string") {
          setMoral(parsed.moral);
        }
        const formatted = JSON.stringify(parsed, null, 2);
        if (target === "telugu") setTeluguStoryText(formatted);
        else setStoryText(formatted);
      } catch {
        setFormError("Uploaded JSON file is malformed.");
        return;
      }
    } else {
      if (target === "telugu") {
        setTeluguStoryText(content);
      } else {
        setStoryText(content);
        const teChars = (content.match(/[\u0C00-\u0C7F]/g) || []).length;
        if (languageMode === "en" && teChars >= 12) {
          setLanguageMode("te");
          detectedTeluguSwitch = true;
        }
      }
      if (!title.trim()) {
        for (const rawLine of content.split(/\r?\n/)) {
          const ln = rawLine.trim();
          if (ln.startsWith("# ")) {
            setTitle(ln.slice(2).trim());
            break;
          }
          if (/^(?:title:|శీర్షిక:)/i.test(ln)) {
            setTitle(ln.split(":", 2)[1]?.trim() || "");
            break;
          }
        }
      }
      for (const rawLine of content.split(/\r?\n/)) {
        const ln = rawLine.trim();
        if (/^(?:moral:|నీతి:)/i.test(ln)) {
          const extractedMoral = ln.slice(ln.indexOf(":") + 1).trim();
          if (extractedMoral) setMoral(extractedMoral);
          break;
        }
      }
    }
    setUploadedFileName(file.name);
    setFormError(null);
    setDuplicateMatch(null);
    notify(
      "info",
      detectedTeluguSwitch ? "Telugu script detected" : "Script file loaded",
      detectedTeluguSwitch
        ? `${file.name} loaded and Language Mode switched to Telugu (te).`
        : `${file.name} loaded cleanly.`,
    );
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setDuplicateMatch(null);
    if (title.trim().length < 2) {
      setFormError("Please enter a story title (at least 2 characters).");
      return;
    }
    const trimmedText = storyText.trim();
    if (trimmedText.length < 10) {
      setFormError("Please enter at least 10 characters of story or script text.");
      return;
    }
    if (!trimmedText.includes("\n") && /^[^\s"']+\.(md|markdown|txt|json)$/i.test(trimmedText)) {
      setFormError(
        "It looks like a file path was entered into the Story Editor. Use 'Upload TXT / MD / JSON' above or paste the script contents directly.",
      );
      return;
    }
    if (languageMode === "en" && (trimmedText.match(/[\u0C00-\u0C7F]/g) || []).length >= 20) {
      setFormError(
        "Telugu Unicode script detected while English mode is selected. Please select Telugu or Bilingual mode.",
      );
      return;
    }
    if (languageMode === "bilingual" && teluguStoryText.trim().length < 10) {
      setFormError(
        "Bilingual mode requires Telugu story/script text so paired English and Telugu jobs can be created cleanly.",
      );
      return;
    }
    submitMutation.mutate();
  };

  const themes = themesQuery.data?.themes ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="text-2xl font-bold text-[#F8FAFC]">
            Create New Cartoon
          </h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Enter original prose or structured TXT/Markdown/JSON scripts.
            Your exact dialogue text is preserved through deterministic blueprint analysis.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            if (!title.trim()) setTitle("Morning Walk on the Bamboo Trail");
            setStoryText(SAMPLE_PROSE_TEMPLATE);
            notify("info", "Starter template inserted", "Edit or replace with your own story.");
          }}
          className="inline-flex items-center gap-2 rounded-xl border border-[#2B2B42] bg-[#171725] px-3.5 py-2 text-xs font-medium text-[#22D3EE] hover:border-[#22D3EE]/50"
        >
          <FileText className="h-4 w-4" />
          Load Editable Example Script
        </button>
      </div>

      {formError ? (
        <ErrorAlert title="Validation Issue" message={formError} />
      ) : null}

      {duplicateMatch ? (
        <div
          role="region"
          aria-label="Matching Existing Story"
          className="rounded-2xl border border-[#22D3EE]/40 bg-[#171725] p-5 space-y-3"
        >
          <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <div>
              <p className="text-sm font-semibold text-[#22D3EE]">
                Matching Existing Story Found
              </p>
              <p className="mt-1 text-xs text-[#F8FAFC]">
                {duplicateMatch.existingTitle
                  ? `${duplicateMatch.existingTitle} `
                  : ""}
                <span className="font-mono text-[#94A3B8]">
                  ({duplicateMatch.storyId})
                </span>
              </p>
              <p className="mt-1 text-xs text-[#94A3B8]">
                {duplicateMatch.message} No duplicate record was created—continue directly using its existing storyboard.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() =>
                  navigate(
                    `/storyboard?storyId=${encodeURIComponent(duplicateMatch.storyId)}`,
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#8B5CF6] px-4 py-2 text-xs font-semibold text-white hover:bg-[#7C3AED]"
              >
                <span>Open Existing Story</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() =>
                  navigate(
                    `/generation?storyId=${encodeURIComponent(duplicateMatch.storyId)}`,
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-xl border border-[#2B2B42] bg-[#202032] px-3.5 py-2 text-xs font-medium text-[#F8FAFC] hover:border-[#22D3EE]"
              >
                <span>Generation Studio</span>
              </button>
            </div>
          </div>
        </div>
      ) : null}

      <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Main Editor Column */}
        <div className="space-y-5 lg:col-span-2">
          <div className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5 space-y-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="story-title"
                  className="block text-xs font-semibold uppercase tracking-wider text-[#94A3B8]"
                >
                  Story Title *
                </label>
                <input
                  id="story-title"
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g., Gajju and the Quiet Bamboo Walk"
                  className="mt-1.5 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3.5 py-2.5 text-sm text-[#F8FAFC] placeholder-[#94A3B8]/50 focus:border-[#8B5CF6] focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="story-id"
                  className="block text-xs font-semibold uppercase tracking-wider text-[#94A3B8]"
                >
                  Story ID Slug (auto if blank)
                </label>
                <input
                  id="story-id"
                  type="text"
                  value={storyIdInput}
                  onChange={(e) => setStoryIdInput(e.target.value)}
                  placeholder={resolvedSlug}
                  className="mt-1.5 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3.5 py-2.5 font-mono text-xs text-[#22D3EE] placeholder-[#94A3B8]/50 focus:border-[#8B5CF6] focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="story-moral"
                className="block text-xs font-semibold uppercase tracking-wider text-[#94A3B8]"
              >
                Moral Message
              </label>
              <input
                id="story-moral"
                type="text"
                value={moral}
                onChange={(e) => setMoral(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3.5 py-2 text-sm text-[#F8FAFC] focus:border-[#8B5CF6] focus:outline-none"
              />
            </div>

            <div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label
                  htmlFor="story-editor"
                  className="block text-xs font-semibold uppercase tracking-wider text-[#94A3B8]"
                >
                  {languageMode === "te"
                    ? "Telugu Story / Script Text *"
                    : languageMode === "bilingual"
                      ? "English Story / Script Text *"
                      : "Story / Script Editor *"}
                </label>
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#2B2B42] bg-[#202032] px-3 py-1 text-xs font-medium text-[#F8FAFC] hover:border-[#8B5CF6]">
                  <Upload className="h-3.5 w-3.5 text-[#22D3EE]" />
                  <span>Upload TXT / MD / JSON</span>
                  <input
                    type="file"
                    accept=".txt,.md,.markdown,.json"
                    className="hidden"
                    onChange={(e) => handleScriptUpload(e, "primary")}
                  />
                </label>
              </div>
              <textarea
                id="story-editor"
                required
                rows={12}
                value={storyText}
                onChange={(e) => setStoryText(e.target.value)}
                placeholder="Write natural children's story prose with quoted dialogue, or structured ## Scene / Speaker (emotion, action): Dialogue..."
                className="studio-scrollbar mt-2 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] p-4 font-sans text-sm leading-relaxed text-[#F8FAFC] placeholder-[#94A3B8]/50 focus:border-[#8B5CF6] focus:outline-none"
              />
              <div className="mt-2 flex flex-wrap items-center justify-between text-xs text-[#94A3B8]">
                <span>
                  {uploadedFileName
                    ? `Loaded file: ${uploadedFileName}`
                    : "Supports plain prose, Markdown scenes, or schema JSON"}
                </span>
                <span>
                  {storyText.trim()
                    ? `${storyText.trim().split(/\s+/).length} words`
                    : "0 words"}
                </span>
              </div>
            </div>

            {languageMode === "bilingual" ? (
              <div className="space-y-3 rounded-2xl border border-[#22D3EE]/30 bg-[#0D0D17]/70 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-[#22D3EE]">
                      Paired Telugu Script (Separate TE Job)
                    </p>
                    <p className="text-xs text-[#94A3B8]">
                      Bilingual workflow registers `{resolvedSlug}_en` and `{resolvedSlug}_te` cleanly for independent voice synthesis &amp; rendering.
                    </p>
                  </div>
                  <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#2B2B42] bg-[#202032] px-3 py-1 text-xs font-medium text-[#F8FAFC] hover:border-[#22D3EE]">
                    <Upload className="h-3.5 w-3.5 text-[#22D3EE]" />
                    <span>Upload TE Script</span>
                    <input
                      type="file"
                      accept=".txt,.md,.markdown,.json"
                      className="hidden"
                      onChange={(e) => handleScriptUpload(e, "telugu")}
                    />
                  </label>
                </div>
                <input
                  type="text"
                  value={teluguTitle}
                  onChange={(e) => setTeluguTitle(e.target.value)}
                  placeholder="Optional Telugu story title"
                  className="w-full rounded-xl border border-[#2B2B42] bg-[#171725] px-3.5 py-2 text-sm text-[#F8FAFC] placeholder-[#94A3B8]/50 focus:border-[#22D3EE] focus:outline-none"
                />
                <textarea
                  rows={8}
                  value={teluguStoryText}
                  onChange={(e) => setTeluguStoryText(e.target.value)}
                  placeholder="Enter Telugu script lines (e.g., ## Scene 1 ... గజ్జు (happy, talking): ...)"
                  className="studio-scrollbar w-full rounded-xl border border-[#2B2B42] bg-[#171725] p-3.5 text-sm leading-relaxed text-[#F8FAFC] placeholder-[#94A3B8]/50 focus:border-[#22D3EE] focus:outline-none"
                />
              </div>
            ) : null}
          </div>
        </div>

        {/* Settings & Dialogue Profile Sidebar */}
        <div className="space-y-5">
          <div className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5 space-y-4">
            <div className="flex items-center gap-2">
              <Sliders className="h-4 w-4 text-[#8B5CF6]" />
              <h2 className="text-sm font-semibold text-[#F8FAFC]">
                Production Configuration
              </h2>
            </div>

            <div>
              <span className="flex items-center gap-1.5 text-xs font-medium text-[#94A3B8]">
                <Languages className="h-3.5 w-3.5" /> Language Mode
              </span>
              <div className="mt-2 grid grid-cols-3 gap-2">
                {(
                  [
                    { id: "en", label: "English" },
                    { id: "te", label: "Telugu" },
                    { id: "bilingual", label: "Bilingual" },
                  ] as const
                ).map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setLanguageMode(opt.id)}
                    className={`rounded-xl border px-3 py-2 text-xs font-semibold transition ${
                      languageMode === opt.id
                        ? "border-[#8B5CF6] bg-[#8B5CF6]/20 text-[#F8FAFC]"
                        : "border-[#2B2B42] bg-[#0D0D17] text-[#94A3B8] hover:text-[#F8FAFC]"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label
                htmlFor="theme-select"
                className="block text-xs font-medium text-[#94A3B8]"
              >
                Visual Theme (Database)
              </label>
              <select
                id="theme-select"
                value={themeId}
                onChange={(e) => setThemeId(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#2B2B42] bg-[#0D0D17] px-3 py-2.5 text-xs text-[#F8FAFC] focus:border-[#8B5CF6] focus:outline-none"
              >
                {themes.length === 0 ? (
                  <option value="panchatantra_enchanted_forest_v1">
                    panchatantra_enchanted_forest_v1
                  </option>
                ) : (
                  themes.map((t) => (
                    <option key={t.theme_id} value={t.theme_id}>
                      {t.theme_name}
                    </option>
                  ))
                )}
              </select>
            </div>

            <div>
              <div className="flex items-center justify-between text-xs">
                <span className="flex items-center gap-1.5 text-[#94A3B8]">
                  <Clock className="h-3.5 w-3.5" /> Target Duration
                </span>
                <span className="font-mono font-semibold text-[#22D3EE]">
                  {targetDuration}s / 300s max
                </span>
              </div>
              <input
                type="range"
                min={30}
                max={300}
                step={15}
                value={targetDuration}
                onChange={(e) => setTargetDuration(Number(e.target.value))}
                className="mt-2 w-full accent-[#8B5CF6]"
              />
              <p className="mt-1 text-[11px] text-[#94A3B8]">
                Recommended full episode range: 180–240 seconds.
              </p>
            </div>

            <div className="space-y-2 rounded-xl border border-[#2B2B42] bg-[#0D0D17] p-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-[#94A3B8]">Video Resolution</span>
                <span className="font-mono text-[#F8FAFC]">1920x1080 • 30 FPS</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[#94A3B8]">Subtitles</span>
                <span className="text-[#F8FAFC]">Auto UTF-8 EN / Telugu</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[#94A3B8]">Asset Selection</span>
                <span className="text-[#22C55E]">Automatic DB Resolver</span>
              </div>
            </div>
          </div>

          <div className="rounded-2xl border border-[#2B2B42] bg-[#171725] p-5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[#22D3EE]">
              Children&apos;s Dialogue Profile (Ages 4–12)
            </h3>
            <ul className="mt-3 space-y-2 text-xs text-[#94A3B8]">
              <li className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#22C55E]" />
                <span>At least 80% natural character dialogue</span>
              </li>
              <li className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#22C55E]" />
                <span>Simple actions only (walk, talk, listen, smile, turn)</span>
              </li>
              <li className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#22C55E]" />
                <span>Up to 3 principal animals &amp; zero unnecessary props</span>
              </li>
              <li className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#22C55E]" />
                <span>Draft saved for human storyboard approval before render</span>
              </li>
            </ul>

            <button
              type="submit"
              disabled={submitMutation.isPending}
              className="mt-5 flex w-full items-center justify-center gap-2 rounded-xl bg-[#8B5CF6] px-4 py-3 text-sm font-semibold text-white shadow-glow transition hover:bg-[#7C3AED] disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Sparkles className="h-4 w-4" />
              <span>
                {submitMutation.isPending ? "Analyzing Story..." : "Analyze Story"}
              </span>
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
