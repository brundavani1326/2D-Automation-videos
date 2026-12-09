"""Step 3: Refined pixel/polygon-masked body parts with joint caps for Raju."""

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


def _load_font(size: int = 12) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _largest_component(mask: np.ndarray) -> np.ndarray:
    labeled, n = ndimage.label(mask)
    if n <= 1:
        return mask
    counts = np.bincount(labeled.ravel())
    counts[0] = 0
    return labeled == int(counts.argmax())


def _row_center_x(row_mask: np.ndarray) -> int | None:
    if row_mask.ndim != 1:
        raise ValueError(f"Expected 1D row mask, got {row_mask.shape}")
    xs = np.where(row_mask)[0]
    if not len(xs):
        return None
    return int(round(float(xs.mean())))


def _find_armpit_split(solid: np.ndarray, mid_x: int, y_start: int, y_end: int) -> tuple[int, int, int]:
    for y in range(y_start, y_end):
        xs = np.where(solid[y])[0]
        if len(xs) < 10:
            continue
        diffs = np.where(np.diff(xs) > 4)[0]
        if len(diffs) >= 2:
            segs = []
            start = xs[0]
            for d in diffs:
                segs.append((int(start), int(xs[d]) + 1))
                start = xs[d + 1]
            segs.append((int(start), int(xs[-1]) + 1))
            if len(segs) == 3 and segs[1][0] < mid_x < segs[1][1]:
                vl_seam_x = int(round((segs[0][1] + segs[1][0]) / 2))
                vr_seam_x = int(round((segs[1][1] + segs[2][0]) / 2))
                return y, vl_seam_x, vr_seam_x
    raise ValueError("Could not locate armpit split on refined image")


def _find_crotch_split(solid: np.ndarray, mid_x: int, y_start: int, y_end: int) -> int:
    for y in range(y_start, y_end):
        row = solid[y].copy()
        row[: max(0, mid_x - 65)] = False
        row[min(row.shape[0], mid_x + 65) :] = False
        xs = np.where(row)[0]
        if len(xs) and len(np.where(np.diff(xs) > 2)[0]) >= 1:
            return y
    raise ValueError("Could not locate leg split on refined image")


def _find_wrist_y(arm_mask: np.ndarray, sleeve_end_y: int, hand_end_y: int) -> int:
    widths = []
    start_y = max(sleeve_end_y + 70, hand_end_y - 65)
    end_y = max(start_y + 5, hand_end_y - 35)
    for y in range(start_y, min(end_y, arm_mask.shape[0])):
        cnt = int(arm_mask[y].sum())
        if cnt > 0:
            widths.append((cnt, y))
    if not widths:
        return max(sleeve_end_y + 1, hand_end_y - 48)
    return min(widths, key=lambda item: item[0])[1]


def _paint_circle_cap(
    canvas: np.ndarray,
    cx: int,
    cy: int,
    radius: int,
    fill_rgb: tuple[int, int, int],
    only_where_transparent: bool = True,
) -> None:
    """Paint a rounded joint cap onto an RGBA array without overwriting original opaque pixels."""
    h, w = canvas.shape[:2]
    yy, xx = np.indices((h, w))
    circle = ((xx - cx) ** 2 + (yy - cy) ** 2) <= (radius ** 2)
    if only_where_transparent:
        target = circle & (canvas[:, :, 3] < 200)
    else:
        target = circle
    canvas[target, 0] = fill_rgb[0]
    canvas[target, 1] = fill_rgb[1]
    canvas[target, 2] = fill_rgb[2]
    canvas[target, 3] = 255


def _sample_median_rgb(arr: np.ndarray, mask: np.ndarray) -> tuple[int, int, int]:
    pixels = arr[mask, :3]
    if not len(pixels):
        return (160, 110, 65)
    med = np.median(pixels, axis=0)
    return (int(round(med[0])), int(round(med[1])), int(round(med[2])))


