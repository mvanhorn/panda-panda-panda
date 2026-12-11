"""Mechanical FDM primitives: strain-checked snap arms, 45-degree corbels, and tilted bed stances."""

from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

import manifold3d as m3d


# Allowable single-assembly flexural strain (fraction) by filament material; repeated snaps use 60% of this.
SNAP_STRAIN_LIMIT: Dict[str, float] = {
    "pla": 0.010,
    "abs": 0.015,
    "asa": 0.015,
    "petg": 0.025,
    "pp": 0.040,
    "tpu": 0.060,
}


def snap_arm(
    length: float,
    thickness: float,
    width: float,
    catch_depth: Optional[float] = None,
    material: str = "pla",
    often: bool = True,
    release: bool = True,
    taper: bool = True,
) -> Tuple[m3d.Manifold, m3d.Manifold, Dict[str, Any]]:
    """Build a tapered cantilever snap-fit arm lying flat in XY (bends in-plane, never across Z layers).

    Returns (arm_solid, catch_cutout, strain_report).
    - Root sits at X=0, arm extends along +X to X=length, width along Z in [0, width], hook protrudes in +Y.
    - Root strain formula: strain = catch_depth * thickness / (k * length^2) where k=1.09 tapered, 0.67 uniform.
    - Catch cutout adds 0.5mm engagement clearance so the arm rests unbent and avoids plastic creep.
    """
    if thickness <= 0.0:
        raise ValueError(f"Snap arm thickness must be > 0, got {thickness}")
    if width < 5.0:
        raise ValueError(f"Snap arm width must be >= 5.0mm, got {width}")
    if length < 10.0 * thickness:
        raise ValueError(f"Snap arm length ({length}mm) must be >= 10 * thickness ({10.0 * thickness}mm)")
    if catch_depth is not None and catch_depth <= 0.0:
        raise ValueError(f"catch_depth must be > 0, got {catch_depth}")
    mat = material.strip().lower()
    if mat not in SNAP_STRAIN_LIMIT:
        raise ValueError(f"Unsupported material {material!r}; choose from {sorted(SNAP_STRAIN_LIMIT)}")

    k = 1.09 if taper else 0.67
    base_limit = SNAP_STRAIN_LIMIT[mat]
    limit = base_limit * (0.60 if often else 1.0)

    if catch_depth is None:
        # Auto-size catch depth to sit at 85% of the allowable strain limit, bounded so hook fits along arm length
        strain_catch = 0.85 * limit * k * (length ** 2) / thickness
        max_geom_catch = max(0.3, (length - thickness * 1.5 - 1.5) * math.tan(math.radians(30.0)) / (2.0 if release else 1.0))
        catch_depth = round(min(strain_catch, max_geom_catch), 3)

    strain = (catch_depth * thickness) / (k * (length ** 2))
    if strain > base_limit * 1.001:
        raise ValueError(
            f"Snap arm strain {strain * 100:.2f}% exceeds one-time {mat.upper()} limit "
            f"{base_limit * 100:.2f}%. Lengthen the arm, reduce catch_depth, or switch to PETG."
        )

    tip_t = thickness * 0.5 if taper else thickness
    lead_len = catch_depth / math.tan(math.radians(30.0))
    back_len = lead_len if release else 0.0
    if lead_len + back_len + thickness * 1.5 + 0.5 > length:
        raise ValueError(
            f"Hook footprint ({lead_len + back_len:.2f}mm) is too long for arm length {length:.2f}mm; "
            f"increase length or lower catch_depth."
        )
    hook_x_back = length - lead_len - back_len - 0.5
    hook_x_peak = hook_x_back + back_len
    hook_x_tip = hook_x_peak + lead_len

    # 2D profile in XY (CCW) with structural root relief fillet approximated by chamfered root foot
    relief = 0.5 * thickness
    pts = [
        (0.0, -relief),
        (relief, 0.0),
        (length, 0.0),
        (length, tip_t),
        (hook_x_tip, tip_t + (thickness - tip_t) * (1.0 - hook_x_tip / length)),
        (hook_x_peak, tip_t + (thickness - tip_t) * (1.0 - hook_x_peak / length) + catch_depth),
        (hook_x_back, tip_t + (thickness - tip_t) * (1.0 - hook_x_back / length)),
        (relief, thickness),
        (0.0, thickness + relief),
    ]
    arm = m3d.Manifold.extrude(m3d.CrossSection([pts]), width)

    # Matching catch window cutout with 0.5mm rest clearance all around the hook
    rest_clr = 0.50
    win_len = (hook_x_tip - hook_x_back) + 2.0 * rest_clr
    win_h = catch_depth + rest_clr + 0.5
    catch_cutout = m3d.Manifold.cube((win_len, win_h, width + 2.0 * rest_clr), center=False).translate(
        (hook_x_back - rest_clr, tip_t, -rest_clr)
    )

    report = {
        "material": mat,
        "often": often,
        "release": release,
        "taper": taper,
        "catch_depth_mm": round(catch_depth, 3),
        "strain_pct": round(strain * 100.0, 3),
        "limit_pct": round(limit * 100.0, 3),
        "within_repeated_limit": strain <= limit + 1e-6,
        "rest_clearance_mm": rest_clr,
    }
    return arm, catch_cutout, report


