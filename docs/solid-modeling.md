# Accelerated solid modeling

[Back to the README](../README.md)

In execute, request a batch explicitly. Existing bpy scripts are unaffected.

```python
from solids import box, cylinder
plate = box(10, 10, .5)
plate.cut(cylinder(.15, 1), [(i%10-4.5, i//10-4.5, 0) for i in range(100)])
result = plate.commit("Plate")
```

Centered Z-aligned prisms accumulate translated cuts until commit. If all
cutters span the full thickness, subtract cross sections and extrude once.
Otherwise batch all differences in Manifold 3D. Set force_3d=True on commit
to disable the optimization. Each commit creates a new editable triangle mesh
using bulk arrays and checks oriented edges and volume after conversion.
The Python recipe remains in memory only. Saved projects contain baked meshes,
without a parametric modifier stack. Arbitrary meshes and angled cuts are
outside this API. Use regular bpy for those.

<details>
<summary>Automatic installation, offline use and overrides</summary>

On first use, the Blender worker asks uv to install the prebuilt
`manifold3d==3.5.2` wheel for Blender's embedded Python into a per-user
cache. Blender's installation and the server environment stay unchanged.
The cache key includes the Python ABI, platform, architecture and Manifold
version. Subsequent sessions can reuse it offline. Initial download time
is excluded from the warm benchmarks.

The first import requires uv and a compatible wheel from your configured
index or uv cache. If unavailable, the import fails and ordinary bpy calls
remain usable. Set `BLENDER_SOLIDS_AUTO=0` to skip automatic setup and
use Blender's Python import path. An explicit `BLENDER_SOLIDS_PATH`
takes priority and should point to a compatible preinstalled wheel directory.

</details>

## Turning, bending and joining

```python
from solids import box, cylinder, revolve, tube

body = revolve([(0, 0), (1, 0), (0.7, 2), (0, 2)])
handle = tube([(0.6, 0, 1.6), (1.5, 0, 1.6), (1.5, 0, 0.4), (0.8, 0, 0.4)], 0.12)
result = body.join(handle).commit("Vessel")
drill = cylinder(0.2, 4).rotate((30, 0, 0))
box(3, 3, 1).cut(drill).commit("Angled", location=(4, 0, 0))
```

`revolve` takes a polygon of (radius, z) points around Z. `tube` makes a solid round stroke along XYZ points with round joints and ends. Rotation takes XYZ degrees around the origin. Chain the returned solids for 3D operations. For closed operands in Blender's Boolean modifier, try the MANIFOLD solver if EXACT leaves open edges. Verify the evaluated result with `inspect_scene`.
