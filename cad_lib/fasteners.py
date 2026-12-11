"""Support-free fastener cutters: sacrificial-bridge counterbores, hex nut pockets, and roofed horizontal holes."""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, Tuple

import manifold3d as m3d

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import bambu_measurements  # noqa: E402


def counterbore(
    hole_dia: float,
    head_dia: float,
    head_depth: float,
    depth: float,
    layer_height: float = 0.20,
    segments: int = 48,
) -> m3d.Manifold:
    """Bed-side counterbore cutter with 2 sacrificial bridge layers so the upper hole prints support-free.

    Mouth sits at Z=0 and extends upward along +Z to `depth`.
    Two sacrificial layers (a slot across the wider pocket, then a 90-degree square slot) bridge
    straight across the pocket so the smaller screw bore never starts in mid-air.
    """
    if hole_dia <= 0 or head_dia <= hole_dia:
        raise ValueError(f"Expected 0 < hole_dia < head_dia, got hole_dia={hole_dia}, head_dia={head_dia}")
    if head_depth <= 0 or depth <= head_depth + 2.0 * layer_height:
        raise ValueError(
            f"depth ({depth}) must exceed head_depth ({head_depth}) + 2 sacrificial layers ({2 * layer_height})"
        )

    eps = 0.05
    head_cyl = m3d.Manifold.cylinder(head_depth + eps, head_dia * 0.5, head_dia * 0.5, segments).translate((0, 0, -eps))
    # Bridge layer 1: full-pocket-wide slot along X, width = hole_dia along Y (spans pocket cleanly in straight bridges)
    slot1 = m3d.Manifold.cube((head_dia + 0.02, hole_dia, layer_height + eps), center=False).translate(
        (-head_dia * 0.5 - 0.01, -hole_dia * 0.5, head_depth - eps * 0.5)
    )
    # Clip slot1 to head_dia cylinder so it never breaks outside the pocket wall
    slot1_clip = m3d.Manifold.cylinder(layer_height + 2 * eps, head_dia * 0.5, head_dia * 0.5, segments).translate(
        (0, 0, head_depth - eps)
    )
    step1 = slot1 ^ slot1_clip

    # Bridge layer 2: square opening hole_dia x hole_dia directly above slot1
    step2 = m3d.Manifold.cube((hole_dia, hole_dia, layer_height + eps), center=False).translate(
        (-hole_dia * 0.5, -hole_dia * 0.5, head_depth + layer_height - eps * 0.5)
    )

    # Upper clearance bore starts cleanly on top of the two bridged layers
    z_bore = head_depth + 2.0 * layer_height
    bore = m3d.Manifold.cylinder(depth - z_bore + eps, hole_dia * 0.5, hole_dia * 0.5, segments).translate(
        (0, 0, z_bore - eps * 0.5)
    )
    return head_cyl + step1 + step2 + bore


def nut_pocket(
    size: str,
    depth: float,
    embed: bool = False,
    layer_height: float = 0.20,
    clearance_mm: float = 0.20,
    segments: int = 48,
) -> Tuple[m3d.Manifold, Dict[str, Any]]:
    """ISO hex nut pocket (sized across flats + clearance) with sacrificial bridge steps or embedded pause cavity.

    Returns (cutter_manifold, metadata_dict). When embed=True, metadata includes recommended pause_z_mm.
    """
    spec = bambu_measurements.ISO_FASTENERS[size.strip().upper()]
    across_flats = spec["nut_across_flats_mm"] + clearance_mm
    circum_radius = across_flats / math.sqrt(3.0)
    nut_h = spec["nut_thickness_mm"] + 0.20
    bore_dia = spec["clearance_medium_mm"]
    eps = 0.05

    if embed:
        # Closed cavity 0.6mm above Z=0 bed; pause right at the top of the nut cavity to drop the nut in.
        cover = 0.60
        hex_cav = m3d.Manifold.cylinder(nut_h, circum_radius, circum_radius, 6).translate((0, 0, cover))
        bore = m3d.Manifold.cylinder(depth + 2 * eps, bore_dia * 0.5, bore_dia * 0.5, segments).translate((0, 0, -eps))
        return hex_cav + bore, {
            "size": size.upper(),
            "method": "embed",
            "across_flats_mm": round(across_flats, 3),
            "pause_z_mm": round(cover + nut_h, 3),
        }

    if depth <= nut_h + 2.0 * layer_height:
        raise ValueError(f"depth ({depth}) must exceed nut thickness ({nut_h}) + 2 bridge layers")

    hex_pkt = m3d.Manifold.cylinder(nut_h + eps, circum_radius, circum_radius, 6).translate((0, 0, -eps))
    # Two sacrificial bridge layers between hex pocket and upper screw bore
    slot1 = m3d.Manifold.cube((across_flats * 1.15, bore_dia, layer_height + eps), center=False).translate(
        (-across_flats * 0.575, -bore_dia * 0.5, nut_h - eps * 0.5)
    )
    hex_clip = m3d.Manifold.cylinder(layer_height + 2 * eps, circum_radius, circum_radius, 6).translate((0, 0, nut_h - eps))
    step1 = slot1 ^ hex_clip
    step2 = m3d.Manifold.cube((bore_dia, bore_dia, layer_height + eps), center=False).translate(
        (-bore_dia * 0.5, -bore_dia * 0.5, nut_h + layer_height - eps * 0.5)
    )
    z_bore = nut_h + 2.0 * layer_height
    bore = m3d.Manifold.cylinder(depth - z_bore + eps, bore_dia * 0.5, bore_dia * 0.5, segments).translate(
        (0, 0, z_bore - eps * 0.5)
    )
    return hex_pkt + step1 + step2 + bore, {
        "size": size.upper(),
        "method": "bed_pocket",
        "across_flats_mm": round(across_flats, 3),
        "nut_depth_mm": round(nut_h, 3),
    }


