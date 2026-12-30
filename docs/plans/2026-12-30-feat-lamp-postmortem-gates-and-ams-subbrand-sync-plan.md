---
title: "feat: ID4 + E.T. lamp postmortem gates, LED puck CAD primitive, AMS sub-brand sync, and small-parts guide safety"
type: feat
status: approved
date: 2026-12-30
reviewed_by: "codex/gpt-6.3-astra (high effort)"
review_verdict: "REVISE -> all 6 P1 and 4 P2 findings folded in"
---

# Plan: ID4 + E.T. Lamp Postmortem Gates & AMS Sub-Brand Sync

## Problem Statement

A real 4-plate Bambu Lab P2S build (Independence Day Alien Attacker + E.T. Tractor-Beam RGB Lamp) passed `bambu_3mf_pack.py audit`, `bambu_cad_preview.py inspect`, and `bambu_slice_gate.py slice`, yet hit six physical/optical/workflow failures on real hardware:

1. **Closed USB cord tunnel on LED Lamp Kit 001**: The 60 mm BambooSegD RGB LED puck has a permanently attached braided cord with both a USB-A plug and a chunky white inline switch box. A rear cord slot capped under a solid top rim (`Z = 12.4..16.0 mm`) made assembly impossible without a 1-hour Base v2 reprint.
2. **FDM "Translucent" PLA optical illusion**: Enclosing a sculpted hero figure (E.T.) 15 mm behind a 1.2 mm 360-degree Translucent Teal cone turned the figure into an unreadable blurry green silhouette because FDM translucent filament scatters like frosted milk-glass, not optical acrylic.
3. **Disconnected cantilevered mini-limb + inline swap-band risk**: P2S timelapse footage showed E.T.'s raised pointing hand printing on a Y-tree branch while the unsupported horizontal forearm printed into mid-air as stringing — overlapping the exact Z layers where a tiny 63.6 mm³ (0.33%) Red Heart forced dozens of AMS swaps and a large prime tower.
4. **Bambu Studio GUI filament sub-brand mis-mapping**: Packing with `--ams-status` synced hex colors, but left `filament_settings_id` as `Bambu PLA Basic @BBL P2S` and `filament_id` as `GFA00` even when slots held RFID-verified `PLA Translucent` (`GFA17`, `Bambu PLA Translucent @BBL P2S 0.4 nozzle`) and `PLA Glow` (`GFA12`, `required_nozzle_HRC: 40`, `Bambu PLA Glow @BBL P2S`).
5. **Tiny loose black alignment dowels lost in support scraps**: Two 3.9 x 3.9 x 7.2 mm black alignment pins printed alongside black tree supports were swept into the trash before assembly, and `bambu_guide.py inspect-steps` emitted no small-parts keep step.
6. **Support generation audit & assembly guide visibility**: Sliced G-code uses `; FEATURE: Support` / `; FEATURE: Support interface` (and PrusaSlicer `; TYPE:Support`), and `bambu_release.py` rejects every slice warning, so missing-support diagnostics must inspect actual extruded support features on the resolved plate and emit into `advisories`.

## Scope & Architecture (Post-Review Revisions Folded In)

### Unit 1: Open-Top LED Lamp Kit 001 CAD Primitive & Hardware Catalog (`cad_lib/hardware.py`, `cad_lib/__init__.py`, `scripts/bambu_hardware.py`)

- Add `led_lamp_kit_001_well(...)` to `cad_lib/hardware.py` and export from `cad_lib/__init__.py`:
  - Ship the proven `channel_mode="open_top"` primitive (rejecting `"closed_tunnel"` and unverified modes like `"open_bottom"` without a bottom-loading bay via `ValueError`).
  - Defaults matching verified hardware (`build_base_v2.py`): `puck_diameter_mm=59.5`, `puck_clearance_mm=0.9` (`60.4 mm` well), `puck_height_mm=8.5`, `floor_thickness_mm=2.5`, `cord_width_mm=7.4`, `cord_diameter_mm=4.0`, `cord_angle_deg=90.0`, `min_cord_headroom_mm=5.0`.
  - Validates `mating_shelf_z_mm - (floor_thickness_mm + cord_diameter_mm) >= min_cord_headroom_mm` when `mating_shelf_z_mm` is given, and cuts both the puck well and radial cord slot cleanly through `Z = base_height_mm + 2.0` (0.0 mm solid roof above the cord corridor).
