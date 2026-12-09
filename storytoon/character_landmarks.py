"""Generic heuristic character silhouette analysis and landmark estimation."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from storytoon.character_analyzer import create_checkerboard
from storytoon.character_workspace import (
    DEFAULT_CUSTOM_ROOT,
    compute_file_sha256,
    resolve_workspace_path,
    validate_character_id,
)

ROOT = Path(__file__).resolve().parent.parent


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_rel(path: Path, base: Path = ROOT) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _load_font(size: int = 11) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _extract_row_segments(row_mask: np.ndarray, min_gap: int = 3) -> list[tuple[int, int]]:
    xs = np.where(row_mask)[0]
    if not len(xs):
        return []
    breaks = np.where(np.diff(xs) > min_gap)[0]
    segs: list[tuple[int, int]] = []
    start = int(xs[0])
    for b in breaks:
        segs.append((start, int(xs[b]) + 1))
        start = int(xs[b + 1])
    segs.append((start, int(xs[-1]) + 1))
    return segs


def _clamp_int(val: float, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(round(val))))


def _to_norm(x: float, y: float, width: int, height: int) -> list[float]:
    return [round(float(x) / max(1, width), 4), round(float(y) / max(1, height), 4)]


def estimate_character_landmarks(
    image_path: Path | str,
    character_id: str,
    *,
    output_json_path: Path | None = None,
    output_preview_path: Path | None = None,
) -> dict[str, Any]:
    """Analyze character silhouette to produce UNAPPROVED estimated landmarks & regions."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    src_path = Path(image_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"Transparent image not found: {src_path}")

    with Image.open(src_path) as im:
        rgba = im.convert("RGBA")
        width, height = rgba.size

    arr = np.array(rgba, dtype=np.uint8)
    alpha = arr[:, :, 3]
    solid = alpha >= 180
    if not solid.any():
        solid = alpha > 0
    if not solid.any():
        raise ValueError("Image has no visible foreground pixels")

    # Connected component inspection
    labeled, component_count = ndimage.label(solid)
    counts = np.bincount(labeled.ravel())
    counts[0] = 0
    significant_components = int((counts[1:] >= max(16, int(solid.sum() * 0.005))).sum())

    ys, xs = np.where(solid)
    fx0, fy0, fx1, fy1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    fw = fx1 - fx0
    fh = fy1 - fy0
    if fw < 24 or fh < 48:
        raise ValueError(f"Foreground silhouette too small for landmark estimation: {fw}x{fh}")

    # Row-level horizontal span & gap counts across foreground
    row_widths: list[int] = []
    row_centers: list[float] = []
    row_segments_list: list[list[tuple[int, int]]] = []
    for y in range(fy0, fy1):
        segs = _extract_row_segments(solid[y], min_gap=3)
        row_segments_list.append(segs)
        px_count = int(solid[y].sum())
        row_widths.append(px_count)
        if px_count > 0:
            row_centers.append(float(np.where(solid[y])[0].mean()))

    # Robust central X using middle torso band
    torso_band_start = max(0, int(round(fh * 0.28)))
    torso_band_end = min(len(row_centers), max(torso_band_start + 1, int(round(fh * 0.55))))
    mid_x = int(round(float(np.median(row_centers[torso_band_start:torso_band_end]))))

    # Detect head maximum width vs neck constriction in upper third [0.06*fh .. 0.32*fh]
    head_scan_start = max(1, int(round(fh * 0.06)))
    head_peak_end = max(head_scan_start + 2, int(round(fh * 0.24)))
    head_peak_rel = head_scan_start + int(np.argmax(row_widths[head_scan_start:head_peak_end]))

    neck_scan_start = max(head_peak_rel + 2, int(round(fh * 0.14)))
    neck_scan_end = max(neck_scan_start + 2, int(round(fh * 0.34)))
    neck_rel = neck_scan_start + int(np.argmin(row_widths[neck_scan_start:neck_scan_end]))
    neck_y = fy0 + neck_rel

    # Detect armpit separation (3 horizontal segments: viewer_left arm, torso, viewer_right arm)
    armpit_y: int | None = None
    vl_arm_seam_x: int | None = None
    vr_arm_seam_x: int | None = None
    three_seg_rows = 0
    for rel_y in range(max(neck_rel + 2, int(round(fh * 0.20))), min(fh, int(round(fh * 0.58)))):
        segs = row_segments_list[rel_y]
        if len(segs) >= 3:
            # Find segment containing mid_x
            mid_segs = [idx for idx, (sx0, sx1) in enumerate(segs) if sx0 <= mid_x <= sx1]
            if mid_segs:
                m_idx = mid_segs[0]
                if 0 < m_idx < len(segs) - 1:
                    three_seg_rows += 1
                    if armpit_y is None:
                        armpit_y = fy0 + rel_y
                        vl_arm_seam_x = int(round((segs[m_idx - 1][1] + segs[m_idx][0]) / 2))
                        vr_arm_seam_x = int(round((segs[m_idx][1] + segs[m_idx + 1][0]) / 2))

    # Detect crotch/leg separation (2 horizontal segments near lower half)
    crotch_y: int | None = None
    two_leg_rows = 0
    for rel_y in range(int(round(fh * 0.42)), int(round(fh * 0.85))):
        segs = row_segments_list[rel_y]
        # Filter segments near central leg width
        leg_segs = [s for s in segs if (s[1] - s[0]) >= max(3, int(fw * 0.04))]
        if len(leg_segs) == 2 and leg_segs[0][1] <= mid_x + 12 and leg_segs[1][0] >= mid_x - 12:
            two_leg_rows += 1
            if crotch_y is None:
                crotch_y = fy0 + rel_y

    # Derive coarse candidate anatomical zones
    shoulder_y = _clamp_int(
        armpit_y - fh * 0.04 if armpit_y is not None else fy0 + fh * 0.25,
        neck_y + 2,
        fy1 - 10,
    )
    hip_y = _clamp_int(
        crotch_y - fh * 0.04 if crotch_y is not None else fy0 + fh * 0.52,
        shoulder_y + 8,
        fy1 - 8,
    )
    torso_left_x = vl_arm_seam_x if vl_arm_seam_x is not None else _clamp_int(mid_x - fw * 0.20, fx0, mid_x - 4)
    torso_right_x = vr_arm_seam_x if vr_arm_seam_x is not None else _clamp_int(mid_x + fw * 0.20, mid_x + 4, fx1)

    head_xs = np.where(solid[fy0 : max(fy0 + 2, neck_y)])[1]
    hx0 = int(head_xs.min()) if len(head_xs) else _clamp_int(mid_x - fw * 0.22, fx0, mid_x)
    hx1 = int(head_xs.max()) + 1 if len(head_xs) else _clamp_int(mid_x + fw * 0.22, mid_x, fx1)

    arm_scan_y0 = shoulder_y
    arm_scan_y1 = _clamp_int(hip_y + fh * 0.14, arm_scan_y0 + 10, fy1)
    vl_arm_pixels = np.where(solid[arm_scan_y0:arm_scan_y1, fx0 : max(fx0 + 1, torso_left_x)])
    vr_arm_pixels = np.where(solid[arm_scan_y0:arm_scan_y1, min(fx1 - 1, torso_right_x) : fx1])

    vl_arm_bbox = (
        [
            fx0 + int(vl_arm_pixels[1].min()),
            arm_scan_y0 + int(vl_arm_pixels[0].min()),
            fx0 + int(vl_arm_pixels[1].max()) + 1,
            arm_scan_y0 + int(vl_arm_pixels[0].max()) + 1,
        ]
        if len(vl_arm_pixels[0]) > 20
        else [fx0, shoulder_y, max(fx0 + 8, torso_left_x), arm_scan_y1]
    )
    vr_arm_bbox = (
        [
            torso_right_x + int(vr_arm_pixels[1].min()),
            arm_scan_y0 + int(vr_arm_pixels[0].min()),
            torso_right_x + int(vr_arm_pixels[1].max()) + 1,
            arm_scan_y0 + int(vr_arm_pixels[0].max()) + 1,
        ]
        if len(vr_arm_pixels[0]) > 20
        else [min(fx1 - 8, torso_right_x), shoulder_y, fx1, arm_scan_y1]
    )

    ankle_y = _clamp_int(fy1 - fh * 0.08, hip_y + 10, fy1 - 2)
    knee_y = _clamp_int((hip_y + ankle_y) / 2.0, hip_y + 6, ankle_y - 4)

    # Confidence & pose ambiguity scoring
    aspect_ratio = round(fw / fh, 4)
    warnings: list[str] = []
    if three_seg_rows < 8:
        warnings.append(
            "Arms did not cleanly separate from torso across >= 8 horizontal rows (arms pressed/crossed or narrow A-pose)."
        )
    if two_leg_rows < 8:
        warnings.append(
            "Legs did not cleanly separate across >= 8 horizontal rows (clothing skirt/robe, side pose, or merged silhouette)."
        )
    if significant_components > 1:
        warnings.append(
            f"Detected {significant_components} separate foreground connected components; verify detached accessories or fragments."
        )
    if aspect_ratio < 0.25 or aspect_ratio > 1.35:
        warnings.append(
            f"Unusual foreground aspect ratio ({aspect_ratio}); pose may not be upright front-facing humanoid."
        )

    if len(warnings) == 0:
        confidence = "medium_requires_review"
        pose_supported = True
    elif len(warnings) == 1 and three_seg_rows >= 3:
        confidence = "low_partial_separation"
        pose_supported = True
    else:
        confidence = "low"
        pose_supported = False

    def _pt(name: str, px: int, py: int) -> dict[str, Any]:
        cx = _clamp_int(px, 0, width)
        cy = _clamp_int(py, 0, height)
        return {
            "name": name,
            "x": cx,
            "y": cy,
            "normalized_image": _to_norm(cx, cy, width, height),
            "normalized_foreground": [
                round((cx - fx0) / max(1, fw), 4),
                round((cy - fy0) / max(1, fh), 4),
            ],
            "coordinate_status": "estimated",
        }

    vl_shoulder_x = _clamp_int(torso_left_x + fw * 0.03, fx0, mid_x)
    vr_shoulder_x = _clamp_int(torso_right_x - fw * 0.03, mid_x, fx1)
    vl_hip_x = _clamp_int(mid_x - (mid_x - torso_left_x) * 0.45, fx0, mid_x - 2)
    vr_hip_x = _clamp_int(mid_x + (torso_right_x - mid_x) * 0.45, mid_x + 2, fx1)

    estimated_joints = {
        "neck": _pt("neck", mid_x, neck_y),
        "viewer_left_shoulder": _pt("viewer_left_shoulder", vl_shoulder_x, shoulder_y),
        "viewer_right_shoulder": _pt("viewer_right_shoulder", vr_shoulder_x, shoulder_y),
        "viewer_left_elbow": _pt(
            "viewer_left_elbow",
            int(round((vl_shoulder_x + vl_arm_bbox[0]) / 2)),
            int(round((shoulder_y + vl_arm_bbox[3]) / 2)),
        ),
        "viewer_right_elbow": _pt(
            "viewer_right_elbow",
            int(round((vr_shoulder_x + vr_arm_bbox[2]) / 2)),
            int(round((shoulder_y + vr_arm_bbox[3]) / 2)),
        ),
        "viewer_left_wrist": _pt(
            "viewer_left_wrist",
            _clamp_int(vl_arm_bbox[0] + (vl_arm_bbox[2] - vl_arm_bbox[0]) * 0.35, fx0, fx1),
            _clamp_int(vl_arm_bbox[3] - (vl_arm_bbox[3] - vl_arm_bbox[1]) * 0.22, fx0, fy1),
        ),
        "viewer_right_wrist": _pt(
            "viewer_right_wrist",
            _clamp_int(vr_arm_bbox[0] + (vr_arm_bbox[2] - vr_arm_bbox[0]) * 0.65, fx0, fx1),
            _clamp_int(vr_arm_bbox[3] - (vr_arm_bbox[3] - vr_arm_bbox[1]) * 0.22, fx0, fy1),
        ),
        "viewer_left_hip": _pt("viewer_left_hip", vl_hip_x, hip_y),
        "viewer_right_hip": _pt("viewer_right_hip", vr_hip_x, hip_y),
        "viewer_left_knee": _pt("viewer_left_knee", vl_hip_x, knee_y),
        "viewer_right_knee": _pt("viewer_right_knee", vr_hip_x, knee_y),
        "viewer_left_ankle": _pt("viewer_left_ankle", vl_hip_x, ankle_y),
        "viewer_right_ankle": _pt("viewer_right_ankle", vr_hip_x, ankle_y),
        "ground": _pt("ground", mid_x, fy1 - 1),
    }

    candidate_regions = {
        "head": {"bbox": [hx0, fy0, hx1, neck_y], "coordinate_status": "estimated"},
        "torso": {"bbox": [torso_left_x, shoulder_y, torso_right_x, hip_y], "coordinate_status": "estimated"},
        "viewer_left_arm": {"bbox": vl_arm_bbox, "coordinate_status": "estimated"},
        "viewer_right_arm": {"bbox": vr_arm_bbox, "coordinate_status": "estimated"},
        "viewer_left_leg": {"bbox": [fx0, hip_y, mid_x, fy1], "coordinate_status": "estimated"},
        "viewer_right_leg": {"bbox": [mid_x, hip_y, fx1, fy1], "coordinate_status": "estimated"},
    }

    result: dict[str, Any] = {
        "character_id": clean_id,
        "generated_at": _now_iso(),
        "source_image": {
            "path": _safe_rel(src_path),
            "sha256": compute_file_sha256(src_path),
            "dimensions": {"width": width, "height": height},
        },
        "foreground_bbox": [fx0, fy0, fx1, fy1],
        "foreground_dimensions": {"width": fw, "height": fh, "aspect_ratio": aspect_ratio},
        "midline_x": mid_x,
        "connected_components": {
            "total": int(component_count),
            "significant": significant_components,
        },
        "silhouette_heuristics": {
            "head_peak_y": fy0 + head_peak_rel,
            "neck_y": neck_y,
            "shoulder_y": shoulder_y,
            "armpit_y": armpit_y,
            "crotch_y": crotch_y,
            "hip_y": hip_y,
            "knee_y": knee_y,
            "ankle_y": ankle_y,
            "three_segment_arm_rows": three_seg_rows,
            "two_segment_leg_rows": two_leg_rows,
        },
        "candidate_regions": candidate_regions,
        "estimated_landmarks": estimated_joints,
        "confidence": confidence,
        "pose_supported_for_heuristic_estimate": pose_supported,
        "warnings": warnings,
        "requires_manual_review": True,
        "auto_approved": False,
        "manually_reviewed": False,
    }

    if output_preview_path is not None:
        preview_out = Path(output_preview_path)
        _render_landmarks_preview(rgba, result, preview_out)
        result["preview_path"] = _safe_rel(preview_out)

    if output_json_path is not None:
        json_out = Path(output_json_path)
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        result["json_path"] = _safe_rel(json_out)

    return result