def horizontal_hole(
    diameter: float,
    length: float,
    roof_threshold_mm: float = 16.0,
    segments: int = 48,
) -> m3d.Manifold:
    """Horizontal hole cutter along +Y (centered at X=0, Z=0).

    Stays circular up to 16mm diameter (short bridges print clean); above 16mm adds a 30-degree
    self-supporting roof crown along +Z so large horizontal bores never sag.
    """
    if diameter < 2.0:
        raise ValueError(f"Printed horizontal hole diameter must be >= 2.0mm, got {diameter}")
    if length <= 0:
        raise ValueError(f"length must be > 0, got {length}")

    r = diameter * 0.5
    if diameter <= roof_threshold_mm:
        cyl = m3d.Manifold.cylinder(length, r, r, segments)
        # Rotate +Z axis onto +Y axis so hole runs along +Y with +Z up
        return cyl.rotate((-90.0, 0.0, 0.0))

    # Build 2D cross-section in XZ (circle with 30-deg tangent roof above y=r*sin(30))
    # Tangent point on circle for 30-deg roof slope: normal angle = 60 deg from horizontal -> (r*cos(60), r*sin(60))
    # Actually a roof rising at 30 deg from horizontal has tangent normal at 60 deg from +X:
    # point on circle at alpha = 60 deg: x = r * cos(60) = 0.5*r, z = r * sin(60) = 0.866*r; apex at x=0, z = r / sin(60).
    alpha = math.radians(60.0)
    pts = []
    # Arc from alpha (60 deg) around bottom to 180 - alpha (120 deg) goes the long way; build CCW from -240 to +60 deg:
    start_ang = math.radians(120.0)
    end_ang = math.radians(420.0)  # 60 deg + 360
    for i in range(segments + 1):
        ang = start_ang + (end_ang - start_ang) * (i / segments)
        pts.append((r * math.cos(ang), r * math.sin(ang)))
    apex_z = r / math.sin(alpha)
    pts.append((0.0, apex_z))

    cs = m3d.CrossSection([pts])
    extruded = m3d.Manifold.extrude(cs, length)
    # Extruded along +Z with profile in XY; rotate so profile Y becomes +Z and extrusion Z becomes +Y
    return extruded.rotate((90.0, 0.0, 0.0)).translate((0.0, length, 0.0))


def fastener_hole(
    size: str,
    depth: float,
    kind: str = "clearance",
    layer_height: float = 0.20,
    insert_dia: float | None = None,
    segments: int = 48,
) -> m3d.Manifold:
    """ISO fastener hole cutter extending along +Z from mouth at Z=0.

    Supported kinds: clearance, counterbore, countersink, nut, insert.
    """
    spec = bambu_measurements.ISO_FASTENERS[size.strip().upper()]
    kind = kind.strip().lower()
    eps = 0.05

    if kind == "clearance":
        r = spec["clearance_medium_mm"] * 0.5
        return m3d.Manifold.cylinder(depth + eps, r, r, segments).translate((0, 0, -eps * 0.5))
    if kind == "counterbore":
        return counterbore(
            hole_dia=spec["clearance_medium_mm"],
            head_dia=spec["cap_head_dia_mm"] + 0.4,
            head_depth=spec["cap_head_height_mm"] + layer_height,
            depth=depth,
            layer_height=layer_height,
            segments=segments,
        )
    if kind == "countersink":
        r_bore = spec["clearance_medium_mm"] * 0.5
        r_head = (spec["flat_head_dia_mm"] + 0.4) * 0.5
        cone_h = max(0.5, r_head - r_bore)  # 90-degree cone (45-degree half-angle)
        cone = m3d.Manifold.cylinder(cone_h + eps, r_head, r_bore, segments).translate((0, 0, -eps))
        bore = m3d.Manifold.cylinder(depth + eps, r_bore, r_bore, segments).translate((0, 0, -eps * 0.5))
        return cone + bore
    if kind == "nut":
        cutter, _ = nut_pocket(size, depth=depth, embed=False, layer_height=layer_height, segments=segments)
        return cutter
    if kind == "insert":
        # Default common brass heat-set insert hole size if user did not pass vendor bag dia
        dia = float(insert_dia) if insert_dia is not None else round(spec["thread_mm"] + 1.2, 2)
        return m3d.Manifold.cylinder(depth + eps, dia * 0.5, dia * 0.5, segments).translate((0, 0, -eps * 0.5))
    raise ValueError(f"Unknown fastener kind {kind!r}; expected clearance, counterbore, countersink, nut, or insert")
