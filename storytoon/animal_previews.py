"""Render Playwright Chromium character design previews and design gallery for Panchatantra."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from storytoon.animal_rig import AnimalCharacterRig
from storytoon.character_analyzer import create_checkerboard

ROOT = Path(__file__).resolve().parent.parent
THEME_DIR = ROOT / "assets" / "themes" / "panchatantra"
CHARS_DIR = THEME_DIR / "characters"
PREVIEWS_DIR = THEME_DIR / "previews"


def _strip_xml_decl(svg_text: str) -> str:
    return re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()


def _load_font(size: int = 13) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def render_svg_to_png(svg_path: Path, width: int, height: int, output_png: Path) -> Path:
    """Rasterize an SVG at exact pixel dimensions with transparent background via Chromium."""
    svg_markup = _strip_xml_decl(svg_path.read_text(encoding="utf-8"))
    html_doc = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8" />
<style>
  html, body {{ margin: 0; padding: 0; background: transparent; overflow: hidden; }}
  #box {{ width: {width}px; height: {height}px; }}
  #box svg {{ width: 100%; height: 100%; display: block; }}
</style></head>
<body><div id="box">{svg_markup}</div></body></html>"""

    output_png.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.set_content(html_doc, wait_until="load")
        page.locator("#box").screenshot(path=str(output_png), omit_background=True)
        browser.close()
    return output_png


def _build_three_bg_preview(
    rgba_img: Image.Image,
    title: str,
    subtitle: str,
    output_path: Path,
) -> Path:
    w, h = rgba_img.size
    thumb_h = 480
    thumb_w = max(320, int(round(w * (thumb_h / max(1, h)))))
    scaled = rgba_img.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)

    pad, gap, hdr, lbl_h = 20, 18, 54, 28
    canvas_w = pad * 2 + thumb_w * 3 + gap * 2
    canvas_h = hdr + thumb_h + lbl_h + pad
    sheet = Image.new("RGBA", (canvas_w, canvas_h), (241, 245, 249, 255))
    draw = ImageDraw.Draw(sheet)
    font_t = _load_font(15)
    font_s = _load_font(12)

    draw.text((pad, 10), title, fill=(15, 23, 42, 255), font=font_t)
    draw.text((pad, 30), subtitle, fill=(71, 85, 105, 255), font=font_s)

    modes = [
        ("Pure White (#FFFFFF)", Image.new("RGBA", (thumb_w, thumb_h), (255, 255, 255, 255))),
        ("Dark Slate (#1E293B)", Image.new("RGBA", (thumb_w, thumb_h), (30, 41, 59, 255))),
        ("Transparent Checkerboard", create_checkerboard(thumb_w, thumb_h, square_size=14)),
    ]
    for idx, (lbl, bg) in enumerate(modes):
        x = pad + idx * (thumb_w + gap)
        y = hdr
        sheet.alpha_composite(bg, (x, y))
        sheet.alpha_composite(scaled, (x, y))
        draw.rectangle([x, y, x + thumb_w - 1, y + thumb_h - 1], outline=(148, 163, 184, 255), width=1)
        draw.text((x + 4, y + thumb_h + 6), lbl, fill=(30, 41, 59, 255), font=font_s)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, format="PNG")
    return output_path


