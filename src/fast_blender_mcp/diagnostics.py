# SPDX-License-Identifier: GPL-2.0-or-later
"""Read evaluated meshes and render disposable inspection scenes."""

import base64
import tempfile
from pathlib import Path

import bmesh
import bpy
from preview_settings import RequestError
from mathutils import Vector
from mathutils.bvhtree import BVHTree

VIEWS = {"iso": (1, -1, 0.8), "front": (0, -1, 0), "right": (1, 0, 0), "top": (0, 0, 1)}
PASSES = {
    "clay": "Clay",
    "wire": "Triangle edges",
    "orientation": "Blue front / red back",
    "depth": "Near white / far dark",
}


def _crossings(mesh):
    triangles = [tuple(face.vertices) for face in mesh.loop_triangles]
    if not triangles:
        return 0
    tree = BVHTree.FromPolygons(
        [v.co for v in mesh.vertices], triangles, all_triangles=True
    )
    return sum(
        1 for a, b in tree.overlap(tree)
        if a < b and set(triangles[a]).isdisjoint(triangles[b])
    )


def topology(obj, intersections=False):
    if obj.type != "MESH":
        return None
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    bm = bmesh.new()
    try:
        bm.from_mesh(ev.data)
        boundary = non_manifold = inconsistent = 0
        for edge in bm.edges:
            boundary += edge.is_boundary
            if not edge.is_manifold:
                non_manifold += 1
            elif not edge.is_contiguous:
                inconsistent += 1
        volume = None
        if bm.faces and not (non_manifold or inconsistent):
            volume = bm.calc_volume(signed=True)
        report = {
            "signed_volume": volume,
            "vertices": len(bm.verts),
            "edges": len(bm.edges),
            "faces": len(bm.faces),
            "triangles": len(ev.data.loop_triangles),
            "dimensions": list(ev.dimensions),
            "boundary_edges": boundary,
            "non_manifold_edges": non_manifold,
            "inconsistent_winding_edges": inconsistent,
        }
        if intersections:
            report["self_intersections"] = _crossings(ev.data)
        return report
    finally:
        bm.free()


def shader(mat, mode, radius):
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()

    def node(kind):
        return tree.nodes.new("ShaderNode" + kind)

    link = tree.links.new
    emission = node("Emission")
    link(emission.outputs[0], node("OutputMaterial").inputs["Surface"])
    geom = node("NewGeometry")
    if mode in ("wire", "orientation"):
        mix = node("MixRGB")
        if mode == "wire":
            wire = node("Wireframe")
            wire.use_pixel_size = True
            wire.inputs["Size"].default_value = 1.2
            link(wire.outputs[0], mix.inputs[0])
            mix.inputs[1].default_value = (0.65, 0.78, 0.9, 1)
            mix.inputs[2].default_value = (0.005, 0.01, 0.025, 1)
        else:
            link(geom.outputs["Backfacing"], mix.inputs[0])
            mix.inputs[1].default_value = (0.04, 0.24, 1, 1)
            mix.inputs[2].default_value = (1, 0.045, 0.02, 1)
        color = mix.outputs[0]
    else:
        remap = node("MapRange")
        if mode == "depth":
            link(node("CameraData").outputs["View Z Depth"], remap.inputs[0])
            values = (2 * radius, 3.65 * radius, 1, 0.035)
        else:
            dot = node("VectorMath")
            dot.operation = "DOT_PRODUCT"
            link(geom.outputs["Normal"], dot.inputs[0])
            dot.inputs[1].default_value = Vector((0.35, -0.65, 1)).normalized()
            link(dot.outputs["Value"], remap.inputs[0])
            values = (-0.35, 1, 0.055, 0.86)
        for i, v in enumerate(values, 1):
            remap.inputs[i].default_value = v
        color = remap.outputs[0]
    link(color, emission.inputs["Color"])


def sources_for(target, collection):
    scene = bpy.context.scene
    if collection:
        if target != "":
            raise RequestError("Choose target or collection, not both")
        group = (
            scene.collection
            if scene.collection.name == collection
            else next(
                (
                    g
                    for g in scene.collection.children_recursive
                    if g.name == collection
                ),
                None,
            )
        )
        if group is None:
            raise RequestError(f"Unknown collection {collection!r}")
        return [obj for obj in group.all_objects if obj.type == "MESH"]
    if target == "":
        return list(bpy.context.visible_objects)
    names = [target] if isinstance(target, str) else target
    if not names:
        raise RequestError("Supply at least one target name")
    sources = []
    for name in dict.fromkeys(names):
        obj = scene.objects.get(name)
        if obj is None:
            raise RequestError(f"Unknown target {name!r}")
        if obj.type != "MESH":
            raise RequestError(f"Target {name!r} is a {obj.type}, expected MESH")
        sources.append(obj)
    return sources


