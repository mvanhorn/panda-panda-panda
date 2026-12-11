#!/usr/bin/env python3
"""Post-print animated assembly and disconnect guide generator (pure Python 3.9+ stdlib).

Supports:
  - inspect-steps : Inspect a .3mf (and optional manifest) for assembly, support, brim, pause-z, or fin steps.
  - render-html   : Wrap looping GIF(s) and DO/AVOID callouts in a T3-native interactive HTML guide card.
  - render-webgl  : Offline zero-dependency fallback rendering real .3mf meshes in a 60fps WebGL2 T3 HTML stage.
  - animate-studio: Turn a dark-backdrop photorealistic studio render into a 24fps looping HD GIF via ffmpeg.
"""

from __future__ import annotations

import argparse
import base64
import html as html_lib
import importlib.util
import json
import math
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import bambu_cad_preview as bcp  # noqa: E402

DEFAULT_SLOT_COLORS: List[Tuple[int, int, int]] = [
    (242, 245, 250),  # A1 White
    (205, 48, 36),    # A2 Red
    (18, 58, 168),    # A3 Blue
    (255, 112, 26),   # A4 Orange
]


def _hex_to_rgb(hx: str, fallback: Tuple[int, int, int] = (140, 155, 180)) -> Tuple[int, int, int]:
    cleaned = str(hx or "").strip().lstrip("#")
    if len(cleaned) >= 6:
        try:
            return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
        except ValueError:
            pass
    return fallback


def _safe_json_for_script(obj: Any) -> str:
    """Serialize JSON safe to embed inside an HTML <script> element."""
    return json.dumps(obj, separators=(",", ":")).replace("</", "<\\/")


def _extract_3mf_settings_and_pauses(path: Path) -> Tuple[Dict[str, Any], List[float]]:
    settings: Dict[str, Any] = {}
    pause_zs: List[float] = []
    if path.suffix.lower() != ".3mf" or not path.is_file():
        return settings, pause_zs

    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if "Metadata/project_settings.config" in names:
            try:
                settings = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8", errors="replace"))
            except Exception:
                settings = {}

        if "Metadata/custom_gcode_per_layer.xml" in names:
            try:
                xml_raw = zf.read("Metadata/custom_gcode_per_layer.xml").decode("utf-8", errors="replace")
                root = ET.fromstring(xml_raw)
                for layer_el in root.iter("layer"):
                    gcode = layer_el.attrib.get("extra", "") or layer_el.attrib.get("gcode", "")
                    is_pause = ("M400 U1" in gcode) or ("M600" in gcode) or (layer_el.attrib.get("type") == "2")
                    if is_pause:
                        z_attr = layer_el.attrib.get("top_z")
                        if z_attr is not None:
                            try:
                                pause_zs.append(round(float(z_attr), 2))
                            except ValueError:
                                pass
            except Exception:
                pass

        for name in sorted(names):
            if name.startswith("Metadata/plate_") and name.endswith(".gcode"):
                try:
                    raw = zf.read(name).decode("utf-8", errors="replace")
                    if "M400 U1" in raw:
                        cur_z: Optional[float] = None
                        for line in raw.splitlines():
                            m_z = re.match(r"^;?\s*Z_HEIGHT:\s*([0-9.]+)", line)
                            if m_z:
                                cur_z = float(m_z.group(1))
                            elif line.startswith("G1 ") and " Z" in line:
                                m_g1 = re.search(r"\bZ([0-9.]+)", line)
                                if m_g1:
                                    cur_z = float(m_g1.group(1))
                            elif "M400 U1" in line and cur_z is not None:
                                z_val = round(cur_z, 2)
                                if z_val not in pause_zs:
                                    pause_zs.append(z_val)
                except Exception:
                    pass

    return settings, sorted(set(pause_zs))


def inspect_steps(input_path: Path, manifest_path: Optional[Path] = None) -> Dict[str, Any]:
    """Detect whether a printed model needs assembly or disconnect guides and generate step metadata."""
    in_path = Path(input_path).resolve()
    if not in_path.is_file():
        raise FileNotFoundError(f"Model file not found: {in_path}")

    scene = bcp._load_scene(in_path)
    objects = scene.get("objects") or []
    obj_names = [str(o.get("name") or f"object_{i + 1}") for i, o in enumerate(objects)]
    settings, pause_zs = _extract_3mf_settings_and_pauses(in_path)

    manifest: Dict[str, Any] = {}
    if manifest_path is not None:
        mpath = Path(manifest_path).resolve()
        if not mpath.is_file():
            raise FileNotFoundError(f"Manifest not found: {mpath}")
        manifest = json.loads(mpath.read_text(encoding="utf-8"))

    for pz in manifest.get("pause_z") or []:
        try:
            z_val = round(float(pz), 2)
            if z_val not in pause_zs:
                pause_zs.append(z_val)
        except (TypeError, ValueError):
            pass
    pause_zs = sorted(set(pause_zs))

    triggers: List[str] = []
    steps: List[Dict[str, Any]] = []

    has_supports = str(settings.get("enable_support", "0")).strip() in ("1", "true", "True")
    brim_type = str(settings.get("brim_type", "no_brim")).strip().lower()
    has_brim = brim_type not in ("", "no_brim", "auto_brim")
    has_multi_part = len(objects) >= 2 or bool(manifest.get("assembly_steps"))
    has_fins = bool(manifest.get("stabilizer_fins")) or any("fin" in n.lower() for n in obj_names)
    has_flexi = bool(manifest.get("flexi_joint")) or any("flexi" in n.lower() for n in obj_names)
    has_bridge = bool(manifest.get("sacrificial_bridge"))

    if pause_zs:
        triggers.append("pause_z")
        z_list = ", ".join(f"{z:g} mm" for z in pause_zs)
        steps.append({
            "kind": "pause_insert",
            "title": f"Mid-print insert at Z = {z_list}",
            "do": f"When the printer pauses (M400 U1) at {z_list}, verify magnet/nut polarity, seat flush below the top layer, and tap Resume.",
            "avoid": "Do not bump the build plate or leave hardware protruding above the paused layer where the nozzle can strike it.",
        })

    if has_multi_part:
        triggers.append("multi_part_assembly")
        custom_steps = manifest.get("assembly_steps") or []
        glue_spec = str(manifest.get("glue") or "").strip()
        if custom_steps:
            for cs in custom_steps:
                if "glue" in cs:
                    raw_step_glue = cs.get("glue")
                    if (
                        raw_step_glue is False
                        or raw_step_glue is None
                        or str(raw_step_glue).strip().lower() in ("", "false", "none", "no")
                    ):
                        step_glue = ""
                    elif raw_step_glue is True:
                        step_glue = glue_spec or "gel CA super glue"
                    else:
                        step_glue = str(raw_step_glue).strip()
                else:
                    step_glue = glue_spec
                do_text = str(cs.get("do") or "Align mating features and press parts together straight along the insertion axis.")
                if step_glue and "glue" not in do_text.lower():
                    do_text = f"Apply small dots of {step_glue} to mating flat surfaces first. {do_text}"
                steps.append({
                    "kind": "assembly",
                    "title": str(cs.get("title") or "Assemble printed parts"),
                    "glue": step_glue or None,
                    "do": do_text,
                    "avoid": str(cs.get("avoid") or "Keep super glue away from mechanical switch sockets, cross stems, and moving joints; do not pry flat parts off a hot bed."),
                })
        else:
            joined = ", ".join(obj_names[:6])
            glue_hint = (
                f" Apply small dots of {glue_spec} on flat inlay pockets or trim strips (never on switch sockets or stems)."
                if glue_spec
                else " Use small dots of gel CA super glue for flat inlaid tiles or trim strips; snap mechanical switches and keycaps dry with zero glue."
            )
            steps.append({
                "kind": "assembly",
                "title": f"Assemble {len(objects)} printed parts",
                "glue": glue_spec or "gel CA super glue (flat inlays/trim only)",
                "do": f"Let the build plate cool below 30 C, remove parts ({joined}), align sockets/pegs straight, and press flush.{glue_hint}",
                "avoid": "Keep super glue away from mechanical MX switches, cross stems, and moving flexi joints; do not pry flat tiles off a hot 55 C bed.",
            })

    if has_supports or has_fins:
        if has_supports:
            triggers.append("tree_supports")
        if has_fins:
            triggers.append("stabilizer_fins")
        steps.append({
            "kind": "disconnect_supports",
            "title": "Disconnect standing supports and stabilizer fins",
            "do": "Wait until cool, brace the main print right next to the seam, and fold standing stabilizer fins or tree pillars cleanly outward.",
            "avoid": "Never yank upward or pry sideways against delicate upper domes, ears, or thin limbs. Snip stubborn tips with flush cutters.",
        })

    if has_brim:
        triggers.append("brim")
        steps.append({
            "kind": "disconnect_brim",
            "title": f"Peel {brim_type.replace('_', ' ')} brim",
            "do": "Lift one corner of the outer brim after cooling and peel steadily around the perimeter, trimming any lip with a deburring tool.",
            "avoid": "Do not rip the brim upward against thin wall corners while PLA is still warm.",
        })

    if has_flexi:
        triggers.append("flexi_joint")
        steps.append({
            "kind": "disconnect_flexi",
            "title": "Break free print-in-place flexi joints",
            "do": "Cool completely, score only the Z=0 underside seam lightly, brace the torso behind the joint, and rock strictly along the walking swing axis.",
            "avoid": "Never pull a hinged flexi leg straight outward sideways perpendicular to its internal axle pin.",
        })

    if has_bridge:
        triggers.append("sacrificial_bridge")
        steps.append({
            "kind": "punch_bridge",
            "title": "Punch through two-layer counterbore bridge",
            "do": "Push a hex key or screw straight down along the bore axis to pop the thin 0.4 mm sacrificial membrane out cleanly.",
            "avoid": "Do not pry sideways inside the screw bore or over-drill past the counterbore shelf.",
        })

    filament_hexes = [str(c) for c in (settings.get("filament_colour") or []) if c]
    palette_desc = ", ".join(filament_hexes) if filament_hexes else "loaded AMS PLA colors"
    parts_desc = ", ".join(obj_names) if obj_names else in_path.stem

    studio_prompts: Dict[str, str] = {}
    if has_multi_part or pause_zs:
        studio_prompts["assembly"] = (
            f"Photorealistic 3/4 isometric exploded-view studio render on a smooth dark obsidian-slate backdrop "
            f"of the 3D-printed Bambu PLA parts ({parts_desc}) in {palette_desc}. Separate each mating piece "
            f"cleanly vertically with dark space between parts so each part can be animated downward into place. "
            f"Apple Hardware macro studio lighting, authentic satin PLA micro-layer texture, 16:9 horizontal, "
            f"no text labels, no arrows, no UI overlays."
        )
    if has_supports or has_fins or has_flexi or has_brim or has_bridge:
        removal_items: List[str] = []
        if has_supports:
            removal_items.append("branching amber/gold tree support pillars")
        if has_fins:
            removal_items.append("standing amber/gold breakaway stabilizer fins")
        if has_brim:
            removal_items.append("a thin amber/gold outer brim ring at the base")
        if has_flexi:
            removal_items.append("highlighted print-in-place articulated hinge seams")
        if has_bridge:
            removal_items.append("a thin two-layer sacrificial counterbore membrane ready to punch through")
        removal_desc = ", ".join(removal_items)
        studio_prompts["disconnect"] = (
            f"Photorealistic 3/4 studio macro render on a dark slate workbench of the freshly 3D-printed PLA model "
            f"({parts_desc}) showing {removal_desc} clearly separated from the main body. Dramatic rim lighting "
            f"separating amber removable material from the main print, 16:9 horizontal, no hands, no text, no arrows, no UI overlays."
        )

    return {
        "input": str(in_path),
        "needs_guide": bool(triggers),
        "triggers": triggers,
        "object_count": len(objects),
        "objects": obj_names,
        "pause_z": pause_zs,
        "enable_support": has_supports,
        "brim_type": brim_type,
        "steps": steps,
        "studio_prompts": studio_prompts,
    }


