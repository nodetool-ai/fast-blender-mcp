# SPDX-License-Identifier: GPL-2.0-or-later
"""Negative control for render_check. Deliberately omit a single cutter."""

import json

from compare import cases
from fast_blender_mcp import server
from pathlib import Path
from render_check import check_images, output

output.mkdir(parents=True, exist_ok=True)
server.execute(Path(__file__).with_name("render_scene.py").read_text())
name, _, _, recipe = next(c for c in cases if c[0] == "plate100_batch")
server.execute(f"frame({name!r}, True)")
control = recipe.replace("range(100)", "range(100) if i != 55")
images = []
for key, expr in [("EXACT", recipe), ("auto", control)]:
    geo = server.execute(f"result=build({expr!r}, {key!r})")["result"]
    assert geo["euler"] == (-198 if key == "EXACT" else -196)
    raw = server.preview(width=512, samples=4).data
    (output / f"control-{key}.png").write_bytes(raw)
    images.append(raw)
stats = check_images(*images)
assert stats["iou"] < 0.9999
print(json.dumps(stats))
