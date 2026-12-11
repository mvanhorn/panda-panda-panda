"""Standalone hygiene & contract tests for Panda Panda Panda."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = [
    REPO_ROOT / "scripts" / "bambu_preflight.py",
    REPO_ROOT / "scripts" / "bambu_3mf_pack.py",
    REPO_ROOT / "scripts" / "bambu_cad_preview.py",
    REPO_ROOT / "scripts" / "bambu_slice_gate.py",
    REPO_ROOT / "scripts" / "bambu_measurements.py",
    REPO_ROOT / "scripts" / "bambu_fit_test.py",
    REPO_ROOT / "scripts" / "bambu_viewer.py",
    REPO_ROOT / "scripts" / "bambu_guide.py",
]


def test_core_scripts_are_pure_stdlib() -> None:
    allowed_local = {p.stem for p in SCRIPTS}
    stdlib = set(sys.stdlib_module_names)
    for script in SCRIPTS:
        tree = ast.parse(script.read_text(encoding="utf-8"), filename=str(script))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top in stdlib or top in allowed_local, f"{script.name} imports non-stdlib {top!r}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0]
                assert top in stdlib or top in allowed_local, f"{script.name} imports non-stdlib {top!r}"


def test_p2s_template_valid_json() -> None:
    tpl = json.loads((REPO_ROOT / "data" / "bambu_p2s_project_settings_template.json").read_text(encoding="utf-8"))
    assert tpl["printer_settings_id"] == "Bambu Lab P2S 0.4 nozzle"
    assert len(tpl["filament_colour"]) == 4


def test_zero_hardcoded_private_lan_ips_or_serials() -> None:
    forbidden = [
        re.compile(r"\b192\.168\.\d+\.\d+\b"),
        re.compile(r"\b10\.\d+\.\d+\.\d+\b"),
        re.compile(r"\b22E[0-9A-Z]{10,}\b"),
    ]
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pat in forbidden:
            assert not pat.search(text), f"Sensitive pattern {pat.pattern!r} found in {path}"


def test_install_sh_syntax() -> None:
    proc = subprocess.run(["bash", "-n", str(REPO_ROOT / "install.sh")], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_readme_guide_gifs_valid_gif89a() -> None:
    for name in ("boop-clicker-demo.gif", "bcst-assembly-guide.gif", "disconnect-supports-guide.gif"):
        p = REPO_ROOT / "assets" / name
        assert p.is_file(), f"Missing asset: {p}"
        raw = p.read_bytes()
        assert raw[:6] == b"GIF89a", f"{name} is not a GIF89a animation"
        assert len(raw) > 1024, f"{name} unexpectedly tiny"
