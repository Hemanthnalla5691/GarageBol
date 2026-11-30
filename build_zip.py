#!/usr/bin/env python3
"""Build a clean ``garagebol_project.zip`` (no venv, .env secrets, __pycache__ or old zips).

    python build_zip.py                      # writes ../garagebol_project.zip
    python build_zip.py --out my_copy.zip
"""
from __future__ import annotations

import argparse
import py_compile
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXCLUDE_DIRS = {"venv", ".venv", "env", "__pycache__", ".git", ".pytest_cache", ".streamlit_cache", "node_modules", ".idea", ".vscode"}
EXCLUDE_FILES = {".env", ".DS_Store"}
EXCLUDE_SUFFIX = {".pyc", ".pyo", ".zip", ".log"}


def included(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    if any(part in EXCLUDE_DIRS for part in rel.parts):
        return False
    return path.is_file() and path.name not in EXCLUDE_FILES and path.suffix not in EXCLUDE_SUFFIX


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT.parent / "garagebol_project.zip"))
    out = Path(parser.parse_args().out).resolve()

    files = sorted(p for p in ROOT.rglob("*") if included(p))
    bad = 0
    for f in files:  # syntax-check every python file before packaging
        if f.suffix == ".py":
            try:
                py_compile.compile(str(f), cfile=str(Path(tempfile.gettempdir()) / "gb_check.pyc"), doraise=True)
            except py_compile.PyCompileError as exc:
                print(f"❌ Syntax error: {exc}")
                bad += 1
    if bad:
        return 1

    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f, Path("garagebol") / f.relative_to(ROOT))
    print(f"✅ Created {out} ({len(files)} files, {out.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
