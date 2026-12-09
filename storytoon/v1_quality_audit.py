"""Version 1 cartoon quality audit builder inspecting V1 MP4 timelines and extracted frames."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
V1_PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
AUDIT_DIR = ROOT_DIR / "output" / "audit"


def generate_v1_quality_audit() -> dict[str, Any]:
    """Generate timestamped audit of V1 visual, narrative, audio, and acting flaws."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    tl_en = json.loads((V1_PLAN_DIR / "timelines" / "master_timeline_en.json").read_text(encoding="utf-8"))
    tl_te = json.loads((V1_PLAN_DIR / "timelines" / "master_timeline_te.json").read_text(encoding="utf-8"))

    findings: list[dict[str, Any]] = [
        {
            "issue_id": "v1_facing_01",
            "category": "incorrect_character_facing_direction",
            "severity": "critical",
            "timestamps_en": ["00:00-03:35 (all 10 scenes where Chikki is on right)"],
            "timestamps_te": ["00:00-03:29 (all 10 scenes where Chikki is on right)"],
            "evidence": "chikki_squirrel rig defaults to three_quarter_right and had no facing flip; when placed on right slot (x=1245..1380) conversing with gajju_elephant on left slot (x=540..670), Chikki spoke facing away to the right edge with her back toward Gajju (confirmed in s06_a.png, s09_mid.png, scene_08.png).",
        },
        {
            "issue_id": "v1_eye_dir_02",
            "category": "incorrect_eye_direction",
            "severity": "high",
            "timestamps_en": ["00:26-00:34", "02:01-02:18", "03:03-03:18"],
            "evidence": "Listener eyes and head faced forward/right rather than tracking the speaker (e.g. Chikki at s09_mid.png and Scene 6 looking away right while addressing Gajju on left).",
        },
        {
            "issue_id": "v1_voices_03",
            "category": "unattractive_synthetic_voices",
            "severity": "high",
            "timestamps_en": ["00:00-03:35"],
            "timestamps_te": ["00:00-03:29"],
            "evidence": "Edge-TTS Neural voices with mechanical pitch/rate % shifts lacked playful expressive storytelling warmth and charming youthful characterization for children aged 4-12.",
        },
        {
            "issue_id": "v1_unnecessary_bg_04",
            "category": "irrelevant_or_excessive_background_switches",
            "severity": "medium",
            "timestamps_en": ["00:48-01:13 (Scene 3 forest_pathway)", "02:58-03:17 (Scene 9 clearing jump)"],
            "evidence": "Story abruptly switched locations (clearing -> garden -> pathway -> garden -> riverbank -> garden -> clearing -> garden) across 10 scenes, breaking spatial continuity during direct garden follow-ups.",
        },
        {
            "issue_id": "v1_unnecessary_props_05",
            "category": "unused_or_unnecessary_props_and_overlap",
            "severity": "high",
            "timestamps_en": ["00:12 (s01_mid)", "01:14-01:36 (scene_04)", "02:28 (s07_mid)", "03:03 (s09_mid)"],
            "evidence": "All 10 Phase 2C props were shoehorned across scenes regardless of necessity: wooden_basket behind Chikki's tail in s01_mid & s07_mid, forest_stone tucked behind Gajju's rear leg in s01_mid, watering_pot overlapping planted golden_seed in scene_04, and mango_fruit intersecting Chikki's body in s09_mid.",
        },
        {
            "issue_id": "v1_env_overlay_06",
            "category": "misplaced_environmental_effects",
            "severity": "medium",
            "timestamps_en": ["00:12 (s01_mid)", "02:28 (s07_mid)", "03:03 (s09_mid)"],
            "evidence": "Static env-asset anchors placed butterfly on top of Gajju's head (s01_mid, s07_mid), water_droplets floating in empty upper sky at riverbank (s07_mid), and sparkles stamped across Gajju's eyes/brow (s09_mid).",
        },
        {
            "issue_id": "v1_acting_07",
            "category": "repetitive_movements_and_weak_acting",
            "severity": "high",
            "timestamps_en": ["00:05-03:35 (Scenes 1-10)"],
            "evidence": "Characters walked briefly for 1.15s and then stayed planted at fixed coordinates using repetitive sinusoidal trunk/paw/head loops instead of anticipatory reaching, seed picking/planting, river dipping, apologetic head-lowering, or celebrating jumps tied to dialogue beats.",
        },
        {
            "issue_id": "v1_instant_growth_08",
            "category": "unrealistic_instant_plant_growth",
            "severity": "medium",
            "timestamps_en": ["02:40-02:58 (Scene 8 -> Scene 9)"],
            "evidence": "Flower bed and golden seed appeared fully grown immediately right after watering without showing multi-day passage of time.",
        },
    ]

    report = {
        "audit_target": "StoryToon Panchatantra Version 1",
        "videos_inspected": {
            "en": {
                "path": "output/panchatantra/the_elephant_who_forgot_his_strength/videos/review/the_elephant_who_forgot_his_strength_en.mp4",
                "duration_seconds": tl_en["actual_duration_seconds"],
                "frames": tl_en["total_frames"],
            },
            "te": {
                "path": "output/panchatantra/the_elephant_who_forgot_his_strength/videos/review/the_elephant_who_forgot_his_strength_te.mp4",
                "duration_seconds": tl_te["actual_duration_seconds"],
                "frames": tl_te["total_frames"],
            },
        },
        "inspected_frames": [
            "output/audit/v1_seq_check/s01_mid.png",
            "output/audit/v1_seq_check/s03_mid.png",
            "output/audit/v1_seq_check/s06_a.png",
            "output/audit/v1_seq_check/s07_mid.png",
            "output/audit/v1_seq_check/s09_mid.png",
            "output/panchatantra/the_elephant_who_forgot_his_strength/videos/review/verified_frames/en/scene_04.png",
            "output/panchatantra/the_elephant_who_forgot_his_strength/videos/review/verified_frames/en/scene_06.png",
        ],
        "findings_count": len(findings),
        "findings": findings,
    }
    (AUDIT_DIR / "storytoon_v1_quality_audit.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        "# StoryToon Version 1 Quality Audit Report",
        "",
        "## Inspected Review Videos (Preserved Intact)",
        f"- **EN:** `{report['videos_inspected']['en']['path']}` ({report['videos_inspected']['en']['duration_seconds']}s, {report['videos_inspected']['en']['frames']} frames)",
        f"- **TE:** `{report['videos_inspected']['te']['path']}` ({report['videos_inspected']['te']['duration_seconds']}s, {report['videos_inspected']['te']['frames']} frames)",
        "",
        f"## Timestamped Findings ({len(findings)} issues identified)",
    ]
    for f in findings:
        md.append(f"- **[{f['severity'].upper()}] {f['category']}** ({', '.join(f['timestamps_en'])}): {f['evidence']}")
    (AUDIT_DIR / "storytoon_v1_quality_audit.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    out = generate_v1_quality_audit()
    print(json.dumps({"findings_count": out["findings_count"]}, indent=2))