def corbel(width: float, projection: float, tip_height: float = 5.0) -> m3d.Manifold:
    """Exact 45-degree support-free bracket underside.

    Back face sits at Y=0, protrudes along +Y to `projection`, top face at Z=0 extending down into -Z.
    Front vertical tip is `tip_height` (4-6mm) followed by an exact 45-degree slope back to Y=0.
    """
    if width <= 0 or projection <= 0 or tip_height <= 0:
        raise ValueError("width, projection, and tip_height must be > 0")
    total_drop = tip_height + projection
    # 2D profile in YZ (CCW): (0, 0) -> (0, -total_drop) -> (projection, -tip_height) -> (projection, 0)
    pts = [
        (0.0, 0.0),
        (0.0, -total_drop),
        (projection, -tip_height),
        (projection, 0.0),
    ]
    extruded = m3d.Manifold.extrude(m3d.CrossSection([pts]), width)
    # Profile is in XY (x in [0, projection], y in [-total_drop, 0]) and extruded along +Z [0, width].
    # RotX(+90) then RotZ(+90) maps (x, y, z) -> (x, -z, y) -> (z, x, y), placing:
    # X in [-width/2, width/2], Y in [0, projection], Z in [-total_drop, 0].
    return extruded.rotate((90.0, 0.0, 0.0)).rotate((0.0, 0.0, 90.0)).translate((-width * 0.5, 0.0, 0.0))


def stand_tilted(
    solid: m3d.Manifold,
    tilt_deg: float = 45.0,
    axis: str = "x",
    facet_mm: float = 2.5,
    add_fins: bool = False,
) -> m3d.Manifold:
    """Tilt a solid onto a corner, seat on Z=0, shave a flat bed-contact facet (>= 2mm), and optionally add breakaway fins."""
    if facet_mm < 2.0:
        raise ValueError(f"facet_mm must be >= 2.0mm so the bed contact line holds, got {facet_mm}")
    axis_l = axis.strip().lower()
    if axis_l == "x":
        rot = (tilt_deg, 0.0, 0.0)
    elif axis_l == "y":
        rot = (0.0, tilt_deg, 0.0)
    else:
        raise ValueError(f"axis must be 'x' or 'y', got {axis!r}")

    tilted = solid.rotate(rot)
    bb = tilted.bounding_box()
    # For a 90-deg corner tilted by theta (0 < theta < 90), shaving vertical depth dz creates
    # horizontal bed contact width w = dz / tan(theta) + dz * tan(theta) = dz / (sin(theta) * cos(theta)).
    theta = math.radians(abs(tilt_deg) % 90.0)
    sin_cos = math.sin(theta) * math.cos(theta)
    shave = facet_mm * sin_cos if sin_cos > 1e-3 else max(0.5, facet_mm * 0.5)
    seated = tilted.translate((0.0, 0.0, -bb[2] - shave))

    bb2 = seated.bounding_box()
    clip_w = (bb2[3] - bb2[0]) + 40.0
    clip_d = (bb2[4] - bb2[1]) + 40.0
    clip_h = (bb2[5] - bb2[2]) + 40.0
    above_bed = m3d.Manifold.cube((clip_w, clip_d, clip_h), center=False).translate(
        (bb2[0] - 20.0, bb2[1] - 20.0, 0.0)
    )
    result = seated ^ above_bed

    if add_fins:
        rbb = result.bounding_box()
        cx = 0.5 * (rbb[0] + rbb[3])
        cy = 0.5 * (rbb[1] + rbb[4])
        h = rbb[5]
        fin_h = min(h * 0.65, max(15.0, h * 0.5))
        # Twin side breakaway fin pads with 0.5mm tines reaching into the part
        span_x = rbb[3] - rbb[0]
        for side in (-1.0, 1.0):
            fx = cx + side * (span_x * 0.5 + 1.5)
            pad = m3d.Manifold.cube((6.0, 12.0, 1.0), center=False).translate((fx - 3.0, cy - 6.0, 0.0))
            blade = m3d.Manifold.cube((1.2, 8.0, fin_h), center=False).translate((fx - 0.6, cy - 4.0, 0.0))
            tines = pad + blade
            for k in range(1, 5):
                tz = (fin_h * k) / 5.0
                tine = m3d.Manifold.cube((3.2, 0.6, 0.5), center=False).translate(
                    (fx - 2.2 if side > 0 else fx - 1.0, cy - 0.3, tz)
                )
                tines = tines + tine
            result = result + tines
    return result
