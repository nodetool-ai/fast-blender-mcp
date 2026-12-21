# SPDX-License-Identifier: GPL-2.0-or-later
"""Trusted local sessions only. execute grants arbitrary code execution."""

import atexit
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Literal

from pydantic import StrictBool

from mcp.server.fastmcp import FastMCP, Image

app = FastMCP("Blender Studio", log_level="WARNING")
lock = threading.Lock()
worker = None


def find_blender():
    if os.getenv("BLENDER"):
        return os.environ["BLENDER"]
    binary = shutil.which("blender")
    if binary:
        return binary
    if sys.platform == "darwin":
        for folder in (Path("/Applications"), Path.home() / "Applications"):
            path = folder / "Blender.app/Contents/MacOS/Blender"
            if path.is_file():
                return str(path)
    if sys.platform == "win32":
        folder = (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "Blender Foundation"
        )
        for path in sorted(folder.glob("Blender */blender.exe"), reverse=True):
            if path.is_file():
                return str(path)
    raise RuntimeError("Set BLENDER to the absolute path of your Blender executable")


def _start_worker():
    global worker
    if worker is None:
        worker = subprocess.Popen(
            [
                find_blender(),
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python",
                str(Path(__file__).with_name("worker.py").resolve()),
            ],
            env={**os.environ, "FAST_BLENDER_HOST_PYTHON": sys.executable},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            errors="replace",
        )
    return worker


def _ensure_worker():
    with lock:
        return _start_worker()


def call(op, **args):
    with lock:
        proc = _start_worker()
        if proc.poll() is not None:
            raise RuntimeError("Blender exited. Restart MCP to start a new session.")
        proc.stdin.write(json.dumps(dict(op=op, **args)) + "\n")
        proc.stdin.flush()
        for line in proc.stdout:
            if line.startswith("@agent@"):
                response = json.loads(line[7:])
                if "error" in response:
                    raise RuntimeError(response["error"])
                return response
        raise RuntimeError("Blender stopped before replying. Session lost.")


@atexit.register
def close():
    if worker and worker.poll() is None:
        worker.stdin.close()
        try:
            worker.wait(timeout=5)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait()


def _assemble_image(response, width) -> Image:
    if "png" in response:
        return Image(data=base64.b64decode(response["png"]), format="png")
    from PIL import Image as PILImage
    from PIL import ImageDraw, ImageFont

    side = width // 2
    bar = max(22, width // 28)
    sheet = PILImage.new("RGB", (width, width + 2 * bar), "#151d29")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=bar // 2)
    for i, (label, png) in enumerate(response["tiles"]):
        x, y = (i % 2) * side, (i // 2) * (side + bar)
        draw.text((x + 8, y + bar // 5), label, font=font, fill="white")
        with PILImage.open(io.BytesIO(base64.b64decode(png))) as tile:
            sheet.paste(tile, (x, y + bar))
    buf = io.BytesIO()
    sheet.save(buf, format="PNG", compress_level=2)
    return Image(data=buf.getvalue(), format="png")


@app.tool()
def execute(
    code: str,
    revision: int | None = None,
    save: str = "",
    overwrite: StrictBool = False,
    preview_mode: Literal[
        "", "camera", "clay", "wire", "orientation", "depth", "diagnostics"
    ] = "",
    preview_view: Literal["iso", "front", "right", "top", "quad"] = "iso",
    preview_width: int = 384,
    preview_samples: int = 1,
    preview_target: str | list[str] = "",
    preview_collection: str = "",
    preview_device: Literal["cpu", "gpu"] = "cpu",
    preview_denoise: bool = False,
):
    """Run trusted Blender Python in one batch (bpy available; vars persist; assign JSON to result; errors may leave partial edits).
    Solids (first import auto-installs Manifold via uv): from solids import box, cylinder
      box(x,y,z) | cylinder(radius, height, segments=32)
      .cut(tool, at=[(x,y,z),...]).commit(name, force_3d=False, location=(0,0,0))
      -> {name, route, volume, triangles, euler, dims, center, boundary_edges, non_manifold_edges, inconsistent_winding_edges}
    One-shot: pass save="file.blend" (overwrite=True) and/or preview_mode="clay"/"diagnostics"/"camera" (with preview_view/width/samples/target/collection/device/denoise) to build, verify, preview, and save in one call.
    preview_samples 1..64, preview_width 64..2048. Bad arguments are rejected before code runs. preview_error in the reply means the code ran but the preview failed: do not repeat the code."""
    payload = dict(code=code, revision=revision)
    if save:
        payload["save"] = save
        payload["overwrite"] = overwrite
    if preview_mode:
        payload.update(
            preview_mode=preview_mode,
            preview_view=preview_view,
            preview_width=preview_width,
            preview_samples=preview_samples,
            preview_target=preview_target,
            preview_collection=preview_collection,
            preview_device=preview_device,
            preview_denoise=preview_denoise,
        )
    response = call("execute", **payload)
    if "preview" not in response:
        return response
    image = _assemble_image(response.pop("preview"), preview_width)
    return [json.dumps(response), image]


@app.tool()
def inspect_scene(
    name: str = "", offset: int = 0, limit: int = 50, geometry: bool = False
) -> dict:
    """Read scene revision and object transforms. Set name and geometry=True for evaluated mesh counts, boundary, non-manifold and inconsistent winding edges, plus signed local volume for closed meshes. Non-mesh geometry is null."""
    return call("inspect", name=name, offset=offset, limit=limit, geometry=geometry)


@app.tool()
def preview(
    width: int = 384,
    samples: int = 1,
    mode: Literal[
        "camera", "clay", "wire", "orientation", "depth", "diagnostics"
    ] = "camera",
    view: Literal["iso", "front", "right", "top", "quad"] = "iso",
    target: str | list[str] = "",
    collection: str = "",
    device: Literal["cpu", "gpu"] = "cpu",
    denoise: bool = False,
) -> Image:
    """Active camera by default. For fast geometry checks (~80 ms), use mode="clay" with view="quad" or mode="diagnostics" at samples=1; reserve mode="camera" with higher samples/denoise=True (and device="gpu" if available) for final renders.
    Non-camera modes auto-frame visible meshes, one named target, a list of mesh names, or a collection.
    diagnostics shows four passes for one view. quad shows four views for one pass.
    samples 1..64, width 64..2048. Use even width >=384 for sheets, ideally 768. Wire shows triangles, red means back-facing."""
    response = call(
        "preview",
        width=width,
        samples=samples,
        mode=mode,
        view=view,
        target=target,
        collection=collection,
        device=device,
        denoise=denoise,
    )
    return _assemble_image(response, width)


@app.tool()
def save_blend(
    filename: str, revision: int | None = None, overwrite: StrictBool = False
) -> dict:
    """Save a .blend file in BLENDER_OUTPUT. Pass overwrite=True only to replace an existing regular file."""
    return call("save", filename=filename, revision=revision, overwrite=overwrite)


def main():
    _ensure_worker()
    app.run()


if __name__ == "__main__":
    main()
