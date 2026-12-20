# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare warm edits through PNG delivery on one Blender MCP session."""

import asyncio
import base64
import io
import json
import math
import os
import statistics
import time
from pathlib import Path

from compare import cases
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image, ImageChops, ImageStat

output = Path(os.getenv("RENDER_DIR", "render-results"))


def check_images(reference, candidate):
    a, b = [Image.open(io.BytesIO(raw)) for raw in (reference, candidate)]
    assert a.size == b.size == (512, 384) and a.mode == b.mode == "RGBA"
    masks = [
        im.getchannel("A").point(lambda x: 255 if x >= 128 else 0) for im in (a, b)
    ]
    union = ImageChops.lighter(*masks).histogram()[255]
    common = ImageChops.darker(*masks).histogram()[255]
    assert union > 20000
    diff = ImageChops.difference(
        ImageChops.multiply(a.convert("RGB"), masks[0].convert("RGB")),
        ImageChops.multiply(b.convert("RGB"), masks[1].convert("RGB")),
    )
    err = statistics.mean(ImageStat.Stat(diff).sum) / (union * 255)
    return dict(iou=common / union, rgb_mae=err, changed_mask_pixels=union - common)


async def main():
    output.mkdir(parents=True, exist_ok=True)
    cfg = StdioServerParameters(command="fast-blender-mcp", env=dict(os.environ))
    async with stdio_client(cfg) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def execute(code):
            response = await client.call_tool("execute", {"code": code})
            if response.isError:
                raise RuntimeError(response.content[0].text)
            return json.loads(response.content[0].text)["result"]

        async def preview():
            r = await client.call_tool("preview", {"width": 512, "samples": 4})
            if r.isError:
                raise RuntimeError(r.content[0].text)
            return r.content[0].data

        await execute(Path(__file__).with_name("render_scene.py").read_text())
        print(await execute("result=bpy.app.version_string"), flush=True)
        solvers = await execute(
            'result=bpy.types.BooleanModifier.bl_rna.properties["solver"].enum_items.keys()'
        )
        paths = ["EXACT", *(s for s in solvers if s != "EXACT"), "auto"]
        for name, genus, volume, expr in cases:
            times = {key: [] for key in paths}
            checks = {}
            views = {}
            for trial in range(1 + 2 * len(paths)):
                await execute(f"frame({name!r}, False)")
                for key in paths[trial % len(paths) :] + paths[: trial % len(paths)]:
                    code = f"result=build({expr!r}, {key!r})"
                    start = time.perf_counter()
                    geo = await execute(code)
                    built = time.perf_counter()
                    png = await preview()
                    end = time.perf_counter()
                    if trial:
                        times[key].append(
                            [round((t - start) * 1000, 3) for t in (built, end)]
                        )
                    assert geo["bad_edges"] == 0 and geo["euler"] == 2 - 2 * genus, (
                        name,
                        key,
                        geo,
                    )
                    assert math.isclose(geo["volume"], volume, rel_tol=1e-5), (
                        name,
                        key,
                        geo,
                    )
                    checks[key] = geo
                    views[key] = base64.b64decode(png)
            metrics = {}
            for view in ("angled", "top"):
                if view == "top":
                    await execute(f"frame({name!r}, True)")
                    for key in paths:
                        await execute(f"result=build({expr!r}, {key!r})")
                        views[key] = base64.b64decode(await preview())
                metrics[view] = {}
                for key, raw in views.items():
                    (output / f"{name}-{view}-{key}.png").write_bytes(raw)
                    if key != "EXACT":
                        stats = check_images(views["EXACT"], raw)
                        metrics[view][key] = stats
                        assert stats["iou"] >= 0.9999 and stats["rgb_mae"] <= 0.001, (
                            stats
                        )
            medians = {
                k: list(map(statistics.median, zip(*rows))) for k, rows in times.items()
            }
            row = dict(
                case=name,
                median_build_total_ms=medians,
                geometry=checks,
                images=metrics,
                samples_build_total_ms=times,
            )
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
