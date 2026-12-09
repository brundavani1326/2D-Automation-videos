"""Final MP4 review playback gallery generator (`final_video_gallery.html`)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
REVIEW_VIDEO_DIR = PLAN_DIR / "videos" / "review"
PREVIEWS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "previews"
GALLERY_HTML_PATH = PREVIEWS_DIR / "final_video_gallery.html"


def _rel_from_previews(rel_to_root: str) -> str:
    return os.path.relpath(ROOT_DIR / rel_to_root, PREVIEWS_DIR).replace(os.sep, "/")


def generate_final_video_gallery_html(output_path: Path | None = None) -> Path:
    """Create `assets/themes/panchatantra/previews/final_video_gallery.html` with valid relative MP4 URLs."""
    out = output_path or GALLERY_HTML_PATH
    out.parent.mkdir(parents=True, exist_ok=True)

    en_manifest = json.loads((REVIEW_VIDEO_DIR / "the_elephant_who_forgot_his_strength_en_manifest.json").read_text(encoding="utf-8"))
    te_manifest = json.loads((REVIEW_VIDEO_DIR / "the_elephant_who_forgot_his_strength_te_manifest.json").read_text(encoding="utf-8"))
    checklist = json.loads((PLAN_DIR / "required_asset_approval_checklist.json").read_text(encoding="utf-8"))

    en_rel = _rel_from_previews(en_manifest["file_path"])
    te_rel = _rel_from_previews(te_manifest["file_path"])
    en_thumb = _rel_from_previews(en_manifest["thumbnail_path"])
    te_thumb = _rel_from_previews(te_manifest["thumbnail_path"])

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>StoryToon Phase 5 — Final Panchatantra Video Gallery (Review Export)</title>
<style>
  :root {{
    --bg: #0F172A; --card: #1E293B; --border: #334155; --text: #F8FAFC;
    --muted: #94A3B8; --accent: #F59E0B; --green: #22C55E; --blue: #38BDF8;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 24px; background: var(--bg); color: var(--text); font-family: 'Segoe UI', 'Noto Sans Telugu', system-ui, sans-serif; }}
  .wrap {{ max-width: 1420px; margin: 0 auto; }}
  .pill {{ display: inline-block; padding: 4px 12px; border-radius: 999px; font-size: 12px; font-weight: 700; background: rgba(245,158,11,0.16); color: #FBBF24; border: 1px solid rgba(245,158,11,0.4); }}
  .grid2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(540px, 1fr)); gap: 20px; margin-top: 18px; }}
  .vcard {{ background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 16px; }}
  video {{ width: 100%; aspect-ratio: 16 / 9; border-radius: 10px; background: #000; display: block; }}
  .meta {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 12px; font-size: 13px; color: var(--muted); }}
  .meta strong {{ color: var(--text); }}
  .actions {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 12px; align-items: center; }}
  a.btn, button {{ padding: 8px 14px; border-radius: 8px; background: var(--accent); color: #111827; font-weight: 700; font-size: 13px; text-decoration: none; border: none; cursor: pointer; }}
  button.sec {{ background: #334155; color: var(--text); }}
  .vstatus {{ font-size: 12px; color: var(--blue); margin-top: 8px; }}
  .vstatus.err {{ color: #FCA5A5; font-weight: 700; }}
</style>
</head>
<body>
<div class="wrap">
  <h1 style="margin:0 0 6px;">The Elephant Who Forgot His Strength — Final Video Gallery</h1>
  <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;">
    <span class="pill">EXPORT STATUS: REVIEW ONLY ({checklist['approved_count']}/{checklist['total_required_assets']} INDIVIDUAL ASSETS APPROVED)</span>
    <span style="color:var(--muted);font-size:13px;">Full HD 1920x1080 &bull; 30 FPS &bull; H.264 / AAC 48kHz &bull; Strictly Under 5 Minutes</span>
  </div>

  <div class="grid2">
    <div class="vcard">
      <h2 style="margin:0 0 10px;font-size:18px;">English Version (EN)</h2>
      <video id="video_en" controls preload="metadata" poster="{en_thumb}">
        <source src="{en_rel}" type="video/mp4" />
      </video>
      <div class="meta">
        <div><strong>Duration:</strong> {en_manifest['video_duration_seconds']:.3f}s ({en_manifest['decoded_frames']} frames)</div>
        <div><strong>Format:</strong> {en_manifest['resolution']} @ {en_manifest['fps']} FPS ({en_manifest['video_codec']}/{en_manifest['audio_codec']})</div>
        <div><strong>File Size:</strong> {en_manifest['file_size_mb']} MB ({en_manifest['file_size_bytes']} bytes)</div>
        <div><strong>Approval Status:</strong> {en_manifest['approval_status']}</div>
      </div>
      <div class="actions">
        <a class="btn" href="{en_rel}" target="_blank">Open EN MP4 Directly</a>
        <button class="sec" onclick="fullscreenVideo('video_en')">Fullscreen EN</button>
      </div>
      <div class="vstatus" id="st_en">Loading metadata...</div>
    </div>

    <div class="vcard">
      <h2 style="margin:0 0 10px;font-size:18px;">Telugu Version (TE) — తన బలాన్ని మరచిన ఏనుగు</h2>
      <video id="video_te" controls preload="metadata" poster="{te_thumb}">
        <source src="{te_rel}" type="video/mp4" />
      </video>
      <div class="meta">
        <div><strong>Duration:</strong> {te_manifest['video_duration_seconds']:.3f}s ({te_manifest['decoded_frames']} frames)</div>
        <div><strong>Format:</strong> {te_manifest['resolution']} @ {te_manifest['fps']} FPS ({te_manifest['video_codec']}/{te_manifest['audio_codec']})</div>
        <div><strong>File Size:</strong> {te_manifest['file_size_mb']} MB ({te_manifest['file_size_bytes']} bytes)</div>
        <div><strong>Approval Status:</strong> {te_manifest['approval_status']}</div>
      </div>
      <div class="actions">
        <a class="btn" href="{te_rel}" target="_blank">Open TE MP4 Directly</a>
        <button class="sec" onclick="fullscreenVideo('video_te')">Fullscreen TE</button>
      </div>
      <div class="vstatus" id="st_te">Loading metadata...</div>
    </div>
  </div>
</div>

<script>
function fullscreenVideo(id) {{
  const el = document.getElementById(id);
  if (el && el.requestFullscreen) el.requestFullscreen();
}}
['en', 'te'].forEach(lang => {{
  const vid = document.getElementById('video_' + lang);
  const st = document.getElementById('st_' + lang);
  const ready = () => {{
    if (isFinite(vid.duration) && vid.duration > 0) {{
      st.className = 'vstatus';
      st.textContent = `Ready to play (${{vid.duration.toFixed(2)}}s | ${{vid.videoWidth}}x${{vid.videoHeight}})`;
    }}
  }};
  vid.addEventListener('loadedmetadata', ready);
  vid.addEventListener('canplay', ready);
  vid.addEventListener('error', () => {{
    st.className = 'vstatus err';
    st.textContent = 'Video failed to load (error ' + (vid.error ? vid.error.code : '?') + ')';
  }});
  if (vid.readyState >= 1) ready();
}});
</script>
</body>
</html>
"""
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    p = generate_final_video_gallery_html()
    print(f"Generated Final Video Gallery HTML at {p}")
