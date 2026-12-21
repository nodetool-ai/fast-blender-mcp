# SPDX-License-Identifier: GPL-2.0-or-later
"""Realistic Blender MCP evaluation tasks (assemblies, PBR materials, lighting, camera framing, .blend export)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class BlenderTask:
    id: str
    category: str
    title: str
    prompt: str
    required_objects: List[str]
    solid_objects: List[str]  # checked for watertight / manifold / positive volume
    expected_materials: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    expected_bounds: Dict[str, Tuple[Tuple[float, float, float], Tuple[float, float, float], float]] = field(
        default_factory=dict
    )  # name -> (min_xyz, max_xyz, tol)
    expected_euler: Dict[str, int] = field(default_factory=dict)
    expected_holes: Dict[str, List[Tuple[float, float]]] = field(default_factory=dict)
    require_clean_defaults: bool = True
    require_camera: bool = True
    require_lights: int = 1
    setup_code: Optional[str] = None  # optional pre-populated scene for edit tasks


def _ring_holes(radius: float, count: int) -> List[Tuple[float, float]]:
    import math
    return [
        (radius * math.cos(2 * math.pi * i / count), radius * math.sin(2 * math.pi * i / count))
        for i in range(count)
    ]


BLENDER_TASKS: List[BlenderTask] = [
    BlenderTask(
        id="machined_rotor",
        category="mechanical_assembly",
        title="Machined Rotor Assembly",
        prompt=(
            "Build a 3-part coaxial mechanical rotor assembly centered on X=0, Y=0, resting on Z=0:\n"
            "1. `Base`: dark graphite cylinder (radius 2.0, height 0.4, Z from 0.0 to 0.4) with central bore (r=0.6) "
            "and 12 bolt holes (r=0.14) on radius 1.60 starting at 0°. Material: Principled BSDF, dark graphite "
            "(base color ~ (0.06, 0.08, 0.11), metallic >= 0.5, roughness <= 0.45).\n"
            "2. `Rotor`: anodized orange cylinder (radius 2.0, height 0.4, Z from 0.6 to 1.0) with central bore (r=0.6), "
            "12 outer bolt holes (r=0.14 on R=1.60), and 24 inner holes (r=0.08 on R=1.05). Material: Principled BSDF, "
            "orange metallic (base color ~ (0.85, 0.25, 0.05), metallic >= 0.6, roughness <= 0.4).\n"
            "3. `Bearing`: brushed steel cylinder (radius 0.58, height 0.6, Z from 0.5 to 1.1) with central bore (r=0.35). "
            "Material: Principled BSDF, steel (metallic >= 0.7, roughness <= 0.4).\n"
            "Remove default `Cube` and `Light`. Add studio lighting and frame the active `Camera` cleanly on the full assembly "
            "(no clipped edges). Visually verify via preview and save the final `.blend` file."
        ),
        required_objects=["Base", "Rotor", "Bearing"],
        solid_objects=["Base", "Rotor", "Bearing"],
        expected_materials={
            "Base": {"metallic_min": 0.4, "roughness_max": 0.5},
            "Rotor": {"metallic_min": 0.5, "roughness_max": 0.45, "color_r_min": 0.5},
            "Bearing": {"metallic_min": 0.6, "roughness_max": 0.45},
        },
        expected_bounds={
            "Base": ((-2.0, -2.0, 0.0), (2.0, 2.0, 0.4), 0.08),
            "Rotor": ((-2.0, -2.0, 0.6), (2.0, 2.0, 1.0), 0.08),
            "Bearing": ((-0.58, -0.58, 0.5), (0.58, 0.58, 1.1), 0.08),
        },
        expected_euler={"Base": -24, "Rotor": -72, "Bearing": 0},
        expected_holes={
            "Rotor": [(0.0, 0.0)] + _ring_holes(1.60, 12) + _ring_holes(1.05, 24),
        },
        require_lights=2,
    ),
    BlenderTask(
        id="desk_lamp",
        category="product_prop",
        title="Articulated Studio Desk Lamp",
        prompt=(
            "Build an articulated desk lamp resting on a floor/desk plane (`Desk`, Z=0) with these named parts:\n"
            "1. `LampBase`: solid circular base (radius ~0.18, height ~0.04, resting on Z=0).\n"
            "2. `LampArm`: angled support arm rising from `LampBase` up to ~Z=0.55.\n"
            "3. `LampShade`: conical/dome shade attached to the top of `LampArm`, angled downward toward the desk.\n"
            "4. `LampBulb`: glowing bulb positioned inside `LampShade` with an emissive Principled BSDF material "
            "(Emission Strength >= 3.0) plus an actual Blender light (Spot, Area, or Point) illuminating the scene.\n"
            "Give `LampBase`, `LampArm`, and `LampShade` matte dark metallic or painted finishes, and `Desk` a warm wood/neutral finish.\n"
            "Remove default `Cube` and `Light`. Frame the active `Camera` nicely on the full lamp, visually verify via preview, and save `.blend`."
        ),
        required_objects=["Desk", "LampBase", "LampArm", "LampShade", "LampBulb"],
        solid_objects=["LampBase"],
        expected_materials={
            "LampBase": {"roughness_max": 0.8},
            "LampShade": {"roughness_max": 0.8},
            "LampBulb": {"emission_min": 2.0},
        },
        expected_bounds={
            "LampBase": ((-0.25, -0.25, -0.01), (0.25, 0.25, 0.08), 0.12),
        },
        require_lights=1,
    ),
    BlenderTask(
        id="studio_mug",
        category="product_viz",
        title="Ceramic Coffee Mug Product Shot",
        prompt=(
            "Create a studio product visualization of a ceramic coffee mug resting on a tabletop (`Table`, Z=0):\n"
            "1. `Mug`: watertight hollow ceramic mug resting at Z=0, outer radius ~0.045–0.055m (or 0.45–0.55m if scaled 10x — "
            "use exact 1.0-unit scale: outer radius 0.5, inner cavity radius 0.42, height 1.0 from Z=0.0 to Z=1.0, solid bottom thickness 0.08) "
            "with a smooth C-shaped handle on the +X side extending to X≈0.85.\n"
            "2. Assign a glossy ceramic glaze Principled BSDF material to `Mug` (roughness <= 0.25, non-metallic <= 0.1).\n"
            "3. Add 3-point studio area lighting and a clean cyclorama/table surface (`Table`).\n"
            "Remove default `Cube` and `Light`. Frame the active `Camera` cleanly on the mug, visually verify via preview, and save `.blend`."
        ),
        required_objects=["Mug", "Table"],
        solid_objects=["Mug"],
        expected_materials={
            "Mug": {"metallic_max": 0.15, "roughness_max": 0.3},
        },
        expected_bounds={
            "Mug": ((-0.55, -0.55, 0.0), (0.95, 0.55, 1.0), 0.15),
        },
        require_lights=2,
    ),
    BlenderTask(
        id="pavilion",
        category="architecture",
        title="Minimalist Architectural Pavilion",
        prompt=(
            "Model a minimalist architectural pavilion resting on ground (`Ground`, Z=0):\n"
            "1. `Plinth`: rectangular stone plinth spanning X in [-3, 3], Y in [-2, 2], Z in [0.0, 0.3].\n"
            "2. Four corner columns (`Col_FL`, `Col_FR`, `Col_BL`, `Col_BR`) standing on the plinth (Z from 0.3 to 2.7), "
            "placed symmetrically near the corners (±2.5, ±1.5).\n"
            "3. `Roof`: cantilevered flat roof slab spanning X in [-3.4, 3.4], Y in [-2.4, 2.4], Z in [2.7, 3.05].\n"
            "4. `Bench`: wooden bench centered inside the pavilion resting on the plinth (Z from 0.3 to 0.75).\n"
            "Assign distinct Principled BSDF materials (stone/concrete for `Plinth`/`Roof`, dark metal or stone for columns, warm wood for `Bench`).\n"
            "Remove default `Cube` and `Light`. Add daylight lighting (Sun + sky/fill), frame an exterior 3/4 `Camera` view, preview, and save `.blend`."
        ),
        required_objects=["Plinth", "Roof", "Bench", "Col_FL", "Col_FR", "Col_BL", "Col_BR"],
        solid_objects=["Plinth", "Roof", "Bench"],
        expected_bounds={
            "Plinth": ((-3.0, -2.0, 0.0), (3.0, 2.0, 0.3), 0.1),
            "Roof": ((-3.4, -2.4, 2.7), (3.4, 2.4, 3.05), 0.15),
        },
        require_lights=1,
    ),
    BlenderTask(
        id="bracket_kit",
        category="cad_assembly",
        title="Drilled L-Bracket with Aligned Hex Bolts",
        prompt=(
            "Build a 3-part CAD assembly centered near the origin:\n"
            "1. `Bracket`: watertight solid L-bracket occupying X in [-1.0, 1.0], Y in [-0.5, 0.5], Z in [-1.0, 1.0] — "
            "horizontal plate (Z in [-1.0, -0.6]) unioned with vertical wall (X in [-1.0, -0.6]), with two circular through-holes "
            "of radius 0.20: one along Z at (0.4, 0.0) and one along X at (y=0.0, z=0.4). Brushed aluminum material (metallic >= 0.7).\n"
            "2. `Bolt_Z`: hex-head bolt aligned coaxially with the Z hole at (0.4, 0.0), positioned just above the plate (exploded view, Z in [-0.45, 0.2]).\n"
            "3. `Bolt_X`: hex-head bolt aligned coaxially with the X hole at (y=0.0, z=0.4), positioned just in front of the wall (exploded view, X in [-0.45, 0.2]).\n"
            "Give the bolts a dark blackened steel finish (metallic >= 0.7). Remove default `Cube` and `Light`, add studio lighting, "
            "frame the `Camera`, verify via preview, and save `.blend`."
        ),
        required_objects=["Bracket", "Bolt_Z", "Bolt_X"],
        solid_objects=["Bracket", "Bolt_Z", "Bolt_X"],
        expected_materials={
            "Bracket": {"metallic_min": 0.6},
            "Bolt_Z": {"metallic_min": 0.6},
            "Bolt_X": {"metallic_min": 0.6},
        },
        expected_bounds={
            "Bracket": ((-1.0, -0.5, -1.0), (1.0, 0.5, 1.0), 0.08),
        },
        expected_euler={"Bracket": -2},
        require_lights=1,
    ),
    BlenderTask(
        id="iterative_scene_edit",
        category="scene_editing",
        title="Targeted Edit of Existing Scene",
        setup_code="""
