# Design, Visualization, and CAD Quality Rules

These rules encode physical 0.4 mm FDM nozzle limits, AMS color constraints, and hard mechanical tolerances validated on Bambu Lab P2S prints.

## 1. Filament-honest concept visualization

- Query live loaded AMS slots first (`bambu_preflight.py status`) and map every visual region strictly to those exact hex colors.
- Never show colors not loaded in the AMS unless the user explicitly asks to swap spools.
- Render realistic FDM aesthetics: matte PLA surfaces, visible horizontal layer lines, slight seam fillets, and grounded proportions - not glossy injection-molded renders.
- Exception for thin backlit or flat multi-layer relief plaques (HueForge / color-blended slabs): when using 0.08 mm layer height with 4-slab vertical blends (for example White over Red -> pink/peach, White over Blue -> sky blue, Yellow over Red -> orange), explicitly state that the intermediate tones come from translucent 0.08 mm layer blending and enforce `alignedrectilinear` 100% infill in `pack`.

## 2. Hard scale floor for detailed multi-color characters (70 mm minimum)

- On a 0.4 mm nozzle (0.42 mm line width), detailed multi-color characters with eyes, facial bands, gloves, or badges MUST be at least 70 mm tall (`--profile detailed-character` in `bambu_cad_preview.py`).
- Below ~50 mm (for example a 43 mm miniature figurine), eyes and muzzle stripes shrink to 1-2 extruded lines wide, causing jagged staircase color patches, dark-to-light purge bleed, and unreadable faces.
- Small prints under 50 mm are only safe for `--profile simple-block` designs: chunky low-detail silhouettes, flat badges, large solid-color zones, or coarse voxel blocks (>= 2.5 mm per voxel).

## 3. Face and detail coloring rules (ban on 2D single-view projection)

- Never paint an untextured 3D AI character mesh by projecting a single flat 2D reference image onto triangles. Single-view projection smears across depth silhouettes, wraps eye/mouth colors onto cheeks and back-facing ears, and breaks on curved noses or hands.
- Approved multi-color character pipelines:
  1. True UV-textured 3D mesh where face/eye/body regions map cleanly to mesh topology before quantizing per-triangle colors to the loaded AMS palette.
  2. Separate boolean-clean CAD solid sub-parts per color (eyes, pupils, snout, visor, trim, base) assigned distinct extruders in `model_settings.config`.
  3. Coarse voxel / blocky pixel-art meshes where each voxel cube belongs cleanly to one filament slot.

## 4. Print-in-place articulated / flexi joint tolerances

- Spherical or pin-in-socket print-in-place joints need at least 0.60 mm radial clearance on horizontal axes (0.45 mm spherical sockets bridge-sag and fuse shut on a 0.4 mm nozzle).
- Shape upper socket ceilings as 45-degree teardrops rather than flat horizontal overhangs so bridging never sags onto the inner pin.
- Recess the bottom spine/belly bridges at least 0.4-0.6 mm above `Z=0` so layer-1 elephant's foot never welds adjacent segments or legs together.
- Verify joint separation visually in a cross-section slice before printing.

## 5. Thin accessories and props (separate snap-in CAD parts)

- Never trust an image-to-3D AI generator for thin spears, staffs, swords, clubs, golf sticks, or antlers: they come out blobby, fragile, or floating.
- Author thin props cleanly in parametric CAD, lay them flat on the build plate for maximum XY layer-bond strength, and attach them with a keyed peg/socket (0.20-0.25 mm radial press-fit clearance) into the figure's hand or base.

## 6. Proven hardware cavity specs

- Mechanical keyboard switch (Cherry MX / Gateron clicky tactile fidget):
  - Square cutout: `14.10 x 14.10 mm` with a `1.50 mm` thick snap-in lip/shelf on top so the switch housing clips cleanly.
  - Underneath switch body clearance: >= `6.0 mm` clear depth for the center stem and metal pins (plus relief for the 2 contact pins).
- Doorpost mezuzah case (standard 10-12 cm scroll / klaf):
  - Rear scroll cavity length: `122 mm` minimum internal height, ~`15-17 mm` width, ~`12-14 mm` depth.
  - Top ceiling of the rear cavity: 45-degree self-supporting vaulted arch so the interior prints clean with zero internal supports to dig out.
  - Flush snap-in rear cover (0.20 mm perimeter clearance) with recessed nail/screw holes or double-sided mounting tape strip channels, plus raised front Shin emblem (>= 1.2 mm relief in contrast filament).

## 7. HueForge ("Oil Painting" Filament Painting) as the default for detailed art

