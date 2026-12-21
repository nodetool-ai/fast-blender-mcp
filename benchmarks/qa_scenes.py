# SPDX-License-Identifier: GPL-2.0-or-later
"""Three independent stdio sessions reconstructed from the Windows QA report."""

import asyncio
import base64
import io
import json
import os
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image


async def stress(call, folder):
    await call(
        "execute",
        code="""
from solids import box, cylinder
from math import sin, cos, tau
scene = bpy.context.scene
bpy.data.objects.remove(bpy.data.objects['Cube'],do_unlink=True)
plates = bpy.data.collections.new('Plates')
scene.collection.children.link(plates)
holes = [(i%20-9.5, i//20-9.5, 0) for i in range(400)]
def plate(name, force, x):
    return box(20,20,.5).cut(cylinder(.2,1), holes).commit(name,force_3d=force,location=(x,0,0))
""",
    )
    volumes = []
    for name, force, x in [("Profile", False, -11), ("Spatial", True, 11)]:
        part = (await call("execute", code=f"result=plate({name!r},{force},{x})"))[
            "result"
        ]
        assert part["route"] == ("3d" if force else "profile")
        assert part["euler"] == -798
        geo = (await call("inspect_scene", name=name, geometry=True))["geometry"]
        assert geo["non_manifold_edges"] == 0 and geo["signed_volume"] > 0
        assert geo["triangles"] == part["triangles"]
        volumes.append(geo["signed_volume"])
    assert abs(volumes[0] - volumes[1]) < 1e-4
    await call(
        "execute",
        code="""
for name in ['Profile','Spatial']:
    obj=scene.objects[name]
    assert not any(p.use_smooth for p in obj.data.polygons)
    plates.objects.link(obj)
ring = cylinder(5,2,128).cut(cylinder(3,3,96))
ring.cut(cylinder(.08,1.5),[(4*cos(i*tau/84),4*sin(i*tau/84),.8) for i in range(84)])
assert ring.commit('Shroud',location=(0,0,2))['route']=='3d'
bpy.ops.mesh.primitive_cylinder_add(vertices=12,radius=.08,depth=.7)
pin=bpy.context.object
for i in range(120):
    p=pin if i==0 else pin.copy()
    if i: scene.collection.objects.link(p)
    p.location=(3.5*cos(i*tau/120),3.5*sin(i*tau/120),3.35)
for name in ('Steel','Copper'):
    bpy.ops.object.light_add(type='AREA',location=(5 if name=='Steel' else -5,0,12))
    bpy.context.object.data.energy=600
scene.camera.location *= 5
""",
    )
    for start, size in [(0, 50), (50, 50), (100, 27)]:
        page = await call("inspect_scene", offset=start, limit=50)
        assert page["count"] == 127 and len(page["objects"]) == size
    opts = dict(mode="clay", view="top", width=384)
    pair = await call("preview", target=["Profile", "Spatial"], **opts)
    group = await call("preview", collection="Plates", **opts)
    assert pair.tobytes() == group.tobytes()
    assert pair.getpixel((95, 192))[0] > 100 and pair.getpixel((289, 192))[0] > 100
    assert pair.getpixel((192, 192))[0] < 60
    await call("preview", mode="clay", target="Profile", view="quad", width=768)
    await call("preview", mode="diagnostics", target="Shroud", width=768)
    await call("preview", width=768, samples=8)
    await call("save_blend", filename="stress.blend")


async def pavilion(call, folder):
    first = await call(
        "execute",
        code="""
from solids import box, cylinder
scene=bpy.context.scene
bpy.data.objects.remove(bpy.data.objects['Cube'],do_unlink=True)
cols=[]
for x in (-3,3):
    for y in (-2,2):
        bpy.ops.mesh.primitive_cube_add(size=1, location=(x,y,1.5))
        cols.append(bpy.context.object)
        cols[-1].scale=(.3,.3,3)
box(8,6,.2).commit("Roof",location=(0,0,3))
scene.cycles.use_denoising=False
def settings():
    c=scene.cycles
    return [c.device,c.use_denoising,c.denoiser,scene.render.engine,scene.render.filepath]
result=settings()
""",
    )
    assert first["revision"] == 1
    second = await call(
        "execute",
        revision=1,
        code="""
bpy.data.objects.remove(scene.objects["Roof"],do_unlink=True)
box(8,6,.2).cut(cylinder(.35,1),[(i%4*1.5-2.25,i//4*1.5-1.5,0) for i in range(12)]).commit("Skylight",location=(0,0,3))
box(4,2,.1).commit("Pool")
box(3,.5,.5).commit("Bench",location=(0,-1.7,.25))
for c in cols: c.scale.x=.4
""",
    )
    assert second["revision"] == 2
    await call("execute", revision=1, code="cols.clear()", error="Stale revision")
    await call(
        "execute", code="counter=len(cols);1/0", error="ZeroDivisionError", trace=True
    )
    assert (await call("inspect_scene"))["revision"] == 3
    await call("preview", width=384, samples=4, denoise=True)
    await call("preview", width=128, mode="clay", target="Skylight", denoise=True)
    await call("preview", width=128, device="gpu", gpu=True)
    f = "pavilion.blend"
    await call("save_blend", filename=f, revision=3)
    path = folder / f
    saved = path.read_bytes()
    await call("save_blend", filename=f, error="exists")
    await call(
        "save_blend", filename=f, overwrite=True, revision=1, error="Stale revision"
    )
    assert path.read_bytes() == saved
    final = await call(
        "execute", code="assert counter==4; scene['qa']='updated'; result=settings()"
    )
    assert final["result"] == first["result"]
    await call("save_blend", filename=f, overwrite=True, revision=4)
    assert path.read_bytes() != saved
    await call("save_blend", filename="../bad.blend", overwrite=True, error="basename")
    (folder / "directory.blend").mkdir()
    await call(
        "save_blend", filename="directory.blend", overwrite=True, error="regular"
    )
    if os.name != "nt":
        (folder / "link.blend").symlink_to(path)
        await call("save_blend", filename="link.blend", overwrite=True, error="regular")


