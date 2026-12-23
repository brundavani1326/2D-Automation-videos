# Magnific AI Production Artwork Prompts & Import Guide (Phase 10C)

> **Honest Integration Note:** Live external Magnific AI HTTP image generation is **not implemented**. Generate images manually in Magnific AI using the curated prompts below, then import and register them safely through the StoryToon Background Library (`http://127.0.0.1:5173/backgrounds` → **Import Magnific AI Artwork**). Programmatic SVGs are never labeled as Magnific AI artwork.

---

## Global Visual Style Specification

- **Style:** Premium 2D children's storybook cartoon illustration (Indian tropical Panchatantra forest aesthetic)
- **Aspect Ratio / Size:** `16:9`, **3840×2160 preferred** (`1920×1080` minimum accepted by backend validator)
- **Outlines & Shading:** Clean rounded dark-umber outlines (`#2B2118`), soft gouache/cel shading, balanced natural greens, warm ochres, river teals, and sunlit gold
- **Composition Rule:** Open walkable ground plane across the lower third (`y ≈ 900–965` on `1920×1080`) with **zero embedded characters, zero text, and zero watermarks**
- **Global Negative Prompt:** `3D render, photorealistic, harsh shadows, neon colors, text, signature, watermark, logo, embedded characters, animals, humans, cluttered foreground obstacles, extreme perspective distortion, dark horror tones`

---

## 1. Six Reusable Environment Prompts

### 1.1 Forest Clearing (`location_type: forest_clearing`, `ground_alignment_y: 935`)
**Prompt:**
> Wide 16:9 2D children's cartoon storybook background of a sunlit Indian forest clearing beneath a majestic spreading banyan tree with soft hanging aerial roots, lush emerald grass carpet in the foreground leaving a wide flat open walkable grassy center meadow along the lower third, gentle dappled golden morning sunbeams, warm pastel wildflowers at the edges only, distant misty green forest hills, clean cel-shaded storybook painting with crisp soft dark-umber outlines, calm welcoming mood, zero animals, zero people, zero text, no watermark.

### 1.2 Forest Pathway (`location_type: forest_pathway`, `ground_alignment_y: 942`)
**Prompt:**
> Wide 16:9 2D children's cartoon storybook background of a gentle winding warm sandstone forest pathway through vibrant tropical Indian trees and flowering bushes, wide smooth level earthen trail spanning horizontally across the lower third for character walking, soft morning sunbeams slanting across leaves, receding layered woodland depth, clean harmonious cel-shaded illustration style with gentle brush texture, zero characters, zero animals, zero text.

### 1.3 Bamboo Forest (`location_type: bamboo_forest`, `ground_alignment_y: 935`)
**Prompt:**
> Wide 16:9 2D children's cartoon storybook background of an enchanting emerald Indian bamboo grove, tall graceful segmented bamboo stalks framing the left and right edges while leaving a bright open moss-and-dirt clearing across the entire center lower third for characters to walk and talk, golden morning mist and soft glowing sunbeams filtering down through bamboo leaves, serene peaceful atmosphere, clean 2D animation background art, zero characters, zero text.

### 1.4 Peaceful Riverbank (`location_type: riverbank`, `ground_alignment_y: 950`)
**Prompt:**
> Wide 16:9 2D children's cartoon storybook background of a peaceful Indian forest riverbank, calm shimmering teal water gently flowing horizontally behind a wide flat grassy and warm sandy bank spanning the entire foreground lower third, blooming pink lotus flowers floating quietly near the far reed bank, distant gentle green hills under clear warm sky, open uncluttered foreground for character conversations, clean 2D animated film background style, zero animals, zero text.

### 1.5 Forest Waterfall (`location_type: forest_waterfall`, `ground_alignment_y: 935`)
**Prompt:**
> Wide 16:9 2D children's cartoon storybook background of an enchanting sunlit Indian forest waterfall in the upper middle distance cascading softly over moss-covered rounded rocks into a crystal teal pool, while the lower foreground features a wide flat lush green meadow bank completely clear and dry for characters to stand and converse safely, subtle mist sparkle, vibrant storybook 2D cel art style, zero characters, zero text.

### 1.6 Sunset Hill (`location_type: sunset_hill`, `ground_alignment_y: 932`)
**Prompt:**
> Wide 16:9 2D children's cartoon storybook background of a peaceful golden sunset hill viewpoint overlooking layered emerald valleys and distant winding river, warm peach-gold and lavender sunset sky with soft glowing sun near the horizon, wide gentle flat grassy crest across the lower third for three characters to sit and converse calmly, warm comforting twilight glow, clean 2D animation art style, zero characters, zero text.

---

## 2. Three Character Turnaround Prompts (Reference Sheets for SVG Rigging)

> **Rigging Preservation Rule:** Existing animated SVG rigs (`base.svg` + `rig.json` + 8/9 expression SVGs + 7 mouth visemes) drive all walking, eye gaze, blinking, and lip-sync. Never overwrite an animated SVG rig with a flat unsegmented raster PNG. Use Magnific character turnarounds for reference vectorization into separated limb/face groups.

### 2.1 Gajju the Elephant (`gajju_elephant`)
> Clean 2D children's cartoon character reference turnaround sheet of a cute friendly young Indian elephant named Gajju, showing front view and three-quarter right view on a pure plain white background, warm soft slate-blue skin, large gentle flapping ears with soft pastel pink inner lining, expressive big kind eyes, adorable curved trunk, small rounded cheerful tusks, clean consistent dark-umber (#2B2118) cartoon outlines, smooth flat cel colors, zero clothes, zero hats, zero props, clear separated silhouette for 2D vector rigging.

### 2.2 Chikki the Squirrel (`chikki_squirrel`)
> Clean 2D children's cartoon character reference turnaround sheet of a cute cheerful young Indian palm squirrel named Chikki, showing front view and three-quarter right view on a pure plain white background, warm golden-cinnamon fur, creamy soft chest, fluffy curled striped tail, three subtle cream and espresso palm squirrel back stripes, bright sparkling expressive eyes, friendly tiny paws, clean consistent dark-umber (#2B2118) outlines, smooth cel shading, zero clothes, zero props, clear pose for 2D animation rigging.

### 2.3 Koko the Monkey (`koko_monkey`)
> Clean 2D children's cartoon character reference turnaround sheet of a playful friendly young Indian rhesus monkey named Koko, showing front view and three-quarter right view on a pure plain white background, warm caramel-brown fur, soft warm peach face mask and belly, rounded cute ears, bright lively expressive eyes, cute curled tail, clean consistent dark-umber (#2B2118) outlines, flat cel shading, zero accessories, zero hats, clear limb separation for 2D SVG animation rigging.

---

## 3. Manual Upload & Approval Workflow

1. Generate the `.png` / `.jpg` / `.webp` artwork (`>= 1920x1080`) in Magnific AI.
2. Open **Backgrounds** (`/backgrounds`) → click **Import Magnific AI Artwork** → **Upload File**.
3. Set `asset_kind=background`, pick the matching `location_type` (`forest_clearing`, `forest_pathway`, `bamboo_forest`, `riverbank`, `forest_waterfall`, or `sunset_hill`), and set `ground_alignment_y`.
4. The backend stores the file under `assets/themes/panchatantra/magnific_imports/backgrounds/`, generates `<id>.metadata.json`, and registers it as `pending_review` (`source_attribution='magnific_ai_imported'`).
5. Inspect the visual composition in **Asset Approval** (`/approvals`) and explicitly approve only after human review.
