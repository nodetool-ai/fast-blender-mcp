# Visual checks

[Back to the README](../README.md)

Use `preview` to isolate the rotor without moving the scene camera. Both images below come from the same model.

| Check the mesh | Check the shape |
| :---: | :---: |
| [![Clay, triangle edges, blue front faces and relative depth of the rotor](images/diag.jpg)](images/diag.jpg) | [![Isometric, front, right and top views of the rotor](images/quad.jpg)](images/quad.jpg) |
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

## Catch shading and winding problems

![Same perforated plate with smooth shading on the left and flat shading on the right](images/shading.jpg)

The same 100-hole mesh appears twice. Smooth shading interpolates normals across the cut edges, making the plate look dented. The solid optimizer now writes flat faces directly. The benchmark and rotor example use that default without correcting it afterwards.

`inspect_scene(name="Rotor", geometry=True)` reports `signed_volume` in evaluated mesh-local units cubed. A negative volume flags reversed winding on a single closed shell. Open meshes, non-manifold edges, inconsistent winding and empty meshes return `null` for volume. Multiple shells can cancel, and object transforms are excluded. Non-mesh objects keep their transforms and report `geometry: null`.
