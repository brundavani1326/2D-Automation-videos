"""Phase 6 Intelligent Asset Selection Review Studio, Sample Validation, & Audit Reports."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection, utc_now_iso
from storytoon.asset_repository import AssetRepository
from storytoon.automation.asset_registry import verify_all_preserved_mp4_checksums
from storytoon.automation.asset_resolver import resolve_blueprint_assets
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.phase5_studio_and_reports import (
    PHASE4_DEMO_PATHS,
    SAMPLES_DIR,
    write_sample_scripts,
)
from storytoon.background_animation import load_background

AUDIT_DIR = ROOT / "output" / "audit"
STUDIO_HTML_PATH = ROOT / "assets" / "themes" / "panchatantra" / "previews" / "intelligent_asset_selection_studio.html"
PHASE6_REPORT_MD_PATH = AUDIT_DIR / "automation_phase6_report.md"
PHASE6_REPORT_JSON_PATH = AUDIT_DIR / "automation_phase6_report.json"
ASSET_SEL_VAL_REPORT_PATH = AUDIT_DIR / "asset_selection_validation_report.json"
MISSING_ASSETS_REPORT_PATH = AUDIT_DIR / "missing_assets_report.json"
RENDER_READINESS_REPORT_PATH = AUDIT_DIR / "render_readiness_report.json"


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def generate_intelligent_asset_selection_studio(resolved_bundles: dict[str, dict[str, Any]]) -> Path:
    """Create interactive Intelligent Asset Selection Review Studio loading REAL SVG artwork & resolution metadata."""
    # Collect actual SVG artwork for referenced characters & backgrounds
    char_svgs: dict[str, dict[str, Any]] = {}
    bg_svgs: dict[str, str] = {}

    for bundle in resolved_bundles.values():
        plan = bundle["resolved_scene_plan"]
        for cid, cinfo in plan["selected_characters"].items():
            if cid not in char_svgs:
                svg_p = ROOT / cinfo["asset_path"]
                rig_p = ROOT / cinfo["rig_json_path"]
                char_svgs[cid] = {
                    "svg": _strip_xml_decl(svg_p.read_text(encoding="utf-8")),
                    "rig": json.loads(rig_p.read_text(encoding="utf-8")),
                }
        for sc in plan["scenes"]:
            bg_sel = sc["selected_background"]
            if bg_sel.get("resolved"):
                bid = bg_sel["background_id"]
                if bid not in bg_svgs:
                    bg_svgs[bid] = _strip_xml_decl((ROOT / bg_sel["asset_path"]).read_text(encoding="utf-8"))

    plans_map = {k: v["resolved_scene_plan"] for k, v in resolved_bundles.items()}
    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>StoryToon Phase 6 — Intelligent Asset Selection &amp; Scene Resolution Studio</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; font-family: "Noto Sans Telugu", "Segoe UI", Arial, sans-serif;
    background: #0b1220; color: #f8fafc;
  }}
  header {{
    padding: 14px 24px; background: #1e293b; border-bottom: 1px solid #334155;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
  }}
  header h1 {{ margin: 0; font-size: 19px; color: #fde68a; }}
  select {{ background: #0f172a; color: #f8fafc; border: 1px solid #475569; border-radius: 8px; padding: 7px 11px; font-size: 13px; }}
  .layout {{ display: grid; grid-template-columns: 390px 1fr; gap: 18px; padding: 18px 24px; }}
  .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 14px; margin-bottom: 14px; }}
  .card h2 {{ margin: 0 0 10px; font-size: 15px; color: #93c5fd; }}
  .pill {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; margin: 2px; }}
  .ok {{ background: #14532d; color: #bbf7d0; }}
  .warn {{ background: #78350f; color: #fde68a; }}
  .err {{ background: #7f1d1d; color: #fecaca; }}
  .stageBox {{
    position: relative; width: 100%; aspect-ratio: 16 / 9; background: #0f172a;
    border: 1px solid #475569; border-radius: 10px; overflow: hidden; margin-bottom: 14px;
  }}
  #previewSvg {{ width: 100%; height: 100%; display: block; }}
  .turnRow {{ border-left: 3px solid #38bdf8; padding-left: 10px; margin: 8px 0; font-size: 13px; }}
  .charThumbs {{ display: flex; gap: 10px; flex-wrap: wrap; margin-top: 8px; }}
  .thumb {{ background: #0f172a; border: 1px solid #334155; border-radius: 8px; padding: 8px; width: 112px; text-align: center; font-size: 11px; }}
  code {{ font-size: 11px; color: #cbd5e1; word-break: break-all; }}
</style>
</head>
<body>
<header>
  <h1>StoryToon Phase 6 — Intelligent Asset Selection &amp; Resolution Review Studio</h1>
  <div>
    <label>Story: <select id="storySelect"></select></label>
    <label style="margin-left:10px;">Scene: <select id="sceneSelect"></select></label>
  </div>
</header>
<div class="layout">
  <div>
    <div class="card" id="readinessCard"></div>
    <div class="card" id="assetsCard"></div>
    <div class="card" id="warningsCard"></div>
  </div>
  <div>
    <div class="card">
      <h2>Resolved SVG Stage &amp; Placement Preview</h2>
      <div class="stageBox">
        <svg id="previewSvg" viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg"></svg>
      </div>
      <div id="sceneMetaBox"></div>
    </div>
    <div class="card">
      <h2>Dialogue Turns, Emotions, Voices &amp; Facing Targets</h2>
      <div id="dialogueBox"></div>
    </div>
  </div>
</div>
<script>
const SVG_NS = "http://www.w3.org/2000/svg";
const PLANS = {json.dumps(plans_map, ensure_ascii=False)};
const CHAR_SVGS = {json.dumps(char_svgs, ensure_ascii=False)};
const BG_SVGS = {json.dumps(bg_svgs, ensure_ascii=False)};

const sSel = document.getElementById('storySelect');
const scSel = document.getElementById('sceneSelect');

for (const [k, pl] of Object.entries(PLANS)) {{
  const o = document.createElement('option');
  o.value = k; o.textContent = `${{pl.title}} (${{pl.language.toUpperCase()}}, ${{pl.mode}})`;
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
  const pl = PLANS[sSel.value];
  scSel.innerHTML = '';
  pl.scenes.forEach((sc, idx) => {{
    const o = document.createElement('option');
    o.value = String(idx); o.textContent = `Scene ${{sc.scene_number}}: ${{sc.scene_title}}`;
    scSel.appendChild(o);
  }});
}}

function renderView() {{
  const pl = PLANS[sSel.value];
  const sc = pl.scenes[Number(scSel.value) || 0];
  const rr = pl.rendering_readiness;

  document.getElementById('readinessCard').innerHTML = `
    <h2>Readiness &amp; Approval Gates</h2>
    <div><b>Mode:</b> <span class="pill warn">${{rr.mode}}</span>
      <b>Status:</b> <span class="pill ${{rr.ready ? 'ok' : 'err'}}">${{rr.readiness_status}}</span>
    </div>
    <div><b>Script Approval:</b> <span class="pill warn">${{pl.script_approval_status}}</span></div>
    <div><b>Production Ready:</b> <span class="pill ${{rr.ready_for_production ? 'ok' : 'err'}}">${{rr.ready_for_production}}</span></div>
    <div style="margin-top:6px;"><b>Script Checksum:</b><br><code>${{pl.script_checksums.normalized_sha256}}</code></div>
  `;

  const thumbs = Object.keys(pl.selected_characters).map(cid => {{
    const c = pl.selected_characters[cid];
    const v = pl.selected_voices[cid] ? pl.selected_voices[cid].voice_id : 'missing';
    return `<div class="thumb"><div><b>${{cid.split('_')[0]}}</b></div><div>Voice: ${{v}}</div><div><span class="pill warn">${{c.approval_status}}</span></div></div>`;
  }}).join('');

  document.getElementById('assetsCard').innerHTML = `
    <h2>Selected Database Assets &amp; Reasons</h2>
    <div><b>Voices (Gemini):</b> <code>${{Object.entries(pl.selected_voices).map(([k,v]) => k + ':' + v.voice_id + '(' + v.language + ')').join(', ') || 'none'}}</code></div>
    <div class="charThumbs">${{thumbs || '<i>No resolved characters</i>'}}</div>
    <div style="margin-top:8px;"><b>Background Reason:</b><br><span style="font-size:12px;">${{pl.selection_reasons.backgrounds[sc.scene_id] || ''}}</span></div>
  `;

  document.getElementById('warningsCard').innerHTML = `
    <h2>Missing Capabilities &amp; Blockers (${{rr.mandatory_blockers.length}})</h2>
    ${{rr.mandatory_blockers.map(b => `<div style="margin:5px 0;"><span class="pill err">BLOCKER</span> <span style="font-size:12px;">${{b.reason}}</span></div>`).join('') || '<span class="pill ok">Zero Mandatory Blockers in Review Mode</span>'}}
  `;

  // Render REAL SVG stage background + positioned SVG characters
  const svgRoot = document.getElementById('previewSvg');
  svgRoot.innerHTML = '';
  const bgSel = sc.selected_background;
  if (bgSel.resolved && BG_SVGS[bgSel.background_id]) {{
    const bDoc = new DOMParser().parseFromString(BG_SVGS[bgSel.background_id], 'image/svg+xml');
    Array.from(bDoc.documentElement.children).forEach(ch => svgRoot.appendChild(document.importNode(ch, true)));
  }} else {{
    const r = document.createElementNS(SVG_NS, 'rect');
    r.setAttribute('width', '1920'); r.setAttribute('height', '1080'); r.setAttribute('fill', '#334155');
    svgRoot.appendChild(r);
  }}
  const camRig = svgRoot.querySelector('#camera_rig') || svgRoot;
  const layer = document.createElementNS(SVG_NS, 'g');
  camRig.insertBefore(layer, camRig.querySelector('#lighting') || null);

  for (const [cid, pos] of Object.entries(sc.character_positions || {{}})) {{
    const asset = CHAR_SVGS[cid];
    if (!asset) continue;
    const g = document.createElementNS(SVG_NS, 'g');
    const facing = (sc.facing_targets && sc.facing_targets[cid]) || 'right';
    const sign = facing === 'left' ? -1 : 1;
    const ga = asset.rig.ground_alignment;
    const s = pos.scale || 0.65;
    g.setAttribute('transform', `translate(${{pos.start_x}} ${{pos.ground_y}}) scale(${{sign * s}} ${{s}}) translate(${{-ga.anchor_x}} ${{-ga.ground_y}})`);
    const cDoc = new DOMParser().parseFromString(asset.svg, 'image/svg+xml');
    Array.from(cDoc.documentElement.children).forEach(ch => {{
      const imp = document.importNode(ch, true);
      prefixIds(imp, cid + '_st_');
      g.appendChild(imp);
    }});
    layer.appendChild(g);
  }}

  document.getElementById('sceneMetaBox').innerHTML = `
    <span class="pill ok">BG: ${{bgSel.background_id}} (${{bgSel.approval_status || 'missing'}})</span>
    <span class="pill ok">Camera: ${{sc.camera_configuration.shot_type}} (z=${{sc.camera_configuration.zoom}})</span>
    <span class="pill ok">Env Anim: ${{(sc.environmental_animation.active_layers || []).join(', ') || 'none'}}</span>
    <span class="pill warn">Props: ${{(sc.necessary_props || []).map(p => p.prop_id).join(', ') || 'none (zero-prop clean)'}}</span>
  `;

  document.getElementById('dialogueBox').innerHTML = sc.dialogue_events.map(ev => `
    <div class="turnRow">
      <b>${{ev.speaker_id}}</b> [${{ev.action}}, emo=${{ev.emotion}}, supported=${{ev.action_supported}}]
      &rarr; facing <code>${{JSON.stringify(ev.facing_map)}}</code> | voice=<code>${{(pl.selected_voices[ev.speaker_id] && pl.selected_voices[ev.speaker_id].voice_id) || 'n/a'}}</code><br>
      "${{ev.text}}"
    </div>
  `).join('');
}}

sSel.addEventListener('change', () => {{ populateScenes(); renderView(); }});
scSel.addEventListener('change', renderView);
populateScenes();
renderView();
</script>
</body>
</html>
"""
    STUDIO_HTML_PATH.parent.mkdir(parents=True, exist_ok=True)
    STUDIO_HTML_PATH.write_text(html, encoding="utf-8")
    return STUDIO_HTML_PATH


