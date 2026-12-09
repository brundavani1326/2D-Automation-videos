"""Generate editable premium 2D cartoon SVGs and rig.json for Gajju & Chikki."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from storytoon.animal_rig_schema import (
    STANDARD_ANIMAL_EMOTIONS,
    STANDARD_MOUTH_SHAPES,
    validate_animal_rig_metadata,
)

ROOT = Path(__file__).resolve().parent.parent
PANCHATANTRA_CHARS_DIR = ROOT / "assets" / "themes" / "panchatantra" / "characters"
THEME_ID = "panchatantra_enchanted_forest_v1"

GAJJU_SVG = """<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="760" height="720" viewBox="0 0 760 720">
  <defs>
    <linearGradient id="gajjuBodyGrad" x1="0.2" y1="0.05" x2="0.8" y2="0.95">
      <stop offset="0%" stop-color="#96B0C6" />
      <stop offset="55%" stop-color="#7692AC" />
      <stop offset="100%" stop-color="#5E7891" />
    </linearGradient>
    <linearGradient id="gajjuHeadGrad" x1="0.25" y1="0.0" x2="0.75" y2="1.0">
      <stop offset="0%" stop-color="#9EB7CC" />
      <stop offset="65%" stop-color="#7B97B0" />
      <stop offset="100%" stop-color="#647F99" />
    </linearGradient>
    <linearGradient id="gajjuFarLegGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#5F7992" />
      <stop offset="100%" stop-color="#4D657C" />
    </linearGradient>
    <linearGradient id="gajjuNearLegGrad" gradientUnits="userSpaceOnUse" x1="320" y1="300" x2="320" y2="665">
      <stop offset="0%" stop-color="#8FA9C0" />
      <stop offset="55%" stop-color="#7692AC" />
      <stop offset="100%" stop-color="#65809A" />
    </linearGradient>
    <linearGradient id="gajjuEarInnerGrad" x1="0.2" y1="0.1" x2="0.8" y2="0.9">
      <stop offset="0%" stop-color="#ECC1C3" />
      <stop offset="100%" stop-color="#D4969A" />
    </linearGradient>
  </defs>

  <g id="ground_shadow">
    <ellipse cx="355" cy="668" rx="195" ry="20" fill="#1F2937" opacity="0.14" />
  </g>

  <g id="gajju_elephant_body">
    <!-- Far tail -->
    <g id="tail">
      <path d="M188 380 Q145 410 144 458" fill="none" stroke="#2B2118" stroke-width="11" stroke-linecap="round" />
      <path d="M188 380 Q145 410 144 458" fill="none" stroke="#6E89A3" stroke-width="6" stroke-linecap="round" />
      <path d="M144 456 C132 468 128 486 142 496 C152 486 156 472 146 456 Z" fill="#3B4B5B" stroke="#2B2118" stroke-width="2.5" stroke-linejoin="round" />
    </g>

    <!-- Far legs (slightly darker for 3/4 depth) -->
    <g id="back_left_leg">
      <path d="M235 445 C233 510 236 588 238 645 C239 657 298 657 300 644 C302 586 300 508 294 445 Z"
            fill="url(#gajjuFarLegGrad)" stroke="#2B2118" stroke-width="3" stroke-linejoin="round" />
      <path d="M248 649 Q255 636 263 649 M270 649 Q278 636 286 649" fill="#E6E1D6" stroke="#2B2118" stroke-width="2" stroke-linecap="round" />
    </g>

    <g id="front_left_leg">
      <path d="M402 440 C402 508 405 586 408 644 C409 656 468 656 470 643 C472 585 468 506 462 440 Z"
            fill="url(#gajjuFarLegGrad)" stroke="#2B2118" stroke-width="3" stroke-linejoin="round" />
      <path d="M419 648 Q427 635 435 648 M442 648 Q450 635 458 648" fill="#E6E1D6" stroke="#2B2118" stroke-width="2" stroke-linecap="round" />
    </g>

    <!-- Main rounded elephant torso -->
    <g id="body">
      <path d="M180 398 C178 308 258 274 348 276 C432 278 486 330 486 410 C486 485 420 518 334 516 C236 514 182 478 180 398 Z"
            fill="url(#gajjuBodyGrad)" stroke="#2B2118" stroke-width="3.2" stroke-linejoin="round" />
      <!-- Soft belly highlight -->
      <path d="M235 485 Q332 508 422 482" fill="none" stroke="#A7C0D6" stroke-width="7" stroke-linecap="round" opacity="0.45" />
    </g>

    <!-- Near legs (seamless shoulder/hip blend: fill overlaps into torso, stroke on sides/foot only) -->
    <g id="back_right_leg">
      <path d="M192 430 C188 510 190 595 192 654 C194 667 264 667 266 654 C268 594 266 510 260 430 Z"
            fill="url(#gajjuNearLegGrad)" />
      <path d="M192 444 C188 514 190 595 192 654 C194 667 264 667 266 654 C268 594 266 512 260 444"
            fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
      <path d="M204 659 Q213 644 222 659 M230 659 Q239 644 248 659" fill="#F2EDE2" stroke="#2B2118" stroke-width="2.2" stroke-linecap="round" />
      <path d="M210 548 Q228 554 245 548" fill="none" stroke="#5B748D" stroke-width="2.4" stroke-linecap="round" opacity="0.6" />
    </g>

    <g id="front_right_leg">
      <path d="M352 424 C350 510 353 594 356 655 C358 668 428 668 430 654 C432 592 428 510 422 424 Z"
            fill="url(#gajjuNearLegGrad)" />
      <path d="M352 438 C350 512 353 594 356 655 C358 668 428 668 430 654 C432 592 428 510 422 438"
            fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
      <path d="M368 659 Q377 644 386 659 M395 659 Q404 644 413 659" fill="#F2EDE2" stroke="#2B2118" stroke-width="2.2" stroke-linecap="round" />
      <path d="M372 544 Q390 550 408 544" fill="none" stroke="#5B748D" stroke-width="2.4" stroke-linecap="round" opacity="0.6" />
    </g>

    <!-- Head + nested ears, facial features & 3-segment curved trunk -->
    <g id="head">
      <!-- Far viewer-right ear behind head -->
      <g id="right_ear">
        <path d="M510 185 C565 162 612 204 606 266 C600 318 558 340 520 318 Z"
              fill="#6A859F" stroke="#2B2118" stroke-width="3" stroke-linejoin="round" />
        <path d="M530 210 C568 198 590 226 586 266 C582 298 556 312 532 296 Z"
              fill="url(#gajjuEarInnerGrad)" opacity="0.88" />
      </g>

      <!-- Rounded baby Indian elephant head -->
      <path d="M388 260 C384 166 445 124 504 134 C558 144 580 198 574 260 C568 318 532 346 474 344 C418 342 390 308 388 260 Z"
            fill="url(#gajjuHeadGrad)" stroke="#2B2118" stroke-width="3.2" stroke-linejoin="round" />
      <!-- Cute subtle crown hair tuft -->
      <path d="M474 134 Q482 114 494 128 Q505 112 510 135" fill="none" stroke="#2B2118" stroke-width="2.8" stroke-linecap="round" />
      <!-- Soft rosy cheek -->
      <ellipse cx="456" cy="272" rx="18" ry="11" fill="#E99B9E" opacity="0.48" />

      <!-- Eyebrows -->
      <g id="eyebrows" stroke="#2B2118" stroke-width="5.5" stroke-linecap="round">
        <path d="M446 190 Q462 180 478 189" fill="none" />
        <path d="M506 188 Q522 178 536 188" fill="none" />
      </g>

      <!-- Large expressive eyes -->
      <g id="eyes">
        <g id="left_eye">
          <ellipse cx="462" cy="224" rx="16" ry="20" fill="#FFFFFF" stroke="#2B2118" stroke-width="2.6" />
          <ellipse cx="465" cy="226" rx="10" ry="13" fill="#4E2D1A" />
          <circle cx="466" cy="227" r="5.5" fill="#18120E" />
          <circle cx="461" cy="218" r="4" fill="#FFFFFF" />
          <circle cx="470" cy="232" r="2" fill="#FFFFFF" />
        </g>
        <g id="right_eye">
          <ellipse cx="520" cy="222" rx="15" ry="19" fill="#FFFFFF" stroke="#2B2118" stroke-width="2.6" />
          <ellipse cx="522" cy="224" rx="9.5" ry="12.5" fill="#4E2D1A" />
          <circle cx="523" cy="225" r="5.2" fill="#18120E" />
          <circle cx="518" cy="216" r="3.8" fill="#FFFFFF" />
          <circle cx="526" cy="230" r="1.8" fill="#FFFFFF" />
        </g>
      </g>

      <!-- Mouth nestled gently below cheek -->
      <g id="mouth">
        <path d="M466 300 Q488 318 510 298" fill="none" stroke="#2B2118" stroke-width="3.4" stroke-linecap="round" />
      </g>

      <!-- 3-segment smooth hierarchical trunk (unbroken outer outline across joints) -->
      <g id="trunk_base">
        <path d="M510 248 C538 250 564 274 576 312 C568 328 552 330 542 322 C532 294 516 280 498 274 Z"
              fill="#7E9AB3" />
        <path d="M510 248 C538 250 564 274 576 312" fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" />
        <path d="M542 322 C532 294 516 280 498 274" fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" />
        <path d="M532 276 Q544 274 552 282" fill="none" stroke="#536C84" stroke-width="2" stroke-linecap="round" />

        <g id="trunk_mid">
          <circle cx="559" cy="316" r="17" fill="#7E9AB3" />
          <path d="M542 316 C552 346 566 374 584 396 C596 396 606 388 608 378 C592 356 582 332 575 308 Z"
                fill="#7E9AB3" />
          <path d="M542 316 C552 346 566 374 584 396" fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" />
          <path d="M575 308 C582 332 592 356 608 378" fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" />
          <path d="M558 346 Q570 340 578 348" fill="none" stroke="#536C84" stroke-width="2" stroke-linecap="round" />

          <g id="trunk_tip">
            <circle cx="596" cy="386" r="14" fill="#7E9AB3" />
            <path d="M582 392 C606 416 646 412 652 384 C656 364 636 356 624 370 C622 382 612 386 604 376 Z"
                  fill="#7E9AB3" />
            <path d="M582 392 C606 416 646 412 652 384 C656 364 636 356 624 370 C622 382 612 386 604 376"
                  fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
            <ellipse cx="642" cy="376" rx="7" ry="5" fill="#DEA4A7" stroke="#2B2118" stroke-width="1.8" />
          </g>
        </g>
      </g>

      <!-- Near large fan ear -->
      <g id="left_ear">
        <path d="M402 192 C336 164 282 214 284 294 C286 362 346 382 398 338 C414 318 416 236 402 192 Z"
              fill="url(#gajjuHeadGrad)" stroke="#2B2118" stroke-width="3.2" stroke-linejoin="round" />
        <path d="M388 214 C340 198 308 234 310 292 C312 340 352 350 384 320 Z"
              fill="url(#gajjuEarInnerGrad)" />
      </g>
    </g>
  </g>
