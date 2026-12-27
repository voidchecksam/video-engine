"""Small helpers for outside programs."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def add_cuda_dll_dirs() -> list[str]:
    """Make the pip-installed cuBLAS/cuDNN DLLs loadable for CTranslate2 on Windows."""
    if sys.platform != "win32":
        return []
    added: list[str] = []
    try:
        import nvidia  # namespace package from nvidia-*-cu12 wheels
    except ImportError:
        return added
    for base in list(getattr(nvidia, "__path__", [])):
        for sub in ("cublas", "cudnn", "cuda_nvrtc"):
            bin_dir = Path(base) / sub / "bin"
            if bin_dir.is_dir() and str(bin_dir) not in added:
                os.add_dll_directory(str(bin_dir))
                os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
                added.append(str(bin_dir))
    return added
