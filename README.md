# Panda Panda Panda

Prompt-to-print multi-color Bambu Lab 3D printing toolkit and AI agent skill.

Turn ideas, photos, and sketches into multi-color Bambu Lab 3D prints - including HueForge ("oil painting") optical filament paintings, mechanical switch clicker plaques, and watertight multi-body CAD models - backed by deterministic preflight, CAD inspection, CLI zero-warning slicing, and stealth background sending.

> Wondering why it's called Panda Panda Panda? Listen to [this song](https://www.youtube.com/watch?v=E5ONTXHS2mM). 🐼

## The One Rule

When my family got a 3D printer, I immediately made one rule: no printing anything basic and boring. Everything we print has to be creative, interesting, unique, and something no one else has ever printed before.

If we want to print Sonic the Hedgehog, it has to be in a creative way - so the first Sonic we printed was holding a lacrosse stick, which my son Kane plays.

Here is a real example we one-shotted using this skill: a 4-spool HueForge ("oil painting") wall plaque of our golden retriever Miso with a sculpted 3D nose button mounted on a clicky mechanical keyboard switch ("BOOP FOR GOOD LUCK"):

<p align="center">
  <img src="assets/boop-clicker-demo.gif" alt="One-shotted Miso Boop for Good Luck 3D-printed clicker plaque demo" width="360" />
</p>

> Built and battle-tested on a Bambu Lab P2S + AMS 2 Pro (`0.4 mm` nozzle), with pure Python 3.9+ stdlib gate scripts (zero pip dependencies required for preflight, packing, CAD turnaround rendering, or slicing gates).

---

## Why Panda Panda Panda?

AI-generated 3D prints fail in predictable ways: tiny figurines smear into confetti, single-view 2D photo projections wreck faces, `0.24 mm` horizontal layers turn eyes into bullseye rings, thin white shells turn pink over red cores, missed-RFID AMS slots silently print the wrong color, and absolute CLI `--export-3mf` paths silently drop sliced archives.

**Panda Panda Panda** turns those real-world failures into hard, automated guardrails:

```
1. Preflight & Live AMS  ──▶  2. CAD Inspection & SHA-256 Receipt
   (bambu_preflight.py)          (bambu_cad_preview.py)
        │                                 │
        ▼                                 ▼
4. Clear-Bed & Stealth Send  ◀──  3. Zero-Warning CLI Slice & Runway Gate
   (Bambu Studio + cua-driver)       (bambu_slice_gate.py + bambu_3mf_pack.py)
```

- **Live AMS Discovery & Missed-RFID Protection:** Reads live loaded spool colors, remaining grams, and raw `tray_exist_bits` / `tray_is_bbl_bits` so physically seated non-RFID or missed-RFID spools are never mistaken for empty slots — and never silently mapped onto the wrong color in the Send dialog.
- **HueForge ("Oil Painting") Default for Detailed Art:** Uses continuous `0.08 mm` heightfields (`0.40 mm` nozzle pitch + `UnsharpMask` micro-contrast + Beer-Lambert optical Transmission Distance blending) and **Z-staggered selective HueForge** to render 7+ painterly shades from just 4 AMS spools in ~14 filament swaps.
- **Pure-Stdlib FDM Physics Inspector, Cross-Section Renderer & Interactive WebGL Viewer:** Checks watertightness, disconnected stray solids, build volume, floating regions, steep overhangs (> 45 deg), thin walls (`min_wall` via spatial-grid raycasting), bridged `hole_ceiling` counterbore hazards, material-scaled `warp_risk`, bed tipping `stability`, skinny `pin` spikes, and the `70 mm` detailed-character height floor. Emits dual-audience findings (exact XYZ repair math + plain-English labels), renders depth-tested crease-stroked turnaround / operator / `--cut` cross-section PNGs, binds a SHA-256 `cad-preview-receipt.json`, and serves an offline local WebGL2 workbench (`bambu_viewer.py`).
- **Measurement Provenance, Stepped Fit-Test Coupons & Composable `cad_lib/`:** Tracks caliper measurements and empirical `(printer, material, nozzle)` fit history (`bambu_measurements.py`), generates 10-minute 5-step labeled bore/slot/peg tolerance coupon STLs in pure stdlib (`bambu_fit_test.py`), and ships composable `manifold3d` primitives (`cad_lib/`: sacrificial-bridge counterbores, hex nut pockets, roofed horizontal holes, press-fit/embedded magnet pockets, strain-checked snap arms, 45-degree corbels, hex/slot grilles, and multi-color lettering/region splits).
- **Geometry-Driven `.3mf` Packager & Auditor:** Enforces official `@BBL P2S` presets, `--mode art|functional|hueforge`, automatic `5 mm` outer brim escalation on `warp_risk`/`stability`, `--pause-z` embedded hardware pauses (`M400 U1`), parent `<object>` extruder metadata, single-pass `paint_color` remapping, `flush_multiplier >= 0.75`, `alignedrectilinear` 100% infill for HueForge slabs, `classic` walls at `>= 0.20 mm`, and `256 × 256 mm` + Prime Tower clearances.
- **Zero-Warning Bambu Studio CLI Slice Gate:** Normalizes `--export-3mf` to bare relative filenames, verifies `return_code == 0` and empty `warning_message`, parses real print time and weight from `Metadata/slice_info.config`, extracts `plate_1.png`, and checks live AMS filament runway with a 15% safety buffer.
- **Stealth Background Sending (macOS):** Reuses a single Bambu Studio window (`open -g -a BambuStudio`), verifies a clear build plate on the live camera, manually assigns any missed-RFID slots in the Device tab, confirms exact 1-to-1 AMS mapping in the Send dialog, and verifies `state: RUNNING` + `print_error: 0` afterward — without stealing your screen or cursor.

