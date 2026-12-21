# SPDX-License-Identifier: GPL-2.0-or-later
"""Independent Blender 5.x scene verifier for realistic Blender MCP evals.

Scores a saved `.blend` file across 5 axes (total 0..100):
  1. Scene hygiene (20 pts): required objects, clean defaults, active camera, lights
  2. Geometry & topology (25 pts): watertightness, manifoldness, winding, bounds, Euler/holes
  3. Materials & shading (20 pts): Principled BSDF materials & PBR parameter checks
  4. Visual framing & lighting (20 pts): headless Cycles render from agent's active camera
     checking non-blank exposure, contrast, and hero-object visibility inside the frame
  5. Editable .blend integrity (15 pts): clean open in fresh Blender, file size > 0
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List

from scenes import BlenderTask


@dataclass
class SceneScore:
    task_id: str
    passed: bool
    total_score: float
    hygiene_score: float
    geometry_score: float
    material_score: float
    visual_score: float
    blend_score: float
    issues: List[str]
    details: Dict[str, Any]
    render_path: str = ""


BLENDER_INSPECT_SCRIPT = r"""
import json, math, sys
import bmesh, bpy
from mathutils import Vector

spec = json.loads(sys.argv[-3])
blend_path = sys.argv[-2]
render_path = sys.argv[-1]

bpy.ops.wm.open_mainfile(filepath=blend_path)
scene = bpy.context.scene
depsgraph = bpy.context.evaluated_depsgraph_get()

objs = {o.name: o for o in bpy.data.objects}
lights = [o for o in bpy.data.objects if o.type == "LIGHT"]

out = {
    "blend_bytes": __import__("pathlib").Path(blend_path).stat().st_size,
    "object_names": sorted(objs.keys()),
    "has_camera": scene.camera is not None,
    "light_count": len(lights),
    "cube_present": "Cube" in objs,
    "default_light_present": "Light" in objs,
    "meshes": {},
    "materials": {},
    "holes": {},
    "render_stats": None,
}

for name in set(spec["required_objects"] + spec["solid_objects"] + list(spec["expected_bounds"].keys()) + list(spec["expected_materials"].keys())):
    obj = objs.get(name)
    if obj is None or obj.type != "MESH":
        continue
    eval_obj = obj.evaluated_get(depsgraph)
    mesh = eval_obj.to_mesh()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.transform(obj.matrix_world)

    verts = len(bm.verts)
    edges = len(bm.edges)
    faces = len(bm.faces)
    euler = verts - edges + faces
    boundary = sum(1 for e in bm.edges if len(e.link_faces) == 1)
    non_manifold = sum(1 for e in bm.edges if not e.is_manifold)
    bad_winding = sum(1 for e in bm.edges if len(e.link_faces) == 2 and not e.is_contiguous)

    if verts > 0:
        xs = [v.co.x for v in bm.verts]
        ys = [v.co.y for v in bm.verts]
        zs = [v.co.z for v in bm.verts]
        bmin = [round(min(xs), 5), round(min(ys), 5), round(min(zs), 5)]
        bmax = [round(max(xs), 5), round(max(ys), 5), round(max(zs), 5)]
    else:
        bmin = [0, 0, 0]
        bmax = [0, 0, 0]

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    vol = bm.calc_volume(signed=True) if len(bm.faces) > 0 else 0.0

    out["meshes"][name] = {
        "verts": verts,
        "edges": edges,
        "faces": faces,
        "euler": euler,
        "boundary_edges": boundary,
        "non_manifold_edges": non_manifold,
        "inconsistent_winding_edges": bad_winding,
        "volume": round(vol, 6),
        "bbox_min": bmin,
        "bbox_max": bmax,
    }

    # Hole raycasts if requested
    if name in spec["expected_holes"]:
        inv_mw = obj.matrix_world.inverted()
        z_top = bmax[2] + 1.0
        clear = 0
        total = len(spec["expected_holes"][name])
        for hx, hy in spec["expected_holes"][name]:
            orig = inv_mw @ Vector((hx, hy, z_top))
            direction = (inv_mw.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
            hit, _, _, _ = eval_obj.ray_cast(orig, direction)
            if not hit:
                clear += 1
        out["holes"][name] = {"clear": clear, "total": total}

    # Material info
    if obj.data.materials and obj.data.materials[0] is not None:
        mat = obj.data.materials[0]
        bsdf = None
        if mat.node_tree:
            for node in mat.node_tree.nodes:
                if node.type == "BSDF_PRINCIPLED":
                    bsdf = node
                    break
        if bsdf:
            bc = list(bsdf.inputs["Base Color"].default_value)
            em_str = bsdf.inputs["Emission Strength"].default_value if "Emission Strength" in bsdf.inputs else 0.0
            out["materials"][name] = {
                "mat_name": mat.name,
                "base_color": [round(x, 4) for x in bc],
                "metallic": round(float(bsdf.inputs["Metallic"].default_value), 4),
                "roughness": round(float(bsdf.inputs["Roughness"].default_value), 4),
                "emission_strength": round(float(em_str), 4),
            }
        else:
            out["materials"][name] = {"mat_name": mat.name, "principled": False}

    bm.free()
    eval_obj.to_mesh_clear()

# Render from agent's active camera and check exposure/framing
if scene.camera is not None:
    # Check how many hero object bbox corners project inside NDC [0,1]x[0,1]
    from bpy_extras.object_utils import world_to_camera_view
    cam = scene.camera
    in_frame = 0
    total_corners = 0
    for name in spec["required_objects"]:
        if name in ("Floor", "Table", "Desk", "Ground"):
            continue
        m = out["meshes"].get(name)
        if not m:
            continue
        lo, hi = m["bbox_min"], m["bbox_max"]
        for x in (lo[0], hi[0]):
            for y in (lo[1], hi[1]):
                for z in (lo[2], hi[2]):
                    co = world_to_camera_view(scene, cam, Vector((x, y, z)))
                    total_corners += 1
                    if 0.0 <= co.x <= 1.0 and 0.0 <= co.y <= 1.0 and co.z > 0.0:
                        in_frame += 1

    r = scene.render
    r.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 8
    scene.cycles.use_denoising = True
    r.resolution_x = 512
    r.resolution_y = 384
    r.resolution_percentage = 100
    r.filepath = render_path
    r.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True)

    img = bpy.data.images.load(render_path)
    px = list(img.pixels)
    # RGBA stride 4
    lums = [0.2126 * px[i] + 0.7152 * px[i + 1] + 0.0722 * px[i + 2] for i in range(0, len(px), 4)]
    mean_lum = sum(lums) / max(1, len(lums))
    var_lum = sum((x - mean_lum) ** 2 for x in lums) / max(1, len(lums))
    std_lum = math.sqrt(var_lum)
    out["render_stats"] = {
        "corners_in_frame": in_frame,
        "total_corners": total_corners,
        "framing_ratio": round(in_frame / max(1, total_corners), 4),
        "mean_luma": round(mean_lum, 4),
        "std_luma": round(std_lum, 4),
    }

