# Fast Blender MCP

![Fast Blender MCP. An orange machined rotor, steel bearing and graphite base rendered in Blender.](docs/images/cover.jpg)

Build a scene with Python, inspect the mesh, render it and save an editable `.blend` file. Blender stays open in the background between calls. No add-on or custom build required.

[Quick start](#quick-start) · [Rotor example](#build-the-rotor) · [Visual checks](#visual-checks) · [Render comparison](#do-the-renders-match) · [Benchmarks](#benchmarks) · [Optimizations & tradeoffs](#optimizations-and-tradeoffs) · [Solid modeling](#accelerated-solid-modeling)

## Quick start

Tested with [Blender 5.3.1](https://www.blender.org/releases/5-3/) on Linux x86-64. Set `BLENDER` to the 5.3.1 executable if several versions are installed.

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

Preview a subassembly by naming meshes or a collection (including child collections). These selectors apply to diagnostic views. Camera previews use the scene camera.

```python
preview(mode="clay", target=["Rotor", "Bearing", "Seal"])
preview(mode="wire", collection="Collection")
preview(width=768, samples=8, device="gpu", denoise=True)
```

CPU and no denoising remain the defaults. GPU mode probes Cycles backends on request and reports an error if no compatible device is available. OpenImageDenoise also works on CPU. The worker restores camera render settings and device preferences after each preview. Use the default raw passes for edge and orientation checks.

<details>
<summary>Reading the passes and checking topology</summary>

Diagnostics combines clay shading, triangulated wire, face orientation
(blue front, red back) and relative depth (near white) from a single angle.
Quad combines iso, front, right and top for a single pass. Choose clay,
wire, orientation or depth individually for a square image. Sheets need an
even width of 384 to 2048. Each sheet uses four CPU renders in one MCP call.

Auto-framing uses the visible evaluated mesh objects in the current view
layer, a named mesh, a list of meshes or a collection. Curves, unrealized instances and volumes are
omitted. A temporary scene holds mesh copies and a camera, then gets
removed even on errors. Render handlers can still run. The ordinary camera
preview remains available for full scenes. Red can be intentional on open
surfaces. Check the named mesh's geometry report for boundary edges
(included in non-manifold edges) and inconsistent winding on shared edges.
These checks do not detect self-intersections.

</details>

### Catch shading and winding problems

![Same perforated plate with smooth shading on the left and flat shading on the right](docs/images/shading.jpg)

The same 100-hole mesh appears twice. Smooth shading interpolates normals across the cut edges, making the plate look dented. The solid optimizer now writes flat faces directly. The benchmark and rotor example use that default without correcting it afterwards.

`inspect_scene(name="Rotor", geometry=True)` reports `signed_volume` in evaluated mesh-local units cubed. A negative volume flags reversed winding on a single closed shell. Open meshes, non-manifold edges, inconsistent winding and empty meshes return `null` for volume. Multiple shells can cancel, and object transforms are excluded. Non-mesh objects keep their transforms and report `geometry: null`.

## Do the renders match?

We built each part four ways in one **Blender 5.3.1** session. Blender’s Exact, Float and Manifold solvers each used one Boolean modifier with a combined cutter. Fast Blender MCP used the [optimized solid recipe](#accelerated-solid-modeling). All four shared a Cycles camera, lighting, material and seed.

[![Blender 5.3.1 Exact and optimized renders of a slotted block, two perforated plates and a flange with their top-view silhouette comparisons](docs/images/proof.jpg)](docs/images/proof.jpg)

The right column compares top-view silhouettes. Mint marks shared material, dark areas show background or holes, and pink marks differences enlarged for visibility. Shallow grooves remain solid in this view.

**7 of 8 optimized silhouettes matched Blender Exact pixel for pixel.** The top view of the flange differed by one pixel. The minimum overlap was 99.99869% by intersection over union. The largest mean absolute RGB error was 0.00081% of full scale across the part. All four models passed volume, edge and Euler characteristic checks with every solver.

### How long until the agent gets a PNG?

Median time from sending the modeling code to receiving the angled 512 × 384 PNG, including mesh validation, Cycles rendering and MCP transfer. Lower is faster.

| Part | Exact | Float | Manifold | Fast Blender MCP | Speedup vs fastest native solver |
| --- | ---: | ---: | ---: | ---: | ---: |
| 20 slots and 10 bores | 287.4 ms | 205.2 ms | 206.3 ms | 195.7 ms | 1.05× |
| 20-hole plate | 307.5 ms | 178.7 ms | 172.1 ms | 140.7 ms | 1.22× |
| 100-hole plate | 982.6 ms | 529.6 ms | 269.9 ms | 200.0 ms | 1.35× |
| 72-hole flange | 870.9 ms | 403.7 ms | 253.5 ms | 194.9 ms | 1.30× |

On the 100-hole plate, Blender’s Manifold solver built the mesh in 85.1 ms. The optimized recipe took 35.1 ms by cutting the profile before extrusion. Both paths use Cycles for rendering. The smaller difference on the slotted block reflects its partial-depth cuts, which require 3D operations.

### Would the test catch a missing hole?

We deliberately left out one of the 100 cutters. The top view below zooms in on the defect. The test flagged 80 changed pixels, and the mesh's Euler characteristic changed from −198 to −196.

![Close-ups of a correct plate, an intentionally missing hole, and the 80 changed pixels highlighted in pink](docs/images/defect.jpg)

<details>
<summary>Reproduce the render comparison and missing-hole test</summary>

After installing the package locally, run these commands from the repository root with Blender 5.3.1 and uv available.

```sh
python benchmarks/render_check.py
python benchmarks/missing_hole.py
```

[Measured samples and image metrics](benchmarks/render-linux.jsonl) · [Blender scene](benchmarks/render_scene.py) · [MCP runner](benchmarks/render_check.py) · [Negative control](benchmarks/missing_hole.py)

Each solver gets one warmup and eight timed runs per part in rotating order. The runner times two successive MCP calls, `execute` and `preview`. Timing pairs in the JSON file are cumulative milliseconds to build and to receive the image. Worker startup, one-time imports, setup, model inference, file writes and image comparisons are excluded.

The runner saves 32 original PNGs under `render-results/`. It compares the final angled frame and an extra untimed top view at four samples per pixel. The README shows resized JPEGs. Measurements use the original PNGs. Top views in the illustrations are rotated 180° for alignment.

Alpha ≥128 defines the silhouette. We require at least 99.99% overlap and at most 0.1% mean absolute RGB error over the union of foreground pixels, with each image zeroed outside its own mask. Each timed build also checks signed volume against the polygonal recipe within 0.001%, oriented manifold edges and the expected Euler characteristic. Two views and these checks cannot rule out every internal defect.

All three native solvers run through the same MCP server. This comparison isolates geometry choices. The separate Sculta benchmark below measures modeling only.

</details>

## Benchmarks

| Transform edit | Scene inspection | Camera preview · 384 px | Diagnostic sheet · 768 px |
| ---: | ---: | ---: | ---: |
| **1.59 ms** | **1.51 ms** | **26.8 ms** | **183 ms** |

Warm median round trips on Linux x86-64 with Blender 5.3.1 and Python 3.12. The first inspection took 573 ms including startup. Timings exclude model inference.

### Solid modeling performance

![Median time in milliseconds for Fast Blender MCP versus Sculta. Slots and bores 12.96 vs 31.62, 20 holes 8.90 vs 44.58, 100 holes 29.77 vs 203.16, flange 28.31 vs 169.21.](docs/images/timings.svg)

The 100-hole plate took **29.77 ms** with the optimized recipe and **203.16 ms** with Sculta. These four workloads use explicit batched cuts. Results do not generalize to arbitrary Blender scripts. [Raw timings](benchmarks/solids-linux.jsonl) include the forced 3D baseline.

<details>
<summary>Reproduce the measurements and run the integration tests</summary>

For a local install and tests, run these commands from the repository root.
The benchmarks also require Blender on PATH or an explicit BLENDER setting.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
python tests/test_gpu.py
python tests/test_optimizer.py
python tests/test_diagnostics.py
python benchmarks/bench.py
python benchmarks/qa_scenes.py
```

`benchmarks/bench.py` exercises the actual stdio client, rejects stale writes and duplicate
saves, checks previews, and reopens the project in another Blender process.
It translates Sculta's plate20_batch and plate100_batch into one combined
32-sided cutter mesh per plate. Each timed tool call creates operands, evaluates
one Boolean modifier, checks edge incidence, winding, genus and volume, and
removes the test objects. Scripts are defined once before timing. The runner discovers the native Boolean solvers at runtime. The benchmark prints valid counts out of eight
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

### Three regression scenes

[Run the QA scenarios](benchmarks/qa_scenes.py) in three fresh sessions. These are reconstructions from the Windows QA report. The runner prints per-call wall time in milliseconds and checks the results.

| Scene | Regression checks |
| --- | --- |
| 127-object stress test | Two 400-hole plates, 84 partial cuts, 120 linked pins, flat shading, pagination and assembly previews |
| Pavilion | Persistent edits, stale writes, exception recovery, denoising, GPU availability and explicit replacement |
| Topology | Inside-out cube, open shell, junction, inconsistent winding, evaluated modifiers and invalid targets |

The GPU test checks the unavailable-device error on CPU hosts. The separate unit test simulates device selection and restoration. Hardware rendering still needs a compatible GPU.

### Agentic MCP benchmarks (`codex` / `gpt-6.3-astra` & `agy` / Gemini Neon)

End-to-end tool-using agent evaluations comparing **Fast Blender MCP** (4 tools, 4.5 KB schema, pre-warmed headless worker, single-shot compound `execute` with inline `save` + `preview`) against **rust-blender-mcp 0.6.0** (21 tools, 81.1 KB schema), **stock `blender-mcp` 2.6.7** (13 tools, 29.4 KB schema), and **Sculta 0.4.7** (CAD-only) on macOS arm64 with Blender 5.2.1 LTS. Runs use **Codex CLI (`gpt-6.3-astra`, reasoning effort `low`)** and **Antigravity CLI (`agy`, Gemini Neon, reasoning effort `low`)**.

![Agentic MCP benchmark comparison of wall time and total tokens across Fast Blender MCP, rust-blender-mcp, stock blender-mcp, and Sculta](docs/images/mcp_comparison.svg)

#### 1. Realistic Blender scene (`desk_lamp` — 5-axis verification score / 100)

Scored independently in a fresh headless Blender process on **scene hygiene (20)**, **geometry & topology (25)**, **PBR materials (20)**, **Cycles camera framing & lighting (20)**, and **editable `.blend` integrity (15)**.

![Verified Cycles renders of the desk_lamp scene built via Fast Blender MCP by Codex CLI (gpt-6.3-astra) and Antigravity CLI (Gemini Neon)](docs/images/desk_lamp_eval.jpg)

| MCP Server | Tools / Schema | Agent (Model) | Status | Score | Wall Time | MCP Calls | MCP Time | Total Tokens |
| --- | --- | --- | :---: | ---: | ---: | ---: | ---: | ---: |
| **Fast Blender MCP** | **4 / 4.5 KB** | `codex` (`gpt-6.3-astra`) | **PASS** | **100.0** | **73.9 s** | **2** | 5,259 ms | **104,617** |
| `rust-blender-mcp` 0.6.0 | 21 / 81.1 KB | `codex` (`gpt-6.3-astra`) | PASS | 100.0 | 83.1 s | 2 | **1,032 ms** | 108,514 |
| Stock `blender-mcp` 2.6.7 | 13 / 29.4 KB | `codex` (`gpt-6.3-astra`) | PASS | 100.0 | 132.7 s | 5 | 1,734 ms | 148,037 |
| **Fast Blender MCP** | **4 / 4.5 KB** | `agy` (Gemini Neon) | **PASS** | **100.0** | **107.1 s** | **2** | 1,347 ms | **52,685** |
| `rust-blender-mcp` 0.6.0 | 21 / 81.1 KB | `agy` (Gemini Neon) | PASS | 100.0 | 156.1 s | 6 | **1,311 ms** | 76,612 |
| Stock `blender-mcp` 2.6.7 | 13 / 29.4 KB | `agy` (Gemini Neon) | TIMEOUT | 100.0\* | >300 s | 4+ | 1,334 ms+ | — |

*\*Stock `blender-mcp` + `agy` (Gemini Neon) saved `desk_lamp.blend` (100/100 offline) before hanging on a GUI viewport `look` call.*

#### 2. 37-hole `MountingFlange` CAD task (4-way comparison, Gemini Neon)

| MCP Server | Planner Turns | MCP Calls | End-to-End Wall Time | Total Tokens | Accuracy (Euler `-72`, 37/37 holes) |
| --- | ---: | ---: | ---: | ---: | :---: |
| `sculta-mcp` 0.4.7 *(CAD-only)* | **7** | **3** | **60 s** | **144,339** | 100% (`0.007%` vol err) |
| **Fast Blender MCP** *(optimized)* | **8** | **3** | **79 s** | **177,292** | 100% (`0.045%` vol err) |
| Fast Blender MCP *(before)* | 11 | 9 | 110 s | 247,602 | 100% (`0.030%` vol err) |
| Stock `blender-mcp` 2.6.7 | 15 | 7 | 133 s | 421,109 | 100% (`0.030%` vol err) |

#### 3. Canonical 12-task exact-dimension suite

Adapted with attribution from [`wrong-nebula/sculta`](https://github.com/wrong-nebula/sculta) (`GPL-3.0-or-later`) in [benchmarks/canonical12/](benchmarks/canonical12/README.md): **12/12 PASS** with strict topology checks and `Volumetric IoU = 1.0000` across all 12 tasks (**618.9 ms total**, **40.8 ms median** per task including `.glb` export).

<details>
<summary>Reproduce the agentic Blender &amp; Canonical 12-task evals</summary>

```sh
# Realistic 6-scene agentic Blender evals (supports --mcp fast|rust|stock and --models codex agy)
uv run python benchmarks/blender_eval/run_eval.py --mcp fast --models codex agy --tasks desk_lamp --effort low

# Canonical 12-task deterministic verification (trimesh + scipy)
uv run --no-sync --with trimesh --with scipy --with numpy python benchmarks/canonical12/run_fast_blender_mcp.py

# Canonical 12-task LLM evals with local codex / agy CLIs (no API key required)
uv run --no-sync --with trimesh --with scipy --with numpy --with tiktoken \
  python benchmarks/canonical12/eval_fast_blender.py --models codex agy --effort low
```

See [benchmarks/blender_eval/README.md](benchmarks/blender_eval/README.md) and [benchmarks/canonical12/README.md](benchmarks/canonical12/README.md) for full details.

</details>

## Optimizations and tradeoffs

Fast Blender MCP optimizes for **end-to-end agent latency, token budget, and headless reliability** rather than exposing every Blender operator as a typed MCP tool. Each optimization comes with deliberate tradeoffs:

| Design choice | Optimization & measured impact | Tradeoff |
| --- | --- | --- |
| **4-tool surface + inline cheatsheet** (`4.5 KB` schema) | Avoids the 29–81 KB schema overhead of 13–21 tool servers and eliminates API-discovery turns (`codex` and `agy` build on Turn 2). | Relies on unrestricted `bpy` Python (`execute`) rather than typed RPCs or a guarded/no-exec sandbox (which `rust-blender-mcp` offers). |
| **Single-shot compound `execute`** (inline `save` + `preview_*` + enriched `commit()`) | Collapses build, topology/bounds check, `.blend` save, and preview PNG into 1 MCP round trip—cutting `MountingFlange` from 9 calls / 248k tokens to 3 calls / 177k tokens, and `desk_lamp` to 2 calls. | No automatic transactional undo/rollback on script errors (unlike `rust-blender-mcp` transactions or Sculta's CoW `strict=true`); errors can leave partial scene edits. |
| **Pre-warmed persistent headless worker** (`blender --background`) | Spawns Blender on MCP server startup so cold boot (~880 ms) overlaps with LLM planning (first `inspect_scene` drops to **~5–11 ms**). Avoids GUI focus and viewport-socket hangs. | No live interactive Blender GUI window while the agent works (inspect via `preview` or open the saved `.blend` afterwards); spawns a background Blender process even if no tool is called. |
| **2D-profile & batched Manifold cuts** (`solids`) | Commutes full-thickness Z-aligned cuts with extrusion and writes flat-shaded meshes via bulk NumPy arrays (**25–30 ms** for 37–100 holes vs **815–983 ms** for Blender Exact). | Limited to centered Z-aligned prisms and baked triangle meshes (no parametric modifier stack or arbitrary angled cuts—fall back to regular `bpy` for those). |
| **Full Blender scene vs CAD-only DSL** | Delivers native `.blend` files with Cycles rendering, PBR node graphs, lights, cameras, and arbitrary `bpy` scripting—things CAD-only kernels cannot express. | Pure CAD scripts remain more verbose than a domain-specific pipe DSL like Sculta (~4 KB Python vs ~1 KB pipe), so Sculta uses fewer tokens when you only need untextured static CAD geometry. |

### When to choose what

- **Fast Blender MCP:** Headless agentic Blender workflows where you want full `.blend` scenes, Cycles/diagnostic previews, fast batched booleans, and minimum token/turn overhead.
- **`rust-blender-mcp`:** Interactive GUI Blender sessions where you want typed tools, transactional undo/rollback, asset library integrations, or `--exec off`/`guarded` safety policies.
- **Sculta:** Pure mechanical/CAD mesh generation (`.stl`/`.glb`/`.step`/`.3mf`) where no lights, cameras, shaders, or Blender scene editing are needed.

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

Starting the MCP server pre-warms one background Blender process with factory
defaults (direct Python callers lazily start it on the first call). Requests run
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
filename hero.blend. Existing files are refused by default. To intentionally replace a regular file, use `save_blend(filename="hero.blend", revision=2, overwrite=True)` with the current revision. Symlinks and directories are rejected. Expected worker validation failures are single-line errors. Python script exceptions retain tracebacks. Each accepted execution
attempt advances revision, including errors. Pass revision to reject stale
edits. Inspect reports local transforms. Preview uses one Cycles CPU sample
at width 384 by default and temporarily changes render settings. Complex
scenes, compositing and handlers can add substantial latency or side effects.

The worker blocks on stdin between commands. Ordinary edits skip rendering and mesh analysis. Ending the server loses unsaved edits. A hung script may require killing Blender.

## License and origin

`src/fast_blender_mcp/` is licensed under GPL-2.0-or-later, extracted from the
[Blender MCP prototype](https://github.com/nodetool-ai/blender/tree/42e5ff5df65a32deb320cbee9f27a5f3f7aafec4/tools/agent_mcp).
The Canonical 12-task benchmark files under `benchmarks/canonical12/` (excluded
from the distributed wheel) are adapted with attribution from
[`wrong-nebula/sculta`](https://github.com/wrong-nebula/sculta) under
GPL-3.0-or-later.
