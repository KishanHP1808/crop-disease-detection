"""Standalone Crop Disease Detection package."""

from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_MODELS_DIR = PROJECT_ROOT / "models"


def _register_conda_dll_dirs() -> None:
    """Ensure Conda Library\\bin DLLs resolve on Windows even without shell activation."""
    if os.name != "nt":
        return
    env_root = Path(sys.executable).resolve().parent
    candidates = [
        env_root / "Library" / "bin",
        env_root / "Library" / "mingw-w64" / "bin",
        env_root / "Scripts",
    ]
    path_parts = os.environ.get("PATH", "").split(os.pathsep)
    for dll_dir in candidates:
        if dll_dir.is_dir():
            s = str(dll_dir)
            if s not in path_parts:
                path_parts.insert(0, s)
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(s)
                except OSError:
                    pass
    os.environ["PATH"] = os.pathsep.join(path_parts)


_register_conda_dll_dirs()

__all__ = ["PROJECT_ROOT", "DEFAULT_DATA_DIR", "DEFAULT_MODELS_DIR"]
