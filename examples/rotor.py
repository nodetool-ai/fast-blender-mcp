# SPDX-License-Identifier: GPL-2.0-or-later
"""Run via execute in a fresh factory scene. Preview with the active camera."""

from math import cos, sin, tau

from mathutils import Vector
from solids import cylinder

scene = bpy.context.scene
bpy.data.objects.remove(bpy.data.objects["Cube"], do_unlink=True)
bpy.data.objects.remove(bpy.data.objects["Light"], do_unlink=True)


def circle(radius, count):
    return [
        (radius * cos(tau * i / count), radius * sin(tau * i / count), 0)
        for i in range(count)
    ]


def finish(obj, color, metal, width):
    mat = bpy.data.materials.new(obj.name)
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = 0.29
    obj.data.materials.append(mat)
    if not width and obj.name != "Plane":
        for face in obj.data.polygons:
            face.use_smooth = False
        rounded = mat.node_tree.nodes.new("ShaderNodeBevel")
        rounded.inputs["Radius"].default_value = 0.017
        mat.node_tree.links.new(rounded.outputs["Normal"], shader.inputs["Normal"])
    if width:
        planar = obj.modifiers.new("Merge coplanar faces", "DECIMATE")
        planar.decimate_type = "DISSOLVE"
        planar.angle_limit = 0.001
        bevel = obj.modifiers.new("Edge highlights", "BEVEL")
        bevel.width = width
        bevel.segments = 3
        bevel.use_clamp_overlap = False
        bevel.harden_normals = True


def ring(name, radius, bore, height, z, color, holes=(), width=0.025):
    part = cylinder(radius, height, 128).cut(cylinder(bore, 3, 96))
    for distance, count, size in holes:
        part.cut(cylinder(size, 3, 24), circle(distance, count))
    data = part.commit(name, location=(0, 0, z))
    finish(bpy.data.objects[name], color, 0.68, 0 if holes else width)
    return data


orange = (1, 0.155, 0.012)
steel = (0.50, 0.57, 0.64)
graphite = (0.046, 0.064, 0.092)
mounts = [(1.96, 12, 0.17)]
ring("Base", 2.32, 0.74, 0.44, 0.22, graphite, mounts)
ring("Rim", 2.33, 2.24, 0.06, 0.22, orange, width=0.009)
ring("Spacer", 1.77, 0.74, 0.27, 0.72, steel, [(1.42, 36, 0.1)])
ring("Core", 1.2, 0.74, 0.72, 1.2, graphite)
result = ring("Rotor", 2.32, 0.89, 0.4, 1.77, orange, mounts + [(1.36, 24, 0.115)])
ring("Bearing", 0.86, 0.54, 0.55, 1.99, steel)
ring("Seal", 0.76, 0.59, 0.04, 2.27, graphite, width=0.008)

bpy.ops.mesh.primitive_plane_add(size=200)
finish(bpy.context.object, (0.013, 0.022, 0.038), 0.12, 0)
if bpy.app.version < (5, 0, 0):
    scene.world.use_nodes = False
    scene.world.color = (0.15, 0.15, 0.15)
else:
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (
        0.15,
        0.15,
        0.15,
        1,
    )


def aim(obj, point):
    obj.rotation_euler = (
        (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()
    )


for pos, energy, size, tint in [
    ((-3, -4, 7), 1000, 5, (1, 0.88, 0.75)),
    ((2, 4, 5), 1200, 4, (0.65, 0.8, 1)),
    ((5, -2, 3), 480, 3, (1, 0.96, 0.91)),
]:
    bpy.ops.object.light_add(type="AREA", location=pos)
    lamp = bpy.context.object
    lamp.data.energy = energy
    lamp.data.size = size
    lamp.data.color = tint
    aim(lamp, (0, 0, 1))

cam = scene.camera
cam.location = (6, -8, 8)
aim(cam, (0, 0, 1.07))
cam.data.type = "ORTHO"
cam.data.ortho_scale = 13
cam.data.shift_x = -0.235
scene.render.resolution_x = 1600
scene.render.resolution_y = 700
scene.view_settings.look = "AgX - Medium High Contrast"
