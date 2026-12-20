# SPDX-License-Identifier: GPL-2.0-or-later
"""Run inside a fresh Blender worker via render_check.py."""

from math import cos, sin, tau

import bmesh
import solids
from mathutils import Vector

scene = bpy.context.scene
bpy.data.objects.remove(bpy.data.objects["Cube"], do_unlink=True)
scene.render.resolution_x = 512
scene.render.resolution_y = 384
scene.render.film_transparent = True
scene.render.image_settings.color_mode = "RGBA"
scene.render.image_settings.color_depth = "8"
if bpy.app.version < (5, 0, 0):
    scene.world.use_nodes = False
    scene.world.color = (0.32, 0.41, 0.55)
else:
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (
        0.32,
        0.41,
        0.55,
        1,
    )
scene.cycles.seed = 123
scene.cycles.max_bounces = 2
scene.view_settings.look = "AgX - Medium High Contrast"
lamp = bpy.data.objects["Light"]
lamp.data.type = "SUN"
lamp.data.energy = 4
lamp.data.angle = 0.05
lamp.rotation_euler = Vector((0.55, 0.6, -1)).to_track_quat("-Z", "Y").to_euler()
mat = bpy.data.materials.new("Copper")
if bpy.app.version < (5, 0, 0):
    mat.use_nodes = True
bsdf = mat.node_tree.nodes.get("Principled BSDF")
bsdf.inputs["Base Color"].default_value = (1, 0.225, 0.035, 1)
bsdf.inputs["Metallic"].default_value = 0.27
bsdf.inputs["Roughness"].default_value = 0.37


def ring(radius, count):
    return [
        (radius * cos(tau * i / count), radius * sin(tau * i / count), 0)
        for i in range(count)
    ]


def frame(name, top):
    cam = scene.camera
    cam.data.type = "ORTHO"
    cam.location = (0, 0, 20) if top else (7, -16, 15)
    cam.rotation_euler = (-cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = (
        15
        if name == "plate100_batch"
        else (14.5 if top and name == "flange72_batch" else 13.5)
    )


class Native:
    """Combine all disjoint tools into a single operand for one Boolean."""

    def __init__(self, points, height):
        self.points = points
        self.height = height
        self.cuts = []

    def cut(self, tool, at=((0, 0, 0),)):
        self.cuts.extend((tool, p) for p in at)
        return self

    def append(self, verts, faces, point):
        x, y, z = point
        k, n = len(verts), len(self.points)
        verts.extend(
            (x + a, y + b, z + t * self.height)
            for t in (-0.5, 0.5)
            for a, b in self.points
        )
        faces.extend([tuple(reversed(range(k, k + n))), tuple(range(k + n, k + 2 * n))])
        for i in range(n):
            a, b = k + i, k + (i + 1) % n
            faces.append((a, b, b + n, a + n))

    def bake(self, solver):
        operands = []
        try:
            for parts in ([(self, (0, 0, 0))], self.cuts):
                verts, faces = [], []
                for part, position in parts:
                    part.append(verts, faces, position)
                mesh = bpy.data.meshes.new("Operand")
                mesh.from_pydata(verts, [], faces)
                obj = bpy.data.objects.new("Operand", mesh)
                scene.collection.objects.link(obj)
                operands.append(obj)
            base, cutter = operands
            mod = base.modifiers.new("Batch", "BOOLEAN")
            mod.operation = "DIFFERENCE"
            mod.solver = solver
            mod.object = cutter
            graph = bpy.context.evaluated_depsgraph_get()
            mesh = bpy.data.meshes.new_from_object(base.evaluated_get(graph))
            obj = bpy.data.objects.new("Part", mesh)
            scene.collection.objects.link(obj)
            return obj
        finally:
            for obj in operands:
                remove(obj)


def remove(obj):
    mesh = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.meshes.remove(mesh)


def box(x, y, z):
    return Native(
        [(-x / 2, -y / 2), (x / 2, -y / 2), (x / 2, y / 2), (-x / 2, y / 2)], z
    )


def cylinder(r, h, n=32):
    return Native([(x, y) for x, y, _ in ring(r, n)], h)


def build(expr, solver):
    if "Part" in scene.objects:
        remove(scene.objects["Part"])
    if solver == "auto":
        part = eval(expr, dict(box=solids.box, cylinder=solids.cylinder, ring=ring))
        part.commit("Part")
        obj = scene.objects["Part"]
    else:
        obj = eval(expr, globals()).bake(solver)
    # Evaluated Boolean meshes can carry an empty material slot in Blender 5.
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    mesh = obj.data
    mesh.polygons.foreach_set("use_smooth", [False] * len(mesh.polygons))
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        return dict(
            volume=bm.calc_volume(signed=True),
            euler=len(bm.verts) - len(bm.edges) + len(bm.faces),
            bad_edges=sum(not (e.is_contiguous and e.is_manifold) for e in bm.edges),
        )
    finally:
        bm.free()
