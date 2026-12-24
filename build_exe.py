#!/usr/bin/env python3
"""Build the standalone Windows executable with PyInstaller."""

from __future__ import annotations

import os
from pathlib import Path
import sys

try:
    import PyInstaller.__main__
except ImportError as exc:
    raise SystemExit(
        "PyInstaller is required. Install it with: python -m pip install -r requirements-build.txt"
    ) from exc


ROOT = Path(__file__).resolve().parent


def main() -> None:
    """Build the standalone Windows executable with PyInstaller."""
    build_root = ROOT / "build" / "pyinstaller"
    build_root.mkdir(parents=True, exist_ok=True)
    windowed = "--windowed" in sys.argv
    PyInstaller.__main__.run([
        str(ROOT / "app.py"),
        "--name=BookToVNConfigHelper",
        "--onefile",
        "--windowed" if windowed else "--console",
        "--clean",
        "--noconfirm",
        "--noconsole" if not windowed else "",
        f"--add-data={ROOT / 'web'}{os.pathsep}web",
        "--collect-data",
        "ipadic",
        f"--distpath={ROOT / 'dist'}",
        f"--workpath={build_root}",
        f"--specpath={build_root}",
    ])


if __name__ == "__main__":
    main()
