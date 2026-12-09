"""Step 5: Raster-in-SVG puppet rig builder and runtime controller for Raju."""

from __future__ import annotations

import base64
import copy
import json
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHARACTER_DIR = ROOT / "assets" / "characters" / "custom" / "raju"

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

VIEWBOX_WIDTH = 560
VIEWBOX_HEIGHT = 800
CHAR_OFFSET_X = 130  # Centers 301px character with generous arm-raise/wave horizontal margin
CHAR_OFFSET_Y = 96   # Leaves 96px top headroom for jumping/breathing; ground at y=740

REQUIRED_GROUPS = (
    "head",
    "eyes",
    "mouth",
    "torso",
    "left_arm",
    "right_arm",
    "left_leg",
    "right_leg",
)


def _tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


def _encode_png_data_uri(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Embedded PNG asset missing: {path}")
    raw = path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _make_image_element(
    image_path: Path,
    x: int,
    y: int,
    width: int,
    height: int,
    element_id: str,
    hidden: bool = False,
) -> ET.Element:
    attrs = {
        "id": element_id,
        "x": str(x),
        "y": str(y),
        "width": str(width),
        "height": str(height),
        "href": _encode_png_data_uri(image_path),
        "preserveAspectRatio": "none",
    }
    if hidden:
        attrs["display"] = "none"
    return ET.Element(_tag("image"), attrs)


def _to_svg_coords(bbox_refined: list[int]) -> dict[str, int]:
    x0, y0, x1, y1 = bbox_refined
    return {
        "x": CHAR_OFFSET_X + x0,
        "y": CHAR_OFFSET_Y + y0,
        "width": x1 - x0,
        "height": y1 - y0,
    }


def _to_svg_point(pt: dict[str, Any]) -> dict[str, int]:
    return {
        "x": CHAR_OFFSET_X + int(pt["x"]),
        "y": CHAR_OFFSET_Y + int(pt["y"]),
    }


def build_raju_rig(character_dir: Path = DEFAULT_CHARACTER_DIR) -> dict[str, Any]:
    """Generate `rig/base.svg`, `rig/rig.json`, and `rig/rig_manifest.json`."""
    parts_meta_path = character_dir / "refined" / "parts_metadata.json"
    facial_meta_path = character_dir / "refined" / "facial_layers.json"
    refinement_meta_path = character_dir / "refined" / "refinement_metrics.json"

    for p in (parts_meta_path, facial_meta_path, refinement_meta_path):
        if not p.is_file():
            raise FileNotFoundError(f"Required prerequisite metadata missing: {p}")

    parts_meta = json.loads(parts_meta_path.read_text(encoding="utf-8"))
    facial_meta = json.loads(facial_meta_path.read_text(encoding="utf-8"))
    refine_meta = json.loads(refinement_meta_path.read_text(encoding="utf-8"))

    parts = parts_meta["parts"]
    joints = parts_meta["joints"]
    layers = facial_meta["layers"]
    orig_crop_offset = refine_meta["crop_bbox_in_original"]  # [x0, y0, x1, y1]

    rig_dir = character_dir / "rig"
    rig_dir.mkdir(parents=True, exist_ok=True)

    # Explicit coordinate adapter mapping StoryToon SVG viewer-relative group IDs <-> anatomical parts
    # Note: In existing StoryToon SVGs (leo/maya/pip/professor_oakley), left_arm is on viewer left
    # and right_arm is on viewer right so gesture_animation & locomotion_animation angles stay identical.
    svg_to_anatomical = {
        "head": {"part": "head", "anatomical_side": "center", "viewer_side": "center"},
        "hair": {"part": "hair", "anatomical_side": "center", "viewer_side": "center"},
        "neck": {"part": "neck", "anatomical_side": "center", "viewer_side": "center"},
        "torso": {"part": "torso", "anatomical_side": "center", "viewer_side": "center"},
        "left_arm": {"part": "right_arm", "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "right_arm": {"part": "left_arm", "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
        "left_hand": {"part": "right_hand", "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "right_hand": {"part": "left_hand", "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
        "left_leg": {"part": "right_leg", "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "right_leg": {"part": "left_leg", "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
        "left_shoe": {"part": "right_shoe", "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "right_shoe": {"part": "left_shoe", "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
        "left_eye": {"part": "right_eye", "anatomical_side": "anatomical_right", "viewer_side": "viewer_left"},
        "right_eye": {"part": "left_eye", "anatomical_side": "anatomical_left", "viewer_side": "viewer_right"},
        "eyes": {"part": ["right_eye", "left_eye"], "anatomical_side": "both", "viewer_side": "both"},
        "eyebrows": {"part": "eyebrows", "anatomical_side": "center", "viewer_side": "center"},
        "mouth": {"part": "mouth_neutral", "anatomical_side": "center", "viewer_side": "center"},
    }

    # Build SVG root (ET automatically emits xmlns from registered SVG_NS)
    svg = ET.Element(
        _tag("svg"),
        {
            "width": str(VIEWBOX_WIDTH),
            "height": str(VIEWBOX_HEIGHT),
            "viewBox": f"0 0 {VIEWBOX_WIDTH} {VIEWBOX_HEIGHT}",
        },
    )

    refined_w = parts_meta["refined_dimensions"]["width"]
    refined_h = parts_meta["refined_dimensions"]["height"]
    ground_y = CHAR_OFFSET_Y + refined_h - 2
    anchor_x = CHAR_OFFSET_X + int(parts_meta["midline_x"])

    # Ground shadow ellipse (kept outside body wrapper like existing StoryToon SVGs)
    svg.append(
        ET.Element(
            _tag("ellipse"),
            {
                "id": "ground_shadow",
                "cx": str(anchor_x),
                "cy": str(ground_y),
                "rx": "92",
                "ry": "11",
                "fill": "#000000",
                "opacity": "0.10",
            },
        )
    )

    body_wrapper = ET.Element(_tag("g"), {"id": "raju_body"})

    def _part_img(svg_id: str, part_key: str, hidden: bool = False) -> ET.Element:
        info = parts[part_key]
        box = _to_svg_coords(info["crop_offset_in_refined"])
        return _make_image_element(
            ROOT / info["file"],
            box["x"],
            box["y"],
            box["width"],
            box["height"],
            element_id=f"{svg_id}_img",
            hidden=hidden,
        )

    # 1. Neck (behind torso & head)
    neck_g = ET.Element(_tag("g"), {"id": "neck"})
    neck_g.append(_part_img("neck", "neck"))
    body_wrapper.append(neck_g)

    # 2. Legs & nested shoes (behind torso hem)
    for svg_leg, svg_shoe, anat_leg, anat_shoe in (
        ("left_leg", "left_shoe", "right_leg", "right_shoe"),
        ("right_leg", "right_shoe", "left_leg", "left_shoe"),
    ):
        leg_g = ET.Element(_tag("g"), {"id": svg_leg})
        leg_g.append(_part_img(svg_leg, anat_leg))
        shoe_g = ET.Element(_tag("g"), {"id": svg_shoe})
        shoe_g.append(_part_img(svg_shoe, anat_shoe))
        leg_g.append(shoe_g)
        body_wrapper.append(leg_g)

    # 3. Arms & nested hands (behind torso shoulder sleeve seam)
    for svg_arm, svg_hand, anat_arm, anat_hand in (
        ("left_arm", "left_hand", "right_arm", "right_hand"),
        ("right_arm", "right_hand", "left_arm", "left_hand"),
    ):
        arm_g = ET.Element(_tag("g"), {"id": svg_arm})
        arm_g.append(_part_img(svg_arm, anat_arm))
        hand_g = ET.Element(_tag("g"), {"id": svg_hand})
        hand_g.append(_part_img(svg_hand, anat_hand))
        arm_g.append(hand_g)
        body_wrapper.append(arm_g)

    # 4. Torso
    torso_g = ET.Element(_tag("g"), {"id": "torso"})
    torso_g.append(_part_img("torso", "torso"))
    body_wrapper.append(torso_g)

    # 5. Head + Hair + Eyebrows + Eyes + Mouth
    head_g = ET.Element(_tag("g"), {"id": "head"})
    head_g.append(_part_img("head", "head"))

    hair_g = ET.Element(_tag("g"), {"id": "hair"})
    hair_g.append(_part_img("hair", "hair"))
    head_g.append(hair_g)

    # Eyebrows
    brow_info = layers["eyebrows"]
    brow_box = _to_svg_coords(brow_info["offset_in_refined"])
    brow_g = ET.Element(_tag("g"), {"id": "eyebrows"})
    brow_g.append(
        _make_image_element(
            ROOT / brow_info["file"],
            brow_box["x"],
            brow_box["y"],
            brow_box["width"],
            brow_box["height"],
            element_id="eyebrows_img",
        )
    )
    head_g.append(brow_g)

    # Eyes group (with nested left_eye/right_eye + closed blink sprites)
    eyes_g = ET.Element(_tag("g"), {"id": "eyes"})
    for svg_eye, anat_eye in (("left_eye", "right_eye"), ("right_eye", "left_eye")):
        eye_g = ET.Element(_tag("g"), {"id": svg_eye})
        open_info = layers[anat_eye]
        closed_info = layers[f"{anat_eye}_closed"]
        open_box = _to_svg_coords(open_info["offset_in_refined"])
        closed_box = _to_svg_coords(closed_info["offset_in_refined"])
        eye_g.append(
            _make_image_element(
                ROOT / open_info["file"],
                open_box["x"],
                open_box["y"],
                open_box["width"],
                open_box["height"],
                element_id=f"{svg_eye}_open_img",
            )
        )
        eye_g.append(
            _make_image_element(
                ROOT / closed_info["file"],
                closed_box["x"],
                closed_box["y"],
                closed_box["width"],
                closed_box["height"],
                element_id=f"{svg_eye}_closed_img",
                hidden=True,
            )
        )
        eyes_g.append(eye_g)
    head_g.append(eyes_g)

    # Mouth group (with neutral + closed/open/wide/rounded/narrow visemes)
    mouth_g = ET.Element(_tag("g"), {"id": "mouth"})
    for viseme in ("neutral", "closed", "open", "wide", "rounded", "narrow"):
        v_info = layers[f"mouth_{viseme}"]
        v_box = _to_svg_coords(v_info["offset_in_refined"])
        mouth_g.append(
            _make_image_element(
                ROOT / v_info["file"],
                v_box["x"],
                v_box["y"],
                v_box["width"],
                v_box["height"],
                element_id=f"mouth_{viseme}_img",
                hidden=(viseme != "neutral"),
            )
        )
    head_g.append(mouth_g)

    body_wrapper.append(head_g)
    svg.append(body_wrapper)

    base_svg_path = rig_dir / "base.svg"
    ET.ElementTree(svg).write(base_svg_path, encoding="utf-8", xml_declaration=True)
    # Verify round-trip XML parse
    ET.parse(base_svg_path)

    # Build joint pivots in SVG viewBox coordinates (using StoryToon SVG group IDs + anatomical references)
    svg_pivots = {
        "neck": _to_svg_point(joints["neck"]),
        "head": _to_svg_point(joints["neck"]),
        "left_arm": _to_svg_point(joints["right_shoulder"]),
        "right_arm": _to_svg_point(joints["left_shoulder"]),
        "left_elbow": _to_svg_point(joints["right_elbow"]),
        "right_elbow": _to_svg_point(joints["left_elbow"]),
        "left_hand": _to_svg_point(joints["right_wrist"]),
        "right_hand": _to_svg_point(joints["left_wrist"]),
        "left_leg": _to_svg_point(joints["right_hip"]),
        "right_leg": _to_svg_point(joints["left_hip"]),
        "left_knee": _to_svg_point(joints["right_knee"]),
        "right_knee": _to_svg_point(joints["left_knee"]),
        "left_shoe": _to_svg_point(joints["right_ankle"]),
        "right_shoe": _to_svg_point(joints["left_ankle"]),
        "eyes": {
            "x": anchor_x,
            "y": CHAR_OFFSET_Y
            + int(
                round(
                    (
                        layers["right_eye"]["offset_in_refined"][1]
                        + layers["right_eye"]["offset_in_refined"][3]
                    )
                    / 2
                )
            ),
        },
        "ground": {"x": anchor_x, "y": ground_y},
    }

    parent_child_tree = {
        "raju_body": ["neck", "left_leg", "right_leg", "left_arm", "right_arm", "torso", "head"],
        "left_leg": ["left_shoe"],
        "right_leg": ["right_shoe"],
        "left_arm": ["left_hand"],
        "right_arm": ["right_hand"],
        "head": ["hair", "eyebrows", "eyes", "mouth"],
        "eyes": ["left_eye", "right_eye"],
    }

    rotation_limits = {
        "head": {"min_deg": -15, "max_deg": 15},
        "left_arm": {"min_deg": -35, "max_deg": 155},
        "right_arm": {"min_deg": -155, "max_deg": 35},
        "left_hand": {"min_deg": -35, "max_deg": 35},
        "right_hand": {"min_deg": -35, "max_deg": 35},
        "left_leg": {"min_deg": -45, "max_deg": 70},
        "right_leg": {"min_deg": -70, "max_deg": 45},
        "left_shoe": {"min_deg": -25, "max_deg": 25},
        "right_shoe": {"min_deg": -25, "max_deg": 25},
    }

    body_parts_rig: dict[str, Any] = {}
    layer_order = [
        ("neck", 1, "torso"),
        ("left_leg", 2, "raju_body"),
        ("left_shoe", 3, "left_leg"),
        ("right_leg", 2, "raju_body"),
        ("right_shoe", 3, "right_leg"),
        ("left_arm", 4, "raju_body"),
        ("left_hand", 5, "left_arm"),
        ("right_arm", 4, "raju_body"),
        ("right_hand", 5, "right_arm"),
        ("torso", 6, "raju_body"),
        ("head", 7, "neck"),
        ("hair", 8, "head"),
        ("eyebrows", 9, "head"),
        ("eyes", 9, "head"),
        ("mouth", 9, "head"),
    ]

    for svg_id, z_ord, parent in layer_order:
        mapping = svg_to_anatomical[svg_id]
        part_key = mapping["part"]
        if isinstance(part_key, list):
            boxes = [layers[k]["offset_in_refined"] for k in part_key]
            ref_box = [
                min(b[0] for b in boxes),
                min(b[1] for b in boxes),
                max(b[2] for b in boxes),
                max(b[3] for b in boxes),
            ]
            file_rel = [layers[k]["file"] for k in part_key]
        elif part_key in parts:
            src_info = parts[part_key]
            ref_box = src_info["crop_offset_in_refined"]
            file_rel = src_info["file"]
        else:
            src_info = layers[part_key]
            ref_box = src_info["offset_in_refined"]
            file_rel = src_info["file"]

        svg_box = _to_svg_coords(ref_box)
        orig_box = [
            orig_crop_offset[0] + ref_box[0],
            orig_crop_offset[1] + ref_box[1],
            orig_crop_offset[0] + ref_box[2],
            orig_crop_offset[1] + ref_box[3],
        ]
        body_parts_rig[svg_id] = {
            "group_id": svg_id,
            "source_file": file_rel,
            "anatomical_part": part_key,
            "anatomical_side": mapping["anatomical_side"],
            "viewer_side": mapping["viewer_side"],
            "parent": parent,
            "z_order": z_ord,
            "svg_bounds": svg_box,
            "refined_crop_offset": ref_box,
            "original_image_offset": orig_box,
            "pivot": svg_pivots.get(svg_id),
            "rotation_limits": rotation_limits.get(svg_id),
        }

    rig_json = {
        "character_id": "raju",
        "character_name": "Raju",
        "rig_type": "raster_puppet_in_svg",
        "experimental": True,
        "production_registered": False,
        "source": base_svg_path.relative_to(ROOT).as_posix(),
        "view_box": f"0 0 {VIEWBOX_WIDTH} {VIEWBOX_HEIGHT}",
        "dimensions": {
            "view_box": {"width": VIEWBOX_WIDTH, "height": VIEWBOX_HEIGHT},
            "refined": {"width": refined_w, "height": refined_h},
            "original": refine_meta["original_dimensions"],
            "character_offset_in_viewbox": {"x": CHAR_OFFSET_X, "y": CHAR_OFFSET_Y},
            "crop_offset_in_original": orig_crop_offset,
        },
        "ground_alignment": {"anchor_x": anchor_x, "ground_y": ground_y},
        "required_groups": list(REQUIRED_GROUPS),
        "coordinate_adapter": {
            "convention": "storytoon_viewer_relative_svg_ids",
            "note": (
                "StoryToon animation engines expect left_arm/left_leg on viewer left and "
                "right_arm/right_leg on viewer right. This adapter maps viewer-relative SVG "
                "groups explicitly to Raju's anatomical parts."
            ),
            "mapping": svg_to_anatomical,
        },
        "pivots": svg_pivots,
        "parent_child_relationships": parent_child_tree,
        "rotation_limits": rotation_limits,
        "body_parts": body_parts_rig,
        "supported_animations": [
            "idle",
            "blinking",
            "head_movement",
            "waving",
            "talking",
            "pointing",
            "walking",
            "jumping",
        ],
    }

    rig_json_path = rig_dir / "rig.json"
    rig_json_path.write_text(json.dumps(rig_json, indent=2), encoding="utf-8")

    rig_manifest = {
        "character_id": "raju",
        "rig_version": "0.1-experimental",
        "status": "experimental_rig_ready",
        "production_registered": False,
        "files": {
            "base_svg": base_svg_path.relative_to(ROOT).as_posix(),
            "rig_json": rig_json_path.relative_to(ROOT).as_posix(),
            "refined_full": refine_meta["refined_image"],
        },
        "required_groups_present": list(REQUIRED_GROUPS),
        "optional_groups_present": [
            "raju_body",
            "neck",
            "hair",
            "eyebrows",
            "left_eye",
            "right_eye",
            "left_hand",
            "right_hand",
            "left_shoe",
            "right_shoe",
        ],
        "facial_visemes": ["neutral", "closed", "open", "wide", "rounded", "narrow"],
        "reconstructed_regions": {
            part_name: info["reconstructed_regions"]
            for part_name, info in parts.items()
            if info["reconstructed_regions"]
        },
        "anatomical_to_viewer_mapping": svg_to_anatomical,
    }

    rig_manifest_path = rig_dir / "rig_manifest.json"
    rig_manifest_path.write_text(json.dumps(rig_manifest, indent=2), encoding="utf-8")
    return rig_json


class CustomCharacterRig:
    """Controllable SVG puppet rig for Raju matching StoryToon's CharacterRig API."""

    def __init__(self, character_dir: Path = DEFAULT_CHARACTER_DIR) -> None:
        self.character_dir = character_dir
        rig_json_path = character_dir / "rig" / "rig.json"
        if not rig_json_path.is_file():
            build_raju_rig(character_dir)

        self.metadata = json.loads(rig_json_path.read_text(encoding="utf-8"))
        self.source_svg = ROOT / self.metadata["source"]
        self.original_root = ET.parse(self.source_svg).getroot()
        self.reset()

    def reset(self) -> None:
        self.root = copy.deepcopy(self.original_root)
        self.groups = {
            el.get("id"): el
            for el in self.root.iter()
            if el.get("id")
        }

    def get_part(self, name: str) -> ET.Element:
        if name not in self.groups:
            raise ValueError(f"Unknown body part group: {name}")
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
        element = self.get_part(name)
        if pivot_x is None or pivot_y is None:
            default_pivot = self.metadata["pivots"].get(name, {"x": 0, "y": 0})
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
        clamped = max(0.04, min(1.0, float(openness)))
        is_closed = clamped <= 0.15
        pivot_y = self.metadata["pivots"]["eyes"]["y"]

        for eye_id in ("left_eye", "right_eye"):
            open_el = self.get_part(f"{eye_id}_open_img")
            closed_el = self.get_part(f"{eye_id}_closed_img")
            if is_closed:
                open_el.set("display", "none")
                closed_el.attrib.pop("display", None)
                self.get_part(eye_id).attrib.pop("transform", None)
            else:
                closed_el.set("display", "none")
                open_el.attrib.pop("display", None)
                eye_g = self.get_part(eye_id)
                eye_g.set(
                    "transform",
                    f"translate(0 {pivot_y}) scale(1 {clamped:.4f}) translate(0 {-pivot_y})",
                )

    def set_mouth_viseme(self, viseme: str) -> None:
        valid = ("neutral", "closed", "open", "wide", "rounded", "narrow")
        if viseme not in valid:
            raise ValueError(f"Unsupported viseme '{viseme}'; expected one of {valid}")
        for name in valid:
            el = self.get_part(f"mouth_{name}_img")
            if name == viseme:
                el.attrib.pop("display", None)
            else:
                el.set("display", "none")

    def save(self, destination: Path) -> Path:
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        ET.ElementTree(self.root).write(destination, encoding="utf-8", xml_declaration=True)
        ET.parse(destination)
        return destination


if __name__ == "__main__":
    rig_data = build_raju_rig()
    print(
        f"[OK] Built Raju SVG rig ({rig_data['view_box']}) | "
        f"Groups: {len(rig_data['body_parts'])} | "
        f"Animations: {len(rig_data['supported_animations'])}"
    )
