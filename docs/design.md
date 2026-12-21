# Optimizations and tradeoffs

[Back to the README](../README.md)

Fast Blender MCP optimizes for **end-to-end agent latency, token budget, and headless reliability** rather than exposing every Blender operator as a typed MCP tool. Each optimization comes with deliberate tradeoffs:

| Design choice | Optimization & measured impact | Tradeoff |
| --- | --- | --- |
| **4-tool surface + inline cheatsheet** (`4.5 KB` schema) | Avoids the 29–81 KB schema overhead of 13–21 tool servers and eliminates API-discovery turns (`codex` and `agy` build on Turn 2). | Relies on unrestricted `bpy` Python (`execute`) rather than typed RPCs or a guarded/no-exec sandbox (which `rust-blender-mcp` offers). |
| **Single-shot compound `execute`** (inline `save` + `preview_*` + enriched `commit()`) | Collapses build, topology/bounds check, `.blend` save, and preview PNG into 1 MCP round trip—cutting `MountingFlange` from 9 calls / 248k tokens to 3 calls / 177k tokens, and `desk_lamp` to 2 calls. | No automatic transactional undo/rollback on script errors (unlike `rust-blender-mcp` transactions or Sculta's CoW `strict=true`); errors can leave partial scene edits. |
| **Pre-warmed persistent headless worker** (`blender --background`) | Spawns Blender on MCP server startup so cold boot (~880 ms) overlaps with LLM planning (first `inspect_scene` drops to **~5–11 ms**). Avoids GUI focus and viewport-socket hangs. | No live interactive Blender GUI window while the agent works (inspect via `preview` or open the saved `.blend` afterwards); spawns a background Blender process even if no tool is called. |
| **2D-profile & batched Manifold cuts** (`solids`) | Commutes full-thickness Z-aligned cuts with extrusion and writes flat-shaded meshes via bulk NumPy arrays (**25–30 ms** for 37–100 holes vs **815–983 ms** for Blender Exact). | Limited to centered Z-aligned prisms and baked triangle meshes (no parametric modifier stack or arbitrary angled cuts—fall back to regular `bpy` for those). |
| **Full Blender scene vs CAD-only DSL** | Delivers native `.blend` files with Cycles rendering, PBR node graphs, lights, cameras, and arbitrary `bpy` scripting—things CAD-only kernels cannot express. | Pure CAD scripts remain more verbose than a domain-specific pipe DSL like Sculta (~4 KB Python vs ~1 KB pipe), so Sculta uses fewer tokens when you only need untextured static CAD geometry. |

## When to choose what

- **Fast Blender MCP:** Headless agentic Blender workflows where you want full `.blend` scenes, Cycles/diagnostic previews, fast batched booleans, and minimum token/turn overhead.
- **`rust-blender-mcp`:** Interactive GUI Blender sessions where you want typed tools, transactional undo/rollback, asset library integrations, or `--exec off`/`guarded` safety policies.
- **Sculta:** Pure mechanical/CAD mesh generation (`.stl`/`.glb`/`.step`/`.3mf`) where no lights, cameras, shaders, or Blender scene editing are needed.