- For portraits, animals, scenes, wall plaques, and mezuzah art, default to **HueForge optical transmission layering** at `0.08 mm` layer height (`0.16 mm` initial layer, `100%` `alignedrectilinear` infill, zero supports) rather than coarse 3D AI meshes or flat vector terraces.
- **Impasto "oil painting" relief recipe:**
  - Enhance local detail with mild contrast boost + `UnsharpMask` before mapping luminance onto a continuous `0.40 mm`-pitch heightfield (exact match to a 0.40 mm nozzle) quantized cleanly to `0.08 mm` vertical steps.
  - Simulate every optical shade using Beer-Lambert transmission calibrated to real Bambu PLA Basic Transmission Distance (TD): e.g. Dark Blue `~2.0 mm`, Red `~4.0 mm`, White `~5.0 mm`, Orange `~5.0 mm`, Yellow `~6.0 mm`.
- **Z-staggered selective HueForge for incompatible color branches (e.g. sky blue + peach skin on one tile):**
  - Never force blue water through a global `Blue -> Red -> Orange -> White` stack (Red/Orange under White turns water purple/brown).
  - Instead, stagger non-overlapping Z bands: e.g. `0.00-0.64 mm` Dark Blue base -> `0.64-1.92 mm` White-only continuous water/splash relief + white under-pedestal -> `1.92-2.88 mm` solid Orange/Navy/Red graphic details -> `2.88-3.44 mm` White-only continuous impasto skin glaze over Orange. Yields 7+ painterly tones with ~14 filament swaps total.

## 8. Sculptural relief quality gates (anti-stair-stepping, anti-bleed, zero-support backing)

- **No coarse `0.24 mm` layers on upward-facing curved faces, eyes, or beaks:** Printing curved facial domes horizontally at `0.24 mm` turns eyes and beaks into concentric bullseye rings. Use `<= 0.12 mm` (or variable layer height) for horizontal curved faces, or orient sculpted characters upright.
- **Solid-core white backing (`>= 1.6 mm` / 4 walls) + `flush_multiplier >= 0.90` next to red/blue/yellow:** Bambu White PLA has `TD ~ 5 mm`, so thin painted white shells over red/yellow infill bleed salmon-pink or cream-yellow. Model pure white features as separate solid CAD bodies with >= 1.6 mm thickness.
- **Ban narrow `2-5 mm` overhang crevices behind mounted reliefs:** Never float a rounded head/neck slightly in front of a flat backing plate (traps ragged fused tree-support scars). Either loft the relief smoothly into the backing at `<= 45 deg` (zero supports) or print the figure and backing separately as flat-back snap/glue parts.
- **Ban AI-mesh `paint_color` on eyes, faces, and crisp edges:** Eyes, pupils, badges, and lettering must be separate watertight CAD solids or `0.08 mm` HueForge layers.

## 9. Non-coplanar boolean hygiene & hardware dry-fit checks

- **Strictly non-coplanar multi-body inlays:** When subtracting a multi-color inlay (badge, strap, lettering) or cutting a heightfield slab at `Z = z0`, oversize cutting envelopes by `+0.05..0.50 mm`, stagger inner shell depths between colors, and push 0-layer heightfield troughs below `z0` (e.g. `0.56 mm` for a `0.64 mm` slab floor) so zero `< 0.0001 mm` coplanar slivers trigger non-manifold edges.
- **Rear hardware cavity collision checks:** When a clicker button sits high on a wall plaque, explicitly verify >= 3.5 mm solid wall between the top keyhole hanger (`Z = 0..5.8 mm`), the switch pin cavity (`16 x 16 mm`), and the outer edge.
- **Design for glue-free dry-fit testing:** Size tile cutouts slightly wider than press-fit keycaps (`>= 0.60 mm` radial gap) so users can drop the art tile in dry, test the switch click, and lift the tile straight back out over the installed cap before gluing.

## 10. Honest preview calibration & mandatory 4-angle CAD verification before slicing

- Every multi-color build or packed `.3mf` must go through `bambu_cad_preview.py inspect`, which checks watertightness, `Z=0` contact, and height floor, renders a 4-panel colored turnaround PNG (Front, 3/4 Left, 3/4 Right, Rear), and writes a SHA-256-bound `cad-preview-receipt.json`.
- Before printing any new sculptural or relief design, show the user a **truthful physical preview** (raking-light Beer-Lambert optical simulation for HueForge plaques, or a zoomed Bambu Studio Preview toolpath screenshot showing actual layer steps and supports) rather than relying solely on glossy AI concept art.