def preview(mode, view, target, width, samples, collection, device, denoise):
    sheet = mode == "diagnostics" or view == "quad"
    if mode not in (*PASSES, "diagnostics", "color") or view not in (*VIEWS, "quad"):
        raise RequestError("Unknown pass or view")
    dg = bpy.context.evaluated_depsgraph_get()
    sources = sources_for(target, collection)
    ids = []

    def keep(block):
        ids.append(block)
        return block

    try:
        scene = keep(bpy.data.scenes.new("Inspection"))
        scene.world = keep(bpy.data.worlds.new("Background"))
        if bpy.app.version < (5, 0, 0):
            scene.world.use_nodes = False
            scene.world.color = (0.008, 0.012, 0.02)
        else:
            scene.world.node_tree.nodes["Background"].inputs[0].default_value = (
                0.008,
                0.012,
                0.02,
                1,
            )
        scene.view_settings.view_transform = "Standard"
        if mode == "color":
            scene.world.color = (0.25, 0.25, 0.25)
            if scene.world.use_nodes:
                scene.world.node_tree.nodes["Background"].inputs[0].default_value = (
                    0.25, 0.25, 0.25, 1
                )
            sun = keep(bpy.data.lights.new("Studio", "SUN"))
            sun.energy = 2.5
            light = keep(bpy.data.objects.new("Studio", sun))
            light.rotation_euler = Vector((-0.35, 0.65, -1)).to_track_quat("-Z", "Y").to_euler()
            scene.collection.objects.link(light)
        else:
            mat = keep(bpy.data.materials.new("Inspection"))
        points = []
        for src in sources:
            if src.type != "MESH":
                continue
            ev = src.evaluated_get(dg)
            if not ev.data.polygons:
                continue
            mesh = keep(bpy.data.meshes.new_from_object(ev))
            if mode == "color":
                for index, slot in enumerate(ev.material_slots):
                    mesh.materials[index] = slot.material
            else:
                mesh.materials.clear()
                mesh.materials.append(mat)
            obj = keep(bpy.data.objects.new("Inspection", mesh))
            scene.collection.objects.link(obj)
            # Bake the full matrix, including shear from parent transforms.
            mesh.transform(ev.matrix_world)
            points.extend(ev.matrix_world @ Vector(p) for p in ev.bound_box)
        if not points:
            raise RequestError("No mesh faces to preview")
        lo, hi = [Vector([fn(axis) for axis in zip(*points)]) for fn in (min, max)]
        center = (lo + hi) * 0.5
        radius = max((hi - lo).length * 0.5, 0.001)
        lens = keep(bpy.data.cameras.new("Inspection"))
        camera = keep(bpy.data.objects.new("Inspection", lens))
        scene.collection.objects.link(camera)
        scene.camera = camera
        lens.type = "ORTHO"
        lens.clip_start = radius * 0.001
        lens.clip_end = radius * 8
        render = scene.render
        render.engine = "CYCLES"
        scene.cycles.device = device
        scene.cycles.samples = samples
        scene.cycles.use_denoising = denoise
        if denoise:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
        render.resolution_percentage = 100
        render.resolution_x = render.resolution_y = width // 2 if sheet else width
        render.image_settings.file_format = "PNG"
        render.image_settings.compression = 5
        tiles = []
        with tempfile.TemporaryDirectory() as tmp:
            for angle in VIEWS if view == "quad" else [view]:
                direction = Vector(VIEWS[angle]).normalized()
                rotation = (-direction).to_track_quat("-Z", "Y")
                camera.location = center + direction * (3 * radius)
                camera.rotation_euler = rotation.to_euler()
                local = [rotation.inverted() @ (p - center) for p in points]
                lens.ortho_scale = max(
                    radius * 0.01, 2.2 * max(max(abs(p.x), abs(p.y)) for p in local)
                )
                for kind in PASSES if mode == "diagnostics" else [mode]:
                    if mode != "color":
                        shader(mat, kind, radius)
                    path = Path(tmp) / f"{angle}-{kind}.png"
                    render.filepath = str(path)
                    if "FINISHED" not in bpy.ops.render.render(
                        scene=scene.name, write_still=True
                    ):
                        raise RuntimeError("Diagnostic render cancelled")
                    png = base64.b64encode(path.read_bytes()).decode()
                    if not sheet:
                        return {"png": png}
                    tiles.append(
                        (angle.title() if view == "quad" else PASSES[kind], png)
                    )
        return {"tiles": tiles}
    finally:
        bpy.data.batch_remove(ids=ids)