def _inpaint_skin_patch(
    rgb: np.ndarray,
    solid_mask: np.ndarray,
    hole_mask: np.ndarray,
    iterations: int = 45,
) -> np.ndarray:
    """Smoothly reconstruct covered skin pixels inside `hole_mask` from surrounding skin."""
    out = rgb.astype(np.float32).copy()
    valid = solid_mask & (~hole_mask)
    if not hole_mask.any() or not valid.any():
        return rgb.copy()

    _, idx = ndimage.distance_transform_edt(~valid, return_indices=True)
    out[hole_mask] = out[idx[0][hole_mask], idx[1][hole_mask]]

    for _ in range(iterations):
        padded = np.pad(out, ((1, 1), (1, 1), (0, 0)), mode="edge")
        avg = (
            padded[:-2, 1:-1]
            + padded[2:, 1:-1]
            + padded[1:-1, :-2]
            + padded[1:-1, 2:]
        ) * 0.25
        out[hole_mask] = avg[hole_mask]

    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def _save_part_from_canvas(
    part_rgba: np.ndarray,
    output_path: Path,
    part_name: str,
    anatomical_side: str,
    viewer_side: str,
    reconstructed_regions: list[str],
    z_order: int,
    parent_part: str | None = None,
) -> dict[str, Any]:
    """Crop a prepared full-canvas RGBA part layer tightly and save PNG + metadata."""
    alpha = part_rgba[:, :, 3]
    ys, xs = np.where(alpha > 0)
    if not len(ys):
        raise ValueError(f"Empty refined part: {part_name}")

    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    cropped = part_rgba[y0:y1, x0:x1]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(cropped, mode="RGBA").save(output_path, format="PNG")

    return {
        "name": part_name,
        "file": output_path.relative_to(ROOT).as_posix(),
        "crop_offset_in_refined": [x0, y0, x1, y1],
        "dimensions": {"width": x1 - x0, "height": y1 - y0},
        "anatomical_side": anatomical_side,
        "viewer_side": viewer_side,
        "z_order": z_order,
        "parent_part": parent_part,
        "reconstructed_regions": reconstructed_regions,
    }


