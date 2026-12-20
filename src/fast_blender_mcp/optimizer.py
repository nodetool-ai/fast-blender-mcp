# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve Manifold inside Blender, only when solids is imported."""

import importlib
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

REQUIREMENT = "manifold3d==3.5.2"


def cache_root():
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    if sys.platform == "darwin":
        return Path.home() / "Library/Caches"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")


def install(target):
    uv = os.environ.get("UV") or shutil.which("uv")
    if not uv:
        raise RuntimeError("Run with uvx, install uv or set BLENDER_SOLIDS_PATH")
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    target.parent.mkdir(parents=True, exist_ok=True)
    # Publish a complete directory even if several MCP sessions start together.
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "wheel"
        cmd = [
            uv, "pip", "install", "--no-config", "--no-deps", "--only-binary=:all:",
            "--link-mode=copy", "--target", str(stage), "--python-version", version,
        ]
        if os.getenv("FAST_BLENDER_HOST_PYTHON"):
            cmd.extend(["--python", os.environ["FAST_BLENDER_HOST_PYTHON"]])
        if sys.platform == "darwin":
            arch = "aarch64" if platform.machine() == "arm64" else "x86_64"
            cmd.extend(["--python-platform", f"{arch}-apple-darwin"])
        try:
            subprocess.run(
                [*cmd, REQUIREMENT], check=True, timeout=90,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(
                f"Cannot install {REQUIREMENT} for Blender Python {version}. "
                "Check network and wheel availability or set BLENDER_SOLIDS_PATH."
            ) from exc
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise


def load_manifold():
    override = os.getenv("BLENDER_SOLIDS_PATH")
    if override:
        target = Path(override)
    elif os.getenv("BLENDER_SOLIDS_AUTO") == "0":
        return importlib.import_module("manifold3d")
    else:
        abi = sysconfig.get_config_var("SOABI") or sys.implementation.cache_tag
        key = f"{abi}-{sys.platform}-{platform.machine()}"
        target = cache_root() / "fast-blender-mcp" / REQUIREMENT / key
        if not target.is_dir():
            install(target)
    sys.path.insert(0, str(target))
    try:
        return importlib.import_module("manifold3d")
    finally:
        sys.path.remove(str(target))
