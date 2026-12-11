#!/usr/bin/env python3
"""
Starter template: parametric Cherry / OUTEMU MX mechanical switch clicker wall plaque
(shadow-box frame + exact 14.10 x 14.10 mm MX snap socket + centered keyhole hanger +
4 Command-strip recesses + support-free domed MX keycap).

Requires optional CAD stack: pip install -r requirements-cad.txt

Usage:
  python3 examples/mx_clicker_plaque_starter.py --outdir out/my_clicker
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import manifold3d as m3d
import numpy as np
import trimesh


# Proven Bambu Lab P2S PLA mechanical tolerances (mm)
FRAME_W, FRAME_H, FRAME_R = 140.0, 176.0, 8.0
BACK_WALL = 1.60
PIN_CAVITY_W, PIN_CAVITY_H = 16.00, 9.50
PLATE_THICK = 1.50
CUTOUT_W = 14.10
Z_SHELF_BOT = BACK_WALL + PIN_CAVITY_H
Z_SHELF_TOP = Z_SHELF_BOT + PLATE_THICK
Z_POCKET_FLOOR = 17.60
Z_FRAME_TOP = 22.80
POCKET_W, POCKET_H, POCKET_CY = 122.00, 118.00, 21.00

CAP_OD = 21.60
CAP_R = CAP_OD / 2.0
CAP_H = 11.20
WELL_R = CAP_R + 0.60  # 0.60 mm radial clearance all around for glue-free dry-fit & zero rub
STEM_R = 5.45 / 2.0
CROSS_LEN, CROSS_W, CROSS_DEPTH = 4.20, 1.32, 4.20


def rounded_rect_cs(w: float, h: float, r: float, seg: int = 14) -> m3d.CrossSection:
    hw, hh = w / 2.0, h / 2.0
    r = min(r, hw - 0.1, hh - 0.1)
    pts = []
    for cx, cy, a0, a1 in [
        (hw - r, hh - r, 0.0, math.pi / 2),
        (-hw + r, hh - r, math.pi / 2, math.pi),
        (-hw + r, -hh + r, math.pi, 3 * math.pi / 2),
        (hw - r, -hh + r, 3 * math.pi / 2, 2 * math.pi),
    ]:
        for i in range(seg + 1):
            a = a0 + (a1 - a0) * (i / seg)
            pts.append([cx + r * math.cos(a), cy + r * math.sin(a)])
    return m3d.CrossSection([pts])


def save_manifold_npz(mf: m3d.Manifold, path: Path) -> None:
    mesh = mf.to_mesh()
    tm = trimesh.Trimesh(
        vertices=np.asarray(mesh.vert_properties[:, :3], dtype=np.float64),
        faces=np.asarray(mesh.tri_verts, dtype=np.int64),
        process=False,
    )
    if not tm.is_watertight:
        raise RuntimeError(f"Generated mesh {path.name} is not watertight!")
    np.savez_compressed(path, vertices=tm.vertices, faces=tm.faces)


def build_frame(switch_x: float = 0.0, switch_y: float = 21.0) -> m3d.Manifold:
    frame = rounded_rect_cs(FRAME_W, FRAME_H, FRAME_R).extrude(Z_FRAME_TOP)
    pocket = rounded_rect_cs(POCKET_W, POCKET_H, 2.25).extrude(8.0).translate([0.0, POCKET_CY, Z_POCKET_FLOOR])
    frame = frame - pocket

    # Exact Cherry / OUTEMU MX switch socket + pin cavity + travel well
    pin_cav = m3d.Manifold.cube([PIN_CAVITY_W, PIN_CAVITY_W, PIN_CAVITY_H + 0.08], center=True).translate([switch_x, switch_y, BACK_WALL + PIN_CAVITY_H / 2.0])
    mx_cut = m3d.Manifold.cube([CUTOUT_W, CUTOUT_W, PLATE_THICK + 0.20], center=True).translate([switch_x, switch_y, Z_SHELF_BOT + PLATE_THICK / 2.0])
    well = m3d.Manifold.cylinder(8.0, WELL_R, WELL_R, 96).translate([switch_x, switch_y, Z_SHELF_TOP])
    frame = frame - (pin_cav + mx_cut + well)

    # Top centered keyhole hanger (checked clear of switch cavity)
    kh_y = 74.0
    keyhole = (
        m3d.Manifold.cylinder(6.0, 4.6, 4.6, 48).translate([0.0, kh_y - 4.0, -0.2])
        + m3d.Manifold.cube([4.8, 8.0, 2.8], center=True).translate([0.0, kh_y, 1.2])
        + m3d.Manifold.cylinder(2.8, 2.4, 2.4, 32).translate([0.0, kh_y + 4.0, -0.2])
        + m3d.Manifold.cube([9.6, 8.0, 3.6], center=True).translate([0.0, kh_y, 4.0])
        + m3d.Manifold.cylinder(3.6, 4.8, 4.8, 48).translate([0.0, kh_y + 4.0, 2.2])
    )
    frame = frame - keyhole

    # 4 recessed Command-strip alignment channels on back corners
    for sx in (-46.0, 46.0):
        for sy in (-54.0, 54.0):
            frame = frame - m3d.Manifold.cube([16.5, 48.0, 0.8], center=True).translate([sx, sy, 0.0])
    return frame


def build_domed_mx_keycap() -> m3d.Manifold:
    cham = m3d.Manifold.cylinder(0.45, CAP_R - 0.45, CAP_R, 96)
    skirt = m3d.Manifold.cylinder(3.8, CAP_R, CAP_R, 96).translate([0.0, 0.0, 0.40])
    dome = m3d.Manifold.sphere(CAP_R, 96).scale([1.0, 1.0, (CAP_H - 3.8) / CAP_R]).translate([0.0, 0.0, 3.8])
    outer = cham + skirt + dome

    # Self-supporting 45-degree internal switch clearance cavity
    cav_r, cav_top_r, cav_str = 8.70, 4.80, 3.70
    hollow = (
        m3d.Manifold.cylinder(cav_str + 0.2, cav_r, cav_r, 96).translate([0.0, 0.0, -0.2])
        + m3d.Manifold.cylinder(cav_r - cav_top_r, cav_r, cav_top_r, 96).translate([0.0, 0.0, cav_str])
    )
    stem = m3d.Manifold.cylinder(9.0, STEM_R, STEM_R, 48)
    ribs = (m3d.Manifold.cube([cav_r * 2.0, 1.2, 3.6], center=True) + m3d.Manifold.cube([1.2, cav_r * 2.0, 3.6], center=True)).translate([0.0, 0.0, 6.1])
    cross = (
        m3d.Manifold.cube([CROSS_LEN, CROSS_W, CROSS_DEPTH + 0.2], center=True).translate([0.0, 0.0, CROSS_DEPTH / 2.0 - 0.1])
        + m3d.Manifold.cube([CROSS_W, CROSS_LEN, CROSS_DEPTH + 0.2], center=True).translate([0.0, 0.0, CROSS_DEPTH / 2.0 - 0.1])
        + m3d.Manifold.cube([CROSS_LEN + 0.5, CROSS_W + 0.5, 0.7], center=True).translate([0.0, 0.0, 0.15])
        + m3d.Manifold.cube([CROSS_W + 0.5, CROSS_LEN + 0.5, 0.7], center=True).translate([0.0, 0.0, 0.15])
    )
    zclip = m3d.Manifold.cube([60.0, 60.0, 60.0], center=True).translate([0.0, 0.0, 30.0])
    return ((outer - hollow) + stem + (ribs ^ hollow) - cross) ^ zclip


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a parametric MX switch clicker wall plaque.")
    parser.add_argument("--outdir", required=True, help="Output directory for .npz meshes and plate manifest.")
    args = parser.parse_args()

    out_dir = Path(args.outdir)
    out_dir.mkdir(parents=True, exist_ok=True)
    save_manifold_npz(build_frame(), out_dir / "frame.npz")
    save_manifold_npz(build_domed_mx_keycap(), out_dir / "keycap.npz")

    manifest = {
        "plate_name": "MX Clicker Wall Plaque Frame + Keycap",
        "preset": "0.20mm Standard @BBL P2S",
        "layer_height": "0.2",
        "flush_multiplier": "0.85",
        "project_overrides": {
            "initial_layer_print_height": "0.2",
            "sparse_infill_density": "10%",
            "sparse_infill_pattern": "gyroid",
            "wall_loops": "2",
            "enable_support": "0",
            "brim_type": "no_brim",
        },
        "objects": [
            {
                "name": "Clicker_Wall_Frame",
                "extruder": 3,
                "transform": "1 0 0 0 1 0 0 0 1 82.0 102.0 0.0",
                "parts": [{"name": "Frame_Body", "source": "frame.npz", "extruder": 3}],
            },
            {
                "name": "Clicker_Keycap",
                "extruder": 4,
                "transform": "1 0 0 0 1 0 0 0 1 200.0 102.0 0.0",
                "parts": [{"name": "Keycap_Dome", "source": "keycap.npz", "extruder": 4}],
            },
        ],
    }
    (out_dir / "plate_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Built MX clicker plaque meshes + manifest in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