def _render_landmarks_preview(
    rgba: Image.Image,
    landmark_report: dict[str, Any],
    output_path: Path,
) -> None:
    w, h = rgba.size
    header_h = 54
    pad = 16
    canvas_w = max(520, w + pad * 2)
    canvas_h = header_h + h + pad

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (248, 250, 252, 255))
    ox = (canvas_w - w) // 2
    oy = header_h

    checker = create_checkerboard(w, h, square_size=16)
    canvas.alpha_composite(checker, (ox, oy))
    canvas.alpha_composite(rgba, (ox, oy))

    overlay = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_title = _load_font(12)
    font_sm = _load_font(10)

    cid = landmark_report["character_id"].upper()
    conf = landmark_report["confidence"]
    draw.text(
        (12, 8),
        f"{cid} ESTIMATED LANDMARKS (UNAPPROVED - MANUAL REVIEW REQUIRED)",
        fill=(185, 28, 28, 255),
        font=font_title,
    )
    draw.text(
        (12, 26),
        f"Image: {w}x{h} | Confidence: {conf} | Viewer Left = Anatomical Right",
        fill=(51, 65, 85, 255),
        font=font_sm,
    )

    colors = {
        "head": (37, 99, 235, 210),
        "torso": (22, 163, 74, 210),
        "viewer_left_arm": (234, 88, 12, 210),
        "viewer_right_arm": (147, 51, 234, 210),
        "viewer_left_leg": (13, 148, 136, 210),
        "viewer_right_leg": (219, 39, 119, 210),
    }
    for region_name, region in landmark_report["candidate_regions"].items():
        x0, y0, x1, y1 = region["bbox"]
        col = colors.get(region_name, (100, 116, 139, 200))
        draw.rectangle([ox + x0, oy + y0, ox + x1, oy + y1], outline=col, width=2)
        draw.text((ox + x0 + 3, oy + y0 + 2), region_name, fill=col, font=font_sm)

    mid_x = landmark_report["midline_x"]
    fx0, fy0, fx1, fy1 = landmark_report["foreground_bbox"]
    draw.line([(ox + mid_x, oy + fy0), (ox + mid_x, oy + fy1)], fill=(100, 116, 139, 150), width=1)

    for j_name, pt in landmark_report["estimated_landmarks"].items():
        jx, jy = ox + int(pt["x"]), oy + int(pt["y"])
        r = 4
        draw.ellipse([jx - r, jy - r, jx + r, jy + r], fill=(220, 38, 38, 255), outline=(255, 255, 255, 255), width=1)
        short = j_name.replace("viewer_left_", "VL_").replace("viewer_right_", "VR_")
        draw.text((jx + 6, jy - 6), short, fill=(15, 23, 42, 255), font=font_sm)

    final = Image.alpha_composite(canvas, overlay)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    final.save(output_path, format="PNG")


