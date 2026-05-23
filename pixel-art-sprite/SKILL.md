---
name: pixel-art-sprite
description: Convert high-resolution character art or rough pixel images into game-ready pixel-art sprites and sprite sheets. Use when Codex needs to downsample character images into logical pixel grids such as 16x24 or 16x32, determine target unit pixel size, confirm logical resolution, actual frame resolution, and final output resolution, preserve block-aligned pixel style, remove white/checker backgrounds, quantize palettes, validate frame dimensions, or replace frontend game sprite assets like Pepper_idle.png.
---

# Pixel Art Sprite

## Core Rule

Do not use ordinary LANCZOS, BOX, or median-cut quantization as the main conversion path. Pixel sprites need discrete palette mapping first, then feature-aware block sampling. Average resampling erases small eyes, outlines, buttons, and panel highlights.

Before doing any conversion, confirm the target unit pixel block size from a reference sprite or target asset. Do not assume 3x3: verify whether one logical pixel is 1x1, 2x2, 3x3, 4x4, or another block size, then derive logical resolution from physical frame size divided by that block size.

Also confirm three resolutions before editing:

- **Logical resolution**: the abstract pixel grid used for drawing, such as 16x24 content or 16x32 canvas.
- **Actual frame resolution**: the per-frame PNG size consumed by the game, such as 48x96.
- **Final output resolution**: the file size to write, such as 48x96 for a single frame or 288x96 for a 6-frame sheet.

These must be internally consistent: `actual frame resolution = logical canvas resolution * unit pixel block size`, and `final output resolution = actual frame resolution * frame layout`.

## Workflow

1. Locate the source image and target game asset path.
   - Use `rg --files -g '*.png' -g '*.webp'` and `rg "SpriteName|asset/path"` for repository assets.
   - Confirm frame dimensions from the consuming code before replacing files.
   - If a target sheet is already modified, create a nearby backup instead of silently overwriting user work.

2. Confirm the target unit pixel size.
   - Inspect a reference sprite or the existing target sheet before editing.
   - Test candidate block sizes such as 1, 2, 3, and 4 by scanning every `N x N` block for identical colors.
   - Choose the largest block size that keeps all or nearly all blocks uniform and matches the frame dimensions.
   - Record the result explicitly, for example: "target unit pixel is 3x3, so a 48x96 frame is 16x32 logical pixels."
   - If no reference is available and the user did not specify a unit size, ask for a reference or make a clearly stated provisional choice before editing.

3. Confirm target resolutions and frame layout.
   - Identify the target logical content resolution, logical canvas resolution, actual per-frame resolution, and final output resolution.
   - Derive missing values from known values only when the relationship is exact:
     - `logical canvas = actual frame / unit pixel block`
     - `actual frame = logical canvas * unit pixel block`
     - `final sheet = actual frame * columns/rows`
   - For sprite sheets, confirm frame count and layout. Example: 288x96 with 6 horizontal frames means each frame is 48x96.
   - If the user asks for content smaller than the canvas, state both sizes. Example: "16x24 content inside a 16x32 logical canvas, rendered as 48x96."

4. Validate the reference sprite structure.
   - Check image size, per-frame size, frame count, alpha bbox, color count, and unit-block uniformity.
   - For 48x96 sprites in this project, the common logical canvas is 16x32 only after verifying each logical pixel is a 3x3 block.
   - If the user asks for 48x72 content with a final 48x96 output, treat it as 16x24 content bottom-aligned into a 16x32 logical canvas, leaving 8 logical rows / 24 physical pixels at the top.

5. Separate background before downsampling.
   - For white or checker backgrounds touching white robot bodies, do not threshold all white to transparent.
   - Start BFS flood-fill from all four image edges.
   - Treat dark outline pixels as barriers.
   - Mark only reachable pixels as transparent background.

6. Quantize to a small manual palette.
   - Group colors by semantic role: transparent, dark outline, body white, light gray, gray shadow, dark gray, deep blue eye, cyan eye/decor, light panel.
   - Prefer hand-tuned palette anchors over PIL median-cut when many near-white variants exist.
   - Map each non-background source pixel to a semantic palette index before block sampling.

7. Downsample with priority block sampling.
   - Divide the cropped source bbox into the requested logical grid.
   - Choose each logical pixel by priority thresholds, not by average color.
   - Use low thresholds for rare but important features:
     - outline: around 10-12% of the source block, or 20% of nontransparent pixels
     - deep blue eye: around 2% of the source block, or 8% of nontransparent pixels
     - cyan/panel decoration: around 3-5% of the source block
     - shadows: higher thresholds than eyes, lower priority than outline
   - Fall back to the palette-index mode only after feature priorities fail.

8. Render and validate output.
   - Place the logical result in the requested logical canvas.
   - Scale with nearest-neighbor only.
   - Validate final dimensions, frame count, alpha bbox, palette size, and unit-block uniformity.
   - Use `view_image` on a nearest-neighbor preview before replacing game assets.

9. Replace sprite sheets cautiously.
   - If the game expects a sheet like 288x96 with 6 frames of 48x96, paste the validated 48x96 frame into each frame slot unless the user provides distinct animation frames.
   - Re-run the frontend build or equivalent asset validation after replacement.

## Reusable Script

Use `scripts/pixel_sprite_pipeline.py` for deterministic Pepper-style conversions:

```bash
python3 /home/charmot/.codex/skills/pixel-art-sprite/scripts/pixel_sprite_pipeline.py \
  --source CookingForFriends/origin_pepper.png \
  --out CookingForFriends/pepper_robot_48x96.png \
  --logical-out CookingForFriends/pepper_robot_16x32.png \
  --content-logical 16x24 \
  --canvas-logical 16x32 \
  --block 3
```

To create a 6-frame idle sheet from one validated frame:

```bash
python3 /home/charmot/.codex/skills/pixel-art-sprite/scripts/pixel_sprite_pipeline.py \
  --source CookingForFriends/origin_pepper.png \
  --out /tmp/pepper_frame.png \
  --sheet-out CookingForFriends/frontend/public/assets/characters/pepper/Pepper_idle.png \
  --frames 6 \
  --backup-existing
```

The script is a starting point. Read and adjust its palette thresholds when the subject is not Pepper-like or when the user supplies a different reference style.

## Quality Bar

Before final response, report:

- output file paths
- confirmed target unit pixel size, such as 3x3
- target logical resolution, actual per-frame resolution, and final output resolution
- final pixel dimensions and frame count
- alpha bbox
- whether all unit-pixel blocks are uniform
- build/test command result if a game asset was replaced