- Update `HARDWARE_CATALOG["led_lamp_kit_001_rgb"]["cad_spec"]` in `scripts/bambu_hardware.py` with `socket_diameter_mm: 60.4`, `usb_cord_notch_mm: [7.4, 10.0]`, `cord_channel_mode: "open_top"`, `forbid_closed_cord_tunnel: True`, `min_cord_headroom_mm: 5.0`, and hardware note.

### Unit 2: Studio-Verified `pla-glow` / `pla-translucent` Presets & Slot-Scoped AMS Sub-Brand Sync (`scripts/bambu_3mf_pack.py`)

- Add `"pla-glow"` and `"pla-translucent"` to `MATERIAL_PRESETS` using Bambu Studio's actual installed `@base` + P2S values:
  - `"pla-glow"`: `filament_type: "PLA"`, `filament_id: "GFA12"`, `required_nozzle_HRC: "40"`, `settings_prefix: "Bambu PLA Glow"`, `nozzle_temperature: "220"`, `nozzle_temperature_initial_layer: "220"`, `bed_temp: "55"`, `filament_density: "1.26"`, `filament_max_volumetric_speed: "18"`, `abrasive: True` (blocks 0.2 mm nozzles; also checked via `filament_settings_id` in `audit_3mf` since `filament_type` stays `"PLA"`).
  - `"pla-translucent"`: `filament_type: "PLA"`, `filament_id: "GFA17"`, `settings_prefix: "Bambu PLA Translucent"`, `nozzle_temperature: "220"`, `nozzle_temperature_initial_layer: "220"`, `bed_temp: "55"`, `filament_density: "1.24"`, `filament_max_volumetric_speed: "12"`, `abrasive: False`.
- Add verified per-`(material_key, printer_key, nozzle_mm)` compatibility table `FILAMENT_SETTINGS_SUFFIX_MAP` extracted directly from Bambu Studio's installed profiles (covering P2S `P2S 0.4 nozzle` vs `P2S`, P1S `X1C`, H2C `H2C 0.4 nozzle` vs `H2C`, X2D `X2D 0.4 nozzle`/`X2D 0.6 nozzle`/`X2D`, etc.), preserving explicit custom presets and per-key stride on dual-nozzle/multi-nozzle templates (H2D/H2C/X2D).
- Sync `filament_id` and `required_nozzle_HRC` when applying presets.
- Make `_apply_material_presets(..., mutate_slots=...)` slot-scoped when only specific AMS/manifest slots differ from default `"pla"`, so inferring one Glow or Translucent slot NEVER clobbers untouched Basic slots (preserving A1 65 C bed, H2C 0.99 flow, P1S 0.985 flow, and X2D flow caps!).
- Use an exact AMS sub-brand allowlist (`AMS_SUBBRAND_TO_PRESET`) for non-Basic sub-brands (`PLA Glow`, `PLA Translucent`, `PLA Matte`, `PLA Silk`, `PLA Silk+`, `PLA-CF`, `PETG HF`, `PETG Basic`, `PETG-CF`, `ABS`, `ASA`, `TPU for AMS`); skip `"PLA Basic"`, `needs_manual_assignment: true`, and `"unassigned"` slots; apply after template growth; record `filament_subbrands_synced` in `pack` output.

### Unit 3: Four Physical/Optical CAD Gates (`scripts/bambu_cad_preview.py`)

