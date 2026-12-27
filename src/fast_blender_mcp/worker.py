# SPDX-License-Identifier: GPL-2.0-or-later
import base64
import linecache
from contextlib import nullcontext, redirect_stdout
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

import bpy
from mathutils import Color, Euler, Matrix, Quaternion, Vector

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


def _save_path(name, overwrite, suffix=".blend"):
    path = output / name
    if (
        Path(name).name != name
        or path.suffix != suffix
        or any(c in name for c in ("\\", ":", "\x00"))
    ):
        raise RequestError(f"Choose a {suffix} basename without a directory")
    if os.path.lexists(path):
        if overwrite is not True:
            raise RequestError(
                f"{name!r} exists. Choose another filename or pass overwrite=True"
            )
        if path.is_symlink() or not path.is_file():
            raise RequestError(f"Only regular {suffix} files can be replaced")
    return path


def _forget_home():
    """Blender's factory file browser stores the home folder in saved files."""
    home = os.path.normpath(os.path.expanduser("~"))
    defaults = {home}
    if sys.platform == "win32":
        defaults.add(os.path.join(home, "Documents"))
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                params = getattr(space, "params", None)
                folder = getattr(params, "directory", None)
                if folder and os.path.normpath(os.fsdecode(folder)) in defaults:
                    params.directory = b"//"


def _save(name, overwrite):
    path = _save_path(name, overwrite)
    _forget_home()
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(
        filepath=str(path), check_existing=False
    ):
        raise RuntimeError("Save failed")
    return {"path": str(path), "bytes": path.stat().st_size}


class OutputTail:
    text = ""

    def write(self, value):
        self.text = (self.text + value[-2000:])[-2000:]
        return len(value)

    def flush(self):
        pass


def _convert(value):
    module = type(value).__module__.split(".")[0]
    if isinstance(value, (Vector, Matrix, Quaternion, Euler, Color)):
        return list(value)
    if module == "numpy":
        return value.tolist()
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def _execute(code, rollback):
    global revision
    output_tail = OutputTail()
    with tempfile.TemporaryDirectory() if rollback else nullcontext() as folder:
        if rollback:
            snapshot = str(Path(folder) / "before.blend")
            if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=snapshot, copy=True):
                raise RequestError("Could not snapshot the scene")
        revision += 1
        scope.pop("result", None)
        filename = f"<agent-{revision}>"
        linecache.cache[filename] = (len(code), None, code.splitlines(True), filename)
        linecache.cache.pop(f"<agent-{revision - 32}>", None)
        try:
            with redirect_stdout(output_tail):
                exec(compile(code, filename, "exec"), scope)
        except (Exception, SystemExit) as exc:
            detail = "".join(traceback.format_exception(
                type(exc), exc, exc.__traceback__.tb_next, limit=-4
            ))
            if output_tail.text:
                detail += f"stdout:\n{output_tail.text}\n"
            if rollback:
                scope.clear()
                scope.update(bpy=bpy, __name__="__main__")
                try:
                    status = bpy.ops.wm.open_mainfile(filepath=snapshot, load_ui=False, use_scripts=False)
                    if "FINISHED" not in status:
                        raise RuntimeError("Reload cancelled")
                    detail += "Scene restored. Script variables cleared."
                except Exception as restore_error:
                    detail += f"Rollback failed: {restore_error}"
            return {"error": f"Revision {revision}\n{detail}"}
    reply = {}
    if output_tail.text:
        reply["stdout"] = output_tail.text
    try:
        reply["result"] = json.loads(json.dumps(
            scope.get("result"), default=_convert, allow_nan=False
        ))
    except (Exception, SystemExit) as exc:
        reply.update(result=None, result_error=f"Script ran. {exc}")
    return reply


def _export(name, overwrite):
    path = _save_path(name, overwrite, ".glb")
    status = bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB", use_active_scene=True,
        check_existing=False,
    )
    if "FINISHED" not in status:
        raise RuntimeError("GLB export cancelled")
    return {"path": str(path), "bytes": path.stat().st_size}


def run(q):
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
        if q.get("export_glb"):
            _save_path(q["export_glb"], q.get("overwrite"), ".glb")
        reply = _execute(q["code"], q.get("rollback"))
        if "error" in reply:
            return reply
        if q.get("save"):
            try:
                reply["saved"] = _save(q["save"], q.get("overwrite"))
            except Exception as error:
                reply["save_error"] = str(error)
        if q.get("export_glb"):
            try:
                reply["exported"] = _export(q["export_glb"], q.get("overwrite"))
            except Exception as error:
                reply["export_error"] = str(error)
        if preview_args:
            try:
                reply["preview"] = _preview(
                    bpy.context.scene,
                    device_name=q.get("preview_device", "cpu"),
                    denoise=q.get("preview_denoise", False),
                    **preview_args,
                )
            except Exception as error:
                # The code already ran. Keep its result and any saved file.
                reply["preview_error"] = " ".join(str(error).splitlines())
        return reply
    if q["op"] == "inspect":
        if q["name"] and q["name"] not in scene.objects:
            raise RequestError(f"Unknown object {q['name']!r}")
        extra = {}
        geometry = q.get("geometry") or q.get("intersections")
        if geometry:
            from diagnostics import topology

            if q["name"]:
                extra["geometry"] = topology(scene.objects[q["name"]], q.get("intersections"))
        start = q["offset"]
        limit = q.get("limit")
        if start < 0 or (limit is not None and not 1 <= limit <= 200):
            raise RequestError("Need offset >= 0 and limit 1..200")
        if limit is None:
            limit = len(scene.objects) if geometry else 50
        objects = (
            [scene.objects[q["name"]]]
            if q["name"]
            else scene.objects[start : start + limit]
        )
        return {
            **extra,
            "version": bpy.app.version_string,
            "count": len(scene.objects),
            "objects": [
                dict(
                    **({"geometry": topology(o, q.get("intersections"))}
                       if geometry and not q["name"] else {}),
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
            {"error": f"Revision {revision}\n" + traceback.format_exc(limit=-4)}
        )
    print("@agent@" + reply, file=wire, flush=True)
