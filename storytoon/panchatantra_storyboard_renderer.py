"""1920x1080 static storyboard preview and contact sheet renderer for Phase 3."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from storytoon.background_animation import load_background
from storytoon.panchatantra_env_assets import render_env_asset_svg
from storytoon.panchatantra_prop_assets import get_prop_definition, load_prop_svg

ROOT_DIR = Path(__file__).resolve().parent.parent
PLAN_DIR = ROOT_DIR / "output" / "panchatantra" / "the_elephant_who_forgot_his_strength"
CHARS_DIR = ROOT_DIR / "assets" / "themes" / "panchatantra" / "characters"


def _strip_svg_root(svg_text: str, prefix: str = "") -> str:
    txt = re.sub(r"<\?xml[^>]*\?>", "", svg_text, count=1).strip()
    start = txt.find("<svg")
    if start == -1:
        return txt
    open_end = txt.find(">", start)
    close_idx = txt.rfind("</svg>")
    inner = txt[open_end + 1 : close_idx]
    if prefix:
        inner = inner.replace('id="', f'id="{prefix}').replace("url(#", f"url(#{prefix}").replace('href="#', f'href="#{prefix}')
    return inner


def _build_scene_svg(sc: dict[str, Any]) -> str:
    bg_id = sc["background_asset_id"]
    bg_root, bg_meta = load_background(bg_id)
    import xml.etree.ElementTree as ET

    # Apply lighting preset
    lp = bg_meta["lighting_presets"].get(sc["lighting_preset"], bg_meta["lighting_presets"]["day"])
    sky_ov = bg_root.find(".//*[@id='sky_tint_overlay']")
    amb_ov = bg_root.find(".//*[@id='lighting_ambient_overlay']")
    if sky_ov is not None:
        sky_ov.set("fill", lp["sky_tint"])
        sky_ov.set("opacity", str(lp["sky_tint_opacity"]))
    if amb_ov is not None:
        amb_ov.set("fill", lp["ambient_tint"])
        amb_ov.set("opacity", str(lp["ambient_opacity"]))

    # If Chikki's flower garden uses a damaged/restored plant prop state, update #flowers layer cleanly
    bg_xml = _strip_svg_root(ET.tostring(bg_root, encoding="unicode"), prefix=f"bg_{sc['scene_id']}_")

    # Determine dominant expression for each character in this scene
    char_expr: dict[str, str] = {}
    for dl in sc.get("dialogue_sequence", []):
        spk = dl.get("speaker_id")
        if spk in ("gajju_elephant", "chikki_squirrel") and spk not in char_expr:
            char_expr[spk] = dl.get("emotion", "neutral")
    dom_emo = sc.get("emotion_metadata", {}).get("dominant_emotion", "neutral")

    char_nodes: list[str] = []
    for cp in sc.get("character_positions", []):
        cid = cp["character_id"]
        emo = char_expr.get(cid, dom_emo)
        expr_path = CHARS_DIR / cid / "expressions" / f"{emo}.svg"
        if not expr_path.is_file():
            expr_path = CHARS_DIR / cid / "base.svg"
        raw_char = expr_path.read_text(encoding="utf-8")
        char_inner = _strip_svg_root(raw_char, prefix=f"ch_{cid}_{sc['scene_id']}_")
        dx = cp["draw_x"]
        dy = cp["draw_y"]
        sc_f = cp["svg_scale"]
        char_nodes.append(
            f'<g id="sb_char_{cid}" transform="translate({dx:.2f} {dy:.2f}) scale({sc_f:.4f})">{char_inner}</g>'
        )

    prop_nodes: list[str] = []
    for p_idx, pr in enumerate(sc.get("props", [])):
        pid = pr["prop_id"]
        st = pr.get("state") or "normal"
        try:
            p_meta = get_prop_definition(pid)
            if st not in p_meta["states"]:
                st = p_meta["default_state"]
            raw_prop = load_prop_svg(pid, st)
        except Exception:
            continue
        anchor = p_meta["hold_anchor"] if pr.get("mode") == "attached_to_joint" else p_meta["ground_anchor"]
        prop_inner = _strip_svg_root(raw_prop, prefix=f"pr_{p_idx}_{sc['scene_id']}_")
        prop_nodes.append(
            f'<g id="sb_prop_{pid}_{p_idx}" transform="translate({pr["x"]:.1f} {pr["y"]:.1f}) scale({pr["scale"]:.3f}) translate({-anchor["x"]} {-anchor["y"]})">{prop_inner}</g>'
        )

    env_nodes: list[str] = []
    env_spots = [(1460, 410), (500, 360), (960, 520)]
    for e_idx, eid in enumerate(sc.get("environmental_effects", [])[:3]):
        ex, ey = env_spots[e_idx % len(env_spots)]
        env_svg = render_env_asset_svg(eid)
        env_inner = _strip_svg_root(env_svg, prefix=f"env_{e_idx}_{sc['scene_id']}_")
        env_nodes.append(
            f'<g transform="translate({ex} {ey}) scale(0.95)">{env_inner}</g>'
        )

    cam = sc.get("camera_instructions", {})
    zoom = float(cam.get("zoom", 1.0))
    cam_transform = (
        f' transform="translate(960 540) scale({zoom:.3f}) translate(-960 -540)"'
        if abs(zoom - 1.0) > 0.01
        else ""
    )

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">'
        f'<g id="camera_rig"{cam_transform}>'
        f"{bg_xml}"
        f'{"".join(char_nodes)}'
        f'{"".join(prop_nodes)}'
        f'{"".join(env_nodes)}'
        "</g>"
        "</svg>"
    )


def render_storyboards_for_plan(
    *,
    plan_path: Path | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Render 1920x1080 PNGs for every scene plus a combined contact sheet."""
    p_path = plan_path or (PLAN_DIR / "scene_plan_en.json")
    o_dir = output_dir or PLAN_DIR
    sb_dir = o_dir / "storyboard"
    sb_dir.mkdir(parents=True, exist_ok=True)

    plan = json.loads(p_path.read_text(encoding="utf-8"))
    scenes = plan["scenes"]
    rendered_files: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)

        for sc in scenes:
            sid = sc["scene_id"]
            svg_markup = _build_scene_svg(sc)
            cam = sc.get("camera_instructions", {})
            first_line = sc["dialogue_sequence"][0]["text"] if sc.get("dialogue_sequence") else sc["narrative_purpose"]
            header_txt = (
                f"Scene {sc['scene_number']}: {sc['scene_title']} | "
                f"BG: {sc['background_asset_id']} ({sc['lighting_preset']}) | "
                f"Shot: {cam.get('shot', 'wide')} ({cam.get('zoom', 1.0)}x) | "
                f"Est: {sc['estimated_duration_seconds']}s [PLANNING PREVIEW]"
            )
            page_html = (
                "<!doctype html><html><body style='margin:0;overflow:hidden;background:#0f172a;font-family:Segoe UI,sans-serif;'>"
                f"<div style='position:relative;width:1920px;height:1080px;'>{svg_markup}"
                "<div style='position:absolute;top:18px;left:28px;right:28px;background:rgba(15,23,42,0.78);"
                "color:#f8fafc;padding:10px 18px;border-radius:10px;font-size:21px;font-weight:700;"
                "display:flex;justify-content:space-between;border:1px solid rgba(255,255,255,0.18);'>"
                f"<span>{html.escape(header_txt)}</span>"
                f"<span style='color:#fbbf24;'>{html.escape(sc.get('music_mood') or '')}</span></div>"
                "<div style='position:absolute;left:50%;transform:translateX(-50%);bottom:28px;max-width:82%;"
                "background:rgba(20,24,31,0.82);color:#fffdf7;padding:12px 26px;border-radius:12px;"
                "font-size:32px;line-height:1.35;text-align:center;'>"
                f"{html.escape(first_line)}</div></div></body></html>"
            )
            page.set_content(page_html)
            out_png = sb_dir / f"{sid}.png"
            page.screenshot(path=str(out_png))
            rendered_files.append(str(out_png.relative_to(ROOT_DIR)).replace("\\", "/"))

        # Contact sheet (2 columns x 5 rows, base64-embedded so Chromium renders cleanly)
        import base64

        cards = []
        for idx, sc in enumerate(scenes):
            b64 = base64.b64encode((sb_dir / f"{sc['scene_id']}.png").read_bytes()).decode("ascii")
            cards.append(
                f"<div class='card'><img src='data:image/png;base64,{b64}' />"
                f"<div class='cap'><strong>Scene {sc['scene_number']}: {html.escape(sc['scene_title'])}</strong>"
                f" &bull; {sc['background_asset_id']} &bull; {sc['estimated_duration_seconds']}s</div></div>"
            )
        sheet_html = (
            "<!doctype html><html><head><style>"
            "body{margin:0;padding:24px;background:#FFFBF0;font-family:Segoe UI,sans-serif;color:#292524;}"
            "h1{margin:0 0 8px;font-size:26px;} .sub{color:#57534E;margin-bottom:16px;font-size:14px;}"
            ".grid{display:grid;grid-template-columns:repeat(2,1fr);gap:16px;}"
            ".card{background:#fff;border:2px solid #E5D5BE;border-radius:12px;padding:10px;}"
            ".card img{width:100%;height:auto;border-radius:8px;display:block;}"
            ".cap{margin-top:8px;font-size:14px;color:#44403C;}"
            "</style></head><body>"
            f"<h1>Storyboard Contact Sheet — {html.escape(plan['title'])}</h1>"
            f"<div class='sub'>10 Planned Scenes | EN Estimate: {plan['duration_summary']['total_estimated_seconds']}s | Static Planning Previews Only (Not Rendered Video)</div>"
            f"<div class='grid'>{''.join(cards)}</div></body></html>"
        )
        page.set_viewport_size({"width": 1600, "height": 2400})
        page.set_content(sheet_html)
        sheet_png = o_dir / "storyboard_contact_sheet.png"
        page.screenshot(path=str(sheet_png), full_page=True)
        browser.close()

    return {
        "storyboard_count": len(rendered_files),
        "storyboard_files": rendered_files,
        "contact_sheet": str(sheet_png.relative_to(ROOT_DIR)).replace("\\", "/"),
    }


if __name__ == "__main__":
    print(json.dumps(render_storyboards_for_plan(), indent=2))
