# Fast Blender MCP

![Fast Blender MCP. An orange machined rotor, steel bearing and graphite base rendered in Blender.](docs/images/cover.jpg)

**Give your AI agent a 3D workspace in Blender.**

Describe what you want in plain English. Your agent can build the scene, render previews, inspect geometry, fix mistakes and save an editable `.blend` file.

Works with Codex, Claude Code and other MCP clients. Runs headlessly with stock Blender.

**4 tools · 1 persistent session · No add-on required**

[Quick start](#quick-start) · [Examples](#examples) · [How it works](#how-it-works) · [Benchmarks](#performance)

## From prompt to scene

![An agent builds a coffee shop, finds pale lanterns and a blank back wall, corrects them and renders the final scene](docs/images/demo.gif)

These frames come from one Claude Code run, shortened to 20 seconds. The real run took 4 min 35 s, including model inference.

## Examples

An agent made each scene from one prompt. Open the `.blend` files and change anything.

| Precision modeling | Product visualization | Creative modeling |
| :---: | :---: | :---: |
| [![Brushed steel rotor with two rings of holes](docs/images/example-rotor.jpg)](examples/README.md#machined-rotor) | [![Dark green desk lamp with brass joints](docs/images/example-desk-lamp.jpg)](examples/README.md#desk-lamp) | [![Isometric Japanese coffee shop at night](docs/images/example-coffee-shop.jpg)](examples/README.md#coffee-shop) |
| “Build a machined rotor with two concentric rings of holes…” | “Design a minimalist adjustable desk lamp with warm lighting…” | “Create a tiny Japanese coffee shop with a tiled roof and glowing lanterns…” |
| [Prompt](examples/README.md#machined-rotor) · [.blend](examples/scenes/rotor.blend) | [Prompt](examples/README.md#desk-lamp) · [.blend](examples/scenes/desk-lamp.blend) | [Prompt](examples/README.md#coffee-shop) · [.blend](examples/scenes/coffee-shop.blend) |

## Quick start

> [!WARNING]
> Only connect trusted agents. `execute` runs unrestricted Python with your file and network permissions. It runs outside a sandbox. See [session limits and rollback](docs/sessions.md).

**1. Install [Blender](https://www.blender.org/download/) and [uv](https://docs.astral.sh/uv/).**

**2. Connect your agent.**

Claude Code:

```sh
claude mcp add blender -- uvx --from git+https://github.com/nodetool-ai/fast-blender-mcp.git fast-blender-mcp
```

Codex:

```sh
codex mcp add blender -- uvx --from git+https://github.com/nodetool-ai/fast-blender-mcp.git fast-blender-mcp
```

<details>
<summary><strong>Other MCP clients (JSON)</strong></summary>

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

</details>

**3. Start a new agent session and ask:**

> Create a matte orange torus sitting on a dark graphite pedestal. Add soft studio lighting, render a preview and save the scene as sculpture.blend.

You get an editable scene in your working directory. This one took Claude Code 30 seconds and two tool calls. Your result will differ a little.

<img src="docs/images/example-sculpture.jpg" width="560" alt="Matte orange torus on a dark graphite pedestal with soft studio lighting">

Tested with Blender 5.3.1 on Linux and Blender 5.2.1 LTS on macOS. The server finds Blender on PATH and in the usual macOS and Windows locations. Set `BLENDER` to an absolute executable path to override this. Set `BLENDER_OUTPUT` to an existing directory to change where scenes are saved.

If Blender is absent, install the server and a compatible Blender wheel in the same Python environment with `pip install fast-blender-mcp bpy`. Point your client at that environment's `fast-blender-mcp` executable. The server uses this fallback when it cannot find Blender and `BLENDER` is unset.

## Your agent can see what it builds

**Generate → Inspect → Correct → Render**

In the coffee shop run, the first render had pale lanterns with letters that floated beside them. The back wall was blank. The agent saw both problems in its previews and corrected them without a second prompt.

![The lanterns and the back wall before and after the corrections](docs/images/correction.jpg)

It can also check geometry that a normal render hides:

> “Check the rotor from four angles and verify that the mesh is watertight.”

| Four angles | Four diagnostic passes |
| :---: | :---: |
| [![Isometric, front, right and top views of the rotor](docs/images/quad.jpg)](docs/images/quad.jpg) | [![Clay, triangle edges, blue front faces and relative depth of the rotor](docs/images/diag.jpg)](docs/images/diag.jpg) |

- **Shape:** isometric, front, right and top views
- **Topology:** wireframes, plus counts of boundary and non-manifold edges
- **Surface orientation:** flipped faces in red, plus winding errors
- **Depth:** distance from the camera

Use `inspect_scene(geometry=True, intersections=True)` to check for self-intersections on each mesh in the scene. [More about visual checks](docs/visual-checks.md)

## How it works

The server keeps one Blender process open in the background. Objects and Python variables stay available between calls, so the agent can build a scene step by step.

| Tool | What it does |
| --- | --- |
| `execute` | Runs Blender Python. Can also preview and save in the same call. |
| `inspect_scene` | Lists objects and transforms, and checks mesh geometry. |
| `preview` | Renders the scene camera, or clay, wire, orientation and depth views. |
| `save_blend` | Saves an editable `.blend` file. Refuses to replace a file unless you ask. |

`execute` gives the agent the full `bpy` API, so four tools cover modeling, materials, lights and cameras. A built-in [solid modeling helper](docs/solid-modeling.md) speeds up parts with many holes.

## Performance

| 1.5 ms | 27 ms | 183 ms |
| :---: | :---: | :---: |
| Inspect a scene | Render a small preview | Generate four diagnostic views |

Warm median round trips on Linux with Blender 5.3.1. Model inference is excluded. Large scenes and high sample counts take longer.

[Full benchmarks](docs/benchmarks.md) include solver comparisons, render accuracy and agent tests against other Blender MCP servers.

## Limitations

- **No sandbox.** Agent code has the same file and network access as you.
- **No undo.** A failed script can leave partial edits. Save often.
- **No live window.** Look at previews while the agent works, or open the saved file in Blender.
- **Unsaved work is lost** when the server stops. A script that hangs can require you to stop Blender.

If you want typed tools, transactional undo or a live Blender window, [another server can suit you better](docs/design.md#when-to-choose-what).

## Documentation

- [Example prompts and scenes](examples/README.md)
- [Visual checks](docs/visual-checks.md)
- [Session behavior](docs/sessions.md)
- [Accelerated solid modeling](docs/solid-modeling.md)
- [Optimizations and tradeoffs](docs/design.md)
- [Benchmarks](docs/benchmarks.md)

## License and origin

`src/fast_blender_mcp/` is licensed under GPL-2.0-or-later, extracted from the
[Blender MCP prototype](https://github.com/nodetool-ai/blender/tree/42e5ff5df65a32deb320cbee9f27a5f3f7aafec4/tools/agent_mcp).
The Canonical 12-task benchmark files under `benchmarks/canonical12/` (excluded
from the distributed wheel) are adapted with attribution from
[`wrong-nebula/sculta`](https://github.com/wrong-nebula/sculta) under
GPL-3.0-or-later.
