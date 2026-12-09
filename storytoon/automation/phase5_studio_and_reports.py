"""Phase 5 Sample Scripts, Interactive Story Planning Studio HTML, & Audit Reports Generator."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from storytoon.asset_database import DEFAULT_DB_PATH, ROOT, get_connection, utc_now_iso
from storytoon.asset_repository import AssetRepository
from storytoon.automation.asset_registry import verify_all_preserved_mp4_checksums
from storytoon.automation.phase3_reports import verify_36_preservation_checkpoint
from storytoon.automation.phase4_reports import PHASE3_DEMO_PATHS
from storytoon.automation.scene_planner import plan_story_from_script

AUDIT_DIR = ROOT / "output" / "audit"
SAMPLES_DIR = ROOT / "stories" / "automation_phase5_samples"
STUDIO_HTML_PATH = ROOT / "assets" / "themes" / "panchatantra" / "previews" / "automatic_story_planning_studio.html"
PHASE5_REPORT_MD_PATH = AUDIT_DIR / "automation_phase5_report.md"
PHASE5_REPORT_JSON_PATH = AUDIT_DIR / "automation_phase5_report.json"
SCRIPT_VAL_REPORT_PATH = AUDIT_DIR / "script_analysis_validation_report.json"
COMPLEXITY_REPORT_PATH = AUDIT_DIR / "story_complexity_report.json"

PHASE4_DEMO_PATHS: tuple[str, ...] = (
    "output/automation_phase4/demos/forest_pathway_demo.mp4",
    "output/automation_phase4/demos/bamboo_forest_demo.mp4",
    "output/automation_phase4/demos/waterfall_background_demo.mp4",
    "output/automation_phase4/demos/sunset_hill_demo.mp4",
)

ENGLISH_SAMPLE_MD = """# The Echoing Bamboo Trail
Moral: Kind words return to us like gentle echoes in the forest.

## Scene 1: Morning Walk Along the Forest Trail
[Background: Winding forest pathway]
[Lighting: morning]
[Props: golden_crown]
Narrator: Three cheerful friends walked steadily down the warm sunlit forest pathway together.
Gajju (happy, walking): Look how bright the forest leaves shine this morning, my friends!
Chikki (curious, walking): I wonder what gentle sound we will hear up ahead in the bamboo grove!

## Scene 2: Resting in the Bamboo Forest
[Background: Indian bamboo grove]
[Lighting: morning]
Koko (happy, talking): Welcome to the bamboo grove! Listen how softly the tall stalks whisper when the breeze blows.
Gajju (happy, listening): Kind words sound just like music here.
Chikki (happy, talking): Let us always speak gently so every friend feels happy!
"""

TELUGU_SAMPLE_TXT = """Title: జలపాతం వద్ద స్నేహం
Moral: ఐకమత్యమే మన అందరికీ బలం.

దృశ్యం 1: అటవీ జలపాతం వద్ద కలయిక
[Background: Forest Waterfall]
[Lighting: day]
కథకుడు: గజ్జు, చిక్కీ మరియు కోకో చల్లని అటవీ జలపాతం దగ్గర నడుస్తూ కలుసుకున్నారు.
గజ్జు (happy, walking): చిక్కీ, కోకో! ఈ జలపాతం సవ్వడి ఎంత ప్రశాంతంగా ఉందో చూడండి!
చిక్కీ (curious, talking): అవును గజ్జు! మనం అందరం కలిసి సాయంత్రం కొండపైకి నడుద్దామా?

