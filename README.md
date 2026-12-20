# Fast Blender MCP

Run Blender in a persistent background process with four tools. Use
`execute` for Python batches, `inspect_scene` for scene and topology checks,
`preview` for camera renders and diagnostic sheets, and `save_blend` for
editable projects. No add-on or custom Blender build is required.

## Quick start

Install Blender and uv, then launch the stdio server with one command.

```sh
uvx --from git+https://github.com/nodetool-ai/fast-blender-mcp.git fast-blender-mcp
```

For an MCP client, use the equivalent configuration below.
Only connect trusted agents. The server allows unrestricted Python execution.

```json
{"mcpServers":{"blender":{
  "command":"uvx",
  "args":["--from","git+https://github.com/nodetool-ai/fast-blender-mcp.git","fast-blender-mcp"]
}}}
```

The launcher searches PATH and common macOS and Windows install locations.
Set `BLENDER` to an absolute executable path to override discovery. Set
`BLENDER_OUTPUT` to an existing directory for saves (default working directory).
The first import of `solids` automatically installs the optimizer via uv. See [accelerated solid modeling](#accelerated-solid-modeling).

For a local install and tests, run these commands from the repository root.
The benchmarks also require Blender on PATH or an explicit BLENDER setting.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
python tests/test_optimizer.py
python tests/test_diagnostics.py
python benchmarks/bench.py
```

## Benchmark snapshot

Linux x86-64, Blender 4.3.2, external Python 3.12. Warm median MCP calls
took 1.02 ms for a transform edit, 0.97 ms for inspection and 28 ms for a
384 px camera preview. A 768 px four-pass sheet took 158 ms. The first
inspection including Blender startup took 1.35 s.

| Selected CSG workload | Sculta 0.4.7 (ms) | Fast Blender MCP with Manifold (ms) |
| --- | ---: | ---: |
| Slots and bores | 23.88 | 10.07 |
| Plate with 20 holes | 36.60 | 7.38 |
| Plate with 100 holes | 151.03 | 23.90 |
| Flange with 72 holes | 135.36 | 24.11 |

These medians cover four matching workloads using explicit optimized
recipes. They do not predict arbitrary Blender script performance.
[Scripts and raw timings](benchmarks/) include the forced 3D baseline.
All timings exclude model inference.

## Session behavior

**Only use with trusted scripts in an isolated environment.** execute runs arbitrary
Python with the worker's permissions, including file and network access. The output
folder and autoexec flag do not sandbox scripts. No timeout or rollback. Terminating
the server loses unsaved edits. A hung script may require killing Blender.

The first tool starts one background process with factory defaults. Requests run
serially on Blender's main thread. Batch edits in execute, use bpy.data where
possible and assign JSON-compatible data to result. Python variables persist.
An example script for execute is

```python
hero = bpy.data.objects["Cube"]
hero.modifiers.new("Round", "BEVEL").width = 0.16
result = {"name": hero.name}
```

Call preview for a PNG of the active camera. Then execute
`hero.location.x += 1`, inspect_scene with name Cube and save_blend with
filename hero.blend. Existing files are refused. Each accepted execution
attempt advances revision, including errors. Pass revision to reject stale
edits. Inspect reports local transforms. Preview uses one Cycles CPU sample
at width 384 by default and temporarily changes render settings. Complex
scenes, compositing and handlers can add substantial latency or side effects.

`benchmarks/bench.py` exercises the actual stdio client, rejects stale writes and duplicate
saves, checks previews, and reopens the project in another Blender process.
It translates Sculta's plate20_batch and plate100_batch into one combined
32-sided cutter mesh per plate. Each timed tool call creates operands, evaluates
one Boolean modifier, checks edge incidence, winding, genus and volume, and
removes the test objects. Scripts are defined once before timing. The solver names
are specific to Blender 4.3.2. The benchmark prints valid counts out of eight
and medians in milliseconds (first Boolean attempt excluded). Only compare
timings for valid runs. Cold inspection includes worker launch after MCP
initialization. Preview times include PNG transfer. No inference time included.

## Accelerated solid modeling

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

To reproduce the warm comparison with native Sculta 0.4.7 and the fixtures at
wrong-nebula/sculta bdf85539a2b458ba50e2acd92ec8a15d3bbc048b:

    python3 benchmarks/compare.py /absolute/path/sculta-mcp /path/to/sculta

Both MCP sessions persist. Each sample times one SDK call, rotating order,
one warmup plus nine trials. Blender clears the previous test object and
creates a fresh editable mesh. Sculta runs its original scripts in strict mode.
The saved JSON lines include medians and all measured latencies in ms.
Checks use polygonal volume and Euler characteristic assuming one connected
closed surface, plus Sculta's reported topology. No inference, startup,
preview or disk IO is timed. The milling case includes partial-depth slots,
so auto and forced 3D use the same path. The final flange is saved and
reopened in a separate Blender process to check mesh topology.

## Visual checks

The worker blocks on stdin between commands. There is no UI timer. A normal
edit or inspection skips rendering and mesh analysis. Pillow runs in the MCP
server only for labeled sheets. Use these MCP calls as needed.

```python
preview(mode="diagnostics", target="Plate", width=768)
preview(mode="clay", view="quad", width=768)
preview(mode="orientation", view="front", target="Plate", samples=4)
inspect_scene(name="Plate", geometry=True)
```

Diagnostics combines clay shading, triangulated wire, face orientation
(blue front, red back) and relative depth (near white) from a single angle.
Quad combines iso, front, right and top for a single pass. Choose clay,
wire, orientation or depth individually for a square image. Sheets need an
even width of 384 to 2048. Each sheet uses four CPU renders in one MCP call.

Auto-framing uses the visible evaluated mesh objects in the current view
layer, or one named mesh. Curves, unrealized instances and volumes are
omitted. A temporary scene holds mesh copies and a camera, then gets
removed even on errors. Render handlers can still run. The ordinary camera
preview remains available for full scenes. Red can be intentional on open
surfaces. Check the named mesh's geometry report for boundary edges
(included in non-manifold edges) and inconsistent winding on shared edges.
These checks do not detect self-intersections.

Run `python3 tests/test_diagnostics.py` for MCP image, topology, cleanup and
latency checks. The perforated plate test runs by default. Sheet timing uses a beveled cube, one warmup, five calls and
includes image assembly and transport. No model is involved.

## License and origin

GPL-2.0-or-later. Extracted from the
[Blender MCP prototype](https://github.com/nodetool-ai/blender/tree/42e5ff5df65a32deb320cbee9f27a5f3f7aafec4/tools/agent_mcp).
