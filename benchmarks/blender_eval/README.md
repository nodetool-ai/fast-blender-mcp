# Realistic Blender MCP Agentic Evals

End-to-end agentic evaluations designed for **typical real-world Blender workflows**—where
`codex` or `agy` drives a live `fast-blender-mcp` stdio server to build multi-part scenes,
assign PBR materials, light and frame the camera, visually inspect previews, perform targeted
scene edits, and save an editable `.blend` file.

## Tasks (`scenes.py`)

| Task | Category | What it tests |
| --- | --- | --- |
| `machined_rotor` | Mechanical assembly | 3 coaxial parts (`Base`, `Rotor`, `Bearing`), 37 holes, Euler `-72`, metallic PBR, studio lighting |
| `desk_lamp` | Product prop | Multi-part articulated lamp grounded at `Z=0`, emissive bulb + real light, camera framing |
| `studio_mug` | Product viz | Watertight hollow mug + handle, glossy ceramic glaze, 3-point studio lighting & tabletop |
| `pavilion` | Architecture | Plinth, 4 corner columns, cantilevered roof, bench, exterior 3/4 daylight framing |
| `bracket_kit` | CAD assembly | Drilled L-bracket (`euler=-2`) + 2 coaxially aligned exploded hex bolts, metallic finishes |
| `iterative_scene_edit` | Scene editing | Pre-populated scene: preserve untouched objects, modify `HeroOrb`, add `Pedestal`, re-light & re-frame |

## 5-Axis Scoring (`verify_scene.py`, 0–100 pts)

Each saved `.blend` is opened in a fresh headless Blender process and scored on:
1. **Scene hygiene (20 pts):** required named objects, default `Cube`/`Light` cleaned, active camera, light count
2. **Geometry & topology (25 pts):** watertightness, zero non-manifold/boundary/bad-winding edges, bounding boxes, Euler & hole raycasts
3. **Materials & shading (20 pts):** Principled BSDF materials and PBR parameter bounds (metallic, roughness, emission, color)
4. **Visual framing & lighting (20 pts):** Cycles render from the agent's own active camera checking hero frustum coverage (`>= 85%`) and non-blank exposure/contrast
5. **Editable `.blend` integrity (15 pts):** opens cleanly in fresh Blender with preserved scene data

## Usage

```sh
# Quick smoke test on 1 scene with both codex and agy
uv run python benchmarks/blender_eval/run_eval.py --models codex agy --tasks desk_lamp --effort low

# Full 6-scene suite
uv run python benchmarks/blender_eval/run_eval.py --models codex agy --effort low
```
