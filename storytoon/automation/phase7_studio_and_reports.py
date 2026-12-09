"""Phase 7 Automatic Audio & Master Timeline Review Studio, Validation & Audit Reports."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection, utc_now_iso
from storytoon.asset_repository import AssetRepository
from storytoon.automation.asset_registry import verify_all_preserved_mp4_checksums
from storytoon.automation.master_timeline_builder import build_master_timeline_bundle
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import PHASE4_DEMO_PATHS, write_sample_scripts

AUDIT_DIR = ROOT / "output" / "audit"
PHASE7_SAMPLES_DIR = ROOT / "stories" / "automation_phase7_samples"
PHASE7_OUT_DIR = ROOT / "output" / "automation_phase7"
STUDIO_HTML_PATH = (
    ROOT / "assets" / "themes" / "panchatantra" / "previews" / "automatic_audio_timeline_studio.html"
)

AUDIO_SYNTH_VAL_PATH = AUDIT_DIR / "audio_synthesis_validation_report.json"
TIMELINE_VAL_PATH = AUDIT_DIR / "timeline_validation_report.json"
SPEECH_CACHE_REPORT_PATH = AUDIT_DIR / "speech_cache_report.json"
PHASE7_REPORT_JSON_PATH = AUDIT_DIR / "automation_phase7_report.json"
PHASE7_REPORT_MD_PATH = AUDIT_DIR / "automation_phase7_report.md"


def write_cached_demo_script() -> Path:
    """Write a short Panchatantra script whose lines match exact verified archived Gemini audio."""
    PHASE7_SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    demo_md = PHASE7_SAMPLES_DIR / "cached_real_speech_demo.md"
    demo_md.write_text(
        "# Forest Morning and Mango Promise\n"
        "Moral: Sharing and friendship brighten every Panchatantra forest morning.\n\n"
        "## Scene 1: Shady Forest Trail\n"
        "[Background: Winding forest pathway]\n"
        "[Lighting: morning]\n"
        "Narrator: In a bright green Panchatantra forest lived three cheerful friends: calm Gajju the elephant, kind Chikki the squirrel, and playful Koko the monkey.\n"
        "Chikki (happy, walking): Good morning, Gajju and Koko! The forest sunshine feels so sweet today—shall we explore the shady clearing together?\n"
        "Gajju (happy, talking): Of course, Chikki! Whenever the three of us walk together, every forest path feels warm and joyful.\n\n"
        "## Scene 2: Sunlit Banyan Clearing\n"
        "[Background: Peaceful sunlit forest clearing]\n"
        "[Lighting: golden_hour]\n"
        "Koko (happy, walking): I make a promise today: from now on, I will always share every sweet treat with my dear friends!\n",
        encoding="utf-8",
    )
    return demo_md


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def _rel_from_studio(path_str: str | None) -> str | None:
    if not path_str:
        return None
    p = Path(path_str)
    if p.is_absolute():
        try:
            rel = p.resolve().relative_to(ROOT.resolve()).as_posix()
        except ValueError:
            rel = p.as_posix()
    else:
        rel = p.as_posix()
    return f"../../../../{rel}"


def generate_automatic_audio_timeline_studio(bundles: dict[str, dict[str, Any]]) -> Path:
    """Create interactive HTML Audio & Master Timeline Review Studio with real SVG & <audio> playback."""
    char_svgs: dict[str, dict[str, Any]] = {}
    bg_svgs: dict[str, str] = {}
    ui_stories: dict[str, Any] = {}

    for key, bundle in bundles.items():
        plan = bundle["resolved_scene_plan"]
        tl = bundle.get("master_timeline")
        manifest = bundle["audio_manifest"]
        cache_rep = bundle["speech_cache_report"]

        for cid, cinfo in plan["selected_characters"].items():
            if cid not in char_svgs:
                char_svgs[cid] = {
                    "svg": _strip_xml_decl((ROOT / cinfo["asset_path"]).read_text(encoding="utf-8")),
                    "rig": json.loads((ROOT / cinfo["rig_json_path"]).read_text(encoding="utf-8")),
                }
        for sc in plan["scenes"]:
            bgs = sc["selected_background"]
            if bgs.get("resolved"):
                bid = bgs["background_id"]
                if bid not in bg_svgs:
                    bg_svgs[bid] = _strip_xml_decl((ROOT / bgs["asset_path"]).read_text(encoding="utf-8"))

        audio_by_turn: dict[tuple[str, str], dict[str, Any]] = {
            (e["scene_id"], e["turn_id"]): e for e in manifest.get("entries", [])
        }
        compact_frames: list[dict[str, Any]] = []
        if tl:
            # Sample every 3 frames (0.1 s resolution) so HTML remains compact & responsive across 3+ min stories
            for f in tl["frames"]:
                if f["frame"] % 3 == 0 or f["frame"] == tl["total_frames"] - 1:
                    compact_frames.append({
                        "frame": f["frame"],
                        "t": f["time_seconds"],
                        "sid": f["scene_id"],
                        "bid": f["background_id"],
                        "spk": f["speaker_id"],
                        "sub": f["subtitle"],
                        "chars": {
                            cid: {
                                "x": round(cp["x"], 1),
                                "y": round(cp["y"], 1),
                                "s": round(cp["scale"], 3),
                                "f": cp["facing"],
                                "st": cp["state"],
                                "m": cp["viseme"],
                                "mo": round(cp["mouth_openness"], 2),
                                "is_spk": cp["is_speaking"],
                            }
                            for cid, cp in f["characters"].items()
                        },
                    })

        ui_stories[key] = {
            "key": key,
            "story_id": plan["story_id"],
            "title": plan["title"],
            "language": plan["language"],
            "completed": bundle["completed"],
            "reason": bundle.get("reason"),
            "audio_mode": manifest["mode"],
            "contains_mocked_audio": manifest["contains_mocked_audio"],
            "production_ready": bool(tl and tl["rendering_readiness"]["ready_for_production"]),
            "script_approval_status": plan["script_approval_status"],
            "cache_report": cache_rep,
            "total_duration_seconds": tl["total_duration_seconds"] if tl else 0.0,
            "total_frames": tl["total_frames"] if tl else 0,
            "mixed_audio_src": _rel_from_studio(tl["mixed_audio_path"]) if tl else None,
            "ambience_path": (bundle.get("mix_result") or {}).get("ambience_path"),
            "selected_voices": plan["selected_voices"],
            "scene_boundaries": tl["scene_boundaries"] if tl else [],
            "music_events": tl["music_and_sound_events"] if tl else [],
            "subtitles": tl["subtitles"] if tl else {"cues": [], "font_family": "Noto Sans Telugu"},
            "scenes": [
                {
                    "scene_id": sc["scene_id"],
                    "scene_number": sc["scene_number"],
                    "scene_title": sc["scene_title"],
                    "background_id": sc["selected_background"]["background_id"],
                    "character_positions": sc["character_positions"],
                    "dialogue": [
                        {
                            "turn_id": ev["turn_id"],
                            "speaker_id": ev["speaker_id"],
                            "emotion": ev["emotion"],
                            "action": ev["action"],
                            "text": ev["text"],
                            "voice_id": (plan["selected_voices"].get(ev["speaker_id"]) or {}).get("voice_id"),
                            "actual_duration_seconds": (audio_by_turn.get((sc["scene_id"], ev["turn_id"])) or {}).get("duration_seconds"),
                            "cache_status": (audio_by_turn.get((sc["scene_id"], ev["turn_id"])) or {}).get("status"),
                            "is_mocked": (audio_by_turn.get((sc["scene_id"], ev["turn_id"])) or {}).get("is_mocked"),
                            "wav_src": _rel_from_studio((audio_by_turn.get((sc["scene_id"], ev["turn_id"])) or {}).get("wav_path")),
                        }
                        for ev in sc["dialogue_events"]
                    ],
                }
                for sc in plan["scenes"]
            ],
            "frames": compact_frames,
        }

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>StoryToon Phase 7 — Automatic Audio &amp; Master Timeline Review Studio</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Noto Sans Telugu", "Segoe UI", Arial, sans-serif; background: #0b1220; color: #f8fafc; }}
  header {{
    padding: 14px 24px; background: #1e293b; border-bottom: 1px solid #334155;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
  }}
  header h1 {{ margin: 0; font-size: 19px; color: #fde68a; }}
  select, button {{
    background: #0f172a; color: #f8fafc; border: 1px solid #475569; border-radius: 8px;
    padding: 6px 11px; font-size: 13px; cursor: pointer;
  }}
  button:hover {{ border-color: #38bdf8; }}
  .layout {{ display: grid; grid-template-columns: 400px 1fr; gap: 18px; padding: 18px 24px; }}
  .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 14px; margin-bottom: 14px; }}
  .card h2 {{ margin: 0 0 10px; font-size: 15px; color: #93c5fd; }}
  .pill {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; margin: 2px; }}
  .ok {{ background: #14532d; color: #bbf7d0; }}
  .warn {{ background: #78350f; color: #fde68a; }}
  .err {{ background: #7f1d1d; color: #fecaca; }}
  .stageBox {{
    position: relative; width: 100%; aspect-ratio: 16 / 9; background: #0f172a;
    border: 1px solid #475569; border-radius: 10px; overflow: hidden; margin-bottom: 10px;
  }}
  #stageSvg {{ width: 100%; height: 100%; display: block; }}
  .subBanner {{
    position: absolute; left: 5%; right: 5%; bottom: 16px; background: rgba(15, 23, 42, 0.84);
    color: #fef08a; border: 1px solid #475569; border-radius: 10px; padding: 8px 14px;
    text-align: center; font-size: 16px; font-weight: 600; min-height: 40px;
  }}
  .scrubRow {{ display: flex; align-items: center; gap: 10px; margin: 8px 0; }}
  .scrubRow input[type=range] {{ flex: 1; }}
  .turnRow {{ border-left: 3px solid #38bdf8; padding: 6px 10px; margin: 8px 0; background: #0f172a; border-radius: 6px; font-size: 13px; }}
  audio {{ width: 100%; margin-top: 8px; height: 34px; }}
  code {{ font-size: 11px; color: #cbd5e1; word-break: break-all; }}
</style>
</head>
<body>
<header>
  <h1>StoryToon Phase 7 — Automatic Google Gemini Audio &amp; 30 FPS Master Timeline Studio</h1>
  <div>
    <label>Story Run: <select id="storySelect"></select></label>
    <label style="margin-left:10px;">Scene: <select id="sceneSelect"></select></label>
  </div>
</header>
<div class="layout">
  <div>
    <div class="card" id="statusCard"></div>
    <div class="card">
      <h2>Mixed Audio &amp; Ambience Track</h2>
      <div id="mixAudioBox"></div>
    </div>
    <div class="card" id="subtitlesCard"></div>
  </div>
  <div>
    <div class="card">
      <h2>Synchronized SVG Stage, Lip-Sync &amp; Walking Preview (30 FPS)</h2>
      <div class="stageBox">
        <svg id="stageSvg" viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg"></svg>
        <div class="subBanner" id="subBanner">Ready</div>
      </div>
      <div class="scrubRow">
        <button id="playBtn">Play / Pause</button>
        <input id="timeScrubber" type="range" min="0" max="10" step="0.1" value="0">
        <span id="timeLabel" style="font-size:12px; min-width:130px; text-align:right;">0.00s / f0</span>
      </div>
      <div id="liveStateMeta"></div>
    </div>
    <div class="card">
      <h2>Dialogue Lines, Gemini Voices, Cache Status &amp; Actual WAV Durations</h2>
      <div id="dialogueCard"></div>
    </div>
  </div>
</div>
<script>
const SVG_NS = "http://www.w3.org/2000/svg";
const STORIES = {json.dumps(ui_stories, ensure_ascii=False)};
const CHAR_SVGS = {json.dumps(char_svgs, ensure_ascii=False)};
const BG_SVGS = {json.dumps(bg_svgs, ensure_ascii=False)};

const sSel = document.getElementById('storySelect');
const scSel = document.getElementById('sceneSelect');
const scrub = document.getElementById('timeScrubber');
let playingTimer = null;
let currentStoryKey = Object.keys(STORIES)[0];
let currentBgLoaded = null;
let charNodes = {{}};

for (const [k, st] of Object.entries(STORIES)) {{
  const o = document.createElement('option');
  o.value = k; o.textContent = `${{st.title}} [${{st.language.toUpperCase()}} | ${{st.audio_mode}}]`;
  sSel.appendChild(o);
}}

function prefixIds(node, prefix) {{
  if (node.nodeType !== 1) return;
  if (node.hasAttribute('id')) node.setAttribute('id', prefix + node.getAttribute('id'));
  for (const attr of ['clip-path', 'fill', 'stroke']) {{
    const val = node.getAttribute(attr);
    if (val && val.includes('url(#')) {{
      node.setAttribute(attr, val.replace(/url\\(#([^)]+)\\)/g, (_, id) => `url(#${{prefix}}${{id}})`));
    }}
  }}
  Array.from(node.children).forEach(ch => prefixIds(ch, prefix));
}}

function populateScenes() {{
  const st = STORIES[currentStoryKey];
  scSel.innerHTML = '';
  st.scenes.forEach((sc, idx) => {{
    const o = document.createElement('option');
    o.value = String(idx); o.textContent = `Scene ${{sc.scene_number}}: ${{sc.scene_title}}`;
    scSel.appendChild(o);
  }});
}}

function renderStageBackground(bid, cids) {{
  const svgRoot = document.getElementById('stageSvg');
  svgRoot.innerHTML = '';
  charNodes = {{}};
  if (bid && BG_SVGS[bid]) {{
    const bDoc = new DOMParser().parseFromString(BG_SVGS[bid], 'image/svg+xml');
    Array.from(bDoc.documentElement.children).forEach(ch => svgRoot.appendChild(document.importNode(ch, true)));
  }}
  const camRig = svgRoot.querySelector('#camera_rig') || svgRoot;
  const layer = document.createElementNS(SVG_NS, 'g');
  camRig.insertBefore(layer, camRig.querySelector('#lighting') || null);
  for (const cid of cids) {{
    const asset = CHAR_SVGS[cid];
    if (!asset) continue;
    const g = document.createElementNS(SVG_NS, 'g');
    const cDoc = new DOMParser().parseFromString(asset.svg, 'image/svg+xml');
    Array.from(cDoc.documentElement.children).forEach(ch => {{
      const imp = document.importNode(ch, true);
      prefixIds(imp, cid + '_p7_');
      g.appendChild(imp);
    }});
    layer.appendChild(g);
    charNodes[cid] = {{ g, rig: asset.rig }};
  }}
  currentBgLoaded = bid;
}}

function renderAtTime(tVal) {{
  const st = STORIES[currentStoryKey];
  if (!st.completed || !st.frames.length) {{
    const sc = st.scenes[Number(scSel.value) || 0];
    renderStageBackground(sc.background_id, Object.keys(sc.character_positions || {{}}));
    for (const [cid, pos] of Object.entries(sc.character_positions || {{}})) {{
      const cn = charNodes[cid]; if (!cn) continue;
      const ga = cn.rig.ground_alignment;
      const s = pos.scale || 0.65;
      cn.g.setAttribute('transform', `translate(${{pos.start_x}} ${{pos.ground_y}}) scale(${{s}} ${{s}}) translate(${{-ga.anchor_x}} ${{-ga.ground_y}})`);
    }}
    document.getElementById('subBanner').textContent = 'Missing Cached Gemini Audio — No Fake Timing Fabricated';
    document.getElementById('timeLabel').textContent = 'missing audio';
    return;
  }}

  let fr = st.frames[0];
  for (const cand of st.frames) {{
    if (cand.t <= tVal) fr = cand; else break;
  }}
  const cids = Object.keys(fr.chars);
  if (currentBgLoaded !== fr.bid || cids.some(c => !charNodes[c])) {{
    renderStageBackground(fr.bid, cids);
  }}
  for (const [cid, cp] of Object.entries(fr.chars)) {{
    const cn = charNodes[cid]; if (!cn) continue;
    const ga = cn.rig.ground_alignment;
    const sign = cp.f === 'left' ? -1 : 1;
    cn.g.setAttribute('transform', `translate(${{cp.x}} ${{cp.y}}) scale(${{sign * cp.s}} ${{cp.s}}) translate(${{-ga.anchor_x}} ${{-ga.ground_y}})`);
  }}
  document.getElementById('subBanner').style.fontFamily = st.subtitles.font_family || 'sans-serif';
  document.getElementById('subBanner').textContent = fr.sub || (fr.spk ? `[${{fr.spk}} speaking]` : '...');
  document.getElementById('timeLabel').textContent = `${{fr.t.toFixed(2)}}s / f${{fr.frame}}`;
  const states = Object.entries(fr.chars).map(([k, v]) => `${{k}}:${{v.st}}(mouth=${{v.m}},dir=${{v.f}})`).join(' | ');
  document.getElementById('liveStateMeta').innerHTML = `<span class="pill ok">Scene: ${{fr.sid}}</span> <span class="pill ok">Speaker: ${{fr.spk || 'none'}}</span><br><code>${{states}}</code>`;
}}

function loadStoryView() {{
  if (playingTimer) {{ clearInterval(playingTimer); playingTimer = null; }}
  currentStoryKey = sSel.value;
  currentBgLoaded = null;
  populateScenes();
  const st = STORIES[currentStoryKey];
  const cr = st.cache_report;

  document.getElementById('statusCard').innerHTML = `
    <h2>Synthesis, Cache &amp; Readiness Status</h2>
    <div>
      <span class="pill ${{st.completed ? 'ok' : 'err'}}">completed=${{st.completed}}</span>
      <span class="pill ${{st.contains_mocked_audio ? 'warn' : 'ok'}}">mocked=${{st.contains_mocked_audio}}</span>
      <span class="pill ${{st.production_ready ? 'ok' : 'err'}}">production_ready=${{st.production_ready}}</span>
    </div>
    <div style="margin-top:6px;">
      <b>Mode:</b> <code>${{st.audio_mode}}</code> | <b>Approval:</b> <code>${{st.script_approval_status}}</code><br>
      <b>Duration:</b> ${{st.total_duration_seconds.toFixed(2)}}s (${{st.total_frames}} frames @ 30 FPS)<br>
      <b>Cache Hits:</b> ${{cr.cache_hits}} | <b>Misses:</b> ${{cr.cache_misses}} | <b>Live API:</b> ${{cr.live_api_calls}} | <b>Mocked Calls:</b> ${{cr.mocked_api_calls}}
    </div>
    ${{cr.missing_lines && cr.missing_lines.length ? `<div style="margin-top:6px;"><span class="pill err">MISSING AUDIO</span> ${{cr.missing_lines.length}} lines lack verified Gemini speech cache.</div>` : ''}}
  `;

  if (st.mixed_audio_src) {{
    const musDesc = st.music_events.map((m, i) => `S${{i+1}}:${{m.path.split(/[\\\\/]/).pop()}} (${{m.start_seconds.toFixed(1)}}-${{m.end_seconds.toFixed(1)}}s)`).join(' | ');
    document.getElementById('mixAudioBox').innerHTML = `
      <div><b>48 kHz Mono Mix + Ducking:</b></div>
      <audio id="mixPlayer" controls src="${{st.mixed_audio_src}}"></audio>
      <div style="margin-top:6px;"><code>Ambience: ${{st.ambience_path || 'n/a'}}<br>${{musDesc}}</code></div>
    `;
    const mp = document.getElementById('mixPlayer');
    mp.addEventListener('timeupdate', () => {{ scrub.value = String(mp.currentTime); renderAtTime(mp.currentTime); }});
  }} else {{
    document.getElementById('mixAudioBox').innerHTML = `<span class="pill err">No Mixed WAV</span> <span>Paused cleanly at cache-miss gate (no synthetic fallback in cached_only mode).</span>`;
  }}

  document.getElementById('subtitlesCard').innerHTML = `
    <h2>UTF-8 Subtitles (${{st.subtitles.cue_count}} cues)</h2>
    <div style="max-height:220px; overflow:auto; font-size:12px;">
      ${{st.subtitles.cues.map(c => `<div><b>[${{c.start_s.toFixed(2)}}s–${{c.end_s.toFixed(2)}}s]</b> ${{c.speaker_id}}: ${{c.text}}</div>`).join('') || '<i>No subtitle cues generated</i>'}}
    </div>
  `;

  scrub.max = String(Math.max(0.1, st.total_duration_seconds || 1));
  scrub.value = '0';
  renderSceneDialogue();
  renderAtTime(0);
}}

function renderSceneDialogue() {{
  const st = STORIES[currentStoryKey];
  const sc = st.scenes[Number(scSel.value) || 0];
  document.getElementById('dialogueCard').innerHTML = sc.dialogue.map(d => `
    <div class="turnRow">
      <div><b>${{d.speaker_id}}</b> | voice=<code>${{d.voice_id}}</code> | emo=<code>${{d.emotion}}</code>
      | dur=<b>${{d.actual_duration_seconds ? d.actual_duration_seconds.toFixed(2) + 's' : 'N/A'}}</b>
      | <span class="pill ${{d.cache_status === 'cache_hit' ? 'ok' : (d.is_mocked ? 'warn' : 'err')}}">${{d.cache_status}}</span></div>
      <div style="margin:4px 0;">"${{d.text}}"</div>
      ${{d.wav_src ? `<audio controls src="${{d.wav_src}}"></audio>` : ''}}
    </div>
  `).join('');
}}

sSel.addEventListener('change', loadStoryView);
scSel.addEventListener('change', () => {{
  const st = STORIES[currentStoryKey];
  const sp = st.scene_boundaries[Number(scSel.value) || 0];
  if (sp) {{ scrub.value = String(sp.start_s); renderAtTime(sp.start_s); }} else renderAtTime(0);
  renderSceneDialogue();
}});
scrub.addEventListener('input', () => renderAtTime(Number(scrub.value)));
document.getElementById('playBtn').addEventListener('click', () => {{
  const mp = document.getElementById('mixPlayer');
  if (mp) {{ if (mp.paused) mp.play(); else mp.pause(); return; }}
  if (playingTimer) {{ clearInterval(playingTimer); playingTimer = null; return; }}
  const st = STORIES[currentStoryKey];
  if (!st.completed) return;
  playingTimer = setInterval(() => {{
    let v = Number(scrub.value) + 0.1;
    if (v >= st.total_duration_seconds) v = 0;
    scrub.value = String(v);
    renderAtTime(v);
  }}, 100);
}});

loadStoryView();
</script>
</body>
</html>
"""
    STUDIO_HTML_PATH.parent.mkdir(parents=True, exist_ok=True)
    STUDIO_HTML_PATH.write_text(html, encoding="utf-8")
    return STUDIO_HTML_PATH


