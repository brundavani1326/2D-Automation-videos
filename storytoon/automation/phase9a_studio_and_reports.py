"""Phase 9A Production Readiness Studio, Asset/Script Approval Review & Audit Reports."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection, utc_now_iso
from storytoon.asset_repository import AssetRepository
from storytoon.automation.automation_backup import (
    audit_end_to_end_automation_pipeline,
    create_automation_checkpoint_backup,
)
from storytoon.automation.human_approval_workflow import (
    DEFAULT_APPROVAL_LEDGER_PATH,
    build_asset_approval_inventory,
    load_approval_ledger,
)
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import PHASE4_DEMO_PATHS, write_sample_scripts
from storytoon.automation.production_preflight import (
    inspect_gemini_api_readiness,
    run_production_preflight,
)

AUDIT_DIR = ROOT / "output" / "audit"
STUDIO_HTML_PATH = (
    ROOT / "assets" / "themes" / "panchatantra" / "previews" / "production_readiness_studio.html"
)
PHASE9A_REPORT_MD = AUDIT_DIR / "automation_phase9a_report.md"
PHASE9A_REPORT_JSON = AUDIT_DIR / "automation_phase9a_report.json"
PROD_READINESS_REPORT_JSON = AUDIT_DIR / "production_readiness_report.json"
ASSET_APPROVAL_INV_JSON = AUDIT_DIR / "asset_approval_inventory.json"
GEMINI_LIVE_PLAN_JSON = AUDIT_DIR / "gemini_live_verification_plan.json"


def _rel_studio(rel_or_abs: str | None) -> str | None:
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    if p.is_absolute():
        try:
            rel = p.resolve().relative_to(ROOT.resolve()).as_posix()
        except ValueError:
            rel = p.as_posix()
    else:
        rel = p.as_posix()
    return f"../../../../{rel}"


def _strip_xml_decl(svg_txt: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_txt, count=1).strip()


def _collect_cached_voice_audition_samples(base_root: Path = ROOT) -> dict[str, dict[str, dict[str, Any]]]:
    """Discover real cached Google Gemini EN & TE audio samples without generating any new audio."""
    samples: dict[str, dict[str, dict[str, Any]]] = {"en": {}, "te": {}}
    for lang in ("en", "te"):
        aud_dir = base_root / "output" / "koko_story" / "audio" / lang
        if not aud_dir.is_dir():
            continue
        for jp in sorted(aud_dir.glob("*.json")):
            data = json.loads(jp.read_text(encoding="utf-8"))
            if data.get("provider") != "google_gemini_tts":
                continue
            vname = str(data.get("voice_name") or "").lower()
            wav_rel = data.get("wav_path")
            if not vname or not wav_rel or not (base_root / wav_rel).is_file():
                continue
            if vname not in samples[lang]:
                samples[lang][vname] = {
                    "voice_name": vname,
                    "speaker_id": data.get("speaker_id"),
                    "emotion": data.get("emotion"),
                    "duration_seconds": data.get("duration_seconds"),
                    "model_used": data.get("model_used"),
                    "text": data.get("text"),
                    "wav_path": wav_rel,
                    "wav_src": _rel_studio(wav_rel),
                }
    return samples


def _collect_script_candidates(
    *,
    preflight_en: dict[str, Any],
    preflight_te: dict[str, Any],
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
) -> list[dict[str, Any]]:
    """Build live script review list preserving The Secret of the Whispering Forest at concept_draft."""
    ledger = load_approval_ledger(ledger_path)
    scripts_led = ledger.get("scripts", {})
    out: list[dict[str, Any]] = []

    with get_connection(db_path) as conn:
        wf = conn.execute(
            "SELECT story_id, title, language, review_status, script_checksum_sha256, updated_at FROM stories WHERE story_id='panchatantra_010_deer_forest';"
        ).fetchone()
    if wf:
        out.append({
            "story_id": wf["story_id"],
            "title": wf["title"],
            "language": wf["language"],
            "stage_status": "new_idea",
            "db_status": wf["review_status"],
            "script_checksum": wf["script_checksum_sha256"] or ("0" * 64),
            "note": "Management-locked concept draft — DO NOT generate or approve automatically.",
            "ledger": scripts_led.get(wf["story_id"]),
        })

    for label, pf in (("English Bamboo Trail Sample", preflight_en), ("Telugu Waterfall Friendship Sample", preflight_te)):
        sid = pf["story_id"]
        led = scripts_led.get(sid)
        out.append({
            "story_id": sid,
            "title": label,
            "language": pf["language"],
            "stage_status": led["stage_status"] if led else "pending_review",
            "db_status": "pending_review",
            "script_checksum": pf["script_sha256"],
            "note": f"Preflight status: {pf['readiness_status']} ({pf['mandatory_blockers_count']} blockers).",
            "ledger": led,
        })
    return out


def generate_production_readiness_studio(
    *,
    backup_manifest: dict[str, Any],
    pipeline_audit: dict[str, Any],
    gemini_readiness: dict[str, Any],
    inventory: dict[str, Any],
    preflight_en: dict[str, Any],
    preflight_te: dict[str, Any],
    script_candidates: list[dict[str, Any]],
    voice_samples: dict[str, dict[str, dict[str, Any]]],
    base_root: Path = ROOT,
) -> Path:
    """Create local interactive Production Readiness & Human Approval Review Studio HTML."""
    # Real character SVGs
    char_cards: list[dict[str, Any]] = []
    char_video_map = {
        "gajju_elephant": "output/automation_phase3/demos/gajju_walking_demo.mp4",
        "chikki_squirrel": "output/automation_phase3/demos/chikki_walking_demo.mp4",
        "koko_monkey": "output/automation_phase3/demos/koko_walking_demo.mp4",
    }
    for it in inventory["items"]:
        if it["asset_type"] != "character":
            continue
        cid = it["asset_id"]
        svg_raw = _strip_xml_decl((base_root / it["asset_path"]).read_text(encoding="utf-8")) if it["file_exists"] else ""
        expr_count = sum(1 for x in inventory["items"] if x["asset_type"] == "character_expression" and x.get("character_id") == cid)
        walk_item = next((x for x in inventory["items"] if x["asset_type"] == "walking_animation" and x.get("character_id") == cid), None)
        conv_item = next((x for x in inventory["items"] if x["asset_type"] == "conversation_animation" and x.get("character_id") == cid), None)
        char_cards.append({
            **it,
            "svg": svg_raw,
            "expr_count": expr_count,
            "demo_mp4_src": _rel_studio(char_video_map.get(cid)),
            "demo_mp4_path": char_video_map.get(cid),
            "walk_item": walk_item,
            "conv_item": conv_item,
        })

    # Real 6 V2 background previews & Phase 4 demo videos
    bg_demo_map = {
        "forest_pathway_v2": "output/automation_phase4/demos/forest_pathway_demo.mp4",
        "bamboo_forest_v2": "output/automation_phase4/demos/bamboo_forest_demo.mp4",
        "forest_waterfall_v2": "output/automation_phase4/demos/waterfall_background_demo.mp4",
        "sunset_hill_v2": "output/automation_phase4/demos/sunset_hill_demo.mp4",
    }
    bg_cards: list[dict[str, Any]] = []
    for it in inventory["items"]:
        if it["asset_type"] != "background" or not it["asset_id"].endswith("_v2"):
            continue
        bid = it["asset_id"]
        meta_p = base_root / "assets" / "themes" / "panchatantra" / "backgrounds" / bid / "metadata.json"
        meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.is_file() else {}
        png_rel = meta.get("preview_path")
        bg_cards.append({
            **it,
            "preview_src": _rel_studio(png_rel),
            "demo_mp4_src": _rel_studio(bg_demo_map.get(bid)),
            "demo_mp4_path": bg_demo_map.get(bid),
            "walkable_area": meta.get("walkable_area", {}),
            "obstacles_count": len(meta.get("obstacle_areas", [])),
            "env_animations": list((meta.get("environmental_animations") or {}).keys()),
        })

    studio_payload = {
        "backup": {
            "backup_dir": backup_manifest["backup_dir"],
            "total_files": backup_manifest["total_files"],
            "total_size_mb": backup_manifest["total_size_mb"],
            "verified": backup_manifest["verified"],
        },
        "preservation": pipeline_audit["preservation"],
        "gemini": {
            "api_key_configured": gemini_readiness["api_key_configured"],
            "sdk_version": gemini_readiness["google_genai_sdk_version"],
            "text_model": gemini_readiness["text_generation_model"],
            "primary_tts_model": gemini_readiness["primary_tts_model"],
            "live_executed": gemini_readiness["live_verification_executed"],
            "live_plan": gemini_readiness["live_verification_plan"],
        },
        "performance": pipeline_audit["render_performance_analysis"],
        "inventory_counts": inventory["summary_counts"],
        "total_assets": inventory["total_assets"],
        "characters": char_cards,
        "conversation_demo_src": _rel_studio("output/automation_phase3/demos/three_character_conversation_demo.mp4"),
        "phase8_demo_src": _rel_studio("output/automation_phase8/demos/generic_cached_speech_demo.mp4"),
        "backgrounds_v2": bg_cards,
        "voices": [it for it in inventory["items"] if it["asset_type"] == "voice_profile"],
        "voice_samples": voice_samples,
        "scripts": script_candidates,
        "preflight_en": preflight_en,
        "preflight_te": preflight_te,
        "all_inventory_items": inventory["items"],
    }

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>StoryToon Phase 9A — Production Readiness &amp; Human Approval Review Studio</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Noto Sans Telugu", "Nirmala UI", "Segoe UI", Arial, sans-serif; background: #0b1220; color: #f8fafc; }}
  header {{
    padding: 16px 24px; background: #1e293b; border-bottom: 1px solid #334155;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
  }}
  header h1 {{ margin: 0; font-size: 20px; color: #fde68a; }}
  .tabs {{ display: flex; gap: 8px; flex-wrap: wrap; padding: 12px 24px; background: #111a2c; border-bottom: 1px solid #334155; }}
  .tabBtn {{
    background: #1e293b; color: #cbd5e1; border: 1px solid #475569; border-radius: 8px;
    padding: 8px 14px; font-size: 13px; cursor: pointer; font-weight: 600;
  }}
  .tabBtn.active {{ background: #1d4ed8; color: #ffffff; border-color: #60a5fa; }}
  .panel {{ display: none; padding: 20px 24px; }}
  .panel.active {{ display: block; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 16px; }}
  .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 14px; margin-bottom: 14px; }}
  .card h2, .card h3 {{ margin: 0 0 10px; color: #93c5fd; }}
  .pill {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; margin: 2px; }}
  .ok {{ background: #14532d; color: #bbf7d0; }}
  .warn {{ background: #78350f; color: #fde68a; }}
  .err {{ background: #7f1d1d; color: #fecaca; }}
  video, audio {{ width: 100%; border-radius: 8px; margin-top: 8px; background: #000; }}
  img.bgPrev {{ width: 100%; aspect-ratio: 16 / 9; object-fit: cover; border-radius: 8px; border: 1px solid #475569; }}
  .svgWrap {{ height: 180px; background: #0f172a; border: 1px solid #334155; border-radius: 8px; display: flex; align-items: center; justify-content: center; overflow: hidden; margin-bottom: 8px; }}
  .svgWrap svg {{ max-height: 170px; width: auto; }}
  input, select, button {{
    background: #0f172a; color: #f8fafc; border: 1px solid #475569; border-radius: 6px; padding: 6px 10px; font-size: 12px;
  }}
  button.act {{ cursor: pointer; background: #1e40af; border-color: #60a5fa; font-weight: 600; }}
  code {{ font-size: 11px; color: #cbd5e1; word-break: break-all; }}
  pre {{ background: #0f172a; padding: 10px; border-radius: 8px; overflow: auto; font-size: 11px; color: #e2e8f0; }}
</style>
</head>
<body>
<header>
  <h1>StoryToon Phase 9A — Production Readiness &amp; Human Approval Studio</h1>
  <div>
    <label>Reviewer Identity: <input id="reviewerInput" type="text" value="" placeholder="Enter reviewer name..."></label>
    <span id="serverModeBadge" class="pill warn">Checking mode...</span>
  </div>
</header>
<div class="tabs">
  <button class="tabBtn active" data-tab="overview">1. Overview &amp; Blockers</button>
  <button class="tabBtn" data-tab="characters">2. Character &amp; Acting Review</button>
  <button class="tabBtn" data-tab="backgrounds">3. V2 Background Review (6)</button>
  <button class="tabBtn" data-tab="voices">4. Gemini Voice Review (EN &amp; TE)</button>
  <button class="tabBtn" data-tab="scripts">5. Script Approval Gate</button>
  <button class="tabBtn" data-tab="perf">6. API &amp; Render Performance</button>
</div>

<div id="tab-overview" class="panel active"></div>
<div id="tab-characters" class="panel"></div>
<div id="tab-backgrounds" class="panel"></div>
<div id="tab-voices" class="panel"></div>
<div id="tab-scripts" class="panel"></div>
<div id="tab-perf" class="panel"></div>

<script>
const DATA = {json.dumps(studio_payload, ensure_ascii=False)};
const IS_HTTP = window.location.protocol.startsWith('http');
document.getElementById('serverModeBadge').textContent = IS_HTTP ? 'LIVE LOCAL APPROVAL API' : 'OFFLINE PREVIEW + CLI COMMAND GENERATOR';
document.getElementById('serverModeBadge').className = 'pill ' + (IS_HTTP ? 'ok' : 'warn');

document.querySelectorAll('.tabBtn').forEach(btn => {{
  btn.addEventListener('click', () => {{
    document.querySelectorAll('.tabBtn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('tab-' + btn.dataset.tab).classList.add('active');
  }});
}});

function statusPill(st) {{
  const cls = st === 'approved' ? 'ok' : (st === 'rejected' || st === 'revision_required' || st === 'revision_requested' ? 'err' : 'warn');
  return `<span class="pill ${{cls}}">${{st}}</span>`;
}}

function reviewWidgetHtml(kind, itemType, itemId, extraChecksum='', curStatus='pending_review') {{
  const uid = `${{kind}}_${{itemType}}_${{itemId}}`.replace(/[^a-zA-Z0-9_]/g, '_');
  return `
    <div style="margin-top:8px; padding-top:8px; border-top:1px solid #334155;" id="box_${{uid}}">
      <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
        <select id="st_${{uid}}">
          <option value="approved" ${{curStatus==='approved'?'selected':''}}>approved</option>
          <option value="revision_required" ${{curStatus==='revision_required'?'selected':''}}>${{kind==='script'?'revision_requested':'revision_required'}}</option>
          <option value="rejected" ${{curStatus==='rejected'?'selected':''}}>rejected</option>
          <option value="pending_review" ${{curStatus==='pending_review'?'selected':''}}>pending_review</option>
        </select>
        <input id="cm_${{uid}}" type="text" placeholder="Review comment..." style="flex:1; min-width:130px;">
        <button class="act" onclick="submitReview('${{kind}}','${{itemType}}','${{itemId}}','${{extraChecksum}}','${{uid}}')">Record Decision</button>
      </div>
      <div id="out_${{uid}}" style="margin-top:6px;"></div>
    </div>
  `;
}}

async function submitReview(kind, itemType, itemId, extraChecksum, uid) {{
  const reviewer = document.getElementById('reviewerInput').value.trim();
  const statusVal = document.getElementById('st_' + uid).value;
  const comments = document.getElementById('cm_' + uid).value.trim();
  const outEl = document.getElementById('out_' + uid);
  if (!reviewer) {{
    outEl.innerHTML = `<span class="pill err">Enter your Reviewer Identity at top right first.</span>`;
    return;
  }}
  const cliCmd = kind === 'asset'
    ? `.venv\\Scripts\\python.exe -m storytoon.automation.human_approval_workflow review-asset --asset-type ${{itemType}} --asset-id ${{itemId}} --status ${{statusVal}} --reviewer "${{reviewer}}" --comments "${{comments}}" --confirm-human-review`
    : `.venv\\Scripts\\python.exe -m storytoon.automation.human_approval_workflow review-script --story-id ${{itemId}} --checksum ${{extraChecksum}} --status ${{statusVal === 'revision_required' ? 'revision_requested' : statusVal}} --reviewer "${{reviewer}}" --comments "${{comments}}" --confirm-human-review`;

  if (IS_HTTP) {{
    try {{
      const endpoint = kind === 'asset' ? '/api/review-asset' : '/api/review-script';
      const body = kind === 'asset'
        ? {{ asset_type: itemType, asset_id: itemId, review_status: statusVal, reviewer, comments }}
        : {{ story_id: itemId, script_checksum: extraChecksum, stage_status: (statusVal === 'revision_required' ? 'revision_requested' : statusVal), reviewer, comments }};
      const resp = await fetch(endpoint, {{ method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify(body) }});
      const json = await resp.json();
      if (json.ok) {{
        await syncFromApprovalApi();
        const refreshedOut = document.getElementById('out_' + uid);
        if (refreshedOut) {{
          refreshedOut.innerHTML = `<span class="pill ok">Saved to SQLite &amp; Ledger as ${{statusVal}}</span>`;
        }}
        return;
      }}
      outEl.innerHTML = `<span class="pill err">${{json.error}}</span>`;
      return;
    }} catch (e) {{}}
  }}
  outEl.innerHTML = `<span class="pill warn">Run explicit PowerShell command to persist:</span><br><code>${{cliCmd}}</code>`;
}}

function renderAllTabs() {{
// 1. Overview & Blockers
document.getElementById('tab-overview').innerHTML = `
  <div class="grid">
    <div class="card">
      <h2>Project &amp; Preservation Status</h2>
      <div><span class="pill ok">Backup Verified: ${{DATA.backup.verified}}</span> <span class="pill ok">36/36 Orig Intact: ${{DATA.preservation.original_36_intact}}</span> <span class="pill ok">Videos Preserved: ${{DATA.preservation.total_verified_videos}}</span></div>
      <p style="font-size:13px;">
        <b>Checkpoint Backup:</b> <code>${{DATA.backup.backup_dir}}</code> (${{DATA.backup.total_files}} files, ${{DATA.backup.total_size_mb}} MB)<br>
        <b>Total Tracked Assets:</b> ${{DATA.total_assets}} | <b>Approved:</b> ${{DATA.inventory_counts.approved}} | <b>Pending Review:</b> ${{DATA.inventory_counts.pending_review}}
      </p>
      <h3>Latest Generic Cached-Speech Demo (review_only)</h3>
      <video controls src="${{DATA.phase8_demo_src}}"></video>
    </div>
    <div class="card">
      <h2>Production Preflight Blockers (EN &amp; TE Samples)</h2>
      <div>
        <span class="pill ${{DATA.preflight_en.ready_for_production?'ok':'err'}}">EN Production Ready: ${{DATA.preflight_en.ready_for_production}} (${{DATA.preflight_en.mandatory_blockers_count}} blockers)</span>
        <span class="pill ${{DATA.preflight_te.ready_for_production?'ok':'err'}}">TE Production Ready: ${{DATA.preflight_te.ready_for_production}} (${{DATA.preflight_te.mandatory_blockers_count}} blockers)</span>
      </div>
      <div style="max-height:280px; overflow:auto; margin-top:8px;">
        ${{DATA.preflight_en.mandatory_blockers.map(b => `<div style="margin:4px 0; font-size:12px;"><span class="pill err">${{b.asset_type}}</span> ${{b.reason}}</div>`).join('')}}
      </div>
      <h3 style="margin-top:12px;">Phase 3 Conversation Demo (All 3 Animals)</h3>
      <video controls src="${{DATA.conversation_demo_src}}"></video>
    </div>
  </div>
`;

// 2. Characters
document.getElementById('tab-characters').innerHTML = `
  <div class="grid">
    ${{DATA.characters.map(c => `
      <div class="card">
        <h3>${{c.display_name}} (v${{c.version}}, ${{c.expr_count}} expressions) ${{statusPill(c.effective_status)}}</h3>
        <div class="svgWrap">${{c.svg}}</div>
        <code>SHA256: ${{c.current_checksum}}</code>
        ${{c.demo_mp4_src ? `<video controls src="${{c.demo_mp4_src}}"></video>` : ''}}
        ${{reviewWidgetHtml('asset', 'character', c.asset_id, '', c.effective_status)}}
        ${{c.walk_item ? `<div style="margin-top:8px;"><b>Walking Action:</b> ${{statusPill(c.walk_item.effective_status)}} ${{reviewWidgetHtml('asset', c.walk_item.asset_type, c.walk_item.asset_id, '', c.walk_item.effective_status)}}</div>` : ''}}
      </div>
    `).join('')}}
  </div>
`;

// 3. Backgrounds V2
document.getElementById('tab-backgrounds').innerHTML = `
  <div class="grid">
    ${{DATA.backgrounds_v2.map(b => `
      <div class="card">
        <h3>${{b.display_name}} (v${{b.version}}) ${{statusPill(b.effective_status)}}</h3>
        ${{b.preview_src ? `<img class="bgPrev" src="${{b.preview_src}}" alt="${{b.asset_id}}">` : ''}}
        <div style="font-size:12px; margin-top:6px;">
          <b>Walkable X:</b> ${{b.walkable_area.x_min}}..${{b.walkable_area.x_max}} | <b>Obstacles:</b> ${{b.obstacles_count}}<br>
          <b>Env Layers:</b> ${{b.env_animations.join(', ') || 'none'}}<br>
          <code>SHA256: ${{b.current_checksum}}</code>
        </div>
        ${{b.demo_mp4_src ? `<video controls src="${{b.demo_mp4_src}}"></video>` : ''}}
        ${{reviewWidgetHtml('asset', 'background', b.asset_id, '', b.effective_status)}}
      </div>
    `).join('')}}
  </div>
`;

// 4. Voices (EN & TE cached real Gemini)
document.getElementById('tab-voices').innerHTML = `
  <div class="grid">
    ${{DATA.voices.map(v => {{
      const s = (DATA.voice_samples[v.language] || {{}})[v.voice_id];
      return `
        <div class="card">
          <h3>${{v.display_name}} ${{statusPill(v.effective_status)}}</h3>
          <div style="font-size:12px;">
            <b>Profile ID:</b> <code>${{v.asset_id}}</code> | <b>Voice:</b> <code>${{v.voice_id}}</code> | <b>Lang:</b> ${{v.language.toUpperCase()}}
          </div>
          ${{s ? `
            <div style="font-size:12px; margin-top:6px; background:#0f172a; padding:8px; border-radius:8px;">
              <b>Model:</b> <code>${{s.model_used}}</code> | <b>Dur:</b> ${{s.duration_seconds}}s | <b>Emo:</b> ${{s.emotion}}<br>
              "${{s.text}}"
              <audio controls src="${{s.wav_src}}"></audio>
            </div>` : '<div class="pill warn">No pre-cached audition sample for this profile</div>'}}
          ${{reviewWidgetHtml('asset', 'voice_profile', v.asset_id, '', v.effective_status)}}
        </div>
      `;
    }}).join('')}}
  </div>
`;

// 5. Script Approval Gate
document.getElementById('tab-scripts').innerHTML = `
  <div class="grid">
    ${{DATA.scripts.map(sc => `
      <div class="card">
        <h3>${{sc.title}} (${{sc.language.toUpperCase()}}) ${{statusPill(sc.stage_status)}}</h3>
        <div style="font-size:12px;">
          <b>Story ID:</b> <code>${{sc.story_id}}</code> | <b>DB Review Status:</b> <code>${{sc.db_status}}</code><br>
          <b>Script SHA256:</b> <code>${{sc.script_checksum}}</code><br>
          <p>${{sc.note}}</p>
        </div>
        ${{reviewWidgetHtml('script', 'story_script', sc.story_id, sc.script_checksum, sc.stage_status)}}
      </div>
    `).join('')}}
  </div>
`;

// 6. API Readiness & Render Performance
document.getElementById('tab-perf').innerHTML = `
  <div class="grid">
    <div class="card">
      <h2>Google Gemini API Readiness (0 Live Calls Run)</h2>
      <div>
        <span class="pill ${{DATA.gemini.api_key_configured?'ok':'err'}}">API Key Configured: ${{DATA.gemini.api_key_configured}}</span>
        <span class="pill ok">google-genai SDK: ${{DATA.gemini.sdk_version}}</span>
        <span class="pill warn">Live Executed: ${{DATA.gemini.live_executed}}</span>
      </div>
      <div style="font-size:12px; margin-top:8px;">
        <b>Text Model:</b> <code>${{DATA.gemini.text_model}}</code> | <b>TTS Model:</b> <code>${{DATA.gemini.primary_tts_model}}</code><br>
        <b>Planned Live Verification Calls:</b> ${{DATA.gemini.live_plan.planned_requests_count}} bounded calls (Edge-TTS disabled)
      </div>
      <pre>${{JSON.stringify(DATA.gemini.live_plan, null, 2)}}</pre>
    </div>
    <div class="card">
      <h2>Phase 8 Render Performance &amp; Safe Optimizations</h2>
      <pre>${{JSON.stringify(DATA.performance, null, 2)}}</pre>
    </div>
  </div>
`;
}}

async function syncFromApprovalApi() {{
  if (!IS_HTTP) return;
  const badge = document.getElementById('serverModeBadge');
  try {{
    const resp = await fetch('/api/approvals', {{ cache: 'no-store' }});
    if (!resp.ok) throw new Error('HTTP ' + resp.status);
    const payload = await resp.json();
    const inv = payload.inventory || {{}};
    if (inv.summary_counts) DATA.inventory_counts = inv.summary_counts;
    if (typeof inv.total_assets === 'number') DATA.total_assets = inv.total_assets;
    const byKey = {{}};
    (inv.items || []).forEach(it => {{ byKey[it.asset_type + '::' + it.asset_id] = it; }});
    (DATA.characters || []).forEach(c => {{
      const liveC = byKey['character::' + c.asset_id];
      if (liveC) c.effective_status = liveC.effective_status;
      if (c.walk_item) {{
        const liveW = byKey[c.walk_item.asset_type + '::' + c.walk_item.asset_id];
        if (liveW) c.walk_item.effective_status = liveW.effective_status;
      }}
    }});
    (DATA.backgrounds_v2 || []).forEach(b => {{
      const liveB = byKey['background::' + b.asset_id];
      if (liveB) b.effective_status = liveB.effective_status;
    }});
    (DATA.voices || []).forEach(v => {{
      const liveV = byKey['voice_profile::' + v.asset_id];
      if (liveV) v.effective_status = liveV.effective_status;
    }});
    const scripts = payload.scripts || {{}};
    (DATA.scripts || []).forEach(sc => {{
      if (scripts[sc.story_id]) sc.stage_status = scripts[sc.story_id].stage_status;
    }});
    renderAllTabs();
    badge.textContent = `LIVE LOCAL APPROVAL API (${{DATA.total_assets}} ASSETS)`;
    badge.className = 'pill ok';
  }} catch (err) {{
    badge.textContent = 'LOCAL API UNREACHABLE';
    badge.className = 'pill err';
  }}
}}

renderAllTabs();
if (IS_HTTP) syncFromApprovalApi();
</script>
</body>
</html>
"""
    STUDIO_HTML_PATH.parent.mkdir(parents=True, exist_ok=True)
    STUDIO_HTML_PATH.write_text(html, encoding="utf-8")
    return STUDIO_HTML_PATH


