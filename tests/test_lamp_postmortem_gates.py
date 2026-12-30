#!/usr/bin/env python3
"""Regression tests for lamp post-mortem CAD, slice, and guide gates.

Covers:
1. Closed cord tunnel blocker (`cord_tunnel`) for permanently wired LED pucks (straight, rotated, beveled, open-top pass, blind dimple pass).
2. Translucent FDM diffuser occlusion (`translucent_occlusion`) on single-plate and multi-plate `--extra-plate` assemblies + `forbid_translucent_enclosure`.
3. Tiny loose part warning (`tiny_loose_part`, orientation-independent) and `bambu_guide.py` `small_parts_keep` chronology after `pause_insert`.
4. Fragile AMS swap band warning (`fragile_swap_band`) for tiny accents across slender cantilevered limbs.
5. `bambu_slice_gate.py` G-code support toolpath verification (`; FEATURE: Support` + `; TYPE:Support` + 0g advisory vs unavailable).
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import bambu_3mf_pack
import bambu_cad_preview
import bambu_guide
import bambu_slice_gate


def _require_cad():
    m3d = pytest.importorskip("manifold3d")
    import cad_lib
    return m3d, cad_lib


def _write_stl(mf: Any, path: Path) -> Path:
    _, cad_lib = _require_cad()
    cad_lib.manifold_to_stl(mf, path)
    return path


def _pack_plate(
    tmp_path: Path,
    name: str,
    objects: List[Dict[str, Any]],
    *,
    slot_materials: Dict[str, str] | None = None,
    project_overrides: Dict[str, Any] | None = None,
) -> Path:
    manifest: Dict[str, Any] = {
        "printer": "p2s",
        "objects": objects,
    }
    if slot_materials:
        manifest["slot_materials"] = slot_materials
    if project_overrides:
        manifest["project_overrides"] = project_overrides
    man_path = tmp_path / f"{name}_manifest.json"
    man_path.write_text(json.dumps(manifest), encoding="utf-8")
    out_3mf = tmp_path / f"{name}.3mf"
    bambu_3mf_pack.pack_from_manifest(man_path, out_3mf)
    return out_3mf


# ---------- 1. Closed Cord Tunnel Gate ----------

def test_cord_tunnel_blocks_closed_straight_rotated_and_beveled_tunnels(tmp_path: Path) -> None:
    m3d, _ = _require_cad()
    # A) Closed straight cord tunnel into 60.4mm LED puck well (reproduces v1 lamp base failure)
    base_cyl = m3d.Manifold.cylinder(16.0, 39.0, 39.0, 64)
    puck_well = m3d.Manifold.cylinder(15.0, 30.2, 30.2, 64).translate((0.0, 0.0, 2.0))
    closed_tunnel = m3d.Manifold.cube((7.4, 20.0, 7.0), center=True).translate((0.0, 34.0, 5.5))
    v1_closed = base_cyl - puck_well - closed_tunnel
    stl_closed = _write_stl(v1_closed, tmp_path / "closed_tunnel.stl")

    rcpt_closed = bambu_cad_preview.inspect_cad(
        stl_closed,
        hardware=["led_lamp_kit_001_rgb"],
        render_png=False,
        receipt_path=tmp_path / "closed_rcpt.json",
    )
    assert rcpt_closed["verdict"] == "BLOCKED"
    assert any(f["rule"] == "cord_tunnel" and f["severity"] == "fail" for f in rcpt_closed["findings"])

    # B) Narrower rotated cord tunnel at 37 deg (not axis-aligned!) must STILL be caught!
    rot_tunnel = m3d.Manifold.cube((6.0, 22.0, 6.0), center=True).translate((0.0, 34.0, 5.0)).rotate((0.0, 0.0, 37.0))
    stl_rot = _write_stl(base_cyl - puck_well - rot_tunnel, tmp_path / "rot_tunnel.stl")
    rcpt_rot = bambu_cad_preview.inspect_cad(
        stl_rot,
        hardware=["led_lamp_kit_001_rgb"],
        render_png=False,
        receipt_path=tmp_path / "rot_rcpt.json",
    )
    assert rcpt_rot["verdict"] == "BLOCKED"
    assert any(f["rule"] == "cord_tunnel" for f in rcpt_rot["findings"])

    # C) Beveled outer rim with closed tunnel must STILL be caught (probing multiple radial stations)!
    beveled = m3d.Manifold.cylinder(16.0, 40.0, 36.5, 64) - puck_well - closed_tunnel
    stl_bev = _write_stl(beveled, tmp_path / "bev_tunnel.stl")
    rcpt_bev = bambu_cad_preview.inspect_cad(
        stl_bev,
        hardware=["led_lamp_kit_001_rgb"],
        render_png=False,
        receipt_path=tmp_path / "bev_rcpt.json",
    )
    assert rcpt_bev["verdict"] == "BLOCKED"
    assert any(f["rule"] == "cord_tunnel" for f in rcpt_bev["findings"])

    # D) Large 110mm diameter base (where R=30.2mm puck well is at 0.55*r_outer) with closed tunnel must STILL be caught!
    wide_cyl = m3d.Manifold.cylinder(16.0, 55.0, 55.0, 64)
    wide_tunnel = m3d.Manifold.cube((7.4, 30.0, 7.0), center=True).translate((0.0, 42.0, 5.5))
    stl_wide = _write_stl(wide_cyl - puck_well - wide_tunnel, tmp_path / "wide_tunnel.stl")
    rcpt_wide = bambu_cad_preview.inspect_cad(
        stl_wide,
        hardware=["led_lamp_kit_001_rgb"],
        render_png=False,
        receipt_path=tmp_path / "wide_rcpt.json",
    )
    assert rcpt_wide["verdict"] == "BLOCKED"
    assert any(f["rule"] == "cord_tunnel" for f in rcpt_wide["findings"])


def test_cord_tunnel_passes_open_top_channel_and_blind_exterior_dimple(tmp_path: Path) -> None:
    m3d, cad_lib = _require_cad()
    # A) Open-top U-channel passes cleanly
    cutter = cad_lib.led_lamp_kit_001_well(base_height_mm=16.0, outer_radius_mm=39.0)["cutter"]
    open_base = m3d.Manifold.cylinder(16.0, 39.0, 39.0, 64) - cutter
    stl_open = _write_stl(open_base, tmp_path / "open_top.stl")
    rcpt_open = bambu_cad_preview.inspect_cad(
        stl_open,
        hardware=["led_lamp_kit_001_rgb"],
        render_png=False,
        receipt_path=tmp_path / "open_rcpt.json",
    )
    assert not any(f["rule"] == "cord_tunnel" for f in rcpt_open["findings"])

    # B) Blind decorative exterior dimple that does NOT connect to the interior puck well must NOT false-positive!
    base_cyl = m3d.Manifold.cylinder(16.0, 39.0, 39.0, 64)
    puck_well = m3d.Manifold.cylinder(15.0, 30.2, 30.2, 64).translate((0.0, 0.0, 2.0))
    # Shallow 2.5 mm dimple on the outer wall (Y = 36.5..40.0), leaving 6.3mm solid wall to the R=30.2 interior well!
    dimple = m3d.Manifold.cube((8.0, 4.0, 5.0), center=True).translate((0.0, 38.5, 6.0))
    stl_dimple = _write_stl(base_cyl - puck_well - dimple, tmp_path / "blind_dimple.stl")
    rcpt_dimple = bambu_cad_preview.inspect_cad(
        stl_dimple,
        hardware=["led_lamp_kit_001_rgb"],
        render_png=False,
        receipt_path=tmp_path / "dimple_rcpt.json",
    )
    assert not any(f["rule"] == "cord_tunnel" for f in rcpt_dimple["findings"])

    # C) Blind INTERIOR recess connected to puck well but sealed at the exterior wall must NOT false-positive!
    inner_recess = m3d.Manifold.cube((8.0, 6.0, 5.0), center=True).translate((0.0, 32.0, 6.0))
    stl_inner = _write_stl(base_cyl - puck_well - inner_recess, tmp_path / "blind_inner.stl")
    rcpt_inner = bambu_cad_preview.inspect_cad(
        stl_inner,
        hardware=["led_lamp_kit_001_rgb"],
        render_png=False,
        receipt_path=tmp_path / "inner_rcpt.json",
    )
    assert not any(f["rule"] == "cord_tunnel" for f in rcpt_inner["findings"])


# ---------- 2. Translucent Diffuser Occlusion Gate ----------

def test_translucent_occlusion_multi_plate_and_open_window_exemptions(tmp_path: Path) -> None:
    m3d, _ = _require_cad()
    # Closed hollow translucent cone (R=35 outer, R=33 inner, H=90) on Plate A
    cone_closed = (
        m3d.Manifold.cylinder(90.0, 35.0, 30.0, 48)
        - m3d.Manifold.cylinder(92.0, 33.0, 28.0, 48).translate((0.0, 0.0, -1.0))
    )
    # Hero figure standing in the middle (standoff ~23mm behind the front translucent wall!) on Plate B
    hero = m3d.Manifold.cylinder(40.0, 10.0, 10.0, 32).translate((0.0, 0.0, 20.0))

    stl_cone = _write_stl(cone_closed, tmp_path / "cone.stl")
    stl_hero = _write_stl(hero, tmp_path / "hero.stl")

    plate_a = _pack_plate(
        tmp_path,
        "plate_cone",
        [{"name": "Translucent_Cone", "extruder": 1, "parts": [{"name": "cone", "source": str(stl_cone), "extruder": 1}]}],
        slot_materials={"1": "pla-translucent"},
    )
    plate_b = _pack_plate(
        tmp_path,
        "plate_hero",
        [{"name": "Hero_Figure", "extruder": 1, "parts": [{"name": "hero", "source": str(stl_hero), "extruder": 1}]}],
        slot_materials={"1": "pla-glow"},
    )

    poses = {
        "poses": [
            {"object": "Translucent_Cone", "translate": [0.0, 0.0, 0.0]},
            {"object": "Hero_Figure", "translate": [0.0, 0.0, 0.0]},
        ],
        "allowed_contacts": [["Translucent_Cone", "Hero_Figure"]],
    }
    poses_path = tmp_path / "poses.json"
    poses_path.write_text(json.dumps(poses), encoding="utf-8")

    # Default mode: emits translucent_occlusion warning (verdict OK!)
    res_warn = bambu_cad_preview.assemble_check(
        plate_a,
        poses_path,
        additional_plates=[plate_b],
        render_png=False,
        receipt_path=tmp_path / "asm_warn.json",
    )
    assert res_warn["verdict"] == "OK"
    assert any(f["rule"] == "translucent_occlusion" and f["severity"] == "warn" for f in res_warn["findings"])
    assert any("translucent" in w.lower() for w in res_warn["warnings"])

    # With forbid_translucent_enclosure: true -> escalates to BLOCKED!
    poses_strict = dict(poses, forbid_translucent_enclosure=True)
    poses_strict_path = tmp_path / "poses_strict.json"
    poses_strict_path.write_text(json.dumps(poses_strict), encoding="utf-8")
    res_fail = bambu_cad_preview.assemble_check(
        plate_a,
        poses_strict_path,
        additional_plates=[plate_b],
        render_png=False,
        receipt_path=tmp_path / "asm_fail.json",
    )
    assert res_fail["verdict"] == "FAIL"
    assert any(f["rule"] == "translucent_occlusion" and f["severity"] == "fail" for f in res_fail["findings"])

    # Open-front window cutout facing -Y -> Hero is clearly visible (PASS with ZERO translucent_occlusion findings!)
    win_cut = m3d.Manifold.cube((30.0, 50.0, 50.0), center=True).translate((0.0, -30.0, 40.0))
    stl_open_cone = _write_stl(cone_closed - win_cut, tmp_path / "cone_window.stl")
    plate_open = _pack_plate(
        tmp_path,
        "plate_open_cone",
        [{"name": "Translucent_Cone", "extruder": 1, "parts": [{"name": "cone", "source": str(stl_open_cone), "extruder": 1}]}],
        slot_materials={"1": "pla-translucent"},
    )
    res_open = bambu_cad_preview.assemble_check(
        plate_open,
        poses_strict_path,
        additional_plates=[plate_b],
        render_png=False,
        receipt_path=tmp_path / "asm_open.json",
    )
    assert res_open["verdict"] == "OK"
    assert not any(f["rule"] == "translucent_occlusion" for f in res_open["findings"])

    # Thin translucent support stem in front (< 50% hit quorum) + direct-contact figure (< 4mm standoff) must NOT flag!
    thin_stem = m3d.Manifold.cylinder(40.0, 1.5, 1.5, 16).translate((0.0, -18.0, 20.0))
    stl_stem = _write_stl(thin_stem, tmp_path / "stem.stl")
    plate_stem = _pack_plate(
        tmp_path,
        "plate_stem",
        [{"name": "Translucent_Stem", "extruder": 1, "parts": [{"name": "stem", "source": str(stl_stem), "extruder": 1}]}],
        slot_materials={"1": "pla-translucent"},
    )
    poses_stem = {
        "poses": [
            {"object": "Translucent_Stem", "translate": [0.0, 0.0, 0.0]},
            {"object": "Hero_Figure", "translate": [0.0, 0.0, 0.0]},
        ],
        "forbid_translucent_enclosure": True,
    }
    poses_stem_path = tmp_path / "poses_stem.json"
    poses_stem_path.write_text(json.dumps(poses_stem), encoding="utf-8")
    res_stem = bambu_cad_preview.assemble_check(
        plate_stem,
        poses_stem_path,
        additional_plates=[plate_b],
        render_png=False,
        receipt_path=tmp_path / "asm_stem.json",
    )
    assert not any(f["rule"] == "translucent_occlusion" for f in res_stem["findings"])

    # Flush-mounted wall (< 4mm standoff, e.g. backlit lithophane) must NOT flag!
    flush_lens = m3d.Manifold.cube((30.0, 2.0, 50.0), center=True).translate((0.0, -12.0, 40.0))
    stl_flush = _write_stl(flush_lens, tmp_path / "flush_lens.stl")
    plate_flush = _pack_plate(
        tmp_path,
        "plate_flush",
        [{"name": "Flush_Lens", "extruder": 1, "parts": [{"name": "lens", "source": str(stl_flush), "extruder": 1}]}],
        slot_materials={"1": "pla-translucent"},
    )
    poses_flush = {
        "poses": [
            {"object": "Flush_Lens", "translate": [0.0, 0.0, 0.0]},
            {"object": "Hero_Figure", "translate": [0.0, 0.0, 0.0]},
        ],
        "forbid_translucent_enclosure": True,
    }
    poses_flush_path = tmp_path / "poses_flush.json"
    poses_flush_path.write_text(json.dumps(poses_flush), encoding="utf-8")
    res_flush = bambu_cad_preview.assemble_check(
        plate_flush,
        poses_flush_path,
        additional_plates=[plate_b],
        render_png=False,
        receipt_path=tmp_path / "asm_flush.json",
    )
    assert not any(f["rule"] == "translucent_occlusion" for f in res_flush["findings"])

    # Exact 4.0mm standoff MUST be caught (ray origin offset added back), and opaque hero with tiny translucent accent stays a hero!
    # Hollow box outer 32x32x60, inner 28x28x62 -> inner front wall at Y=-14.0, exact 4.0mm in front of flat-fronted hero at Y=-10.0!
    exact4_shell = (
        m3d.Manifold.cube((32.0, 32.0, 60.0), center=True).translate((0.0, 0.0, 40.0))
        - m3d.Manifold.cube((28.0, 28.0, 62.0), center=True).translate((0.0, 0.0, 40.0))
    )
    hero_box = m3d.Manifold.cube((16.0, 20.0, 40.0), center=True).translate((0.0, 0.0, 40.0))  # front face at exact Y=-10.0!
    stl_exact4 = _write_stl(exact4_shell, tmp_path / "exact4_shell.stl")
    stl_hero_box = _write_stl(hero_box, tmp_path / "hero_box.stl")
    plate_exact4 = _pack_plate(
        tmp_path,
        "plate_exact4",
        [{"name": "Exact4_Shell", "extruder": 1, "parts": [{"name": "shell", "source": str(stl_exact4), "extruder": 1}]}],
        slot_materials={"1": "pla-translucent"},
    )
    tiny_accent = _write_stl(m3d.Manifold.cube((2.0, 2.0, 2.0), center=True).translate((0.0, 0.0, 40.0)), tmp_path / "tiny_trans.stl")
    plate_hero_mixed = _pack_plate(
        tmp_path,
        "plate_hero_mixed",
        [
            {
                "name": "Hero_Figure",
                "extruder": 2,
                "parts": [
                    {"name": "hero_body", "source": str(stl_hero_box), "extruder": 2},
                    {"name": "tiny_gem", "source": str(tiny_accent), "extruder": 1},
                ],
            }
        ],
        slot_materials={"1": "pla-translucent", "2": "pla-glow"},
    )
    poses_exact4 = {
        "poses": [
            {"object": "Exact4_Shell", "translate": [0.0, 0.0, 0.0]},
            {"object": "Hero_Figure", "translate": [0.0, 0.0, 0.0]},
        ],
        "forbid_translucent_enclosure": True,
    }
    poses_exact4_path = tmp_path / "poses_exact4.json"
    poses_exact4_path.write_text(json.dumps(poses_exact4), encoding="utf-8")
    res_exact4 = bambu_cad_preview.assemble_check(
        plate_exact4,
        poses_exact4_path,
        additional_plates=[plate_hero_mixed],
        render_png=False,
        receipt_path=tmp_path / "asm_exact4.json",
    )
    assert res_exact4["verdict"] == "FAIL"
    assert any(f["rule"] == "translucent_occlusion" for f in res_exact4["findings"])

    # Greptile P1 #1 & #2 regressions:
    # (a) Shared single-entry translucent filament_settings_id across 4 colors still marks shell translucent
    shared_trans_3mf = tmp_path / "shared_trans_shell.3mf"
    with zipfile.ZipFile(plate_exact4, "r") as zin, zipfile.ZipFile(shared_trans_3mf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "Metadata/project_settings.config":
                cfg = json.loads(data.decode("utf-8"))
                cfg["filament_settings_id"] = ["Bambu PLA Translucent @BBL P2S 0.4 nozzle"]
                data = json.dumps(cfg).encode("utf-8")
            zout.writestr(item, data)

    # (b) Opaque hero with a tiny PAINTED translucent triangle (single part, has_paint=True) stays opaque hero!
    painted_hero_3mf = tmp_path / "painted_hero.3mf"
    with zipfile.ZipFile(plate_b, "r") as zin, zipfile.ZipFile(painted_hero_3mf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "Metadata/project_settings.config":
                cfg = json.loads(data.decode("utf-8"))
                cfg["filament_settings_id"] = [
                    "Bambu PLA Glow @BBL P2S",
                    "Bambu PLA Translucent @BBL P2S 0.4 nozzle",
                    "Bambu PLA Basic @BBL P2S",
                    "Bambu PLA Basic @BBL P2S",
                ]
                data = json.dumps(cfg).encode("utf-8")
            elif item.filename.startswith("3D/Objects/") and item.filename.endswith(".model"):
                text = data.decode("utf-8")
                # Paint just 1 triangle with slot 2 (paint_color="8", translucent)
                text = text.replace("<triangle ", '<triangle paint_color="8" ', 1)
                data = text.encode("utf-8")
            zout.writestr(item, data)
    res_painted = bambu_cad_preview.assemble_check(
        shared_trans_3mf,
        poses_exact4_path,
        additional_plates=[painted_hero_3mf],
        render_png=False,
        receipt_path=tmp_path / "asm_painted.json",
    )
    assert res_painted["verdict"] == "FAIL"
    assert any(f["rule"] == "translucent_occlusion" for f in res_painted["findings"])

    # (c) Opaque enclosing box with ONLY the front panel translucent (< 50% total volume/area) still triggers translucent_occlusion!
    opaque_box_body = (
        m3d.Manifold.cube((32.0, 32.0, 60.0), center=True).translate((0.0, 0.0, 40.0))
        - m3d.Manifold.cube((28.0, 28.0, 62.0), center=True).translate((0.0, 0.0, 40.0))
        - m3d.Manifold.cube((28.0, 10.0, 56.0), center=True).translate((0.0, -15.0, 40.0))
    )
    front_pane_only = m3d.Manifold.cube((28.0, 2.0, 56.0), center=True).translate((0.0, -15.0, 40.0))
    stl_opaque_box = _write_stl(opaque_box_body, tmp_path / "opaque_box.stl")
    stl_front_pane = _write_stl(front_pane_only, tmp_path / "front_pane.stl")
    plate_front_only = _pack_plate(
        tmp_path,
        "plate_front_only",
        [
            {
                "name": "Exact4_Shell",
                "extruder": 2,
                "parts": [
                    {"name": "opaque_sides_back", "source": str(stl_opaque_box), "extruder": 2},
                    {"name": "translucent_front_window", "source": str(stl_front_pane), "extruder": 1},
                ],
            }
        ],
        slot_materials={"1": "pla-translucent", "2": "pla"},
    )
    res_front_only = bambu_cad_preview.assemble_check(
        plate_front_only,
        poses_exact4_path,
        additional_plates=[plate_hero_mixed],
        render_png=False,
        receipt_path=tmp_path / "asm_front_only.json",
    )
    assert res_front_only["verdict"] == "FAIL"
    assert any(f["rule"] == "translucent_occlusion" for f in res_front_only["findings"])


# ---------- 3. Tiny Loose Part & Guide small_parts_keep ----------

def test_tiny_loose_part_orientation_independent_and_guide_chronology(tmp_path: Path) -> None:
    m3d, _ = _require_cad()
    # Orientation-independent size check
    assert bambu_cad_preview.is_tiny_loose_part((4.0, 4.0, 8.0)) is True
    assert bambu_cad_preview.is_tiny_loose_part((8.0, 4.0, 4.0)) is True
    assert bambu_cad_preview.is_tiny_loose_part((4.0, 8.0, 4.0)) is True
    assert bambu_cad_preview.is_tiny_loose_part((12.0, 12.0, 12.0)) is False

    big_part = _write_stl(m3d.Manifold.cube((40.0, 40.0, 20.0), center=False).translate((-20.0, -20.0, 0.0)), tmp_path / "big.stl")
    # Lying-flat 8x4x4 mm dowel
    flat_dowel = _write_stl(m3d.Manifold.cube((8.0, 4.0, 4.0), center=False).translate((-4.0, -2.0, 0.0)), tmp_path / "dowel.stl")

    multi_3mf = _pack_plate(
        tmp_path,
        "multi_with_dowel",
        [
            {"name": "Main_Shell", "transform": "1 0 0 0 1 0 0 0 1 90.0 128.0 0.0", "extruder": 1, "parts": [{"name": "shell", "source": str(big_part), "extruder": 1}]},
            {"name": "Align_Dowel_1", "transform": "1 0 0 0 1 0 0 0 1 150.0 128.0 0.0", "extruder": 1, "parts": [{"name": "dowel", "source": str(flat_dowel), "extruder": 1}]},
        ],
        project_overrides={"enable_support": "1"},
    )

    rcpt = bambu_cad_preview.inspect_cad(multi_3mf, render_png=False, receipt_path=tmp_path / "dowel_rcpt.json")
    assert any(f["rule"] == "tiny_loose_part" and f["object_name"] == "Align_Dowel_1" for f in rcpt["findings"])

    # Guide inspect_steps must preserve pause_insert FIRST, followed by small_parts_keep, and include micro cutter tip!
    guide_man = tmp_path / "guide_manifest.json"
    guide_man.write_text(json.dumps({"pause_z": [8.0]}), encoding="utf-8")
    g = bambu_guide.inspect_steps(multi_3mf, manifest_path=guide_man)
    assert "small_parts_keep" in g["triggers"]
    assert len(g["small_parts"]) == 1 and g["small_parts"][0]["name"] == "Align_Dowel_1"
    kinds = [s["kind"] for s in g["steps"]]
    assert kinds[0] == "pause_insert"
    assert kinds[1] == "small_parts_keep"
    supp_steps = [s for s in g["steps"] if s["kind"] == "disconnect_supports"]
    assert supp_steps and "micro flush cutters" in supp_steps[0]["do"].lower()
    shot_kinds = [s.get("step_kind") for s in g["stopmotion_plan"]["shot_template"]]
    assert "small_parts_keep" in shot_kinds

    # _plate_steps must also include small_parts_keep right after pause_insert
    plate_steps = bambu_guide._plate_steps(
        {"plates": [{"instance_ids": ["p1"]}], "settings": {}},
        {
            "pauses_mm": [5.0],
            "inserts": [{"pause_mm": 5.0, "count": 1, "name": "Magnet", "part": "Base", "instance_id": "p1"}],
            "small_parts": [{"name": "Align_Dowel_1", "size_mm": [8.0, 4.0, 4.0]}],
            "supports": "1",
            "brim_type": "no_brim",
            "instance_ids": ["p1"],
        },
    )
    assert [s["kind"] for s in plate_steps[:3]] == ["pause_insert", "small_parts_keep", "disconnect_supports"]

    # Missing geometry (small_parts=None, small_parts_checked=False) emits visual-check step instead of silently omitting
    unchecked_steps = bambu_guide._plate_steps(
        {"plates": [{"instance_ids": ["p1"]}], "settings": {}},
        {
            "pauses_mm": [],
            "inserts": [],
            "small_parts": None,
            "small_parts_checked": False,
            "supports": "0",
            "brim_type": "no_brim",
            "instance_ids": ["p1"],
        },
    )
    assert any(s["kind"] == "small_parts_keep" and "unavailable" in s["do"].lower() for s in unchecked_steps)


# ---------- 4. Fragile Swap Band Gate ----------

def test_fragile_swap_band_warns_on_tiny_accent_with_thin_limbs_and_passes_monochrome(tmp_path: Path) -> None:
    m3d, _ = _require_cad()
    # Main torso + thin raised limb (~3mm thick across Z=15..35mm, separate from torso loop at Z=25mm!)
    torso = m3d.Manifold.cylinder(45.0, 14.0, 12.0, 32)
    arm_bridge = m3d.Manifold.cube((12.0, 3.0, 3.0), center=True).translate((16.0, 0.0, 15.0))
    arm_up = m3d.Manifold.cylinder(22.0, 1.5, 1.5, 20).translate((21.0, 0.0, 15.0))
    body_with_limb = torso + arm_bridge + arm_up
    # Tiny chest heart accent (< 5% volume, Z=20..28mm overlapping the slender arm Z=15..37mm!)
    tiny_heart = m3d.Manifold.sphere(3.0, 20).translate((0.0, -12.5, 24.0)) - body_with_limb

    stl_body = _write_stl(body_with_limb, tmp_path / "limb_body.stl")
    stl_heart = _write_stl(tiny_heart, tmp_path / "tiny_heart.stl")

    plate_risky = _pack_plate(
        tmp_path,
        "risky_limb",
        [
            {
                "name": "Figure_With_Heart",
                "extruder": 1,
                "parts": [
                    {"name": "body", "source": str(stl_body), "extruder": 1},
                    {"name": "heart", "source": str(stl_heart), "extruder": 2},
                ],
            }
        ],
    )
    rcpt_risky = bambu_cad_preview.inspect_cad(plate_risky, render_png=False, receipt_path=tmp_path / "risky_rcpt.json")
    assert any(f["rule"] == "fragile_swap_band" and f["severity"] == "warn" for f in rcpt_risky["findings"])

    # Monochrome body (zero tiny accent swaps) must NOT warn!
    plate_mono = _pack_plate(
        tmp_path,
        "mono_limb",
        [{"name": "Figure_Mono", "extruder": 1, "parts": [{"name": "body", "source": str(stl_body), "extruder": 1}]}],
    )
    rcpt_mono = bambu_cad_preview.inspect_cad(plate_mono, render_png=False, receipt_path=tmp_path / "mono_rcpt.json")
    assert not any(f["rule"] == "fragile_swap_band" for f in rcpt_mono["findings"])

    # Disjoint same-color accents at Z=1..3 and Z=41..43 (skipping the thin limb at Z=15..37!) must NOT synthesize a middle band!
    accent_bot = _write_stl(m3d.Manifold.cube((3.0, 2.0, 2.0), center=False).translate((-1.5, -14.5, 1.0)), tmp_path / "acc_bot.stl")
    accent_top = _write_stl(m3d.Manifold.cube((3.0, 2.0, 2.0), center=False).translate((-1.5, -12.5, 41.0)), tmp_path / "acc_top.stl")
    plate_disjoint = _pack_plate(
        tmp_path,
        "disjoint_accents",
        [
            {
                "name": "Figure_Disjoint",
                "extruder": 1,
                "parts": [
                    {"name": "body", "source": str(stl_body), "extruder": 1},
                    {"name": "shoe_dot", "source": str(accent_bot), "extruder": 2},
                    {"name": "hat_dot", "source": str(accent_top), "extruder": 2},
                ],
            }
        ],
    )
    rcpt_disjoint = bambu_cad_preview.inspect_cad(plate_disjoint, render_png=False, receipt_path=tmp_path / "disjoint_rcpt.json")
    assert not any(f["rule"] == "fragile_swap_band" for f in rcpt_disjoint["findings"])

    # Combining bottom (Z=1..3) and top (Z=41..43) accents into ONE disconnected STL must ALSO not synthesize a middle band!
    combined_disjoint = (
        m3d.Manifold.cube((3.0, 2.0, 2.0), center=False).translate((-1.5, -14.5, 1.0))
        + m3d.Manifold.cube((3.0, 2.0, 2.0), center=False).translate((-1.5, -12.5, 41.0))
    )
    stl_combined_disjoint = _write_stl(combined_disjoint, tmp_path / "acc_combined_disjoint.stl")
    plate_combined_disjoint = _pack_plate(
        tmp_path,
        "combined_disjoint_accents",
        [
            {
                "name": "Figure_Combined_Disjoint",
                "extruder": 1,
                "parts": [
                    {"name": "body", "source": str(stl_body), "extruder": 1},
                    {"name": "dots_combined", "source": str(stl_combined_disjoint), "extruder": 2},
                ],
            }
        ],
    )
    rcpt_comb_disjoint = bambu_cad_preview.inspect_cad(
        plate_combined_disjoint, render_png=False, receipt_path=tmp_path / "comb_disjoint_rcpt.json"
    )
    assert not any(f["rule"] == "fragile_swap_band" for f in rcpt_comb_disjoint["findings"])


# ---------- 5. Slice Gate G-code Support Toolpath Evidence ----------

def _make_fake_gcode_3mf(path: Path, gcode: str | None, *, enable_support: str = "1") -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "Metadata/project_settings.config",
            json.dumps({"enable_support": enable_support, "filament_cost": ["20.0"]}),
        )
        if gcode is not None:
            zf.writestr("Metadata/plate_1.gcode", gcode)
    return path


def test_slice_gate_support_toolpath_detection_feature_type_zero_and_unavailable(tmp_path: Path) -> None:
    # 1. Bambu Studio `; FEATURE: Support` + `; FEATURE: Support interface`
    gcode_feature = "\n".join(
        [
            "; filament_density: 1.24",
            "; filament_diameter: 1.75",
            "M83",
            "T0",
            "; FEATURE: Outer wall",
            "G1 X10 Y10 E50.0",
            "; FEATURE: Support",
            "G1 X20 Y10 E100.0",
            "; FEATURE: Support interface",
            "G1 X30 Y10 E40.0",
            "; FEATURE: Sparse infill",
            "G1 X40 Y10 E30.0",
        ]
    )
    z_feat = _make_fake_gcode_3mf(tmp_path / "feat.gcode.3mf", gcode_feature)
    w_feat = bambu_slice_gate._extract_waste_and_cost(z_feat, plate_index=1)
    assert w_feat["support_evidence"] == "gcode"
    assert w_feat["support_toolpaths_present"] is True
    assert w_feat["support_g"] > 0.0

    # 2. Legacy `;TYPE:Support material` (no space after semicolon) + retraction does not erase real support + E-only prime ignored
    gcode_type = "\n".join(
        [
            "; filament_density: 1.24",
            "; filament_diameter: 1.75",
            "M83",
            "T0",
            ";TYPE:Outer wall",
            "G1 X10 Y10 E50.0",
            ";TYPE:Support material",
            "G1 X20 Y10 E2.0",
            "G1 E-5.0",
        ]
    )
    z_type = _make_fake_gcode_3mf(tmp_path / "type.gcode.3mf", gcode_type)
    w_type = bambu_slice_gate._extract_waste_and_cost(z_type, plate_index=1)
    assert w_type["support_evidence"] == "gcode"
    assert w_type["support_toolpaths_present"] is True
    assert w_type["support_g"] > 0.0

    # Standalone E-only priming move under Support header (no XY travel) must NOT falsely report support present!
    gcode_prime_only = "\n".join(
        [
            "; filament_density: 1.24",
            "; filament_diameter: 1.75",
            "M83",
            "T0",
            "; FEATURE: Outer wall",
            "G1 X10 Y10 E50.0",
            "; FEATURE: Support",
            "G1 E5.0",
        ]
    )
    z_prime = _make_fake_gcode_3mf(tmp_path / "prime_only.gcode.3mf", gcode_prime_only)
    w_prime = bambu_slice_gate._extract_waste_and_cost(z_prime, plate_index=1)
    assert w_prime["support_evidence"] == "gcode"
    assert w_prime["support_toolpaths_present"] is False
    assert w_prime["support_g"] == 0.0

    # 3. Missing G-code -> support_evidence == "unavailable", support_toolpaths_present is None
    z_missing = _make_fake_gcode_3mf(tmp_path / "missing.gcode.3mf", None)
    w_missing = bambu_slice_gate._extract_waste_and_cost(z_missing, plate_index=1)
    assert w_missing["support_evidence"] == "unavailable"
    assert w_missing["support_toolpaths_present"] is None
    assert w_missing["support_g"] is None

    # 4. Full run_slice_gate with enable_support=1 and 0g support in G-code emits an ADVISORY (NEVER a warning!)
    gcode_zero_supp = "\n".join(
        [
            "; filament_density: 1.24",
            "; filament_diameter: 1.75",
            "M83",
            "T0",
            "; FEATURE: Outer wall",
            "G1 X10 Y10 E200.0",
        ]
    )
    input_3mf = _make_fake_gcode_3mf(tmp_path / "input_sup.3mf", None, enable_support="1")
    out_dir = tmp_path / "slice_out"
    out_dir.mkdir()
    exported_3mf = out_dir / "input_sup.gcode.3mf"
    _make_fake_gcode_3mf(exported_3mf, gcode_zero_supp, enable_support="1")
    # Add dummy plate_1.png so preview check passes
    with zipfile.ZipFile(exported_3mf, "a") as zf:
        zf.writestr("Metadata/plate_1.png", b"\x89PNG\r\n\x1a\n")
    mock_res = tmp_path / "mock_result.json"
    mock_res.write_text(
        json.dumps(
            {
                "return_code": 0,
                "warning_message": "",
                "error_string": "Success.",
                "plates": [{"index": 1, "prediction": 1200, "weight": 10.0, "objects": [{}], "filaments": [{"id": 1, "total_used_g": 10.0}]}],
            }
        ),
        encoding="utf-8",
    )
    report = bambu_slice_gate.run_slice_gate(
        input_path=input_3mf,
        output_dir=out_dir,
        skip_cad_receipt=True,
        mock_result_json=mock_res,
    )
    assert report["verdict"] == "PROCEED"
    assert not any("support" in w.lower() for w in report["warnings"])
    assert report["slice_summary"]["support_requested"] is True
    assert report["slice_summary"]["support_evidence"] == "gcode"
    assert report["slice_summary"]["support_toolpaths_present"] is False
    assert report["slice_summary"]["support_g"] == 0.0
    assert any("0 g of support toolpaths" in a for a in report["advisories"])

    # 5. Per-object enable_support=1 in Metadata/model_settings.config when global enable_support=0 is detected!
    obj_sup_3mf = _make_fake_gcode_3mf(tmp_path / "obj_sup.3mf", None, enable_support="0")
    with zipfile.ZipFile(obj_sup_3mf, "a") as zf:
        zf.writestr(
            "Metadata/model_settings.config",
            "<config>"
            '<object id="100"><metadata key="enable_support" value="1"/></object>'
            '<plate><metadata key="plater_id" value="1"/><model_instance><metadata key="object_id" value="100"/></model_instance></plate>'
            "</config>",
        )
    assert bambu_slice_gate._input_support_requested(obj_sup_3mf, plate_index=1) is True