---

## Requirements

### Core Requirements
| Dependency | Purpose | Where to get it |
|---|---|---|
| **Bambu Lab Printer + AMS** | Tested on Bambu Lab P2S + AMS 2 Pro (`0.4 mm` nozzle); adaptable to X1/P1/A1 | [bambulab.com](https://bambulab.com) |
| **Bambu CLI (from Printing Press)** | Local LAN MQTT/FTPS printer telemetry, live AMS slot colors/grams, and runway verification | [mvanhorn/printing-press-library](https://github.com/mvanhorn/printing-press-library) (`bambu` / `bambu-pp-cli`) |
| **Bambu Studio** | Desktop slicer + headless CLI (`--slice 0 --export-3mf`) | [bambulab.com/en/download/studio](https://bambulab.com/en/download/studio) |
| **Python 3.9+** | Runs all core scripts (`scripts/bambu_*.py`) with **zero pip dependencies** | System Python or Homebrew |
| **`cua-driver`** *(macOS, for automated sending)* | Zero-focus-stealing background GUI automation for Bambu Studio camera check, AMS assignment, and Send | `cua-driver` CLI |

### Optional: 3D CAD Authoring Libraries (for custom scripts & `examples/`)
Only needed if you author custom parametric CAD or HueForge heightfields in Python (not required for `scripts/bambu_*.py`):

```bash
python3 -m venv .venv3d
source .venv3d/bin/activate
pip install -r requirements-cad.txt
```

See [requirements-cad.txt](requirements-cad.txt) (`numpy`, `Pillow`, `scipy`, `scikit-image`, `shapely`, `trimesh`, `manifold3d`).

---

## Quickstart

### 1. Clone and install
```bash
git clone https://github.com/mvanhorn/panda-panda-panda.git
cd panda-panda-panda
./install.sh
```

`install.sh` copies the pure-stdlib scripts and P2S template into `~/.panda-panda-panda/` and installs the `panda-panda-panda` agent skill for Claude Code (`~/.claude/skills/panda-panda-panda`) and Codex (`~/.codex/skills/panda-panda-panda`, if present).

### 2. Verify your environment
```bash
python3 scripts/bambu_preflight.py doctor
```

Expected output: `"verdict": "OK"` with `bambu_cli`, `bambu_studio`, and `cua_driver` detected.

### 3. Inspect your live printer & AMS spools
```bash
python3 scripts/bambu_preflight.py status
# Optional LAN IP fallback if local SSDP misses:
BAMBU_HOST=<your-printer-lan-ip> python3 scripts/bambu_preflight.py status
```

### 4. Pack, inspect, and slice a `.3mf` plate
```bash
# 1. Pack from a JSON manifest
python3 scripts/bambu_3mf_pack.py pack \
  --manifest plate_manifest.json \
  --output out/plate.3mf

# 2. Audit presets, parent extruders, flush floor, Prime Tower, and >=6mm spacing
python3 scripts/bambu_3mf_pack.py audit --input out/plate.3mf

# 3. Inspect watertightness, Z=0 contact, render 4-angle turnaround PNG + SHA-256 receipt
python3 scripts/bambu_cad_preview.py inspect \
  --input out/plate.3mf \
  --profile standard \
  --out-png out/cad_turnaround.png \
  --receipt out/cad-preview-receipt.json

# 4. Run zero-warning Bambu Studio CLI slice + live AMS runway check
python3 scripts/bambu_slice_gate.py slice \
  --input out/plate.3mf \
  --outputdir out/slice \
  --cad-receipt out/cad-preview-receipt.json \
  --check-runway
```

---

## Starter Examples

- **[examples/hueforge_oil_painting_starter.py](examples/hueforge_oil_painting_starter.py):** Turn any image into a `0.08 mm` 4-slab HueForge ("oil painting") relief tile with Beer-Lambert optical preview, watertight `.npz` meshes, and a ready-to-pack `.3mf` manifest.
- **[examples/mx_clicker_plaque_starter.py](examples/mx_clicker_plaque_starter.py):** Parametric Cherry/OUTEMU MX mechanical switch clicker wall plaque frame (`140 × 176 mm`, `14.10 × 14.10 mm` snap socket, top keyhole hanger + 4 Command-strip corner recesses, raised customizable banner text, and matching sculpted MX keycap).

---

## Repository Layout

```text
panda-panda-panda/
├── README.md
├── LICENSE
├── assets/
│   └── boop-clicker-demo.gif                   # One-shotted Miso Boop clicker plaque demo
├── install.sh                                  # Installs scripts, template, and agent skill
├── requirements-cad.txt                        # Optional Python 3D CAD authoring deps
├── data/
│   └── bambu_p2s_project_settings_template.json
├── scripts/                                    # Pure Python 3.9+ stdlib (zero pip deps)
│   ├── bambu_preflight.py                      # doctor, live AMS status + missed-RFID decoding, runway
│   ├── bambu_3mf_pack.py                       # .3mf packager (auto-brim, modes, pause-z), paint remapper, auditor
│   ├── bambu_cad_preview.py                    # 10-rule FDM physics linter + multi-view/cross-section PNG + SHA-256 receipt
│   ├── bambu_slice_gate.py                     # Bambu Studio CLI zero-warning gate + slice_info.config parser
│   ├── bambu_measurements.py                   # measurement provenance ledger, ISO/fit/hardware tables, empirical history
│   ├── bambu_fit_test.py                       # 5-step labeled bore/slot/peg tolerance coupon STL generator
│   └── bambu_viewer.py                         # offline localhost WebGL2 3D viewer (AMS colors, cut slider, finding pins)
├── cad_lib/                                    # Optional composable manifold3d CAD primitives (requirements-cad.txt)
│   ├── fasteners.py                            # sacrificial-bridge counterbores, hex nut pockets, roofed horizontal holes
│   ├── hardware.py                             # press-fit/embedded magnets, wall keyholes, Cherry MX cutouts
│   ├── mechanisms.py                           # strain-checked snap arms, 45-deg corbels, tilted bed stances
│   ├── text_and_color.py                       # raised/engraved/flush lettering, hex/slot grilles, non-coplanar color splits
│   └── exporters.py                            # manifold3d -> .stl / .npz / multi-color plate manifest
├── skills/
│   └── panda-panda-panda/                      # Portable AI coding agent skill (Claude Code / Codex / OpenCode)
│       ├── SKILL.md
│       └── references/
│           ├── design-and-cad-rules.md
│           ├── host-adapter.md
│           ├── slicing-and-ams.md
│           ├── troubleshooting.md
│           └── workflow.md
├── examples/
│   ├── hueforge_oil_painting_starter.py
│   └── mx_clicker_plaque_starter.py
└── tests/
    ├── test_bambu_tools.py
    ├── test_cad_lib.py
    └── test_repo_hygiene.py
```

---

## Running Tests

```bash
python3 -m pytest -v
```

All core script tests run offline using pure Python stdlib fixtures (no printer or Bambu Studio installation required in CI).

## License

MIT — see [LICENSE](LICENSE).
