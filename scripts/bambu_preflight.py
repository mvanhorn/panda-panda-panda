#!/usr/bin/env python3
"""Deterministic preflight, environment doctor, and AMS filament runway checks for Bambu Lab printers."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_BAMBU_CLI_CANDIDATES = (
    Path.home() / "printing-press" / "library" / "bambu" / "bambu",
    Path.home() / "printing-press" / "library" / "bambu" / "bambu-pp-cli",
)
DEFAULT_BAMBU_STUDIO_BIN = Path("/Applications/BambuStudio.app/Contents/MacOS/BambuStudio")
ACTIVE_TRAY_STATES = frozenset({11, 27})  # 11=idle loaded RFID/ready, 27=currently active in extruder
DEFAULT_SPOOL_WEIGHT_G = 1000.0
DEFAULT_RUNWAY_MARGIN = 0.15


def resolve_bambu_cli(override: Optional[str] = None) -> Optional[Path]:
    """Locate the bambu CLI from explicit override, env var, PATH, or default Printing Press path."""
    candidates: List[Path] = []
    if override:
        candidates.append(Path(override).expanduser())
    env_cli = os.environ.get("BAMBU_CLI_PATH", "").strip()
    if env_cli:
        candidates.append(Path(env_cli).expanduser())
    for name in ("bambu", "bambu-pp-cli"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    candidates.extend(DEFAULT_BAMBU_CLI_CANDIDATES)
    for path in candidates:
        if path.is_file() and os.access(str(path), os.X_OK):
            return path
    return None


def _run_bambu_status(cli_path: Path, host: Optional[str] = None, timeout: int = 20) -> Tuple[int, str, str]:
    env = os.environ.copy()
    if host:
        env["BAMBU_HOST"] = host
    proc = subprocess.run(
        [str(cli_path), "printer", "status", "--json"],
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _normalize_hex_color(raw: Any) -> str:
    text = str(raw or "").strip().lstrip("#").upper()
    if len(text) == 8:
        text = text[:6]
    if len(text) == 6 and all(ch in "0123456789ABCDEF" for ch in text):
        return f"#{text}"
    return "#000000"


def _safe_int(value: Any, default: int = -1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_hex_bitmask(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return int(text, 16)
    except ValueError:
        return None


def normalize_printer_status(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize raw `bambu printer status --json` payload into a stable slot-indexed schema."""
    ams_outer = raw.get("ams") or {}
    ams_mid = ams_outer.get("ams") if isinstance(ams_outer, dict) else {}
    ams_units = ams_mid.get("ams") if isinstance(ams_mid, dict) else []
    trays_raw: List[Dict[str, Any]] = []
    if isinstance(ams_units, list) and ams_units and isinstance(ams_units[0], dict):
        trays_raw = ams_units[0].get("tray") or []

    exist_mask = _parse_hex_bitmask(ams_mid.get("tray_exist_bits")) if isinstance(ams_mid, dict) else None
    bbl_mask = _parse_hex_bitmask(ams_mid.get("tray_is_bbl_bits")) if isinstance(ams_mid, dict) else None
    read_done_mask = _parse_hex_bitmask(ams_mid.get("tray_read_done_bits")) if isinstance(ams_mid, dict) else None

    slots: List[Dict[str, Any]] = []
    for idx, tray in enumerate(trays_raw):
        if not isinstance(tray, dict):
            continue
        tray_id = _safe_int(tray.get("id"), idx)
        slot_num = tray_id + 1
        state = _safe_int(tray.get("state"), 0)
        tray_type = str(tray.get("tray_type") or "").strip()
        remain_pct = _safe_int(tray.get("remain"), -1)
        weight_g = _safe_float(tray.get("tray_weight"), DEFAULT_SPOOL_WEIGHT_G)
        if weight_g <= 0:
            weight_g = DEFAULT_SPOOL_WEIGHT_G
        remain_unknown = remain_pct < 0
        remain_grams: Optional[float] = (
            None if remain_unknown else round(weight_g * float(remain_pct) / 100.0, 1)
        )
        bit = 1 << tray_id if tray_id >= 0 else 0
        present = bool(exist_mask & bit) if exist_mask is not None else (state in ACTIVE_TRAY_STATES or bool(tray_type))
        rfid_verified = bool(bbl_mask & bit) if bbl_mask is not None else (not remain_unknown and bool(tray_type))
        rfid_read_done = bool(read_done_mask & bit) if read_done_mask is not None else None
        needs_manual_assignment = bool(present and (not tray_type or state not in ACTIVE_TRAY_STATES))
        slots.append(
            {
                "slot": slot_num,
                "label": f"A{slot_num}",
                "tray_id": tray_id,
                "hex": _normalize_hex_color(tray.get("tray_color")),
                "type": tray_type,
                "sub_brand": str(tray.get("tray_sub_brands") or "").strip(),
                "state": state,
                "present": present,
                "rfid_verified": rfid_verified,
                "rfid_read_done": rfid_read_done,
                "needs_manual_assignment": needs_manual_assignment,
                "remain_pct": remain_pct,
                "tray_weight_g": round(weight_g, 1),
                "remain_grams": remain_grams,
                "remain_unknown": remain_unknown,
            }
        )

    job = raw.get("job") or {}
    temps = raw.get("temperatures") or {}
    printer = raw.get("printer") or {}
    return {
        "state": str(raw.get("state") or "UNKNOWN"),
        "print_error": _safe_int(raw.get("print_error"), 0),
        "printer": {
            "name": str(printer.get("name") or ""),
            "model": str(printer.get("model") or ""),
            "host_configured": bool(printer.get("host")),
        },
        "job": {
            "name": str(job.get("name") or ""),
            "percent": _safe_int(job.get("percent"), 0),
            "current_layer": _safe_int(job.get("current_layer"), 0),
            "total_layers": _safe_int(job.get("total_layers"), 0),
            "remaining_minutes": _safe_int(job.get("remaining_minutes"), 0),
        },
        "temperatures": {
            "bed": _safe_float(temps.get("bed_temper"), 0.0),
            "bed_target": _safe_float(temps.get("bed_target_temper"), 0.0),
            "nozzle": _safe_float(temps.get("nozzle_temper"), 0.0),
            "nozzle_target": _safe_float(temps.get("nozzle_target_temper"), 0.0),
        },
        "ams_slots": slots,
    }


