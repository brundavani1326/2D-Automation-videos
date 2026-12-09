# Panchatantra – Enchanted Indian Forest: Visual & Storytelling Style Guide

- **Theme ID:** `panchatantra_enchanted_forest_v1`
- **Target Audience:** Children aged **4–12 years**
- **Target Runtime:** **180–270 seconds** preferred (`225s` target), strictly **<= 300 seconds** maximum (8–12 scenes)

## 1. Illustration & SVG Standards
1. **Linework & Silhouettes:** Clean dark outlines (`3.0px` character primary stroke in `#2B2118`, `2.5px` props) ensuring unmistakable silhouettes against lush canopy/river landscapes.
2. **Color Harmony:**
   - Canopy Emerald `#2E7D4F`, Sunlit Moss `#76B041`, Banyan Bark `#6B4423`
   - Warm Sandstone `#E9C48A`, Terracotta Earth `#C86D44`, River Teal `#2A9D8F`, Lotus Rose `#E76F8B`, Golden Dawn `#F4B942`
3. **16:9 Scene Framing (`1920 × 1080`):**
   - Backgrounds keep lower ground zone `y = 760..1020` visually uncluttered and softly lit (`4800K–5600K`) so foreground puppets stand out effortlessly.
   - Default ground baseline sits at `y = 950` (`[900..985]`).
   - Five standard X anchor zones: `far_left (320)`, `left (560)`, `center (960)`, `right (1360)`, `far_right (1600)`.
4. **Asset Transparency & Cleanliness:**
   - Characters and props MUST use transparent canvases with zero text, watermarks, logos, or baked ground shadows.
   - Species-appropriate scaling keeps small birds/rodents around `240px` height, mid-sized forest animals `460–580px`, and elephants `720px` on a `1080px` stage.

## 2. Duration, Pacing & Moral Standards
- **Duration Budget:** Every episode MUST estimate total dialogue + narration + pause + transition time before generation and validate actual rendered MP4 duration (`<= 300s`, ideally `180–270s`).
- **Natural Pacing Only:** Never speed up audio unnaturally or clip lines to meet duration caps; revise scene scripts cleanly instead.
- **Original Stories Only:** All episodes under this theme are original Panchatantra-inspired moral fables written cleanly for ages 4–12 without copying external scripts.

## 3. Child-Friendly English & Telugu Voice Standards
- Separate **narrator** storytelling voices (`en-IN-NeerjaNeural` / `te-IN-ShrutiNeural` calm storytelling defaults, pause `0.65s`) from **character** voices tuned by species and personality (`speaking_rate`, `pitch`, `volume`, `pause_duration`, `supported_emotions`).
- Background music stays ducked cleanly (`-16 dB` under speech) and voice previews should be auditioned prior to full MP4 assembly.