print("SCENE_VERIFY_JSON:" + json.dumps(out))
"""


def verify_blend_scene(task: BlenderTask, blend_path: Path, render_out: Path | None = None) -> SceneScore:
    issues: List[str] = []
    if not blend_path.exists() or blend_path.stat().st_size == 0:
        return SceneScore(
            task_id=task.id,
            passed=False,
            total_score=0.0,
            hygiene_score=0.0,
            geometry_score=0.0,
            material_score=0.0,
            visual_score=0.0,
            blend_score=0.0,
            issues=[f"Missing or empty .blend file: {blend_path}"],
            details={},
        )

    spec = {
        "required_objects": task.required_objects,
        "solid_objects": task.solid_objects,
        "expected_bounds": task.expected_bounds,
        "expected_materials": task.expected_materials,
        "expected_holes": task.expected_holes,
    }

    with tempfile.TemporaryDirectory(prefix=f"vscene_{task.id}_") as td:
        script_path = Path(td) / "inspect_scene.py"
        script_path.write_text(BLENDER_INSPECT_SCRIPT)
        rpath = render_out if render_out is not None else Path(td) / f"{task.id}_verify.png"
        rpath.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [
                "blender",
                "-b",
                "--factory-startup",
                "--python",
                str(script_path),
                "--",
                json.dumps(spec),
                str(blend_path),
                str(rpath),
            ],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if proc.returncode != 0:
            return SceneScore(
                task_id=task.id,
                passed=False,
                total_score=0.0,
                hygiene_score=0.0,
                geometry_score=0.0,
                material_score=0.0,
                visual_score=0.0,
                blend_score=0.0,
                issues=[f"Blender failed to open .blend (rc={proc.returncode}): {proc.stderr[-300:]}"],
                details={},
            )
        vline = next(
            (l for l in proc.stdout.splitlines() if l.startswith("SCENE_VERIFY_JSON:")),
            None,
        )
        if vline is None:
            return SceneScore(
                task_id=task.id,
                passed=False,
                total_score=0.0,
                hygiene_score=0.0,
                geometry_score=0.0,
                material_score=0.0,
                visual_score=0.0,
                blend_score=0.0,
                issues=["Verifier produced no JSON output"],
                details={},
            )
        data = json.loads(vline.split("SCENE_VERIFY_JSON:", 1)[1])

    # 1. Editable .blend integrity (15 pts)
    blend_score = 15.0 if data.get("blend_bytes", 0) > 1000 else 0.0

    # 2. Scene hygiene (20 pts)
    hygiene_checks = 0
    hygiene_ok = 0
    present = set(data["object_names"])
    for req in task.required_objects:
        hygiene_checks += 1
        if req in present:
            hygiene_ok += 1
        else:
            issues.append(f"Missing required object: {req}")
    if task.require_clean_defaults:
        hygiene_checks += 2
        if not data["cube_present"]:
            hygiene_ok += 1
        else:
            issues.append("Default Cube was not removed")
        if not data["default_light_present"]:
            hygiene_ok += 1
        else:
            issues.append("Default Light was not removed")
    if task.require_camera:
        hygiene_checks += 1
        if data["has_camera"]:
            hygiene_ok += 1
        else:
            issues.append("No active Camera")
    if task.require_lights > 0:
        hygiene_checks += 1
        if data["light_count"] >= task.require_lights:
            hygiene_ok += 1
        else:
            issues.append(f"Expected >= {task.require_lights} lights, found {data['light_count']}")
    hygiene_score = round(20.0 * hygiene_ok / max(1, hygiene_checks), 2)

    # 3. Geometry & topology (25 pts)
    geo_checks = 0
    geo_ok = 0
    for name in task.solid_objects:
        geo_checks += 1
        m = data["meshes"].get(name)
        if m and m["boundary_edges"] == 0 and m["non_manifold_edges"] == 0 and m["inconsistent_winding_edges"] == 0 and m["volume"] > 0:
            geo_ok += 1
        else:
            issues.append(f"Topology issue on {name}: {m}")
    for name, (exp_min, exp_max, tol) in task.expected_bounds.items():
        geo_checks += 1
        m = data["meshes"].get(name)
        if m:
            err = max(
                max(abs(m["bbox_min"][i] - exp_min[i]) for i in range(3)),
                max(abs(m["bbox_max"][i] - exp_max[i]) for i in range(3)),
            )
            if err <= tol:
                geo_ok += 1
            else:
                issues.append(f"BBox error on {name}: max_err={err:.3f} > tol={tol} (got {m['bbox_min']}..{m['bbox_max']})")
        else:
            issues.append(f"Missing mesh for bounds check: {name}")
    for name, exp_euler in task.expected_euler.items():
        geo_checks += 1
        m = data["meshes"].get(name)
        if m and m["euler"] == exp_euler:
            geo_ok += 1
        else:
            issues.append(f"Euler mismatch on {name}: got {m['euler'] if m else None}, expected {exp_euler}")
    for name in task.expected_holes:
        geo_checks += 1
        h = data["holes"].get(name)
        if h and h["clear"] == h["total"]:
            geo_ok += 1
        else:
            issues.append(f"Hole raycast check on {name}: {h}")
    geometry_score = round(25.0 * geo_ok / max(1, geo_checks), 2)

    # 4. Materials & shading (20 pts)
    mat_checks = 0
    mat_ok = 0
    for name, rules in task.expected_materials.items():
        mat_checks += 1
        mi = data["materials"].get(name)
        if not mi or mi.get("principled") is False:
            issues.append(f"Missing Principled BSDF material on {name}")
            continue
        ok = True
        if "metallic_min" in rules and mi["metallic"] < rules["metallic_min"]:
            ok = False
        if "metallic_max" in rules and mi["metallic"] > rules["metallic_max"]:
            ok = False
        if "roughness_min" in rules and mi["roughness"] < rules["roughness_min"]:
            ok = False
        if "roughness_max" in rules and mi["roughness"] > rules["roughness_max"]:
            ok = False
        if "emission_min" in rules and mi["emission_strength"] < rules["emission_min"]:
            ok = False
        if "color_r_min" in rules and mi["base_color"][0] < rules["color_r_min"]:
            ok = False
        if ok:
            mat_ok += 1
        else:
            issues.append(f"Material {name} failed PBR check ({mi} vs {rules})")
    material_score = round(20.0 * mat_ok / max(1, mat_checks), 2) if mat_checks else 20.0

    # 5. Visual framing & lighting (20 pts)
    rs = data.get("render_stats")
    visual_score = 0.0
    if rs:
        # 10 pts for hero framing (>= 85% of hero bbox corners inside frame)
        fr = rs["framing_ratio"]
        visual_score += 10.0 * min(1.0, fr / 0.85)
        if fr < 0.85:
            issues.append(f"Hero object clipped by camera frame (framing_ratio={fr:.2f})")
        # 10 pts for non-blank lighting/exposure (mean luma in [0.02, 0.95] and std_luma >= 0.03)
        if 0.02 <= rs["mean_luma"] <= 0.95 and rs["std_luma"] >= 0.03:
            visual_score += 10.0
        else:
            issues.append(f"Render exposure/contrast issue (mean_luma={rs['mean_luma']}, std_luma={rs['std_luma']})")
    else:
        issues.append("No active camera for visual render check")
    visual_score = round(visual_score, 2)

    total = round(blend_score + hygiene_score + geometry_score + material_score + visual_score, 2)
    passed = total >= 85.0 and geometry_score >= 20.0 and hygiene_score >= 16.0

    return SceneScore(
        task_id=task.id,
        passed=passed,
        total_score=total,
        hygiene_score=hygiene_score,
        geometry_score=geometry_score,
        material_score=material_score,
        visual_score=visual_score,
        blend_score=blend_score,
        issues=issues,
        details=data,
        render_path=str(render_out) if render_out else "",
    )
