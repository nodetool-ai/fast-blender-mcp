# SPDX-License-Identifier: GPL-2.0-or-later
"""Deferred Z-aligned solid cuts. Loaded only when requested."""

import math

import bmesh
import bpy
import numpy as np

from optimizer import load_manifold

m = load_manifold()


def positive(*values):
    if not all(math.isfinite(x) and x > 0 for x in values):
        raise ValueError("Expected finite positive dimensions")


class Solid:
    def __init__(self, body):
        self.body = body

    def build(self, force_3d=False):
        return self.body, "3d"

    def rotate(self, degrees):
        return Solid(self.build()[0].rotate(degrees))

    def _combine(self, tool, at, operation):
        cutter = tool.build()[0]
        parts = [self.build()[0]]
        for point in at:
            if len(point) != 3 or not all(map(math.isfinite, point)):
                raise ValueError("Invalid translation")
            parts.append(cutter.translate(point))
        return Solid(m.Manifold.batch_boolean(parts, operation))

    def join(self, tool, at=((0, 0, 0),)):
        return self._combine(tool, at, m.OpType.Add)

    def cut(self, tool, at=((0, 0, 0),)):
        return self._combine(tool, at, m.OpType.Subtract)

    def commit(self, name, force_3d=False, location=(0, 0, 0)):
        solid, route = self.build(force_3d)
        if solid.status() != m.Error.NoError or solid.is_empty():
            raise ValueError("Empty or invalid solid")
        data = solid.to_mesh()
        verts = np.ascontiguousarray(data.vert_properties[:, :3], dtype=np.float32)
        faces = np.ascontiguousarray(data.tri_verts, dtype=np.int32)
        mesh = bpy.data.meshes.new(name)
        bm = bmesh.new()
        obj = None
        try:
            mesh.vertices.add(len(verts))
            mesh.vertices.foreach_set("co", verts.ravel())
            mesh.loops.add(faces.size)
            mesh.loops.foreach_set("vertex_index", faces.ravel())
            mesh.polygons.add(len(faces))
            mesh.polygons.foreach_set(
                "loop_start", np.arange(0, faces.size, 3, dtype=np.int32)
            )
            # New mesh faces can default to smooth shading across CAD edges.
            mesh.polygons.foreach_set(
                "use_smooth", np.zeros(len(faces), dtype=np.bool_)
            )
            mesh.update(calc_edges=True)
            bm.from_mesh(mesh)
            volume = bm.calc_volume(signed=True)
            boundary_edges = 0
            non_manifold_edges = 0
            inconsistent_winding_edges = 0
            for e in bm.edges:
                n_faces = len(e.link_faces)
                if n_faces == 1:
                    boundary_edges += 1
                if not e.is_manifold:
                    non_manifold_edges += 1
                if n_faces == 2 and not e.is_contiguous:
                    inconsistent_winding_edges += 1
            if (
                non_manifold_edges
                or inconsistent_winding_edges
                or not math.isclose(volume, solid.volume(), rel_tol=1e-5)
            ):
                raise ValueError("Blender mesh conversion failed validation")
            lo = verts.min(axis=0).astype(float)
            hi = verts.max(axis=0).astype(float)
            obj = bpy.data.objects.new(name, mesh)
            obj.location = location
            bpy.context.scene.collection.objects.link(obj)
            loc = np.asarray(obj.location, dtype=float)
            return dict(
                name=obj.name,
                route=route,
                volume=volume,
                triangles=len(faces),
                euler=len(bm.verts) - len(bm.edges) + len(bm.faces),
                dims=(hi - lo).tolist(),
                center=((lo + hi) * 0.5 + loc).tolist(),
                boundary_edges=boundary_edges,
                non_manifold_edges=non_manifold_edges,
                inconsistent_winding_edges=inconsistent_winding_edges,
            )
        except Exception:
            if obj is not None:
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)
            raise
        finally:
            bm.free()


class Prism(Solid):
    def __init__(self, profile, height):
        positive(height)
        self.profile, self.height = profile, height
        self.cuts = []

    def cut(self, tool, at=((0, 0, 0),)):
        if not isinstance(tool, Prism):
            return super().cut(tool, at)
        if tool.cuts or tool is self:
            raise ValueError("Expected an uncut primitive tool")
        for point in at:
            x, y, z = point
            if not all(map(math.isfinite, point)):
                raise ValueError("Invalid translation")
            self.cuts.append((tool.profile, tool.height, x, y, z))
        return self

    def build(self, force_3d=False):
        h = self.height
        if not force_3d and all(
            depth >= h + 2 * abs(z) for _, depth, x, y, z in self.cuts
        ):
            # For constant cross sections the difference commutes with extrusion.
            sections = [self.profile] + [
                p.translate((x, y)) for p, _, x, y, _ in self.cuts
            ]
            profile = m.CrossSection.batch_boolean(sections, m.OpType.Subtract)
            return profile.extrude(h).translate((0, 0, -h / 2)), "profile"
        base = self.profile.extrude(h).translate((0, 0, -h / 2))
        cache = {}
        operands = [base]
        for p, d, x, y, z in self.cuts:
            key = (id(p), d)
            if key not in cache:
                cache[key] = p.extrude(d)
            operands.append(cache[key].translate((x, y, z - d / 2)))
        return m.Manifold.batch_boolean(operands, m.OpType.Subtract), "3d"


def box(x, y, z):
    positive(x, y, z)
    return Prism(m.CrossSection.square((x, y), True), z)


def cylinder(radius, height, segments=32):
    positive(radius, height)
    if not isinstance(segments, int) or segments < 3:
        raise ValueError("Expected at least three segments")
    return Prism(m.CrossSection.circle(radius, segments), height)

def revolve(profile, segments=48):
    """Turn a polygon of (radius, z) points around the Z axis."""
    points = np.asarray(profile, dtype=float)
    if (points.ndim != 2 or points.shape[1] != 2 or len(points) < 3
            or not np.isfinite(points).all() or (points[:, 0] < 0).any()):
        raise ValueError("Expected finite (radius, z) pairs with nonnegative radii")
    if not isinstance(segments, int) or segments < 3:
        raise ValueError("Expected at least three segments")
    section = m.CrossSection([points], m.FillRule.EvenOdd)
    return Solid(m.Manifold.revolve(section, segments))


def tube(path, radius, segments=24):
    """Solid round stroke with spherical ends and bends."""
    positive(radius)
    if not isinstance(segments, int) or segments < 4:
        raise ValueError("Expected at least four segments")
    points = np.asarray(path, dtype=float)
    if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 2
            or not np.isfinite(points).all()):
        raise ValueError("Expected at least two finite XYZ points")
    ball = m.Manifold.sphere(radius, segments)
    parts = [ball.translate(point) for point in points]
    for start, end in zip(points, points[1:]):
        x, y, z = end - start
        length = math.hypot(x, y, z)
        positive(length)
        tilt = math.degrees(math.atan2(math.hypot(x, y), z))
        heading = math.degrees(math.atan2(y, x))
        rod = m.Manifold.cylinder(length, radius, radius, segments)
        parts.append(rod.rotate((0, tilt, heading)).translate(start))
    return Solid(m.Manifold.batch_boolean(parts, m.OpType.Add))
