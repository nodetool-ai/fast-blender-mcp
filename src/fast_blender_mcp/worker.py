# SPDX-License-Identifier: GPL-2.0-or-later
import base64
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

import bpy

# Separate protocol replies from Blender's native logs and Python print().
wire = os.fdopen(os.dup(1), "w")
with open(os.devnull, "w") as sink:
    os.dup2(sink.fileno(), 1)
output = Path(os.getenv("BLENDER_OUTPUT", ".")).resolve(strict=True)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from preview_settings import RequestError, check_preview, cycles_device

scope = {"bpy": bpy, "__name__": "__main__"}
revision = 0


def render(scene, width, samples, device, denoise):
    if not scene.camera:
        raise RequestError("Camera previews need an active scene camera")
    r = scene.render
    height = max(1, round(width * r.resolution_y / r.resolution_x))
    if height > 2048:
        raise RequestError("Reduce width for this portrait scene")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "preview.png"
        changes = [
            (r, "engine", "CYCLES"),
            (scene.cycles, "device", device),
            (scene.cycles, "samples", samples),
            (scene.cycles, "use_denoising", denoise),
            (r, "resolution_percentage", 100),
            (r, "resolution_x", width),
            (r, "resolution_y", height),
            (r, "filepath", str(path)),
            (r.image_settings, "file_format", "PNG"),
            (r.image_settings, "compression", 5),
        ]
        if denoise:
            changes.append((scene.cycles, "denoiser", "OPENIMAGEDENOISE"))
        previous = [(obj, key, getattr(obj, key)) for obj, key, _ in changes]
        try:
            for obj, key, value in changes:
                setattr(obj, key, value)
            bpy.ops.render.render(write_still=True)
            return {"png": base64.b64encode(path.read_bytes()).decode()}
        finally:
            for obj, key, value in reversed(previous):
                setattr(obj, key, value)


def _preview(
    scene, mode, view, target, width, samples, collection, device_name, denoise
):
    check_preview(mode, view, target, width, samples, collection)
    with cycles_device(device_name) as device:
        if mode != "camera":
            import diagnostics

            return diagnostics.preview(
                mode,
                view,
                target,
                width,
                samples,
                collection,
                device,
                denoise,
            )
        return render(scene, width, samples, device, denoise)


def _save_path(name, overwrite):
    path = output / name
    if (
        Path(name).name != name
        or path.suffix != ".blend"
        or any(c in name for c in ("\\", ":", "\x00"))
    ):
        raise RequestError("Choose a .blend basename without a directory")
    if os.path.lexists(path):
        if overwrite is not True:
            raise RequestError(
                f"{name!r} exists. Choose another filename or pass overwrite=True"
            )
        if path.is_symlink() or not path.is_file():
            raise RequestError("Only regular .blend files can be replaced")
    return path


def _forget_home():
    """Blender's factory file browser stores the home folder in saved files."""
    home = os.path.normpath(os.path.expanduser("~"))
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                params = getattr(space, "params", None)
                folder = getattr(params, "directory", None)
                if folder and os.path.normpath(os.fsdecode(folder)) == home:
                    params.directory = b"//"


def _save(name, overwrite):
    path = _save_path(name, overwrite)
    _forget_home()
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(
        filepath=str(path), check_existing=False
    ):
        raise RuntimeError("Save failed")
    return {"path": str(path), "bytes": path.stat().st_size}


def run(q):
    global revision
    if q.get("revision") not in (None, revision):
        raise RequestError(f"Stale revision. Expected {revision}, got {q['revision']}")
    scene = bpy.context.scene
    if q["op"] == "execute":
        # Check arguments first, so that a bad one leaves the scene unchanged.
        preview_args = None
        if q.get("preview_mode"):
            preview_args = dict(
                mode=q["preview_mode"],
                view=q.get("preview_view", "iso"),
                target=q.get("preview_target", ""),
                width=q.get("preview_width", 384),
                samples=q.get("preview_samples", 1),
                collection=q.get("preview_collection", ""),
            )
            check_preview(**preview_args)
        if q.get("save"):
            _save_path(q["save"], q.get("overwrite"))
        revision += 1
        scope.pop("result", None)
        exec(compile(q["code"], "<agent>", "exec"), scope)
        reply = {"result": scope.get("result")}
        if q.get("save"):
            reply["saved"] = _save(q["save"], q.get("overwrite"))
        if preview_args:
            try:
                reply["preview"] = _preview(
                    bpy.context.scene,
                    device_name=q.get("preview_device", "cpu"),
                    denoise=q.get("preview_denoise", False),
                    **preview_args,
                )
            except RequestError as error:
                # The code already ran. Keep its result and any saved file.
                reply["preview_error"] = " ".join(str(error).splitlines())
        return reply
    if q["op"] == "inspect":
        if q["name"] and q["name"] not in scene.objects:
            raise RequestError(f"Unknown object {q['name']!r}")
        extra = {}
        if q.get("geometry"):
            from diagnostics import topology

            if not q["name"]:
                raise RequestError("Supply an object name for geometry")
            extra["geometry"] = topology(scene.objects[q["name"]])
        start = q["offset"]
        if start < 0 or not 1 <= q["limit"] <= 200:
            raise RequestError("Need offset >= 0 and limit 1..200")
        objects = (
            [scene.objects[q["name"]]]
            if q["name"]
            else scene.objects[start : start + q["limit"]]
        )
        return {
            **extra,
            "version": bpy.app.version_string,
            "count": len(scene.objects),
            "objects": [
                dict(
                    name=o.name,
                    type=o.type,
                    location=list(o.location),
                    scale=list(o.scale),
                    rotation_mode=o.rotation_mode,
                    rotation=list(
                        o.rotation_quaternion
                        if o.rotation_mode == "QUATERNION"
                        else o.rotation_axis_angle
                        if o.rotation_mode == "AXIS_ANGLE"
                        else o.rotation_euler
                    ),
                )
                for o in objects
            ],
        }
    if q["op"] == "preview":
        return _preview(
            scene,
            q["mode"],
            q["view"],
            q["target"],
            q["width"],
            q["samples"],
            q["collection"],
            q["device"],
            q["denoise"],
        )
    if q["op"] == "save":
        return _save(q["filename"], q.get("overwrite"))
    raise RequestError("Unknown request")


for line in sys.stdin:
    start = time.perf_counter()
    try:
        data = run(json.loads(line))
        reply = json.dumps(
            dict(
                data, revision=revision, worker_ms=(time.perf_counter() - start) * 1000
            ),
            allow_nan=False,
        )
    except RequestError as error:
        message = " ".join(str(error).splitlines())
        reply = json.dumps({"error": f"Revision {revision}: {message}"})
    except Exception:
        reply = json.dumps(
            {"error": f"Revision {revision}\n" + traceback.format_exc(limit=4)}
        )
    print("@agent@" + reply, file=wire, flush=True)
