"""Step 10 & Step 11 verification: Raju compatibility + synthetic second-character fixture."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from storytoon.character_landmarks import estimate_workspace_landmarks
from storytoon.character_workspace import compute_file_sha256, create_character_workspace
from storytoon.generic_body_segmentation import extract_body_parts
from storytoon.generic_character_animation import (
    ALL_STANDARD_ANIMATIONS,
    compute_generic_animation_state,
    render_generic_pose_previews,
)
from storytoon.generic_facial_layers import build_facial_layers
from storytoon.generic_rig_builder import GenericRigController, build_generic_svg_rig
from storytoon.joint_builder import build_joint_framework
from storytoon.segmentation_editor import generate_segmentation_editor_html, import_reviewed_segmentation
from storytoon.segmentation_schema import validate_segmentation_metadata

ROOT = Path(__file__).resolve().parent.parent
RAJU_DIR = ROOT / "assets" / "characters" / "custom" / "raju"


def _adapt_raju_to_generic_segmentation(
    target_id: str,
    target_ws: Path,
    source_image_path: Path,
) -> dict[str, Any]:
    """Convert Raju's existing verified refined metadata into GENERIC SEGMENTATION_SCHEMA."""
    parts_meta = json.loads((RAJU_DIR / "refined" / "parts_metadata.json").read_text(encoding="utf-8"))
    facial_meta = json.loads((RAJU_DIR / "refined" / "facial_layers.json").read_text(encoding="utf-8"))
    rig_meta = json.loads((RAJU_DIR / "rig" / "rig.json").read_text(encoding="utf-8"))

    with Image.open(source_image_path) as im:
        width, height = im.size

    # Map StoryToon SVG group IDs -> Raju's anatomical part PNG filenames
    part_mappings = [
        ("neck", "neck", "center", "center", "torso", 1),
        ("left_leg", "right_leg", "anatomical_right", "viewer_left", "torso", 2),
        ("left_shoe", "right_shoe", "anatomical_right", "viewer_left", "left_leg", 3),
        ("right_leg", "left_leg", "anatomical_left", "viewer_right", "torso", 2),
        ("right_shoe", "left_shoe", "anatomical_left", "viewer_right", "right_leg", 3),
        ("left_arm", "right_arm", "anatomical_right", "viewer_left", "torso", 4),
        ("left_hand", "right_hand", "anatomical_right", "viewer_left", "left_arm", 5),
        ("right_arm", "left_arm", "anatomical_left", "viewer_right", "torso", 4),
        ("right_hand", "left_hand", "anatomical_left", "viewer_right", "right_arm", 5),
        ("torso", "torso", "center", "center", f"{target_id}_body", 6),
        ("head", "head", "center", "center", "neck", 7),
        ("hair", "hair", "center", "center", "head", 8),
    ]

    # Materialize full-canvas PNG alpha masks from Raju's tight refined parts (without touching Raju)
    masks_dir = target_ws / "metadata" / "source_masks"
    masks_dir.mkdir(parents=True, exist_ok=True)
    body_parts: dict[str, Any] = {}

    for std_id, raju_part_key, anat_side, view_side, parent, z_ord in part_mappings:
        r_info = parts_meta["parts"][raju_part_key]
        bx0, by0, bx1, by1 = r_info["crop_offset_in_refined"]
        full_mask = Image.new("L", (width, height), 0)
        with Image.open(ROOT / r_info["file"]) as p_img:
            p_alpha = p_img.convert("RGBA").getchannel("A")
            # Resize strictly avoided; sizes match crop_offset exactly
            full_mask.paste(p_alpha, (bx0, by0))
        mask_path = masks_dir / f"{std_id}_mask.png"
        full_mask.save(mask_path, format="PNG")

        body_parts[std_id] = {
            "part_id": std_id,
            "anatomical_side": anat_side,
            "viewer_side": view_side,
            "raster_mask_path": mask_path.relative_to(ROOT).as_posix(),
            "crop_bbox": [bx0, by0, bx1, by1],
            "parent": parent,
            "layer_order": z_ord,
            "reconstructed_regions": list(r_info.get("reconstructed_regions", [])),
            "coordinate_status": "verified",
        }

    r_joints = parts_meta["joints"]
    r_limits = rig_meta["rotation_limits"]

    def _j(jx_key: str, p_part: str | None, c_part: str | None, lim_key: str | None) -> dict[str, Any]:
        pt = r_joints[jx_key]
        out: dict[str, Any] = {
            "x": pt["x"],
            "y": pt["y"],
            "parent_part": p_part,
            "child_part": c_part,
            "supported": True,
            "coordinate_status": "verified",
        }
        if lim_key and lim_key in r_limits:
            out["rotation_limits"] = dict(r_limits[lim_key])
        return out

    joints = {
        "neck": _j("neck", "torso", "head", "head"),
        "left_shoulder": _j("right_shoulder", "torso", "left_arm", "left_arm"),
        "right_shoulder": _j("left_shoulder", "torso", "right_arm", "right_arm"),
        "left_elbow": _j("right_elbow", "left_arm", "left_arm", None),
        "right_elbow": _j("left_elbow", "right_arm", "right_arm", None),
        "left_wrist": _j("right_wrist", "left_arm", "left_hand", "left_hand"),
        "right_wrist": _j("left_wrist", "right_arm", "right_hand", "right_hand"),
        "left_hip": _j("right_hip", "torso", "left_leg", "left_leg"),
        "right_hip": _j("left_hip", "torso", "right_leg", "right_leg"),
        "left_knee": _j("right_knee", "left_leg", "left_leg", None),
        "right_knee": _j("left_knee", "right_leg", "right_leg", None),
        "left_ankle": _j("right_ankle", "left_leg", "left_shoe", "left_shoe"),
        "right_ankle": _j("left_ankle", "right_leg", "right_shoe", "right_shoe"),
        "ground": {"x": parts_meta["midline_x"], "y": height - 2, "parent_part": None, "child_part": None, "supported": True, "coordinate_status": "verified"},
    }

    f_layers = facial_meta["layers"]
    facial_regions = {
        "eyebrows": {"bbox": f_layers["eyebrows"]["offset_in_refined"], "file": f_layers["eyebrows"]["file"], "coordinate_status": "verified", "source_type": "extracted"},
        "left_eye": {"bbox": f_layers["right_eye"]["offset_in_refined"], "file": f_layers["right_eye"]["file"], "coordinate_status": "verified", "source_type": "extracted"},
        "right_eye": {"bbox": f_layers["left_eye"]["offset_in_refined"], "file": f_layers["left_eye"]["file"], "coordinate_status": "verified", "source_type": "extracted"},
        "left_eye_closed": {"bbox": f_layers["right_eye_closed"]["offset_in_refined"], "file": f_layers["right_eye_closed"]["file"], "coordinate_status": "verified", "source_type": "synthetic"},
        "right_eye_closed": {"bbox": f_layers["left_eye_closed"]["offset_in_refined"], "file": f_layers["left_eye_closed"]["file"], "coordinate_status": "verified", "source_type": "synthetic"},
        "mouth": {"bbox": f_layers["mouth_neutral"]["offset_in_refined"], "file": f_layers["mouth_neutral"]["file"], "coordinate_status": "verified", "source_type": "extracted"},
        "mouth_closed": {"bbox": f_layers["mouth_closed"]["offset_in_refined"], "file": f_layers["mouth_closed"]["file"], "coordinate_status": "verified", "source_type": "synthetic"},
        "mouth_open": {"bbox": f_layers["mouth_open"]["offset_in_refined"], "file": f_layers["mouth_open"]["file"], "coordinate_status": "verified", "source_type": "synthetic"},
        "mouth_wide": {"bbox": f_layers["mouth_wide"]["offset_in_refined"], "file": f_layers["mouth_wide"]["file"], "coordinate_status": "verified", "source_type": "synthetic"},
        "mouth_rounded": {"bbox": f_layers["mouth_rounded"]["offset_in_refined"], "file": f_layers["mouth_rounded"]["file"], "coordinate_status": "verified", "source_type": "synthetic"},
        "mouth_narrow": {"bbox": f_layers["mouth_narrow"]["offset_in_refined"], "file": f_layers["mouth_narrow"]["file"], "coordinate_status": "verified", "source_type": "synthetic"},
    }

    return {
        "schema_version": "1.0",
        "character_id": target_id,
        "source_image_path": source_image_path.relative_to(ROOT).as_posix(),
        "source_image_checksum": compute_file_sha256(source_image_path),
        "image_width": width,
        "image_height": height,
        "coordinate_system": {"origin": "top_left", "units": "pixels", "axis_y": "down", "space": "refined_cropped"},
        "anatomical_convention": {"viewer_left": "character_anatomical_right", "viewer_right": "character_anatomical_left"},
        "body_parts": body_parts,
        "joints": joints,
        "parent_child_relationships": {
            f"{target_id}_body": ["neck", "left_leg", "right_leg", "left_arm", "right_arm", "torso", "head"],
            "left_leg": ["left_shoe"],
            "right_leg": ["right_shoe"],
            "left_arm": ["left_hand"],
            "right_arm": ["right_hand"],
            "head": ["hair"],
        },
        "layer_order": [m[0] for m in sorted(part_mappings, key=lambda x: (x[5], x[0]))],
        "facial_feature_regions": facial_regions,
        "rotation_limits": r_limits,
        "review_status": {
            "manually_reviewed": True,
            "reviewed_by": "raju_adapted_baseline",
            "reviewed_at": "2026-12-04T09:50:00Z",
            "review_notes": "Adapted from Raju's verified experimental segmentation and joint coordinates.",
        },
        "metadata_confidence": "verified",
    }