def build_refined_body_parts(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Segment `raju_refined.png` into clean layered PNG body parts with joint caps."""
    refined_path = character_dir / "refined" / "raju_refined.png"
    if not refined_path.is_file():
        raise FileNotFoundError(f"Missing refined character image: {refined_path}")

    with Image.open(refined_path) as im:
        rgba = im.convert("RGBA")

    arr = np.array(rgba, dtype=np.uint8)
    h, w, _ = arr.shape
    r, g, b, a = (
        arr[:, :, 0].astype(int),
        arr[:, :, 1].astype(int),
        arr[:, :, 2].astype(int),
        arr[:, :, 3],
    )
    solid = a >= 180
    char_alpha = a > 0

    yy_grid, xx_grid = np.indices((h, w))
    mid_x = int(round(float(np.where(solid)[1].mean())))

    # Feature color masks
    green_shirt = solid & (g > 110) & (g > r + 25) & (g > b + 35)
    blue_jeans = solid & (b > r + 15) & (b > 75) & (r < 110)
    skin = solid & (r > 105) & (g > 65) & (r > g + 15) & (g > b + 15)

    gy, _ = np.where(green_shirt)
    shirt_top_y = int(gy.min())
    shirt_bottom_y = int(gy.max()) + 1

    by, _ = np.where(blue_jeans)
    jeans_top_y = int(by.min())
    jeans_bottom_y = int(by.max()) + 1

    # Neck narrowing / chin boundary
    neck_widths = [(int(solid[y].sum()), y) for y in range(90, shirt_top_y + 2) if solid[y].sum() > 0]
    neck_narrow_y = min(neck_widths, key=lambda item: item[0])[1]
    chin_y = max(95, neck_narrow_y - 3)

    # Armpit & shoulder seam geometry
    armpit_y, vl_armpit_x, vr_armpit_x = _find_armpit_split(solid, mid_x, shirt_top_y + 20, shirt_bottom_y)
    vl_shoulder_top_x = max(vl_armpit_x + 6, mid_x - 38)
    vr_shoulder_top_x = min(vr_armpit_x - 6, mid_x + 38)
    vl_slope = (vl_armpit_x - vl_shoulder_top_x) / max(1, (armpit_y - shirt_top_y))
    vr_slope = (vr_armpit_x - vr_shoulder_top_x) / max(1, (armpit_y - shirt_top_y))
    vl_seam_x_per_y = vl_shoulder_top_x + vl_slope * (yy_grid - shirt_top_y)
    vr_seam_x_per_y = vr_shoulder_top_x + vr_slope * (yy_grid - shirt_top_y)

    # Crotch & shoe landmarks
    crotch_y = _find_crotch_split(solid, mid_x, jeans_top_y, jeans_top_y + 70)
    shoe_top_y = jeans_bottom_y + 5

    # Sample clean colors for minimal joint caps
    skin_rgb = _sample_median_rgb(arr, skin & (yy_grid >= 75) & (yy_grid <= 105))
    shirt_rgb = _sample_median_rgb(arr, green_shirt & (yy_grid >= 165) & (yy_grid <= 240))
    jeans_rgb = _sample_median_rgb(arr, blue_jeans & (yy_grid >= 350) & (yy_grid <= 440))

    # --- 1. HAIR & HEAD ---
    # Eyebrow regions excluded from hair mask
    in_brow_box = (
        (yy_grid >= 50)
        & (yy_grid <= 60)
        & (((xx_grid >= mid_x - 36) & (xx_grid <= mid_x - 7)) | ((xx_grid >= mid_x + 7) & (xx_grid <= mid_x + 36)))
    )
    hair_seed = char_alpha & (r < 75) & (g < 75) & (b < 75) & (yy_grid < 68) & (~in_brow_box)
    # Connect crown dark hair while keeping outer AA pixels of hair
    hair_mask = _largest_component(hair_seed)

    head_full_mask = char_alpha & (yy_grid <= chin_y) & (xx_grid >= mid_x - 55) & (xx_grid <= mid_x + 55)
    # Remove hair (and 2px dark hair-skin transition fringe) from head base and smoothly reconstruct skin
    hair_fringe = ndimage.binary_dilation(hair_mask, iterations=2) & head_full_mask & (r < 110) & (~in_brow_box) & (yy_grid < 66)
    head_base_mask = head_full_mask & (~hair_mask) & (~hair_fringe)
    head_canvas = np.zeros_like(arr)
    head_canvas[head_base_mask] = arr[head_base_mask]

    # Reconstruct ~5px forehead/temple overlap behind hair fringe so rotating/bouncing hair never shows holes
    forehead_overlap = ndimage.binary_dilation(head_base_mask & (yy_grid >= 25), iterations=5) & (hair_mask | hair_fringe)
    reconstructed_head_rgb = _inpaint_skin_patch(
        arr[:, :, :3],
        solid & head_base_mask,
        forehead_overlap,
        iterations=35,
    )
    head_canvas[forehead_overlap, :3] = reconstructed_head_rgb[forehead_overlap]
    head_canvas[forehead_overlap, 3] = 255
    # Keep only the main connected component of head_canvas to remove any 1-2px jaw corner specks
    head_main = _largest_component(head_canvas[:, :, 3] > 0)
    head_canvas[~head_main] = 0

    hair_canvas = np.zeros_like(arr)
    hair_canvas[hair_mask] = arr[hair_mask]

    # --- 2. NECK (with tapered top/bottom overlap caps behind chin & collar) ---
    neck_visible = char_alpha & (yy_grid > chin_y) & (yy_grid <= shirt_top_y + 5) & (xx_grid >= mid_x - 30) & (xx_grid <= mid_x + 30)
    neck_canvas = np.zeros_like(arr)
    neck_canvas[neck_visible] = arr[neck_visible]
    neck_x_left = int(np.where(neck_visible)[1].min())
    neck_x_right = int(np.where(neck_visible)[1].max())
    neck_mid_x = int(round((neck_x_left + neck_x_right) / 2))
    neck_half_w = max(10, int(round((neck_x_right - neck_x_left) / 2)) - 4)
    # Tapered top extension hidden behind curved jawline + bottom extension hidden behind green collar
    neck_ext_top = (((xx_grid - neck_mid_x) ** 2) / (max(8, neck_half_w - 3) ** 2) + ((yy_grid - (chin_y - 1)) ** 2) / (7.0 ** 2)) <= 1.0
    neck_ext_bot = (yy_grid >= shirt_top_y) & (yy_grid <= shirt_top_y + 12) & (np.abs(xx_grid - neck_mid_x) <= neck_half_w + 1)
    for ext in (neck_ext_top, neck_ext_bot):
        fill = ext & (neck_canvas[:, :, 3] < 200)
        neck_canvas[fill, :3] = skin_rgb
        neck_canvas[fill, 3] = 255

    # --- 3. ARMS & HANDS (with shoulder sleeve caps + wrist caps) ---
    vl_arm_seed = (
        char_alpha
        & (yy_grid >= shirt_top_y)
        & (yy_grid <= 390)
        & (((yy_grid <= armpit_y) & (xx_grid < vl_seam_x_per_y)) | ((yy_grid > armpit_y) & (xx_grid < vl_armpit_x)))
    )
    vr_arm_seed = (
        char_alpha
        & (yy_grid >= shirt_top_y)
        & (yy_grid <= 390)
        & (((yy_grid <= armpit_y) & (xx_grid > vr_seam_x_per_y)) | ((yy_grid > armpit_y) & (xx_grid > vr_armpit_x)))
    )
    vl_arm_full = _largest_component(vl_arm_seed)
    vr_arm_full = _largest_component(vr_arm_seed)

    # Torso (cleanly bounded between seams and hem, zero jeans)
    torso_mask = char_alpha & (yy_grid >= shirt_top_y) & (yy_grid < shirt_bottom_y) & (~vl_arm_full) & (~vr_arm_full) & (~blue_jeans)
    torso_canvas = np.zeros_like(arr)
    torso_canvas[torso_mask] = arr[torso_mask]
    # Remove exposed skin triangle inside collar from torso so neck shows cleanly behind collar!
    collar_skin = torso_mask & skin & (yy_grid <= shirt_top_y + 14)
    torso_canvas[collar_skin] = 0

    # Arm sleeve/hand split
    vl_sleeve_end_y = int(np.where(green_shirt & vl_arm_full)[0].max())
    vr_sleeve_end_y = int(np.where(green_shirt & vr_arm_full)[0].max())
    vl_arm_end_y = int(np.where(vl_arm_full & solid)[0].max()) + 1
    vr_arm_end_y = int(np.where(vr_arm_full & solid)[0].max()) + 1

    vl_wrist_y = _find_wrist_y(vl_arm_full & solid, vl_sleeve_end_y, vl_arm_end_y)
    vr_wrist_y = _find_wrist_y(vr_arm_full & solid, vr_sleeve_end_y, vr_arm_end_y)

    # Compute joint pivots directly from refined image
    vl_shoulder_y = int(round(shirt_top_y + (armpit_y - shirt_top_y) * 0.42))
    vr_shoulder_y = vl_shoulder_y
    vl_shoulder_x = int(round(vl_shoulder_top_x + vl_slope * (vl_shoulder_y - shirt_top_y) - 6))
    vr_shoulder_x = int(round(vr_shoulder_top_x + vr_slope * (vr_shoulder_y - shirt_top_y) + 6))

    vl_wrist_x = _row_center_x(vl_arm_full[vl_wrist_y] & solid[vl_wrist_y]) or 28
    vr_wrist_x = _row_center_x(vr_arm_full[vr_wrist_y] & solid[vr_wrist_y]) or (w - 28)

    vl_elbow_y = int(round((vl_shoulder_y + vl_wrist_y) / 2))
    vr_elbow_y = int(round((vr_shoulder_y + vr_wrist_y) / 2))
    vl_elbow_x = _row_center_x(vl_arm_full[vl_elbow_y] & solid[vl_elbow_y]) or int(round((vl_shoulder_x + vl_wrist_x) / 2))
    vr_elbow_x = _row_center_x(vr_arm_full[vr_elbow_y] & solid[vr_elbow_y]) or int(round((vr_shoulder_x + vr_wrist_x) / 2))

    # Upper+forearm ends at wrist_y + 2 (covered smoothly by hand wrist overlap), plus shoulder sleeve cap
    vl_upper_arm_mask = vl_arm_full & (yy_grid <= vl_wrist_y + 2)
    vr_upper_arm_mask = vr_arm_full & (yy_grid <= vr_wrist_y + 2)

    vl_arm_canvas = np.zeros_like(arr)
    vl_arm_canvas[vl_upper_arm_mask] = arr[vl_upper_arm_mask]
    _paint_circle_cap(vl_arm_canvas, vl_shoulder_x + 2, vl_shoulder_y, radius=16, fill_rgb=shirt_rgb)
    _paint_circle_cap(vl_arm_canvas, vl_wrist_x, vl_wrist_y, radius=6, fill_rgb=skin_rgb)

    vr_arm_canvas = np.zeros_like(arr)
    vr_arm_canvas[vr_upper_arm_mask] = arr[vr_upper_arm_mask]
    _paint_circle_cap(vr_arm_canvas, vr_shoulder_x - 2, vr_shoulder_y, radius=16, fill_rgb=shirt_rgb)
    _paint_circle_cap(vr_arm_canvas, vr_wrist_x, vr_wrist_y, radius=6, fill_rgb=skin_rgb)

    # Hands start cleanly at wrist_y - 2 with subtle rounded wrist base
    vl_hand_mask = vl_arm_full & (yy_grid >= vl_wrist_y - 2)
    vr_hand_mask = vr_arm_full & (yy_grid >= vr_wrist_y - 2)
    vl_hand_canvas = np.zeros_like(arr)
    vl_hand_canvas[vl_hand_mask] = arr[vl_hand_mask]
    vr_hand_canvas = np.zeros_like(arr)
    vr_hand_canvas[vr_hand_mask] = arr[vr_hand_mask]

    # --- 4. LEGS & SHOES (with hip denim caps + ankle skin caps) ---
    hip_y = int(round((shirt_bottom_y + crotch_y) / 2))
    vl_leg_base = char_alpha & (yy_grid >= jeans_top_y) & (yy_grid < shoe_top_y + 4) & (xx_grid < mid_x) & (~vl_arm_full) & (~green_shirt)
    vr_leg_base = char_alpha & (yy_grid >= jeans_top_y) & (yy_grid < shoe_top_y + 4) & (xx_grid >= mid_x) & (~vr_arm_full) & (~green_shirt)

    hip_row_idx = crotch_y + 4
    vl_hip_x = _row_center_x(vl_leg_base[hip_row_idx] & solid[hip_row_idx]) or (mid_x - 30)
    vr_hip_x = _row_center_x(vr_leg_base[hip_row_idx] & solid[hip_row_idx]) or (mid_x + 30)

    ankle_y = int(round((jeans_bottom_y + shoe_top_y) / 2))
    ankle_row_idx = min(ankle_y, shoe_top_y - 1)
    vl_ankle_x = _row_center_x(vl_leg_base[ankle_row_idx] & solid[ankle_row_idx]) or (mid_x - 53)
    vr_ankle_x = _row_center_x(vr_leg_base[ankle_row_idx] & solid[ankle_row_idx]) or (mid_x + 53)

    vl_knee_y = int(round((hip_y + ankle_y) / 2))
    vr_knee_y = vl_knee_y
    vl_knee_x = _row_center_x(vl_leg_base[vl_knee_y] & solid[vl_knee_y]) or int(round((vl_hip_x + vl_ankle_x) / 2))
    vr_knee_x = _row_center_x(vr_leg_base[vr_knee_y] & solid[vr_knee_y]) or int(round((vr_hip_x + vr_ankle_x) / 2))

    vl_leg_canvas = np.zeros_like(arr)
    vl_leg_canvas[vl_leg_base] = arr[vl_leg_base]
    _paint_circle_cap(vl_leg_canvas, vl_hip_x + 6, hip_y - 14, radius=28, fill_rgb=jeans_rgb)

    vr_leg_canvas = np.zeros_like(arr)
    vr_leg_canvas[vr_leg_base] = arr[vr_leg_base]
    _paint_circle_cap(vr_leg_canvas, vr_hip_x - 6, hip_y - 14, radius=28, fill_rgb=jeans_rgb)

    vl_shoe_mask = char_alpha & (yy_grid >= shoe_top_y) & (xx_grid < mid_x)
    vr_shoe_mask = char_alpha & (yy_grid >= shoe_top_y) & (xx_grid >= mid_x)
    vl_shoe_canvas = np.zeros_like(arr)
    vl_shoe_canvas[vl_shoe_mask] = arr[vl_shoe_mask]
    vr_shoe_canvas = np.zeros_like(arr)
    vr_shoe_canvas[vr_shoe_mask] = arr[vr_shoe_mask]

    # Save all 12 refined parts (noting anatomical vs viewer side!)
    parts_dir = character_dir / "refined" / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)

    parts_meta: dict[str, dict[str, Any]] = {}
    part_specs = [
        ("neck", neck_canvas, "center", "center", ["top_chin_overlap_cap", "bottom_collar_overlap_cap"], 1, "torso"),
        ("right_leg", vl_leg_canvas, "anatomical_right", "viewer_left", ["rounded_denim_hip_cap", "ankle_shoe_overlap"], 2, "torso"),
        ("left_leg", vr_leg_canvas, "anatomical_left", "viewer_right", ["rounded_denim_hip_cap", "ankle_shoe_overlap"], 2, "torso"),
        ("right_shoe", vl_shoe_canvas, "anatomical_right", "viewer_left", ["white_sneaker_alpha_fill"], 3, "right_leg"),
        ("left_shoe", vr_shoe_canvas, "anatomical_left", "viewer_right", ["white_sneaker_alpha_fill"], 3, "left_leg"),
        ("right_arm", vl_arm_canvas, "anatomical_right", "viewer_left", ["rounded_green_shoulder_cap", "rounded_wrist_cap"], 4, "torso"),
        ("left_arm", vr_arm_canvas, "anatomical_left", "viewer_right", ["rounded_green_shoulder_cap", "rounded_wrist_cap"], 4, "torso"),
        ("right_hand", vl_hand_canvas, "anatomical_right", "viewer_left", ["wrist_overlap_2px"], 5, "right_arm"),
        ("left_hand", vr_hand_canvas, "anatomical_left", "viewer_right", ["wrist_overlap_2px"], 5, "left_arm"),
        ("torso", torso_canvas, "center", "center", ["collar_skin_cleared_to_neck_layer"], 6, None),
        ("head", head_canvas, "center", "center", ["forehead_hairline_5px_overlap_inpaint"], 7, "neck"),
        ("hair", hair_canvas, "center", "center", [], 8, "head"),
    ]

    for name, canvas_arr, anat_side, view_side, recon, z_ord, parent in part_specs:
        parts_meta[name] = _save_part_from_canvas(
            part_rgba=canvas_arr,
            output_path=parts_dir / f"{name}.png",
            part_name=name,
            anatomical_side=anat_side,
            viewer_side=view_side,
            reconstructed_regions=recon,
            z_order=z_ord,
            parent_part=parent,
        )

    joints = {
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

    # Build reconstructed neutral-pose comparison vs raju_refined.png
    reconstructed = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for name in sorted(parts_meta.keys(), key=lambda k: parts_meta[k]["z_order"]):
        meta = parts_meta[name]
        ox, oy = meta["crop_offset_in_refined"][:2]
        with Image.open(ROOT / meta["file"]) as p_im:
            reconstructed.alpha_composite(p_im.convert("RGBA"), (ox, oy))

    recon_preview_path = character_dir / "previews" / "raju_reconstructed_neutral.png"
    _render_reconstruction_comparison(rgba, reconstructed, recon_preview_path)

    metadata = {
        "refined_dimensions": {"width": w, "height": h},
        "midline_x": mid_x,
        "landmarks": {
            "chin_y": chin_y,
            "neck_narrow_y": neck_narrow_y,
            "shirt_top_y": shirt_top_y,
            "armpit_y": armpit_y,
            "shirt_bottom_y": shirt_bottom_y,
            "crotch_y": crotch_y,
            "jeans_bottom_y": jeans_bottom_y,
            "shoe_top_y": shoe_top_y,
            "right_wrist_y": vl_wrist_y,
            "left_wrist_y": vr_wrist_y,
        },
        "parts": parts_meta,
        "joints": joints,
        "reconstructed_preview": recon_preview_path.relative_to(ROOT).as_posix(),
    }
    (character_dir / "refined" / "parts_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    return metadata


def _render_reconstruction_comparison(
    refined_im: Image.Image,
    reconstructed_im: Image.Image,
    output_path: Path,
) -> None:
    """Save side-by-side comparison of `raju_refined.png` vs assembled `refined/parts`."""
    w, h = refined_im.size
    pad, gap, header_h, footer_h = 24, 28, 52, 34
    cw, ch = pad * 2 + w * 2 + gap, header_h + h + footer_h
    canvas = Image.new("RGBA", (cw, ch), (248, 250, 252, 255))
    checker = create_checkerboard(w, h, square_size=16)
    canvas.alpha_composite(checker, (pad, header_h))
    canvas.alpha_composite(refined_im, (pad, header_h))
    canvas.alpha_composite(checker, (pad + w + gap, header_h))
    canvas.alpha_composite(reconstructed_im, (pad + w + gap, header_h))

    draw = ImageDraw.Draw(canvas)
    font_title = _load_font(13)
    font_small = _load_font(11)
    draw.text((pad, 12), "REFINED BODY PARTS | Neutral Pose Reconstruction Check", fill=(15, 23, 42, 255), font=font_title)
    draw.text((pad, 30), "12 layered PNG parts composited in z-order with shoulder/hip/neck caps", fill=(71, 85, 105, 255), font=font_small)
    draw.text((pad, header_h + h + 8), "Original Refined Full Body", fill=(30, 41, 59, 255), font=font_small)
    draw.text((pad + w + gap, header_h + h + 8), "Reconstructed From 12 Parts", fill=(21, 128, 61, 255), font=font_small)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, format="PNG")


if __name__ == "__main__":
    meta = build_refined_body_parts()
    print(f"[OK] Generated {len(meta['parts'])} refined body parts and {len(meta['joints'])} joints")