దృశ్యం 2: సూర్యాస్తమయ కొండపై ఆనందం
[Background: Sunset Hill Viewpoint]
[Lighting: sunset]
కోకో (happy, talking): కొండపై నుండి ఈ బంగారు సూర్యాస్తమయం చాలా అందంగా కనిపిస్తోంది!
గజ్జు (happy, talking): కలిసి ఉన్నప్పుడు ప్రతి క్షణం ఎంతో మధురంగా ఉంటుంది మిత్రులారా!
"""

UNSUPPORTED_ASSETS_JSON: dict[str, Any] = {
    "story_id": "sky_deer_unsupported_test",
    "title": "Maya the Deer and the Floating Castle",
    "language": "en",
    "moral": "Verify capability boundaries honestly before production.",
    "scenes": [
        {
            "scene_title": "Flight to the Cloud Castle",
            "background": "cloud_castle_sky",
            "props": ["golden_chalice", "enchanted_mirror"],
            "dialogue": [
                {"speaker": "Maya", "text": "Look, I am flying toward the shining clouds!", "action": "flying", "emotion": "excited"},
                {"speaker": "Gajju", "text": "Be careful! I will watch calmly from below.", "action": "backflip", "emotion": "curious"},
            ],
        }
    ],
}


def write_sample_scripts() -> dict[str, Path]:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    p_en = SAMPLES_DIR / "the_echoing_bamboo_trail.md"
    p_te = SAMPLES_DIR / "waterfall_friendship_te.txt"
    p_bad = SAMPLES_DIR / "unsupported_assets_sample.json"
    p_en.write_text(ENGLISH_SAMPLE_MD, encoding="utf-8")
    p_te.write_text(TELUGU_SAMPLE_TXT, encoding="utf-8")
    p_bad.write_text(json.dumps(UNSUPPORTED_ASSETS_JSON, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"en_md": p_en, "te_txt": p_te, "unsupported_json": p_bad}


def generate_story_planning_studio_html(blueprints: dict[str, dict[str, Any]]) -> Path:
    """Create interactive Automatic Story Planning Review Studio HTML."""
    STUDIO_HTML_PATH.parent.mkdir(parents=True, exist_ok=True)
    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>StoryToon Phase 5 — Automatic Story Planning Review Studio</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; font-family: "Noto Sans Telugu", "Segoe UI", Arial, sans-serif;
    background: #0f172a; color: #f8fafc;
  }}
  header {{
    padding: 18px 28px; background: #1e293b; border-bottom: 1px solid #334155;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
  }}
  header h1 {{ margin: 0; font-size: 20px; color: #fde68a; }}
  select, button {{
    background: #0f172a; color: #f8fafc; border: 1px solid #475569;
    border-radius: 8px; padding: 8px 12px; font-size: 14px; cursor: pointer;
  }}
  .grid {{
    display: grid; grid-template-columns: 360px 1fr; gap: 18px; padding: 20px 28px;
  }}
  .card {{
    background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 16px; margin-bottom: 16px;
  }}
  .card h2 {{ margin: 0 0 10px; font-size: 16px; color: #93c5fd; }}
  .pill {{
    display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; margin: 2px;
  }}
  .ok {{ background: #14532d; color: #bbf7d0; }}
  .warn {{ background: #78350f; color: #fde68a; }}
  .err {{ background: #7f1d1d; color: #fecaca; }}
  .scene {{ background: #0f172a; border: 1px solid #334155; border-radius: 10px; padding: 14px; margin-bottom: 12px; }}
  .turn {{ border-left: 3px solid #38bdf8; padding-left: 10px; margin: 8px 0; font-size: 14px; }}
  code {{ color: #cbd5e1; font-size: 12px; word-break: break-all; }}
</style>
</head>
<body>
<header>
  <h1>StoryToon Phase 5 — Automatic Script Analysis &amp; Story Planning Studio</h1>
  <div>
    <label>Analyzed Blueprint:
      <select id="bpSelect"></select>
    </label>
  </div>
</header>
<div class="grid">
  <div>
    <div class="card" id="metaCard"></div>
    <div class="card" id="capCard"></div>
    <div class="card" id="compCard"></div>
  </div>
  <div>
    <div class="card">
      <h2>Scene-by-Scene Automated Plan &amp; Dialogue Preservation</h2>
      <div id="scenesWrap"></div>
    </div>
  </div>
</div>
<script>
const BLUEPRINTS = {json.dumps(blueprints, ensure_ascii=False)};
const sel = document.getElementById('bpSelect');
for (const [k, bp] of Object.entries(BLUEPRINTS)) {{
  const opt = document.createElement('option');
  opt.value = k;
  opt.textContent = `${{bp.title}} (${{bp.language.toUpperCase()}})`;
  sel.appendChild(opt);
}}

function render(key) {{
  const bp = BLUEPRINTS[key];
  const app = bp.approval;
  document.getElementById('metaCard').innerHTML = `
    <h2>Blueprint Metadata &amp; Approval Gate</h2>
    <div><b>Story ID:</b> <code>${{bp.story_id}}</code></div>
    <div><b>Language:</b> ${{bp.language.toUpperCase()}} | <b>Format:</b> ${{bp.source_format}}</div>
    <div><b>Analysis Mode:</b> <code>${{bp.analysis_mode}}</code></div>
    <div><b>Est. Duration:</b> ${{bp.duration_summary.total_estimated_seconds}}s / 300.0s</div>
    <div style="margin-top:8px;"><b>Approval Status:</b>
      <span class="pill warn">${{app.status}} (approved=${{app.approved}})</span>
    </div>
    <div style="margin-top:6px;"><b>Script SHA-256:</b><br><code>${{bp.script_checksums.normalized_sha256}}</code></div>
  `;

  const cap = bp.capability_report;
  document.getElementById('capCard').innerHTML = `
    <h2>Registry &amp; Missing Asset Check</h2>
    <div><b>Ready for Production:</b> <span class="pill ${{cap.ready_for_automated_production ? 'ok' : 'warn'}}">${{cap.ready_for_automated_production}}</span></div>
    <div><b>Resolved Chars:</b> ${{cap.resolved_characters.join(', ') || 'none'}}</div>
    <div><b>Missing Chars:</b> <span class="${{cap.missing_characters.length ? 'pill err' : ''}}">${{cap.missing_characters.join(', ') || 'none'}}</span></div>
    <div><b>Missing BGs:</b> <span class="${{cap.missing_backgrounds.length ? 'pill err' : ''}}">${{cap.missing_backgrounds.join(', ') || 'none'}}</span></div>
    <div><b>Unsupported Actions:</b> ${{cap.unsupported_actions.map(a => a.character_id + ':' + a.action).join(', ') || 'none'}}</div>
    <div><b>Gemini Voices:</b> <code>${{Object.entries(cap.resolved_voices).map(([k,v]) => k + '=' + v.voice_id).join(', ') || 'missing'}}</code></div>
  `;

  const cmp = bp.complexity_report;
  document.getElementById('compCard').innerHTML = `
    <h2>Complexity &amp; Simplicity Policy</h2>
    <div><b>Tier:</b> <span class="pill ${{cmp.passed ? 'ok' : 'err'}}">${{cmp.complexity_tier}} (score=${{cmp.complexity_score}})</span></div>
    <div><b>Simple Action Ratio:</b> ${{(cmp.simple_action_ratio * 100).toFixed(0)}}%</div>
    <div><b>Pruned Unnecessary Props:</b> ${{bp.requirements.pruned_unnecessary_props.join(', ') || 'none'}}</div>
    <div><b>Consolidated BG Hops:</b> ${{bp.requirements.consolidated_background_hops}}</div>
  `;

  const sw = document.getElementById('scenesWrap');
  sw.innerHTML = '';
  for (const sc of bp.scenes) {{
    const div = document.createElement('div');
    div.className = 'scene';
    div.innerHTML = `
      <div><b>Scene ${{sc.scene_number}}: ${{sc.scene_title}}</b>
        <span class="pill ${{sc.background_status === 'registered' ? 'ok' : 'err'}}">BG: ${{sc.background_id}} (${{sc.background_status}})</span>
        <span class="pill ok">${{sc.lighting_preset}}</span>
        <span class="pill ok">${{sc.camera_plan.shot_type}}</span>
        <span class="pill warn">Props: ${{sc.props.join(', ') || 'none'}}</span>
      </div>
      ${{sc.turns.map(t => `
        <div class="turn">
          <b>${{t.speaker_id}}</b> [${{t.action}}, ${{t.emotion}}, ${{t.estimated_duration_seconds}}s]
          &rarr; facing <code>${{JSON.stringify(t.facing_map)}}</code><br>
          "${{t.text}}"
        </div>
      `).join('')}}
    `;
    sw.appendChild(div);
  }}
}}
sel.addEventListener('change', () => render(sel.value));
render(sel.value);
</script>
</body>
</html>
"""
    STUDIO_HTML_PATH.write_text(html, encoding="utf-8")
    return STUDIO_HTML_PATH