def fetch_status(
    cli_override: Optional[str] = None,
    host_override: Optional[str] = None,
    status_file: Optional[str] = None,
    ssdp_retry_delay: float = 1.0,
) -> Dict[str, Any]:
    """Load live status from the bambu CLI (with SSDP retry and BAMBU_HOST fallback) or from a JSON fixture."""
    if status_file:
        payload = json.loads(Path(status_file).read_text(encoding="utf-8"))
        if "ams_slots" in payload:
            return payload
        return normalize_printer_status(payload)

    cli_path = resolve_bambu_cli(cli_override)
    if cli_path is None:
        raise FileNotFoundError(
            "bambu CLI not found. Set BAMBU_CLI_PATH, add bambu to PATH, or install ~/printing-press/library/bambu/bambu."
        )

    fallback_host = (host_override or os.environ.get("BAMBU_HOST", "")).strip() or None
    rc, out, err = _run_bambu_status(cli_path, host=host_override)
    if rc != 0 and fallback_host and not host_override:
        rc, out, err = _run_bambu_status(cli_path, host=fallback_host)
    if rc != 0:
        # LAN SSDP discovery occasionally misses a single broadcast packet; retry once before failing.
        if ssdp_retry_delay > 0:
            time.sleep(ssdp_retry_delay)
        rc, out, err = _run_bambu_status(cli_path, host=host_override or fallback_host)
    if rc != 0:
        detail = (err or out or f"exit code {rc}").strip()
        raise RuntimeError(f"bambu printer status failed: {detail}")

    raw = json.loads(out)
    return normalize_printer_status(raw)


