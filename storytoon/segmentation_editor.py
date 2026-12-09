"""Offline interactive HTML/CSS/JS segmentation and joint placement editor + CLI."""

from __future__ import annotations

import argparse
import base64
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image

from storytoon.character_workspace import (
    DEFAULT_CUSTOM_ROOT,
    compute_file_sha256,
    manifest_path_for,
    read_manifest,
    resolve_workspace_path,
    validate_character_id,
    write_manifest_atomic,
)
from storytoon.segmentation_schema import (
    OPTIONAL_HUMANOID_PARTS,
    REQUIRED_HUMANOID_PARTS,
    SegmentationValidationError,
    validate_segmentation_metadata,
)

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_PART_SPECS: list[dict[str, Any]] = [
    {"id": "head", "viewer_side": "center", "anatomical_side": "center", "parent": "neck", "z": 7, "color": "#2563eb"},
    {"id": "neck", "viewer_side": "center", "anatomical_side": "center", "parent": "torso", "z": 1, "color": "#0284c7"},
    {"id": "torso", "viewer_side": "center", "anatomical_side": "center", "parent": "character_body", "z": 5, "color": "#16a34a"},
    {"id": "ponytail", "viewer_side": "viewer_right", "anatomical_side": "anatomical_left", "parent": "head", "z": 6, "color": "#334155"},
    {"id": "left_arm", "viewer_side": "viewer_left", "anatomical_side": "anatomical_right", "parent": "torso", "z": 4, "color": "#ea580c"},
    {"id": "right_arm", "viewer_side": "viewer_right", "anatomical_side": "anatomical_left", "parent": "torso", "z": 4, "color": "#9333ea"},
    {"id": "left_hand", "viewer_side": "viewer_left", "anatomical_side": "anatomical_right", "parent": "left_arm", "z": 5, "color": "#f59e0b"},
    {"id": "right_hand", "viewer_side": "viewer_right", "anatomical_side": "anatomical_left", "parent": "right_arm", "z": 5, "color": "#a855f7"},
    {"id": "left_leg", "viewer_side": "viewer_left", "anatomical_side": "anatomical_right", "parent": "torso", "z": 2, "color": "#0d9488"},
    {"id": "right_leg", "viewer_side": "viewer_right", "anatomical_side": "anatomical_left", "parent": "torso", "z": 2, "color": "#db2777"},
    {"id": "left_shoe", "viewer_side": "viewer_left", "anatomical_side": "anatomical_right", "parent": "left_leg", "z": 3, "color": "#14b8a6"},
    {"id": "right_shoe", "viewer_side": "viewer_right", "anatomical_side": "anatomical_left", "parent": "right_leg", "z": 3, "color": "#ec4899"},
    {"id": "hair", "viewer_side": "center", "anatomical_side": "center", "parent": "head", "z": 8, "color": "#64748b"},
    {"id": "eyebrows", "viewer_side": "center", "anatomical_side": "center", "parent": "head", "z": 9, "color": "#475569"},
    {"id": "eyes", "viewer_side": "both", "anatomical_side": "both", "parent": "head", "z": 9, "color": "#0ea5e9"},
    {"id": "mouth", "viewer_side": "center", "anatomical_side": "center", "parent": "head", "z": 9, "color": "#e11d48"},
]