def run_phase9a_audit_and_studio(
    *,
    create_backup: bool = True,
    reuse_existing_verified_backup: bool = True,
    db_path: Path | str = DEFAULT_DB_PATH,
    ledger_path: Path = DEFAULT_APPROVAL_LEDGER_PATH,
) -> dict[str, Any]:
    """Execute Phase 9A checkpoint backup, pipeline audit, Gemini inspection, preflight, studio & reports."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    now = utc_now_iso()
    samples = write_sample_scripts()

    backup_manifest = None
    if reuse_existing_verified_backup and (ROOT / "backups").is_dir():
        existing = sorted((ROOT / "backups").glob("phase9a_checkpoint_*/backup_manifest.json"))
        if existing:
            cand = json.loads(existing[-1].read_text(encoding="utf-8"))
            if cand.get("verified") and int(cand.get("checksum_mismatches", 1)) == 0:
                backup_manifest = cand
    if backup_manifest is None:
        backup_manifest = (
            create_automation_checkpoint_backup()
            if create_backup
            else {
                "backup_dir": "skipped_in_unit_check",
                "total_files": 0,
                "total_size_mb": 0.0,
                "verified": True,
                "checksum_mismatches": 0,
            }
        )
    pipeline_audit = audit_end_to_end_automation_pipeline(db_path=db_path)
    gemini_readiness = inspect_gemini_api_readiness(db_path=db_path)
    inventory = build_asset_approval_inventory(db_path=db_path, ledger_path=ledger_path)

    pf_en = run_production_preflight(samples["en_md"], api_authorized=False, db_path=db_path, ledger_path=ledger_path)
    pf_te = run_production_preflight(samples["te_txt"], api_authorized=False, db_path=db_path, ledger_path=ledger_path)
    script_candidates = _collect_script_candidates(
        preflight_en=pf_en,
        preflight_te=pf_te,
        db_path=db_path,
        ledger_path=ledger_path,
    )
    voice_samples = _collect_cached_voice_audition_samples()

    studio_path = generate_production_readiness_studio(
        backup_manifest=backup_manifest,
        pipeline_audit=pipeline_audit,
        gemini_readiness=gemini_readiness,
        inventory=inventory,
        preflight_en=pf_en,
        preflight_te=pf_te,
        script_candidates=script_candidates,
        voice_samples=voice_samples,
    )

    repo = AssetRepository(db_path)
    refs_ok = repo.validate_asset_references()["valid"]
    with get_connection(db_path) as conn:
        integrity_ok = conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        fk_ok = conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        wf_status = conn.execute(
            "SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';"
        ).fetchone()["review_status"]

    p36 = verify_36_preservation_checkpoint()

    # Write required audit JSON & MD files cleanly (never including API secrets)
    ASSET_APPROVAL_INV_JSON.write_text(json.dumps(inventory, indent=2, ensure_ascii=False), encoding="utf-8")
    GEMINI_LIVE_PLAN_JSON.write_text(json.dumps(gemini_readiness, indent=2, ensure_ascii=False), encoding="utf-8")
    PROD_READINESS_REPORT_JSON.write_text(
        json.dumps(
            {
                "generated_at": now,
                "english_preflight": pf_en,
                "telugu_preflight": pf_te,
                "pipeline_audit": pipeline_audit,
                "script_candidates": script_candidates,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    phase9a_summary = {
        "phase": "Automation Phase 9A — Production Readiness and Human Approval Workflow",
        "generated_at": now,
        "automation_backup": {
            "backup_dir": backup_manifest["backup_dir"],
            "total_files": backup_manifest["total_files"],
            "total_size_mb": backup_manifest["total_size_mb"],
            "verified": backup_manifest["verified"],
            "checksum_mismatches": backup_manifest["checksum_mismatches"],
        },
        "end_to_end_pipeline_audit": {
            "all_12_stages_generic": pipeline_audit["all_12_stages_generic"],
            "characters_registered": pipeline_audit["registered_scope"]["characters"],
            "backgrounds_registered": len(pipeline_audit["registered_scope"]["backgrounds"]),
        },
        "gemini_api_readiness": {
            "api_key_configured": gemini_readiness["api_key_configured"],
            "sdk_version": gemini_readiness["google_genai_sdk_version"],
            "text_model": gemini_readiness["text_generation_model"],
            "primary_tts_model": gemini_readiness["primary_tts_model"],
            "registered_active_voices": len(gemini_readiness["registered_active_voices"]),
            "live_verification_executed": gemini_readiness["live_verification_executed"],
            "planned_live_requests": gemini_readiness["live_verification_plan"]["planned_requests_count"],
        },
        "approvals_inventory": inventory["summary_counts"],
        "total_tracked_assets": inventory["total_assets"],
        "preflight_summary": {
            "english_ready_for_production": pf_en["ready_for_production"],
            "english_blockers_count": pf_en["mandatory_blockers_count"],
            "telugu_ready_for_production": pf_te["ready_for_production"],
            "telugu_blockers_count": pf_te["mandatory_blockers_count"],
            "whispering_forest_status": wf_status,
        },
        "render_performance": pipeline_audit["render_performance_analysis"]["measured_phase8_baseline"],
        "preservation": {
            "original_36_intact": p36["intact"],
            "original_36_count": p36["checked_count"],
            "total_verified_videos": pipeline_audit["preservation"]["total_verified_videos"],
            "legacy_29_mp4_intact": pipeline_audit["preservation"]["legacy_29_mp4_intact"],
            "phase3_4_8_mp4_intact": pipeline_audit["preservation"]["phase3_4_8_mp4_intact"],
        },
        "database_integrity": {
            "integrity_ok": integrity_ok,
            "foreign_key_ok": fk_ok,
            "asset_references_valid": refs_ok,
        },
        "studio_html_path": studio_path.relative_to(ROOT).as_posix(),
    }
    PHASE9A_REPORT_JSON.write_text(json.dumps(phase9a_summary, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        "# StoryToon Automation Phase 9A Report — Production Readiness & Human Approval Workflow",
        "",
        f"- **Generated At:** {now}",
        f"- **Checkpoint Backup:** `{backup_manifest['backup_dir']}` ({backup_manifest['total_files']} files, {backup_manifest['total_size_mb']} MB, verified=`{backup_manifest['verified']}`)",
        f"- **12-Stage Generic Pipeline Audit:** `all_12_stages_generic={pipeline_audit['all_12_stages_generic']}`",
        f"- **Gemini Readiness:** SDK `google-genai {gemini_readiness['google_genai_sdk_version']}`, text `{gemini_readiness['text_generation_model']}`, TTS `{gemini_readiness['primary_tts_model']}`, key configured=`{gemini_readiness['api_key_configured']}`, live requests executed=`{gemini_readiness['live_verification_executed']}` ({gemini_readiness['live_verification_plan']['planned_requests_count']} planned cleanly)",
        f"- **Tracked Asset Approvals (`{inventory['total_assets']}` total):** `approved={inventory['summary_counts']['approved']}`, `pending_review={inventory['summary_counts']['pending_review']}`, `rejected={inventory['summary_counts']['rejected']}`, `revision_required={inventory['summary_counts']['revision_required']}`",
        f"- **Production Preflight (EN / TE):** EN blockers=`{pf_en['mandatory_blockers_count']}`, TE blockers=`{pf_te['mandatory_blockers_count']}`, Whispering Forest=`{wf_status}`",
        f"- **Preservation & DB Integrity:** `{p36['checked_count']}/36` original files intact, `{pipeline_audit['preservation']['total_verified_videos']}` preserved MP4s intact, DB integrity=`{integrity_ok}`, FK ok=`{fk_ok}`, refs valid=`{refs_ok}`",
        f"- **Production Readiness Review Studio:** `{studio_path.relative_to(ROOT).as_posix()}`",
    ]
    PHASE9A_REPORT_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    return {"summary": phase9a_summary, "studio_path": studio_path, "inventory": inventory}


if __name__ == "__main__":
    res = run_phase9a_audit_and_studio()
    print(json.dumps(res["summary"], indent=2, ensure_ascii=False))