def verify_raju_generic_compatibility() -> dict[str, Any]:
    """Run Step 10: Reproduce Raju through the new generic pipeline in an isolated workspace."""
    custom_root = ROOT / "output" / "generic_rigging_verification"
    cid = "raju_generic_test"
    ws = custom_root / cid
    if ws.exists():
        shutil.rmtree(ws)
    create_character_workspace(cid, custom_root=custom_root)

    src_refined = RAJU_DIR / "refined" / "raju_refined.png"
    local_orig = ws / "original" / "raju_refined.png"
    local_cropped = ws / "processed" / "character_cropped.png"
    shutil.copy2(src_refined, local_orig)
    shutil.copy2(src_refined, local_cropped)

    landmarks = estimate_workspace_landmarks(cid, custom_root=custom_root)
    seg_doc = _adapt_raju_to_generic_segmentation(cid, ws, local_cropped)
    seg_tmp = ws / "metadata" / "segmentation_candidate.json"
    seg_tmp.write_text(json.dumps(seg_doc, indent=2), encoding="utf-8")
    imported_seg = import_reviewed_segmentation(cid, seg_tmp, custom_root=custom_root, require_reviewed=True)
    editor_html = generate_segmentation_editor_html(cid, custom_root=custom_root)

    parts_summary = extract_body_parts(
        cid,
        local_cropped,
        seg_doc,
        custom_root=custom_root,
        require_all_required_parts=True,
        require_reviewed=True,
    )
    joint_doc = build_joint_framework(
        cid,
        seg_doc,
        parts_summary,
        source_image_path=local_cropped,
        custom_root=custom_root,
    )
    # Use Raju's clean reconstructed head cleanly for facial test
    facial_doc = build_facial_layers(
        cid,
        seg_doc,
        source_image_path=local_cropped,
        head_part_path=parts_summary["parts"]["head"]["file"],
        head_crop_offset=parts_summary["parts"]["head"]["crop_offset"],
        generate_synthetic_fallbacks=False,
        custom_root=custom_root,
    )

    rig_json = build_generic_svg_rig(
        cid,
        seg_doc,
        parts_summary,
        joint_doc,
        facial_doc,
        character_name="Raju (Generic Pipeline Verification)",
        canvas_width=560,
        canvas_height=800,
        offset_x=130,
        offset_y=96,
        custom_root=custom_root,
    )
    render_out = render_generic_pose_previews(cid, custom_root=custom_root)

    # Compare generic neutral pose vs Raju's original neutral pose PNG
    with Image.open(RAJU_DIR / "previews" / "raju_neutral_pose.png") as orig_n, Image.open(
        ROOT / render_out["neutral_pose_png"]
    ) as gen_n:
        orig_arr = np.array(orig_n.convert("RGBA"), dtype=np.int16)
        gen_arr = np.array(gen_n.convert("RGBA"), dtype=np.int16)
        orig_solid = orig_arr[:, :, 3] >= 128
        gen_solid = gen_arr[:, :, 3] >= 128
        neutral_iou = round(float((orig_solid & gen_solid).sum()) / max(1, int((orig_solid | gen_solid).sum())), 4)
        mean_rgb_diff = round(
            float(np.abs(orig_arr[:, :, :3][orig_solid & gen_solid] - gen_arr[:, :, :3][orig_solid & gen_solid]).mean()),
            2,
        )

    # Verify GenericRigController runtime application
    controller = GenericRigController(ws)
    for anim in ALL_STANDARD_ANIMATIONS:
        st = compute_generic_animation_state(anim, 0.35, rig_json)
        controller.reset()
        from storytoon.generic_character_animation import apply_state_to_generic_rig

        apply_state_to_generic_rig(controller, st)

    return {
        "character_id": cid,
        "landmarks_confidence": landmarks["confidence"],
        "segmentation_imported": imported_seg,
        "editor_html": editor_html.relative_to(ROOT).as_posix(),
        "extracted_parts_count": len(parts_summary["parts"]),
        "missing_required_parts": parts_summary["missing_required_parts"],
        "elbows_knees_disabled_due_to_single_segment": not any(joint_doc["articulation_capabilities"].values()),
        "facial_capabilities": rig_json["facial_capabilities"],
        "supported_animations": rig_json["supported_animations"],
        "neutral_vs_existing_raju_iou": neutral_iou,
        "neutral_vs_existing_raju_mean_rgb_diff": mean_rgb_diff,
        "renders": render_out,
    }


