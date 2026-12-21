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


def call(op, **args):
    global worker
    with lock:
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
        if worker.poll() is not None:
            raise RuntimeError("Blender exited. Restart MCP to start a new session.")
        worker.stdin.write(json.dumps(dict(op=op, **args)) + "\n")
        worker.stdin.flush()
        for line in worker.stdout:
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


@app.tool()
def execute(code: str, revision: int | None = None) -> dict:
    """Run trusted unrestricted Blender Python in one batch. bpy is available.
    Batch solid cuts (first import auto-installs Manifold via uv): from solids import box,cylinder
    result=box(6,4,1).cut(cylinder(.3,2),[(-1,0,0),(1,0,0)]).commit("Plate")
    Assign JSON data to result. Variables persist. Errors can leave partial edits."""
    return call("execute", code=code, revision=revision)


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
    """Active camera by default. Use device="gpu" for available Cycles hardware and denoise=True for OpenImageDenoise.
    Other modes auto-frame visible meshes, one named target, a list of mesh names, or a collection.
    diagnostics shows four passes for one view. quad shows four views for one pass.
    Use even width >=384 for sheets, ideally 768. Wire shows triangles, red means back-facing."""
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
def save_blend(
    filename: str, revision: int | None = None, overwrite: StrictBool = False
) -> dict:
    """Save a .blend file in BLENDER_OUTPUT. Pass overwrite=True only to replace an existing regular file."""
    return call("save", filename=filename, revision=revision, overwrite=overwrite)


def main():
    app.run()


if __name__ == "__main__":
    main()
