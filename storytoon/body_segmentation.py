"""Pixel-based body part segmentation assessment and joint estimation for Raju."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from storytoon.character_analyzer import create_checkerboard

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHARACTER_DIR = ROOT / "assets" / "characters" / "custom" / "raju"


def _load_font(size: int = 11) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _bbox_from_mask(mask: np.ndarray) -> list[int] | None:
    ys, xs = np.where(mask)
    if not len(ys):
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]


def _row_center_x(mask_row: np.ndarray) -> int | None:
    if mask_row.ndim != 1:
        raise ValueError(f"Expected 1D row mask, got shape {mask_row.shape}")
    xs = np.where(mask_row)[0]
    if not len(xs):
        return None
    return int(round(float(xs.mean())))


def _save_masked_part(
    source_arr: np.ndarray,
    part_mask: np.ndarray,
    output_path: Path,
) -> dict[str, Any]:
    """Save a tightly cropped transparent PNG using a pixel-level boolean mask."""
    bbox = _bbox_from_mask(part_mask)
    if bbox is None:
        raise ValueError(f"Empty mask for part {output_path.name}")

    x0, y0, x1, y1 = bbox
    part_arr = source_arr[y0:y1, x0:x1].copy()
    local_mask = part_mask[y0:y1, x0:x1]
    part_arr[~local_mask, 3] = 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(part_arr, mode="RGBA").save(output_path, format="PNG")
    return {
        "file": output_path.relative_to(ROOT).as_posix(),
        "crop_bbox_in_cropped_image": bbox,
        "dimensions": {"width": x1 - x0, "height": y1 - y0},
        "pixel_count": int(local_mask.sum()),
    }


def _find_armpit_split(solid: np.ndarray, mid_x: int, y_start: int, y_end: int) -> tuple[int, int, int]:
    """Find the top y where arms separate cleanly from the torso and inner seam X values."""
    for y in range(y_start, y_end):
        xs = np.where(solid[y])[0]
        if len(xs) < 10:
            continue
        diffs = np.where(np.diff(xs) > 4)[0]
        if len(diffs) >= 2:
            # Expect 3 segments: viewer-left arm, torso, viewer-right arm
            segs = []
            start = xs[0]
            for d in diffs:
                segs.append((int(start), int(xs[d]) + 1))
                start = xs[d + 1]
            segs.append((int(start), int(xs[-1]) + 1))
            if len(segs) == 3 and segs[1][0] < mid_x < segs[1][1]:
                vl_arm_end = segs[0][1]
                torso_left = segs[1][0]
                torso_right = segs[1][1]
                vr_arm_start = segs[2][0]
                vl_seam_x = int(round((vl_arm_end + torso_left) / 2))
                vr_seam_x = int(round((torso_right + vr_arm_start) / 2))
                return y, vl_seam_x, vr_seam_x
    raise ValueError("Could not detect armpit separation in silhouette")


def _find_crotch_split(solid: np.ndarray, mid_x: int, y_start: int, y_end: int) -> int:
    """Find the first row where the central pelvis splits into two legs."""
    for y in range(y_start, y_end):
        row = solid[y].copy()
        row[: max(0, mid_x - 65)] = False
        row[min(row.shape[0], mid_x + 65) :] = False
        xs = np.where(row)[0]
        if not len(xs):
            continue
        diffs = np.where(np.diff(xs) > 2)[0]
        if len(diffs) >= 1:
            return y
    raise ValueError("Could not detect leg/crotch separation in silhouette")


def _find_wrist_y(arm_mask: np.ndarray, sleeve_end_y: int, hand_end_y: int) -> int:
    """Locate wrist narrowing along an isolated arm mask below the sleeve."""
    widths: list[tuple[int, int]] = []
    search_start = max(sleeve_end_y + 70, hand_end_y - 65)
    search_end = max(search_start + 5, hand_end_y - 35)
    for y in range(search_start, min(search_end, arm_mask.shape[0])):
        count = int(arm_mask[y].sum())
        if count > 0:
            widths.append((count, y))
    if not widths:
        return max(sleeve_end_y + 1, hand_end_y - 48)
    # Narrowest width before palm widens
    return min(widths, key=lambda item: item[0])[1]


def assess_and_segment_raju(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Inspect Raju's cropped image, map parts/joints, save candidate parts and annotated preview."""
    cropped_path = character_dir / "processed" / "raju_cropped.png"
    if not cropped_path.is_file():
        raise FileNotFoundError(f"Cropped image missing: {cropped_path}")

    with Image.open(cropped_path) as im:
        rgba = im.convert("RGBA")

    arr = np.array(rgba)
    h, w, _ = arr.shape
    r, g, b, a = (
        arr[:, :, 0].astype(int),
        arr[:, :, 1].astype(int),
        arr[:, :, 2].astype(int),
        arr[:, :, 3],
    )

    solid = a >= 180
    # Include subtle anti-aliased edge pixels attached to solid character for clean cut masks
    char_alpha = a >= 60

    ys_all, xs_all = np.where(solid)
    mid_x = int(round(float(xs_all.mean())))

    # Color feature masks on solid pixels
    yy_grid, xx_grid = np.indices((h, w))
    green_shirt = solid & (g > 110) & (g > r + 25) & (g > b + 35)
    blue_jeans = solid & (b > r + 15) & (b > 75) & (r < 110)
    skin = solid & (r > 105) & (g > 65) & (r > g + 15) & (g > b + 15)
    hair_mask = solid & (r < 60) & (g < 60) & (b < 60) & (yy_grid < 120)

    gy, _ = np.where(green_shirt)
    shirt_top_y = int(gy.min())
    shirt_bottom_y = int(gy.max()) + 1

    by, _ = np.where(blue_jeans)
    jeans_top_y = int(by.min())
    jeans_bottom_y = int(by.max()) + 1

    # Neck narrowest point between y=95 and shirt_top_y
    neck_widths = []
    for y in range(95, shirt_top_y + 2):
        cnt = int(solid[y].sum())
        if cnt > 0:
            neck_widths.append((cnt, y))
    neck_narrow_y = min(neck_widths, key=lambda item: item[0])[1]
    chin_y = max(100, neck_narrow_y - 3)

    # Eyes & mouth inside face
    vl_eye_mask = (
        solid
        & (yy_grid >= 60)
        & (yy_grid <= 82)
        & (xx_grid >= mid_x - 36)
        & (xx_grid < mid_x - 4)
        & (((r < 95) & (g < 75)) | ((r > 200) & (g > 195)))
    )
    vr_eye_mask = (
        solid
        & (yy_grid >= 60)
        & (yy_grid <= 82)
        & (xx_grid > mid_x + 4)
        & (xx_grid <= mid_x + 36)
        & (((r < 95) & (g < 75)) | ((r > 200) & (g > 195)))
    )
    mouth_mask = (
        solid
        & (yy_grid >= 94)
        & (yy_grid <= 108)
        & (xx_grid >= mid_x - 20)
        & (xx_grid <= mid_x + 20)
        & (r < 130)
        & (g < 95)
    )

    # Armpit separation & shoulder seam line
    armpit_y, vl_armpit_x, vr_armpit_x = _find_armpit_split(solid, mid_x, shirt_top_y + 20, shirt_bottom_y)
    # Shoulder collar edge where shirt begins widening near neck
    shoulder_top_vl_x = mid_x - 22
    shoulder_top_vr_x = mid_x + 22
    for y in range(shirt_top_y, shirt_top_y + 12):
        row_g = np.where(green_shirt[y])[0]
        if len(row_g):
            shoulder_top_vl_x = int(row_g.min())
            shoulder_top_vr_x = int(row_g.max())

    # Collar / shoulder top edge sits slightly wider than neck base (~mid_x +/- 34)
    vl_shoulder_top_x = max(vl_armpit_x + 6, mid_x - 38)
    vr_shoulder_top_x = min(vr_armpit_x - 6, mid_x + 38)

    # Linear seam equations x(y) from (shoulder_top_x, shirt_top_y) to (armpit_x, armpit_y)
    vl_slope = (vl_armpit_x - vl_shoulder_top_x) / max(1, (armpit_y - shirt_top_y))
    vr_slope = (vr_armpit_x - vr_shoulder_top_x) / max(1, (armpit_y - shirt_top_y))

    vl_seam_x_per_y = vl_shoulder_top_x + vl_slope * (yy_grid - shirt_top_y)
    vr_seam_x_per_y = vr_shoulder_top_x + vr_slope * (yy_grid - shirt_top_y)

    # Crotch / legs / ankle / shoes
    crotch_y = _find_crotch_split(solid, mid_x, jeans_top_y, jeans_top_y + 70)

    # Ankle skin below jeans cuff
    ankle_skin = skin & (yy_grid >= jeans_bottom_y - 10) & (yy_grid <= jeans_bottom_y + 30) & (xx_grid >= 75) & (xx_grid <= 245)
    ay, _ = np.where(ankle_skin)
    ankle_top_y = int(ay.min()) if len(ay) else jeans_bottom_y
    shoe_top_y = jeans_bottom_y + 5  # where white sneaker upper rises over ankle

    # Build pixel masks for separable parts (no naive rectangles!)
    head_mask = char_alpha & (yy_grid <= chin_y) & (xx_grid >= mid_x - 55) & (xx_grid <= mid_x + 55)
    neck_mask = char_alpha & (yy_grid > chin_y) & (yy_grid <= shirt_top_y + 5) & (xx_grid >= mid_x - 30) & (xx_grid <= mid_x + 30)

    # Viewer-left (anatomical right) arm and viewer-right (anatomical left) arm
    vl_arm_seed = (
        char_alpha
        & (yy_grid >= shirt_top_y)
        & (yy_grid <= 390)
        & (
            ((yy_grid <= armpit_y) & (xx_grid < vl_seam_x_per_y))
            | ((yy_grid > armpit_y) & (xx_grid < vl_armpit_x))
        )
    )
    vr_arm_seed = (
        char_alpha
        & (yy_grid >= shirt_top_y)
        & (yy_grid <= 390)
        & (
            ((yy_grid <= armpit_y) & (xx_grid > vr_seam_x_per_y))
            | ((yy_grid > armpit_y) & (xx_grid > vr_armpit_x))
        )
    )

    # Keep only the largest connected component for each arm so stray leg/hip edges are excluded
    def _largest_component(mask: np.ndarray) -> np.ndarray:
        labeled, num_features = ndimage.label(mask)
        if num_features <= 1:
            return mask
        counts = np.bincount(labeled.ravel())
        counts[0] = 0
        best_label = int(counts.argmax())
        return labeled == best_label

    vl_arm_region = _largest_component(vl_arm_seed)
    vr_arm_region = _largest_component(vr_arm_seed)

    # Torso (shirt body between shoulder seams down to shirt bottom, excluding jeans pixels)
    torso_mask = (
        char_alpha
        & (yy_grid >= shirt_top_y)
        & (yy_grid < shirt_bottom_y)
        & (~vl_arm_region)
        & (~vr_arm_region)
        & (~blue_jeans)
    )

    # Hands split at narrowest wrist row
    vl_sleeve_end_y = int(np.where(green_shirt & vl_arm_region)[0].max())
    vr_sleeve_end_y = int(np.where(green_shirt & vr_arm_region)[0].max())
    vl_arm_end_y = int(np.where(vl_arm_region & solid)[0].max()) + 1
    vr_arm_end_y = int(np.where(vr_arm_region & solid)[0].max()) + 1

    vl_wrist_y = _find_wrist_y(vl_arm_region & solid, vl_sleeve_end_y, vl_arm_end_y)
    vr_wrist_y = _find_wrist_y(vr_arm_region & solid, vr_sleeve_end_y, vr_arm_end_y)

    vl_hand_mask = vl_arm_region & (yy_grid >= vl_wrist_y)
    vr_hand_mask = vr_arm_region & (yy_grid >= vr_wrist_y)

    # Legs (from hip/shirt hem overlap down to shoe top) & Shoes
    vl_leg_mask = char_alpha & (yy_grid >= shirt_bottom_y - 4) & (yy_grid < shoe_top_y) & (xx_grid < mid_x) & (~vl_arm_region)
    vr_leg_mask = char_alpha & (yy_grid >= shirt_bottom_y - 4) & (yy_grid < shoe_top_y) & (xx_grid >= mid_x) & (~vr_arm_region)

    vl_shoe_mask = char_alpha & (yy_grid >= shoe_top_y) & (xx_grid < mid_x)
    vr_shoe_mask = char_alpha & (yy_grid >= shoe_top_y) & (xx_grid >= mid_x)

    # Save candidate transparent part PNGs for spatially separable parts
    parts_dir = character_dir / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)

    candidate_part_masks = {
        "head": head_mask,
        "torso": torso_mask,
        "right_arm": vl_arm_region,
        "left_arm": vr_arm_region,
        "right_hand": vl_hand_mask,
        "left_hand": vr_hand_mask,
        "right_leg": vl_leg_mask,
        "left_leg": vr_leg_mask,
        "right_shoe": vl_shoe_mask,
        "left_shoe": vr_shoe_mask,
    }

    saved_parts: dict[str, dict[str, Any]] = {}
    for part_name, mask in candidate_part_masks.items():
        saved_parts[part_name] = _save_masked_part(arr, mask, parts_dir / f"{part_name}.png")

    # Build complete 15-part assessment table with explicit anatomical vs viewer side
    parts_assessment: dict[str, dict[str, Any]] = {
        "head": {
            "anatomical_side": "center",
            "viewer_side": "center",
            "bbox": _bbox_from_mask(head_mask),
            "confidence": "high",
            "status": "candidate_generated_clean_boundary",
            "part_file": saved_parts["head"]["file"],
            "notes": "Cleanly bounded above neck crease; facial sub-features remain baked into head pixels.",
        },
        "hair": {
            "anatomical_side": "center",
            "viewer_side": "center",
            "bbox": _bbox_from_mask(hair_mask),
            "confidence": "medium",
            "status": "manual_or_layer_segmentation_required",
            "part_file": None,
            "notes": "Overlaps forehead/temples on the head layer; not extracted separately to avoid leaving skin holes.",
        },
        "right_eye": {
            "anatomical_side": "anatomical_right",
            "viewer_side": "viewer_left",
            "bbox": _bbox_from_mask(vl_eye_mask),
            "confidence": "medium",
            "status": "manual_or_layer_segmentation_required",
            "part_file": None,
            "notes": "Nested inside head face; requires dedicated eye/eyelid layer + skin inpainting for blink animation.",
        },
        "left_eye": {
            "anatomical_side": "anatomical_left",
            "viewer_side": "viewer_right",
            "bbox": _bbox_from_mask(vr_eye_mask),
            "confidence": "medium",
            "status": "manual_or_layer_segmentation_required",
            "part_file": None,
            "notes": "Nested inside head face; requires dedicated eye/eyelid layer + skin inpainting for blink animation.",
        },
        "mouth": {
            "anatomical_side": "center",
            "viewer_side": "center",
            "bbox": _bbox_from_mask(mouth_mask),
            "confidence": "medium",
            "status": "manual_or_layer_segmentation_required",
            "part_file": None,
            "notes": "Nested inside lower face; requires mouth-shape sprites + skin patch for lip-sync.",
        },
        "neck": {
            "anatomical_side": "center",
            "viewer_side": "center",
            "bbox": _bbox_from_mask(neck_mask),
            "confidence": "medium",
            "status": "manual_or_layer_segmentation_required",
            "part_file": None,
            "notes": "Short bridge between chin shadow and t-shirt collar; overlaps head/torso pivot zone.",
        },
        "torso": {
            "anatomical_side": "center",
            "viewer_side": "center",
            "bbox": _bbox_from_mask(torso_mask),
            "confidence": "medium_high",
            "status": "candidate_generated_needs_seam_review",
            "part_file": saved_parts["torso"]["file"],
            "notes": "Cleanly separated below armpits; diagonal shoulder/armpit cut across green shirt requires manual socket cap.",
        },
        "right_arm": {
            "anatomical_side": "anatomical_right",
            "viewer_side": "viewer_left",
            "bbox": _bbox_from_mask(vl_arm_region),
            "confidence": "high",
            "status": "candidate_generated_needs_seam_review",
            "part_file": saved_parts["right_arm"]["file"],
            "notes": "A-pose separates arm from torso cleanly; top shoulder seam needs rounded pivot cap for rotation.",
        },
        "left_arm": {
            "anatomical_side": "anatomical_left",
            "viewer_side": "viewer_right",
            "bbox": _bbox_from_mask(vr_arm_region),
            "confidence": "high",
            "status": "candidate_generated_needs_seam_review",
            "part_file": saved_parts["left_arm"]["file"],
            "notes": "A-pose separates arm from torso cleanly; top shoulder seam needs rounded pivot cap for rotation.",
        },
        "right_hand": {
            "anatomical_side": "anatomical_right",
            "viewer_side": "viewer_left",
            "bbox": _bbox_from_mask(vl_hand_mask),
            "confidence": "medium_high",
            "status": "candidate_generated_needs_seam_review",
            "part_file": saved_parts["right_hand"]["file"],
            "notes": "Split at measured wrist narrowing; smooth skin boundary across wrist requires minor blend check.",
        },
        "left_hand": {
            "anatomical_side": "anatomical_left",
            "viewer_side": "viewer_right",
            "bbox": _bbox_from_mask(vr_hand_mask),
            "confidence": "medium_high",
            "status": "candidate_generated_needs_seam_review",
            "part_file": saved_parts["left_hand"]["file"],
            "notes": "Split at measured wrist narrowing; smooth skin boundary across wrist requires minor blend check.",
        },
        "right_leg": {
            "anatomical_side": "anatomical_right",
            "viewer_side": "viewer_left",
            "bbox": _bbox_from_mask(vl_leg_mask),
            "confidence": "high",
            "status": "candidate_generated_needs_seam_review",
            "part_file": saved_parts["right_leg"]["file"],
            "notes": "Leg separated cleanly below crotch; top hip edge under shirt hem needs rounded hip pivot cap.",
        },
        "left_leg": {
            "anatomical_side": "anatomical_left",
            "viewer_side": "viewer_right",
            "bbox": _bbox_from_mask(vr_leg_mask),
            "confidence": "high",
            "status": "candidate_generated_needs_seam_review",
            "part_file": saved_parts["left_leg"]["file"],
            "notes": "Leg separated cleanly below crotch; top hip edge under shirt hem needs rounded hip pivot cap.",
        },
        "right_shoe": {
            "anatomical_side": "anatomical_right",
            "viewer_side": "viewer_left",
            "bbox": _bbox_from_mask(vl_shoe_mask),
            "confidence": "medium",
            "status": "candidate_generated_needs_alpha_cleanup",
            "part_file": saved_parts["right_shoe"]["file"],
            "notes": "Separated below ankle; white shoe body has partial alpha bleed-through from rembg that needs solid fill.",
        },
        "left_shoe": {
            "anatomical_side": "anatomical_left",
            "viewer_side": "viewer_right",
            "bbox": _bbox_from_mask(vr_shoe_mask),
            "confidence": "medium",
            "status": "candidate_generated_needs_alpha_cleanup",
            "part_file": saved_parts["left_shoe"]["file"],
            "notes": "Separated below ankle; white shoe body has partial alpha bleed-through from rembg that needs solid fill.",
        },
    }

    # Estimate 13 animation joints directly from measured part silhouettes
    vl_shoulder_y = int(round(shirt_top_y + (armpit_y - shirt_top_y) * 0.42))
    vr_shoulder_y = vl_shoulder_y
    vl_shoulder_x = int(round(vl_shoulder_top_x + vl_slope * (vl_shoulder_y - shirt_top_y) - 6))
    vr_shoulder_x = int(round(vr_shoulder_top_x + vr_slope * (vr_shoulder_y - shirt_top_y) + 6))

    vl_wrist_x = _row_center_x(vl_arm_region[vl_wrist_y] & solid[vl_wrist_y]) or int(vl_arm_region[vl_wrist_y].argmax())
    vr_wrist_x = _row_center_x(vr_arm_region[vr_wrist_y] & solid[vr_wrist_y]) or int(vr_arm_region[vr_wrist_y].argmax())

    vl_elbow_y = int(round((vl_shoulder_y + vl_wrist_y) / 2))
    vr_elbow_y = int(round((vr_shoulder_y + vr_wrist_y) / 2))
    vl_elbow_x = _row_center_x(vl_arm_region[vl_elbow_y] & solid[vl_elbow_y]) or int(round((vl_shoulder_x + vl_wrist_x) / 2))
    vr_elbow_x = _row_center_x(vr_arm_region[vr_elbow_y] & solid[vr_elbow_y]) or int(round((vr_shoulder_x + vr_wrist_x) / 2))

    hip_y = int(round((shirt_bottom_y + crotch_y) / 2))
    hip_row_idx = crotch_y + 4
    vl_hip_x = _row_center_x(vl_leg_mask[hip_row_idx] & solid[hip_row_idx]) or (mid_x - 30)
    vr_hip_x = _row_center_x(vr_leg_mask[hip_row_idx] & solid[hip_row_idx]) or (mid_x + 30)

    ankle_y = int(round((jeans_bottom_y + shoe_top_y) / 2))
    ankle_row_idx = min(ankle_y, shoe_top_y - 1)
    vl_ankle_x = _row_center_x(vl_leg_mask[ankle_row_idx] & solid[ankle_row_idx]) or (mid_x - 53)
    vr_ankle_x = _row_center_x(vr_leg_mask[ankle_row_idx] & solid[ankle_row_idx]) or (mid_x + 53)

    vl_knee_y = int(round((hip_y + ankle_y) / 2))
    vr_knee_y = vl_knee_y
    vl_knee_x = _row_center_x(vl_leg_mask[vl_knee_y] & solid[vl_knee_y]) or int(round((vl_hip_x + vl_ankle_x) / 2))
    vr_knee_x = _row_center_x(vr_leg_mask[vr_knee_y] & solid[vr_knee_y]) or int(round((vr_hip_x + vr_ankle_x) / 2))

    joints: dict[str, dict[str, Any]] = {
        "neck": {"x": mid_x, "y": int(round((chin_y + shirt_top_y) / 2)), "anatomical_side": "center", "viewer_side": "center"},
        "right_shoulder": {"x": vl_shoulder_x, "y": vl_shoulder_y, "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "left_shoulder": {"x": vr_shoulder_x, "y": vr_shoulder_y, "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
        "right_elbow": {"x": vl_elbow_x, "y": vl_elbow_y, "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "left_elbow": {"x": vr_elbow_x, "y": vr_elbow_y, "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
        "right_wrist": {"x": vl_wrist_x, "y": vl_wrist_y, "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "left_wrist": {"x": vr_wrist_x, "y": vr_wrist_y, "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
        "right_hip": {"x": vl_hip_x, "y": hip_y, "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "left_hip": {"x": vr_hip_x, "y": hip_y, "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
        "right_knee": {"x": vl_knee_x, "y": vl_knee_y, "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "left_knee": {"x": vr_knee_x, "y": vr_knee_y, "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
        "right_ankle": {"x": vl_ankle_x, "y": ankle_y, "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "left_ankle": {"x": vr_ankle_x, "y": ankle_y, "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
    }

    annotated_path = character_dir / "previews" / "raju_segmentation_annotated.png"
    _render_annotated_preview(
        cropped_rgba=rgba,
        parts=parts_assessment,
        joints=joints,
        seam_lines={
            "vl_shoulder": [(vl_shoulder_top_x, shirt_top_y), (vl_armpit_x, armpit_y)],
            "vr_shoulder": [(vr_shoulder_top_x, shirt_top_y), (vr_armpit_x, armpit_y)],
        },
        output_path=annotated_path,
    )

    return {
        "character_id": "raju",
        "cropped_dimensions": {"width": w, "height": h},
        "midline_x": mid_x,
        "key_landmarks_y": {
            "chin_y": chin_y,
            "neck_narrow_y": neck_narrow_y,
            "shirt_top_y": shirt_top_y,
            "armpit_y": armpit_y,
            "shirt_bottom_y": shirt_bottom_y,
            "crotch_y": crotch_y,
            "jeans_bottom_y": jeans_bottom_y,
            "ankle_top_y": ankle_top_y,
            "shoe_top_y": shoe_top_y,
            "right_wrist_y": vl_wrist_y,
            "left_wrist_y": vr_wrist_y,
        },
        "body_parts": parts_assessment,
        "generated_part_files": saved_parts,
        "joints": joints,
        "annotated_preview": annotated_path.relative_to(ROOT).as_posix(),
        "manual_followup_required": [
            "hair, right_eye, left_eye, mouth, and neck overlap the head/collar layer and require manual separation + skin inpainting before expression/lip-sync rigging.",
            "Shoulder and hip socket cuts cross uniform green/blue fabric and need rounded pivot caps to avoid visual gaps during limb rotation.",
            "left_shoe and right_shoe show partial alpha semi-transparency from rembg white-on-white removal and need solid alpha fill.",
            "Anatomical left/right vs viewer left/right mapping must be aligned with StoryToon's existing SVG viewer-relative convention before asset_registry integration.",
        ],
    }


def _render_annotated_preview(
    cropped_rgba: Image.Image,
    parts: dict[str, dict[str, Any]],
    joints: dict[str, dict[str, Any]],
    seam_lines: dict[str, list[tuple[int, int]]],
    output_path: Path,
) -> None:
    """Render an uncluttered annotated segmentation and joint overlay preview."""
    w, h = cropped_rgba.size
    left_panel = 280
    right_panel = 280
    top_margin = 72
    bottom_margin = 48

    canvas_w = left_panel + w + right_panel
    canvas_h = top_margin + h + bottom_margin

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (248, 250, 252, 255))
    checker = create_checkerboard(
        w, h, square_size=16, color_a=(244, 246, 249, 255), color_b=(232, 236, 242, 255)
    )
    canvas.alpha_composite(checker, (left_panel, top_margin))
    canvas.alpha_composite(cropped_rgba, (left_panel, top_margin))

    overlay = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_title = _load_font(13)
    font_label = _load_font(10)

    draw.text(
        (18, 10),
        "RAJU BODY PART SEGMENTATION & JOINT ASSESSMENT (1:1 Cropped Space 322x656)",
        fill=(15, 23, 42, 255),
        font=font_title,
    )
    draw.text(
        (18, 30),
        "Viewer Left = Character Anatomical Right (blue boxes)  |  "
        "Viewer Right = Character Anatomical Left (green boxes)  |  Red dots = Proposed Joints",
        fill=(71, 85, 105, 255),
        font=font_label,
    )
    draw.text(
        (18, 46),
        "Dashed/Cyan = Shoulder Seam Cuts  |  Orange = Overlapping Facial/Neck Features (Manual Layer Separation Required)",
        fill=(180, 83, 9, 255),
        font=font_label,
    )

    # Column headers
    draw.text((18, top_margin - 18), "ANATOMICAL RIGHT (Viewer Left)", fill=(30, 64, 175, 255), font=font_label)
    draw.text((left_panel + w + 24, top_margin - 18), "ANATOMICAL LEFT (Viewer Right)", fill=(21, 128, 61, 255), font=font_label)

    # Bounding boxes for key parts
    box_colors = {
        "head": (124, 58, 237, 210),
        "hair": (217, 119, 6, 180),
        "right_eye": (217, 119, 6, 220),
        "left_eye": (217, 119, 6, 220),
        "mouth": (217, 119, 6, 220),
        "neck": (217, 119, 6, 200),
        "torso": (15, 118, 110, 210),
        "right_arm": (37, 99, 235, 210),
        "right_hand": (29, 78, 216, 220),
        "right_leg": (37, 99, 235, 210),
        "right_shoe": (59, 130, 246, 220),
        "left_arm": (22, 163, 74, 210),
        "left_hand": (21, 128, 61, 220),
        "left_leg": (22, 163, 74, 210),
        "left_shoe": (34, 197, 94, 220),
    }

    for part_name, info in parts.items():
        bbox = info.get("bbox")
        if not bbox:
            continue
        x0, y0, x1, y1 = bbox
        color = box_colors.get(part_name, (100, 116, 139, 200))
        draw.rectangle(
            [left_panel + x0, top_margin + y0, left_panel + x1 - 1, top_margin + y1 - 1],
            outline=color,
            width=1,
        )

    # Shoulder seam cuts
    for pts in seam_lines.values():
        p0 = (left_panel + pts[0][0], top_margin + pts[0][1])
        p1 = (left_panel + pts[1][0], top_margin + pts[1][1])
        draw.line([p0, p1], fill=(6, 182, 212, 255), width=2)

    # Joint markers
    for jname, jdata in joints.items():
        jx = left_panel + jdata["x"]
        jy = top_margin + jdata["y"]
        draw.ellipse([jx - 5, jy - 5, jx + 5, jy + 5], fill=(220, 38, 38, 235), outline=(255, 255, 255, 255), width=1)

    # Left callouts (Anatomical Right + center upper)
    left_callouts = [
        ("hair [manual]", parts["hair"]["bbox"], (217, 119, 6, 255), 14),
        ("right_eye [manual]", parts["right_eye"]["bbox"], (217, 119, 6, 255), 54),
        ("mouth [manual]", parts["mouth"]["bbox"], (217, 119, 6, 255), 96),
        ("neck [manual]", parts["neck"]["bbox"], (217, 119, 6, 255), 130),
        (f"J:right_shoulder ({joints['right_shoulder']['x']},{joints['right_shoulder']['y']})", [joints["right_shoulder"]["x"], joints["right_shoulder"]["y"], joints["right_shoulder"]["x"], joints["right_shoulder"]["y"]], (220, 38, 38, 255), 170),
        (f"J:right_elbow ({joints['right_elbow']['x']},{joints['right_elbow']['y']})", [joints["right_elbow"]["x"], joints["right_elbow"]["y"], joints["right_elbow"]["x"], joints["right_elbow"]["y"]], (220, 38, 38, 255), 245),
        ("right_arm [candidate]", parts["right_arm"]["bbox"], (37, 99, 235, 255), 285),
        (f"J:right_wrist ({joints['right_wrist']['x']},{joints['right_wrist']['y']})", [joints["right_wrist"]["x"], joints["right_wrist"]["y"], joints["right_wrist"]["x"], joints["right_wrist"]["y"]], (220, 38, 38, 255), 326),
        ("right_hand [candidate]", parts["right_hand"]["bbox"], (29, 78, 216, 255), 360),
        (f"J:right_hip ({joints['right_hip']['x']},{joints['right_hip']['y']})", [joints["right_hip"]["x"], joints["right_hip"]["y"], joints["right_hip"]["x"], joints["right_hip"]["y"]], (220, 38, 38, 255), 405),
        (f"J:right_knee ({joints['right_knee']['x']},{joints['right_knee']['y']})", [joints["right_knee"]["x"], joints["right_knee"]["y"], joints["right_knee"]["x"], joints["right_knee"]["y"]], (220, 38, 38, 255), 462),
        ("right_leg [candidate]", parts["right_leg"]["bbox"], (37, 99, 235, 255), 515),
        (f"J:right_ankle ({joints['right_ankle']['x']},{joints['right_ankle']['y']})", [joints["right_ankle"]["x"], joints["right_ankle"]["y"], joints["right_ankle"]["x"], joints["right_ankle"]["y"]], (220, 38, 38, 255), 585),
        ("right_shoe [alpha-fix]", parts["right_shoe"]["bbox"], (37, 99, 235, 255), 626),
    ]

    for text, bbox, color, label_y in left_callouts:
        if not bbox:
            continue
        tx = left_panel + bbox[0]
        ty = top_margin + int(round((bbox[1] + bbox[3]) / 2))
        ly = top_margin + label_y
        draw.line([(205, ly + 6), (tx, ty)], fill=color, width=1)
        draw.text((14, ly), text, fill=color, font=font_label)

    # Right callouts (Anatomical Left + head/torso)
    right_callouts = [
        ("head [candidate]", parts["head"]["bbox"], (124, 58, 237, 255), 24),
        ("left_eye [manual]", parts["left_eye"]["bbox"], (217, 119, 6, 255), 66),
        (f"J:neck ({joints['neck']['x']},{joints['neck']['y']})", [joints["neck"]["x"], joints["neck"]["y"], joints["neck"]["x"], joints["neck"]["y"]], (220, 38, 38, 255), 125),
        (f"J:left_shoulder ({joints['left_shoulder']['x']},{joints['left_shoulder']['y']})", [joints["left_shoulder"]["x"], joints["left_shoulder"]["y"], joints["left_shoulder"]["x"], joints["left_shoulder"]["y"]], (220, 38, 38, 255), 170),
        ("torso [candidate]", parts["torso"]["bbox"], (15, 118, 110, 255), 215),
        (f"J:left_elbow ({joints['left_elbow']['x']},{joints['left_elbow']['y']})", [joints["left_elbow"]["x"], joints["left_elbow"]["y"], joints["left_elbow"]["x"], joints["left_elbow"]["y"]], (220, 38, 38, 255), 255),
        ("left_arm [candidate]", parts["left_arm"]["bbox"], (22, 163, 74, 255), 295),
        (f"J:left_wrist ({joints['left_wrist']['x']},{joints['left_wrist']['y']})", [joints["left_wrist"]["x"], joints["left_wrist"]["y"], joints["left_wrist"]["x"], joints["left_wrist"]["y"]], (220, 38, 38, 255), 330),
        ("left_hand [candidate]", parts["left_hand"]["bbox"], (21, 128, 61, 255), 365),
        (f"J:left_hip ({joints['left_hip']['x']},{joints['left_hip']['y']})", [joints["left_hip"]["x"], joints["left_hip"]["y"], joints["left_hip"]["x"], joints["left_hip"]["y"]], (220, 38, 38, 255), 410),
        (f"J:left_knee ({joints['left_knee']['x']},{joints['left_knee']['y']})", [joints["left_knee"]["x"], joints["left_knee"]["y"], joints["left_knee"]["x"], joints["left_knee"]["y"]], (220, 38, 38, 255), 462),
        ("left_leg [candidate]", parts["left_leg"]["bbox"], (22, 163, 74, 255), 515),
        (f"J:left_ankle ({joints['left_ankle']['x']},{joints['left_ankle']['y']})", [joints["left_ankle"]["x"], joints["left_ankle"]["y"], joints["left_ankle"]["x"], joints["left_ankle"]["y"]], (220, 38, 38, 255), 585),
        ("left_shoe [alpha-fix]", parts["left_shoe"]["bbox"], (22, 163, 74, 255), 626),
    ]

    rx_text = left_panel + w + 28
    for text, bbox, color, label_y in right_callouts:
        if not bbox:
            continue
        tx = left_panel + bbox[2]
        ty = top_margin + int(round((bbox[1] + bbox[3]) / 2))
        ly = top_margin + label_y
        draw.line([(tx, ty), (rx_text - 6, ly + 6)], fill=color, width=1)
        draw.text((rx_text, ly), text, fill=color, font=font_label)

    final = Image.alpha_composite(canvas, overlay)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    final.save(output_path, format="PNG")


if __name__ == "__main__":
    result = assess_and_segment_raju()
    print(
        f"[OK] Assessed {len(result['body_parts'])} parts | "
        f"Generated {len(result['generated_part_files'])} candidate part PNGs | "
        f"Mapped {len(result['joints'])} joints"
    )