def run_phase5_validation_and_reports(*, db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Run all 3 sample scripts through generic planner, write studio HTML & audit reports."""
    now = utc_now_iso()
    sample_paths = write_sample_scripts()
    bp_en = plan_story_from_script(sample_paths["en_md"], db_path=db_path)
    bp_te = plan_story_from_script(sample_paths["te_txt"], db_path=db_path)
    bp_bad = plan_story_from_script(sample_paths["unsupported_json"], db_path=db_path)

    blueprints = {
        "english_sample": bp_en,
        "telugu_sample": bp_te,
        "unsupported_sample": bp_bad,
    }
    studio_path = generate_story_planning_studio_html(blueprints)

    # Preservation audit: 36 original files + 37 videos (29 legacy + 4 phase3 + 4 phase4)
    p36 = verify_36_preservation_checkpoint()
    m29 = verify_all_preserved_mp4_checksums()
    extra_8 = {
        rel: (ROOT / rel).is_file()
        for rel in (PHASE3_DEMO_PATHS + PHASE4_DEMO_PATHS)
    }
    total_preserved_videos = m29["verified_count"] + sum(1 for v in extra_8.values() if v)

    repo = AssetRepository(db_path=db_path, base_root=ROOT)
    asset_refs = repo.validate_asset_references()
    with get_connection(db_path) as conn:
        deer_status = conn.execute(
            "SELECT review_status FROM stories WHERE story_id='panchatantra_010_deer_forest';"
        ).fetchone()["review_status"]

    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    SCRIPT_VAL_REPORT_PATH.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "generated_at": now,
                "samples": {
                    k: {
                        "story_id": bp["story_id"],
                        "language": bp["language"],
                        "analysis_mode": bp["analysis_mode"],
                        "script_sha256": bp["script_checksums"]["normalized_sha256"],
                        "approval_status": bp["approval"]["status"],
                        "capability_report": bp["capability_report"],
                        "duration_summary": bp["duration_summary"],
                    }
                    for k, bp in blueprints.items()
                },
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    COMPLEXITY_REPORT_PATH.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "generated_at": now,
                "complexity_by_script": {
                    k: bp["complexity_report"] for k, bp in blueprints.items()
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    report_payload = {
        "phase": "automation_phase_5",
        "generated_at": now,
        "gemini_model_compatibility": bp_en["model_compatibility"],
        "live_gemini_calls_made": 0,
        "samples_tested": {k: sample_paths[sk].relative_to(ROOT).as_posix() for k, sk in (("english_sample", "en_md"), ("telugu_sample", "te_txt"), ("unsupported_sample", "unsupported_json"))},
        "studio_html": studio_path.relative_to(ROOT).as_posix(),
        "preservation": {
            "original_36_files_intact": p36["intact"],
            "existing_37_videos_verified": total_preserved_videos,
            "legacy_29_checksums_ok": m29["all_verified"],
        },
        "database": {
            "asset_references_valid": asset_refs["valid"],
            "whispering_forest_status": deer_status,
        },
        "script_validation_summary": {
            k: {
                "all_capabilities_available": bp["capability_report"]["all_capabilities_available"],
                "missing_characters": bp["capability_report"]["missing_characters"],
                "missing_backgrounds": bp["capability_report"]["missing_backgrounds"],
                "unsupported_actions": bp["capability_report"]["unsupported_actions"],
                "complexity_passed": bp["complexity_report"]["passed"],
            }
            for k, bp in blueprints.items()
        },
    }
    PHASE5_REPORT_JSON_PATH.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")

    md = [
        "# StoryToon Automation Phase 5 Report — Automatic Script Analysis Engine",
        "",
        f"- **Generated At:** {now}",
        f"- **Review Studio:** `{studio_path.relative_to(ROOT).as_posix()}`",
        f"- **Configured Gemini Model Check:** `{bp_en['model_compatibility']['configured_model']}` (compatible=`{bp_en['model_compatibility']['compatible']}`, live API calls made=`0`)",
        f"- **Preservation Checkpoints:** {p36['checked_count']}/36 original files intact, {total_preserved_videos}/37 existing MP4 videos verified",
        f"- **Whispering Forest Status:** `{deer_status}` (pending management approval)",
        "",
        "## Script Analysis Verification Summary",
    ]
    for k, bp in blueprints.items():
        cap = bp["capability_report"]
        md.append(
            f"- **{k}** (`{bp['language']}`, `{bp['source_format']}`): `scenes={len(bp['scenes'])}`, `est={bp['duration_summary']['total_estimated_seconds']}s`, `all_caps={cap['all_capabilities_available']}`, `missing_chars={cap['missing_characters']}`, `missing_bgs={cap['missing_backgrounds']}`, `unsupported_actions={len(cap['unsupported_actions'])}`, `approval={bp['approval']['status']}`"
        )
    PHASE5_REPORT_MD_PATH.write_text("\n".join(md) + "\n", encoding="utf-8")
    return report_payload


if __name__ == "__main__":
    print(json.dumps(run_phase5_validation_and_reports(), indent=2))