def generate_design_previews() -> dict[str, str]:
    """Generate PNG inspection previews and interactive HTML character design gallery."""
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    gajju_rig = AnimalCharacterRig(CHARS_DIR / "gajju_elephant")
    chikki_rig = AnimalCharacterRig(CHARS_DIR / "chikki_squirrel")

    tmp_gajju = PREVIEWS_DIR / "_tmp_gajju_base.png"
    tmp_chikki = PREVIEWS_DIR / "_tmp_chikki_base.png"
    render_svg_to_png(
        gajju_rig.source_svg,
        int(gajju_rig.metadata["canvas_size"]["width"]),
        int(gajju_rig.metadata["canvas_size"]["height"]),
        tmp_gajju,
    )
    render_svg_to_png(
        chikki_rig.source_svg,
        int(chikki_rig.metadata["canvas_size"]["width"]),
        int(chikki_rig.metadata["canvas_size"]["height"]),
        tmp_chikki,
    )

    with Image.open(tmp_gajju) as gim, Image.open(tmp_chikki) as cim:
        g_rgba = gim.convert("RGBA")
        c_rgba = cim.convert("RGBA")

    g_prev = _build_three_bg_preview(
        g_rgba,
        "GAJJU THE YOUNG INDIAN ELEPHANT (gajju_elephant)",
        f"SVG {gajju_rig.metadata['canvas_size']['width']}x{gajju_rig.metadata['canvas_size']['height']} | Three-quarter right quadruped rig | White, Dark, Checkerboard check",
        PREVIEWS_DIR / "gajju_character_preview.png",
    )
    c_prev = _build_three_bg_preview(
        c_rgba,
        "CHIKKI THE INDIAN PALM SQUIRREL (chikki_squirrel)",
        f"SVG {chikki_rig.metadata['canvas_size']['width']}x{chikki_rig.metadata['canvas_size']['height']} | Three-quarter right small-mammal rig | White, Dark, Checkerboard check",
        PREVIEWS_DIR / "chikki_character_preview.png",
    )

    # Style comparison (normalized equal display height for line/shading comparison)
    pad, gap, hdr, box_h = 24, 24, 54, 460
    gw = int(round(g_rgba.size[0] * (box_h / g_rgba.size[1])))
    cw = int(round(c_rgba.size[0] * (box_h / c_rgba.size[1])))
    st_w = pad * 2 + gw + cw + gap
    st_h = hdr + box_h + 36
    style_sheet = Image.new("RGBA", (st_w, st_h), (248, 250, 252, 255))
    sdraw = ImageDraw.Draw(style_sheet)
    sdraw.text((pad, 10), "PANCHATANTRA STYLE CONSISTENCY CHECK (Line Weight, Palette & Highlights)", fill=(15, 23, 42, 255), font=_load_font(15))
    sdraw.text((pad, 30), "Theme: panchatantra_enchanted_forest_v1 | Warm #2B2118 outlines, soft gradients, consistent eye catchlights", fill=(71, 85, 105, 255), font=_load_font(12))

    style_sheet.alpha_composite(create_checkerboard(gw, box_h, square_size=14), (pad, hdr))
    style_sheet.alpha_composite(g_rgba.resize((gw, box_h), Image.Resampling.LANCZOS), (pad, hdr))
    style_sheet.alpha_composite(create_checkerboard(cw, box_h, square_size=14), (pad + gw + gap, hdr))
    style_sheet.alpha_composite(c_rgba.resize((cw, box_h), Image.Resampling.LANCZOS), (pad + gw + gap, hdr))
    sdraw.text((pad, hdr + box_h + 8), "Gajju (Normalized Height)", fill=(30, 41, 59, 255), font=_load_font(12))
    sdraw.text((pad + gw + gap, hdr + box_h + 8), "Chikki (Normalized Height)", fill=(30, 41, 59, 255), font=_load_font(12))
    style_path = PREVIEWS_DIR / "character_style_comparison.png"
    style_sheet.save(style_path, format="PNG")

    # 1920x1080 Relative Scale Comparison on ground_y = 950 (rendered at 1280x720 preview resolution preserving 16:9)
    scale_w, scale_h = 1280, 720
    ratio = scale_w / 1920.0
    ground_y = int(round(950 * ratio))
    scale_canvas = Image.new("RGBA", (scale_w, scale_h), (236, 245, 236, 255))
    sc_draw = ImageDraw.Draw(scale_canvas)
    sc_draw.rectangle([0, ground_y, scale_w, scale_h], fill=(208, 224, 198, 255))
    sc_draw.line([(0, ground_y), (scale_w, ground_y)], fill=(42, 118, 79, 220), width=2)
    sc_draw.text((24, 16), "PANCHATANTRA 16:9 RELATIVE SCALE CHECK (ground_y = 950 / 1080 px)", fill=(15, 23, 42, 255), font=_load_font(16))
    sc_draw.text((24, 40), "Gajju ~700 px stage height vs Chikki ~270 px stage height — natural elephant-to-squirrel proportion", fill=(51, 65, 85, 255), font=_load_font(13))

    # Scale Gajju & Chikki proportionally to target_stage_height_px relative to ground_y inside viewBox
    def _paste_at_ground(target_rig: AnimalCharacterRig, img: Image.Image, center_x_1920: int) -> None:
        meta = target_rig.metadata
        target_h = float(meta.get("target_stage_height_px", 500)) * ratio
        # Measure visible character height ratio in viewBox
        alpha_box = img.getchannel("A").getbbox()
        vis_h_px = max(1, (alpha_box[3] - alpha_box[1]) if alpha_box else img.size[1])
        factor = target_h / vis_h_px
        nw = max(1, int(round(img.size[0] * factor)))
        nh = max(1, int(round(img.size[1] * factor)))
        resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
        gy_in_vb = float(meta["ground_alignment"]["ground_y"]) * factor
        anchor_x_in_vb = float(meta["ground_alignment"]["anchor_x"]) * factor
        dest_x = int(round(center_x_1920 * ratio - anchor_x_in_vb))
        dest_y = int(round(ground_y - gy_in_vb))
        scale_canvas.alpha_composite(resized, (dest_x, dest_y))

    _paste_at_ground(gajju_rig, g_rgba, 650)
    _paste_at_ground(chikki_rig, c_rgba, 1290)
    scale_path = PREVIEWS_DIR / "character_scale_comparison.png"
    scale_canvas.save(scale_path, format="PNG")

    # Interactive HTML character design gallery
    gajju_svg_inline = _strip_xml_decl(gajju_rig.source_svg.read_text(encoding="utf-8"))
    chikki_svg_inline = _strip_xml_decl(chikki_rig.source_svg.read_text(encoding="utf-8"))
    gallery_html_path = PREVIEWS_DIR / "character_design_gallery.html"
    gallery_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Panchatantra Phase 2A — Character Design Gallery</title>