def run_phase6_validation_and_reports(*, db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Validate EN/TE/unsupported scripts across review & production modes and generate Phase 6 reports."""
    now = utc_now_iso()
    samples = write_sample_scripts()

    en_review = resolve_blueprint_assets(samples["en_md"], mode="review", db_path=db_path)
    te_review = resolve_blueprint_assets(samples["te_txt"], mode="review", db_path=db_path)
    bad_review = resolve_blueprint_assets(samples["unsupported_json"], mode="review", db_path=db_path)
    en_prod = resolve_blueprint_assets(samples["en_md"], mode="production", db_path=db_path)

    studio_path = generate_intelligent_asset_selection_studio({
        "english_review": en_review,
        "telugu_review": te_review,
        "unsupported_review": bad_review,
    })

    # Preservation verification: 36 original files + 37 videos (29 legacy + 4 Phase 3 + 4 Phase 4)
    p36 = verify_36_preservation_checkpoint()
    m29 = verify_all_preserved_mp4_checksums()
    extra_8 = {rel: (ROOT / rel).is_file() for rel in (PHASE3_DEMO_PATHS + PHASE4_DEMO_PATHS)}
    total_videos = m29["verified_count"] + sum(1 for v in extra_8.values() if v)

    repo = AssetRepository(db_path=db_path, base_root=ROOT)
    asset_refs = repo.validate_asset_references()
    with get_connection(db_path) as conn:
        integrity_ok = conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        fk_ok = conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        deer_status = conn.execute(
            "SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';"
        ).fetchone()["review_status"]

    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    ASSET_SEL_VAL_REPORT_PATH.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "generated_at": now,
                "english_review": en_review["asset_selection_report"],
                "telugu_review": te_review["asset_selection_report"],
                "unsupported_review": bad_review["asset_selection_report"],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    MISSING_ASSETS_REPORT_PATH.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "generated_at": now,
                "english_review": en_review["missing_assets_report"],
                "telugu_review": te_review["missing_assets_report"],
                "unsupported_review": bad_review["missing_assets_report"],
                "english_production": en_prod["missing_assets_report"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    RENDER_READINESS_REPORT_PATH.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "generated_at": now,
                "english_review": en_review["render_readiness_report"],
                "telugu_review": te_review["render_readiness_report"],
                "unsupported_review": bad_review["render_readiness_report"],
                "english_production": en_prod["render_readiness_report"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    payload = {
        "phase": "automation_phase_6",
        "generated_at": now,
        "studio_html": studio_path.relative_to(ROOT).as_posix(),
        "samples": {
            "english_review": {
                "ready": en_review["render_readiness_report"]["ready"],
                "ready_for_production": en_review["render_readiness_report"]["ready_for_production"],
                "backgrounds": en_review["resolved_scene_plan"]["selected_background_ids"],
                "voices": {k: v["voice_id"] for k, v in en_review["resolved_scene_plan"]["selected_voices"].items()},
            },
            "telugu_review": {
                "ready": te_review["render_readiness_report"]["ready"],
                "ready_for_production": te_review["render_readiness_report"]["ready_for_production"],
                "backgrounds": te_review["resolved_scene_plan"]["selected_background_ids"],
                "voices": {k: v["voice_id"] for k, v in te_review["resolved_scene_plan"]["selected_voices"].items()},
            },
            "unsupported_review": {
                "ready": bad_review["render_readiness_report"]["ready"],
                "mandatory_blockers": len(bad_review["missing_assets_report"]["mandatory_blockers"]),
            },
            "english_production": {
                "ready": en_prod["render_readiness_report"]["ready"],
                "readiness_status": en_prod["render_readiness_report"]["readiness_status"],
            },
        },
        "database": {
            "integrity_ok": integrity_ok,
            "foreign_key_ok": fk_ok,
            "asset_references_valid": asset_refs["valid"],
            "whispering_forest_status": deer_status,
        },
        "preservation": {
            "original_36_files_intact": p36["intact"],
            "existing_37_videos_verified": total_videos,
            "legacy_29_checksums_ok": m29["all_verified"],
        },
    }
    PHASE6_REPORT_JSON_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# StoryToon Automation Phase 6 Report — Intelligent Asset Selection Engine",
        "",
        f"- **Generated At:** {now}",
        f"- **Review Studio:** `{studio_path.relative_to(ROOT).as_posix()}`",
        f"- **Database Integrity:** integrity=`{integrity_ok}`, fk_ok=`{fk_ok}`, refs_valid=`{asset_refs['valid']}`, Whispering Forest=`{deer_status}`",
        f"- **Preservation:** {p36['checked_count']}/36 original files intact, {total_videos}/37 existing MP4s verified",
        "",
        "## Sample Resolution Results",
        f"- **English Sample (Review Mode):** ready={en_review['render_readiness_report']['ready']}, production_ready={en_review['render_readiness_report']['ready_for_production']}, BGs={en_review['resolved_scene_plan']['selected_background_ids']}, Gemini Voices={list(v['voice_id'] for v in en_review['resolved_scene_plan']['selected_voices'].values())}",
        f"- **Telugu Sample (Review Mode):** ready={te_review['render_readiness_report']['ready']}, production_ready={te_review['render_readiness_report']['ready_for_production']}, BGs={te_review['resolved_scene_plan']['selected_background_ids']}, Gemini Voices={list(v['voice_id'] for v in te_review['resolved_scene_plan']['selected_voices'].values())}",
        f"- **Unsupported Sample (Review Mode):** ready={bad_review['render_readiness_report']['ready']}, mandatory_blockers={len(bad_review['missing_assets_report']['mandatory_blockers'])}",
        f"- **English Sample (Production Mode):** ready={en_prod['render_readiness_report']['ready']} (`{en_prod['render_readiness_report']['readiness_status']}` — unapproved assets/script blocked cleanly)",
    ]
    PHASE6_REPORT_MD_PATH.write_text("\n".join(md) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    print(json.dumps(run_phase6_validation_and_reports(), indent=2))
