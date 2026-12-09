"""Generic data-driven raster-in-SVG puppet rig builder and comparison inspector."""

from __future__ import annotations

import base64
import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from storytoon.character_analyzer import create_checkerboard
from storytoon.character_workspace import (
    DEFAULT_CUSTOM_ROOT,
    resolve_workspace_path,
    validate_character_id,
)
from storytoon.rig_schema import REQUIRED_SVG_GROUPS, validate_rig_metadata
from storytoon.segmentation_schema import REQUIRED_HUMANOID_PARTS

ROOT = Path(__file__).resolve().parent.parent
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


def _safe_rel(path: Path, base: Path = ROOT) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _resolve_input(path_or_rel: str | Path, base_root: Path = ROOT) -> Path:
    p = Path(path_or_rel)
    return p if p.is_absolute() else (base_root / p)


def _encode_png_data_uri(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Embedded PNG asset missing: {path}")
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _make_image_el(
    img_path: Path,
    x: int,
    y: int,
    w: int,
    h: int,
    el_id: str,
    hidden: bool = False,
) -> ET.Element:
    attrs = {
        "id": el_id,
        "x": str(x),
        "y": str(y),
        "width": str(w),
        "height": str(h),
        "href": _encode_png_data_uri(img_path),
        "preserveAspectRatio": "none",
    }
    if hidden:
        attrs["display"] = "none"
    return ET.Element(_tag("image"), attrs)


def _load_font(size: int = 11) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _compute_supported_animations(
    parts: dict[str, Any],
    facial_doc: dict[str, Any],
) -> list[str]:
    anims: list[str] = ["idle"]
    if "head" in parts:
        anims.append("head_movement")
    if facial_doc.get("blinking_enabled"):
        anims.append("blinking")
    if "left_arm" in parts or "right_arm" in parts:
        anims.extend(["waving", "pointing"])
    if "left_arm" in parts and "right_arm" in parts:
        anims.append("talking")
    elif facial_doc.get("lip_sync_enabled"):
        anims.append("talking")
    if all(p in parts for p in ("left_arm", "right_arm", "left_leg", "right_leg")):
        anims.append("walking")
    anims.append("jumping")
    # Preserve unique order
    seen: set[str] = set()
    return [a for a in anims if not (a in seen or seen.add(a))]


def build_generic_svg_rig(
    character_id: str,
    segmentation_metadata: dict[str, Any],
    extracted_parts_summary: dict[str, Any],
    joint_framework: dict[str, Any],
    facial_layers_doc: dict[str, Any] | None = None,
    *,
    character_name: str | None = None,
    rig_validation_status: str = "experimental_rig_ready",
    experimental: bool = True,
    canvas_width: int | None = None,
    canvas_height: int | None = None,
    offset_x: int | None = None,
    offset_y: int | None = None,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Assemble `rig/base.svg`, `rig/rig.json`, `rig/rig_manifest.json` from character data."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    ws = resolve_workspace_path(clean_id, custom_root=custom_root)
    rig_dir = ws / "rig"
    previews_dir = ws / "previews"
    rig_dir.mkdir(parents=True, exist_ok=True)
    previews_dir.mkdir(parents=True, exist_ok=True)

    facial_doc = facial_layers_doc or {
        "facial_animation_enabled": False,
        "blinking_enabled": False,
        "lip_sync_enabled": False,
        "supported_mouth_shapes": [],
        "layers": {},
        "head_base_clean": None,
        "head_skin_reconstructed": False,
    }

    parts = extracted_parts_summary["parts"]
    src_dims = extracted_parts_summary["source_image_dimensions"]
    char_w = int(src_dims["width"])
    char_h = int(src_dims["height"])

    # Compute dynamic viewBox preserving aspect ratio and leaving room for arm waves / jumps
    pad_x = max(80, int(round(char_w * 0.42)))
    pad_top = max(64, int(round(char_h * 0.14)))
    pad_bottom = max(48, int(round(char_h * 0.08)))

    vb_w = canvas_width if canvas_width is not None else (char_w + pad_x * 2)
    vb_h = canvas_height if canvas_height is not None else (char_h + pad_top + pad_bottom)
    ox = offset_x if offset_x is not None else ((vb_w - char_w) // 2)
    oy = offset_y if offset_y is not None else pad_top

    joints = joint_framework.get("joints", {})
    anchor_x = ox + int(round(joints["ground"]["x"])) if "ground" in joints else (ox + char_w // 2)
    ground_y = oy + int(round(joints["ground"]["y"])) if "ground" in joints else (oy + char_h - 2)
    body_wrapper_id = f"{clean_id}_body"

    def _to_svg_pt(pt: dict[str, Any]) -> dict[str, float]:
        return {"x": round(ox + float(pt["x"]), 2), "y": round(oy + float(pt["y"]), 2)}

    # Build hierarchical SVG root
    svg = ET.Element(
        _tag("svg"),
        {
            "width": str(vb_w),
            "height": str(vb_h),
            "viewBox": f"0 0 {vb_w} {vb_h}",
        },
    )
    svg.append(
        ET.Element(
            _tag("ellipse"),
            {
                "id": "ground_shadow",
                "cx": str(anchor_x),
                "cy": str(ground_y),
                "rx": str(max(40, int(round(char_w * 0.30)))),
                "ry": str(max(6, int(round(char_h * 0.017)))),
                "fill": "#000000",
                "opacity": "0.10",
            },
        )
    )

    body_wrapper = ET.Element(_tag("g"), {"id": body_wrapper_id})

    def _append_part_image(group_el: ET.Element, part_key: str, img_el_id: str, file_override: str | None = None) -> dict[str, int]:
        pinfo = parts[part_key]
        x0, y0, x1, y1 = pinfo["crop_bbox"]
        svg_x, svg_y = ox + x0, oy + y0
        pw, ph = x1 - x0, y1 - y0
        img_file = _resolve_input(file_override or pinfo["file"], base_root)
        group_el.append(_make_image_el(img_file, svg_x, svg_y, pw, ph, img_el_id))
        return {"x": svg_x, "y": svg_y, "width": pw, "height": ph}

    # Layer ordering: neck -> legs(+shoes) -> arms(+hands) -> torso -> head(+hair+facial)
    svg_bounds_map: dict[str, dict[str, int]] = {}
    body_parts_rig: dict[str, Any] = {}

    # 1. Neck
    if "neck" in parts:
        neck_g = ET.Element(_tag("g"), {"id": "neck"})
        svg_bounds_map["neck"] = _append_part_image(neck_g, "neck", "neck_img")
        body_wrapper.append(neck_g)

    # 2. Legs + Shoes (viewer-relative SVG IDs)
    for side in ("left", "right"):
        leg_id = f"{side}_leg"
        shoe_id = f"{side}_shoe"
        if leg_id in parts:
            leg_g = ET.Element(_tag("g"), {"id": leg_id})
            svg_bounds_map[leg_id] = _append_part_image(leg_g, leg_id, f"{leg_id}_img")
            if shoe_id in parts:
                shoe_g = ET.Element(_tag("g"), {"id": shoe_id})
                svg_bounds_map[shoe_id] = _append_part_image(shoe_g, shoe_id, f"{shoe_id}_img")
                leg_g.append(shoe_g)
            body_wrapper.append(leg_g)

    # 3. Arms + Hands
    for side in ("left", "right"):
        arm_id = f"{side}_arm"
        hand_id = f"{side}_hand"
        if arm_id in parts:
            arm_g = ET.Element(_tag("g"), {"id": arm_id})
            svg_bounds_map[arm_id] = _append_part_image(arm_g, arm_id, f"{arm_id}_img")
            if hand_id in parts:
                hand_g = ET.Element(_tag("g"), {"id": hand_id})
                svg_bounds_map[hand_id] = _append_part_image(hand_g, hand_id, f"{hand_id}_img")
                arm_g.append(hand_g)
            body_wrapper.append(arm_g)

    # 4. Torso
    if "torso" in parts:
        torso_g = ET.Element(_tag("g"), {"id": "torso"})
        svg_bounds_map["torso"] = _append_part_image(torso_g, "torso", "torso_img")
        body_wrapper.append(torso_g)

    # 5. Head (+ optional ponytail behind head_img) + Hair + Facial Layers
    head_g = ET.Element(_tag("g"), {"id": "head"})
    if "ponytail" in parts:
        pt_g = ET.Element(_tag("g"), {"id": "ponytail"})
        svg_bounds_map["ponytail"] = _append_part_image(pt_g, "ponytail", "ponytail_img")
        head_g.append(pt_g)
    if "head" in parts:
        head_file_override = (
            facial_doc.get("head_base_clean")
            if facial_doc.get("head_skin_reconstructed") and facial_doc.get("head_base_clean")
            else None
        )
        svg_bounds_map["head"] = _append_part_image(head_g, "head", "head_img", file_override=head_file_override)

    if "hair" in parts:
        hair_g = ET.Element(_tag("g"), {"id": "hair"})
        svg_bounds_map["hair"] = _append_part_image(hair_g, "hair", "hair_img")
        head_g.append(hair_g)

    f_layers = facial_doc.get("layers", {})
    if "eyebrows" in f_layers:
        eb_info = f_layers["eyebrows"]
        eb_box = eb_info["bbox"]
        eb_g = ET.Element(_tag("g"), {"id": "eyebrows"})
        eb_dims = {"x": ox + eb_box[0], "y": oy + eb_box[1], "width": eb_box[2] - eb_box[0], "height": eb_box[3] - eb_box[1]}
        eb_g.append(_make_image_el(_resolve_input(eb_info["file"], base_root), eb_dims["x"], eb_dims["y"], eb_dims["width"], eb_dims["height"], "eyebrows_img"))
        svg_bounds_map["eyebrows"] = eb_dims
        head_g.append(eb_g)

    # Required <g id="eyes">
    eyes_g = ET.Element(_tag("g"), {"id": "eyes"})
    eye_boxes: list[list[int]] = []
    eye_files: list[str] = []
    for eye_id in ("left_eye", "right_eye"):
        if eye_id in f_layers:
            e_info = f_layers[eye_id]
            e_box = e_info["bbox"]
            eye_boxes.append(e_box)
            eye_files.append(e_info["file"])
            eye_g = ET.Element(_tag("g"), {"id": eye_id})
            eye_g.append(
                _make_image_el(
                    _resolve_input(e_info["file"], base_root),
                    ox + e_box[0],
                    oy + e_box[1],
                    e_box[2] - e_box[0],
                    e_box[3] - e_box[1],
                    f"{eye_id}_open_img",
                )
            )
            closed_key = f"{eye_id}_closed"
            if closed_key in f_layers:
                c_info = f_layers[closed_key]
                c_box = c_info["bbox"]
                eye_g.append(
                    _make_image_el(
                        _resolve_input(c_info["file"], base_root),
                        ox + c_box[0],
                        oy + c_box[1],
                        c_box[2] - c_box[0],
                        c_box[3] - c_box[1],
                        f"{eye_id}_closed_img",
                        hidden=True,
                    )
                )
            eyes_g.append(eye_g)
    head_g.append(eyes_g)

    # Required <g id="mouth">
    mouth_g = ET.Element(_tag("g"), {"id": "mouth"})
    mouth_visemes = facial_doc.get("supported_mouth_shapes") or []
    for viseme in mouth_visemes:
        v_key = f"mouth_{viseme}"
        if v_key in f_layers:
            v_info = f_layers[v_key]
            v_box = v_info["bbox"]
            mouth_g.append(
                _make_image_el(
                    _resolve_input(v_info["file"], base_root),
                    ox + v_box[0],
                    oy + v_box[1],
                    v_box[2] - v_box[0],
                    v_box[3] - v_box[1],
                    f"{v_key}_img",
                    hidden=(viseme != mouth_visemes[0]),
                )
            )
    head_g.append(mouth_g)
    body_wrapper.append(head_g)
    svg.append(body_wrapper)

    # Write SVG and verify XML parse + unique IDs
    base_svg_path = rig_dir / "base.svg"
    ET.ElementTree(svg).write(base_svg_path, encoding="utf-8", xml_declaration=True)
    parsed = ET.parse(base_svg_path).getroot()
    seen_ids: set[str] = set()
    for el in parsed.iter():
        eid = el.get("id")
        if eid:
            if eid in seen_ids:
                raise ValueError(f"Duplicate SVG element id generated: {eid!r}")
            seen_ids.add(eid)

    # Convert pivots into SVG coordinate frame
    svg_pivots: dict[str, dict[str, float]] = {}
    pivot_map = {
        "neck": "neck",
        "head": "neck",
        "left_arm": "left_shoulder",
        "right_arm": "right_shoulder",
        "left_elbow": "left_elbow",
        "right_elbow": "right_elbow",
        "left_hand": "left_wrist",
        "right_hand": "right_wrist",
        "left_leg": "left_hip",
        "right_leg": "right_hip",
        "left_knee": "left_knee",
        "right_knee": "right_knee",
        "left_shoe": "left_ankle",
        "right_shoe": "right_ankle",
    }
    for rig_key, j_key in pivot_map.items():
        if j_key in joints:
            svg_pivots[rig_key] = _to_svg_pt(joints[j_key])
    if eye_boxes:
        ex0 = min(b[0] for b in eye_boxes)
        ey0 = min(b[1] for b in eye_boxes)
        ex1 = max(b[2] for b in eye_boxes)
        ey1 = max(b[3] for b in eye_boxes)
        svg_pivots["eyes"] = {"x": ox + round((ex0 + ex1) / 2.0, 2), "y": oy + round((ey0 + ey1) / 2.0, 2)}
    svg_pivots["ground"] = {"x": float(anchor_x), "y": float(ground_y)}

    group_limits = joint_framework.get("group_rotation_limits", {})
    anat_map: dict[str, Any] = {}
    layer_order_list: list[str] = []

    for p_id, p_info in sorted(parts.items(), key=lambda kv: (int(kv[1].get("layer_order", 0)), kv[0])):
        anat_map[p_id] = {
            "part": p_id,
            "anatomical_side": p_info["anatomical_side"],
            "viewer_side": p_info["viewer_side"],
        }
        layer_order_list.append(p_id)
        body_parts_rig[p_id] = {
            "group_id": p_id,
            "source_file": p_info["file"],
            "anatomical_part": p_id,
            "anatomical_side": p_info["anatomical_side"],
            "viewer_side": p_info["viewer_side"],
            "parent": body_wrapper_id if p_info.get("parent") in ("torso", "character_body", None) and p_id != "head" else p_info.get("parent"),
            "z_order": int(p_info.get("layer_order", 1)),
            "svg_bounds": svg_bounds_map.get(p_id),
            "crop_offset": p_info["crop_bbox"],
            "pivot": svg_pivots.get(p_id),
            "rotation_limits": group_limits.get(p_id),
        }

    # Ensure required 'eyes' and 'mouth' exist in body_parts_rig for RIG_METADATA_SCHEMA
    if "eyes" not in body_parts_rig:
        eyes_src = eye_files if eye_files else [parts["head"]["file"]]
        anat_map["eyes"] = {"part": ["left_eye", "right_eye"], "anatomical_side": "both", "viewer_side": "both"}
        body_parts_rig["eyes"] = {
            "group_id": "eyes",
            "source_file": eyes_src,
            "anatomical_part": ["left_eye", "right_eye"],
            "anatomical_side": "both",
            "viewer_side": "both",
            "parent": "head",
            "z_order": 9,
            "pivot": svg_pivots.get("eyes"),
            "rotation_limits": None,
        }
        layer_order_list.append("eyes")

    if "mouth" not in body_parts_rig:
        mouth_src = f_layers["mouth_neutral"]["file"] if "mouth_neutral" in f_layers else parts["head"]["file"]
        anat_map["mouth"] = {"part": "mouth", "anatomical_side": "center", "viewer_side": "center"}
        body_parts_rig["mouth"] = {
            "group_id": "mouth",
            "source_file": mouth_src,
            "anatomical_part": "mouth",
            "anatomical_side": "center",
            "viewer_side": "center",
            "parent": "head",
            "z_order": 9,
            "pivot": None,
            "rotation_limits": None,
        }
        layer_order_list.append("mouth")

    supported_animations = _compute_supported_animations(parts, facial_doc)
    parent_tree = dict(segmentation_metadata.get("parent_child_relationships", {}))

    orig_dims = {
        "width": int(segmentation_metadata["image_width"]),
        "height": int(segmentation_metadata["image_height"]),
    }

    rig_json: dict[str, Any] = {
        "schema_version": "1.0",
        "character_id": clean_id,
        "character_name": character_name or clean_id.replace("_", " ").title(),
        "rig_type": "raster_puppet_in_svg",
        "experimental": experimental,
        "production_registered": False,
        "body_wrapper_id": body_wrapper_id,
        "base_svg": _safe_rel(base_svg_path, base_root),
        "source": _safe_rel(base_svg_path, base_root),
        "view_box": f"0 0 {vb_w} {vb_h}",
        "source_image_dimensions": orig_dims,
        "cropped_character_dimensions": {"width": char_w, "height": char_h},
        "canvas_dimensions": {
            "width": vb_w,
            "height": vb_h,
            "view_box": f"0 0 {vb_w} {vb_h}",
            "character_offset_in_viewbox": {"x": ox, "y": oy},
        },
        "ground_alignment": {"anchor_x": anchor_x, "ground_y": ground_y},
        "required_groups": list(REQUIRED_SVG_GROUPS),
        "body_parts": body_parts_rig,
        "pivots": svg_pivots,
        "layer_order": layer_order_list,
        "parent_child_relationships": parent_tree,
        "rotation_limits": group_limits,
        "anatomical_to_viewer_mapping": anat_map,
        "facial_expression_assets": f_layers,
        "facial_capabilities": {
            "facial_animation_enabled": bool(facial_doc.get("facial_animation_enabled", False)),
            "blinking_enabled": bool(facial_doc.get("blinking_enabled", False)),
            "lip_sync_enabled": bool(facial_doc.get("lip_sync_enabled", False)),
        },
        "articulation_capabilities": joint_framework.get("articulation_capabilities", {}),
        "supported_animations": supported_animations,
        "supported_mouth_shapes": list(facial_doc.get("supported_mouth_shapes", [])),
        "rig_validation_status": rig_validation_status,
        "segmentation_data": {
            "method": "generic_reviewed_segmentation",
            "part_count": len(parts),
            "manually_reviewed": bool(segmentation_metadata["review_status"].get("manually_reviewed")),
            "reconstructed_regions": {
                **extracted_parts_summary.get("reconstructed_regions", {}),
                **({"facial": facial_doc.get("reconstructed_regions", [])} if facial_doc.get("reconstructed_regions") else {}),
            },
        },
    }

    validate_rig_metadata(rig_json, check_asset_files=True, base_root=base_root, raise_on_error=True)

    rig_json_path = rig_dir / "rig.json"
    rig_json_path.write_text(json.dumps(rig_json, indent=2), encoding="utf-8")

    # Neutral assembly comparison against transparent character
    comparison = compare_neutral_pose_assembly(
        extracted_parts_summary=extracted_parts_summary,
        facial_layers_doc=facial_doc,
        output_preview_path=previews_dir / "neutral_pose_comparison.png",
        base_root=base_root,
    )

    rig_manifest = {
        "character_id": clean_id,
        "rig_version": "1.0-generic",
        "status": rig_validation_status,
        "production_registered": False,
        "files": {
            "base_svg": _safe_rel(base_svg_path, base_root),
            "rig_json": _safe_rel(rig_json_path, base_root),
            "comparison_preview": comparison["preview_path"],
        },
        "required_groups_present": [g for g in REQUIRED_SVG_GROUPS if g in seen_ids],
        "missing_required_humanoid_parts": extracted_parts_summary.get("missing_required_parts", []),
        "supported_animations": supported_animations,
        "facial_capabilities": rig_json["facial_capabilities"],
        "articulation_capabilities": rig_json["articulation_capabilities"],
        "assembly_comparison": comparison,
    }
    rig_manifest_path = rig_dir / "rig_manifest.json"
    rig_manifest_path.write_text(json.dumps(rig_manifest, indent=2), encoding="utf-8")

    return rig_json


def compare_neutral_pose_assembly(
    *,
    extracted_parts_summary: dict[str, Any],
    facial_layers_doc: dict[str, Any],
    output_preview_path: Path,
    base_root: Path = ROOT,
) -> dict[str, Any]:
    """Composite extracted parts in layer order and measure coverage/defects vs original."""
    src_path = _resolve_input(extracted_parts_summary["source_image_path"], base_root)
    with Image.open(src_path) as sim:
        orig_rgba = sim.convert("RGBA")
    w, h = orig_rgba.size

    assembled = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    parts = extracted_parts_summary["parts"]
    ordered = sorted(parts.values(), key=lambda p: (int(p.get("layer_order", 0)), p["part_id"]))

    for pinfo in ordered:
        img_file = pinfo["file"]
        if pinfo["part_id"] == "head" and facial_layers_doc.get("head_skin_reconstructed") and facial_layers_doc.get("head_base_clean"):
            img_file = facial_layers_doc["head_base_clean"]
        with Image.open(_resolve_input(img_file, base_root)) as pim:
            part_rgba = pim.convert("RGBA")
        x0, y0 = int(pinfo["crop_offset"]["x"]), int(pinfo["crop_offset"]["y"])
        assembled.alpha_composite(part_rgba, (x0, y0))

    # Composite visible neutral facial features back on top
    for fkey in ("eyebrows", "left_eye", "right_eye", "mouth_neutral"):
        finfo = (facial_layers_doc.get("layers") or {}).get(fkey)
        if finfo and finfo.get("bbox"):
            fpath = _resolve_input(finfo["file"], base_root)
            if fpath.is_file():
                with Image.open(fpath) as fim:
                    assembled.alpha_composite(fim.convert("RGBA"), (int(finfo["bbox"][0]), int(finfo["bbox"][1])))

    orig_arr = np.array(orig_rgba, dtype=np.int16)
    asm_arr = np.array(assembled, dtype=np.int16)
    orig_solid = orig_arr[:, :, 3] >= 128
    asm_solid = asm_arr[:, :, 3] >= 128

    intersection = int((orig_solid & asm_solid).sum())
    union = int((orig_solid | asm_solid).sum())
    iou = round(intersection / max(1, union), 4)
    missing_pixels = int((orig_solid & ~asm_solid).sum())
    extra_overlap_pixels = int((~orig_solid & asm_solid).sum())

    overlap_mask = orig_solid & asm_solid
    mean_rgb_diff = 0.0
    if overlap_mask.any():
        mean_rgb_diff = round(float(np.abs(orig_arr[:, :, :3][overlap_mask] - asm_arr[:, :, :3][overlap_mask]).mean()), 2)

    # Render side-by-side comparison PNG
    pad, gap, hdr = 16, 16, 46
    comp_w = max(540, pad * 2 + w * 2 + gap)
    comp_h = hdr + h + 28
    canvas = Image.new("RGBA", (comp_w, comp_h), (248, 250, 252, 255))
    draw = ImageDraw.Draw(canvas)
    font_t = _load_font(12)
    font_s = _load_font(10)

    canvas.alpha_composite(create_checkerboard(w, h, square_size=14), (pad, hdr))
    canvas.alpha_composite(orig_rgba, (pad, hdr))
    rx = pad + w + gap
    canvas.alpha_composite(create_checkerboard(w, h, square_size=14), (rx, hdr))
    canvas.alpha_composite(assembled, (rx, hdr))

    cid = extracted_parts_summary["character_id"].upper()
    draw.text((pad, 10), f"{cid} NEUTRAL ASSEMBLY COMPARISON", fill=(15, 23, 42, 255), font=font_t)
    draw.text(
        (pad, 26),
        f"IoU: {iou:.4f} | Missing px: {missing_pixels} | Extra px: {extra_overlap_pixels} | Mean RGB diff: {mean_rgb_diff}",
        fill=(51, 65, 85, 255),
        font=font_s,
    )
    draw.text((pad, hdr + h + 6), "Original Transparent Source", fill=(30, 41, 59, 255), font=font_s)
    draw.text((rx, hdr + h + 6), "Assembled Body Parts + Facial Layers", fill=(30, 41, 59, 255), font=font_s)

    output_preview_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_preview_path, format="PNG")

    defects: list[str] = []
    if missing_pixels > max(50, int(orig_solid.sum() * 0.015)):
        defects.append(f"Missing {missing_pixels} solid pixels in assembled pose relative to original silhouette.")
    if extra_overlap_pixels > max(50, int(orig_solid.sum() * 0.02)):
        defects.append(f"Assembled pose introduces {extra_overlap_pixels} extra pixels (reconstructed caps or polygon bleed).")

    return {
        "preview_path": _safe_rel(output_preview_path, base_root),
        "iou": iou,
        "missing_solid_pixels": missing_pixels,
        "extra_solid_pixels": extra_overlap_pixels,
        "mean_rgb_diff": mean_rgb_diff,
        "reported_defects": defects,
    }


class GenericRigController:
    """Data-driven runtime SVG puppet controller compatible with any rigged custom character."""

    def __init__(self, rig_dir_or_character_dir: Path, base_root: Path = ROOT) -> None:
        base_dir = Path(rig_dir_or_character_dir)
        rig_json_path = base_dir / "rig.json" if (base_dir / "rig.json").is_file() else (base_dir / "rig" / "rig.json")
        if not rig_json_path.is_file():
            raise FileNotFoundError(f"rig.json not found in {base_dir}")

        self.base_root = base_root
        self.metadata = json.loads(rig_json_path.read_text(encoding="utf-8"))
        src_rel = self.metadata.get("base_svg") or self.metadata["source"]
        self.source_svg = _resolve_input(src_rel, self.base_root)
        self.original_root = ET.parse(self.source_svg).getroot()
        self.body_wrapper_id = self.metadata.get("body_wrapper_id") or f"{self.metadata['character_id']}_body"
        self.reset()

    def reset(self) -> None:
        self.root = copy.deepcopy(self.original_root)
        self.groups = {el.get("id"): el for el in self.root.iter() if el.get("id")}

    def has_part(self, name: str) -> bool:
        return name in self.groups

    def get_part(self, name: str) -> ET.Element:
        if name not in self.groups:
            raise ValueError(f"Unknown SVG group/element: {name}")
        return self.groups[name]

    def transform_part(
        self,
        name: str,
        rotation: float = 0.0,
        pivot_x: float | None = None,
        pivot_y: float | None = None,
        translate_x: float = 0.0,
        translate_y: float = 0.0,
        scale_x: float = 1.0,
        scale_y: float = 1.0,
    ) -> None:
        if name not in self.groups:
            return
        element = self.groups[name]
        if pivot_x is None or pivot_y is None:
            default_pivot = self.metadata.get("pivots", {}).get(name) or self.metadata.get("pivots", {}).get("ground", {"x": 0, "y": 0})
            pivot_x = default_pivot["x"] if pivot_x is None else pivot_x
            pivot_y = default_pivot["y"] if pivot_y is None else pivot_y

        transform = (
            f"translate({translate_x} {translate_y}) "
            f"rotate({rotation} {pivot_x} {pivot_y}) "
            f"translate({pivot_x} {pivot_y}) "
            f"scale({scale_x} {scale_y}) "
            f"translate({-pivot_x} {-pivot_y})"
        )
        element.set("transform", transform)

    def set_eye_openness(self, openness: float) -> None:
        if not self.metadata.get("facial_capabilities", {}).get("blinking_enabled", False):
            return
        clamped = max(0.04, min(1.0, float(openness)))
        is_closed = clamped <= 0.15
        pivot_y = self.metadata["pivots"]["eyes"]["y"]
        for eye_id in ("left_eye", "right_eye"):
            open_id = f"{eye_id}_open_img"
            closed_id = f"{eye_id}_closed_img"
            if open_id not in self.groups or closed_id not in self.groups:
                continue
            open_el = self.groups[open_id]
            closed_el = self.groups[closed_id]
            if is_closed:
                open_el.set("display", "none")
                closed_el.attrib.pop("display", None)
                self.groups[eye_id].attrib.pop("transform", None)
            else:
                closed_el.set("display", "none")
                open_el.attrib.pop("display", None)
                self.groups[eye_id].set(
                    "transform",
                    f"translate(0 {pivot_y}) scale(1 {clamped:.4f}) translate(0 {-pivot_y})",
                )

    def set_mouth_viseme(self, viseme: str) -> None:
        supported = self.metadata.get("supported_mouth_shapes") or []
        if not supported:
            return
        target = viseme if viseme in supported else supported[0]
        for v in supported:
            el_id = f"mouth_{v}_img"
            if el_id in self.groups:
                if v == target:
                    self.groups[el_id].attrib.pop("display", None)
                else:
                    self.groups[el_id].set("display", "none")

    def save(self, destination: Path) -> Path:
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        ET.ElementTree(self.root).write(destination, encoding="utf-8", xml_declaration=True)
        ET.parse(destination)
        return destination

