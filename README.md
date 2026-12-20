# Fast Blender MCP

![Fast Blender MCP. An orange machined rotor, steel bearing and graphite base rendered in Blender.](docs/images/cover.jpg)

Build a scene with Python, inspect the mesh, render it and save an editable `.blend` file. Blender stays open in the background between calls. No add-on or custom build required.

[Quick start](#quick-start) · [Rotor example](#build-the-rotor) · [Visual checks](#visual-checks) · [Render comparison](#do-the-renders-match) · [Benchmarks](#benchmarks) · [Solid modeling](#accelerated-solid-modeling)

## Quick start

Install [Blender](https://www.blender.org/download/) and [uv](https://docs.astral.sh/uv/), then launch the stdio server.

```sh
uvx --from git+https://github.com/nodetool-ai/fast-blender-mcp.git fast-blender-mcp
```

> [!WARNING]
> Only connect trusted agents. `execute` runs unrestricted Python with your file and network permissions. There is no sandbox, timeout or rollback.

<details>
<summary><strong>Copy the MCP client configuration</strong></summary>

```json
{
  "mcpServers": {
    "blender": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/nodetool-ai/fast-blender-mcp.git",
        "fast-blender-mcp"
      ]
    }
  }
}
```

The launcher searches PATH and common macOS and Windows locations. Set `BLENDER` to an absolute executable path to override discovery. Set `BLENDER_OUTPUT` to an existing directory for saves. The default is the working directory.

</details>

## Build the rotor

Start a fresh session and pass [examples/rotor.py](examples/rotor.py) as the code for `execute`. It replaces the factory cube and light, cuts two rings of holes in the orange disk and sets up the studio camera. The first import of `solids` installs the geometry optimizer automatically.

| Tool | Arguments | What you get |
| --- | --- | --- |
| `execute` | `code` set to the [example source](examples/rotor.py) | Seven parts in one scene |
| `inspect_scene` | `name="Rotor", geometry=True` | 4,496 triangles and zero non-manifold edges |
| `preview` | `width=1600, samples=24` | The cover render before typography |
| `save_blend` | `filename="rotor.blend"` | An editable project with materials, lights and camera |

## Visual checks

Use `preview` to isolate the rotor without moving the scene camera. Both images below come from the same model.

| Check the mesh | Check the shape |
| :---: | :---: |
| [![Clay, triangle edges, blue front faces and relative depth of the rotor](docs/images/diag.jpg)](docs/images/diag.jpg) | [![Isometric, front, right and top views of the rotor](docs/images/quad.jpg)](docs/images/quad.jpg) |
| `mode="diagnostics"` | `mode="clay", view="quad"` |

```python
preview(mode="diagnostics", target="Rotor", width=768, samples=4)
preview(mode="clay", view="quad", target="Rotor", width=768, samples=4)
```

<details>
<summary>Reading the passes and checking topology</summary>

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

</details>

## Do the renders match?

We built each part three ways in one Blender session. Blender Exact and Blender Fast each used a single Boolean modifier with a combined cutter. Fast Blender MCP used the [optimized solid recipe](#accelerated-solid-modeling). All three used the same Cycles camera, lighting, material and seed.

[![Four pairs of angled Cycles renders showing a slotted block, two perforated plates and a flange. Top-view masks overlap apart from one pixel on the flange.](docs/images/proof.jpg)](docs/images/proof.jpg)

The right column compares the top views. Mint marks shared material, dark areas show background or holes, and pink marks disagreement. We enlarged the single differing pixel on the flange so you can see it. Shallow grooves remain solid in this view.

**Seven of eight silhouettes matched Blender Exact pixel for pixel.** The eighth matched at 99.9987% intersection over union. The largest mean absolute RGB error was 0.00082% of full scale across the part. All four meshes passed volume, edge and Euler characteristic checks.

### How long until the agent gets a PNG?

Median time from sending the modeling code to receiving the angled 512 × 384 PNG, including mesh validation, Cycles rendering and MCP transfer. Lower is faster.

| Part | Blender Exact | Blender Fast | Fast Blender MCP | Speedup vs Blender Fast |
| --- | ---: | ---: | ---: | ---: |
| 20 slots and 10 bores | 247.3 ms | 177.7 ms | 176.8 ms | ~1.0× |
| 20-hole plate | 244.2 ms | 180.0 ms | 132.7 ms | 1.36× |
| 100-hole plate | 738.7 ms | 450.8 ms | 191.9 ms | 2.35× |
| 72-hole flange | 597.2 ms | 321.7 ms | 177.7 ms | 1.81× |

The savings come from building the mesh. On the 100-hole plate the median build fell from 276.8 to 31.3 ms versus Blender Fast. Both paths still pay for Cycles. The slotted block requires full 3D cuts and finished in a virtual tie.

### Would the test catch a missing hole?

We deliberately left out one of the 100 cutters. The top view below zooms in on the defect. The test flagged 80 changed pixels, and the mesh's Euler characteristic changed from −198 to −196.

![Close-ups of a correct plate, an intentionally missing hole, and the 80 changed pixels highlighted in pink](docs/images/defect.jpg)

<details>
<summary>Reproduce the render comparison and missing-hole test</summary>

After installing the package locally, run these commands from the repository root with Blender 4.3.2 and uv available.

```sh
python benchmarks/render_check.py
python benchmarks/missing_hole.py
```

[Measured samples and image metrics](benchmarks/render-linux.jsonl) · [Blender scene](benchmarks/render_scene.py) · [MCP runner](benchmarks/render_check.py) · [Negative control](benchmarks/missing_hole.py)

Each solver gets one warmup and six timed runs per part in rotating order. The runner times two successive MCP calls, `execute` and `preview`. Timing pairs in the JSON file are cumulative milliseconds to build and to receive the image. Worker startup, one-time imports, setup, model inference, file writes and image comparisons are excluded.

The runner saves 24 original PNGs under `render-results/`. It compares the final angled frame and an extra untimed top view at four samples per pixel. The README shows resized JPEGs. Measurements use the original PNGs. Top views in the illustrations are rotated 180° for alignment.

Alpha ≥128 defines the silhouette. We require at least 99.99% overlap and at most 0.1% mean absolute RGB error over the union of foreground pixels, with each image zeroed outside its own mask. Each timed build also checks signed volume against the polygonal recipe within 0.001%, oriented manifold edges and the expected Euler characteristic. Two views and these checks cannot rule out every internal defect.

Both native solvers run through the same MCP server. This comparison isolates geometry choices. The separate Sculta benchmark below measures modeling only.

</details>

## Benchmarks

| Transform edit | Scene inspection | Camera preview · 384 px | Diagnostic sheet · 768 px |
| ---: | ---: | ---: | ---: |
| **1.02 ms** | **0.97 ms** | **28 ms** | **158 ms** |

Warm median round trips on Linux x86-64 with Blender 4.3.2 and Python 3.12. The first inspection took 1.35 s including startup. Timings exclude model inference.

### Solid modeling performance

![Median time in milliseconds for Fast Blender MCP versus Sculta. Slots and bores 10.07 vs 23.88, 20 holes 7.38 vs 36.60, 100 holes 23.90 vs 151.03, flange 24.11 vs 135.36.](docs/images/timings.svg)

The 100-hole plate took **23.90 ms** with the optimized recipe and **151.03 ms** with Sculta. These four workloads use explicit batched cuts. Results do not generalize to arbitrary Blender scripts. [Raw timings](benchmarks/solids-linux.jsonl) include the forced 3D baseline.

<details>
<summary>Reproduce the measurements and run the integration tests</summary>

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

To reproduce the warm comparison with native Sculta 0.4.7 and the fixtures at
wrong-nebula/sculta bdf85539a2b458ba50e2acd92ec8a15d3bbc048b, run the following command.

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

Run `python3 tests/test_diagnostics.py` for MCP image, topology, cleanup and
latency checks. The perforated plate test runs by default. Sheet timing uses a beveled cube, one warmup, five calls and
includes image assembly and transport. No model is involved.

</details>

## Accelerated solid modeling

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

## Session behavior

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

The worker blocks on stdin between commands. Ordinary edits skip rendering and mesh analysis. Ending the server loses unsaved edits. A hung script may require killing Blender.

## License and origin

GPL-2.0-or-later. Extracted from the
[Blender MCP prototype](https://github.com/nodetool-ai/blender/tree/42e5ff5df65a32deb320cbee9f27a5f3f7aafec4/tools/agent_mcp).