def run_phase7_suite_and_reports(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Execute Phase 7 validation runs, generate Audio Timeline Studio, and write audit reports."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    samples = write_sample_scripts()
    cached_demo_path = write_cached_demo_script()

    bundles: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="storytoon_p7_mock_cache_") as tmp_cache_root:
        tmp_cache = Path(tmp_cache_root)
        # 1. Exact verified archived Google Gemini speech demo (zero live API spend, genuine cached speech!)
        bundles["cached_real_speech_demo"] = build_master_timeline_bundle(
            cached_demo_path,
            plan_mode="review",
            audio_mode="cached_only",
            out_dir=PHASE7_OUT_DIR / "cached_real_speech_demo",
            db_path=db_path,
        )
        # 2. Complete English Sample (offline fixture in isolated cache dir)
        bundles["english_sample_offline"] = build_master_timeline_bundle(
            samples["en_md"],
            plan_mode="review",
            audio_mode="offline_fixture",
            cache_dir=tmp_cache / "en_cache",
            out_dir=PHASE7_OUT_DIR / "english_sample_offline",
            db_path=db_path,
        )
        # 3. Complete Telugu Sample (offline fixture in isolated cache dir)
        bundles["telugu_sample_offline"] = build_master_timeline_bundle(
            samples["te_txt"],
            plan_mode="review",
            audio_mode="offline_fixture",
            cache_dir=tmp_cache / "te_cache",
            out_dir=PHASE7_OUT_DIR / "telugu_sample_offline",
            db_path=db_path,
        )
        # 4. English Sample in cached_only mode (proving strict cache_miss reporting without API spend)
        bundles["english_sample_cached_check"] = build_master_timeline_bundle(
            samples["en_md"],
            plan_mode="review",
            audio_mode="cached_only",
            cache_dir=tmp_cache / "empty_cache",
            out_dir=PHASE7_OUT_DIR / "english_sample_cached_check",
            db_path=db_path,
        )

    studio_path = generate_automatic_audio_timeline_studio(bundles)

    # Preservation & DB audits
    pres36 = verify_36_preservation_checkpoint()
    mp4_check = verify_all_preserved_mp4_checksums()
    phase3_demos_ok = all((ROOT / p).is_file() for p in PHASE3_DEMO_PATHS)
    phase4_demos_ok = all((ROOT / p).is_file() for p in PHASE4_DEMO_PATHS)

    repo = AssetRepository(db_path)
    with get_connection(db_path) as conn:
        chars_n = conn.execute("SELECT COUNT(*) FROM characters;").fetchone()[0]
        bgs_n = conn.execute("SELECT COUNT(*) FROM backgrounds;").fetchone()[0]
        voices_n = conn.execute(
            "SELECT COUNT(*) FROM voice_profiles WHERE voice_provider='google_gemini_tts' AND is_active=1;"
        ).fetchone()[0]
        approved_n = sum(
            conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE approval_status='approved';").fetchone()[0]
            for tbl in ("characters", "backgrounds", "props")
        ) + conn.execute("SELECT COUNT(*) FROM voice_profiles WHERE voice_approval_status='approved';").fetchone()[0]
        st10 = conn.execute(
            "SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';"
        ).fetchone()
    repo_refs = repo.validate_asset_references()

    audio_val_summary = {
        "generated_at": utc_now_iso(),
        "runs": {k: b["audio_validation_report"] for k, b in bundles.items()},
    }
    timeline_val_summary = {
        "generated_at": utc_now_iso(),
        "runs": {
            k: {
                "completed": b["completed"],
                "total_duration_seconds": (b["master_timeline"] or {}).get("total_duration_seconds"),
                "total_frames": (b["master_timeline"] or {}).get("total_frames"),
                "contains_mocked_audio": b["audio_manifest"]["contains_mocked_audio"],
                "ready_for_production": ((b["master_timeline"] or {}).get("rendering_readiness") or {}).get("ready_for_production", False),
                "validation": b["timeline_validation_report"],
            }
            for k, b in bundles.items()
        },
    }
    cache_summary = {
        "generated_at": utc_now_iso(),
        "runs": {k: b["speech_cache_report"] for k, b in bundles.items()},
        "totals": {
            "cache_hits": sum(b["speech_cache_report"]["cache_hits"] for b in bundles.values()),
            "cache_misses": sum(b["speech_cache_report"]["cache_misses"] for b in bundles.values()),
            "live_api_calls": sum(b["speech_cache_report"]["live_api_calls"] for b in bundles.values()),
            "mocked_api_calls": sum(b["speech_cache_report"]["mocked_api_calls"] for b in bundles.values()),
        },
    }

    p36_ok = bool(pres36["intact"])
    m29_ok = bool(mp4_check["all_verified"])
    preserved_mp4_total = int(mp4_check["verified_count"]) + sum(1 for p in (PHASE3_DEMO_PATHS + PHASE4_DEMO_PATHS) if (ROOT / p).is_file())

    phase7_summary = {
        "phase": "Automation Phase 7 — Automatic Google Gemini Voices and Master Timeline Engine",
        "generated_at": utc_now_iso(),
        "preservation": {
            "original_36_checkpoint_intact": p36_ok,
            "checked_36_count": pres36["checked_count"],
            "legacy_29_mp4_intact": m29_ok,
            "phase3_4_demos_intact": bool(phase3_demos_ok and phase4_demos_ok),
            "preserved_mp4_total": preserved_mp4_total,
        },
        "database_integrity": {
            "characters": chars_n,
            "backgrounds": bgs_n,
            "active_voices": voices_n,
            "auto_approved_assets": approved_n,
            "story_010_status": st10["review_status"] if st10 else None,
            "asset_references_valid": repo_refs["valid"],
        },
        "studio_html_path": studio_path.relative_to(ROOT).as_posix(),
        "reports": {
            "audio_synthesis_validation": AUDIO_SYNTH_VAL_PATH.relative_to(ROOT).as_posix(),
            "timeline_validation": TIMELINE_VAL_PATH.relative_to(ROOT).as_posix(),
            "speech_cache": SPEECH_CACHE_REPORT_PATH.relative_to(ROOT).as_posix(),
        },
        "runs": {
            k: {
                "completed": b["completed"],
                "reason": b.get("reason"),
                "audio_mode": b["audio_manifest"]["mode"],
                "contains_mocked_audio": b["audio_manifest"]["contains_mocked_audio"],
                "ready_for_production": ((b["master_timeline"] or {}).get("rendering_readiness") or {}).get("ready_for_production", False),
                "cache_hits": b["speech_cache_report"]["cache_hits"],
                "cache_misses": b["speech_cache_report"]["cache_misses"],
                "live_api_calls": b["speech_cache_report"]["live_api_calls"],
                "mocked_api_calls": b["speech_cache_report"]["mocked_api_calls"],
                "total_duration_seconds": (b["master_timeline"] or {}).get("total_duration_seconds"),
                "total_frames": (b["master_timeline"] or {}).get("total_frames"),
                "output_dir": b["output_dir"],
            }
            for k, b in bundles.items()
        },
    }

    AUDIO_SYNTH_VAL_PATH.write_text(json.dumps(audio_val_summary, indent=2, ensure_ascii=False), encoding="utf-8")
    TIMELINE_VAL_PATH.write_text(json.dumps(timeline_val_summary, indent=2, ensure_ascii=False), encoding="utf-8")
    SPEECH_CACHE_REPORT_PATH.write_text(json.dumps(cache_summary, indent=2, ensure_ascii=False), encoding="utf-8")
    PHASE7_REPORT_JSON_PATH.write_text(json.dumps(phase7_summary, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        "# StoryToon Automation Phase 7 Report",
        "",
        f"- **Generated At:** {phase7_summary['generated_at']}",
        f"- **36 Original Preservation Checkpoints Intact:** {p36_ok} ({pres36['checked_count']}/36)",
        f"- **All {preserved_mp4_total} Preserved MP4s Intact:** {m29_ok and phase3_demos_ok and phase4_demos_ok}",
        f"- **Database State:** {chars_n} characters, {bgs_n} backgrounds, {voices_n} Gemini voices, {approved_n} approved assets, `panchatantra_010_deer_forest={phase7_summary['database_integrity']['story_010_status']}`",
        f"- **Review Studio:** `{phase7_summary['studio_html_path']}`",
        "",
        "## Phase 7 Execution Runs (Zero Unauthorized Live API Calls)",
        "",
        "| Run | Mode | Completed | Duration (s) | Frames (30 FPS) | Cache Hits | Cache Misses | Live API | Mocked | Production Ready |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for k, r in phase7_summary["runs"].items():
        dur = f"{r['total_duration_seconds']:.2f}" if r["total_duration_seconds"] is not None else "N/A"
        frm = str(r["total_frames"]) if r["total_frames"] is not None else "N/A"
        md_lines.append(
            f"| `{k}` | `{r['audio_mode']}` | `{r['completed']}` | `{dur}` | `{frm}` | `{r['cache_hits']}` | `{r['cache_misses']}` | `{r['live_api_calls']}` | `{r['mocked_api_calls']}` | `{r['ready_for_production']}` |"
        )
    PHASE7_REPORT_MD_PATH.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    return {"bundles": bundles, "summary": phase7_summary, "studio_path": studio_path}


if __name__ == "__main__":
    res = run_phase7_suite_and_reports()
    print(json.dumps(res["summary"], indent=2, ensure_ascii=False))