async def topology(call, folder):
    await call(
        "execute",
        code="""
from solids import box
for fn in [lambda:box(-1,1,1),lambda:box(1,1,1).cut(box(2,2,2)).commit("Empty"),
           lambda:box(3,3,3).cut(box(2,2,2).cut(box(1,1,1)))]:
    try: fn()
    except ValueError: pass
    else: raise AssertionError("Invalid solid accepted")
bpy.ops.mesh.primitive_cube_add(location=(4,0,0))
inv=bpy.context.object
inv.name="Inverted"
inv.data.flip_normals()
bpy.ops.mesh.primitive_cylinder_add(vertices=32,end_fill_type="NOTHING",location=(-4,0,0))
bpy.context.object.name="Shell"
bpy.ops.curve.primitive_bezier_curve_add()
bpy.context.object.name="CurveQA"
def specimen(name,faces):
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata([(0,0,0),(1,0,0),(0,1,0),(1,1,0),(.5,.5,1)],[],faces)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new(name,mesh))
specimen("Winding",[(0,1,2),(1,2,3)])
specimen("Junction",[(0,1,2),(1,0,3),(0,1,4)])
""",
    )

    async def geo(name):
        return (await call("inspect_scene", name=name, geometry=True))["geometry"]

    assert abs((await geo("Cube"))["signed_volume"] - 8) < 1e-6
    assert abs((await geo("Inverted"))["signed_volume"] + 8) < 1e-6
    shell = await geo("Shell")
    assert shell["signed_volume"] is None and shell["boundary_edges"] == 64
    winding = await geo("Winding")
    assert (
        winding["inconsistent_winding_edges"] == 1 and winding["signed_volume"] is None
    )
    t = await geo("Junction")
    assert t["non_manifold_edges"] > t["boundary_edges"] and t["signed_volume"] is None
    curve = await call("inspect_scene", name="CurveQA", geometry=True)
    assert curve["geometry"] is None and curve["objects"][0]["type"] == "CURVE"
    view = await call("preview", mode="orientation", target="Inverted", width=128)
    assert view.getpixel((64, 64))[0] > 220
    await call(
        "execute",
        code="""
cube=bpy.data.objects["Cube"]
cube.modifiers.new("Round","BEVEL").width=.15
cube.modifiers.new("Subdivide","SUBSURF").levels=2
cube.modifiers.new("Copy","ARRAY").count=3
""",
    )
    stack = await geo("Cube")
    assert stack["triangles"] > 100 and stack["signed_volume"] > 8
    for args, msg in [
        ({"target": "CurveQA"}, "CURVE"),
        ({"target": ["Cube", "Gone"]}, "Gone"),
        ({"width": 501}, "even"),
        ({"collection": "Gone"}, "collection"),
        ({"target": []}, "at least"),
        ({"target": "Cube", "collection": "Collection"}, "both"),
    ]:
        await call("preview", mode="diagnostics", error=msg, **args)
    await call("inspect_scene", name="Gone", error="Unknown object")


async def main():
    for scene in (stress, pavilion, topology):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = StdioServerParameters(
                command="fast-blender-mcp", env={**os.environ, "BLENDER_OUTPUT": tmp}
            )
            async with stdio_client(cfg) as streams, ClientSession(*streams) as client:
                await client.initialize()
                assert len((await client.list_tools()).tools) == 4

                async def call(tool, error=None, trace=False, gpu=False, **args):
                    start = time.perf_counter()
                    response = await client.call_tool(tool, args)
                    elapsed = round((time.perf_counter() - start) * 1000, 2)
                    print(
                        scene.__name__,
                        tool,
                        args.get("name", args.get("mode", "")),
                        elapsed,
                        flush=True,
                    )
                    item = response.content[0]
                    if gpu and response.isError:
                        assert "No compatible Cycles GPU" in item.text, item.text
                        print("GPU unavailable, checked error path")
                        return
                    if error:
                        assert response.isError and error in item.text, item
                        assert ("Traceback" in item.text) == trace and (
                            trace or len(item.text.splitlines()) == 1
                        ), item
                        return
                    if response.isError:
                        raise RuntimeError(item.text)
                    if tool == "preview":
                        img = Image.open(
                            io.BytesIO(base64.b64decode(item.data))
                        ).convert("RGB")
                        assert max(hi - lo for lo, hi in img.getextrema()) > 30
                        return img
                    return json.loads(item.text)

                await scene(call, Path(tmp))
                print(scene.__name__, "PASS", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