def extract_required_grams(sliced_path: Path) -> Dict[int, float]:
    """Extract per-slot required grams from Bambu Studio CLI result.json or sliced .gcode.3mf."""
    if not sliced_path.is_file():
        raise FileNotFoundError(f"Sliced artifact not found: {sliced_path}")

    if sliced_path.suffix.lower() == ".json":
        data = json.loads(sliced_path.read_text(encoding="utf-8"))
        plates = data.get("sliced_plates") or []
        if not plates:
            raise ValueError(f"No sliced_plates entries found in {sliced_path}")
        filaments = plates[0].get("filaments") or []
        usage: Dict[int, float] = {}
        for item in filaments:
            slot = _safe_int(item.get("id"), 0)
            grams = _safe_float(item.get("total_used_g"), 0.0)
            if slot > 0 and grams > 0:
                usage[slot] = round(usage.get(slot, 0.0) + grams, 2)
        if not usage:
            raise ValueError(f"No filament gram totals found in {sliced_path}")
        return usage

    if sliced_path.suffix.lower() == ".3mf":
        with zipfile.ZipFile(sliced_path, "r") as zf:
            names = set(zf.namelist())
            if "Metadata/slice_info.config" not in names:
                raise ValueError(
                    f"{sliced_path.name} is an unsliced .3mf (missing Metadata/slice_info.config). "
                    "Pass Bambu Studio CLI result.json or a sliced .gcode.3mf."
                )
            xml_text = zf.read("Metadata/slice_info.config").decode("utf-8")
        root = ET.fromstring(xml_text)
        usage = {}
        for elem in root.iter("filament"):
            slot = _safe_int(elem.attrib.get("id"), 0)
            grams = _safe_float(elem.attrib.get("used_g"), 0.0)
            if slot > 0 and grams > 0:
                usage[slot] = round(usage.get(slot, 0.0) + grams, 2)
        if not usage:
            raise ValueError(f"Metadata/slice_info.config in {sliced_path.name} has no filament gram totals")
        return usage

    raise ValueError(f"Unsupported runway input {sliced_path.name}; expected result.json or sliced .gcode.3mf")


def evaluate_runway(
    required_grams: Dict[int, float],
    status: Dict[str, Any],
    margin: float = DEFAULT_RUNWAY_MARGIN,
) -> Dict[str, Any]:
    """Compare required per-slot filament grams against live AMS slot status."""
    slot_map = {int(s["slot"]): s for s in status.get("ams_slots") or []}
    checks: List[Dict[str, Any]] = []
    blockers: List[str] = []
    warnings: List[str] = []

    for slot in sorted(required_grams):
        needed = round(float(required_grams[slot]), 2)
        buffered = round(needed * (1.0 + margin), 2)
        info = slot_map.get(slot)
        if not info:
            msg = f"Slot A{slot} required ({needed}g) is missing from live AMS."
            blockers.append(msg)
            checks.append({"slot": slot, "required_g": needed, "buffered_g": buffered, "status": "BLOCKED", "reason": msg})
            continue

        state = int(info.get("state", 0))
        if info.get("needs_manual_assignment"):
            msg = (
                f"Slot A{slot} has a spool physically seated (state={state}) without RFID/material assignment; "
                "assign filament type and color in Bambu Studio Device tab before sending so slots are not mis-mapped."
            )
            blockers.append(msg)
            checks.append({"slot": slot, "required_g": needed, "buffered_g": buffered, "status": "BLOCKED", "reason": msg})
            continue

        if state not in ACTIVE_TRAY_STATES:
            msg = f"Slot A{slot} state={state} is not loaded/ready (expected 11 or 27)."
            blockers.append(msg)
            checks.append({"slot": slot, "required_g": needed, "buffered_g": buffered, "status": "BLOCKED", "reason": msg})
            continue

        if info.get("remain_unknown") or info.get("remain_grams") is None:
            msg = f"Slot A{slot} reports remain=-1 (non-RFID or unmeasured spool); verify physically >= {buffered}g."
            warnings.append(msg)
            checks.append({"slot": slot, "required_g": needed, "buffered_g": buffered, "status": "UNKNOWN_RUNWAY", "reason": msg})
            continue

        avail = float(info["remain_grams"])
        if avail < buffered:
            deficit = round(buffered - avail, 1)
            msg = f"Slot A{slot} short by {deficit}g (have {avail}g, need {buffered}g incl. {int(margin*100)}% buffer)."
            blockers.append(msg)
            checks.append(
                {
                    "slot": slot,
                    "required_g": needed,
                    "buffered_g": buffered,
                    "available_g": avail,
                    "status": "BLOCKED",
                    "reason": msg,
                }
            )
            continue

        checks.append(
            {
                "slot": slot,
                "required_g": needed,
                "buffered_g": buffered,
                "available_g": avail,
                "status": "OK",
            }
        )

    verdict = "BLOCKED" if blockers else ("UNKNOWN_RUNWAY" if warnings else "PROCEED")
    return {
        "verdict": verdict,
        "margin": margin,
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
    }


