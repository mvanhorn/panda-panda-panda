"""Proven Bambu P2S hardware pocket cutters: magnets, wall keyholes, Cherry MX switches, curved inlays, and wind-up walkers."""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, Optional, Sequence, Tuple, Union

import manifold3d as m3d

RadiusSpec = Union[float, int, Tuple[float, float], Sequence[float], Callable[[float], float]]


def _eval_radius_profile(radius_spec: RadiusSpec, z_rel: float, half_span: float) -> float:
    """Evaluate a constant, linearly tapered (r_bottom, r_top), or callable radius profile at z_rel in [-half_span, half_span]."""
    if callable(radius_spec):
        val = float(radius_spec(z_rel))
    elif isinstance(radius_spec, (int, float)):
        val = float(radius_spec)
    elif isinstance(radius_spec, (tuple, list)) and len(radius_spec) == 2:
        r_bot, r_top = float(radius_spec[0]), float(radius_spec[1])
        u = 0.5 if half_span <= 0.0 else (z_rel + half_span) / (2.0 * half_span)
        u = max(0.0, min(1.0, u))
        val = r_bot + (r_top - r_bot) * u
    else:
        raise ValueError(
            f"Unsupported radius profile {radius_spec!r}; pass a float, (r_bottom, r_top) tuple, or callable(z_rel)."
        )
    if val <= 0.0:
        raise ValueError(f"Radius profile evaluated to non-positive value {val:.3f}mm at z_rel={z_rel:.3f}mm")
    return val