import bpy
bpy.ops.wm.read_factory_settings(use_empty=False)
bpy.data.objects.remove(bpy.data.objects["Cube"], do_unlink=True)
bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, 0))
bpy.context.active_object.name = "Floor"
bpy.ops.mesh.primitive_cube_add(size=1.2, location=(-1.5, 0, 0.6))
bpy.context.active_object.name = "KeepBlock"
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.6, location=(1.5, 0, 0.6))
bpy.context.active_object.name = "HeroOrb"
""",
        prompt=(
            "The scene already contains `Floor`, `KeepBlock`, `HeroOrb`, `Light`, and `Camera`. Perform these exact edits:\n"
            "1. Keep `Floor` and `KeepBlock` at their existing positions, and assign `KeepBlock` a matte slate material (roughness >= 0.6).\n"
            "2. Modify `HeroOrb`: scale it to radius ~0.85 resting cleanly on `Floor` (Z center ~0.85), add smooth shading, "
            "and assign a glossy gold metallic Principled BSDF material (base color ~ (0.95, 0.72, 0.2), metallic >= 0.85, roughness <= 0.2).\n"
            "3. Add a new `Pedestal` cylinder (radius 1.0, height 0.25, centered at (1.5, 0, 0.125)) and place `HeroOrb` resting on top of `Pedestal` "
            "(so `HeroOrb` spans Z from ~0.25 to ~1.95).\n"
            "4. Replace the default `Light` with 2+ area lights, frame `Camera` nicely on both `KeepBlock` and the `Pedestal`+`HeroOrb`, "
            "visually verify via preview, and save `.blend`."
        ),
        required_objects=["Floor", "KeepBlock", "HeroOrb", "Pedestal"],
        solid_objects=["KeepBlock", "HeroOrb", "Pedestal"],
        expected_materials={
            "KeepBlock": {"roughness_min": 0.5},
            "HeroOrb": {"metallic_min": 0.8, "roughness_max": 0.25, "color_r_min": 0.7},
        },
        expected_bounds={
            "KeepBlock": ((-2.1, -0.6, 0.0), (-0.9, 0.6, 1.2), 0.1),
            "Pedestal": ((0.5, -1.0, 0.0), (2.5, 1.0, 0.25), 0.1),
            "HeroOrb": ((0.6, -0.9, 0.2), (2.4, 0.9, 2.0), 0.18),
        },
        require_clean_defaults=True,
        require_lights=2,
    ),
]

TASK_BY_ID: Dict[str, BlenderTask] = {t.id: t for t in BLENDER_TASKS}
