"""Composable parametric FDM CAD primitives built on manifold3d (optional requirements-cad.txt stack)."""

from __future__ import annotations

from .exporters import export_multicolor_manifest, manifold_to_npz, manifold_to_stl
from .fasteners import counterbore, fastener_hole, horizontal_hole, nut_pocket
from .hardware import keyhole_hanger, magnet_pocket, mx_switch_cutout
from .mechanisms import corbel, snap_arm, stand_tilted
from .text_and_color import apply_color_region, grille_cutout, render_text_solid

__all__ = [
    "counterbore",
    "nut_pocket",
    "horizontal_hole",
    "fastener_hole",
    "magnet_pocket",
    "keyhole_hanger",
    "mx_switch_cutout",
    "snap_arm",
    "corbel",
    "stand_tilted",
    "render_text_solid",
    "apply_color_region",
    "grille_cutout",
    "manifold_to_stl",
    "manifold_to_npz",
    "export_multicolor_manifest",
]