1. **Closed Cord-Tunnel Blocker (`rule="cord_tunnel"`)**:
   - Preserve `forbid_closed_cord_tunnel` in `_resolve_hardware_height_cap` (returned in `hw_specs` entries).
   - Pure-stdlib exact vertical ray-triangle intersection scanner over adaptive angular stations (`step_deg <= 2.0 deg`, `>= 180` angles) and multiple radial rings spanning `[R_well + 2.0, R_outer - 1.5]`. Deduplicates Z hits per `(theta, r)` column to find vertical air gaps bounded BOTH below by solid floor (`>= 0.8 mm`) and above by solid roof (`>= 0.08 mm`, catching v1's 0.1 mm groove floor AND 3.6 mm outer rim!). Confirms radial continuity from the outer wall inward to the central puck cavity so blind exterior dimples/decorative recesses never false-positive. Emits `severity="fail"` (`rule="cord_tunnel"`).
2. **Translucent FDM Diffuser Occlusion (`rule="translucent_occlusion"`) in `assemble_check`**:
   - Separate `warnings` (`severity == "warn"`) from `blockers` (`severity == "fail"`) BEFORE computing `verdict` (`OK` when warnings-only; `FAIL` when `blockers` exist or `forbid_translucent_enclosure: true` upgrades occlusion to `fail`).
   - Preserve per-object `filament_settings_id` / material labels across `additional_plates` in `assemble_check`, and add repeatable `--extra-plate` CLI flag to `assemble-check`.
   - Detect translucent shells via `poses` entry `"translucent": true` / `"material": "pla-translucent"` OR `"translucent"` in the instance's `.3mf` `filament_settings_id`. Skip thin non-enclosing parts (e.g. spider stems whose XY/Z span does not enclose >= 50% of the hero height). Cast horizontal front (`-Y`) sightline rays from actual front-facing surface vertices of interior non-translucent instances (quorum >= 50% of sample rays hitting the translucent shell at standoff `>= 4.0 mm`), emitting `rule="translucent_occlusion"`.
3. **Tiny Loose Part Warning (`rule="tiny_loose_part"`)**:
   - Shared orientation-independent helper `is_tiny_loose_part(size_mm)` checking `sorted_dims[0] <= 8.0 and sorted_dims[1] <= 8.0 and sorted_dims[2] <= 12.0` (catches 3.9 x 3.9 x 7.2 mm dowels in any print orientation).
   - Emits `severity="warn"` (`rule="tiny_loose_part"`) in `inspect_cad` on multi-object plates (`len(objects) >= 2`).
4. **Swap-Risk Band Across Thin Limbs (`rule="fragile_swap_band"`)**:
   - Extract reusable pure-stdlib Z-slice closed-contour extractor `_slice_outer_loops_at_z(verts, faces, normals, z_cut)` (excluding internal bores and open polylines, without `_check_skinny_pins`'s 5 mm discard cap).
   - For multi-extruder non-HueForge single objects (excluding paint-only non-watertight faces), detect minor accent sub-parts (`vol < 0.05 * total_vol` and `vol < 2500 mm^3`), sample 3 heights across the actual overlapping Z interval `[max(body_z0, acc_z0), min(body_z1, acc_z1)]`, and warn (`rule="fragile_swap_band"`) if the main body splits into `>= 2` outer loops with a secondary limb loop `< 6.0 mm` diameter.

### Unit 4: Slice-Gate Support Toolpath Advisory (`scripts/bambu_slice_gate.py`)

- Reuse the existing `; FEATURE:` parser in `_extract_waste_and_cost` (supporting both `; FEATURE: Support` / `; FEATURE: Support interface` and `; TYPE:Support` dialects on the resolved plate G-code, confirming actual positive extrusion `delta > 0` inside support features).
- Distinguish `support_evidence: "gcode" | "unavailable"` so missing G-code never masquerades as zero supports.
- Record `support_requested`, `support_toolpaths_present`, `support_g`, and `support_evidence` in `slice_summary`.
- When `support_requested` is True and `support_evidence == "gcode"` and `not support_toolpaths_present`, emit into `advisories` (NOT `warnings`, preserving `bambu_release.py` zero-warning gating for legitimately self-supporting jobs!).

### Unit 5: Small-Parts Keep Checklist & Support Cleanup Tip (`scripts/bambu_guide.py`)

- Reuse `bcp.is_tiny_loose_part(size_mm)` inside `inspect_steps()` on transformed object bounding boxes; collect `small_parts` list.
- When `small_parts` is non-empty, add `"small_parts_keep"` trigger and insert a `"small_parts_keep"` step right after any `pause_insert` steps (preserving pause-first chronology!).
- Include `"small_parts_keep"` in the storyboard `prep_steps_list` filter (`bambu_guide.py:405`) and final-plate `attempt_guide` step path (`bambu_guide.py:2706`).
- Update `disconnect_supports` step guidance with a concise tip to use micro flush cutters or mini bent-nose pliers around delicate limbs.

### Unit 6: Skill Docs, README & Material Choices Sync

- Add `"pla-glow"` and `"pla-translucent"` to `bambu_cad_preview.py` `MATERIAL_CHOICES`.
- Update `README.md` (`led_lamp_kit_001_rgb` spec), `SKILL.md` (Cardinal Rules 2, 4, 5, 6, 8), `references/design-and-cad-rules.md` (Section 15), `references/slicing-and-ams.md`, and `references/host-adapter.md`.
- Full test suite + real lamp `.3mf` regression smoke check + `test_repo_hygiene.py`.