def estimate_workspace_landmarks(
    character_id: str,
    *,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
) -> dict[str, Any]:
    """Run landmark estimation inside an existing custom character workspace."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    ws = resolve_workspace_path(clean_id, custom_root=custom_root)
    candidates = [
        ws / "processed" / "character_cropped.png",
        ws / "processed" / f"{clean_id}_cropped.png",
        ws / "processed" / "character_transparent.png",
        ws / "processed" / f"{clean_id}_transparent.png",
    ]
    src = next((p for p in candidates if p.is_file()), None)
    if src is None:
        raise FileNotFoundError(f"No processed transparent PNG found in {ws / 'processed'}")

    return estimate_character_landmarks(
        image_path=src,
        character_id=clean_id,
        output_json_path=ws / "metadata" / "estimated_landmarks.json",
        output_preview_path=ws / "previews" / "estimated_landmarks.png",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Estimate coarse character landmarks (unapproved).")
    parser.add_argument("--character-id", required=True)
    parser.add_argument("--custom-root", type=Path, default=DEFAULT_CUSTOM_ROOT)
    args = parser.parse_args()
    out = estimate_workspace_landmarks(args.character_id, custom_root=args.custom_root)
    print(
        json.dumps(
            {
                "character_id": out["character_id"],
                "confidence": out["confidence"],
                "requires_manual_review": out["requires_manual_review"],
                "warnings": out["warnings"],
                "json_path": out.get("json_path"),
                "preview_path": out.get("preview_path"),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