</svg>
"""

CHIKKI_SVG = """<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="520" height="560" viewBox="0 0 520 560">
  <defs>
    <linearGradient id="chikkiFurGrad" x1="0.2" y1="0.05" x2="0.8" y2="0.95">
      <stop offset="0%" stop-color="#C97E49" />
      <stop offset="60%" stop-color="#A85E2F" />
      <stop offset="100%" stop-color="#884720" />
    </linearGradient>
    <linearGradient id="chikkiTailGrad" gradientUnits="userSpaceOnUse" x1="100" y1="125" x2="210" y2="425">
      <stop offset="0%" stop-color="#CE8550" />
      <stop offset="55%" stop-color="#A85D2F" />
      <stop offset="100%" stop-color="#85451E" />
    </linearGradient>
    <linearGradient id="chikkiBellyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FBF0D9" />
      <stop offset="100%" stop-color="#EED2A5" />
    </linearGradient>
  </defs>

  <g id="ground_shadow">
    <ellipse cx="265" cy="516" rx="108" ry="13" fill="#1F2937" opacity="0.14" />
  </g>

  <g id="chikki_squirrel_body">
    <!-- Luxurious fluffy S-curved palm squirrel tail (seamless joint between base and tip) -->
    <g id="tail">
      <path d="M214 422 C136 436 86 356 102 270 C118 242 156 238 176 266 C162 308 168 358 222 396 Z"
            fill="url(#chikkiTailGrad)" />
      <path d="M214 422 C136 436 86 356 102 270" fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" />
      <path d="M176 266 C162 308 168 358 222 396" fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" />
      <path d="M132 394 C108 354 112 304 128 266" fill="none" stroke="#E9C897" stroke-width="8" stroke-linecap="round" opacity="0.72" />
      <g id="tail_tip">
        <path d="M102 276 C92 204 128 134 190 124 C220 120 226 154 202 184 C180 212 164 238 176 268 C154 282 118 286 102 276 Z"
              fill="url(#chikkiTailGrad)" />
        <path d="M102 276 C92 204 128 134 190 124 C220 120 226 154 202 184 C180 212 164 238 176 268"
              fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
        <path d="M128 266 C138 206 164 150 198 144" fill="none" stroke="#F0D7AE" stroke-width="8" stroke-linecap="round" opacity="0.75" />
      </g>
    </g>

    <!-- Far hindleg -->
    <g id="left_hindleg">
      <path d="M276 410 C306 420 314 468 300 492 C314 494 338 498 338 510 C338 517 290 517 278 510 C270 494 264 446 276 410 Z"
            fill="#85451E" stroke="#2B2118" stroke-width="2.8" stroke-linejoin="round" />
    </g>

    <!-- Far foreleg + paw -->
    <g id="left_foreleg">
      <path d="M300 294 C324 302 342 312 356 320 L346 336 C328 332 312 324 294 316 Z"
            fill="#874720" stroke="#2B2118" stroke-width="2.8" stroke-linejoin="round" />
      <g id="left_paw">
        <path d="M348 316 C364 312 376 318 374 328 C372 336 356 340 344 334 Z"
              fill="#9B552A" stroke="#2B2118" stroke-width="2.4" stroke-linejoin="round" />
      </g>
    </g>

    <!-- Agile torso with smooth neck collar, cream belly and 3 Indian palm squirrel stripes -->
    <g id="body">
      <path d="M236 242 C264 234 298 240 310 268 C332 314 332 414 278 440 C226 458 196 418 202 362 C208 314 218 270 236 242 Z"
            fill="url(#chikkiFurGrad)" stroke="#2B2118" stroke-width="3" stroke-linejoin="round" />
      <!-- Cream neck/chest and belly -->
      <path d="M266 248 C298 262 320 338 304 402 C292 432 264 432 252 400 C244 352 250 282 266 248 Z"
            fill="url(#chikkiBellyGrad)" />
      <!-- Three recognizable dark + cream palm squirrel dorsal stripes -->
      <path d="M222 292 C206 336 206 392 222 422" fill="none" stroke="#462614" stroke-width="6.5" stroke-linecap="round" />
      <path d="M232 290 C218 336 218 390 232 420" fill="none" stroke="#EED4AA" stroke-width="4.5" stroke-linecap="round" />
      <path d="M242 290 C230 336 230 388 242 418" fill="none" stroke="#462614" stroke-width="6" stroke-linecap="round" />
      <path d="M250 292 C240 336 240 386 250 414" fill="none" stroke="#EED4AA" stroke-width="4" stroke-linecap="round" />
      <path d="M258 296 C249 336 249 382 258 410" fill="none" stroke="#462614" stroke-width="5" stroke-linecap="round" />
    </g>

    <!-- Near hindleg -->
    <g id="right_hindleg">
      <path d="M224 380 C258 372 276 418 264 466 C260 482 254 494 268 498 C288 500 302 504 302 512 C302 519 242 519 230 512 C218 504 202 456 206 420 C208 398 214 384 224 380 Z"
            fill="url(#chikkiFurGrad)" stroke="#2B2118" stroke-width="2.8" stroke-linejoin="round" />
    </g>

    <!-- Near foreleg + separated multi-toe paw -->
    <g id="right_foreleg">
      <path d="M256 300 C276 304 294 320 314 332 L302 350 C282 342 260 330 244 316 Z"
            fill="url(#chikkiFurGrad)" stroke="#2B2118" stroke-width="2.8" stroke-linejoin="round" />
      <g id="right_paw">
        <path d="M304 330 C324 326 338 334 338 344 C338 352 326 356 312 352 C304 350 298 342 304 330 Z"
              fill="#C67A45" stroke="#2B2118" stroke-width="2.4" stroke-linejoin="round" />
        <path d="M328 334 L336 333 M330 341 L338 341 M326 348 L334 349" stroke="#2B2118" stroke-width="1.8" stroke-linecap="round" />
      </g>
    </g>

    <!-- Expressive Squirrel Head -->
    <g id="head">
      <!-- Far rounded ear -->
      <g id="right_ear">
        <ellipse cx="308" cy="126" rx="18" ry="26" transform="rotate(14 308 126)"
                 fill="#995329" stroke="#2B2118" stroke-width="2.8" />
        <ellipse cx="308" cy="130" rx="9" ry="15" transform="rotate(14 308 130)"
                 fill="#E6B091" />
      </g>

      <!-- Main head + cute cheek curves -->
      <path d="M214 198 C206 144 248 112 296 122 C336 130 352 168 348 206 C346 238 320 260 280 260 C236 260 218 232 214 198 Z"
            fill="url(#chikkiFurGrad)" stroke="#2B2118" stroke-width="3" stroke-linejoin="round" />
      <!-- Cute cream cheek & muzzle -->
      <path d="M240 218 C256 202 326 196 344 218 C340 246 312 258 278 258 C252 258 242 240 240 218 Z"
            fill="url(#chikkiBellyGrad)" />
      <!-- Cute pink nose -->
      <ellipse cx="332" cy="198" rx="8" ry="6" fill="#D96B70" stroke="#2B2118" stroke-width="2.2" />

      <!-- Near rounded ear -->
      <g id="left_ear">
        <ellipse cx="232" cy="128" rx="19" ry="28" transform="rotate(-18 232 128)"
                 fill="#B96E3C" stroke="#2B2118" stroke-width="2.8" />
        <ellipse cx="234" cy="132" rx="10" ry="16" transform="rotate(-18 234 132)"
                 fill="#EDBA9C" />
      </g>

      <!-- Eyebrows -->
      <g id="eyebrows" stroke="#462614" stroke-width="4.5" stroke-linecap="round">
        <path d="M248 148 Q262 140 274 148" fill="none" />
        <path d="M298 146 Q312 138 324 146" fill="none" />
      </g>

      <!-- Large bright eyes -->
      <g id="eyes">
        <g id="left_eye">
          <ellipse cx="262" cy="176" rx="14" ry="18" fill="#FFFFFF" stroke="#2B2118" stroke-width="2.5" />
          <ellipse cx="265" cy="177" rx="9" ry="12" fill="#4E2A14" />
          <circle cx="266" cy="178" r="5" fill="#18120E" />
          <circle cx="261" cy="170" r="3.6" fill="#FFFFFF" />
          <circle cx="269" cy="183" r="1.8" fill="#FFFFFF" />
        </g>
        <g id="right_eye">
          <ellipse cx="310" cy="174" rx="13" ry="17" fill="#FFFFFF" stroke="#2B2118" stroke-width="2.5" />
          <ellipse cx="312" cy="175" rx="8.5" ry="11.5" fill="#4E2A14" />
          <circle cx="313" cy="176" r="4.8" fill="#18120E" />
          <circle cx="308" cy="168" r="3.4" fill="#FFFFFF" />
          <circle cx="316" cy="181" r="1.6" fill="#FFFFFF" />
        </g>
      </g>

      <!-- Cheerful squirrel smile -->
      <g id="mouth">
        <path d="M286 226 Q304 240 322 224" fill="none" stroke="#2B2118" stroke-width="3" stroke-linecap="round" />
      </g>
    </g>
  </g>