def run_doctor(cli_override: Optional[str] = None, studio_override: Optional[str] = None) -> Dict[str, Any]:
    """Check required core binaries and optional 3D Python libraries without failing on optional gaps."""
    cli_path = resolve_bambu_cli(cli_override)
    studio_path = Path(studio_override).expanduser() if studio_override else DEFAULT_BAMBU_STUDIO_BIN
    cua_bin = shutil.which("cua-driver")

    core = {
        "bambu_cli": {"status": "ok" if cli_path else "missing", "path": str(cli_path) if cli_path else None},
        "bambu_studio": {
            "status": "ok" if (studio_path.is_file() and os.access(str(studio_path), os.X_OK)) else "missing",
            "path": str(studio_path) if studio_path.is_file() else None,
        },
        "cua_driver": {"status": "ok" if cua_bin else "missing", "path": cua_bin},
    }
    optional_libs = {}
    for mod in ("numpy", "PIL", "scipy", "trimesh", "manifold3d"):
        present = importlib.util.find_spec(mod) is not None
        optional_libs[mod] = "ok" if present else "optional_missing"

    ffmpeg_bin = shutil.which("ffmpeg")
    optional_media = {
        "ffmpeg": {"status": "ok" if ffmpeg_bin else "optional_missing", "path": ffmpeg_bin},
    }

    missing_core = [k for k, v in core.items() if v["status"] != "ok"]
    return {
        "verdict": "OK" if not missing_core else "MISSING_CORE",
        "missing_core": missing_core,
        "core": core,
        "optional_3d_libs": optional_libs,
        "optional_media_tools": optional_media,
        "python_version": sys.version.split()[0],
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Bambu printer preflight, doctor, and AMS runway checks.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Fetch normalized live printer and AMS slot status JSON.")
    p_status.add_argument("--bambu-cli", default=None, help="Explicit path to bambu CLI binary.")
    p_status.add_argument("--host", default=None, help="Optional LAN host override (passed via BAMBU_HOST).")
    p_status.add_argument("--status-file", default=None, help="Read printer status JSON from a local file instead of live CLI.")

    p_doc = sub.add_parser("doctor", help="Check bambu CLI, Bambu Studio, cua-driver, and optional 3D Python libs.")
    p_doc.add_argument("--bambu-cli", default=None, help="Explicit path to bambu CLI binary.")
    p_doc.add_argument("--bambu-studio", default=None, help="Explicit path to BambuStudio CLI binary.")

    p_run = sub.add_parser("runway", help="Check sliced filament grams against live AMS remaining runway.")
    p_run.add_argument("--sliced", required=True, help="Path to Bambu Studio CLI result.json or sliced .gcode.3mf.")
    p_run.add_argument("--bambu-cli", default=None, help="Explicit path to bambu CLI binary.")
    p_run.add_argument("--host", default=None, help="Optional LAN host override.")
    p_run.add_argument("--status-file", default=None, help="Optional saved status JSON instead of querying live printer.")
    p_run.add_argument("--margin", type=float, default=DEFAULT_RUNWAY_MARGIN, help="Safety buffer fraction (default 0.15).")

    args = parser.parse_args(argv)

    try:
        if args.command == "doctor":
            result = run_doctor(cli_override=args.bambu_cli, studio_override=args.bambu_studio)
            print(json.dumps(result, indent=2))
            return 0 if result["verdict"] == "OK" else 1

        if args.command == "status":
            result = fetch_status(cli_override=args.bambu_cli, host_override=args.host, status_file=args.status_file)
            print(json.dumps(result, indent=2))
            return 0

        if args.command == "runway":
            required = extract_required_grams(Path(args.sliced))
            status = fetch_status(cli_override=args.bambu_cli, host_override=args.host, status_file=args.status_file)
            result = evaluate_runway(required, status, margin=args.margin)
            print(json.dumps(result, indent=2))
            return 0 if result["verdict"] in ("PROCEED", "UNKNOWN_RUNWAY") else 2
    except Exception as exc:
        print(json.dumps({"verdict": "BLOCKED", "error": str(exc)}, indent=2))
        return 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
