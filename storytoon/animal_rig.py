"""Reusable SVG animal puppet rig controller driven by rig.json metadata."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from storytoon.animal_rig_schema import validate_animal_rig_metadata

ROOT = Path(__file__).resolve().parent.parent
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


class AnimalCharacterRig:
    """Data-driven hierarchical SVG puppet rig for quadruped and small-mammal characters."""

    def __init__(self, character_dir: Path | str, base_root: Path = ROOT) -> None:
        self.character_dir = Path(character_dir)
        self.base_root = Path(base_root)
        rig_json_path = self.character_dir / "rig.json"
        if not rig_json_path.is_file():
            raise FileNotFoundError(f"Animal rig.json not found: {rig_json_path}")

        self.metadata: dict[str, Any] = json.loads(rig_json_path.read_text(encoding="utf-8"))
        validate_animal_rig_metadata(
            self.metadata,
            check_svg_file=True,
            base_root=self.base_root,
            raise_on_error=True,
        )

        src = Path(self.metadata["source"])
        self.source_svg = src if src.is_absolute() else (self.base_root / src)
        self.original_root = ET.parse(self.source_svg).getroot()
        self.body_wrapper_id = self.metadata["body_wrapper_id"]
        self.reset()

    def reset(self) -> None:
        """Restore puppet DOM to its clean neutral base pose."""
        self.root = copy.deepcopy(self.original_root)
        self.groups = {el.get("id"): el for el in self.root.iter() if el.get("id")}

    def has_part(self, name: str) -> bool:
        return name in self.groups

    def get_part(self, name: str) -> ET.Element:
        if name not in self.groups:
            raise ValueError(f"{self.metadata['character_id']}: unknown SVG group {name!r}")
        return self.groups[name]

    def transform_part(
        self,
        name: str,
        *,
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
            pv = self.metadata["joint_pivots"].get(name) or self.metadata["ground_alignment"]
            pivot_x = float(pv.get("x", pv.get("anchor_x", 0.0))) if pivot_x is None else pivot_x
            pivot_y = float(pv.get("y", pv.get("ground_y", 0.0))) if pivot_y is None else pivot_y

        transform = (
            f"translate({translate_x} {translate_y}) "
            f"rotate({rotation} {pivot_x} {pivot_y}) "
            f"translate({pivot_x} {pivot_y}) "
            f"scale({scale_x} {scale_y}) "
            f"translate({-pivot_x} {-pivot_y})"
        )
        element.set("transform", transform)

    def set_eye_openness(self, openness: float) -> None:
        """Scale eye groups cleanly around character-specific blink pivot Y."""
        clamped = max(0.05, min(1.0, float(openness)))
        blink_y = float(self.metadata["eye_config"]["blink_pivot_y"])
        for eye_id in ("left_eye", "right_eye"):
            if eye_id not in self.groups:
                continue
            if abs(clamped - 1.0) < 1e-4:
                self.groups[eye_id].attrib.pop("transform", None)
            else:
                self.groups[eye_id].set(
                    "transform",
                    f"translate(0 {blink_y}) scale(1 {clamped:.4f}) translate(0 {-blink_y})",
                )

    def set_mouth_viseme(self, viseme: str) -> None:
        """Apply a mouth viseme cleanly via character-specific `mouth_config`."""
        from storytoon.animal_expressions import apply_mouth_viseme_to_svg_root

        apply_mouth_viseme_to_svg_root(self.root, self.metadata, viseme)

    def save(self, destination: Path | str) -> Path:
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        ET.ElementTree(self.root).write(dest, encoding="utf-8", xml_declaration=True)
        ET.parse(dest)
        return dest

    def to_unicode(self) -> str:
        return ET.tostring(self.root, encoding="unicode")