def _rounded_rect_cs(width: float, height: float, corner_radius: float, seg: int = 8) -> m3d.CrossSection:
    r = max(0.0, min(float(corner_radius), width * 0.48, height * 0.48))
    if r < 1e-4:
        hw, hh = width * 0.5, height * 0.5
        return m3d.CrossSection([[(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]])
    pts = []
    corners = (
        (width * 0.5 - r, height * 0.5 - r, 0.0, math.pi * 0.5),
        (-width * 0.5 + r, height * 0.5 - r, math.pi * 0.5, math.pi),
        (-width * 0.5 + r, -height * 0.5 + r, math.pi, math.pi * 1.5),
        (width * 0.5 - r, -height * 0.5 + r, math.pi * 1.5, math.pi * 2.0),
    )
    for cx, cy, a0, a1 in corners:
        for i in range(seg + 1):
            a = a0 + (a1 - a0) * (i / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return m3d.CrossSection([pts])


def magnet_pocket(
    spec: str = "6x3",
    method: str = "press",
    clearance_mm: float = 0.20,
    embed_cover_mm: float = 0.60,
    segments: int = 48,
) -> Tuple[m3d.Manifold, Dict[str, Any]]:
    """Build a magnet pocket cutter (round 'DxT' like '6x3' or bar 'LxWxT' like '10x5x2').

    Mouth sits on Z=0 extending into +Z:
    - method='press': open pocket from Z=0 (+clearance_mm on diameter/sides, +0.15mm depth)
    - method='embed': closed internal cavity starting at Z=embed_cover_mm (0.6mm = 3 layers at 0.2mm),
      returning recommended pause_z_mm in metadata so Bambu Studio pauses to drop the magnet in.
    """
    parts = [float(x) for x in spec.strip().lower().split("x")]
    if len(parts) == 2:
        shape = "round"
        dia, thick = parts
        w = dia + clearance_mm
        l = dia + clearance_mm
    elif len(parts) == 3:
        shape = "bar"
        length, width, thick = parts
        l = length + clearance_mm
        w = width + clearance_mm
        dia = 0.0
    else:
        raise ValueError(f"Invalid magnet spec {spec!r}; use 'DxT' (e.g. '6x3') or 'LxWxT' (e.g. '10x5x2')")

    method = method.strip().lower()
    if method not in ("press", "embed"):
        raise ValueError(f"Unsupported magnet method {method!r}; expected press or embed")

    cav_h = thick + 0.15
    eps = 0.05
    if method == "press":
        z0 = -eps
        h = cav_h + eps
        pause_z = None
    else:
        z0 = embed_cover_mm
        h = cav_h
        pause_z = round(embed_cover_mm + cav_h, 3)

    if shape == "round":
        cutter = m3d.Manifold.cylinder(h, w * 0.5, w * 0.5, segments).translate((0.0, 0.0, z0))
    else:
        cutter = m3d.Manifold.cube((l, w, h), center=False).translate((-l * 0.5, -w * 0.5, z0))

    meta: Dict[str, Any] = {
        "spec": spec,
        "shape": shape,
        "method": method,
        "cavity_height_mm": round(cav_h, 3),
        "min_surrounding_wall_mm": 1.2,
    }
    if pause_z is not None:
        meta["pause_z_mm"] = pause_z
        meta["embed_cover_mm"] = embed_cover_mm
    return cutter, meta


def keyhole_hanger(
    head_dia: float = 9.0,
    shaft_dia: float = 4.5,
    depth: float = 5.5,
    slot_length: float = 10.0,
    neck_depth: float = 2.4,
    segments: int = 36,
) -> m3d.Manifold:
    """Rear wall-mount keyhole slot cutter opening at Z=0 into +Z (slot slides upward along +Y).

    Bottom entry bore at (0, 0) accepts the screw head; upper narrow channel at Y in [0, slot_length]
    retains the head inside the wider internal undercut at Z in [neck_depth, depth].
    """
    if head_dia <= shaft_dia + 1.0:
        raise ValueError("head_dia must exceed shaft_dia by at least 1.0mm")
    if depth <= neck_depth + 1.5:
        raise ValueError("depth must exceed neck_depth + 1.5mm for screw head retention")

    eps = 0.05
    # Entry hole for screw head
    entry = m3d.Manifold.cylinder(depth + eps, head_dia * 0.5, head_dia * 0.5, segments).translate((0.0, 0.0, -eps))
    # Narrow front shaft slot from y=0 to y=slot_length
    shaft_box = m3d.Manifold.cube((shaft_dia, slot_length, depth + eps), center=False).translate(
        (-shaft_dia * 0.5, 0.0, -eps)
    )
    shaft_top = m3d.Manifold.cylinder(depth + eps, shaft_dia * 0.5, shaft_dia * 0.5, segments).translate(
        (0.0, slot_length, -eps)
    )
    # Wider internal undercut behind neck_depth for the screw head
    undercut_h = depth - neck_depth
    head_box = m3d.Manifold.cube((head_dia, slot_length, undercut_h), center=False).translate(
        (-head_dia * 0.5, 0.0, neck_depth)
    )
    head_top = m3d.Manifold.cylinder(undercut_h, head_dia * 0.5, head_dia * 0.5, segments).translate(
        (0.0, slot_length, neck_depth)
    )
    return entry + shaft_box + shaft_top + head_box + head_top


def mx_switch_cutout(
    total_depth: float = 9.0,
    cutout_xy: float = 14.10,
    snap_lip_mm: float = 1.50,
    under_clearance_xy: float = 16.0,
) -> m3d.Manifold:
    """Proven Cherry MX / Gateron clicker switch cutout opening from top face at Z=total_depth down to Z=0.

    Top `snap_lip_mm` (1.50mm) holds the exact 14.10 x 14.10mm switch clip square; underneath expands
    to `under_clearance_xy` (16.0 x 16.0mm) with >= 6.0mm clear depth for the center stem and pins.
    """
    if total_depth < snap_lip_mm + 6.0:
        raise ValueError(f"total_depth ({total_depth}mm) must be >= snap_lip_mm + 6.0mm ({snap_lip_mm + 6.0}mm)")
    eps = 0.05
    top_sq = m3d.Manifold.cube((cutout_xy, cutout_xy, snap_lip_mm + 2 * eps), center=False).translate(
        (-cutout_xy * 0.5, -cutout_xy * 0.5, total_depth - snap_lip_mm - eps)
    )
    under_h = total_depth - snap_lip_mm + eps
    under_cav = m3d.Manifold.cube((under_clearance_xy, under_clearance_xy, under_h), center=False).translate(
        (-under_clearance_xy * 0.5, -under_clearance_xy * 0.5, -eps)
    )
    return top_sq + under_cav


def radial_magnet_pocket(
    spec: str = "6x3",
    outer_radius_mm: RadiusSpec = 25.0,
    inner_radius_mm: Optional[RadiusSpec] = None,
    clearance_mm: float = 0.20,
    extra_depth_mm: float = 0.20,
    min_inner_wall_mm: float = 1.2,
    add_flat_boss: bool = False,
    boss_seat_radius_mm: Optional[float] = None,
    boss_wall_mm: float = 1.6,
    azimuth_deg: float = 0.0,
    segments: int = 36,
) -> Tuple[m3d.Manifold, Optional[m3d.Manifold], Dict[str, Any]]:
    """Build a radial magnet pocket cutter (and optional flat seating boss) for curved or beveled cylindrical walls.

    Centered at Z=0 on the Z-axis cylinder, opening outward along -Y when azimuth_deg=0 (positive azimuth rotates CCW
    around +Z, placing -38 deg on viewer-left and +38 deg on viewer-right when facing -Y).

    Evaluates worst-case outer chord sagitta and inner cavity envelope across the entire vertical footprint
    z_rel in [-pocket_r, +pocket_r]. When add_flat_boss=True, union boss_solid onto the host BEFORE subtracting cutter:
        host = (host + boss) - cutter
    """
    parts = [float(x) for x in spec.strip().lower().split("x")]
    if len(parts) != 2:
        raise ValueError(f"radial_magnet_pocket expects a round 'DxT' spec (e.g. '6x3'), got {spec!r}")
    dia, thick = parts
    if dia <= 0.0 or thick <= 0.0:
        raise ValueError(f"Magnet diameter and thickness must be > 0, got {spec!r}")
    if clearance_mm < 0.0 or extra_depth_mm < 0.0 or min_inner_wall_mm < 0.0:
        raise ValueError("clearance_mm, extra_depth_mm, and min_inner_wall_mm must be >= 0")

    pocket_dia = dia + clearance_mm
    pocket_r = pocket_dia * 0.5
    pocket_depth = thick + extra_depth_mm

    # Sample the full circular footprint across z_rel in [-pocket_r, +pocket_r]
    n_samples = 25
    outer_radii = []
    outer_chords = []
    inner_radii = []
    for i in range(n_samples):
        z_rel = -pocket_r + (2.0 * pocket_r) * (i / (n_samples - 1))
        half_chord = math.sqrt(max(0.0, pocket_r * pocket_r - z_rel * z_rel))
        ro = _eval_radius_profile(outer_radius_mm, z_rel, pocket_r)
        if ro <= half_chord + 0.5:
            raise ValueError(
                f"Magnet pocket diameter {pocket_dia:.2f}mm is too wide for cylinder outer radius "
                f"{ro:.2f}mm at z_rel={z_rel:.2f}mm."
            )
        outer_radii.append(ro)
        outer_chords.append(math.sqrt(ro * ro - half_chord * half_chord))
        if inner_radius_mm is not None:
            inner_radii.append(_eval_radius_profile(inner_radius_mm, z_rel, pocket_r))

    r_outer_min_chord = min(outer_chords)
    r_outer_max = max(outer_radii)
    r_inner_max = max(inner_radii) if inner_radii else None
    sagitta_mm = max(ro - rc for ro, rc in zip(outer_radii, outer_chords))

    boss_solid: Optional[m3d.Manifold] = None
    if add_flat_boss:
        min_safe_seat = (
            (r_inner_max + min_inner_wall_mm + pocket_depth)
            if r_inner_max is not None
            else (r_outer_max + 0.5)
        )
        r_seat = float(boss_seat_radius_mm) if boss_seat_radius_mm is not None else max(r_outer_max + 0.5, min_safe_seat)
        if r_seat < r_outer_min_chord - 1e-6:
            raise ValueError(
                f"boss_seat_radius_mm ({r_seat:.2f}mm) must be >= min outer chord radius ({r_outer_min_chord:.2f}mm)."
            )
        r_bottom = r_seat - pocket_depth
        if r_inner_max is not None and (r_bottom - r_inner_max) < (min_inner_wall_mm - 1e-9):
            raise ValueError(
                f"Radial magnet boss bottom ({r_bottom:.2f}mm) leaves only {r_bottom - r_inner_max:.2f}mm "
                f"above inner cavity ({r_inner_max:.2f}mm); need >= {min_inner_wall_mm:.2f}mm. "
                "Increase boss_seat_radius_mm."
            )
        boss_r = pocket_r + max(0.8, float(boss_wall_mm))
        r_anchor_floor = (r_inner_max + min_inner_wall_mm) if r_inner_max is not None else 1.0
        r_anchor = max(r_anchor_floor, min(r_bottom - 1.5, r_outer_min_chord - 2.0))
        if r_anchor >= r_seat - 0.5:
            r_anchor = max(r_anchor_floor, r_seat - 1.5)
        boss_len = r_seat - r_anchor
        # Self-supporting 45-degree underside teardrop boss via convex hull of horizontal boss cylinder + lower anchor slice
        front_cyl = m3d.Manifold.cylinder(boss_len, boss_r, boss_r, segments).translate((0.0, 0.0, r_anchor)).rotate((90.0, 0.0, 0.0))
        lower_drop = max(1.0, r_seat - r_outer_min_chord + 1.0)
        anchor_disc = (
            m3d.Manifold.cylinder(min(1.5, boss_len), boss_r * 0.85, boss_r * 0.85, segments)
            .translate((0.0, 0.0, r_anchor))
            .rotate((90.0, 0.0, 0.0))
            .translate((0.0, 0.0, -lower_drop))
        )
        boss_solid = m3d.Manifold.batch_hull([front_cyl, anchor_disc])
        cutter_end = r_seat + 2.0
    else:
        r_seat = r_outer_min_chord
        r_bottom = r_outer_min_chord - pocket_depth
        if r_bottom <= 0.5:
            raise ValueError(
                f"Radial magnet pocket bottom ({r_bottom:.2f}mm) reaches cylinder axis; pass add_flat_boss=True."
            )
        if r_inner_max is not None and (r_bottom - r_inner_max) < (min_inner_wall_mm - 1e-9):
            raise ValueError(
                f"Flush radial magnet pocket bottom ({r_bottom:.2f}mm) leaves only {r_bottom - r_inner_max:.2f}mm "
                f"above inner radius ({r_inner_max:.2f}mm); need >= {min_inner_wall_mm:.2f}mm. "
                "Use add_flat_boss=True or thicken the outer wall."
            )
        cutter_end = r_outer_max + 2.0

    # Cylinder from z=r_bottom to z=cutter_end; rotate(+90 around X) maps +Z -> -Y
    cutter = (
        m3d.Manifold.cylinder(cutter_end - r_bottom, pocket_r, pocket_r, segments)
        .translate((0.0, 0.0, r_bottom))
        .rotate((90.0, 0.0, 0.0))
    )

    if abs(azimuth_deg) > 1e-9:
        cutter = cutter.rotate((0.0, 0.0, float(azimuth_deg)))
        if boss_solid is not None:
            boss_solid = boss_solid.rotate((0.0, 0.0, float(azimuth_deg)))

    remaining_wall = round(r_bottom - r_inner_max, 3) if r_inner_max is not None else None
    meta: Dict[str, Any] = {
        "spec": spec,
        "pocket_diameter_mm": round(pocket_dia, 3),
        "pocket_depth_mm": round(pocket_depth, 3),
        "r_bottom_mm": round(r_bottom, 3),
        "r_outer_min_chord_mm": round(r_outer_min_chord, 3),
        "r_outer_max_mm": round(r_outer_max, 3),
        "r_inner_max_mm": round(r_inner_max, 3) if r_inner_max is not None else None,
        "remaining_inner_wall_mm": remaining_wall,
        "sagitta_mm": round(sagitta_mm, 3),
        "add_flat_boss": bool(add_flat_boss),
        "boss_seat_radius_mm": round(r_seat, 3) if add_flat_boss else None,
        "azimuth_deg": float(azimuth_deg),
        "boolean_order": "(host + boss) - cutter" if add_flat_boss else "host - cutter",
    }
    return cutter, boss_solid, meta


def flat_inlay_pocket_on_cylinder(
    width_mm: float,
    height_mm: float,
    tile_thickness_mm: float,
    outer_radius_mm: RadiusSpec,
    corner_radius_mm: float = 2.5,
    clearance_xy_mm: float = 0.30,
    depth_margin_mm: float = 0.20,
    inner_radius_mm: Optional[RadiusSpec] = None,
    min_inner_wall_mm: float = 1.2,
    with_bezel: bool = False,
    bezel_wall_mm: float = 2.0,
    bezel_seat_y_mm: Optional[float] = None,
    azimuth_deg: float = 0.0,
) -> Tuple[m3d.Manifold, Optional[m3d.Manifold], Dict[str, Any]]:
    """Build a flat-tile recess cutter (and optional self-supporting surround bezel) on a curved or tapered body.

    Centered at Z=0 opening along -Y (when azimuth_deg=0). Evaluates worst-case outer chord depth and inner cavity
    envelope across the full vertical tile height z_rel in [-pocket_h/2, +pocket_h/2]. When with_bezel=True, union
    bezel_solid onto the host BEFORE subtracting pocket_cutter:
        host = (host + bezel) - pocket_cutter
    """
    if width_mm <= 0.0 or height_mm <= 0.0 or tile_thickness_mm <= 0.0:
        raise ValueError("width_mm, height_mm, and tile_thickness_mm must be > 0")
    if clearance_xy_mm < 0.0 or depth_margin_mm < 0.0 or min_inner_wall_mm < 0.0:
        raise ValueError("clearance_xy_mm, depth_margin_mm, and min_inner_wall_mm must be >= 0")

    pocket_w = float(width_mm) + 2.0 * float(clearance_xy_mm)
    pocket_h = float(height_mm) + 2.0 * float(clearance_xy_mm)
    half_w = pocket_w * 0.5
    half_h = pocket_h * 0.5
    pocket_depth = float(tile_thickness_mm) + float(depth_margin_mm)

    n_samples = 25
    outer_radii = []
    outer_chords = []
    inner_radii = []
    for i in range(n_samples):
        z_rel = -half_h + (2.0 * half_h) * (i / (n_samples - 1))
        ro = _eval_radius_profile(outer_radius_mm, z_rel, half_h)
        outer_radii.append(ro)
        if ro > half_w + 0.5:
            outer_chords.append(math.sqrt(ro * ro - half_w * half_w))
        elif not with_bezel:
            raise ValueError(
                f"Flat inlay pocket width {pocket_w:.2f}mm exceeds safe cylinder width for outer radius "
                f"{ro:.2f}mm at z_rel={z_rel:.2f}mm. Narrow the tile or set with_bezel=True."
            )
        else:
            outer_chords.append(0.0)
        if inner_radius_mm is not None:
            inner_radii.append(_eval_radius_profile(inner_radius_mm, z_rel, half_h))

    y_chord_min = min(outer_chords)
    r_outer_max = max(outer_radii)
    r_inner_max = max(inner_radii) if inner_radii else None

    bezel_solid: Optional[m3d.Manifold] = None
    if with_bezel:
        min_safe_seat = (
            (r_inner_max + min_inner_wall_mm + pocket_depth)
            if r_inner_max is not None
            else (r_outer_max + 0.5)
        )
        y_seat = float(bezel_seat_y_mm) if bezel_seat_y_mm is not None else max(r_outer_max + 0.5, min_safe_seat)
        y_back = y_seat - pocket_depth
        if r_inner_max is not None and (y_back - r_inner_max) < (min_inner_wall_mm - 1e-9):
            raise ValueError(
                f"Bezel pocket back ({y_back:.2f}mm) leaves only {y_back - r_inner_max:.2f}mm above inner cavity "
                f"({r_inner_max:.2f}mm); need >= {min_inner_wall_mm:.2f}mm. Increase bezel_seat_y_mm."
            )
        bw = pocket_w + 2.0 * float(bezel_wall_mm)
        bh = pocket_h + 2.0 * float(bezel_wall_mm)
        br = corner_radius_mm + float(bezel_wall_mm)
        y_anchor_floor = (r_inner_max + min_inner_wall_mm) if r_inner_max is not None else 1.0
        y_anchor = max(y_anchor_floor, min(y_back - 1.5, max(1.0, y_chord_min - 1.5)))
        if y_anchor >= y_seat - 0.5:
            y_anchor = max(y_anchor_floor, y_seat - 1.5)
        bezel_len = y_seat - y_anchor
        front_cs = _rounded_rect_cs(bw, bh, br, seg=8)
        front_box = m3d.Manifold.extrude(front_cs, bezel_len).translate((0.0, 0.0, y_anchor)).rotate((90.0, 0.0, 0.0))
        lower_drop = max(1.0, y_seat - max(y_chord_min, y_anchor) + 1.0)
        anchor_slab = (
            m3d.Manifold.extrude(_rounded_rect_cs(bw * 0.92, bh * 0.92, br * 0.9, seg=8), min(1.5, bezel_len))
            .translate((0.0, 0.0, y_anchor))
            .rotate((90.0, 0.0, 0.0))
            .translate((0.0, 0.0, -lower_drop))
        )
        bezel_solid = m3d.Manifold.batch_hull([front_box, anchor_slab])
        cutter_end = y_seat + 2.0
    else:
        y_seat = y_chord_min
        y_back = y_chord_min - pocket_depth
        if y_back <= 0.5:
            raise ValueError(
                f"Flush flat inlay pocket back ({y_back:.2f}mm) reaches cylinder center; narrow the tile or pass with_bezel=True."
            )
        if r_inner_max is not None and (y_back - r_inner_max) < (min_inner_wall_mm - 1e-9):
            raise ValueError(
                f"Flush flat inlay pocket back ({y_back:.2f}mm) leaves only {y_back - r_inner_max:.2f}mm "
                f"above inner cavity ({r_inner_max:.2f}mm); need >= {min_inner_wall_mm:.2f}mm. "
                "Narrow the tile or set with_bezel=True."
            )
        cutter_end = r_outer_max + 2.0

    pocket_cs = _rounded_rect_cs(pocket_w, pocket_h, corner_radius_mm + clearance_xy_mm, seg=8)
    pocket_cutter = (
        m3d.Manifold.extrude(pocket_cs, cutter_end - y_back)
        .translate((0.0, 0.0, y_back))
        .rotate((90.0, 0.0, 0.0))
    )

    if abs(azimuth_deg) > 1e-9:
        pocket_cutter = pocket_cutter.rotate((0.0, 0.0, float(azimuth_deg)))
        if bezel_solid is not None:
            bezel_solid = bezel_solid.rotate((0.0, 0.0, float(azimuth_deg)))

    remaining_wall = round(y_back - r_inner_max, 3) if r_inner_max is not None else None
    meta: Dict[str, Any] = {
        "pocket_width_mm": round(pocket_w, 3),
        "pocket_height_mm": round(pocket_h, 3),
        "pocket_depth_mm": round(pocket_depth, 3),
        "y_back_mm": round(y_back, 3),
        "y_chord_min_mm": round(y_chord_min, 3),
        "r_outer_max_mm": round(r_outer_max, 3),
        "r_inner_max_mm": round(r_inner_max, 3) if r_inner_max is not None else None,
        "remaining_inner_wall_mm": remaining_wall,
        "with_bezel": bool(with_bezel),
        "bezel_seat_y_mm": round(y_seat, 3) if with_bezel else None,
        "azimuth_deg": float(azimuth_deg),
        "boolean_order": "(host + bezel) - pocket_cutter" if with_bezel else "host - pocket_cutter",
    }
    return pocket_cutter, bezel_solid, meta


_FACE_TO_KEY_AXIS: Dict[str, Tuple[str, float]] = {
    "-Y": ("-X", 180.0),
    "+Y": ("+X", 0.0),
    "+X": ("-Y", -90.0),
    "-X": ("+Y", 90.0),
}


def windup_walker_cavity(
    collar_od_mm: float = 30.0,
    collar_height_mm: float = 8.8,
    dome_lower_od_mm: float = 27.5,
    dome_upper_od_mm: float = 21.0,
    dome_height_mm: float = 36.5,
    key_z_mm: float = 10.5,
    key_knob_dia_mm: float = 9.5,
    face_dir: str = "-Y",
    radial_clearance_mm: float = 0.25,
    rib_count: int = 6,
    rib_interference_mm: float = 0.15,
    rib_width_mm: float = 1.6,
    lead_in_chamfer_mm: float = 1.0,
    top_pad_clearance_mm: float = 0.25,
    key_slot_width_mm: float = 11.6,
    keyway_outer_radius_mm: float = 30.0,
    roof_mode: str = "stepped_ring",
    segments: int = 48,
) -> Tuple[m3d.Manifold, Dict[str, Any]]:
    """Build a calibrated clockwork wind-up walker cavity cutter with forward-walking keyway, friction ribs, and dome stop.

    Verifies the forward-walking right-hand rule (key on character's right / viewer's left: face='-Y' -> key='-X').
    Subtracts inward-projecting crush/friction ribs from the cavity cutter BEFORE unioning the through-wall arched
    keyway slot so ribs grip the tapered dome snugly without ever obstructing the wind-up key.
    """
    face_norm = face_dir.strip().upper()
    if face_norm not in _FACE_TO_KEY_AXIS:
        raise ValueError(f"Unsupported face_dir {face_dir!r}; choose from {sorted(_FACE_TO_KEY_AXIS)}")
    roof_norm = roof_mode.strip().lower()
    if roof_norm not in ("stepped_ring", "bridged_flat"):
        raise ValueError(f"Unsupported roof_mode {roof_mode!r}; expected 'stepped_ring' or 'bridged_flat'")
    if collar_od_mm <= 0 or dome_lower_od_mm <= 0 or dome_upper_od_mm <= 0 or dome_height_mm <= collar_height_mm + 2.0:
        raise ValueError("Invalid walker dome dimensions; dome_height_mm must exceed collar_height_mm + 2.0mm")
    if radial_clearance_mm < 0 or rib_interference_mm < 0 or rib_count < 0:
        raise ValueError("radial_clearance_mm, rib_interference_mm, and rib_count must be >= 0")
    if key_slot_width_mm < key_knob_dia_mm + 1.0:
        raise ValueError(
            f"key_slot_width_mm ({key_slot_width_mm:.2f}mm) must be >= key_knob_dia_mm + 1.0mm ({key_knob_dia_mm + 1.0:.2f}mm)"
        )

    key_axis, key_rot_deg = _FACE_TO_KEY_AXIS[face_norm]
    r_col = collar_od_mm * 0.5 + radial_clearance_mm
    r_dome_low = dome_lower_od_mm * 0.5 + radial_clearance_mm
    r_dome_high = dome_upper_od_mm * 0.5 + radial_clearance_mm
    top_contact_z = dome_height_mm + top_pad_clearance_mm
    z_trans = collar_height_mm + 1.0

    # 2D revolved cavity profile (radius, height); Manifold.revolve revolves around +Z
    pts = [
        (0.0, -0.5),
        (r_col + lead_in_chamfer_mm, -0.5),
        (r_col + lead_in_chamfer_mm, 0.0),
        (r_col, max(0.2, lead_in_chamfer_mm)),
        (r_col, collar_height_mm),
        (r_dome_low, z_trans),
        (r_dome_high, top_contact_z),
    ]
    if roof_norm == "stepped_ring":
        ring_width = min(2.5, max(1.2, r_dome_high * 0.25))
        r_ring_inner = max(2.0, r_dome_high - ring_width)
        apex_z = top_contact_z + r_ring_inner
        pts.extend([(r_ring_inner, top_contact_z), (0.0, apex_z)])
    else:
        apex_z = top_contact_z
        pts.append((0.0, top_contact_z))

    cavity = m3d.Manifold.revolve(m3d.CrossSection([pts]), circular_segments=segments)

    # Subtract inward-projecting vertical friction ribs from the cavity cutter so they remain solid inside the shell.
    # Rib total radial projection from the cleared cavity wall = radial_clearance_mm + rib_interference_mm.
    rib_proj = radial_clearance_mm + rib_interference_mm
    if rib_count > 0 and rib_proj > 0.05:
        z_rib_bot = z_trans + 1.0
        z_rib_top = top_contact_z - 1.0
        if z_rib_top > z_rib_bot + 2.0:
            # Interpolate tapered dome cavity wall radius at z_rib_bot and z_rib_top
            def _r_wall(z_val: float) -> float:
                u = (z_val - z_trans) / (top_contact_z - z_trans)
                return r_dome_low + (r_dome_high - r_dome_low) * u

            r_bot_wall = _r_wall(z_rib_bot)
            r_top_wall = _r_wall(z_rib_top)
            rib_chamfer = min(2.0, (z_rib_top - z_rib_bot) * 0.25)
            r_chamfer_wall = _r_wall(z_rib_bot + rib_chamfer)
            # 2D rib cross-section in XZ (extruded along Y by rib_width_mm): inner face sits parallel to dome at r_wall - rib_proj
            rib_xz = [
                (r_bot_wall + 1.0, z_rib_bot),
                (r_top_wall + 1.0, z_rib_top),
                (r_top_wall - rib_proj, z_rib_top),
                (r_chamfer_wall - rib_proj, z_rib_bot + rib_chamfer),
                (r_bot_wall, z_rib_bot),
            ]
            # Extrude along +Z by rib_width_mm, center, then rotate(+90 around X) so profile (x, z_prof) -> (x, y_width, z_prof)
            rib_proto = (
                m3d.Manifold.extrude(m3d.CrossSection([rib_xz]), rib_width_mm)
                .translate((0.0, 0.0, -rib_width_mm * 0.5))
                .rotate((90.0, 0.0, 0.0))
            )
            ribs = None
            for k in range(rib_count):
                ang = (360.0 * k) / rib_count
                rk = rib_proto.rotate((0.0, 0.0, ang))
                ribs = rk if ribs is None else (ribs + rk)
            if ribs is not None:
                cavity = cavity - ribs

    # Union the through-wall arched keyway AFTER subtracting ribs so ribs can never block the wind-up key
    arch_r = key_slot_width_mm * 0.5
    arch_center_z = max(key_z_mm + key_knob_dia_mm * 0.5, key_z_mm + arch_r * 0.4)
    key_len = max(float(keyway_outer_radius_mm), r_col + 6.0)
    key_rect = m3d.Manifold.cube((key_len, key_slot_width_mm, arch_center_z + 0.5), center=False).translate(
        (0.0, -arch_r, -0.5)
    )
    key_arch = (
        m3d.Manifold.cylinder(key_len, arch_r, arch_r, 24)
        .rotate((0.0, 90.0, 0.0))
        .translate((0.0, 0.0, arch_center_z))
    )
    keyway = (key_rect + key_arch).rotate((0.0, 0.0, key_rot_deg))
    cavity = cavity + keyway

    meta: Dict[str, Any] = {
        "face_dir": face_norm,
        "key_axis": key_axis,
        "key_rot_deg": key_rot_deg,
        "collar_bore_dia_mm": round(2.0 * r_col, 3),
        "top_contact_z_mm": round(top_contact_z, 3),
        "apex_z_mm": round(apex_z, 3),
        "rib_count": int(rib_count),
        "rib_projection_mm": round(rib_proj, 3),
        "rib_interference_mm": round(rib_interference_mm, 3),
        "roof_mode": roof_norm,
        "requires_bridge_coupon_check": roof_norm == "bridged_flat",
        "recommended_max_shell_weight_g": 20.0,
        "recommended_max_shell_height_mm": 52.0,
    }
    return cavity, meta
