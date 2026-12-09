"""Render 1920x1080 background PNG previews, character integration checks, and interactive HTML gallery."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from storytoon.animal_rig import AnimalCharacterRig
from storytoon.background_animation import load_background, swap_flower_state
from storytoon.character_placement import compute_character_placement

ROOT = Path(__file__).resolve().parent.parent
THEME_DIR = ROOT / "assets" / "themes" / "panchatantra"
BG_DIR = THEME_DIR / "backgrounds"
CHARS_DIR = THEME_DIR / "characters"
PREVIEWS_DIR = THEME_DIR / "previews"

BACKGROUND_IDS: tuple[str, ...] = (
    "enchanted_forest_clearing",
    "forest_riverbank",
    "forest_pathway",
    "chikki_flower_garden",
)


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def _load_font(size: int = 15) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _compose_scene_svg_markup(
    bg_root: ET.Element,
    bg_meta: dict[str, Any],
    *,
    include_characters: bool = False,
) -> str:
    """Compose a single 1920x1080 SVG (optionally embedding Gajju & Chikki at exact ground anchors)."""
    scene = copy.deepcopy(bg_root)
    if include_characters:
        svg_ns = "http://www.w3.org/2000/svg"
        char_layer = ET.Element(f"{{{svg_ns}}}g", {"id": "stage_characters"})

        placements = [
            ("gajju_elephant", compute_character_placement(bg_meta, "gajju_elephant", slot="left")),
            ("chikki_squirrel", compute_character_placement(bg_meta, "chikki_squirrel", slot="right")),
        ]
        for cid, pl in placements:
            rig = AnimalCharacterRig(CHARS_DIR / cid)
            c_root = rig.root
            inner = ET.Element(
                f"{{{svg_ns}}}g",
                {
                    "id": f"placed_{cid}",
                    "transform": f"translate({pl['draw_x']} {pl['draw_y']}) scale({pl['svg_scale']})",
                },
            )
            # Copy defs + child groups cleanly
            for child in list(c_root):
                inner.append(copy.deepcopy(child))
            char_layer.append(inner)

        # Insert characters cleanly BEFORE lighting & foreground layers for atmospheric integration
        fg_idx = None
        for idx, ch in enumerate(list(scene)):
            if ch.get("id") in ("lighting", "foreground"):
                fg_idx = idx
                break
        if fg_idx is not None:
            scene.insert(fg_idx, char_layer)
        else:
            scene.append(char_layer)

    return _strip_xml_decl(ET.tostring(scene, encoding="unicode"))


def render_all_background_previews() -> dict[str, Any]:
    """Render 1920x1080 PNG previews, character integration PNGs, comparison sheet, and HTML gallery."""
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    rendered_bg_pngs: dict[str, str] = {}
    integration_pngs: dict[str, str] = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)

        def _snap_1080p(svg_markup: str, dst: Path) -> None:
            html = f"""<!DOCTYPE html><html><body style="margin:0;padding:0;overflow:hidden;background:#000;">
            <div id="box" style="width:1920px;height:1080px;">{svg_markup}</div>
            <style>#box svg{{width:100%;height:100%;display:block;}}</style>
            </body></html>"""
            page.set_content(html, wait_until="load")
            page.locator("#box").screenshot(path=str(dst))

        for bid in BACKGROUND_IDS:
            bg_root, bg_meta = load_background(bid)
            prev_png = BG_DIR / bid / "preview.png"
            _snap_1080p(_compose_scene_svg_markup(bg_root, bg_meta, include_characters=False), prev_png)
            rendered_bg_pngs[bid] = prev_png.relative_to(ROOT).as_posix()

            int_png = PREVIEWS_DIR / f"integration_{bid}.png"
            _snap_1080p(_compose_scene_svg_markup(bg_root, bg_meta, include_characters=True), int_png)
            integration_pngs[bid] = int_png.relative_to(ROOT).as_posix()

        # Also render damaged vs restored flower garden verification sheet
        fg_root, fg_meta = load_background("chikki_flower_garden")
        dmg_root = swap_flower_state(copy.deepcopy(fg_root), fg_meta, "damaged")
        res_root = swap_flower_state(copy.deepcopy(fg_root), fg_meta, "restored")
        tmp_dmg = PREVIEWS_DIR / "_tmp_fg_dmg.png"
        tmp_res = PREVIEWS_DIR / "_tmp_fg_res.png"
        _snap_1080p(_compose_scene_svg_markup(dmg_root, fg_meta, include_characters=True), tmp_dmg)
        _snap_1080p(_compose_scene_svg_markup(res_root, fg_meta, include_characters=True), tmp_res)

        browser.close()

    # Build 2x2 Comparison Sheet from Full HD preview PNGs
    tw, th = 640, 360
    pad, gap, hdr, lbl_h = 24, 18, 56, 28
    cw = pad * 2 + tw * 2 + gap
    ch = hdr + th * 2 + lbl_h * 2 + gap + pad
    sheet = Image.new("RGBA", (cw, ch), (241, 245, 249, 255))
    draw = ImageDraw.Draw(sheet)
    draw.text((pad, 14), "PANCHATANTRA PHASE 2B — 4 LAYERED 1920x1080 CARTOON BACKGROUNDS", fill=(15, 23, 42, 255), font=_load_font(18))

    for idx, bid in enumerate(BACKGROUND_IDS):
        with Image.open(ROOT / rendered_bg_pngs[bid]) as im:
            thumb = im.convert("RGBA").resize((tw, th), Image.Resampling.LANCZOS)
        r, c = divmod(idx, 2)
        x = pad + c * (tw + gap)
        y = hdr + r * (th + lbl_h + gap)
        sheet.alpha_composite(thumb, (x, y))
        draw.rectangle([x, y, x + tw - 1, y + th - 1], outline=(100, 116, 139, 255), width=2)
        _, meta = load_background(bid)
        draw.text((x + 6, y + th + 6), f"{bid} — {meta['display_name']} (ground_y={meta['ground_anchors']['default_y']})", fill=(30, 41, 59, 255), font=_load_font(13))

    comp_path = PREVIEWS_DIR / "background_comparison_sheet.png"
    sheet.save(comp_path, format="PNG")

    # Build damaged vs restored flower garden comparison PNG
    f_sheet = Image.new("RGBA", (pad * 2 + tw * 2 + gap, hdr + th + lbl_h + pad), (248, 250, 252, 255))
    fdraw = ImageDraw.Draw(f_sheet)
    fdraw.text((pad, 14), "BG04 EDITABLE FLOWER LAYER STATES (Damaged vs Restored Without Rebuilding BG)", fill=(15, 23, 42, 255), font=_load_font(17))
    for i, (tmp_p, lbl) in enumerate(((tmp_dmg, "State: flowers_damaged.svg"), (tmp_res, "State: flowers_restored.svg"))):
        with Image.open(tmp_p) as im:
            t = im.convert("RGBA").resize((tw, th), Image.Resampling.LANCZOS)
        x = pad + i * (tw + gap)
        f_sheet.alpha_composite(t, (x, hdr))
        fdraw.rectangle([x, hdr, x + tw - 1, hdr + th - 1], outline=(100, 116, 139, 255), width=2)
        fdraw.text((x + 6, hdr + th + 6), lbl, fill=(30, 41, 59, 255), font=_load_font(13))
        tmp_p.unlink(missing_ok=True)
    fl_states_path = PREVIEWS_DIR / "flower_garden_states.png"
    f_sheet.save(fl_states_path, format="PNG")

    gallery_path = build_background_design_gallery()
    return {
        "previews": rendered_bg_pngs,
        "integration_previews": integration_pngs,
        "comparison_sheet": comp_path.relative_to(ROOT).as_posix(),
        "flower_garden_states": fl_states_path.relative_to(ROOT).as_posix(),
        "background_design_gallery": gallery_path.relative_to(ROOT).as_posix(),
    }


def build_background_design_gallery() -> Path:
    """Create interactive assets/themes/panchatantra/previews/background_design_gallery.html."""
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    bg_payload: dict[str, Any] = {}
    for bid in BACKGROUND_IDS:
        root, meta = load_background(bid)
        variants_svg: dict[str, str] = {}
        for st_name, rel_p in meta.get("editable_assets", {}).get("states", {}).items():
            vp = ROOT / rel_p
            if vp.is_file():
                variants_svg[st_name] = _strip_xml_decl(ET.tostring(ET.parse(vp).getroot(), encoding="unicode"))
        bg_payload[bid] = {
            "metadata": meta,
            "svg": _strip_xml_decl(ET.tostring(root, encoding="unicode")),
            "flower_variants": variants_svg,
        }

    chars_payload: dict[str, Any] = {}
    for cid in ("gajju_elephant", "chikki_squirrel"):
        rig = AnimalCharacterRig(CHARS_DIR / cid)
        chars_payload[cid] = {
            "metadata": rig.metadata,
            "svg": _strip_xml_decl(rig.source_svg.read_text(encoding="utf-8")),
        }

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Panchatantra Phase 2B — Layered Background Design Gallery</title>
  <style>
    :root {{ --bg:#0f172a; --card:#1e293b; --border:#334155; --text:#f8fafc; --muted:#94a3b8; --accent:#38bdf8; --warn:#fbbf24; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:system-ui,-apple-system,Segoe UI,sans-serif; background:var(--bg); color:var(--text); padding:18px; }}
    .wrap {{ max-width:1420px; margin:0 auto; }}
    h1 {{ margin:0 0 6px; font-size:21px; }}
    .sub {{ color:var(--muted); font-size:13px; margin-bottom:14px; }}
    .pill {{ display:inline-block; padding:3px 10px; border-radius:999px; font-size:11px; font-weight:700; margin-right:8px; background:rgba(251,191,36,0.16); color:var(--warn); border:1px solid rgba(251,191,36,0.35); }}
    .layout {{ display:grid; grid-template-columns:345px 1fr; gap:16px; align-items:start; }}
    @media (max-width:1020px) {{ .layout {{ grid-template-columns:1fr; }} }}
    .panel {{ background:var(--card); border:1px solid var(--border); border-radius:14px; padding:14px; font-size:12px; }}
    label {{ display:block; color:var(--muted); margin:8px 0 3px; font-weight:600; }}
    select, input[type="range"] {{ width:100%; padding:6px; border-radius:8px; border:1px solid var(--border); background:#0b1220; color:var(--text); font-size:12px; }}
    .row {{ display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-top:6px; }}
    .row label {{ margin:0; display:flex; align-items:center; gap:5px; color:var(--text); font-weight:500; cursor:pointer; }}
    button {{ padding:8px 12px; border-radius:8px; border:1px solid var(--border); background:#0284c7; color:#fff; font-weight:600; cursor:pointer; font-size:12px; }}
    .stage-frame {{ position:relative; width:100%; aspect-ratio:16/9; border-radius:12px; overflow:hidden; border:2px solid var(--border); background:#000; }}
    .stage-frame svg#sceneCanvas {{ width:100%; height:100%; display:block; }}
    .hud {{ display:flex; justify-content:space-between; background:#0f172a; padding:8px 12px; border-radius:10px; margin-top:10px; font-size:12px; color:#cbd5e1; border:1px solid var(--border); }}
    .layers-grid {{ display:grid; grid-template-columns:repeat(2, 1fr); gap:5px; margin-top:6px; }}
  </style>
</head>
<body>
<div class="wrap">
  <h1>Panchatantra Phase 2B — Premium 1920×1080 Background Review Gallery</h1>
  <div class="sub">
    <span class="pill">APPROVAL GATE: PENDING VISUAL REVIEW</span>
    Inspect layered 16:9 environments, ground anchors, perspective character scaling, lighting presets, camera zoom/pan, and subtle environmental motion.
  </div>

  <div class="layout">
    <div class="panel">
      <label for="bgSel">Background Environment</label>
      <select id="bgSel">
        <option value="enchanted_forest_clearing">BG01 — Enchanted Forest Clearing</option>
        <option value="forest_riverbank">BG02 — Forest Riverbank</option>
        <option value="forest_pathway">BG03 — Forest Pathway</option>
        <option value="chikki_flower_garden">BG04 — Chikki's Flower Garden</option>
      </select>

      <div id="flowerStateBox" style="display:none;">
        <label for="flowerStateSel">Flower Garden Layer State</label>
        <select id="flowerStateSel">
          <option value="healthy">Healthy Garden (Base)</option>
          <option value="damaged">Damaged Flower Beds</option>
          <option value="restored">Restored Blooming Garden</option>
        </select>
      </div>

      <label>Character Placement &amp; Visibility</label>
      <div class="row">
        <label><input type="checkbox" id="showChars" checked /> Show Characters</label>
        <label><input type="checkbox" id="showGajju" checked /> Gajju</label>
        <label><input type="checkbox" id="showChikki" checked /> Chikki</label>
      </div>

      <label for="posPreset">Character Blocking Preset</label>
      <select id="posPreset">
        <option value="split">Gajju Left / Chikki Right (Conversation)</option>
        <option value="center_pair">Center Pair</option>
        <option value="swap">Chikki Left / Gajju Right</option>
      </select>

      <label for="charScale">Character Scale: <span id="charScaleLbl">1.00x</span></label>
      <input id="charScale" type="range" min="0.72" max="1.18" step="0.02" value="1.00" />

      <label for="gajjuXOffset">Gajju Horizontal Offset: <span id="gajjuXLbl">0 px</span></label>
      <input id="gajjuXOffset" type="range" min="-240" max="240" step="10" value="0" />

      <label for="lightPreset">Lighting Preset</label>
      <select id="lightPreset">
        <option value="morning">Morning Sunlight</option>
        <option value="day" selected>Bright Day</option>
        <option value="sunset">Golden Sunset</option>
      </select>

      <label for="lightIntensity">Lighting Intensity: <span id="lightIntLbl">1.00</span></label>
      <input id="lightIntensity" type="range" min="0.3" max="1.4" step="0.05" value="1.00" />

      <label for="camZoom">Camera Zoom: <span id="camZoomLbl">1.00x</span></label>
      <input id="camZoom" type="range" min="1.00" max="1.35" step="0.02" value="1.00" />

      <label for="camPanX">Camera Pan X: <span id="camPanXLbl">0 px</span></label>
      <input id="camPanX" type="range" min="-140" max="140" step="10" value="0" />

      <label for="camPanY">Camera Pan Y: <span id="camPanYLbl">0 px</span></label>
      <input id="camPanY" type="range" min="-80" max="80" step="5" value="0" />

      <div class="row" style="margin-top:10px;">
        <label><input type="checkbox" id="envAnimOn" checked /> Environmental Animations</label>
      </div>
      <label for="envAnimInt">Animation Intensity: <span id="envAnimLbl">1.00</span></label>
      <input id="envAnimInt" type="range" min="0" max="1.5" step="0.1" value="1.0" />

      <label>SVG Layer Visibility</label>
      <div id="layerChecks" class="layers-grid"></div>

      <div class="row" style="margin-top:12px;">
        <button id="fsBtn" type="button">Fullscreen Stage</button>
      </div>
    </div>

    <div>
      <div id="stageFrame" class="stage-frame">
        <svg id="sceneCanvas" viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg"></svg>
      </div>
      <div class="hud">
        <span id="hudInfo">Background: enchanted_forest_clearing | 1920×1080</span>
        <span id="hudGround">Ground Anchor Y: 935 px</span>
      </div>
    </div>
  </div>
</div>

<script>
const BACKGROUNDS = {json.dumps(bg_payload)};
const CHARS = {json.dumps(chars_payload)};
const SVG_NS = "http://www.w3.org/2000/svg";

const bgSel = document.getElementById("bgSel");
const flowerStateBox = document.getElementById("flowerStateBox");
const flowerStateSel = document.getElementById("flowerStateSel");
const showChars = document.getElementById("showChars");
const showGajju = document.getElementById("showGajju");
const showChikki = document.getElementById("showChikki");
const posPreset = document.getElementById("posPreset");
const charScale = document.getElementById("charScale");
const gajjuXOffset = document.getElementById("gajjuXOffset");
const lightPreset = document.getElementById("lightPreset");
const lightIntensity = document.getElementById("lightIntensity");
const camZoom = document.getElementById("camZoom");
const camPanX = document.getElementById("camPanX");
const camPanY = document.getElementById("camPanY");
const envAnimOn = document.getElementById("envAnimOn");
const envAnimInt = document.getElementById("envAnimInt");
const layerChecks = document.getElementById("layerChecks");
const sceneCanvas = document.getElementById("sceneCanvas");
const hudInfo = document.getElementById("hudInfo");
const hudGround = document.getElementById("hudGround");

let layerVisibility = {{}};

function buildScene() {{
  const bid = bgSel.value;
  const entry = BACKGROUNDS[bid];
  const meta = entry.metadata;
  flowerStateBox.style.display = bid === "chikki_flower_garden" ? "block" : "none";

  const parser = new DOMParser();
  const bgDoc = parser.parseFromString(entry.svg, "image/svg+xml");
  const bgSvg = bgDoc.documentElement;

  sceneCanvas.innerHTML = "";
  const camWrap = document.createElementNS(SVG_NS, "g");
  camWrap.setAttribute("id", "camera_viewport_group");
  Array.from(bgSvg.children).forEach(ch => camWrap.appendChild(document.importNode(ch, true)));
  sceneCanvas.appendChild(camWrap);

  // Swap flower bed state if BG04 variant selected
  if (bid === "chikki_flower_garden" && entry.flower_variants && entry.flower_variants[flowerStateSel.value]) {{
    const fDoc = parser.parseFromString(entry.flower_variants[flowerStateSel.value], "image/svg+xml");
    const newF = fDoc.getElementById("flowers");
    const oldF = camWrap.querySelector("#flowers");
    if (newF && oldF) {{
      oldF.innerHTML = "";
      Array.from(newF.children).forEach(c => oldF.appendChild(document.importNode(c, true)));
    }}
  }}

  // Build layer checkboxes for current background
  layerChecks.innerHTML = "";
  meta.layers.forEach(lid => {{
    if (layerVisibility[lid] === undefined) layerVisibility[lid] = true;
    const lbl = document.createElement("label");
    lbl.style.fontWeight = "400";
    lbl.style.color = "#e2e8f0";
    lbl.style.margin = "0";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = layerVisibility[lid];
    cb.addEventListener("change", () => {{
      layerVisibility[lid] = cb.checked;
      applyStaticControls();
    }});
    lbl.appendChild(cb);
    lbl.appendChild(document.createTextNode(" " + lid));
    layerChecks.appendChild(lbl);
  }});

  // Mount character container before lighting / foreground
  const charLayer = document.createElementNS(SVG_NS, "g");
  charLayer.setAttribute("id", "stage_characters");
  const fgOrLight = camWrap.querySelector("#lighting") || camWrap.querySelector("#foreground");
  if (fgOrLight) camWrap.insertBefore(charLayer, fgOrLight);
  else camWrap.appendChild(charLayer);

  ["gajju_elephant", "chikki_squirrel"].forEach(cid => {{
    const cDoc = parser.parseFromString(CHARS[cid].svg, "image/svg+xml");
    const cg = document.createElementNS(SVG_NS, "g");
    cg.setAttribute("id", "placed_" + cid);
    Array.from(cDoc.documentElement.children).forEach(ch => cg.appendChild(document.importNode(ch, true)));
    charLayer.appendChild(cg);
  }});

  hudInfo.textContent = `Background: ${{bid}} (${{meta.display_name}}) | 1920×1080`;
  hudGround.textContent = `Ground Y: ${{meta.ground_anchors.default_y}} px | Walkable X: [${{meta.walkable_area.x_min}}, ${{meta.walkable_area.x_max}}]`;
  applyStaticControls();
}}

function placeChar(cid, slotKey, xOff, scMult) {{
  const meta = BACKGROUNDS[bgSel.value].metadata;
  const zone = meta.placement_zones[slotKey] || meta.placement_zones.center;
  const wa = meta.walkable_area;
  const rig = CHARS[cid].metadata;
  const scCfg = meta.character_scaling[cid];
  const baseH = scCfg ? scCfg.base_stage_height_px : rig.target_stage_height_px;
  const gx = Math.max(wa.x_min, Math.min(wa.x_max, zone.x + xOff));
  const gy = zone.y;
  const svgScale = (baseH * scMult * (zone.perspective_scale || 1.0)) / rig.canvas_size.height;
  const dx = gx - rig.ground_alignment.anchor_x * svgScale;
  const dy = gy - rig.ground_alignment.ground_y * svgScale;
  const el = sceneCanvas.querySelector("#placed_" + cid);
  if (el) el.setAttribute("transform", `translate(${{dx.toFixed(1)}} ${{dy.toFixed(1)}}) scale(${{svgScale.toFixed(4)}})`);
}}

function applyStaticControls() {{
  const meta = BACKGROUNDS[bgSel.value].metadata;
  const camWrap = sceneCanvas.querySelector("#camera_viewport_group");
  if (!camWrap) return;

  meta.layers.forEach(lid => {{
    const el = camWrap.querySelector("#" + CSS.escape(lid));
    if (el) el.style.display = layerVisibility[lid] === false ? "none" : "";
  }});

  const sc = parseFloat(charScale.value);
  const gOff = parseFloat(gajjuXOffset.value);
  document.getElementById("charScaleLbl").textContent = sc.toFixed(2) + "x";
  document.getElementById("gajjuXLbl").textContent = gOff + " px";

  const chLayer = camWrap.querySelector("#stage_characters");
  if (chLayer) chLayer.style.display = showChars.checked ? "" : "none";
  const gEl = camWrap.querySelector("#placed_gajju_elephant");
  const cEl = camWrap.querySelector("#placed_chikki_squirrel");
  if (gEl) gEl.style.display = showGajju.checked ? "" : "none";
  if (cEl) cEl.style.display = showChikki.checked ? "" : "none";

  if (posPreset.value === "split") {{
    placeChar("gajju_elephant", "left", gOff, sc);
    placeChar("chikki_squirrel", "right", 0, sc);
  }} else if (posPreset.value === "center_pair") {{
    placeChar("gajju_elephant", "center", -130 + gOff, sc);
    placeChar("chikki_squirrel", "center", 210, sc);
  }} else {{
    placeChar("chikki_squirrel", "left", 0, sc);
    placeChar("gajju_elephant", "right", gOff, sc);
  }}

  // Lighting preset
  const lp = meta.lighting_presets[lightPreset.value] || meta.lighting_presets.day;
  const lInt = parseFloat(lightIntensity.value);
  document.getElementById("lightIntLbl").textContent = lInt.toFixed(2);
  const skyOv = camWrap.querySelector("#sky_tint_overlay");
  const ambOv = camWrap.querySelector("#lighting_ambient_overlay");
  if (skyOv) {{
    skyOv.setAttribute("fill", lp.sky_tint);
    skyOv.setAttribute("opacity", Math.min(0.65, lp.sky_tint_opacity * lInt).toFixed(3));
  }}
  if (ambOv) {{
    ambOv.setAttribute("fill", lp.ambient_tint);
    ambOv.setAttribute("opacity", Math.min(0.50, lp.ambient_opacity * lInt).toFixed(3));
  }}

  // Camera zoom & pan clamped cleanly
  const z = parseFloat(camZoom.value);
  const px = parseFloat(camPanX.value);
  const py = parseFloat(camPanY.value);
  document.getElementById("camZoomLbl").textContent = z.toFixed(2) + "x";
  document.getElementById("camPanXLbl").textContent = px + " px";
  document.getElementById("camPanYLbl").textContent = py + " px";
  camWrap.setAttribute("transform", `translate(960 540) translate(${{-px}} ${{-py}}) scale(${{z}}) translate(-960 -540)`);
}}

function animateEnv(ts) {{
  const meta = BACKGROUNDS[bgSel.value].metadata;
  const camWrap = sceneCanvas.querySelector("#camera_viewport_group");
  if (camWrap && meta.environmental_animations) {{
    const on = envAnimOn.checked;
    const inten = parseFloat(envAnimInt.value);
    document.getElementById("envAnimLbl").textContent = inten.toFixed(2);
    const t = ts / 1000;
    for (const [k, spec] of Object.entries(meta.environmental_animations)) {{
      const el = camWrap.querySelector("#" + CSS.escape(spec.target_id));
      if (!el) continue;
      if (!on || inten === 0) {{
        el.removeAttribute("transform");
        el.removeAttribute("opacity");
        continue;
      }}
      const phase = 2 * Math.PI * (t / (spec.period_s || 8));
      const trs = [];
      if (spec.max_dx) trs.push(`translate(${{(Math.sin(phase) * spec.max_dx * inten).toFixed(2)}} 0)`);
      if (spec.max_deg) {{
        const pv = spec.pivot || [960, 540];
        trs.push(`rotate(${{(Math.sin(phase) * spec.max_deg * inten).toFixed(2)}} ${{pv[0]}} ${{pv[1]}})`);
      }}
      if (trs.length) el.setAttribute("transform", trs.join(" "));
      if (spec.min_opacity !== undefined && spec.max_opacity !== undefined) {{
        const w = 0.5 + 0.5 * Math.sin(phase);
        const op = spec.min_opacity + (spec.max_opacity - spec.min_opacity) * w;
        el.setAttribute("opacity", op.toFixed(3));
      }}
    }}
  }}
  requestAnimationFrame(animateEnv);
}}

[bgSel, flowerStateSel].forEach(el => el.addEventListener("change", buildScene));
[showChars, showGajju, showChikki, posPreset, charScale, gajjuXOffset, lightPreset, lightIntensity, camZoom, camPanX, camPanY, envAnimOn, envAnimInt]
  .forEach(el => el.addEventListener("input", applyStaticControls));

document.getElementById("fsBtn").addEventListener("click", () => {{
  const el = document.getElementById("stageFrame");
  if (document.fullscreenElement) document.exitFullscreen();
  else if (el.requestFullscreen) el.requestFullscreen();
}});

buildScene();
requestAnimationFrame(animateEnv);
</script>
</body>
</html>"""

    out = PREVIEWS_DIR / "background_design_gallery.html"
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    print(json.dumps(render_all_background_previews(), indent=2))