</svg>
"""


def build_gajju_rig_metadata() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "character_id": "gajju_elephant",
        "display_name": "Gajju the Young Indian Elephant",
        "species": "Indian Elephant",
        "character_category": "quadruped",
        "rig_type": "quadruped_with_segmented_trunk_svg",
        "canvas_size": {"width": 760, "height": 720, "view_box": "0 0 760 720"},
        "character_orientation": "three_quarter_right",
        "ground_alignment": {"anchor_x": 355, "ground_y": 668},
        "theme_id": THEME_ID,
        "body_wrapper_id": "gajju_elephant_body",
        "source": "assets/themes/panchatantra/characters/gajju_elephant/base.svg",
        "body_part_groups": [
            "tail",
            "back_left_leg",
            "front_left_leg",
            "body",
            "back_right_leg",
            "front_right_leg",
            "head",
            "right_ear",
            "left_ear",
            "eyebrows",
            "eyes",
            "mouth",
            "trunk_base",
            "trunk_mid",
            "trunk_tip",
        ],
        "joint_pivots": {
            "gajju_elephant_body": {"x": 355, "y": 668},
            "tail": {"x": 188, "y": 380},
            "back_left_leg": {"x": 265, "y": 452},
            "front_left_leg": {"x": 434, "y": 448},
            "back_right_leg": {"x": 228, "y": 450},
            "front_right_leg": {"x": 390, "y": 445},
            "head": {"x": 420, "y": 300},
            "left_ear": {"x": 400, "y": 248},
            "right_ear": {"x": 524, "y": 252},
            "trunk_base": {"x": 514, "y": 262},
            "trunk_mid": {"x": 559, "y": 316},
            "trunk_tip": {"x": 596, "y": 386},
            "eyes": {"x": 491, "y": 223},
            "mouth": {"x": 488, "y": 304},
        },
        "parent_child_relationships": {
            "gajju_elephant_body": ["tail", "back_left_leg", "front_left_leg", "body", "back_right_leg", "front_right_leg", "head"],
            "head": ["right_ear", "left_ear", "eyebrows", "eyes", "mouth", "trunk_base"],
            "trunk_base": ["trunk_mid"],
            "trunk_mid": ["trunk_tip"],
        },
        "layer_order": [
            "ground_shadow",
            "tail",
            "back_left_leg",
            "front_left_leg",
            "body",
            "back_right_leg",
            "front_right_leg",
            "right_ear",
            "head",
            "eyebrows",
            "eyes",
            "mouth",
            "trunk_base",
            "trunk_mid",
            "trunk_tip",
            "left_ear",
        ],
        "supported_emotions": list(STANDARD_ANIMAL_EMOTIONS),
        "supported_movements": [
            "idle",
            "blinking",
            "talking",
            "walking",
            "running",
            "head_nodding",
            "ear_movement",
            "trunk_movement",
            "tail_movement",
            "happy_reaction",
        ],
        "rotation_limits": {
            "head": {"min_deg": -14, "max_deg": 14},
            "left_ear": {"min_deg": -22, "max_deg": 18},
            "right_ear": {"min_deg": -16, "max_deg": 18},
            "trunk_base": {"min_deg": -38, "max_deg": 24},
            "trunk_mid": {"min_deg": -32, "max_deg": 28},
            "trunk_tip": {"min_deg": -35, "max_deg": 35},
            "tail": {"min_deg": -28, "max_deg": 26},
            "back_left_leg": {"min_deg": -24, "max_deg": 24},
            "front_left_leg": {"min_deg": -26, "max_deg": 26},
            "back_right_leg": {"min_deg": -24, "max_deg": 24},
            "front_right_leg": {"min_deg": -26, "max_deg": 26},
        },
        "mouth_shapes": list(STANDARD_MOUTH_SHAPES),
        "mouth_config": {
            "cx": 488,
            "cy": 304,
            "width": 22,
            "color": "#2B2118",
            "lip_fill": "#8A353B",
            "tongue_fill": "#D96F75",
            "stroke_width": 3.4,
        },
        "eye_config": {
            "left_center": {"x": 462, "y": 224},
            "right_center": {"x": 520, "y": 222},
            "blink_pivot_y": 223,
            "rx": 16,
            "ry": 20,
            "brow_color": "#2B2118",
        },
        "brow_config": {
            "left_brow": [446, 190, 462, 180, 478, 189],
            "right_brow": [506, 188, 522, 178, 536, 188],
            "color": "#2B2118",
            "stroke_width": 5.5,
        },
        "appendages": {
            "trunk_segments": ["trunk_base", "trunk_mid", "trunk_tip"],
            "ears": ["left_ear", "right_ear"],
            "tail": ["tail"],
        },
        "voice_personality": "gentle_warm_friendly_young_male",
        "asset_version": "1.0",
        "review_status": "pending_visual_review",
        "target_stage_height_px": 700,
    }


def build_chikki_rig_metadata() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "character_id": "chikki_squirrel",
        "display_name": "Chikki the Palm Squirrel",
        "species": "Indian Palm Squirrel",
        "character_category": "small_mammal",
        "rig_type": "small_mammal_striped_tail_svg",
        "canvas_size": {"width": 520, "height": 560, "view_box": "0 0 520 560"},
        "character_orientation": "three_quarter_right",
        "ground_alignment": {"anchor_x": 265, "ground_y": 516},
        "theme_id": THEME_ID,
        "body_wrapper_id": "chikki_squirrel_body",
        "source": "assets/themes/panchatantra/characters/chikki_squirrel/base.svg",
        "body_part_groups": [
            "tail",
            "tail_tip",
            "left_hindleg",
            "left_foreleg",
            "left_paw",
            "body",
            "right_hindleg",
            "right_foreleg",
            "right_paw",
            "head",
            "right_ear",
            "left_ear",
            "eyebrows",
            "eyes",
            "mouth",
        ],
        "joint_pivots": {
            "chikki_squirrel_body": {"x": 265, "y": 516},
            "tail": {"x": 208, "y": 408},
            "tail_tip": {"x": 140, "y": 266},
            "left_hindleg": {"x": 284, "y": 420},
            "right_hindleg": {"x": 236, "y": 410},
            "left_foreleg": {"x": 304, "y": 310},
            "left_paw": {"x": 355, "y": 334},
            "right_foreleg": {"x": 256, "y": 310},
            "right_paw": {"x": 308, "y": 340},
            "head": {"x": 274, "y": 258},
            "left_ear": {"x": 238, "y": 146},
            "right_ear": {"x": 302, "y": 144},
            "eyes": {"x": 286, "y": 175},
            "mouth": {"x": 304, "y": 228},
        },
        "parent_child_relationships": {
            "chikki_squirrel_body": ["tail", "left_hindleg", "left_foreleg", "body", "right_hindleg", "right_foreleg", "head"],
            "tail": ["tail_tip"],
            "left_foreleg": ["left_paw"],
            "right_foreleg": ["right_paw"],
            "head": ["right_ear", "left_ear", "eyebrows", "eyes", "mouth"],
        },
        "layer_order": [
            "ground_shadow",
            "tail",
            "tail_tip",
            "left_hindleg",
            "left_foreleg",
            "left_paw",
            "body",
            "right_hindleg",
            "right_foreleg",
            "right_paw",
            "right_ear",
            "head",
            "left_ear",
            "eyebrows",
            "eyes",
            "mouth",
        ],
        "supported_emotions": list(STANDARD_ANIMAL_EMOTIONS),
        "supported_movements": [
            "idle",
            "blinking",
            "talking",
            "walking",
            "running",
            "jumping",
            "thinking",
            "paw_gestures",
            "tail_movement",
            "happy_reaction",
        ],
        "rotation_limits": {
            "head": {"min_deg": -20, "max_deg": 20},
            "tail": {"min_deg": -18, "max_deg": 18},
            "tail_tip": {"min_deg": -22, "max_deg": 22},
            "left_foreleg": {"min_deg": -45, "max_deg": 35},
            "right_foreleg": {"min_deg": -60, "max_deg": 35},
            "left_paw": {"min_deg": -35, "max_deg": 35},
            "right_paw": {"min_deg": -40, "max_deg": 40},
            "left_hindleg": {"min_deg": -28, "max_deg": 28},
            "right_hindleg": {"min_deg": -28, "max_deg": 28},
            "left_ear": {"min_deg": -12, "max_deg": 12},
            "right_ear": {"min_deg": -12, "max_deg": 12},
        },
        "mouth_shapes": list(STANDARD_MOUTH_SHAPES),
        "mouth_config": {
            "cx": 304,
            "cy": 228,
            "width": 18,
            "color": "#2B2118",
            "lip_fill": "#8A353B",
            "tongue_fill": "#D96F75",
            "stroke_width": 3.0,
        },
        "eye_config": {
            "left_center": {"x": 262, "y": 176},
            "right_center": {"x": 310, "y": 174},
            "blink_pivot_y": 175,
            "rx": 14,
            "ry": 18,
            "brow_color": "#462614",
        },
        "brow_config": {
            "left_brow": [248, 148, 262, 140, 274, 148],
            "right_brow": [298, 146, 312, 138, 324, 146],
            "color": "#462614",
            "stroke_width": 4.5,
        },
        "appendages": {
            "tail_segments": ["tail", "tail_tip"],
            "paws": ["left_paw", "right_paw"],
            "ears": ["left_ear", "right_ear"],
        },
        "voice_personality": "cheerful_energetic_curious_bright",
        "asset_version": "1.0",
        "review_status": "pending_visual_review",
        "target_stage_height_px": 270,
    }


def generate_panchatantra_character_assets() -> dict[str, Any]:
    """Write `base.svg` and `rig.json` for Gajju and Chikki and validate both."""
    specs = [
        ("gajju_elephant", GAJJU_SVG, build_gajju_rig_metadata()),
        ("chikki_squirrel", CHIKKI_SVG, build_chikki_rig_metadata()),
    ]
    summary: dict[str, Any] = {}
    for cid, svg_text, rig_meta in specs:
        cdir = PANCHATANTRA_CHARS_DIR / cid
        cdir.mkdir(parents=True, exist_ok=True)
        svg_path = cdir / "base.svg"
        svg_path.write_text(svg_text.strip() + "\n", encoding="utf-8")
        ET.parse(svg_path)

        rig_path = cdir / "rig.json"
        rig_path.write_text(json.dumps(rig_meta, indent=2), encoding="utf-8")
        validate_animal_rig_metadata(rig_meta, check_svg_file=True, base_root=ROOT, raise_on_error=True)

        summary[cid] = {
            "base_svg": svg_path.relative_to(ROOT).as_posix(),
            "rig_json": rig_path.relative_to(ROOT).as_posix(),
            "canvas_size": rig_meta["canvas_size"],
            "groups_count": len(rig_meta["body_part_groups"]),
        }
    return summary


if __name__ == "__main__":
    print(json.dumps(generate_panchatantra_character_assets(), indent=2))
