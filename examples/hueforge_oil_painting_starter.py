#!/usr/bin/env python3
"""
Starter template: convert any square/cropped image into a 0.08 mm 4-slab HueForge
("oil painting" impasto filament painting) tile for Bambu Lab P2S + AMS.

Requires optional CAD stack: pip install -r requirements-cad.txt

Usage:
  python3 examples/hueforge_oil_painting_starter.py \
    --input photo.png \
    --outdir out/my_painting \
    --size-mm 120.0

Outputs:
  - hueforge_optical_preview.png (Beer-Lambert optical simulation + raking impasto light)
  - slab_slot3_dark.npz, slab_slot2_mid_dark.npz, slab_slot4_mid_bright.npz, slab_slot1_white.npz
  - plate_manifest.json (ready for scripts/bambu_3mf_pack.py pack)
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import manifold3d as m3d
import numpy as np
import trimesh
from PIL import Image, ImageEnhance, ImageFilter
from scipy.ndimage import median_filter, zoom as nd_zoom


# Default Bambu PLA Basic 4-spool stack (Slot 3 Dark Blue -> Slot 2 Red -> Slot 4 Yellow -> Slot 1 White)
# Swap hex/TD values to match your live loaded AMS spools (bambu_preflight.py status).
DEFAULT_STACK = [
    {"name": "dark",       "slot": 3, "hex": "#0A2989", "td": 2.0, "layers": 7},   # 0.16 + 6*0.08 = 0.64 mm
    {"name": "mid_dark",   "slot": 2, "hex": "#C12E1F", "td": 4.0, "layers": 8},   # 0.64 -> 1.28 mm
    {"name": "mid_bright", "slot": 4, "hex": "#FEC600", "td": 6.0, "layers": 15},  # 1.28 -> 2.48 mm
    {"name": "highlight",  "slot": 1, "hex": "#FFFFFF", "td": 5.0, "layers": 6},   # 2.48 -> 2.96 mm
]


def hex_to_rgb01(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], dtype=np.float32) / 255.0


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * (c ** (1.0 / 2.4)) - 0.055)


def simulate_stack(stack_spec: list[dict], layer_h: float = 0.08, first_h: float = 0.16):
    """Beer-Lambert optical simulation calibrated to filament Transmission Distance (TD)."""
    layer_entries = []
    for entry in stack_spec:
        for _ in range(entry["layers"]):
            layer_entries.append(entry)

    lin_cur = srgb_to_linear(hex_to_rgb01(layer_entries[0]["hex"])).copy()
    palette_srgb, heights = [], []
    z = 0.0
    for idx, entry in enumerate(layer_entries):
        dh = first_h if idx == 0 else layer_h
        z += dh
        lin_new = srgb_to_linear(hex_to_rgb01(entry["hex"]))
        if idx == 0:
            lin_cur = lin_new.copy()
        else:
            alpha = 1.0 - math.exp(-4.6 * dh / entry["td"])
            lin_cur = (1.0 - alpha) * lin_cur + alpha * lin_new
        palette_srgb.append(linear_to_srgb(lin_cur))
        heights.append(round(z, 4))
    return np.array(palette_srgb, dtype=np.float32), np.array(heights, dtype=np.float32)


def build_heightfield_manifold(z_grid: np.ndarray, size_mm: float) -> m3d.Manifold:
    H, W = z_grid.shape
    xs = np.linspace(-size_mm / 2.0, size_mm / 2.0, W, dtype=np.float64)
    ys = np.linspace(size_mm / 2.0, -size_mm / 2.0, H, dtype=np.float64)
    XX, YY = np.meshgrid(xs, ys)
    top_v = np.stack([XX.ravel(), YY.ravel(), z_grid.ravel().astype(np.float64)], axis=1)
    bot_v = np.stack([XX.ravel(), YY.ravel(), np.zeros(H * W, dtype=np.float64)], axis=1)
    verts = np.vstack([top_v, bot_v])

    r_idx = np.arange(H - 1)[:, None]
    c_idx = np.arange(W - 1)[None, :]
    v00 = r_idx * W + c_idx
    v01, v10, v11 = v00 + 1, v00 + W, v00 + W + 1
    off = H * W

    top_f1 = np.stack([v00, v10, v01], axis=-1).reshape(-1, 3)
    top_f2 = np.stack([v01, v10, v11], axis=-1).reshape(-1, 3)
    bot_f1 = np.stack([v00 + off, v01 + off, v10 + off], axis=-1).reshape(-1, 3)
    bot_f2 = np.stack([v01 + off, v11 + off, v10 + off], axis=-1).reshape(-1, 3)

    walls = []
    c = np.arange(W - 1)
    walls.extend([np.stack([c, c + 1, c + 1 + off], -1), np.stack([c, c + 1 + off, c + off], -1)])
    b_row = (H - 1) * W + c
    walls.extend([np.stack([b_row, b_row + 1 + off, b_row + 1], -1), np.stack([b_row, b_row + off, b_row + 1 + off], -1)])
    r = np.arange(H - 1)
    l_col = r * W
    walls.extend([np.stack([l_col, l_col + W + off, l_col + W], -1), np.stack([l_col, l_col + off, l_col + W + off], -1)])
    r_col = r * W + (W - 1)
    walls.extend([np.stack([r_col, r_col + W, r_col + W + off], -1), np.stack([r_col, r_col + W + off, r_col + off], -1)])

    faces = np.vstack([top_f1, top_f2, bot_f1, bot_f2] + walls).astype(np.uint32)
    mf = m3d.Manifold(m3d.Mesh(vert_properties=verts.astype(np.float32), tri_verts=faces))
    if mf.status() != m3d.Error.NoError:
        raise RuntimeError(f"Heightfield manifold error: {mf.status()}")
    return mf


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a 0.08mm HueForge oil-painting relief tile.")
    parser.add_argument("--input", required=True, help="Input image path (PNG/JPG).")
    parser.add_argument("--outdir", required=True, help="Output directory for .npz slabs, preview, and manifest.")
    parser.add_argument("--size-mm", type=float, default=120.0, help="Square tile width/height in mm (default 120).")
    args = parser.parse_args()

    out_dir = Path(args.outdir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Center-crop square + micro-contrast sharpening (creates crisp impasto brushstrokes)
    img = Image.open(args.input).convert("RGB")
    side = min(img.size)
    left = (img.width - side) // 2
    top = (img.height - side) // 2
    img = img.crop((left, top, left + side, top + side)).resize((480, 480), Image.Resampling.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.15)
    img = img.filter(ImageFilter.UnsharpMask(radius=2.0, percent=150, threshold=2))
    rgb = np.array(img, dtype=np.float32) / 255.0

    palette_srgb, heights = simulate_stack(DEFAULT_STACK)
    lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    p_lo, p_hi = float(np.percentile(lum, 2.0)), float(np.percentile(lum, 99.0))
    t = np.clip((lum - p_lo) / max(p_hi - p_lo, 1e-4), 0.0, 1.0)

    min_idx = DEFAULT_STACK[0]["layers"] - 1
    max_idx = len(heights) - 1
    layer_idx = np.rint(min_idx + (t ** 0.92) * (max_idx - min_idx)).astype(np.int16)
    layer_idx = median_filter(layer_idx, size=3)

    # Optical preview with subtle raking impasto shading
    sim = palette_srgb[layer_idx]
    z_hi = heights[layer_idx]
    gy, gx = np.gradient(z_hi)
    shade = np.clip(0.86 + 0.22 * ((-0.5 * (-gx * 2.2) - 0.5 * (-gy * 2.2) + 0.7) / np.sqrt((gx * 2.2) ** 2 + (gy * 2.2) ** 2 + 1.0)), 0.74, 1.10)
    preview = np.concatenate([rgb, np.clip(sim * shade[:, :, None], 0.0, 1.0)], axis=1)
    Image.fromarray((preview * 255).astype(np.uint8)).save(out_dir / "hueforge_optical_preview.png")

    # Resample to 0.40 mm grid pitch (matches 0.4 mm nozzle) and split into 4 watertight Z-slabs
    grid_res = max(64, int(round(args.size_mm / 0.40)))
    z_grid = nd_zoom(z_hi, grid_res / z_hi.shape[0], order=1)
    z_grid = np.clip(np.round(z_grid / 0.08) * 0.08, heights[min_idx], heights[-1])
    hf = build_heightfield_manifold(z_grid, args.size_mm)

    parts = []
    z_cursor = 0.0
    for idx, entry in enumerate(DEFAULT_STACK):
        band_h = (0.16 + (entry["layers"] - 1) * 0.08) if idx == 0 else (entry["layers"] * 0.08)
        z0, z1 = z_cursor, z_cursor + band_h + (0.20 if idx == len(DEFAULT_STACK) - 1 else 0.0)
        z_cursor += band_h
        slab_box = m3d.Manifold.cube([args.size_mm + 4.0, args.size_mm + 4.0, z1 - z0], center=True).translate([0.0, 0.0, (z0 + z1) / 2.0])
        slab_mesh = (hf ^ slab_box).to_mesh()
        tm = trimesh.Trimesh(vertices=np.asarray(slab_mesh.vert_properties[:, :3], dtype=np.float64), faces=np.asarray(slab_mesh.tri_verts, dtype=np.int64), process=False)
        fname = f"slab_slot{entry['slot']}_{entry['name']}.npz"
        np.savez_compressed(out_dir / fname, vertices=tm.vertices, faces=tm.faces)
        parts.append({"name": f"HueForge_{entry['name']}", "source": fname, "extruder": entry["slot"]})

    manifest = {
        "plate_name": "HueForge Oil Painting Tile (0.08mm)",
        "preset": "0.08mm High Quality @BBL P2S",
        "layer_height": "0.08",
        "flush_multiplier": "1.0",
        "project_overrides": {
            "initial_layer_print_height": "0.16",
            "sparse_infill_density": "100%",
            "sparse_infill_pattern": "alignedrectilinear",
            "wall_loops": "1",
            "top_shell_layers": "99",
            "bottom_shell_layers": "99",
            "enable_support": "0",
            "brim_type": "no_brim",
        },
        "objects": [
            {
                "name": "HueForge_Painting_Tile",
                "extruder": DEFAULT_STACK[0]["slot"],
                "transform": "1 0 0 0 1 0 0 0 1 128.0 112.0 0.0",
                "parts": parts,
            }
        ],
    }
    (out_dir / "plate_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Built HueForge slabs + manifest in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
