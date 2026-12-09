"""Interactive Story Planning Studio HTML generator for Panchatantra Phase 3.

Creates `assets/themes/panchatantra/previews/story_planning_studio.html`
displaying bilingual EN/TE scripts, scene plans, rendered 1920x1080 storyboard
previews, characters, props, emotions, movement timelines, music/SFX/ambience,
pre-synthesis duration estimates, missing-asset/approval badges, and JSON export.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
STORY_DIR = ROOT_DIR / "stories" / "panchatantra" / "the_elephant_who_forgot_his_strength"
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
PREVIEWS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "previews"
STUDIO_HTML_PATH = PREVIEWS_DIR / "story_planning_studio.html"


def _rel_from_previews(abs_or_rel: Path | str) -> str:
    target = Path(abs_or_rel)
    if not target.is_absolute():
        target = ROOT_DIR / target
    return os.path.relpath(target, PREVIEWS_DIR).replace(os.sep, "/")


def generate_story_planning_studio_html(
    *,
    story_dir: Path | None = None,
    plan_dir: Path | None = None,
    output_path: Path | None = None,
) -> Path:
    s_dir = story_dir or STORY_DIR
    p_dir = plan_dir or PLAN_DIR
    out = output_path or STUDIO_HTML_PATH
    out.parent.mkdir(parents=True, exist_ok=True)

    meta = json.loads((s_dir / "story_metadata.json").read_text(encoding="utf-8"))
    story_en_txt = (s_dir / "story_en.txt").read_text(encoding="utf-8")
    story_te_txt = (s_dir / "story_te.txt").read_text(encoding="utf-8")
    plan_en = json.loads((p_dir / "scene_plan_en.json").read_text(encoding="utf-8"))
    plan_te = json.loads((p_dir / "scene_plan_te.json").read_text(encoding="utf-8"))
    res_en = json.loads((p_dir / "resolved_assets_en.json").read_text(encoding="utf-8"))
    res_te = json.loads((p_dir / "resolved_assets_te.json").read_text(encoding="utf-8"))
    missing = json.loads((p_dir / "missing_assets_report.json").read_text(encoding="utf-8"))
    checklist = json.loads((p_dir / "required_asset_approval_checklist.json").read_text(encoding="utf-8"))
    durations = json.loads((p_dir / "duration_estimates.json").read_text(encoding="utf-8"))

    # Attach valid relative storyboard preview path to every scene
    for lang_plan in (plan_en, plan_te):
        for sc in lang_plan["scenes"]:
            sc["storyboard_img_rel"] = _rel_from_previews(p_dir / "storyboard" / f"{sc['scene_id']}.png")

    payload = {
        "metadata": meta,
        "scripts": {"en": story_en_txt, "te": story_te_txt},
        "plans": {"en": plan_en, "te": plan_te},
        "resolved": {"en": res_en, "te": res_te},
        "missing": missing,
        "checklist": checklist,
        "durations": durations,
        "contact_sheet_rel": _rel_from_previews(p_dir / "storyboard_contact_sheet.png"),
    }

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>StoryToon Phase 3 — Panchatantra Story Planning Studio</title>
<style>
  :root {{
    --bg: #FFFBF2; --card: #FFFFFF; --border: #E2D3BC; --ink: #292524; --muted: #57534E;
    --accent: #D97706; --green: #15803D; --blue: #0369A1; --warn: #B45309;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 20px; background: var(--bg); color: var(--ink); font-family: 'Segoe UI', 'Noto Sans Telugu', system-ui, sans-serif; }}
  .wrap {{ max-width: 1460px; margin: 0 auto; }}
  .topbar {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 14px; }}
  .badge {{ display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; background: #FEF3C7; color: #92400E; border: 1px solid #FDE68A; }}
  .badge.ok {{ background: #DCFCE7; color: #166534; border-color: #86EFAC; }}
  .panel {{ background: var(--card); border: 2px solid var(--border); border-radius: 14px; padding: 16px; margin-bottom: 16px; box-shadow: 0 3px 10px rgba(0,0,0,0.05); }}
  .grid2 {{ display: grid; grid-template-columns: 1.4fr 1fr; gap: 16px; align-items: start; }}
  .sb-img {{ width: 100%; border-radius: 10px; border: 2px solid #CBD5E1; display: block; background: #0f172a; }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 12px; }}
  select, input, button {{ padding: 7px 11px; border-radius: 8px; border: 1.5px solid var(--border); font-size: 13px; }}
  button {{ background: var(--accent); color: #fff; border: none; font-weight: 700; cursor: pointer; }}
  button.secondary {{ background: #475569; }}
  button.green {{ background: var(--green); }}
  .scene-strip {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }}
  .scene-btn {{ padding: 6px 10px; border-radius: 8px; border: 1.5px solid var(--border); background: #FFFDF8; color: var(--ink); font-size: 12px; font-weight: 600; cursor: pointer; }}
  .scene-btn.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 8px; }}
  th, td {{ border: 1px solid var(--border); padding: 7px 9px; text-align: left; vertical-align: top; }}
  th {{ background: #FEF7EC; }}
  pre.script-box {{ max-height: 300px; overflow: auto; background: #FFFDF8; border: 1.5px solid var(--border); padding: 12px; border-radius: 10px; white-space: pre-wrap; font-size: 13px; line-height: 1.45; }}
  .kv-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; font-size: 13px; }}
  .kv-box {{ background: #FFFDF8; border: 1px solid var(--border); border-radius: 10px; padding: 10px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div>
      <h1 id="storyTitleHeading" style="margin:0 0 4px;">Story Planning Studio</h1>
      <div id="storyMoralBox" style="color:var(--muted);font-size:14px;"></div>
    </div>
    <div class="controls" style="margin:0;">
      <span class="badge" id="aiModeBadge"></span>
      <span class="badge" id="durBadge"></span>
      <span class="badge ok" id="missingBadge"></span>
      <label style="font-size:13px;font-weight:700;">Language:
        <select id="langSelect" onchange="renderAll()">
          <option value="en" selected>English (EN)</option>
          <option value="te">Telugu (TE)</option>
        </select>
      </label>
      <label style="font-size:13px;font-weight:700;">Scene:
        <select id="sceneSelect" onchange="renderScene()"></select>
      </label>
      <button class="green" onclick="exportModifiedPlan()">Export Modified Plan JSON</button>
    </div>
  </div>

  <div class="panel">
    <div style="font-size:12px;color:var(--warn);margin-bottom:8px;">
      <strong>Planning Notice:</strong> Durations shown are pre-synthesis estimates (next animation phase verifies real synthesized audio). Edits in the studio update the in-browser draft and export as JSON; browser controls do not automatically mutate <code>database/storytoon.db</code>. All assets currently await human approval (<code>pending_review</code>).
    </div>
    <div class="scene-strip" id="sceneStrip"></div>
  </div>

  <div class="grid2">
    <div class="panel">
      <h3 id="sceneHeading" style="margin-top:0;">Scene Preview</h3>
      <img id="storyboardImg" class="sb-img" alt="Scene 1920x1080 storyboard preview" />
      <div id="sbStatus" style="font-size:12px;color:var(--muted);margin-top:6px;"></div>
      <div style="margin-top:12px;">
        <h4 style="margin:0 0 6px;">Scene Dialogue &amp; Emotion Direction</h4>
        <div id="dialogueTableWrap"></div>
      </div>
    </div>

    <div>
      <div class="panel">
        <h3 style="margin-top:0;">Scene Composition &amp; Database Assets</h3>
        <div id="sceneAssetsPanel" class="kv-grid"></div>
        <h4 style="margin:12px 0 6px;">Quick Plan Annotation / Draft Override (Exportable)</h4>
        <div class="controls">
          <label style="font-size:12px;">Lighting Override:
            <select id="editLighting" onchange="applyInlineEdit()">
              <option value="morning">morning</option>
              <option value="day">day</option>
              <option value="sunset">sunset</option>
            </select>
          </label>
          <label style="font-size:12px;">Director Note:
            <input type="text" id="editNote" placeholder="Optional note for animation..." oninput="applyInlineEdit()" style="width:220px;" />
          </label>
        </div>
        <h4 style="margin:10px 0 6px;">Movement &amp; Timeline Events</h4>
        <div id="timelineList" style="max-height:220px;overflow:auto;font-size:12px;"></div>
      </div>

      <div class="panel">
        <h3 style="margin-top:0;">Complete Story Script (<span id="scriptLangLabel">EN</span>)</h3>
        <pre class="script-box" id="fullScriptBox"></pre>
      </div>
    </div>
  </div>

  <div class="panel">
    <h3 style="margin-top:0;">Required Database Assets — Missing Check &amp; Human Approval Checklist</h3>
    <div id="approvalSummary" style="margin-bottom:8px;font-size:13px;"></div>
    <div id="approvalChecklistWrap" style="max-height:280px;overflow:auto;"></div>
  </div>
</div>

<script>
const STUDIO = {json.dumps(payload, ensure_ascii=False)};
let activeSceneIdx = 0;

function renderAll() {{
  const lang = document.getElementById('langSelect').value;
  const plan = STUDIO.plans[lang];
  document.getElementById('storyTitleHeading').textContent = plan.title + ' (' + lang.toUpperCase() + ')';
  document.getElementById('storyMoralBox').textContent = 'Moral: ' + plan.moral;
  document.getElementById('aiModeBadge').textContent = 'Planner: ' + plan.ai_planning_mode;
  const dur = plan.duration_summary;
  document.getElementById('durBadge').textContent =
    'Est: ' + dur.total_estimated_seconds.toFixed(1) + 's / ' + dur.maximum_duration_seconds + 's max (' + dur.total_word_count + ' words)';
  document.getElementById('missingBadge').textContent =
    'Missing mandatory: ' + STUDIO.missing.missing_mandatory_count;

  document.getElementById('scriptLangLabel').textContent = lang.toUpperCase();
  document.getElementById('fullScriptBox').textContent = STUDIO.scripts[lang];

  const scSel = document.getElementById('sceneSelect');
  scSel.innerHTML = '';
  const strip = document.getElementById('sceneStrip');
  strip.innerHTML = '';
  plan.scenes.forEach((sc, idx) => {{
    scSel.add(new Option(`Scene ${{sc.scene_number}}: ${{sc.scene_title}} (${{sc.estimated_duration_seconds}}s)`, idx));
    const b = document.createElement('button');
    b.className = 'scene-btn' + (idx === activeSceneIdx ? ' active' : '');
    b.textContent = `${{sc.scene_number}}. ${{sc.scene_title}}`;
    b.onclick = () => {{ activeSceneIdx = idx; scSel.value = idx; renderScene(); }};
    strip.appendChild(b);
  }});
  scSel.value = activeSceneIdx;
  renderScene();
  renderApprovalChecklist();
}}

function renderScene() {{
  const lang = document.getElementById('langSelect').value;
  const scSel = document.getElementById('sceneSelect');
  activeSceneIdx = parseInt(scSel.value || '0', 10);
  const plan = STUDIO.plans[lang];
  const sc = plan.scenes[activeSceneIdx];

  document.querySelectorAll('.scene-btn').forEach((b, i) => {{
    b.classList.toggle('active', i === activeSceneIdx);
  }});

  document.getElementById('sceneHeading').textContent =
    `Scene ${{sc.scene_number}}: ${{sc.scene_title}} — Est. ${{sc.estimated_duration_seconds}}s`;

  const img = document.getElementById('storyboardImg');
  img.src = sc.storyboard_img_rel;
  const sbStatus = document.getElementById('sbStatus');
  sbStatus.textContent = `Preview image: ${{sc.storyboard_img_rel}} | Purpose: ${{sc.narrative_purpose}}`;

  document.getElementById('editLighting').value = sc.lighting_preset;
  document.getElementById('editNote').value = sc.director_note || '';

  // Dialogue rows
  let dHtml = '<table><tr><th>Speaker</th><th>Emotion</th><th>Dialogue</th><th>Action &amp; Reaction</th><th>Est. (s)</th></tr>';
  sc.dialogue_sequence.forEach(dl => {{
    dHtml += `<tr>
      <td><strong>${{dl.speaker_id}}</strong><br><small>${{dl.voice_profile_id}} (${{dl.voice_approval_status}})</small></td>
      <td>${{dl.emotion}} (${{dl.emotion_intensity}})</td>
      <td>${{dl.text}}</td>
      <td>${{dl.action}} / listener: ${{dl.listener_reaction}}</td>
      <td>${{dl.estimated_speech_seconds}}s (+${{dl.pause_after_s}}s)</td>
    </tr>`;
  }});
  dHtml += '</table>';
  document.getElementById('dialogueTableWrap').innerHTML = dHtml;

  // Assets & Blocking
  const charsStr = sc.character_positions.map(c => `${{c.character_id}} (${{c.slot}} @ x=${{c.ground_x}}, scale=${{c.effective_scale_multiplier}})`).join('<br>');
  const propsStr = sc.props.map(p => `${{p.prop_id}} [${{p.state}}] (${{p.mode}})`).join('<br>') || 'None';
  const sfxStr = (sc.timed_sound_effects || []).map(s => `${{s.sfx_id}} @ ${{s.time_seconds}}s`).join('<br>') || 'None';
  document.getElementById('sceneAssetsPanel').innerHTML = `
    <div class="kv-box"><strong>Background &amp; Camera</strong><br>${{sc.background_asset_id}} (${{sc.lighting_preset}})<br>Shot: ${{sc.camera_instructions.shot}} (${{sc.camera_instructions.zoom}}x)</div>
    <div class="kv-box"><strong>Characters</strong><br>${{charsStr}}</div>
    <div class="kv-box"><strong>Props &amp; States</strong><br>${{propsStr}}</div>
    <div class="kv-box"><strong>Music, Ambience &amp; SFX</strong><br>Music: ${{sc.music_mood}}<br>Ambience: ${{sc.ambience}}<br>SFX: ${{sfxStr}}<br>Env: ${{(sc.environmental_effects || []).join(', ')}}</div>
  `;

  let tHtml = '<table><tr><th>Time</th><th>Type</th><th>Details</th></tr>';
  sc.timeline_events.forEach(ev => {{
    const det = ev.character_id || ev.prop_id || ev.sfx_id || ev.line_id || '';
    const extra = ev.action || ev.interaction || ev.emotion || '';
    tHtml += `<tr><td>${{ev.time_seconds}}s</td><td>${{ev.event_type}}</td><td>${{det}} ${{extra}}</td></tr>`;
  }});
  tHtml += '</table>';
  document.getElementById('timelineList').innerHTML = tHtml;
}}

function applyInlineEdit() {{
  const lang = document.getElementById('langSelect').value;
  const sc = STUDIO.plans[lang].scenes[activeSceneIdx];
  sc.lighting_preset = document.getElementById('editLighting').value;
  sc.director_note = document.getElementById('editNote').value;
}}

function exportModifiedPlan() {{
  const lang = document.getElementById('langSelect').value;
  const blob = new Blob([JSON.stringify(STUDIO.plans[lang], null, 2)], {{ type: 'application/json' }});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `modified_scene_plan_${{lang}}.json`;
  a.click();
  URL.revokeObjectURL(url);
}}

function renderApprovalChecklist() {{
  const ck = STUDIO.checklist;
  document.getElementById('approvalSummary').innerHTML =
    `Total required DB assets: <strong>${{ck.total_required_assets}}</strong> | Approved: <strong>${{ck.approved_count}}</strong> | Pending review: <strong>${{ck.pending_or_unapproved_count}}</strong> | Production gate ready: <strong>${{ck.production_gate_ready}}</strong>`;
  let h = '<table><tr><th>Type</th><th>Asset ID</th><th>Status</th><th>Path</th></tr>';
  ck.checklist.forEach(item => {{
    h += `<tr><td>${{item.asset_type}}</td><td>${{item.asset_id}}</td><td>${{item.current_status}}</td><td><code>${{item.asset_path || 'configured_voice'}}</code></td></tr>`;
  }});
  h += '</table>';
  document.getElementById('approvalChecklistWrap').innerHTML = h;
}}

window.addEventListener('DOMContentLoaded', renderAll);
</script>
</body>
</html>
"""
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    p = generate_story_planning_studio_html()
    print(f"Generated Story Planning Studio HTML at {p}")