<style>
  * {{ box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, sans-serif; }}
  body {{ margin: 0; background: #0f172a; color: #f8fafc; padding: 24px; }}
  h1 {{ margin: 0 0 4px; font-size: 22px; }}
  .sub {{ color: #94a3b8; font-size: 13px; margin-bottom: 16px; }}
  .bar {{ display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-bottom: 18px; }}
  button {{ background: #334155; color: #f8fafc; border: 1px solid #475569; padding: 6px 12px; border-radius: 6px; cursor: pointer; }}
  button.active {{ background: #2563eb; border-color: #3b82f6; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 20px; }}
  .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 16px; }}
  .stage {{ height: 420px; border-radius: 10px; display: flex; align-items: center; justify-content: center; padding: 12px;
            background-image: linear-gradient(45deg, #cbd5e1 25%, transparent 25%),
                              linear-gradient(-45deg, #cbd5e1 25%, transparent 25%),
                              linear-gradient(45deg, transparent 75%, #cbd5e1 75%),
                              linear-gradient(-45deg, transparent 75%, #cbd5e1 75%);
            background-size: 20px 20px; background-position: 0 0, 0 10px, 10px -10px, -10px 0; background-color: #e2e8f0; }}
  .stage.white {{ background: #ffffff; }}
  .stage.dark {{ background: #1e293b; }}
  .stage svg {{ max-width: 100%; max-height: 100%; }}
  .meta {{ font-size: 12px; color: #cbd5e1; margin-top: 10px; line-height: 1.5; }}
</style>
</head>
<body>
  <h1>Panchatantra Phase 2A — Character Design Gallery</h1>
  <div class="sub">Theme: panchatantra_enchanted_forest_v1 | Review Status: Pending Visual Review</div>
  <div class="bar">
    <button id="bgChecker" class="active">Checkerboard</button>
    <button id="bgWhite">Pure White</button>
    <button id="bgDark">Dark Slate</button>
  </div>
  <div class="grid">
    <div class="card">
      <h3>Gajju the Young Indian Elephant (gajju_elephant)</h3>
      <div class="stage" id="stageGajju">{gajju_svg_inline}</div>
      <div class="meta">Category: Quadruped (3-segment trunk, 4 legs, floppy ears, tail) | ViewBox: 760x720 | Stage Target Height: 700px</div>
    </div>
    <div class="card">
      <h3>Chikki the Indian Palm Squirrel (chikki_squirrel)</h3>
      <div class="stage" id="stageChikki">{chikki_svg_inline}</div>
      <div class="meta">Category: Small Mammal (striped back, 2-segment fluffy tail, forelegs+paws, hindlegs) | ViewBox: 520x560 | Stage Target Height: 270px</div>
    </div>
  </div>
<script>
['Checker','White','Dark'].forEach(mode => {{
  document.getElementById('bg' + mode).onclick = () => {{
    const cls = mode === 'Checker' ? 'stage' : 'stage ' + mode.toLowerCase();
    document.getElementById('stageGajju').className = cls;
    document.getElementById('stageChikki').className = cls;
    ['Checker','White','Dark'].forEach(k => document.getElementById('bg' + k).classList.toggle('active', k === mode));
  }};
}});
</script>
</body>
</html>
"""
    gallery_html_path.write_text(gallery_html, encoding="utf-8")

    tmp_gajju.unlink(missing_ok=True)
    tmp_chikki.unlink(missing_ok=True)

    return {
        "gajju_character_preview": g_prev.relative_to(ROOT).as_posix(),
        "chikki_character_preview": c_prev.relative_to(ROOT).as_posix(),
        "character_style_comparison": style_path.relative_to(ROOT).as_posix(),
        "character_scale_comparison": scale_path.relative_to(ROOT).as_posix(),
        "character_design_gallery": gallery_html_path.relative_to(ROOT).as_posix(),
    }


if __name__ == "__main__":
    print(json.dumps(generate_design_previews(), indent=2))
