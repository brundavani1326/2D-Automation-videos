# StoryToon Generic Natural Walking and Conversation Engine (Phase 3)

## 1. Root-Cause Findings from Legacy Animation Modules
Inspection of `storytoon/animal_rig.py`, `storytoon/animal_animation.py`, `storytoon/v2_animal_acting.py`, `storytoon/koko_story_builder.py`, `storytoon/character_orientation.py`, and `storytoon/lip_sync.py` identified the exact technical causes behind earlier stiffness and visual artifacts:

1. **Foot Sliding (`v2_animal_acting.py` & `animal_animation.py`):**
   Horizontal body displacement `x(t)` used a time ease curve (`_lerp(x0, x1, ease)`), while leg swings were driven independently by `math.sin(time_s * const_freq)`. Because phase was decoupled from distance traveled, feet slid across the forest floor.
2. **Abrupt Joint Snaps Between Actions:**
   Frame evaluators switched action presets instantaneously between dialogue beats without pose crossfading or turning envelopes, causing sudden limb/head pops.
3. **Chikki Excessive Continuous Hopping:**
   `evaluate_chikki_acting(action="hop_and_walk")` applied `body_dy = -22.0 * abs(sin(phase))` across entire travel beats instead of low grounded steps.
4. **Koko Missing Walking Implementation:**
   `koko_story_builder.py` had zero `"walking"` branch for `koko_monkey`, requiring a dedicated alternating bipedal walk with coordinated arm & S-tail balance.

---

## 2. Reusable Engine Architecture (`storytoon/automation/`)
All story-independent locomotion, choreography, and quality verification now live in five modular engines:

- `locomotion_profiles.py` — Data-driven `LocomotionProfile` configurations for `gajju_elephant`, `chikki_squirrel`, and `koko_monkey` (stride length tuned to `4 * leg_length * sin(swing_deg)`, cadence, step height, smooth accel/decel ramps, rotation limits).
- `movement_engine.py` — Raised-cosine velocity integration (`integrate_smooth_travel`), exact integer-stride phase locking (`compute_stride_locked_phase`, eliminating foot sliding and mid-stride freezes), and dedicated evaluators `eval_gajju_walk`, `eval_chikki_walk`, and `eval_koko_walk` (all enforcing `body_dy <= 0.0`).
- `animation_state_machine.py` — Deterministic state evaluator supporting `'idle'`, `'walking'`, `'turning'`, `'talking'`, `'listening'`, and `'reacting'` with smooth `0.24s` Hermitian crossfade transitions (`blend_poses`) and fluid left/right turning foreshortening.
- `conversation_engine.py` — Generic N-character (`2`, `3`, `N`) + narrator choreography planner (`ConversationParticipant`, `ConversationTurn`) featuring:
  - Automatic speaker -> addressee facing & listener -> speaker facing (`compute_facing_direction`)
  - Convergent eye gaze (`compute_eye_gaze_offset`)
  - Strict narrator and listener mouth suppression (`viseme = "closed"`)
  - Non-synchronized staggered natural blinking and subtle listening nods
  - Cached Google Gemini TTS WAV lip-sync integration (`load_cached_gemini_turn_audio`, zero Edge-TTS, zero paid API calls)
- `animation_validator.py` — Automated frame validator measuring foot slide drift, ground penetration, Chikki bounce ceiling, per-frame joint angular delta, speaker away-facing, narrator/listener mouth leaks, and pairwise spatial separation.

---

## 3. Verification Artifacts & Interactive Studio
- **Interactive Review Studio:** `assets/themes/panchatantra/previews/generic_walking_conversation_studio.html`
- **Full HD Demo Videos (`1920x1080`, `30 FPS`, `H.264/AAC`):**
  - `output/automation_phase3/demos/gajju_walking_demo.mp4`
  - `output/automation_phase3/demos/chikki_walking_demo.mp4`
  - `output/automation_phase3/demos/koko_walking_demo.mp4`
  - `output/automation_phase3/demos/three_character_conversation_demo.mp4`
- **Action Capability Registry:** `assets/themes/panchatantra/metadata/action_capability_registry.json` (`review_status = 'pending_review'`).
