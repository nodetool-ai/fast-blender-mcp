# Benchmarks

[Back to the README](../README.md)

[Latency](#latency) · [Solid modeling](#solid-modeling-performance) · [Render comparison](#do-the-renders-match) · [Regression scenes](#three-regression-scenes) · [Agent benchmarks](#agentic-mcp-benchmarks-codex--gpt-63-astra--agy--gemini-neon)

## Latency

| Transform edit | Scene inspection | Camera preview · 384 px | Diagnostic sheet · 768 px |
| ---: | ---: | ---: | ---: |
| **1.59 ms** | **1.51 ms** | **26.8 ms** | **183 ms** |

Warm median round trips on Linux x86-64 with Blender 5.3.1 and Python 3.12. The first inspection took 573 ms including startup. Timings exclude model inference.

## Solid modeling performance

![Median time in milliseconds for Fast Blender MCP versus Sculta. Slots and bores 12.96 vs 31.62, 20 holes 8.90 vs 44.58, 100 holes 29.77 vs 203.16, flange 28.31 vs 169.21.](images/timings.svg)

The 100-hole plate took **29.77 ms** with the optimized recipe and **203.16 ms** with Sculta. These four workloads use explicit batched cuts. Results do not generalize to arbitrary Blender scripts. [Raw timings](../benchmarks/solids-linux.jsonl) include the forced 3D baseline.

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

## Do the renders match?

We built each part four ways in one **Blender 5.3.1** session. Blender’s Exact, Float and Manifold solvers each used one Boolean modifier with a combined cutter. Fast Blender MCP used the [optimized solid recipe](solid-modeling.md). All four shared a Cycles camera, lighting, material and seed.

[![Blender 5.3.1 Exact and optimized renders of a slotted block, two perforated plates and a flange with their top-view silhouette comparisons](images/proof.jpg)](images/proof.jpg)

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

![Close-ups of a correct plate, an intentionally missing hole, and the 80 changed pixels highlighted in pink](images/defect.jpg)

<details>
<summary>Reproduce the render comparison and missing-hole test</summary>

After installing the package locally, run these commands from the repository root with Blender 5.3.1 and uv available.

```sh
python benchmarks/render_check.py
python benchmarks/missing_hole.py
```

[Measured samples and image metrics](../benchmarks/render-linux.jsonl) · [Blender scene](../benchmarks/render_scene.py) · [MCP runner](../benchmarks/render_check.py) · [Negative control](../benchmarks/missing_hole.py)

Each solver gets one warmup and eight timed runs per part in rotating order. The runner times two successive MCP calls, `execute` and `preview`. Timing pairs in the JSON file are cumulative milliseconds to build and to receive the image. Worker startup, one-time imports, setup, model inference, file writes and image comparisons are excluded.

The runner saves 32 original PNGs under `render-results/`. It compares the final angled frame and an extra untimed top view at four samples per pixel. This page shows resized JPEGs. Measurements use the original PNGs. Top views in the illustrations are rotated 180° for alignment.

Alpha ≥128 defines the silhouette. We require at least 99.99% overlap and at most 0.1% mean absolute RGB error over the union of foreground pixels, with each image zeroed outside its own mask. Each timed build also checks signed volume against the polygonal recipe within 0.001%, oriented manifold edges and the expected Euler characteristic. Two views and these checks cannot rule out every internal defect.

All three native solvers run through the same MCP server. This comparison isolates geometry choices. The separate Sculta benchmark above measures modeling only.

</details>

## Three regression scenes

[Run the QA scenarios](../benchmarks/qa_scenes.py) in three fresh sessions. These are reconstructions from the Windows QA report. The runner prints per-call wall time in milliseconds and checks the results.

| Scene | Regression checks |
| --- | --- |
| 127-object stress test | Two 400-hole plates, 84 partial cuts, 120 linked pins, flat shading, pagination and assembly previews |
| Pavilion | Persistent edits, stale writes, exception recovery, denoising, GPU availability and explicit replacement |
| Topology | Inside-out cube, open shell, junction, inconsistent winding, evaluated modifiers and invalid targets |

The GPU test checks the unavailable-device error on CPU hosts. The separate unit test simulates device selection and restoration. Hardware rendering still needs a compatible GPU.

## Agentic MCP benchmarks (`codex` / `gpt-6.3-astra` & `agy` / Gemini Neon)

End-to-end tool-using agent evaluations comparing **Fast Blender MCP** (4 tools, 4.5 KB schema, pre-warmed headless worker, single-shot compound `execute` with inline `save` + `preview`) against **rust-blender-mcp 0.6.0** (21 tools, 81.1 KB schema), **stock `blender-mcp` 2.6.7** (13 tools, 29.4 KB schema), and **Sculta 0.4.7** (CAD-only) on macOS arm64 with Blender 5.2.1 LTS. Runs use **Codex CLI (`gpt-6.3-astra`, reasoning effort `low`)** and **Antigravity CLI (`agy`, Gemini Neon, reasoning effort `low`)**.

![Agentic MCP benchmark comparison of wall time and total tokens across Fast Blender MCP, rust-blender-mcp, stock blender-mcp, and Sculta](images/mcp_comparison.svg)

### 1. Realistic Blender scene (`desk_lamp` — 5-axis verification score / 100)

Scored independently in a fresh headless Blender process on **scene hygiene (20)**, **geometry & topology (25)**, **PBR materials (20)**, **Cycles camera framing & lighting (20)**, and **editable `.blend` integrity (15)**.

![Verified Cycles renders of the desk_lamp scene built via Fast Blender MCP by Codex CLI (gpt-6.3-astra) and Antigravity CLI (Gemini Neon)](images/desk_lamp_eval.jpg)

| MCP Server | Tools / Schema | Agent (Model) | Status | Score | Wall Time | MCP Calls | MCP Time | Total Tokens |
| --- | --- | --- | :---: | ---: | ---: | ---: | ---: | ---: |
| **Fast Blender MCP** | **4 / 4.5 KB** | `codex` (`gpt-6.3-astra`) | **PASS** | **100.0** | **73.9 s** | **2** | 5,259 ms | **104,617** |
| `rust-blender-mcp` 0.6.0 | 21 / 81.1 KB | `codex` (`gpt-6.3-astra`) | PASS | 100.0 | 83.1 s | 2 | **1,032 ms** | 108,514 |
| Stock `blender-mcp` 2.6.7 | 13 / 29.4 KB | `codex` (`gpt-6.3-astra`) | PASS | 100.0 | 132.7 s | 5 | 1,734 ms | 148,037 |
| **Fast Blender MCP** | **4 / 4.5 KB** | `agy` (Gemini Neon) | **PASS** | **100.0** | **107.1 s** | **2** | 1,347 ms | **52,685** |
| `rust-blender-mcp` 0.6.0 | 21 / 81.1 KB | `agy` (Gemini Neon) | PASS | 100.0 | 156.1 s | 6 | **1,311 ms** | 76,612 |
| Stock `blender-mcp` 2.6.7 | 13 / 29.4 KB | `agy` (Gemini Neon) | TIMEOUT | 100.0\* | >300 s | 4+ | 1,334 ms+ | — |

*\*Stock `blender-mcp` + `agy` (Gemini Neon) saved `desk_lamp.blend` (100/100 offline) before hanging on a GUI viewport `look` call.*

### 2. 37-hole `MountingFlange` CAD task (4-way comparison, Gemini Neon)

| MCP Server | Planner Turns | MCP Calls | End-to-End Wall Time | Total Tokens | Accuracy (Euler `-72`, 37/37 holes) |
| --- | ---: | ---: | ---: | ---: | :---: |
| `sculta-mcp` 0.4.7 *(CAD-only)* | **7** | **3** | **60 s** | **144,339** | 100% (`0.007%` vol err) |
| **Fast Blender MCP** *(optimized)* | **8** | **3** | **79 s** | **177,292** | 100% (`0.045%` vol err) |
| Fast Blender MCP *(before)* | 11 | 9 | 110 s | 247,602 | 100% (`0.030%` vol err) |
| Stock `blender-mcp` 2.6.7 | 15 | 7 | 133 s | 421,109 | 100% (`0.030%` vol err) |

### 3. Canonical 12-task exact-dimension suite

Adapted with attribution from [`wrong-nebula/sculta`](https://github.com/wrong-nebula/sculta) (`GPL-3.0-or-later`) in [benchmarks/canonical12/](../benchmarks/canonical12/README.md): **12/12 PASS** with strict topology checks and `Volumetric IoU = 1.0000` across all 12 tasks (**618.9 ms total**, **40.8 ms median** per task including `.glb` export).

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

See [benchmarks/blender_eval/README.md](../benchmarks/blender_eval/README.md) and [benchmarks/canonical12/README.md](../benchmarks/canonical12/README.md) for full details.

</details>
