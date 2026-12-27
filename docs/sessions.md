# Session behavior

[Back to the README](../README.md)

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

The worker blocks on stdin between commands. Ordinary edits skip rendering and mesh analysis. Ending the server loses unsaved edits. `execute(timeout=300)` allows five minutes by default, including save, export and rendering. Choose a positive number of seconds up to 86400. Expiry kills the worker and discards unsaved work. The next request starts a factory scene with revision zero. Inspect the scene before continuing after a worker failure.

Use `rollback=True` to snapshot the scene before a risky script. A Python exception, including `SystemExit`, reloads the snapshot and clears script variables because object references become invalid. This advances the revision. Rollback cannot recover a killed process, undo external file writes or restore live Python state. Save a permanent copy before long operations.

The reply includes the last 2000 characters of Python stdout when present. Errors include the tail with the traceback. Common mathutils values and NumPy arrays and scalars convert to JSON. Check `result_error`, `save_error`, `export_error` and `preview_error` before retrying. These fields indicate that the script already ran.

For example, `execute(code, save="lamp.blend", export_glb="lamp.glb", preview_mode="color")` saves the scene, exports the active scene to GLB and renders its materials. Both filenames follow the same output directory and overwrite rules. Check `exported.path` and `exported.bytes` for the GLB.

`execute` checks its save and preview arguments before it runs the code. A bad argument leaves the scene and the revision unchanged. If the preview fails after the code ran, the reply keeps `result` and `saved` and adds `preview_error`. Previews accept 1 to 64 samples and a width of 64 to 2048.
