# StoryToon Generic High-Quality Background Engine (Phase 4)

## 1. Existing V1 Background Audit Findings
Inspection of the four Phase 2B backgrounds (`enchanted_forest_clearing`, `forest_riverbank`, `forest_pathway`, `chikki_flower_garden`) identified these real visual and technical limitations:
1. **Repetitive Bilateral Framing:** All four v1 SVGs shared identical left/right tree positions (`x≈210` & `x≈1710`), three-lobe canopies, flat-bottom clouds, and identical corner ferns.
2. **Flat Pathway Perspective:** `forest_pathway` v1 used a symmetrical straight-sided path trapezoid rather than an organic winding forest trail.
3. **Weak Obstacle Enforcement:** `forest_riverbank` lacked programmatic obstacle boundary validation to prevent characters from walking backward or upward into water (`river_channel`) and had bright water ripples crossing the head/eye line.
4. **Missing Terrain & Storytelling Environments:** Lacked curved terrain height profiles (`ground_profile`), dedicated bamboo grove, waterfall cliff/pool, and sunset hillside environments, as well as camera anti-cropping & layer parallax integration.

All four v1 SVG files remain **100% preserved untouched** and verified by `preservation_checkpoint.json`.

---

## 2. Premium Panchatantra Vector Storybook Style (V2)
- **Format:** `1920x1080` (`16:9`) layered SVG with `#camera_rig`.
- **Canonical Layer Stack (`DEFAULT_LAYER_ORDER`):** `sky`, `clouds`, `distant_landscape`, `distant_trees`, `water`, `middle_ground`, `trees`, `bushes`, `ground`, `flowers`, `lighting`, `foreground`.
- **Visual Rules:** Multi-stop gradient skies, atmospheric color perspective (`0 px` outlines in distant haze -> `1.5-2.0 px` midground -> `2.5 px` foreground), soft unstroked canopy internal highlights, generous unobstructed central conversation clearing, zero text/watermarks/animals/unnecessary props.

---

## 3. Six V2 Environments (`assets/themes/panchatantra/backgrounds/`)
1. `forest_clearing_v2` — Sunlit Forest Clearing (morning, sunlit banyan glade, `default_y=935`)
2. `forest_pathway_v2` — Winding Forest Pathway (day, S-curved woodland trail, `default_y=942`)
3. `bamboo_forest_v2` — Indian Emerald Bamboo Forest (morning, multi-blade leafy culms & sunlit clearing, `default_y=935`)
4. `peaceful_riverbank_v2` — Peaceful Forest Riverbank (day, calm lower bank + obstacle-guarded `river_channel`, `default_y=952`)
5. `forest_waterfall_v2` — Enchanted Forest Waterfall (day, basalt cascade & plunge pool obstacle terrace, `default_y=935`)
6. `sunset_hill_v2` — Golden Sunset Hill Viewpoint (sunset, parabolic crest `ground_profile`, twilight valley ridges, `default_y=925..939`)

---

## 4. Reusable Layering, Placement & Camera Engines
- `storytoon/automation/background_engine.py`:
  - `evaluate_ground_y` supports flat planes and curved contours (`parabolic_crest`).
  - `enforce_walkable_position` & `validate_walk_path` keep characters strictly inside `walkable_area` and outside `obstacle_areas` (`river_channel`, `waterfall_plunge_pool`, cliffs, dense thickets).
  - `evaluate_environmental_layer_transforms` animates clouds, bamboo/canopy sway, river ripples, waterfall cascades, and sunbeams while keeping `#ground` (`walkable_ground`) static relative to characters.
- `storytoon/automation/camera_engine.py`:
  - Supports `static_wide`, `medium_conversation`, `establishing_pan`, `slow_zoom`, and `pan` shots with `camera_limits` clamping, per-layer depth parallax (`parallax_factors`), `compute_background_transition` crossfades, and automatic anti-cropping framing pullback (`check_character_framing_bounds`).

---

## 5. Audio Context Policy (Phase 4 Demos)
- `forest_pathway_demo.mp4` reuses context-matching cached English Google Gemini WAVs (`s1_l1.wav` + `s1_l3.wav`: *"every forest path feels warm and joyful"*).
- `bamboo_forest_demo.mp4`, `waterfall_background_demo.mp4`, and `sunset_hill_demo.mp4` have no matching cached context audio in existing archives and are therefore rendered as **clean silent technical previews** (`48 kHz mono AAC` silent track) rather than inserting unrelated mango dialogue or Edge-TTS.