def render_html_guide(
    spec: Dict[str, Any],
    out_html: Path,
    embed_base64: bool = False,
) -> Dict[str, Any]:
    """Generate a T3-native interactive HTML guide embedding looping GIFs via static <img> tags."""
    tabs = spec.get("tabs") or []
    if not tabs:
        raise ValueError("Guide spec must include at least one entry in 'tabs'")

    resolved_tabs: List[Dict[str, str]] = []
    img_tags: List[str] = []
    btn_tags: List[str] = []

    for idx, tab in enumerate(tabs):
        label = str(tab.get("label") or f"Step {idx + 1}").strip()
        gif_raw = str(tab.get("gif") or "").strip()
        if not gif_raw:
            raise ValueError(f"Tab {idx} ({label!r}) is missing 'gif' path")
        gif_path = Path(gif_raw).expanduser().resolve()
        if not gif_path.is_file():
            raise FileNotFoundError(f"GIF not found for tab {idx} ({label!r}): {gif_path}")

        if embed_base64:
            b64 = base64.b64encode(gif_path.read_bytes()).decode("ascii")
            src_val = f"data:image/gif;base64,{b64}"
        else:
            src_val = str(gif_path)

        tone = str(tab.get("tone") or "primary").strip().lower()
        warn_cls = " warn" if tone in ("warn", "warning", "disconnect") else ""
        active_cls = " active" if idx == 0 else ""

        btn_tags.append(
            f'    <button class="tab{warn_cls}{active_cls}" data-idx="{idx}">'
            f'{html_lib.escape(label)}</button>'
        )
        alt_text = str(tab.get("alt") or label)
        img_tags.append(
            f'      <img class="{active_cls.strip()}" data-gif="{idx}" '
            f'src="{html_lib.escape(src_val, quote=True)}" '
            f'alt="{html_lib.escape(alt_text, quote=True)}" />'
        )
        resolved_tabs.append({
            "doText": str(tab.get("do") or ""),
            "dontText": str(tab.get("avoid") or ""),
        })

    title = str(spec.get("title") or "Assembly & Disconnect Guide").strip()
    subtitle = str(spec.get("subtitle") or "").strip()
    copy_json = _safe_json_for_script(resolved_tabs)

    header_html = ""
    if subtitle:
        header_html = (
            f'  <div class="head">\n'
            f'    <p class="h-title">{html_lib.escape(title)}</p>\n'
            f'    <p class="h-sub">{html_lib.escape(subtitle)}</p>\n'
            f'  </div>\n'
        )

    tabs_bar_html = ""
    if len(tabs) > 1:
        tabs_bar_html = '  <div class="tabs" role="tablist">\n' + "\n".join(btn_tags) + "\n  </div>\n"

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{html_lib.escape(title)}</title>
<style>
  :root {{ color-scheme: light dark; }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    background: transparent;
    color: var(--foreground, #0f172a);
    font-family: var(--font-sans, -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif);
  }}
  .wrap {{
    width: 100%;
    max-width: 728px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .head {{ display: flex; flex-direction: column; gap: 2px; }}
  .h-title {{ margin: 0; font-size: 14px; font-weight: 700; }}
  .h-sub {{ margin: 0; font-size: 12px; color: var(--muted-foreground, #64748b); }}
  .tabs {{ display: flex; gap: 6px; flex-wrap: wrap; }}
  .tab {{
    appearance: none;
    border: 1px solid var(--border, rgba(148,163,184,0.3));
    background: var(--card, rgba(255,255,255,0.06));
    color: var(--foreground, #0f172a);
    font-family: inherit;
    font-size: 12px;
    font-weight: 600;
    padding: 7px 13px;
    border-radius: var(--radius, 9px);
    cursor: pointer;
    transition: all .15s;
  }}
  .tab.active {{
    background: var(--accent, #2563eb);
    color: var(--accent-foreground, #ffffff);
    border-color: transparent;
  }}
  .tab.warn.active {{
    background: var(--warning, #d97706);
    color: #ffffff;
    border-color: transparent;
  }}
  .card {{
    background: var(--card, rgba(255,255,255,0.04));
    border: 1px solid var(--border, rgba(148,163,184,0.24));
    border-radius: var(--radius, 12px);
    padding: 16px;
  }}
  .gif-stage {{
    width: 100%;
    border-radius: 10px;
    overflow: hidden;
    border: 1px solid var(--border, rgba(56,189,248,0.28));
    background: #090e1a;
  }}
  .gif-stage img {{ width: 100%; display: none; }}
  .gif-stage img.active {{ display: block; }}
  .callouts {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
    margin-top: 10px;
  }}
  .do-box {{
    padding: 9px 11px;
    border-radius: 8px;
    font-size: 12px;
    line-height: 1.4;
    background: rgba(34, 197, 94, 0.11);
    border: 1px solid rgba(34, 197, 94, 0.34);
  }}
  .dont-box {{
    padding: 9px 11px;
    border-radius: 8px;
    font-size: 12px;
    line-height: 1.4;
    background: var(--destructive-surface, rgba(239, 68, 68, 0.11));
    border: 1px solid rgba(239, 68, 68, 0.34);
  }}
  .tag {{
    font-family: var(--font-mono, ui-monospace, monospace);
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.05em;
    display: block;
    margin-bottom: 3px;
  }}
  .tag.do {{ color: var(--success, #16a34a); }}
  .tag.dont {{ color: var(--destructive, #dc2626); }}
  @media (max-width: 560px) {{
    .callouts {{ grid-template-columns: 1fr; }}
  }}
</style>
</head>
<body>
<div class="wrap">
{header_html}{tabs_bar_html}  <div class="card">
    <div class="gif-stage">
{chr(10).join(img_tags)}
    </div>
    <div class="callouts">
      <div class="do-box"><span class="tag do">DO THIS</span><span id="do-txt"></span></div>
      <div class="dont-box"><span class="tag dont">AVOID</span><span id="dont-txt"></span></div>
    </div>
  </div>
</div>
<script>
const COPY = {copy_json};
function selectTab(i) {{
  if (i < 0 || i >= COPY.length) return;
  document.querySelectorAll(".tab").forEach((b, k) => b.classList.toggle("active", k === i));
  document.querySelectorAll("[data-gif]").forEach((el, k) => el.classList.toggle("active", k === i));
  document.getElementById("do-txt").textContent = COPY[i].doText;
  document.getElementById("dont-txt").textContent = COPY[i].dontText;
}}
document.querySelectorAll(".tab").forEach(b => b.addEventListener("click", () => selectTab(Number(b.dataset.idx))));
selectTab(0);
</script>
</body>
</html>
"""
    out_path = Path(out_html).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")
    return {
        "verdict": "OK",
        "out_html": str(out_path),
        "tab_count": len(tabs),
        "embed_base64": embed_base64,
        "bytes": out_path.stat().st_size,
    }


def _cluster_reduce_mesh(
    verts: Sequence[Tuple[float, float, float]],
    faces: Sequence[Tuple[int, int, int]],
    tri_slots: Sequence[int],
    target_faces: int,
) -> Tuple[List[Tuple[float, float, float]], List[Tuple[int, int, int]], List[int]]:
    """Surface-preserving Rossignac-Borrel spatial vertex clustering, coarsening the grid until within target_faces."""
    if len(faces) <= target_faces or target_faces <= 0:
        return list(verts), list(faces), list(tri_slots)

    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]
    span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs), 1e-3)
    x0, y0, z0 = min(xs), min(ys), min(zs)

    def cluster_once(grid_n: int) -> Tuple[List[Tuple[float, float, float]], List[Tuple[int, int, int]], List[int]]:
        cell = span / float(max(2, grid_n))
        cell_accum: Dict[Tuple[int, int, int], List[float]] = {}
        cell_id: Dict[Tuple[int, int, int], int] = {}
        v_to_new: List[int] = [0] * len(verts)
        for idx, (vx, vy, vz) in enumerate(verts):
            key = (int((vx - x0) / cell), int((vy - y0) / cell), int((vz - z0) / cell))
            nid = cell_id.get(key)
            if nid is None:
                nid = len(cell_id)
                cell_id[key] = nid
                cell_accum[key] = [vx, vy, vz, 1.0]
            else:
                acc = cell_accum[key]
                acc[0] += vx
                acc[1] += vy
                acc[2] += vz
                acc[3] += 1.0
            v_to_new[idx] = nid

        new_verts: List[Tuple[float, float, float]] = [(0.0, 0.0, 0.0)] * len(cell_id)
        for key, nid in cell_id.items():
            acc = cell_accum[key]
            inv = 1.0 / acc[3]
            new_verts[nid] = (acc[0] * inv, acc[1] * inv, acc[2] * inv)

        new_faces: List[Tuple[int, int, int]] = []
        new_slots: List[int] = []
        for fi, (a, b, c) in enumerate(faces):
            na, nb, nc = v_to_new[a], v_to_new[b], v_to_new[c]
            if na == nb or nb == nc or nc == na:
                continue
            new_faces.append((na, nb, nc))
            new_slots.append(tri_slots[fi] if fi < len(tri_slots) else 1)
        return new_verts, new_faces, new_slots

    grid_n = max(4, int(round(math.sqrt(max(12, target_faces) * 0.55))))
    best_v, best_f, best_s = list(verts), list(faces), list(tri_slots)
    for _ in range(10):
        nv, nf, ns = cluster_once(grid_n)
        if nf:
            best_v, best_f, best_s = nv, nf, ns
            if len(nf) <= target_faces:
                return best_v, best_f, best_s
        if grid_n <= 2:
            break
        # Coarsen proportionally to overage ratio so we converge within a few passes
        ratio = math.sqrt(target_faces / float(max(len(nf), target_faces + 1))) if nf else 0.7
        next_n = max(2, min(grid_n - 1, int(round(grid_n * max(0.45, min(0.85, ratio))))))
        grid_n = next_n
    return best_v, best_f, best_s


def _pack_slot_chunks(
    verts: Sequence[Tuple[float, float, float]],
    faces: Sequence[Tuple[int, int, int]],
    cx: float,
    cy: float,
    zmin: float,
    quant_scale: float,
    col: Tuple[int, int, int],
) -> List[Dict[str, Any]]:
    """Pack triangles into one or more uint16-safe WebGL draw chunks without dropping any faces."""
    chunks: List[Dict[str, Any]] = []
    v_map: Dict[int, int] = {}
    compact_v: List[Tuple[float, float, float]] = []
    compact_f: List[Tuple[int, int, int]] = []

    def flush() -> None:
        if not compact_f:
            return
        v_bytes = bytearray()
        for vx, vy, vz in compact_v:
            qx = max(-32767, min(32767, int(round(vx * quant_scale))))
            qy = max(-32767, min(32767, int(round(vy * quant_scale))))
            qz = max(-32767, min(32767, int(round(vz * quant_scale))))
            v_bytes.extend(struct.pack("<hhh", qx, qy, qz))
        f_bytes = bytearray()
        for a, b, c in compact_f:
            f_bytes.extend(struct.pack("<HHH", a, b, c))
        chunks.append({
            "v": base64.b64encode(bytes(v_bytes)).decode("ascii"),
            "f": base64.b64encode(bytes(f_bytes)).decode("ascii"),
            "c": list(col),
        })

    for f0, f1, f2 in faces:
        if len(compact_v) >= 60000:
            flush()
            v_map.clear()
            compact_v.clear()
            compact_f.clear()
        tri: List[int] = []
        for vi in (f0, f1, f2):
            ni = v_map.get(vi)
            if ni is None:
                ni = len(compact_v)
                v_map[vi] = ni
                vx, vy, vz = verts[vi]
                compact_v.append((vx - cx, vy - cy, vz - zmin))
            tri.append(ni)
        compact_f.append((tri[0], tri[1], tri[2]))
    flush()
    return chunks


def render_webgl_guide(
    input_path: Path,
    out_html: Path,
    title: Optional[str] = None,
    manifest_path: Optional[Path] = None,
    max_total_faces: Optional[int] = None,
) -> Dict[str, Any]:
    """Generate a zero-dependency offline 60fps WebGL2 interactive 3D guide from a .3mf/.stl/.npz."""
    in_path = Path(input_path).resolve()
    info = inspect_steps(in_path, manifest_path=manifest_path)
    manifest: Dict[str, Any] = {}
    if manifest_path is not None and Path(manifest_path).is_file():
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))

    scene = bcp._load_scene(in_path)
    settings, _ = _extract_3mf_settings_and_pauses(in_path)
    slot_hexes = settings.get("filament_colour") or []
    palette = [_hex_to_rgb(hx, DEFAULT_SLOT_COLORS[i % len(DEFAULT_SLOT_COLORS)]) for i, hx in enumerate(slot_hexes)]
    if not palette:
        palette = list(DEFAULT_SLOT_COLORS)

    # Compute global scene bounds so we center around origin
    xs: List[float] = []
    ys: List[float] = []
    zs: List[float] = []
    for obj in scene.get("objects") or []:
        for p in obj.get("parts") or []:
            for vx, vy, vz in p.get("verts") or []:
                xs.append(vx)
                ys.append(vy)
                zs.append(vz)
    if not xs:
        raise ValueError(f"No geometry found in {in_path}")

    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    zmin = min(zs)
    span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - zmin, 20.0)
    # Scale quantized Int16 so coordinates stay safely within [-30000, 30000]
    quant_scale = min(20.0, 28000.0 / max(span, 1.0))

    all_parts_count = sum(len(obj.get("parts") or []) for obj in (scene.get("objects") or []))
    per_part_budget = max(400, max_total_faces // max(1, all_parts_count)) if max_total_faces else None

    explicit_offsets: Dict[str, List[float]] = dict(manifest.get("assembly_offsets") or {})
    has_explicit_assembly = bool(explicit_offsets)

    packed_objects: List[Dict[str, Any]] = []
    for oi, obj in enumerate(scene.get("objects") or []):
        obj_name = str(obj.get("name") or f"Part {oi + 1}")
        parts_out: List[Dict[str, Any]] = []
        for p in obj.get("parts") or []:
            verts = p.get("verts") or []
            faces = p.get("faces") or []
            if not verts or not faces:
                continue
            tri_slots = list(p.get("tri_slots") or [])
            if len(tri_slots) != len(faces):
                fallback_slot = int(tri_slots[0]) if tri_slots else 1
                tri_slots = [fallback_slot] * len(faces)
            if per_part_budget is not None and len(faces) > per_part_budget:
                verts, faces, tri_slots = _cluster_reduce_mesh(verts, faces, tri_slots, per_part_budget)

            # Group triangles by exact AMS filament slot (1-based) so single- and multi-color painted parts match real colors
            by_slot: Dict[int, List[Tuple[int, int, int]]] = {}
            for fi, face in enumerate(faces):
                slot = int(tri_slots[fi]) if fi < len(tri_slots) and int(tri_slots[fi]) >= 1 else 1
                by_slot.setdefault(slot, []).append(face)

            for slot, slot_faces in sorted(by_slot.items()):
                col = palette[(slot - 1) % len(palette)]
                parts_out.extend(_pack_slot_chunks(verts, slot_faces, cx, cy, zmin, quant_scale, col))

        if parts_out:
            raw_off = explicit_offsets.get(obj_name)
            if raw_off and len(raw_off) == 3:
                move_vec = [float(raw_off[0]), float(raw_off[1]), float(raw_off[2])]
            elif has_explicit_assembly:
                # In explicit assembly mode, objects omitted from assembly_offsets stay stationary at [0, 0, 0]
                move_vec = [0.0, 0.0, 0.0]
            else:
                # Plate viewer separation mode lifts objects cleanly apart vertically for inspection
                move_vec = [0.0, 0.0, 0.0 if oi == 0 else min(90.0, 22.0 + oi * 18.0)]
            packed_objects.append({
                "name": obj_name,
                "moveVec": move_vec,
                "parts": parts_out,
            })

    guide_title = title or f"{in_path.stem} - 3D Plate & Steps Guide"
    steps = info["steps"] or [{
        "title": "Inspect printed geometry",
        "do": "Let the build plate cool below 30 C before flexing the PEI sheet to release the part cleanly.",
        "avoid": "Do not pry flat PLA parts off a hot 55 C build plate.",
    }]
    slider_label = "ASSEMBLE" if has_explicit_assembly else "SEPARATE"
    subtitle = (
        "Interactive 60fps WebGL2 assembly guide from 3MF geometry - drag to orbit 360 deg"
        if has_explicit_assembly
        else "Interactive 60fps WebGL2 plate viewer from 3MF geometry (bed layout) - drag to orbit 360 deg"
    )
    payload_json = _safe_json_for_script({
        "quantScale": quant_scale,
        "span": span,
        "hasExplicitAssembly": has_explicit_assembly,
        "objects": packed_objects,
        "steps": steps,
    })

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{html_lib.escape(guide_title)}</title>
<style>
  :root {{ color-scheme: light dark; }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0; background: transparent;
    color: var(--foreground, #0f172a);
    font-family: var(--font-sans, -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif);
  }}
  .wrap {{ width: 100%; max-width: 728px; margin: 0 auto; display: flex; flex-direction: column; gap: 10px; }}
  .card {{
    background: var(--card, rgba(255,255,255,0.04));
    border: 1px solid var(--border, rgba(148,163,184,0.24));
    border-radius: var(--radius, 12px);
    padding: 16px;
  }}
  .head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }}
  .title {{ margin: 0; font-size: 14px; font-weight: 700; }}
  .sub {{ margin: 2px 0 0 0; font-size: 12px; color: var(--muted-foreground, #64748b); }}
  .badge {{ font-family: var(--font-mono, ui-monospace, monospace); font-size: 11px; padding: 3px 9px; border-radius: 999px; background: var(--secondary, rgba(148,163,184,0.16)); }}
  .step-row {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }}
  .step-btn {{
    border: 1px solid var(--border, rgba(148,163,184,0.28)); background: transparent;
    color: var(--muted-foreground, #64748b); font-family: inherit; font-size: 12px; font-weight: 500;
    padding: 5px 10px; border-radius: 999px; cursor: pointer;
  }}
  .step-btn.active {{ background: var(--accent, #2563eb); color: var(--accent-foreground, #ffffff); border-color: transparent; }}
  .stage {{
    position: relative; width: 100%; height: 350px; border-radius: 10px; overflow: hidden;
    background: radial-gradient(circle at 50% 30%, #172033 0%, #0b1120 78%, #070b14 100%);
    border: 1px solid rgba(56,189,248,0.28);
  }}
  .stage canvas {{ width: 100%; height: 100%; display: block; cursor: grab; }}
  .stage canvas:active {{ cursor: grabbing; }}
  .hud-tr {{ position: absolute; top: 10px; right: 10px; display: flex; gap: 6px; }}
  .hud-btn {{
    border: 1px solid rgba(148,163,184,0.35); background: rgba(10,15,28,0.78); color: #e2e8f0;
    font-size: 11px; padding: 4px 9px; border-radius: 6px; cursor: pointer;
  }}
  .hud-bl {{
    position: absolute; bottom: 10px; left: 10px; right: 10px;
    display: flex; align-items: center; gap: 8px; padding: 6px 10px; border-radius: 8px;
    background: rgba(10,15,28,0.75); border: 1px solid rgba(148,163,184,0.22);
    color: #94a3b8; font-family: var(--font-mono, ui-monospace, monospace); font-size: 10.5px;
  }}
  .hud-bl input {{ flex: 1; accent-color: #38bdf8; }}
  .callouts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 10px; }}
  .do-box {{ padding: 9px 11px; border-radius: 8px; font-size: 12px; line-height: 1.4; background: rgba(34,197,94,0.11); border: 1px solid rgba(34,197,94,0.34); }}
  .dont-box {{ padding: 9px 11px; border-radius: 8px; font-size: 12px; line-height: 1.4; background: var(--destructive-surface, rgba(239,68,68,0.11)); border: 1px solid rgba(239,68,68,0.34); }}
  .tag {{ font-family: var(--font-mono, ui-monospace, monospace); font-size: 10px; font-weight: 700; display: block; margin-bottom: 3px; }}
  .tag.do {{ color: var(--success, #16a34a); }}
  .tag.dont {{ color: var(--destructive, #dc2626); }}
  .nav-row {{ display: flex; justify-content: space-between; align-items: center; margin-top: 10px; }}
  .nav-btn {{ border: 1px solid var(--border, rgba(148,163,184,0.3)); background: var(--secondary, rgba(148,163,184,0.14)); color: var(--foreground, #0f172a); font-size: 12px; padding: 5px 12px; border-radius: 6px; cursor: pointer; }}
  @media (max-width: 560px) {{ .callouts {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <div class="head">
      <div>
        <p class="title">{html_lib.escape(guide_title)}</p>
        <p class="sub">{html_lib.escape(subtitle)}</p>
      </div>
      <span class="badge" id="stepCounter">Step 1 / {len(steps)}</span>
    </div>
    <div class="step-row" id="stepTabs"></div>
    <div class="stage">
      <canvas id="gl"></canvas>
      <div class="hud-tr">
        <button class="hud-btn" id="playBtn">Pause</button>
        <button class="hud-btn" id="resetBtn">Reset</button>
      </div>
      <div class="hud-bl">
        <span>{slider_label}</span>
        <input type="range" id="scrub" min="0" max="100" value="0" />
        <span>Drag to orbit</span>
      </div>
    </div>
    <div class="callouts">
      <div class="do-box"><span class="tag do">DO THIS</span><span id="doTxt"></span></div>
      <div class="dont-box"><span class="tag dont">AVOID</span><span id="dontTxt"></span></div>
    </div>
    <div class="nav-row" id="stepNav">
      <button class="nav-btn" id="prevStep">Prev</button>
      <span class="sub" id="stepTitle"></span>
      <button class="nav-btn" id="nextStep">Next</button>
    </div>
  </div>
</div>
<script>
const DATA = {payload_json};
let curStep = 0;
const stepTabs = document.getElementById("stepTabs");
function showStep(idx) {{
  curStep = ((idx % DATA.steps.length) + DATA.steps.length) % DATA.steps.length;
  const s = DATA.steps[curStep];
  document.getElementById("stepCounter").textContent = "Step " + (curStep + 1) + " / " + DATA.steps.length;
  document.getElementById("stepTitle").textContent = s.title || "";
  document.getElementById("doTxt").textContent = s.do || "";
  document.getElementById("dontTxt").textContent = s.avoid || "";
  stepTabs.querySelectorAll(".step-btn").forEach((b, k) => b.classList.toggle("active", k === curStep));
}}
DATA.steps.forEach((s, i) => {{
  const b = document.createElement("button");
  b.className = "step-btn" + (i === 0 ? " active" : "");
  b.textContent = (i + 1) + ". " + (s.title || "Step " + (i + 1));
  b.onclick = () => showStep(i);
  stepTabs.appendChild(b);
}});
document.getElementById("prevStep").onclick = () => showStep(curStep - 1);
document.getElementById("nextStep").onclick = () => showStep(curStep + 1);
if (DATA.steps.length <= 1) {{
  stepTabs.style.display = "none";
  document.getElementById("stepNav").style.display = "none";
}}
showStep(0);

const canvas = document.getElementById("gl");
const gl = canvas.getContext("webgl2", {{ antialias: true, alpha: true }});
if (gl) {{
  const vs = `#version 300 es
  layout(location=0) in vec3 aPos;
  layout(location=1) in vec3 aNorm;
  uniform mat4 uMVP, uModel;
  out vec3 vN, vW;
  void main() {{
    vec4 wp = uModel * vec4(aPos, 1.0);
    vW = wp.xyz;
    vN = normalize(mat3(uModel) * aNorm);
    gl_Position = uMVP * wp;
  }}`;
  const fs = `#version 300 es
  precision highp float;
  in vec3 vN, vW;
  uniform vec3 uCol, uEye;
  out vec4 oCol;
  void main() {{
    vec3 N = normalize(vN); if (!gl_FrontFacing) N = -N;
    vec3 V = normalize(uEye - vW);
    vec3 L1 = normalize(vec3(0.45, -0.55, 0.72));
    vec3 L2 = normalize(vec3(-0.6, 0.35, 0.45));
    float d1 = max(dot(N, L1), 0.0), d2 = max(dot(N, L2), 0.0);
    float spec = pow(max(dot(N, normalize(L1 + V)), 0.0), 32.0) * 0.35;
    float rim = pow(1.0 - max(dot(N, V), 0.0), 3.0) * 0.22;
    oCol = vec4(clamp(uCol * (0.32 + 0.58 * d1 + 0.18 * d2) + vec3(spec) + vec3(0.22, 0.68, 1.0) * rim, 0.0, 1.0), 1.0);
  }}`;
  const mkS = (t, s) => {{ const sh = gl.createShader(t); gl.shaderSource(sh, s); gl.compileShader(sh); return sh; }};
  const prog = gl.createProgram();
  gl.attachShader(prog, mkS(gl.VERTEX_SHADER, vs));
  gl.attachShader(prog, mkS(gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(prog);
  gl.useProgram(prog);
  const uMVP = gl.getUniformLocation(prog, "uMVP");
  const uModel = gl.getUniformLocation(prog, "uModel");
  const uCol = gl.getUniformLocation(prog, "uCol");
  const uEye = gl.getUniformLocation(prog, "uEye");

  const dec = (b64, T) => {{
    const bin = atob(b64), arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    return new T(arr.buffer);
  }};

  const objects = DATA.objects.map(o => ({{
    moveVec: o.moveVec || [0, 0, 0],
    parts: o.parts.map(p => {{
      const vq = dec(p.v, Int16Array), fq = dec(p.f, Uint16Array);
      const nf = fq.length / 3;
      const pos = new Float32Array(nf * 9), nrm = new Float32Array(nf * 9);
      const inv = 1.0 / DATA.quantScale;
      for (let i = 0; i < nf; i++) {{
        const i0 = fq[i*3], i1 = fq[i*3+1], i2 = fq[i*3+2];
        const x0 = vq[i0*3]*inv, y0 = vq[i0*3+1]*inv, z0 = vq[i0*3+2]*inv;
        const x1 = vq[i1*3]*inv, y1 = vq[i1*3+1]*inv, z1 = vq[i1*3+2]*inv;
        const x2 = vq[i2*3]*inv, y2 = vq[i2*3+1]*inv, z2 = vq[i2*3+2]*inv;
        const ux = x1-x0, uy = y1-y0, uz = z1-z0, vx = x2-x0, vy = y2-y0, vz = z2-z0;
        let nx = uy*vz - uz*vy, ny = uz*vx - ux*vz, nz = ux*vy - uy*vx;
        const nl = Math.hypot(nx, ny, nz) || 1; nx /= nl; ny /= nl; nz /= nl;
        const k = i * 9;
        pos[k]=x0; pos[k+1]=y0; pos[k+2]=z0; pos[k+3]=x1; pos[k+4]=y1; pos[k+5]=z1; pos[k+6]=x2; pos[k+7]=y2; pos[k+8]=z2;
        for (let m = 0; m < 3; m++) {{ nrm[k+m*3]=nx; nrm[k+m*3+1]=ny; nrm[k+m*3+2]=nz; }}
      }}
      const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
      const b0 = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b0); gl.bufferData(gl.ARRAY_BUFFER, pos, gl.STATIC_DRAW);
      gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
      const b1 = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b1); gl.bufferData(gl.ARRAY_BUFFER, nrm, gl.STATIC_DRAW);
      gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 0, 0);
      return {{ vao, count: nf * 3, col: [p.c[0]/255, p.c[1]/255, p.c[2]/255] }};
    }})
  }}));

  let yaw = 0.45, pitch = 0.55, dist = Math.max(90, DATA.span * 2.1), playing = true, simT = 0;
  let drag = false, lx = 0, ly = 0;
  canvas.addEventListener("pointerdown", e => {{ drag = true; lx = e.clientX; ly = e.clientY; canvas.setPointerCapture(e.pointerId); }});
  canvas.addEventListener("pointermove", e => {{ if (!drag) return; yaw -= (e.clientX - lx)*0.009; pitch = Math.max(0.1, Math.min(1.45, pitch + (e.clientY - ly)*0.008)); lx = e.clientX; ly = e.clientY; }});
  canvas.addEventListener("pointerup", () => drag = false);
  const scrub = document.getElementById("scrub");
  document.getElementById("playBtn").onclick = () => {{ playing = !playing; document.getElementById("playBtn").textContent = playing ? "Pause" : "Play"; }};
  document.getElementById("resetBtn").onclick = () => {{ yaw = 0.45; pitch = 0.55; dist = Math.max(90, DATA.span * 2.1); }};
  scrub.oninput = () => {{ playing = false; document.getElementById("playBtn").textContent = "Play"; simT = parseFloat(scrub.value)/100; }};

  const m4Mul = (a, b) => {{ const o = new Float32Array(16); for (let c=0;c<4;c++) for (let r=0;r<4;r++) o[c*4+r]=a[r]*b[c*4]+a[4+r]*b[c*4+1]+a[8+r]*b[c*4+2]+a[12+r]*b[c*4+3]; return o; }};
  const m4Persp = (fov, asp, n, f) => {{ const t=1/Math.tan(fov/2), nf=1/(n-f); return new Float32Array([t/asp,0,0,0, 0,t,0,0, 0,0,(f+n)*nf,-1, 0,0,2*f*n*nf,0]); }};
  const m4Look = (e, c, u) => {{
    let zx=e[0]-c[0], zy=e[1]-c[1], zz=e[2]-c[2], zl=Math.hypot(zx,zy,zz)||1; zx/=zl; zy/=zl; zz/=zl;
    let xx=u[1]*zz-u[2]*zy, xy=u[2]*zx-u[0]*zz, xz=u[0]*zy-u[1]*zx, xl=Math.hypot(xx,xy,xz)||1; xx/=xl; xy/=xl; xz/=xl;
    let yx=zy*xz-zz*xy, yy=zz*xx-zx*xz, yz=zx*xy-zy*xx;
    return new Float32Array([xx,yx,zx,0, xy,yy,zy,0, xz,yz,zz,0, -(xx*e[0]+xy*e[1]+xz*e[2]), -(yx*e[0]+yy*e[1]+yz*e[2]), -(zx*e[0]+zy*e[1]+zz*e[2]), 1]);
  }};
  const resize = () => {{
    const dpr = Math.min(window.devicePixelRatio || 1, 2), r = canvas.getBoundingClientRect();
    if (r.width < 10) return;
    canvas.width = Math.round(r.width * dpr); canvas.height = Math.round(r.height * dpr);
    gl.viewport(0, 0, canvas.width, canvas.height);
  }};
  window.addEventListener("resize", resize); resize();
  let last = performance.now();
  function frame(ts) {{
    const dt = Math.min(0.05, (ts - last) / 1000); last = ts;
    if (playing) {{ simT = (simT + dt * 0.28) % 1.0; scrub.value = String(Math.round(simT * 100)); }}
    gl.enable(gl.DEPTH_TEST); gl.clearColor(0,0,0,0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const ctr = [0, 0, DATA.span * 0.22];
    const eye = [ctr[0] + dist*Math.cos(pitch)*Math.sin(yaw), ctr[1] - dist*Math.cos(pitch)*Math.cos(yaw), ctr[2] + dist*Math.sin(pitch)];
    const vp = m4Mul(m4Persp(0.62, canvas.width / Math.max(1, canvas.height), 1, 4000), m4Look(eye, ctr, [0,0,1]));
    gl.uniform3fv(uEye, eye); gl.uniformMatrix4fv(uMVP, false, vp);
    const sm = t => {{ t = Math.max(0, Math.min(1, t)); return t*t*(3 - 2*t); }};
    const u = simT < 0.15 ? 0 : (simT < 0.72 ? sm((simT - 0.15) / 0.57) : (simT < 0.88 ? 1 : sm(1 - (simT - 0.88) / 0.12)));
    for (const o of objects) {{
      const k = DATA.hasExplicitAssembly ? u : (1 - u);
      const dx = k * o.moveVec[0], dy = k * o.moveVec[1], dz = k * o.moveVec[2];
      gl.uniformMatrix4fv(uModel, false, new Float32Array([1,0,0,0, 0,1,0,0, 0,0,1,0, dx,dy,dz,1]));
      for (const p of o.parts) {{
        gl.uniform3fv(uCol, p.col); gl.bindVertexArray(p.vao); gl.drawArrays(gl.TRIANGLES, 0, p.count);
      }}
    }}
    requestAnimationFrame(frame);
  }}
  requestAnimationFrame(frame);
}}
</script>
</body>
</html>
"""
    out_path = Path(out_html).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")
    return {
        "verdict": "OK",
        "out_html": str(out_path),
        "object_count": len(packed_objects),
        "step_count": len(steps),
        "has_explicit_assembly": has_explicit_assembly,
        "bytes": out_path.stat().st_size,
    }


_STUDIO_ANIMATOR_WORKER = r'''
import json, math, pathlib, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

cfg = json.loads(sys.argv[1])
src_path = pathlib.Path(cfg["image"])
out_gif = pathlib.Path(cfg["output"])
mode = cfg["mode"]
fps = int(cfg["fps"])
width = int(cfg["width"])
spec = cfg.get("spec") or {}

def ease_out(t):
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3

def ease_io(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)

def load_font(sz):
    for fp in (
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if pathlib.Path(fp).exists():
            try:
                return ImageFont.truetype(fp, sz)
            except Exception:
                pass
    return ImageFont.load_default()

def fit_bg(arr, sample):
    h, w, _ = arr.shape
    yy, xx = np.mgrid[0:h, 0:w]
    xn = (xx / w) - 0.5
    yn = (yy / h) - 0.5
    feats = np.stack([np.ones_like(xn), xn, yn, xn*xn, xn*yn, yn*yn], axis=-1)
    A = feats[sample]
    bg = np.zeros_like(arr)
    for c in range(3):
        coef, *_ = np.linalg.lstsq(A, arr[sample, c], rcond=None)
        bg[:, :, c] = np.clip(np.tensordot(feats, coef, axes=([2], [0])), 0, 255)
    return bg

def extract_rgba(arr, mask, feather=1.0):
    alpha = ndimage.gaussian_filter(mask.astype(np.float32), sigma=feather)
    alpha = np.clip((alpha - 0.12) / 0.78, 0.0, 1.0)
    return Image.fromarray(np.dstack([arr.astype(np.uint8), (alpha * 255).astype(np.uint8)]), mode="RGBA")

def draw_arrow(draw, x0, y0, x1, y1, col, glow, w_px=6, forbidden=False):
    dx, dy = x1 - x0, y1 - y0
    dist = math.hypot(dx, dy)
    if dist < 6:
        return
    ux, uy = dx / dist, dy / dist
    px, py = -uy, ux
    hl, hw = 16.0, 10.0
    sx, sy = x1 - ux * (hl * 0.7), y1 - uy * (hl * 0.7)
    for extra, al in ((8, 55), (4, 110)):
        draw.line([(x0, y0), (sx, sy)], fill=glow + (al,), width=w_px + extra)
    draw.line([(x0, y0), (sx, sy)], fill=col + (255,), width=w_px)
    draw.polygon([(x1, y1), (x1 - ux*hl + px*hw, y1 - uy*hl + py*hw), (x1 - ux*hl - px*hw, y1 - uy*hl - py*hw)], fill=col + (255,))
    if forbidden:
        mx, my = 0.5*(x0 + x1), 0.5*(y0 + y1)
        r = 14
        draw.ellipse([mx-r-3, my-r-3, mx+r+3, my+r+3], fill=(255, 220, 220, 180))
        draw.ellipse([mx-r, my-r, mx+r, my+r], fill=(220, 38, 38, 255))
        d = 6
        draw.line([(mx-d, my-d), (mx+d, my+d)], fill=(255, 255, 255, 255), width=4)
        draw.line([(mx-d, my+d), (mx+d, my-d)], fill=(255, 255, 255, 255), width=4)

def draw_hud(img, text, accent, progress):
    dr = ImageDraw.Draw(img, "RGBA")
    W, H = img.size
    font = load_font(17)
    bb = dr.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    x0, y0 = 14, 12
    x1, y1 = x0 + tw + 40, y0 + th + 16
    dr.rounded_rectangle([x0, y0, x1, y1], radius=16, fill=(8, 13, 24, 210), outline=accent + (180,), width=2)
    cy = 0.5 * (y0 + y1)
    dr.ellipse([x0 + 10, cy - 5, x0 + 20, cy + 5], fill=accent + (255,))
    dr.text((x0 + 26, y0 + 6), text, font=font, fill=(248, 250, 252, 255))
    dr.rectangle([0, H - 5, W, H], fill=(15, 23, 42, 200))
    dr.rectangle([0, H - 5, int(W * max(0.0, min(1.0, progress))), H], fill=accent + (255,))

im = Image.open(src_path).convert("RGB")
w, h = im.size
arr = np.asarray(im, dtype=np.float32)
yy, xx = np.mgrid[0:h, 0:w]

out_h = max(160, int(round(width * h / float(w))))
if out_h % 2 == 1:
    out_h += 1

with tempfile.TemporaryDirectory() as td:
    tdir = pathlib.Path(td)
    if mode == "disconnect-supports":
        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        left_x = int(w * float(spec.get("left_max_x_frac", 0.40)))
        right_x = int(w * float(spec.get("right_min_x_frac", 0.56)))
        amber = (r - b > 26) & (g - b > 12) & (r - g < 92) & ((xx < left_x) | (xx > right_x))
        amber = ndimage.binary_fill_holes(ndimage.binary_closing(amber, iterations=3))
        lbl, n = ndimage.label(amber)
        l_mask = np.zeros((h, w), dtype=bool)
        r_mask = np.zeros((h, w), dtype=bool)
        for k in range(1, n + 1):
            m = lbl == k
            if m.sum() < max(400, int(w * h * 0.001)):
                continue
            if np.nonzero(m)[1].mean() < w * 0.5:
                l_mask |= m
            else:
                r_mask |= m
        base_arr = arr.copy()
        for m, c0, c1 in [(l_mask, int(w*0.08), int(w*0.22)), (r_mask, int(w*0.78), int(w*0.92))]:
            if np.any(m):
                row_bg = np.median(arr[:, c0:c1, :], axis=1)
                al = ndimage.gaussian_filter(ndimage.binary_dilation(m, iterations=4).astype(np.float32), sigma=2.2)
                for c in range(3):
                    base_arr[:, :, c] = base_arr[:, :, c] * (1.0 - al) + row_bg[:, None, c] * al
        base_img = Image.fromarray(np.clip(base_arr, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
        def crop_spr(m):
            if not np.any(m):
                return None, (0, 0)
            ys, xs = np.nonzero(m)
            x0, y0 = max(0, int(xs.min()) - 8), max(0, int(ys.min()) - 8)
            x1, y1 = min(w, int(xs.max()) + 8), min(h, int(ys.max()) + 8)
            return extract_rgba(arr, m).crop((x0, y0, x1, y1)), (x0, y0)
        cl, pl = crop_spr(l_mask)
        cr, pr = crop_spr(r_mask)
        total = max(24, int(fps * 3.5))
        for fi in range(total):
            t = fi / float(total)
            if t < 0.14:
                u, lbl_txt, acc = 0.0, "STANDING SUPPORTS  HOLD BODY STEADY", (245, 158, 11)
            elif t < 0.64:
                u, lbl_txt, acc = ease_out((t - 0.14) / 0.50), "DISCONNECT  FOLD & PEEL OUTWARD", (34, 197, 94)
            elif t < 0.84:
                u, lbl_txt, acc = 1.0, "CLEAN BREAK  ZERO DAMAGE TO THIN PARTS", (34, 197, 94)
            else:
                u, lbl_txt, acc = 1.0 - ease_io((t - 0.84) / 0.16), "STANDING SUPPORTS  HOLD BODY STEADY", (245, 158, 11)
            can = base_img.copy()
            for spr, pos, sign in [(cl, pl, -1.0), (cr, pr, 1.0)]:
                if spr is None:
                    continue
                rot = spr.rotate(-sign * 22.0 * u, resample=Image.Resampling.BICUBIC, expand=True)
                px_ = int(pos[0] + sign * (w * 0.12) * u - (rot.width - spr.width) * 0.5)
                py_ = int(pos[1] - (h * 0.04) * u - (rot.height - spr.height) * 0.5)
                if u > 0.78:
                    fd = max(0.0, 1.0 - (u - 0.78) / 0.22)
                    rot.putalpha(rot.split()[3].point(lambda v: int(v * fd)))
                can.alpha_composite(rot, (px_, py_))
            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov, "RGBA")
            if u < 0.85:
                sh = w * 0.03 * u
                draw_arrow(dr, w*0.28 - sh, h*0.52, w*0.16 - sh, h*0.54, (52, 211, 153), (16, 185, 129), w_px=max(4, w//180))
                draw_arrow(dr, w*0.72 + sh, h*0.52, w*0.84 + sh, h*0.54, (52, 211, 153), (16, 185, 129), w_px=max(4, w//180))
            draw_arrow(dr, w*0.58, h*0.19, w*0.70, h*0.14, (239, 68, 68), (220, 38, 38), w_px=max(4, w//190), forbidden=True)
            can.alpha_composite(ov)
            fr = can.convert("RGB").resize((width, out_h), Image.Resampling.LANCZOS)
            draw_hud(fr, lbl_txt, acc, t)
            fr.save(tdir / f"frame_{fi:04d}.png")
    else:
        bg_sample = (xx < int(w * 0.18)) | (xx > int(w * 0.82)) | (yy < int(h * 0.06))
        bg_fit = fit_bg(arr, bg_sample)
        diff = np.linalg.norm(arr - bg_fit, axis=2)
        chroma = arr.max(axis=2) - arr.min(axis=2)
        fg = (diff > 24.0) | ((diff > 14.0) & (chroma > 16.0))
        fg = ndimage.binary_closing(ndimage.binary_opening(fg, iterations=1), iterations=2)
        lbl, n = ndimage.label(fg)
        comps = []
        min_area = max(400, int(w * h * 0.002))
        for k in range(1, n + 1):
            m = lbl == k
            area = int(m.sum())
            if area < min_area:
                continue
            ys, xs = np.nonzero(m)
            comps.append({"mask": m, "cy": float(ys.mean()), "cx": float(xs.mean()), "y_max": int(ys.max()), "area": area})
        comps.sort(key=lambda c: c["cy"], reverse=True)
        base_comp = comps[0] if comps else None
        floating = comps[1:] if len(comps) > 1 else []
        base_arr = arr.copy()
        if floating:
            clr = np.zeros((h, w), dtype=bool)
            for fc in floating:
                clr |= fc["mask"]
            al = ndimage.gaussian_filter(ndimage.binary_dilation(clr, iterations=4).astype(np.float32), sigma=2.5)
            for c in range(3):
                base_arr[:, :, c] = base_arr[:, :, c] * (1.0 - al) + bg_fit[:, :, c] * al
        base_img = Image.fromarray(np.clip(base_arr, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
        sprites = []
        target_y = base_comp["cy"] - h * 0.05 if base_comp else h * 0.65
        target_x = base_comp["cx"] if base_comp else w * 0.5
        for fc in floating:
            sprites.append({
                "img": extract_rgba(arr, fc["mask"]),
                "dx": (target_x - fc["cx"]) * 0.25,
                "dy": max(0.0, target_y - fc["cy"]),
                "cx": fc["cx"],
                "cy": fc["cy"],
            })
        total = max(24, int(fps * 4.0))
        n_sp = max(1, len(sprites))
        for fi in range(total):
            t = fi / float(total)
            can = base_img.copy()
            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            dr = ImageDraw.Draw(ov, "RGBA")
            if t < 0.10:
                lbl_txt, acc = "EXPLODED VIEW  PARTS IN ORDER", (56, 189, 248)
                us = [0.0] * len(sprites)
            elif t < 0.86:
                prog = (t - 0.10) / 0.76
                us = []
                active_idx = min(n_sp - 1, int(prog * n_sp))
                for idx in range(len(sprites)):
                    s0 = idx / float(n_sp)
                    s1 = (idx + 1) / float(n_sp)
                    us.append(ease_out((prog - s0) / max(1e-4, s1 - s0)))
                lbl_txt = f"STEP {active_idx + 1} / {n_sp}  SEAT PART STRAIGHT DOWN"
                acc = (34, 197, 94)
                if sprites and us[active_idx] < 0.92:
                    sp = sprites[active_idx]
                    ay = sp["cy"] + sp["dy"] * us[active_idx] * 0.5
                    draw_arrow(dr, sp["cx"] + w*0.10, ay - h*0.06, sp["cx"] + w*0.10, ay + h*0.07, (52, 211, 153), (16, 185, 129), w_px=max(4, w//180))
            else:
                ur = 1.0 - ease_io((t - 0.86) / 0.14)
                us = [ur] * len(sprites)
                lbl_txt, acc = "ASSEMBLED  READY TO USE", (56, 189, 248)
            for sp, u in zip(sprites, us):
                can.alpha_composite(sp["img"], (int(round(sp["dx"] * u)), int(round(sp["dy"] * u))))
            can.alpha_composite(ov)
            fr = can.convert("RGB").resize((width, out_h), Image.Resampling.LANCZOS)
            draw_hud(fr, lbl_txt, acc, t)
            fr.save(tdir / f"frame_{fi:04d}.png")

    palette = tdir / "palette.png"
    pat = str(tdir / "frame_%04d.png")
    vf_pal = f"fps={fps},scale={width}:-1:flags=lanczos,palettegen=max_colors=256:stats_mode=diff"
    vf_use = f"fps={fps},scale={width}:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=sierra2_4a:diff_mode=rectangle"
    ffmpeg_cmd = cfg["ffmpeg"]
    subprocess.run([ffmpeg_cmd, "-y", "-loglevel", "error", "-framerate", str(fps), "-i", pat, "-vf", vf_pal, str(palette)], check=True)
    subprocess.run([ffmpeg_cmd, "-y", "-loglevel", "error", "-framerate", str(fps), "-i", pat, "-i", str(palette), "-lavfi", vf_use, "-loop", "0", str(out_gif)], check=True)
print(json.dumps({"verdict": "OK", "output": str(out_gif), "bytes": out_gif.stat().st_size, "fps": fps, "width": width}))
'''


def animate_studio(
    image_path: Path,
    output_gif: Path,
    mode: str = "exploded-assembly",
    fps: int = 24,
    width: int = 680,
    spec_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Turn a dark-backdrop photorealistic studio render into a 24fps looping HD GIF."""
    img = Path(image_path).resolve()
    if not img.is_file():
        raise FileNotFoundError(f"Studio render image not found: {img}")
    out = Path(output_gif).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return {
            "verdict": "FALLBACK_WEBGL",
            "reason": "ffmpeg not found on PATH; use render-webgl for offline 60fps 3D HTML guides.",
        }

    spec: Dict[str, Any] = {}
    if spec_path is not None:
        sp = Path(spec_path).resolve()
        if not sp.is_file():
            raise FileNotFoundError(f"Motion spec not found: {sp}")
        spec = json.loads(sp.read_text(encoding="utf-8"))

    has_local_stack = all(importlib.util.find_spec(m) is not None for m in ("numpy", "PIL", "scipy"))
    uv_bin = shutil.which("uv")
    if has_local_stack:
        cmd_prefix = [sys.executable]
    elif uv_bin:
        cmd_prefix = [uv_bin, "run", "--with", "numpy", "--with", "pillow", "--with", "scipy", "python3"]
    else:
        return {
            "verdict": "FALLBACK_WEBGL",
            "reason": "Optional imaging stack (numpy, Pillow, scipy) or uv not found; use render-webgl offline.",
        }

    cfg = json.dumps({
        "image": str(img),
        "output": str(out),
        "mode": mode,
        "fps": max(8, min(30, int(fps))),
        "width": max(320, min(960, int(width))),
        "spec": spec,
        "ffmpeg": ffmpeg_bin,
    })

    with tempfile.TemporaryDirectory() as td:
        worker_py = Path(td) / "studio_worker.py"
        worker_py.write_text(_STUDIO_ANIMATOR_WORKER, encoding="utf-8")
        proc = subprocess.run(
            cmd_prefix + [str(worker_py), cfg],
            capture_output=True,
            text=True,
            check=False,
        )
    if proc.returncode != 0:
        raise RuntimeError(f"animate-studio worker failed ({proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Post-print animated assembly and disconnect guide generator (pure Python stdlib)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_ins = sub.add_parser("inspect-steps", help="Inspect a .3mf for assembly, support, brim, or pause-z steps.")
    p_ins.add_argument("--input", required=True, help="Path to .3mf, .stl, or .npz model.")
    p_ins.add_argument("--manifest", default=None, help="Optional plate_manifest.json path.")

    p_html = sub.add_parser("render-html", help="Wrap looping GIF(s) and DO/AVOID callouts in T3-native HTML.")
    p_html.add_argument("--spec", required=True, help="JSON guide bundle with title and tabs[].")
    p_html.add_argument("--out-html", required=True, help="Destination .html path.")
    p_html.add_argument("--embed-base64", action="store_true", help="Inline GIFs as base64 data URIs for standalone sharing.")

    p_gl = sub.add_parser("render-webgl", help="Generate offline zero-dep 60fps WebGL2 3D HTML guide from a .3mf.")
    p_gl.add_argument("--input", required=True, help="Path to .3mf, .stl, or .npz model.")
    p_gl.add_argument("--out-html", required=True, help="Destination .html path.")
    p_gl.add_argument("--title", default=None, help="Optional guide title.")
    p_gl.add_argument("--manifest", default=None, help="Optional plate_manifest.json path.")
    p_gl.add_argument("--max-faces", type=int, default=None, help="Optional surface-preserving vertex-clustering face budget.")

    p_anim = sub.add_parser("animate-studio", help="Animate a dark-backdrop studio render into a 24fps looping HD GIF.")
    p_anim.add_argument("--image", required=True, help="Path to studio render .jpg or .png.")
    p_anim.add_argument("--output", required=True, help="Destination .gif path.")
    p_anim.add_argument(
        "--mode",
        choices=["exploded-assembly", "disconnect-supports"],
        default="exploded-assembly",
        help="Animation preset mode.",
    )
    p_anim.add_argument("--fps", type=int, default=24, help="Frames per second (default 24).")
    p_anim.add_argument("--width", type=int, default=680, help="Output GIF width in pixels (default 680).")
    p_anim.add_argument("--spec", default=None, help="Optional motion tuning JSON.")

    args = parser.parse_args(argv)
    try:
        if args.command == "inspect-steps":
            res = inspect_steps(Path(args.input), manifest_path=Path(args.manifest) if args.manifest else None)
            print(json.dumps(res, indent=2))
            return 0
        if args.command == "render-html":
            spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
            res = render_html_guide(spec, Path(args.out_html), embed_base64=bool(args.embed_base64))
            print(json.dumps(res, indent=2))
            return 0
        if args.command == "render-webgl":
            res = render_webgl_guide(
                Path(args.input),
                Path(args.out_html),
                title=args.title,
                manifest_path=Path(args.manifest) if args.manifest else None,
                max_total_faces=args.max_faces,
            )
            print(json.dumps(res, indent=2))
            return 0
        if args.command == "animate-studio":
            res = animate_studio(
                Path(args.image),
                Path(args.output),
                mode=args.mode,
                fps=args.fps,
                width=args.width,
                spec_path=Path(args.spec) if args.spec else None,
            )
            print(json.dumps(res, indent=2))
            return 0 if res.get("verdict") == "OK" else 1
    except Exception as exc:
        print(json.dumps({"verdict": "ERROR", "error": str(exc)}, indent=2))
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