DEFAULT_JOINT_NAMES: list[str] = [
    "neck",
    "left_shoulder",
    "right_shoulder",
    "left_elbow",
    "right_elbow",
    "left_wrist",
    "right_wrist",
    "left_hip",
    "right_hip",
    "left_knee",
    "right_knee",
    "left_ankle",
    "right_ankle",
    "ground",
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_rel(path: Path, base: Path = ROOT) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _encode_png_uri(image_path: Path) -> str:
    raw = image_path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _build_initial_seed_json(
    *,
    character_id: str,
    source_image_path: Path,
    checksum: str,
    width: int,
    height: int,
    landmarks: dict[str, Any] | None,
    existing_seg: dict[str, Any] | None,
) -> dict[str, Any]:
    if existing_seg is not None:
        return existing_seg

    body_parts: dict[str, Any] = {}
    for spec in DEFAULT_PART_SPECS:
        pid = spec["id"]
        if pid in REQUIRED_HUMANOID_PARTS:
            body_parts[pid] = {
                "part_id": pid,
                "anatomical_side": spec["anatomical_side"],
                "viewer_side": spec["viewer_side"],
                "parent": spec["parent"],
                "layer_order": spec["z"],
                "coordinate_status": "estimated",
            }

    joints: dict[str, Any] = {}
    if landmarks and isinstance(landmarks.get("estimated_landmarks"), dict):
        lm = landmarks["estimated_landmarks"]
        mapping = {
            "neck": ("neck", "torso", "head"),
            "left_shoulder": ("viewer_left_shoulder", "torso", "left_arm"),
            "right_shoulder": ("viewer_right_shoulder", "torso", "right_arm"),
            "left_elbow": ("viewer_left_elbow", "left_arm", "left_arm"),
            "right_elbow": ("viewer_right_elbow", "right_arm", "right_arm"),
            "left_wrist": ("viewer_left_wrist", "left_arm", "left_hand"),
            "right_wrist": ("viewer_right_wrist", "right_arm", "right_hand"),
            "left_hip": ("viewer_left_hip", "torso", "left_leg"),
            "right_hip": ("viewer_right_hip", "torso", "right_leg"),
            "left_knee": ("viewer_left_knee", "left_leg", "left_leg"),
            "right_knee": ("viewer_right_knee", "right_leg", "right_leg"),
            "left_ankle": ("viewer_left_ankle", "left_leg", "left_shoe"),
            "right_ankle": ("viewer_right_ankle", "right_leg", "right_shoe"),
            "ground": ("ground", None, None),
        }
        for jname, (lm_key, p_part, c_part) in mapping.items():
            if lm_key in lm:
                joints[jname] = {
                    "x": lm[lm_key]["x"],
                    "y": lm[lm_key]["y"],
                    "parent_part": p_part,
                    "child_part": c_part,
                    "supported": True,
                    "coordinate_status": "estimated",
                }

    return {
        "schema_version": "1.0",
        "character_id": character_id,
        "source_image_path": _safe_rel(source_image_path),
        "source_image_checksum": checksum,
        "image_width": width,
        "image_height": height,
        "coordinate_system": {
            "origin": "top_left",
            "units": "pixels",
            "axis_y": "down",
            "space": "processed_transparent",
        },
        "anatomical_convention": {
            "viewer_left": "character_anatomical_right",
            "viewer_right": "character_anatomical_left",
        },
        "body_parts": body_parts,
        "joints": joints,
        "parent_child_relationships": {
            "character_body": ["torso"],
            "torso": ["neck", "left_arm", "right_arm", "left_leg", "right_leg"],
            "neck": ["head"],
            "left_arm": ["left_hand"],
            "right_arm": ["right_hand"],
            "left_leg": ["left_shoe"],
            "right_leg": ["right_shoe"],
        },
        "layer_order": [spec["id"] for spec in sorted(DEFAULT_PART_SPECS, key=lambda s: (s["z"], s["id"]))],
        "facial_feature_regions": {},
        "review_status": {
            "manually_reviewed": False,
            "reviewed_by": None,
            "reviewed_at": None,
            "review_notes": "Awaiting manual polygon and joint review in editor.",
        },
        "metadata_confidence": "estimated",
    }


def generate_segmentation_editor_html(
    character_id: str,
    *,
    image_path: Path | str | None = None,
    landmarks_path: Path | str | None = None,
    segmentation_path: Path | str | None = None,
    output_path: Path | str | None = None,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
) -> Path:
    """Build a self-contained offline HTML/CSS/JS segmentation & joint editor."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    ws = resolve_workspace_path(clean_id, custom_root=custom_root)

    if image_path is not None:
        src_img = Path(image_path)
    else:
        candidates = [
            ws / "processed" / "character_cropped.png",
            ws / "processed" / f"{clean_id}_cropped.png",
            ws / "processed" / "character_transparent.png",
            ws / "processed" / f"{clean_id}_transparent.png",
        ]
        src_img = next((p for p in candidates if p.is_file()), None)  # type: ignore[assignment]
        if src_img is None:
            raise FileNotFoundError(f"No transparent image found in {ws / 'processed'}")

    if not src_img.is_file():
        raise FileNotFoundError(f"Transparent character image not found: {src_img}")

    with Image.open(src_img) as im:
        width, height = im.size
    checksum = compute_file_sha256(src_img)
    img_data_uri = _encode_png_uri(src_img)

    landmarks_data: dict[str, Any] | None = None
    lm_candidate = Path(landmarks_path) if landmarks_path else (ws / "metadata" / "estimated_landmarks.json")
    if lm_candidate.is_file():
        landmarks_data = json.loads(lm_candidate.read_text(encoding="utf-8"))

    existing_seg: dict[str, Any] | None = None
    seg_candidate = Path(segmentation_path) if segmentation_path else (ws / "metadata" / "segmentation_reviewed.json")
    if seg_candidate.is_file():
        existing_seg = json.loads(seg_candidate.read_text(encoding="utf-8"))

    seed_doc = _build_initial_seed_json(
        character_id=clean_id,
        source_image_path=src_img,
        checksum=checksum,
        width=width,
        height=height,
        landmarks=landmarks_data,
        existing_seg=existing_seg,
    )

    out_html = Path(output_path) if output_path else (ws / "previews" / "segmentation_editor.html")
    out_html.parent.mkdir(parents=True, exist_ok=True)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>StoryToon Segmentation & Joint Editor — {clean_id}</title>
<style>
  * {{ box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, sans-serif; }}
  body {{ margin: 0; background: #0f172a; color: #e2e8f0; display: grid; grid-template-columns: 310px 1fr 330px; height: 100vh; overflow: hidden; }}
  aside {{ background: #1e293b; padding: 14px; overflow-y: auto; border-color: #334155; border-style: solid; border-width: 0; }}
  aside.left {{ border-right-width: 1px; }}
  aside.right {{ border-left-width: 1px; }}
  main {{ position: relative; display: flex; flex-direction: column; overflow: hidden; background: #0b1120; }}
  .toolbar {{ display: flex; flex-wrap: wrap; gap: 6px; padding: 8px 12px; background: #1e293b; border-bottom: 1px solid #334155; align-items: center; }}
  .viewport {{ flex: 1; overflow: auto; display: flex; align-items: center; justify-content: center; padding: 24px; position: relative; }}
  .canvas-wrap {{ position: relative; box-shadow: 0 12px 32px rgba(0,0,0,0.45);
                  background-image: linear-gradient(45deg, #cbd5e1 25%, transparent 25%),
                                    linear-gradient(-45deg, #cbd5e1 25%, transparent 25%),
                                    linear-gradient(45deg, transparent 75%, #cbd5e1 75%),
                                    linear-gradient(-45deg, transparent 75%, #cbd5e1 75%);
                  background-size: 20px 20px; background-position: 0 0, 0 10px, 10px -10px, -10px 0; background-color: #e2e8f0; }}
  canvas {{ display: block; cursor: crosshair; }}
  h2 {{ font-size: 15px; margin: 0 0 8px; color: #f8fafc; }}
  h3 {{ font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; color: #94a3b8; margin: 14px 0 6px; }}
  .note {{ font-size: 11px; color: #fca5a5; background: #450a0a; border: 1px solid #7f1d1d; padding: 6px 8px; border-radius: 6px; margin-bottom: 10px; }}
  button, select, input {{ background: #334155; color: #f8fafc; border: 1px solid #475569; border-radius: 5px; padding: 5px 8px; font-size: 12px; }}
  button {{ cursor: pointer; }}
  button.active {{ background: #2563eb; border-color: #3b82f6; }}
  button.danger {{ background: #7f1d1d; border-color: #991b1b; }}
  .part-list {{ display: flex; flex-direction: column; gap: 4px; }}
  .part-item {{ display: flex; align-items: center; justify-content: space-between; padding: 5px 7px; border-radius: 5px; background: #0f172a; border: 1px solid #334155; cursor: pointer; font-size: 12px; }}
  .part-item.active {{ border-color: #3b82f6; background: #1d4ed8; }}
  .swatch {{ width: 10px; height: 10px; border-radius: 2px; display: inline-block; margin-right: 6px; }}
  .badge {{ font-size: 10px; color: #cbd5e1; opacity: 0.85; }}
  .coord-bar {{ margin-left: auto; font-family: ui-monospace, Consolas, monospace; font-size: 12px; background: #0f172a; padding: 4px 8px; border-radius: 4px; border: 1px solid #334155; }}
  .preview-box {{ background: #0f172a; border: 1px solid #334155; border-radius: 6px; padding: 8px; text-align: center; }}
  .row {{ display: flex; gap: 6px; align-items: center; margin-bottom: 6px; flex-wrap: wrap; }}
  textarea {{ width: 100%; height: 110px; background: #0f172a; color: #cbd5e1; border: 1px solid #334155; border-radius: 5px; font-family: ui-monospace, Consolas, monospace; font-size: 10px; padding: 6px; }}
</style>
</head>
<body>
  <aside class="left">
    <h2>Body Parts ({clean_id})</h2>
    <div class="note">Semi-automated prep only: estimated landmarks are unapproved. Review polygons & joints carefully.</div>
    <div class="row">
      <button id="modeDraw" class="active">Draw Polygon</button>
      <button id="modeEdit">Edit Vertices</button>
      <button id="modeJoint">Place/Drag Joint</button>
    </div>
    <div class="row">
      <button id="finishPolyBtn">Close Polygon</button>
      <button id="deletePolyBtn" class="danger">Delete Poly</button>
    </div>
    <div class="row">
      <label style="font-size:12px;">Layer Z:</label>
      <input id="layerOrderInput" type="number" min="0" max="50" style="width:65px;" />
      <label style="font-size:12px;">Side:</label>
      <span id="sideLabel" class="badge">center</span>
    </div>
    <h3>Parts Catalog</h3>
    <div id="partList" class="part-list"></div>
    <h3>Joints</h3>
    <select id="jointSelect" style="width:100%; margin-bottom:6px;"></select>
  </aside>

  <main>
    <div class="toolbar">
      <button id="undoBtn">Undo</button>
      <button id="redoBtn">Redo</button>
      <button id="zoomOutBtn">-</button>
      <span id="zoomReadout" style="font-size:12px;">100%</span>
      <button id="zoomInBtn">+</button>
      <button id="zoomResetBtn">1:1</button>
      <label style="font-size:12px; display:flex; align-items:center; gap:4px;">Opacity
        <input id="opacitySlider" type="range" min="0.1" max="1.0" step="0.05" value="1.0" style="width:80px;" />
      </label>
      <button id="toggleEstBtn" class="active">Estimated Overlay</button>
      <button id="toggleLabelsBtn" class="active">Side Labels</button>
      <div id="coordReadout" class="coord-bar">Image XY: (0, 0) | {width}x{height}</div>
    </div>
    <div class="viewport">
      <div class="canvas-wrap" id="canvasWrap">
        <canvas id="editorCanvas" width="{width}" height="{height}"></canvas>
      </div>
    </div>
  </main>

  <aside class="right">
    <h2>Preview & JSON Export</h2>
    <h3>Selected Part Mask Preview</h3>
    <div class="preview-box">
      <canvas id="maskPreviewCanvas" width="220" height="220"></canvas>
      <div id="maskStats" class="badge" style="margin-top:4px;">No polygon drawn</div>
    </div>

    <h3>Review Sign-Off</h3>
    <div class="row">
      <label style="font-size:12px;"><input id="reviewedCheck" type="checkbox" /> Manually Reviewed</label>
    </div>
    <input id="reviewerInput" placeholder="Reviewer name" style="width:100%; margin-bottom:6px;" />

    <h3>Import / Export JSON</h3>
    <div class="row">
      <input id="importFileInput" type="file" accept=".json,application/json" style="width:100%;" />
    </div>
    <div class="row">
      <button id="exportJsonBtn" class="active">Download Reviewed JSON</button>
      <button id="refreshJsonBtn">Sync Textbox</button>
    </div>
    <textarea id="jsonBox" readonly></textarea>
  </aside>

<script>
const IMAGE_W = {width};
const IMAGE_H = {height};
const PART_SPECS = {json.dumps(DEFAULT_PART_SPECS)};
const JOINT_NAMES = {json.dumps(DEFAULT_JOINT_NAMES)};
const ESTIMATED = {json.dumps(landmarks_data or {})};
let segDoc = {json.dumps(seed_doc)};
const IMG_SRC = {json.dumps(img_data_uri)};

const canvas = document.getElementById('editorCanvas');
const ctx = canvas.getContext('2d');
const previewCanvas = document.getElementById('maskPreviewCanvas');
const pctx = previewCanvas.getContext('2d');

let charImg = new Image();
let mode = 'draw'; // 'draw' | 'edit' | 'joint'
let selectedPart = 'head';
let selectedJoint = 'neck';
let draftPoly = [];
let dragging = null; // {{type:'vertex'|'joint', idx:number, key:string}}
let zoom = 1.0;
let charOpacity = 1.0;
let showEstimated = true;
let showSideLabels = true;
let history = [];
let future = [];

function pushHistory() {{
  history.push(JSON.stringify(segDoc));
  if (history.length > 60) history.shift();
  future = [];
}}

function undo() {{
  if (!history.length) return;
  future.push(JSON.stringify(segDoc));
  segDoc = JSON.parse(history.pop());
  renderAll();
}}

function redo() {{
  if (!future.length) return;
  history.push(JSON.stringify(segDoc));
  segDoc = JSON.parse(future.pop());
  renderAll();
}}

function canvasToImageCoords(evt) {{
  const rect = canvas.getBoundingClientRect();
  const x = Math.round(((evt.clientX - rect.left) / rect.width) * IMAGE_W);
  const y = Math.round(((evt.clientY - rect.top) / rect.height) * IMAGE_H);
  return [
    Math.max(0, Math.min(IMAGE_W, x)),
    Math.max(0, Math.min(IMAGE_H, y))
  ];
}}

function specFor(pid) {{
  return PART_SPECS.find(p => p.id === pid) || {{ id: pid, viewer_side: 'center', anatomical_side: 'center', parent: 'torso', z: 5, color: '#38bdf8' }};
}}

function ensurePartEntry(pid) {{
  if (!segDoc.body_parts[pid]) {{
    const s = specFor(pid);
    segDoc.body_parts[pid] = {{
      part_id: pid,
      anatomical_side: s.anatomical_side,
      viewer_side: s.viewer_side,
      parent: s.parent,
      layer_order: s.z,
      coordinate_status: 'verified'
    }};
  }}
  return segDoc.body_parts[pid];
}}

function syncSideUI() {{
  const partList = document.getElementById('partList');
  partList.innerHTML = '';
  PART_SPECS.forEach(s => {{
    const entry = segDoc.body_parts[s.id];
    const hasPoly = entry && Array.isArray(entry.polygon) && entry.polygon.length >= 3;
    const div = document.createElement('div');
    div.className = 'part-item' + (selectedPart === s.id ? ' active' : '');
    div.innerHTML = `<span><span class="swatch" style="background:${{s.color}}"></span>${{s.id}}</span><span class="badge">${{s.viewer_side === 'center' ? 'center' : s.viewer_side.replace('viewer_','V-') + ' / ' + s.anatomical_side.replace('anatomical_','A-')}} ${{hasPoly ? '[ok]' : ''}}</span>`;
    div.onclick = () => {{ selectedPart = s.id; draftPoly = []; renderAll(); }};
    partList.appendChild(div);
  }});

  const selSpec = specFor(selectedPart);
  const curEntry = segDoc.body_parts[selectedPart];
  document.getElementById('layerOrderInput').value = curEntry ? curEntry.layer_order : selSpec.z;
  document.getElementById('sideLabel').textContent = `${{selSpec.viewer_side}} / ${{selSpec.anatomical_side}}`;
  document.getElementById('reviewedCheck').checked = Boolean(segDoc.review_status && segDoc.review_status.manually_reviewed);
  document.getElementById('reviewerInput').value = (segDoc.review_status && segDoc.review_status.reviewed_by) || '';
}}

function renderMaskPreview() {{
  pctx.clearRect(0, 0, previewCanvas.width, previewCanvas.height);
  const entry = segDoc.body_parts[selectedPart];
  const statsEl = document.getElementById('maskStats');
  if (!entry || !Array.isArray(entry.polygon) || entry.polygon.length < 3 || !charImg.complete) {{
    statsEl.textContent = 'No polygon drawn for ' + selectedPart;
    return;
  }}
  const poly = entry.polygon;
  const xs = poly.map(p => p[0]);
  const ys = poly.map(p => p[1]);
  const x0 = Math.max(0, Math.min(...xs));
  const y0 = Math.max(0, Math.min(...ys));
  const x1 = Math.min(IMAGE_W, Math.max(...xs));
  const y1 = Math.min(IMAGE_H, Math.max(...ys));
  const bw = Math.max(1, x1 - x0), bh = Math.max(1, y1 - y0);
  const scale = Math.min(200 / bw, 200 / bh);
  const dx = (previewCanvas.width - bw * scale) / 2;
  const dy = (previewCanvas.height - bh * scale) / 2;

  pctx.save();
  pctx.beginPath();
  poly.forEach((pt, idx) => {{
    const px = dx + (pt[0] - x0) * scale;
    const py = dy + (pt[1] - y0) * scale;
    if (idx === 0) pctx.moveTo(px, py); else pctx.lineTo(px, py);
  }});
  pctx.closePath();
  pctx.clip();
  pctx.drawImage(charImg, x0, y0, bw, bh, dx, dy, bw * scale, bh * scale);
  pctx.restore();
  statsEl.textContent = `${{selectedPart}}: bbox [${{x0}}, ${{y0}}, ${{x1}}, ${{y1}}] (${{bw}}x${{bh}} px)`;
}}

function renderCanvas() {{
  canvas.style.width = Math.round(IMAGE_W * zoom) + 'px';
  canvas.style.height = Math.round(IMAGE_H * zoom) + 'px';
  document.getElementById('zoomReadout').textContent = Math.round(zoom * 100) + '%';

  ctx.clearRect(0, 0, IMAGE_W, IMAGE_H);
  if (charImg.complete) {{
    ctx.save();
    ctx.globalAlpha = charOpacity;
    ctx.drawImage(charImg, 0, 0, IMAGE_W, IMAGE_H);
    ctx.restore();
  }}

  if (showSideLabels) {{
    ctx.fillStyle = 'rgba(15, 23, 42, 0.78)';
    ctx.fillRect(6, 6, 175, 20);
    ctx.fillRect(IMAGE_W - 181, 6, 175, 20);
    ctx.fillStyle = '#f8fafc';
    ctx.font = '11px system-ui, sans-serif';
    ctx.fillText('Viewer Left = Anatomical Right', 12, 20);
    ctx.fillText('Viewer Right = Anatomical Left', IMAGE_W - 175, 20);
  }}

  if (showEstimated && ESTIMATED && ESTIMATED.estimated_landmarks) {{
    Object.entries(ESTIMATED.estimated_landmarks).forEach(([k, pt]) => {{
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 4, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(34, 211, 238, 0.75)';
      ctx.fill();
      ctx.strokeStyle = '#0e7490';
      ctx.stroke();
    }});
  }}

  Object.values(segDoc.body_parts).forEach(part => {{
    if (!Array.isArray(part.polygon) || part.polygon.length < 3) return;
    const s = specFor(part.part_id);
    ctx.save();
    ctx.beginPath();
    part.polygon.forEach((pt, idx) => idx === 0 ? ctx.moveTo(pt[0], pt[1]) : ctx.lineTo(pt[0], pt[1]));
    ctx.closePath();
    ctx.fillStyle = s.color + '33';
    ctx.fill();
    ctx.lineWidth = part.part_id === selectedPart ? 2.5 : 1.5;
    ctx.strokeStyle = s.color;
    ctx.stroke();
    if (part.part_id === selectedPart) {{
      part.polygon.forEach(pt => {{
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(pt[0] - 3, pt[1] - 3, 6, 6);
        ctx.strokeRect(pt[0] - 3, pt[1] - 3, 6, 6);
      }});
    }}
    ctx.restore();
  }});

  if (draftPoly.length > 0) {{
    const s = specFor(selectedPart);
    ctx.save();
    ctx.beginPath();
    draftPoly.forEach((pt, idx) => idx === 0 ? ctx.moveTo(pt[0], pt[1]) : ctx.lineTo(pt[0], pt[1]));
    ctx.strokeStyle = s.color;
    ctx.setLineDash([4, 3]);
    ctx.lineWidth = 2;
    ctx.stroke();
    draftPoly.forEach(pt => {{
      ctx.fillStyle = '#facc15';
      ctx.beginPath();
      ctx.arc(pt[0], pt[1], 4, 0, Math.PI * 2);
      ctx.fill();
    }});
    ctx.restore();
  }}

  Object.entries(segDoc.joints || {{}}).forEach(([jid, pt]) => {{
    ctx.save();
    ctx.beginPath();
    ctx.arc(pt.x, pt.y, jid === selectedJoint ? 6 : 4, 0, Math.PI * 2);
    ctx.fillStyle = jid === selectedJoint ? '#ef4444' : '#f97316';
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = '#ffffff';
    ctx.stroke();
    ctx.fillStyle = '#0f172a';
    ctx.font = '10px monospace';
    ctx.fillText(jid, pt.x + 7, pt.y - 3);
    ctx.restore();
  }});
}}

function buildExportJson() {{
  const ordered = Object.values(segDoc.body_parts)
    .sort((a, b) => (a.layer_order || 0) - (b.layer_order || 0) || a.part_id.localeCompare(b.part_id))
    .map(p => p.part_id);
  segDoc.layer_order = ordered;
  Object.values(segDoc.body_parts).forEach(part => {{
    if (Array.isArray(part.polygon) && part.polygon.length >= 3) {{
      const xs = part.polygon.map(p => p[0]);
      const ys = part.polygon.map(p => p[1]);
      part.crop_bbox = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
    }}
  }});
  return JSON.stringify(segDoc, null, 2);
}}

function renderAll() {{
  syncSideUI();
  renderCanvas();
  renderMaskPreview();
  document.getElementById('jsonBox').value = buildExportJson();
}}

canvas.addEventListener('mousedown', (evt) => {{
  const [ix, iy] = canvasToImageCoords(evt);
  if (mode === 'draw') {{
    if (draftPoly.length >= 3) {{
      const [fx, fy] = draftPoly[0];
      if (Math.hypot(ix - fx, iy - fy) < 8) {{
        pushHistory();
        const entry = ensurePartEntry(selectedPart);
        entry.polygon = draftPoly.slice();
        entry.coordinate_status = 'verified';
        draftPoly = [];
        renderAll();
        return;
      }}
    }}
    draftPoly.push([ix, iy]);
    renderCanvas();
  }} else if (mode === 'edit') {{
    const entry = segDoc.body_parts[selectedPart];
    if (entry && Array.isArray(entry.polygon)) {{
      const idx = entry.polygon.findIndex(pt => Math.hypot(pt[0] - ix, pt[1] - iy) <= 8);
      if (idx >= 0) {{
        pushHistory();
        dragging = {{ type: 'vertex', idx }};
      }}
    }}
  }} else if (mode === 'joint') {{
    const nearJoint = Object.entries(segDoc.joints || {{}}).find(([k, j]) => Math.hypot(j.x - ix, j.y - iy) <= 8);
    pushHistory();
    if (nearJoint) {{
      selectedJoint = nearJoint[0];
      document.getElementById('jointSelect').value = selectedJoint;
      dragging = {{ type: 'joint', key: selectedJoint }};
    }} else {{
      if (!segDoc.joints[selectedJoint]) {{
        segDoc.joints[selectedJoint] = {{ x: ix, y: iy, parent_part: 'torso', child_part: null, supported: true, coordinate_status: 'verified' }};
      }} else {{
        segDoc.joints[selectedJoint].x = ix;
        segDoc.joints[selectedJoint].y = iy;
        segDoc.joints[selectedJoint].coordinate_status = 'verified';
      }}
      dragging = {{ type: 'joint', key: selectedJoint }};
      renderAll();
    }}
  }}
}});

canvas.addEventListener('mousemove', (evt) => {{
  const [ix, iy] = canvasToImageCoords(evt);
  document.getElementById('coordReadout').textContent = `Image XY: (${{ix}}, ${{iy}}) | ${{IMAGE_W}}x${{IMAGE_H}}`;
  if (!dragging) return;
  if (dragging.type === 'vertex') {{
    const entry = segDoc.body_parts[selectedPart];
    entry.polygon[dragging.idx] = [ix, iy];
    entry.coordinate_status = 'verified';
    renderAll();
  }} else if (dragging.type === 'joint') {{
    segDoc.joints[dragging.key].x = ix;
    segDoc.joints[dragging.key].y = iy;
    segDoc.joints[dragging.key].coordinate_status = 'verified';
    renderAll();
  }}
}});

window.addEventListener('mouseup', () => {{ dragging = null; }});

function setMode(nextMode) {{
  mode = nextMode;
  document.getElementById('modeDraw').classList.toggle('active', mode === 'draw');
  document.getElementById('modeEdit').classList.toggle('active', mode === 'edit');
  document.getElementById('modeJoint').classList.toggle('active', mode === 'joint');
}}

document.getElementById('modeDraw').onclick = () => setMode('draw');
document.getElementById('modeEdit').onclick = () => setMode('edit');
document.getElementById('modeJoint').onclick = () => setMode('joint');
document.getElementById('finishPolyBtn').onclick = () => {{
  if (draftPoly.length >= 3) {{
    pushHistory();
    const entry = ensurePartEntry(selectedPart);
    entry.polygon = draftPoly.slice();
    entry.coordinate_status = 'verified';
    draftPoly = [];
    renderAll();
  }}
}};
document.getElementById('deletePolyBtn').onclick = () => {{
  draftPoly = [];
  if (segDoc.body_parts[selectedPart]) {{
    pushHistory();
    delete segDoc.body_parts[selectedPart].polygon;
    delete segDoc.body_parts[selectedPart].crop_bbox;
  }}
  renderAll();
}};
document.getElementById('layerOrderInput').onchange = (e) => {{
  pushHistory();
  ensurePartEntry(selectedPart).layer_order = parseInt(e.target.value || '0', 10);
  renderAll();
}};
document.getElementById('undoBtn').onclick = undo;
document.getElementById('redoBtn').onclick = redo;
document.getElementById('zoomInBtn').onclick = () => {{ zoom = Math.min(4.0, +(zoom + 0.25).toFixed(2)); renderCanvas(); }};
document.getElementById('zoomOutBtn').onclick = () => {{ zoom = Math.max(0.25, +(zoom - 0.25).toFixed(2)); renderCanvas(); }};
document.getElementById('zoomResetBtn').onclick = () => {{ zoom = 1.0; renderCanvas(); }};
document.getElementById('opacitySlider').oninput = (e) => {{ charOpacity = parseFloat(e.target.value); renderCanvas(); }};
document.getElementById('toggleEstBtn').onclick = (e) => {{ showEstimated = !showEstimated; e.target.classList.toggle('active', showEstimated); renderCanvas(); }};
document.getElementById('toggleLabelsBtn').onclick = (e) => {{ showSideLabels = !showSideLabels; e.target.classList.toggle('active', showSideLabels); renderCanvas(); }};
document.getElementById('reviewedCheck').onchange = (e) => {{
  pushHistory();
  segDoc.review_status.manually_reviewed = e.target.checked;
  segDoc.review_status.reviewed_at = e.target.checked ? new Date().toISOString() : null;
  segDoc.metadata_confidence = e.target.checked ? 'verified' : 'partially_reviewed';
  renderAll();
}};
document.getElementById('reviewerInput').onchange = (e) => {{
  segDoc.review_status.reviewed_by = e.target.value.trim() || null;
  renderAll();
}};
document.getElementById('refreshJsonBtn').onclick = renderAll;
document.getElementById('exportJsonBtn').onclick = () => {{
  const blob = new Blob([buildExportJson()], {{ type: 'application/json' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = '{clean_id}_segmentation_reviewed.json';
  a.click();
}};
document.getElementById('importFileInput').onchange = (e) => {{
  const file = e.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {{
    try {{
      pushHistory();
      segDoc = JSON.parse(reader.result);
      draftPoly = [];
      renderAll();
    }} catch (err) {{
      alert('Invalid JSON file: ' + err.message);
    }}
  }};
  reader.readAsText(file);
}};

const jSel = document.getElementById('jointSelect');
JOINT_NAMES.forEach(j => {{
  const opt = document.createElement('option');
  opt.value = j; opt.textContent = j;
  jSel.appendChild(opt);
}});
jSel.onchange = (e) => {{ selectedJoint = e.target.value; renderCanvas(); }};

charImg.onload = renderAll;
charImg.src = IMG_SRC;
</script>
</body>
</html>
"""
    out_html.write_text(html, encoding="utf-8")
    return out_html


def import_reviewed_segmentation(
    character_id: str,
    json_path: Path | str,
    *,
    custom_root: Path = DEFAULT_CUSTOM_ROOT,
    require_reviewed: bool = True,
) -> dict[str, Any]:
    """Validate an exported segmentation JSON and save it into the character workspace."""
    clean_id = validate_character_id(character_id, allow_production_check=True)
    src = Path(json_path)
    if not src.is_file():
        raise FileNotFoundError(f"Reviewed segmentation JSON not found: {src}")

    data = json.loads(src.read_text(encoding="utf-8"))
    if data.get("character_id") != clean_id:
        raise SegmentationValidationError(
            f"JSON character_id ({data.get('character_id')!r}) does not match {clean_id!r}"
        )

    validate_segmentation_metadata(
        data,
        check_asset_files=True,
        base_root=ROOT,
        require_all_required_parts=True,
        require_reviewed=require_reviewed,
        raise_on_error=True,
    )

    dest = resolve_workspace_path(clean_id, "metadata", "segmentation_reviewed.json", custom_root=custom_root)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(data, indent=2), encoding="utf-8")

    manifest_file = manifest_path_for(clean_id, custom_root=custom_root)
    if manifest_file.is_file():
        manifest = read_manifest(clean_id, custom_root=custom_root)
        manifest["segmentation_status"] = "reviewed"
        manifest["reviewed_segmentation_path"] = _safe_rel(dest)
        manifest["updated_at"] = _now_iso()
        write_manifest_atomic(clean_id, manifest, custom_root=custom_root)

    return {
        "character_id": clean_id,
        "saved_path": _safe_rel(dest),
        "manually_reviewed": bool(data["review_status"]["manually_reviewed"]),
        "parts_count": len(data["body_parts"]),
        "joints_count": len(data["joints"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="StoryToon segmentation editor & reviewed JSON importer.")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="Generate offline HTML segmentation editor for a character.")
    gen.add_argument("--character-id", required=True)
    gen.add_argument("--custom-root", type=Path, default=DEFAULT_CUSTOM_ROOT)
    gen.add_argument("--output", type=Path, default=None)

    imp = sub.add_parser("import", help="Validate and import reviewed segmentation JSON.")
    imp.add_argument("--character-id", required=True)
    imp.add_argument("--json", dest="json_path", required=True, type=Path)
    imp.add_argument("--custom-root", type=Path, default=DEFAULT_CUSTOM_ROOT)
    imp.add_argument("--allow-unreviewed", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            out = generate_segmentation_editor_html(
                args.character_id,
                custom_root=args.custom_root,
                output_path=args.output,
            )
            print(json.dumps({"editor_html": _safe_rel(out)}, indent=2))
            return 0
        if args.command == "import":
            res = import_reviewed_segmentation(
                args.character_id,
                args.json_path,
                custom_root=args.custom_root,
                require_reviewed=not args.allow_unreviewed,
            )
            print(json.dumps(res, indent=2))
            return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
