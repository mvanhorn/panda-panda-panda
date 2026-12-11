#!/usr/bin/env python3
"""Pure-stdlib CAD geometry lint, 4-angle colored turnaround PNG previewer, and SHA-256 receipt emitter."""

from __future__ import annotations

import argparse
import ast
import datetime
import hashlib
import json
import math
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple


DEFAULT_MIN_CHARACTER_HEIGHT_MM = 70.0
DEFAULT_Z_CONTACT_TOLERANCE_MM = 0.25
PAINT_CODE_TO_SLOT = {"4": 1, "8": 2, "0C": 3, "1C": 4}
DEFAULT_SLOT_RGB = {
    1: (230, 230, 230),
    2: (220, 60, 60),
    3: (45, 95, 220),
    4: (245, 200, 45),
}
PROD_NS = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}"
NPY_DTYPE_MAP = {
    "f4": "f",
    "f8": "d",
    "i1": "b",
    "u1": "B",
    "i2": "h",
    "u2": "H",
    "i4": "i",
    "u4": "I",
    "i8": "q",
    "u8": "Q",
}

# Compact 5x7 bitmap glyphs for panel labels (pure stdlib, no Pillow required).
_FONT_5X7: Dict[str, Tuple[int, ...]] = {
    "A": (0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "B": (0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E),
    "C": (0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E),
    "D": (0x1E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x1E),
    "E": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F),
    "F": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10),
    "G": (0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F),
    "H": (0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "I": (0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "J": (0x07, 0x02, 0x02, 0x02, 0x12, 0x12, 0x0C),
    "K": (0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11),
    "L": (0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F),
    "M": (0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11),
    "N": (0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11),
    "O": (0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "P": (0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10),
    "Q": (0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D),
    "R": (0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11),
    "S": (0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E),
    "T": (0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    "U": (0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "V": (0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04),
    "W": (0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11),
    "X": (0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11),
    "Y": (0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04),
    "Z": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F),
    "0": (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E),
    "1": (0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "2": (0x0E, 0x11, 0x01, 0x06, 0x08, 0x10, 0x1F),
    "3": (0x1E, 0x01, 0x01, 0x0E, 0x01, 0x01, 0x1E),
    "4": (0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02),
    "5": (0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E),
    "6": (0x0E, 0x10, 0x1E, 0x11, 0x11, 0x11, 0x0E),
    "7": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08),
    "8": (0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E),
    "9": (0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C),
    "/": (0x01, 0x02, 0x02, 0x04, 0x08, 0x08, 0x10),
    ":": (0x00, 0x04, 0x04, 0x00, 0x04, 0x04, 0x00),
    ".": (0x00, 0x00, 0x00, 0x00, 0x00, 0x0C, 0x0C),
    "-": (0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00),
    "_": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x1F),
    " ": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _hex_to_rgb(hex_str: str, fallback: Tuple[int, int, int]) -> Tuple[int, int, int]:
    cleaned = str(hex_str or "").strip().lstrip("#")
    if len(cleaned) >= 6:
        cleaned = cleaned[:6]
        try:
            return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
        except ValueError:
            return fallback
    return fallback


def _parse_transform(text: Optional[str]) -> Tuple[float, ...]:
    if not text:
        return (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
    vals = [float(x) for x in text.strip().split()]
    if len(vals) != 12:
        return (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
    return tuple(vals)


def _apply_transform(
    verts: Sequence[Tuple[float, float, float]],
    matrix: Tuple[float, ...],
) -> List[Tuple[float, float, float]]:
    m0, m1, m2, m3, m4, m5, m6, m7, m8, m9, m10, m11 = matrix
    return [
        (
            x * m0 + y * m3 + z * m6 + m9,
            x * m1 + y * m4 + z * m7 + m10,
            x * m2 + y * m5 + z * m8 + m11,
        )
        for x, y, z in verts
    ]


def _compose_transforms(inner: Tuple[float, ...], outer: Tuple[float, ...]) -> Tuple[float, ...]:
    """Compose 3MF row-vector affine transforms: first apply inner, then outer."""
    a = [
        [inner[0], inner[1], inner[2], 0.0],
        [inner[3], inner[4], inner[5], 0.0],
        [inner[6], inner[7], inner[8], 0.0],
        [inner[9], inner[10], inner[11], 1.0],
    ]
    b = [
        [outer[0], outer[1], outer[2], 0.0],
        [outer[3], outer[4], outer[5], 0.0],
        [outer[6], outer[7], outer[8], 0.0],
        [outer[9], outer[10], outer[11], 1.0],
    ]
    res = [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
    return (
        res[0][0], res[0][1], res[0][2],
        res[1][0], res[1][1], res[1][2],
        res[2][0], res[2][1], res[2][2],
        res[3][0], res[3][1], res[3][2],
    )


def _parse_stl(path: Path) -> Tuple[List[Tuple[float, float, float]], List[Tuple[int, int, int]]]:
    raw = path.read_bytes()
    vert_index: Dict[Tuple[float, float, float], int] = {}
    verts: List[Tuple[float, float, float]] = []
    faces: List[Tuple[int, int, int]] = []

    def add_v(x: float, y: float, z: float) -> int:
        key = (round(x, 6), round(y, 6), round(z, 6))
        idx = vert_index.get(key)
        if idx is None:
            idx = len(verts)
            vert_index[key] = idx
            verts.append(key)
        return idx

    is_binary = False
    if len(raw) >= 84:
        tri_count = struct.unpack("<I", raw[80:84])[0]
        if 84 + tri_count * 50 == len(raw):
            is_binary = True

    if is_binary:
        tri_count = struct.unpack("<I", raw[80:84])[0]
        offset = 84
        for _ in range(tri_count):
            vals = struct.unpack_from("<12fH", raw, offset)
            offset += 50
            faces.append(
                (
                    add_v(vals[3], vals[4], vals[5]),
                    add_v(vals[6], vals[7], vals[8]),
                    add_v(vals[9], vals[10], vals[11]),
                )
            )
    else:
        text = raw.decode("utf-8", errors="replace")
        tri: List[int] = []
        for line in text.splitlines():
            parts = line.strip().split()
            if len(parts) == 4 and parts[0].lower() == "vertex":
                tri.append(add_v(float(parts[1]), float(parts[2]), float(parts[3])))
                if len(tri) == 3:
                    faces.append((tri[0], tri[1], tri[2]))
                    tri = []
    return verts, faces


def _read_npy_bytes(raw: bytes) -> Tuple[Tuple[int, ...], List[Any]]:
    """Decode a 1D or 2D .npy binary buffer using Python stdlib only."""
    if len(raw) < 10 or raw[:6] != b"\x93NUMPY":
        raise ValueError("Invalid NPY header magic")
    major = raw[6]
    if major == 1:
        header_len = struct.unpack("<H", raw[8:10])[0]
        data_offset = 10 + header_len
        header_bytes = raw[10:data_offset]
    elif major in (2, 3):
        header_len = struct.unpack("<I", raw[8:12])[0]
        data_offset = 12 + header_len
        header_bytes = raw[12:data_offset]
    else:
        raise ValueError(f"Unsupported NPY format version {major}")
    meta = ast.literal_eval(header_bytes.decode("latin1").strip())
    descr = str(meta["descr"])
    fortran_order = bool(meta.get("fortran_order", False))
    shape = tuple(int(d) for d in meta["shape"])

    endian = "<"
    if descr[0] in ("<", ">", "="):
        endian = descr[0]
        type_key = descr[1:]
    elif descr[0] == "|":
        type_key = descr[1:]
    else:
        type_key = descr
    if type_key not in NPY_DTYPE_MAP:
        raise ValueError(f"Unsupported NPY dtype {descr!r}")
    fmt_char = NPY_DTYPE_MAP[type_key]
    total = 1
    for dim in shape:
        total *= dim
    flat = list(struct.unpack_from(f"{endian}{total}{fmt_char}", raw, data_offset))
    if len(shape) == 1:
        return shape, flat
    if len(shape) == 2:
        rows, cols = shape
        if fortran_order:
            return shape, [tuple(flat[r + c * rows] for c in range(cols)) for r in range(rows)]
        return shape, [tuple(flat[r * cols : (r + 1) * cols]) for r in range(rows)]
    raise ValueError(f"Expected 1D or 2D NPY array, got shape {shape}")


def _parse_npz(path: Path) -> Tuple[List[Tuple[float, float, float]], List[Tuple[int, int, int]], Optional[List[int]]]:
    """Load vertices, faces, and optional 0-based tri_colors from .npz using Python stdlib only."""
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if "vertices.npy" not in names or "faces.npy" not in names:
            raise ValueError(f"{path.name} must contain vertices.npy and faces.npy")
        _, v_rows = _read_npy_bytes(zf.read("vertices.npy"))
        _, f_rows = _read_npy_bytes(zf.read("faces.npy"))
        verts = [(float(v[0]), float(v[1]), float(v[2])) for v in v_rows]
        faces = [(int(f[0]), int(f[1]), int(f[2])) for f in f_rows]
        tri_colors: Optional[List[int]] = None
        if "tri_colors.npy" in names:
            _, c_vals = _read_npy_bytes(zf.read("tri_colors.npy"))
            tri_colors = [int(c) for c in c_vals]
    return verts, faces, tri_colors


def _check_part_manifold(
    verts: Sequence[Tuple[float, float, float]],
    faces: Sequence[Tuple[int, int, int]],
) -> Dict[str, Any]:
    """Check watertightness / 2-manifold edge invariant using quantized vertex positions."""
    if len(faces) < 4:
        return {"is_watertight": False, "open_edges": len(faces) * 3, "non_manifold_edges": 0}

    pos_map: Dict[Tuple[float, float, float], int] = {}
    v_remap: List[int] = []
    for x, y, z in verts:
        key = (round(x, 4), round(y, 4), round(z, 4))
        idx = pos_map.get(key)
        if idx is None:
            idx = len(pos_map)
            pos_map[key] = idx
        v_remap.append(idx)

    edge_counts: Counter = Counter()
    for a, b, c in faces:
        if a >= len(v_remap) or b >= len(v_remap) or c >= len(v_remap):
            continue
        ia, ib, ic = v_remap[a], v_remap[b], v_remap[c]
        if ia == ib or ib == ic or ic == ia:
            continue
        for u, v in ((ia, ib), (ib, ic), (ic, ia)):
            edge = (u, v) if u < v else (v, u)
            edge_counts[edge] += 1

    open_edges = sum(1 for cnt in edge_counts.values() if cnt == 1)
    non_manifold_edges = sum(1 for cnt in edge_counts.values() if cnt > 2)
    return {
        "is_watertight": open_edges == 0 and non_manifold_edges == 0 and len(edge_counts) >= 6,
        "open_edges": open_edges,
        "non_manifold_edges": non_manifold_edges,
    }


def _parse_model_objects(
    model_xml: bytes,
) -> Tuple[
    Dict[str, ET.Element],
    Dict[str, Tuple[List[Tuple[float, float, float]], List[Tuple[int, int, int]], Optional[List[int]], bool]],
]:
    root = ET.fromstring(model_xml)
    obj_els: Dict[str, ET.Element] = {}
    meshes: Dict[str, Tuple[List[Tuple[float, float, float]], List[Tuple[int, int, int]], Optional[List[int]], bool]] = {}
    for obj in root.iter():
        if not obj.tag.endswith("}object") and obj.tag != "object":
            continue
        oid = obj.attrib.get("id", "")
        obj_els[oid] = obj
        mesh_el = None
        for child in obj:
            if child.tag.endswith("}mesh") or child.tag == "mesh":
                mesh_el = child
                break
        if mesh_el is None:
            continue

        verts: List[Tuple[float, float, float]] = []
        faces: List[Tuple[int, int, int]] = []
        tri_slots: List[int] = []
        has_paint = False
        for section in mesh_el:
            if section.tag.endswith("}vertices") or section.tag == "vertices":
                for v in section:
                    verts.append(
                        (
                            float(v.attrib.get("x", "0")),
                            float(v.attrib.get("y", "0")),
                            float(v.attrib.get("z", "0")),
                        )
                    )
            elif section.tag.endswith("}triangles") or section.tag == "triangles":
                for t in section:
                    faces.append((int(t.attrib["v1"]), int(t.attrib["v2"]), int(t.attrib["v3"])))
                    paint = t.attrib.get("paint_color")
                    if paint:
                        has_paint = True
                        tri_slots.append(PAINT_CODE_TO_SLOT.get(paint, 1))
                    else:
                        tri_slots.append(0)
        meshes[oid] = (verts, faces, tri_slots if has_paint else None, has_paint)
    return obj_els, meshes


def _load_3mf_scene(path: Path) -> Dict[str, Any]:
    """Load objects recursively across nested 3MF components, flagging any unresolved references."""
    palette: Dict[int, Tuple[int, int, int]] = dict(DEFAULT_SLOT_RGB)
    object_extruders: Dict[str, int] = {}
    part_extruders: Dict[Tuple[str, str], int] = {}
    object_names: Dict[str, str] = {}

    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if "Metadata/project_settings.config" in names:
            try:
                proj = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
                colors = proj.get("filament_colour") or []
                for idx, hex_color in enumerate(colors, start=1):
                    palette[idx] = _hex_to_rgb(hex_color, DEFAULT_SLOT_RGB.get(idx, (180, 180, 180)))
            except Exception:
                pass

        if "Metadata/model_settings.config" in names:
            try:
                ms_root = ET.fromstring(zf.read("Metadata/model_settings.config"))
                for obj_el in ms_root.findall("object"):
                    oid = obj_el.attrib.get("id", "")
                    for meta in obj_el.findall("metadata"):
                        key = meta.attrib.get("key")
                        val = meta.attrib.get("value", "")
                        if key == "name" and val:
                            object_names[oid] = val
                        elif key == "extruder" and val.isdigit():
                            object_extruders[oid] = int(val)
                    for part_el in obj_el.findall("part"):
                        pid = part_el.attrib.get("id", "")
                        for meta in part_el.findall("metadata"):
                            if meta.attrib.get("key") == "extruder":
                                val = meta.attrib.get("value", "")
                                if val.isdigit():
                                    part_extruders[(oid, pid)] = int(val)
            except Exception:
                pass

        if "3D/3dmodel.model" not in names:
            raise ValueError(f"{path.name} is missing 3D/3dmodel.model")

        model_cache: Dict[
            str,
            Tuple[
                Dict[str, ET.Element],
                Dict[str, Tuple[List[Tuple[float, float, float]], List[Tuple[int, int, int]], Optional[List[int]], bool]],
            ],
        ] = {}

        def get_model(rel_path: str) -> Optional[
            Tuple[
                Dict[str, ET.Element],
                Dict[str, Tuple[List[Tuple[float, float, float]], List[Tuple[int, int, int]], Optional[List[int]], bool]],
            ]
        ]:
            norm = rel_path.lstrip("/")
            if norm not in model_cache:
                if norm not in names:
                    return None
                model_cache[norm] = _parse_model_objects(zf.read(norm))
            return model_cache[norm]

        main_root = ET.fromstring(zf.read("3D/3dmodel.model"))
        main_objs, _ = get_model("3D/3dmodel.model") or ({}, {})

        build_items: List[Tuple[str, Tuple[float, ...]]] = []
        for el in main_root.iter():
            if el.tag.endswith("}item") or el.tag == "item":
                build_items.append((el.attrib.get("objectid", ""), _parse_transform(el.attrib.get("transform"))))
        if not build_items:
            for oid in main_objs:
                build_items.append((oid, _parse_transform(None)))

        scene_objects: List[Dict[str, Any]] = []
        unresolved_refs: List[str] = []
        any_paint = False
        extruders_used = set()

        def resolve_parts(
            root_oid: str,
            model_path: str,
            oid: str,
            accum_tf: Tuple[float, ...],
            default_ext: int,
            visited: FrozenSet[Tuple[str, str]],
        ) -> List[Dict[str, Any]]:
            nonlocal any_paint
            norm_path = model_path.lstrip("/")
            key = (norm_path, oid)
            if key in visited:
                unresolved_refs.append(f"Cyclic 3MF component reference at {norm_path}#{oid}")
                return []
            loaded = get_model(norm_path)
            if loaded is None:
                unresolved_refs.append(f"Missing 3MF model file {norm_path} referenced by object {root_oid}")
                return []
            obj_els, meshes = loaded
            obj_el = obj_els.get(oid)
            if obj_el is None:
                unresolved_refs.append(f"Unresolved 3MF component {norm_path}#{oid} referenced by object {root_oid}")
                return []

            collected: List[Dict[str, Any]] = []
            next_visited = visited | {key}
            ext_here = part_extruders.get((root_oid, oid), default_ext)

            if oid in meshes:
                raw_verts, faces, tri_slots, has_paint = meshes[oid]
                t_verts = _apply_transform(raw_verts, accum_tf)
                if has_paint and tri_slots:
                    any_paint = True
                    resolved_slots = [s if s > 0 else ext_here for s in tri_slots]
                    extruders_used.update(resolved_slots)
                else:
                    resolved_slots = [ext_here] * len(faces)
                    extruders_used.add(ext_here)
                collected.append(
                    {
                        "part_id": oid,
                        "verts": t_verts,
                        "faces": faces,
                        "tri_slots": resolved_slots,
                        "has_paint": has_paint,
                    }
                )

            for child in obj_el:
                if child.tag.endswith("}components") or child.tag == "components":
                    for comp in child:
                        sub_path = comp.attrib.get(f"{PROD_NS}path") or comp.attrib.get("path") or norm_path
                        sub_id = comp.attrib.get("objectid", "")
                        comp_tf = _parse_transform(comp.attrib.get("transform"))
                        combined_tf = _compose_transforms(comp_tf, accum_tf)
                        collected.extend(
                            resolve_parts(root_oid, sub_path, sub_id, combined_tf, ext_here, next_visited)
                        )
            return collected

        for oid, item_tf in build_items:
            obj_default_ext = object_extruders.get(oid, 1)
            parts = resolve_parts(oid, "3D/3dmodel.model", oid, item_tf, obj_default_ext, frozenset())
            if parts:
                scene_objects.append(
                    {
                        "id": oid,
                        "name": object_names.get(oid, f"object_{oid}"),
                        "parts": parts,
                    }
                )
            else:
                unresolved_refs.append(f"Build item objectid={oid} resolved to no inspectable mesh parts")

    return {
        "objects": scene_objects,
        "palette": palette,
        "has_paint_color": any_paint,
        "extruders_used": sorted(extruders_used),
        "unresolved_refs": unresolved_refs,
    }


def _load_scene(path: Path) -> Dict[str, Any]:
    suffix = path.suffix.lower()
    if suffix == ".3mf":
        return _load_3mf_scene(path)
    if suffix == ".stl":
        verts, faces = _parse_stl(path)
        return {
            "objects": [
                {
                    "id": "1",
                    "name": path.stem,
                    "parts": [
                        {
                            "part_id": "1",
                            "verts": verts,
                            "faces": faces,
                            "tri_slots": [1] * len(faces),
                            "has_paint": False,
                        }
                    ],
                }
            ],
            "palette": dict(DEFAULT_SLOT_RGB),
            "has_paint_color": False,
            "extruders_used": [1],
            "unresolved_refs": [],
        }
    if suffix == ".npz":
        verts, faces, tri_colors = _parse_npz(path)
        if tri_colors is not None:
            if len(tri_colors) != len(faces):
                raise ValueError(f"tri_colors length ({len(tri_colors)}) does not match faces length ({len(faces)})")
            # Match bambu_3mf_pack._mesh_to_xml_object: 0-based tri_colors (0..3) map to AMS slots 1..4.
            slots: List[int] = []
            for c in tri_colors:
                slot = int(c) + 1
                if slot not in DEFAULT_SLOT_RGB:
                    raise ValueError(f"Invalid 0-based tri_colors index {c!r}; expected 0..3")
                slots.append(slot)
        else:
            slots = [1] * len(faces)
        return {
            "objects": [
                {
                    "id": "1",
                    "name": path.stem,
                    "parts": [
                        {
                            "part_id": "1",
                            "verts": verts,
                            "faces": faces,
                            "tri_slots": slots,
                            "has_paint": tri_colors is not None,
                        }
                    ],
                }
            ],
            "palette": dict(DEFAULT_SLOT_RGB),
            "has_paint_color": tri_colors is not None,
            "extruders_used": sorted(set(slots)),
            "unresolved_refs": [],
        }
    raise ValueError(f"Unsupported input format {path.name}; expected .3mf, .stl, or .npz")


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag)
    crc = zlib.crc32(data, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _write_rgb_png(out_path: Path, width: int, height: int, rgb: bytearray) -> None:
    """Encode an RGB bytearray to a valid PNG file using Python stdlib zlib + struct only."""
    row_stride = width * 3
    raw_rows = bytearray()
    for y in range(height):
        raw_rows.append(0)  # filter type 0 (None)
        start = y * row_stride
        raw_rows.extend(rgb[start : start + row_stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(png_bytes)


def _draw_text(buf: bytearray, width: int, height: int, x0: int, y0: int, text: str, rgb: Tuple[int, int, int]) -> None:
    r, g, b = rgb
    cursor_x = x0
    for ch in text.upper():
        glyph = _FONT_5X7.get(ch, _FONT_5X7[" "])
        for row_idx, bits in enumerate(glyph):
            py = y0 + row_idx
            if py < 0 or py >= height:
                continue
            for col_idx in range(5):
                if bits & (1 << (4 - col_idx)):
                    px = cursor_x + col_idx
                    if 0 <= px < width:
                        off = (py * width + px) * 3
                        buf[off] = r
                        buf[off + 1] = g
                        buf[off + 2] = b
        cursor_x += 6


def _fill_triangle(
    buf: bytearray,
    width: int,
    height: int,
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    rgb: Tuple[int, int, int],
) -> None:
    """Rasterize a filled 2D triangle into an RGB bytearray using scanline spans."""
    pts = sorted((p0, p1, p2), key=lambda p: p[1])
    (x0, y0), (x1, y1), (x2, y2) = pts
    if y2 - y0 < 0.25:
        return

    y_start = max(0, int(math.ceil(y0)))
    y_end = min(height - 1, int(math.floor(y2)))
    if y_start > y_end:
        return

    r, g, b = rgb
    dy_total = y2 - y0
    dy_top = y1 - y0
    dy_bot = y2 - y1

    for y in range(y_start, y_end + 1):
        t_long = (y - y0) / dy_total
        xa = x0 + (x2 - x0) * t_long
        if y < y1 and dy_top > 1e-6:
            xb = x0 + (x1 - x0) * ((y - y0) / dy_top)
        elif dy_bot > 1e-6:
            xb = x1 + (x2 - x1) * ((y - y1) / dy_bot)
        else:
            xb = x1

        if xa > xb:
            xa, xb = xb, xa
        xs = max(0, int(math.ceil(xa)))
        xe = min(width - 1, int(math.floor(xb)))
        if xs <= xe:
            span_len = xe - xs + 1
            off = (y * width + xs) * 3
            buf[off : off + span_len * 3] = bytes((r, g, b)) * span_len


def _render_turnaround_png(
    scene: Dict[str, Any],
    out_png: Path,
    title: str,
    panel_size: int = 240,
) -> Tuple[bool, Optional[str]]:
    """Render a 4-angle colored turnaround PNG (Front, 3/4 Left, 3/4 Right, Rear) preserving all triangles."""
    tris: List[Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float], Tuple[int, int, int]]] = []
    palette: Dict[int, Tuple[int, int, int]] = scene["palette"]

    for obj in scene["objects"]:
        for part in obj["parts"]:
            verts = part["verts"]
            faces = part["faces"]
            tri_slots = part["tri_slots"]
            for idx, (a, b, c) in enumerate(faces):
                if a >= len(verts) or b >= len(verts) or c >= len(verts):
                    continue
                slot = tri_slots[idx] if idx < len(tri_slots) else 1
                rgb = palette.get(slot, DEFAULT_SLOT_RGB.get(slot, (180, 180, 180)))
                tris.append((verts[a], verts[b], verts[c], rgb))

    if not tris:
        return False, "No triangles available to render."

    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf
    for v0, v1, v2, _ in tris:
        for x, y, z in (v0, v1, v2):
            if x < min_x: min_x = x
            if x > max_x: max_x = x
            if y < min_y: min_y = y
            if y > max_y: max_y = y
            if z < min_z: min_z = z
            if z > max_z: max_z = z

    cx0 = (min_x + max_x) * 0.5
    cy0 = (min_y + max_y) * 0.5
    cz0 = (min_z + max_z) * 0.5
    extent = max(max_x - min_x, max_y - min_y, max_z - min_z, 1e-6)

    centered: List[Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float], Tuple[int, int, int]]] = []
    for v0, v1, v2, rgb in tris:
        p0 = (v0[0] - cx0, v0[1] - cy0, v0[2] - cz0)
        p1 = (v1[0] - cx0, v1[1] - cy0, v1[2] - cz0)
        p2 = (v2[0] - cx0, v2[1] - cy0, v2[2] - cz0)
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        nlen = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        centered.append((p0, p1, p2, (nx / nlen, ny / nlen, nz / nlen), rgb))

    margin = 12
    header_h = 26
    canvas_w = panel_size * 2 + margin * 3
    canvas_h = panel_size * 2 + margin * 3 + header_h
    canvas = bytearray(bytes((24, 27, 32)) * (canvas_w * canvas_h))
    _draw_text(canvas, canvas_w, canvas_h, margin, 9, f"CAD PREVIEW: {title[:42]}", (235, 240, 248))

    lx, ly, lz = 0.35, -0.55, 0.76
    ll = math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx / ll, ly / ll, lz / ll

    views = [
        ("FRONT", 0.0, -14.0),
        ("3/4 LEFT", -38.0, -18.0),
        ("3/4 RIGHT", 38.0, -18.0),
        ("REAR", 180.0, -14.0),
    ]
    scale = (panel_size * 0.76) / extent
    pcx = panel_size * 0.5
    pcy = panel_size * 0.52

    for idx, (label, az_deg, el_deg) in enumerate(views):
        az = math.radians(az_deg)
        el = math.radians(el_deg)
        cz, sz = math.cos(az), math.sin(az)
        ce, se = math.cos(el), math.sin(el)

        def rot_pt(pt: Tuple[float, float, float]) -> Tuple[float, float, float]:
            x, y, z = pt
            rx = x * cz + y * sz
            ry = -x * sz + y * cz
            ry2 = ry * ce + z * se
            rz2 = -ry * se + z * ce
            return rx, ry2, rz2

        panel = bytearray(bytes((36, 40, 48)) * (panel_size * panel_size))
        projected: List[Tuple[float, Tuple[float, float], Tuple[float, float], Tuple[float, float], Tuple[int, int, int]]] = []
        for p0, p1, p2, nrm, rgb in centered:
            q0 = rot_pt(p0)
            q1 = rot_pt(p1)
            q2 = rot_pt(p2)
            rn = rot_pt(nrm)
            depth = (q0[1] + q1[1] + q2[1]) / 3.0
            dot = abs(rn[0] * lx + rn[1] * ly + rn[2] * lz)
            shade = min(1.0, max(0.28, 0.34 + 0.66 * dot))
            shaded = (int(rgb[0] * shade), int(rgb[1] * shade), int(rgb[2] * shade))
            projected.append(
                (
                    depth,
                    (pcx + q0[0] * scale, pcy - q0[2] * scale),
                    (pcx + q1[0] * scale, pcy - q1[2] * scale),
                    (pcx + q2[0] * scale, pcy - q2[2] * scale),
                    shaded,
                )
            )
        projected.sort(key=lambda item: -item[0])
        for _, s0, s1, s2, col in projected:
            _fill_triangle(panel, panel_size, panel_size, s0, s1, s2, col)

        # Panel border + label
        border = bytes((70, 78, 92))
        panel[0 : panel_size * 3] = border * panel_size
        last_row = (panel_size - 1) * panel_size * 3
        panel[last_row : last_row + panel_size * 3] = border * panel_size
        for py in range(panel_size):
            l_off = py * panel_size * 3
            r_off = l_off + (panel_size - 1) * 3
            panel[l_off : l_off + 3] = border
            panel[r_off : r_off + 3] = border
        _draw_text(panel, panel_size, panel_size, 8, 8, label, (240, 244, 250))

        col_idx = idx % 2
        row_idx = idx // 2
        px = margin + col_idx * (panel_size + margin)
        py = header_h + margin + row_idx * (panel_size + margin)
        for row in range(panel_size):
            src_off = row * panel_size * 3
            dst_off = ((py + row) * canvas_w + px) * 3
            canvas[dst_off : dst_off + panel_size * 3] = panel[src_off : src_off + panel_size * 3]

    _write_rgb_png(out_png, canvas_w, canvas_h, canvas)
    return True, None


def inspect_cad(
    input_path: Path,
    profile: str = "standard",
    min_character_height_mm: float = DEFAULT_MIN_CHARACTER_HEIGHT_MM,
    z_tolerance_mm: float = DEFAULT_Z_CONTACT_TOLERANCE_MM,
    allow_non_watertight: bool = False,
    render_png: bool = True,
    out_png: Optional[Path] = None,
    receipt_path: Optional[Path] = None,
) -> Dict[str, Any]:
    if not input_path.is_file():
        raise FileNotFoundError(f"Input CAD/3MF file not found: {input_path}")

    scene = _load_scene(input_path)
    blockers: List[str] = list(scene.get("unresolved_refs") or [])
    warnings: List[str] = []

    if not scene["objects"]:
        blockers.append(f"No inspectable 3D mesh objects found in {input_path.name}")

    obj_reports: List[Dict[str, Any]] = []
    plate_min = [math.inf, math.inf, math.inf]
    plate_max = [-math.inf, -math.inf, -math.inf]
    total_triangles = 0
    all_watertight = True

    for obj in scene["objects"]:
        omin = [math.inf, math.inf, math.inf]
        omax = [-math.inf, -math.inf, -math.inf]
        obj_tris = 0
        obj_verts = 0
        obj_open = 0
        obj_non_manifold = 0
        obj_watertight = True

        for part in obj["parts"]:
            verts = part["verts"]
            faces = part["faces"]
            obj_verts += len(verts)
            obj_tris += len(faces)
            for x, y, z in verts:
                omin[0] = min(omin[0], x)
                omin[1] = min(omin[1], y)
                omin[2] = min(omin[2], z)
                omax[0] = max(omax[0], x)
                omax[1] = max(omax[1], y)
                omax[2] = max(omax[2], z)
            mf = _check_part_manifold(verts, faces)
            obj_open += mf["open_edges"]
            obj_non_manifold += mf["non_manifold_edges"]
            if not mf["is_watertight"]:
                obj_watertight = False

        if obj_tris == 0:
            blockers.append(f"Object {obj['name']} has zero triangles.")
            continue

        total_triangles += obj_tris
        for axis in range(3):
            plate_min[axis] = min(plate_min[axis], omin[axis])
            plate_max[axis] = max(plate_max[axis], omax[axis])

        size = [round(omax[i] - omin[i], 2) for i in range(3)]
        z_min = round(omin[2], 3)
        floating = z_min > z_tolerance_mm
        if floating:
            blockers.append(
                f"Object {obj['name']} floats above Z=0 (z_min={z_min}mm > {z_tolerance_mm}mm tolerance)."
            )
        elif z_min < -0.5:
            warnings.append(f"Object {obj['name']} extends below Z=0 (z_min={z_min}mm); check bed clipping.")

        if not obj_watertight:
            all_watertight = False
            msg = (
                f"Object {obj['name']} is not watertight "
                f"(open_edges={obj_open}, non_manifold_edges={obj_non_manifold})."
            )
            if allow_non_watertight:
                warnings.append(msg)
            else:
                blockers.append(msg)

        if profile == "detailed-character" and size[2] < min_character_height_mm:
            blockers.append(
                f"Object {obj['name']} height {size[2]}mm is below the {min_character_height_mm:.1f}mm "
                f"detailed-character floor for a 0.4mm nozzle (risks smeared face/eye bands). "
                f"Scale up to >= {min_character_height_mm:.0f}mm or switch to --profile simple-block."
            )

        obj_reports.append(
            {
                "id": obj["id"],
                "name": obj["name"],
                "vertex_count": obj_verts,
                "triangle_count": obj_tris,
                "bbox_min": [round(v, 3) for v in omin],
                "bbox_max": [round(v, 3) for v in omax],
                "size_mm": size,
                "z_min": z_min,
                "floating": floating,
                "is_watertight": obj_watertight,
                "open_edges": obj_open,
                "non_manifold_edges": obj_non_manifold,
            }
        )

    png_generated = False
    png_path_str: Optional[str] = None
    render_note: Optional[str] = None
    if render_png and total_triangles > 0:
        target_png = out_png or input_path.with_name(f"{input_path.stem}_turnaround.png")
        ok, note = _render_turnaround_png(scene, target_png, title=input_path.name)
        png_generated = ok
        png_path_str = str(target_png.resolve()) if ok else None
        render_note = note
        if note:
            warnings.append(note)

    verdict = "PASS" if not blockers else "BLOCKED"
    receipt = {
        "schema_version": "1.0",
        "timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "input_path": str(input_path.resolve()),
        "input_name": input_path.name,
        "input_sha256": sha256_file(input_path),
        "profile": profile,
        "verdict": verdict,
        "blockers": blockers,
        "warnings": warnings,
        "png_generated": png_generated,
        "png_path": png_path_str,
        "render_note": render_note,
        "objects": obj_reports,
        "plate_summary": {
            "object_count": len(obj_reports),
            "total_triangles": total_triangles,
            "size_mm": [round(plate_max[i] - plate_min[i], 2) for i in range(3)] if total_triangles else [0.0, 0.0, 0.0],
            "z_min": round(plate_min[2], 3) if total_triangles else 0.0,
            "z_max": round(plate_max[2], 3) if total_triangles else 0.0,
            "is_watertight": all_watertight and total_triangles > 0,
            "has_paint_color": bool(scene["has_paint_color"]),
            "extruders_used": scene["extruders_used"],
        },
    }

    target_receipt = receipt_path or input_path.with_name("cad-preview-receipt.json")
    target_receipt.parent.mkdir(parents=True, exist_ok=True)
    target_receipt.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    receipt["receipt_path"] = str(target_receipt.resolve())
    return receipt


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Pure-stdlib pre-slice CAD geometry lint and 4-angle colored turnaround previewer.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ins = sub.add_parser("inspect", help="Inspect a packed .3mf (or .stl/.npz), render 4-angle PNG, and emit SHA-256 receipt.")
    p_ins.add_argument("--input", required=True, help="Path to packed .3mf, .stl, or .npz mesh.")
    p_ins.add_argument(
        "--profile",
        choices=("standard", "detailed-character", "simple-block"),
        default="standard",
        help="Geometry detail profile (detailed-character enforces >= 70mm height on 0.4mm nozzle).",
    )
    p_ins.add_argument(
        "--min-character-height",
        type=float,
        default=DEFAULT_MIN_CHARACTER_HEIGHT_MM,
        help="Minimum height in mm for detailed-character profile (default 70.0).",
    )
    p_ins.add_argument(
        "--z-tolerance",
        type=float,
        default=DEFAULT_Z_CONTACT_TOLERANCE_MM,
        help="Maximum allowed z_min above 0mm before flagging floating geometry (default 0.25).",
    )
    p_ins.add_argument("--allow-non-watertight", action="store_true", help="Downgrade open/non-manifold edges to warnings.")
    p_ins.add_argument("--no-render", action="store_true", help="Skip 4-angle PNG rendering.")
    p_ins.add_argument("--out-png", default=None, help="Explicit output path for 4-angle turnaround PNG.")
    p_ins.add_argument("--receipt", default=None, help="Explicit output path for cad-preview-receipt.json.")

    args = parser.parse_args(argv)
    try:
        if args.command == "inspect":
            result = inspect_cad(
                input_path=Path(args.input),
                profile=args.profile,
                min_character_height_mm=args.min_character_height,
                z_tolerance_mm=args.z_tolerance,
                allow_non_watertight=args.allow_non_watertight,
                render_png=not args.no_render,
                out_png=Path(args.out_png) if args.out_png else None,
                receipt_path=Path(args.receipt) if args.receipt else None,
            )
            print(json.dumps(result, indent=2))
            return 0 if result["verdict"] == "PASS" else 2
    except Exception as exc:
        print(json.dumps({"verdict": "BLOCKED", "error": str(exc)}, indent=2))
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
