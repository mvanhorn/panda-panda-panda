# Panda Panda Panda Workflow Playbook

Execute the section matching the requested canonical verb. Resolve `SCRIPTS_ROOT` and `PPP_RUN_DIR` via `references/host-adapter.md` first.

## 1. `doctor` — Environment and dependency check

```bash
set -euo pipefail
SCRIPTS_ROOT="${PPP_SCRIPTS_DIR:-${PPP_HOME:-$HOME/.panda-panda-panda}/scripts}"
python3 "$SCRIPTS_ROOT/bambu_preflight.py" doctor
```

- `verdict == "OK"` means `bambu` CLI, Bambu Studio CLI, and `cua-driver` are all present.
- All seven `bambu_*.py` core scripts (`preflight`, `3mf_pack`, `cad_preview`, `slice_gate`, `measurements`, `fit_test`, `viewer`) run on pure Python 3.9+ stdlib with zero pip dependencies.

## 2. `status` — Live printer and AMS discovery

```bash
set -euo pipefail
SCRIPTS_ROOT="${PPP_SCRIPTS_DIR:-${PPP_HOME:-$HOME/.panda-panda-panda}/scripts}"
python3 "$SCRIPTS_ROOT/bambu_preflight.py" status
```

If local LAN SSDP misses, pass `--host` or export `BAMBU_HOST`:

```bash
python3 "$SCRIPTS_ROOT/bambu_preflight.py" status --host "${BAMBU_HOST:?Set BAMBU_HOST to your printer LAN IP}"
```

Check `state`, `print_error`, and each entry in `ams_slots[]`: `label`, `hex`, `type`, `present`, `rfid_verified`, `needs_manual_assignment`, `remain_grams`, and `remain_unknown`.

## 3. `concept` — Filament-honest design visualization

1. Run `status` first so you have the exact live hex palette from `ams_slots`.
2. Read `references/design-and-cad-rules.md`.
3. Generate 2–3 visual options restricted strictly to the loaded AMS hex colors (plus Beer-Lambert `0.08 mm` HueForge optical simulations for flat relief plaques).

## 4. `build` — HueForge oil painting or CAD/mesh authoring

1. Read `references/design-and-cad-rules.md`.
2. For functional/mating parts, record real caliper dimensions in `measurements.json` via `bambu_measurements.py record` (and check prior empirical clearances with `bambu_measurements.py suggest`). When a multi-hour housing has an untested fit, generate a fast 5-step labeled tolerance coupon first:
   ```bash
   python3 "$SCRIPTS_ROOT/bambu_fit_test.py" --kind bore --nominal-mm 6.0 --start-clearance 0.2 --output "$PPP_RUN_DIR/fit_coupon.stl"
   ```
3. Default to **HueForge (`0.08 mm` continuous impasto heightfield)** for detailed portraits, animals, scenes, plaques, and mezuzah art. For mechanical parts, reuse `cad_lib/` (`counterbore`, `nut_pocket`, `horizontal_hole`, `magnet_pocket`, `keyhole_hanger`, `mx_switch_cutout`, `snap_arm`, `corbel`, `grille_cutout`, `render_text_solid`, `apply_color_region`).
4. For 3D sculpted builds, enforce >= 70 mm height for detailed characters, `<= 0.12 mm` (or upright orientation) for curved faces/eyes/beaks, `>= 1.6 mm` solid white core backing, `<= 45 deg` zero-support bas-relief lofting, >= 0.60 mm flexi joints, flat-printed thin props, and non-coplanar boolean offsets.
5. Inspect drafts with `bambu_cad_preview.py inspect` (using `--views operator` or `--cut z=...` for cavities/joints), or open the interactive offline viewer with `bambu_viewer.py serve --input "$MODEL" --open`.

## 5. `pack` — Assemble, remap, and audit `.3mf`

```bash
set -euo pipefail
SCRIPTS_ROOT="${PPP_SCRIPTS_DIR:-${PPP_HOME:-$HOME/.panda-panda-panda}/scripts}"
python3 "$SCRIPTS_ROOT/bambu_3mf_pack.py" pack \
  --manifest "${PLATE_MANIFEST:?Set PLATE_MANIFEST JSON path}" \
  --output "${PACKED_3MF:?Set PACKED_3MF output path}" \
  --mode "${PACK_MODE:-art}"

python3 "$SCRIPTS_ROOT/bambu_3mf_pack.py" audit --input "$PACKED_3MF"
```

For pre-painted `.3mf` models, remap slots in one pass with:

```bash
python3 "$SCRIPTS_ROOT/bambu_3mf_pack.py" remap-paint \
  --input "${SRC_3MF:?Set SRC_3MF}" \
  --output "${OUT_3MF:?Set OUT_3MF}" \
  --map "1:3,2:4,3:2,4:1"
```

Resolve all `BLOCKED` errors (and review any Arachne or coarse multi-color warnings) before slicing.

## 6. `slice` — Mandatory post-pack CAD receipt + CLI zero-warning gate

```bash
set -euo pipefail
SCRIPTS_ROOT="${PPP_SCRIPTS_DIR:-${PPP_HOME:-$HOME/.panda-panda-panda}/scripts}"
OUT_DIR="${SLICE_OUT_DIR:-$PPP_RUN_DIR/slice}"
mkdir -p "$OUT_DIR"

python3 "$SCRIPTS_ROOT/bambu_cad_preview.py" inspect \
  --input "${PACKED_3MF:?Set PACKED_3MF}" \
  --profile "${CAD_PROFILE:-standard}" \
  --out-png "$OUT_DIR/cad_turnaround.png" \
  --receipt "$OUT_DIR/cad-preview-receipt.json"

python3 "$SCRIPTS_ROOT/bambu_slice_gate.py" slice \
  --input "$PACKED_3MF" \
  --outputdir "$OUT_DIR" \
  --cad-receipt "$OUT_DIR/cad-preview-receipt.json" \
  --check-runway
```

Visually inspect both `$OUT_DIR/cad_turnaround.png` and `$OUT_DIR/plate_1.png` and confirm `verdict == "PROCEED"` before opening the GUI.

## 7. `print` — Clear-bed check, stealth single-instance send, and `RUNNING` confirmation

1. Confirm live `state` is `IDLE` or `FINISH` via `bambu_preflight.py status`.
2. Open the verified `.3mf` silently: `open -g -a BambuStudio "$PACKED_3MF"`.
3. Follow `references/host-adapter.md`:
   - Inspect live bed camera on `Device` tab (confirm clear PEI sheet).
   - If any required slot has `needs_manual_assignment: true`, widen window (`1580 x 900`) and assign `Bambu PLA Basic` + color in `Device` tab.
   - Click `Slice plate`, click `Print plate`, verify printer name and exact 1-to-1 AMS slot mapping in the Send dialog screenshot, then click `Send`.
4. Confirm `state == "RUNNING"` and `print_error == 0` via `bambu_preflight.py status`.

## 8. `troubleshoot` — Physical and slicer recovery

Follow `references/troubleshooting.md` for AMS overloads (`0700-8006`/`8007`/`8010`), missed-RFID mapping, safe AMS 2 Pro spool swaps, hot-bed removal safety, tight flexi joints, and duplicate Bambu Studio cleanup.