def _create_synthetic_wide_bot(path: Path) -> Path:
    """Create a 420x520 cartoon character fixture with chunky, non-Raju proportions."""
    img = Image.new("RGBA", (420, 520), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Shoes (wide chunky boots)
    d.rounded_rectangle([120, 445, 185, 495], radius=12, fill=(55, 65, 81, 255))
    d.rounded_rectangle([235, 445, 300, 495], radius=12, fill=(55, 65, 81, 255))
    # Legs (short separated legs)
    d.rectangle([135, 335, 180, 450], fill=(37, 99, 235, 255))
    d.rectangle([240, 335, 285, 450], fill=(37, 99, 235, 255))
    # Arms angled out + Hands
    d.polygon([(125, 195), (150, 195), (105, 315), (75, 315)], fill=(234, 88, 12, 255))
    d.polygon([(270, 195), (295, 195), (345, 315), (315, 315)], fill=(234, 88, 12, 255))
    d.ellipse([66, 308, 108, 350], fill=(242, 196, 160, 255))
    d.ellipse([312, 308, 354, 350], fill=(242, 196, 160, 255))
    # Torso (wide barrel jacket)
    d.rounded_rectangle([128, 182, 292, 345], radius=24, fill=(22, 163, 74, 255))
    # Neck
    d.rectangle([188, 152, 232, 192], fill=(242, 196, 160, 255))
    # Head (large round head)
    d.ellipse([135, 36, 285, 166], fill=(242, 196, 160, 255))
    # Eyes + Eyebrows + Mouth
    d.rectangle([172, 74, 200, 81], fill=(30, 20, 15, 255))
    d.rectangle([220, 74, 248, 81], fill=(30, 20, 15, 255))
    d.ellipse([176, 88, 196, 104], fill=(24, 24, 27, 255))
    d.ellipse([224, 88, 244, 104], fill=(24, 24, 27, 255))
    d.arc([185, 118, 235, 140], start=10, end=170, fill=(130, 38, 38, 255), width=4)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")
    return path


def verify_synthetic_second_character() -> dict[str, Any]:
    """Run Step 11: Validate pipeline on a synthetic non-Raju character fixture."""
    custom_root = ROOT / "output" / "generic_rigging_verification"
    cid = "synthetic_wide_bot"
    ws = custom_root / cid
    if ws.exists():
        shutil.rmtree(ws)
    create_character_workspace(cid, custom_root=custom_root)

    src_img = ws / "original" / "synthetic_wide_bot.png"
    _create_synthetic_wide_bot(src_img)
    proc_img = ws / "processed" / "character_cropped.png"
    shutil.copy2(src_img, proc_img)

    landmarks = estimate_workspace_landmarks(cid, custom_root=custom_root)
    editor_html = generate_segmentation_editor_html(cid, custom_root=custom_root)

    # Known polygon segmentation for 420x520 synthetic fixture
    body_specs = [
        ("neck", "center", "center", "torso", 1, [[185, 152], [235, 152], [235, 192], [185, 192]]),
        ("left_leg", "anatomical_right", "viewer_left", "torso", 2, [[132, 335], [184, 335], [184, 450], [132, 450]]),
        ("left_shoe", "anatomical_right", "viewer_left", "left_leg", 3, [[118, 444], [188, 444], [188, 498], [118, 498]]),
        ("right_leg", "anatomical_left", "viewer_right", "torso", 2, [[236, 335], [288, 335], [288, 450], [236, 450]]),
        ("right_shoe", "anatomical_left", "viewer_right", "right_leg", 3, [[232, 444], [302, 444], [302, 498], [232, 498]]),
        ("left_arm", "anatomical_right", "viewer_left", "torso", 4, [[122, 192], [152, 192], [108, 316], [72, 316]]),
        ("left_hand", "anatomical_right", "viewer_left", "left_arm", 5, [[64, 306], [110, 306], [110, 352], [64, 352]]),
        ("right_arm", "anatomical_left", "viewer_right", "torso", 4, [[268, 192], [298, 192], [348, 316], [312, 316]]),
        ("right_hand", "anatomical_left", "viewer_right", "right_arm", 5, [[310, 306], [356, 306], [356, 352], [310, 352]]),
        ("torso", "center", "center", f"{cid}_body", 6, [[126, 180], [294, 180], [294, 346], [126, 346]]),
        ("head", "center", "center", "neck", 7, [[133, 34], [287, 34], [287, 168], [133, 168]]),
    ]
    body_parts = {
        pid: {
            "part_id": pid,
            "anatomical_side": a_s,
            "viewer_side": v_s,
            "polygon": poly,
            "parent": par,
            "layer_order": z,
            "coordinate_status": "verified",
        }
        for pid, a_s, v_s, par, z, poly in body_specs
    }

    seg_doc = {
        "schema_version": "1.0",
        "character_id": cid,
        "source_image_path": proc_img.relative_to(ROOT).as_posix(),
        "source_image_checksum": compute_file_sha256(proc_img),
        "image_width": 420,
        "image_height": 520,
        "coordinate_system": {"origin": "top_left", "units": "pixels", "axis_y": "down", "space": "synthetic_fixture"},
        "anatomical_convention": {"viewer_left": "character_anatomical_right", "viewer_right": "character_anatomical_left"},
        "body_parts": body_parts,
        "joints": {
            "neck": {"x": 210, "y": 165, "parent_part": "torso", "child_part": "head", "supported": True, "coordinate_status": "verified"},
            "left_shoulder": {"x": 135, "y": 205, "parent_part": "torso", "child_part": "left_arm", "supported": True, "coordinate_status": "verified"},
            "right_shoulder": {"x": 285, "y": 205, "parent_part": "torso", "child_part": "right_arm", "supported": True, "coordinate_status": "verified"},
            "left_elbow": {"x": 110, "y": 258, "parent_part": "left_arm", "child_part": "left_arm", "supported": True, "coordinate_status": "verified"},
            "right_elbow": {"x": 310, "y": 258, "parent_part": "right_arm", "child_part": "right_arm", "supported": True, "coordinate_status": "verified"},
            "left_wrist": {"x": 88, "y": 314, "parent_part": "left_arm", "child_part": "left_hand", "supported": True, "coordinate_status": "verified"},
            "right_wrist": {"x": 332, "y": 314, "parent_part": "right_arm", "child_part": "right_hand", "supported": True, "coordinate_status": "verified"},
            "left_hip": {"x": 158, "y": 340, "parent_part": "torso", "child_part": "left_leg", "supported": True, "coordinate_status": "verified"},
            "right_hip": {"x": 262, "y": 340, "parent_part": "torso", "child_part": "right_leg", "supported": True, "coordinate_status": "verified"},
            "left_knee": {"x": 158, "y": 395, "parent_part": "left_leg", "child_part": "left_leg", "supported": True, "coordinate_status": "verified"},
            "right_knee": {"x": 262, "y": 395, "parent_part": "right_leg", "child_part": "right_leg", "supported": True, "coordinate_status": "verified"},
            "left_ankle": {"x": 158, "y": 448, "parent_part": "left_leg", "child_part": "left_shoe", "supported": True, "coordinate_status": "verified"},
            "right_ankle": {"x": 262, "y": 448, "parent_part": "right_leg", "child_part": "right_shoe", "supported": True, "coordinate_status": "verified"},
            "ground": {"x": 210, "y": 496, "parent_part": None, "child_part": None, "supported": True, "coordinate_status": "verified"},
        },
        "parent_child_relationships": {
            f"{cid}_body": ["neck", "left_leg", "right_leg", "left_arm", "right_arm", "torso", "head"],
            "left_leg": ["left_shoe"],
            "right_leg": ["right_shoe"],
            "left_arm": ["left_hand"],
            "right_arm": ["right_hand"],
        },
        "layer_order": [spec[0] for spec in sorted(body_specs, key=lambda x: (x[4], x[0]))],
        "facial_feature_regions": {
            "eyebrows": {"bbox": [168, 70, 252, 84], "coordinate_status": "verified", "source_type": "extracted"},
            "left_eye": {"bbox": [173, 86, 200, 108], "coordinate_status": "verified", "source_type": "extracted"},
            "right_eye": {"bbox": [220, 86, 247, 108], "coordinate_status": "verified", "source_type": "extracted"},
            "mouth": {"bbox": [182, 118, 238, 144], "coordinate_status": "verified", "source_type": "extracted"},
        },
        "review_status": {
            "manually_reviewed": True,
            "reviewed_by": "synthetic_test_fixture",
            "reviewed_at": "2026-12-04T09:52:00Z",
            "review_notes": "Programmatically generated synthetic 420x520 test fixture with single-segment limbs.",
        },
        "metadata_confidence": "verified",
    }

    seg_tmp = ws / "metadata" / "segmentation_candidate.json"
    seg_tmp.write_text(json.dumps(seg_doc, indent=2), encoding="utf-8")
    import_reviewed_segmentation(cid, seg_tmp, custom_root=custom_root, require_reviewed=True)

    parts_summary = extract_body_parts(
        cid,
        proc_img,
        seg_doc,
        custom_root=custom_root,
        require_all_required_parts=True,
        require_reviewed=True,
    )
    joint_doc = build_joint_framework(
        cid,
        seg_doc,
        parts_summary,
        source_image_path=proc_img,
        custom_root=custom_root,
    )
    facial_doc = build_facial_layers(
        cid,
        seg_doc,
        source_image_path=proc_img,
        head_part_path=parts_summary["parts"]["head"]["file"],
        head_crop_offset=parts_summary["parts"]["head"]["crop_offset"],
        generate_synthetic_fallbacks=True,
        custom_root=custom_root,
    )
    rig_json = build_generic_svg_rig(
        cid,
        seg_doc,
        parts_summary,
        joint_doc,
        facial_doc,
        character_name="Synthetic Wide Bot (Fixture)",
        custom_root=custom_root,
    )
    render_out = render_generic_pose_previews(cid, custom_root=custom_root)

    return {
        "character_id": cid,
        "synthetic_fixture": True,
        "source_dimensions": {"width": 420, "height": 520},
        "generated_canvas_dimensions": rig_json["canvas_dimensions"],
        "landmarks_confidence": landmarks["confidence"],
        "extracted_parts_count": len(parts_summary["parts"]),
        "elbows_knees_disabled": not any(joint_doc["articulation_capabilities"].values()),
        "facial_capabilities": rig_json["facial_capabilities"],
        "supported_animations": rig_json["supported_animations"],
        "editor_html": editor_html.relative_to(ROOT).as_posix(),
        "renders": render_out,
        "real_second_character_pending": True,
    }


if __name__ == "__main__":
    raju_res = verify_raju_generic_compatibility()
    synth_res = verify_synthetic_second_character()
    print(json.dumps({"raju_compatibility": raju_res, "synthetic_second_character": synth_res}, indent=2))

