"""Multi-color region boolean hygiene, raised/engraved/flush lettering, and single-boolean vent grilles."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional, Tuple

import manifold3d as m3d
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def apply_color_region(
    base: m3d.Manifold,
    region: m3d.Manifold,
    epsilon: float = 0.05,
) -> Tuple[m3d.Manifold, m3d.Manifold]:
    """Split a color region cleanly from `base` without coplanar slivers.

    Returns (base_cut, region_solid) where base_cut = base - region and region_solid = region
    (suitable for separate multi-body extruder assignment in Bambu Studio .3mf).
    """
    if epsilon > 0:
        # Slight Z-oversize on the cutting copy prevents <0.0001mm coplanar skin artifacts
        bb = region.bounding_box()
        cx = 0.5 * (bb[0] + bb[3])
        cy = 0.5 * (bb[1] + bb[4])
        cz = 0.5 * (bb[2] + bb[5])
        sx = (bb[3] - bb[0] + 2 * epsilon) / max(bb[3] - bb[0], 1e-6)
        sy = (bb[4] - bb[1] + 2 * epsilon) / max(bb[4] - bb[1], 1e-6)
        sz = (bb[5] - bb[2] + 2 * epsilon) / max(bb[5] - bb[2], 1e-6)
        cutter = region.translate((-cx, -cy, -cz)).scale((sx, sy, sz)).translate((cx, cy, cz))
    else:
        cutter = region
    return base - cutter, region


def grille_cutout(
    width: float,
    height: float,
    depth: float,
    cell_mm: float = 8.0,
    web_mm: float = 1.2,
    shape: str = "hex",
) -> m3d.Manifold:
    """Single-boolean vent grille cutter placing whole cells only inside [width x height], never partial slivers.

    Centered on XY=0 with Z in [0, depth].
    """
    if width <= 0 or height <= 0 or depth <= 0:
        raise ValueError("width, height, and depth must be > 0")
    if cell_mm <= 0 or web_mm < 0.8:
        raise ValueError("cell_mm must be > 0 and web_mm must be >= 0.8mm")
    shape = shape.strip().lower()
    if shape not in ("hex", "round", "slot"):
        raise ValueError(f"Unsupported grille shape {shape!r}; choose hex, round, or slot")

    cells = []
    if shape == "hex":
        # Flat-top hexagon: across-flats = cell_mm, circumradius = cell_mm / sqrt(3)
        r = cell_mm / math.sqrt(3.0)
        pitch_x = 1.5 * r + web_mm * math.sqrt(3.0) * 0.5
        pitch_y = cell_mm + web_mm
        nx = int(width // pitch_x) + 2
        ny = int(height // pitch_y) + 2
        for ix in range(-nx, nx + 1):
            for iy in range(-ny, ny + 1):
                cx = ix * pitch_x
                cy = iy * pitch_y + (0.5 * pitch_y if ix % 2 != 0 else 0.0)
                if abs(cx) + r <= width * 0.5 - web_mm * 0.5 and abs(cy) + cell_mm * 0.5 <= height * 0.5 - web_mm * 0.5:
                    cells.append(m3d.Manifold.cylinder(depth, r, r, 6).translate((cx, cy, 0.0)))
    elif shape == "round":
        r = cell_mm * 0.5
        pitch = cell_mm + web_mm
        nx = int(width // pitch) + 2
        ny = int(height // pitch) + 2
        for ix in range(-nx, nx + 1):
            for iy in range(-ny, ny + 1):
                cx = ix * pitch
                cy = iy * pitch
                if abs(cx) + r <= width * 0.5 - web_mm * 0.5 and abs(cy) + r <= height * 0.5 - web_mm * 0.5:
                    cells.append(m3d.Manifold.cylinder(depth, r, r, 24).translate((cx, cy, 0.0)))
    else:  # slot
        slot_w = width - 2.0 * web_mm
        pitch_y = cell_mm + web_mm
        if slot_w < cell_mm:
            raise ValueError("Grille region too narrow for a slot cell")
        n_rows = int((height - web_mm) // pitch_y)
        start_y = -0.5 * ((n_rows - 1) * pitch_y)
        for i in range(n_rows):
            cy = start_y + i * pitch_y
            if abs(cy) + cell_mm * 0.5 <= height * 0.5 - web_mm * 0.5:
                bar = m3d.Manifold.cube((slot_w - cell_mm, cell_mm, depth), center=False).translate(
                    (-(slot_w - cell_mm) * 0.5, cy - cell_mm * 0.5, 0.0)
                )
                left_c = m3d.Manifold.cylinder(depth, cell_mm * 0.5, cell_mm * 0.5, 20).translate(
                    (-(slot_w - cell_mm) * 0.5, cy, 0.0)
                )
                right_c = m3d.Manifold.cylinder(depth, cell_mm * 0.5, cell_mm * 0.5, 20).translate(
                    ((slot_w - cell_mm) * 0.5, cy, 0.0)
                )
                cells.append(bar + left_c + right_c)

    if not cells:
        raise ValueError(f"Region {width}x{height}mm is too small to fit even one whole {shape} grille cell.")
    return m3d.Manifold.batch_boolean(cells, m3d.OpType.Add)


def render_text_solid(
    text: str,
    height_mm: float = 10.0,
    depth_mm: float = 0.8,
    style: str = "raised",
    face: str = "top",
    font_path: Optional[Path] = None,
    px_per_mm: float = 6.0,
    nozzle_mm: float = 0.4,
) -> m3d.Manifold:
    """Render crisp watertight 3D lettering via Pillow + shapely contour polygonization into manifold3d.

    Enforces:
    - Refuses raised text on the bottom bed face (face='bottom', style='raised').
    - Enforces depth_mm >= 0.6mm for flush multi-color inlays (3 layers prevents show-through).
    - Enforces height_mm >= 4.0mm on a 0.4mm nozzle so strokes remain printable.
    """
    from shapely.geometry import Polygon
    from shapely.geometry.polygon import orient
    from shapely.ops import unary_union

    style = style.strip().lower()
    face = face.strip().lower()
    if style not in ("raised", "engraved", "flush"):
        raise ValueError(f"Unsupported text style {style!r}; expected raised, engraved, or flush")
    if face == "bottom" and style == "raised":
        raise ValueError("Raised text on the bottom bed face floats the base; use style='flush' or 'engraved'.")
    if style == "flush" and depth_mm < 0.6:
        raise ValueError(f"Flush multi-color text depth_mm must be >= 0.6mm (3 layers) to prevent bleed, got {depth_mm}")
    min_h = max(4.0, nozzle_mm * 10.0)
    if height_mm < min_h:
        raise ValueError(f"Text height_mm ({height_mm}mm) is below the {min_h:.1f}mm printable floor for {nozzle_mm}mm nozzle.")

    # Resolve font (explicit path or macOS/Linux system bold sans fallback)
    font_candidates = []
    if font_path is not None:
        font_candidates.append(Path(font_path))
    font_candidates.extend(
        [
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
            Path("/System/Library/Fonts/Helvetica.ttc"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ]
    )
    px_size = max(24, int(round(height_mm * px_per_mm * 1.35)))
    font = None
    for cand in font_candidates:
        if cand.is_file():
            try:
                font = ImageFont.truetype(str(cand), size=px_size)
                break
            except OSError:
                continue
    if font is None:
        font = ImageFont.load_default()

    dummy = Image.new("L", (16, 16), 0)
    draw = ImageDraw.Draw(dummy)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = max(1, bbox[2] - bbox[0])
    th = max(1, bbox[3] - bbox[1])
    pad = 8
    img = Image.new("L", (tw + 2 * pad, th + 2 * pad), 0)
    ImageDraw.Draw(img).text((pad - bbox[0], pad - bbox[1]), text, fill=255, font=font)
    arr = np.asarray(img) > 127

    # Convert raster mask pixels into merged shapely polygons scaled accurately to height_mm
    ys, xs = np.nonzero(arr)
    if len(xs) == 0:
        raise ValueError(f"Text {text!r} produced zero ink pixels")

    scale = height_mm / max(float(ys.max() - ys.min() + 1), 1.0)
    cx_px = 0.5 * (xs.min() + xs.max() + 1)
    cy_px = 0.5 * (ys.min() + ys.max() + 1)

    # Merge horizontal pixel runs per row before unary_union for speed
    row_boxes = []
    for y_idx in range(int(ys.min()), int(ys.max()) + 1):
        row = arr[y_idx]
        x = int(xs.min())
        x_end = int(xs.max())
        while x <= x_end:
            if row[x]:
                x0 = x
                while x <= x_end and row[x]:
                    x += 1
                # Flip image Y so text reads upright in +Y
                rx0 = (x0 - cx_px) * scale
                rx1 = (x - cx_px) * scale
                ry0 = (cy_px - (y_idx + 1)) * scale
                ry1 = (cy_px - y_idx) * scale
                row_boxes.append(Polygon([(rx0, ry0), (rx1, ry0), (rx1, ry1), (rx0, ry1)]))
            else:
                x += 1

    merged = unary_union(row_boxes).simplify(scale * 0.25, preserve_topology=True)
    polys = [merged] if merged.geom_type == "Polygon" else list(merged.geoms)
    loops = []
    for poly in polys:
        if poly.area < 0.05:
            continue
        oriented = orient(poly, sign=1.0)
        ext = list(oriented.exterior.coords)[:-1]
        loops.append(ext)
        for interior in oriented.interiors:
            loops.append(list(interior.coords)[:-1])

    if not loops:
        raise ValueError(f"Text {text!r} produced no valid printable polygons")

    cs = m3d.CrossSection(loops)
    solid = m3d.Manifold.extrude(cs, depth_mm)
    if face == "bottom":
        # Mirror across X so bottom-face flush/engraved text reads left-to-right when flipped over
        solid = solid.mirror((1.0, 0.0, 0.0))
    return solid
