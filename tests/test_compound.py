# SPDX-License-Identifier: GPL-2.0-or-later
"""Integration tests for solids.commit() metadata, compound execute(), and worker pre-warming."""

import asyncio
import base64
import io
import json
import math
import os
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image


def _approx_vec(actual, expected, tol=1e-5):
    return len(actual) == len(expected) and all(
        math.isclose(a, b, rel_tol=tol, abs_tol=tol) for a, b in zip(actual, expected)
    )


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ)
        env["BLENDER_OUTPUT"] = tmp
        config = StdioServerParameters(command="fast-blender-mcp", env=env)

        async with stdio_client(config) as streams, ClientSession(*streams) as client:
            await client.initialize()

            # 1. Pre-warmed worker: after a brief pause for background Blender startup,
            # the very first tool call should already be warm and fast.
            await asyncio.sleep(1.5)
            t0 = time.perf_counter()
            first = await client.call_tool("inspect_scene", {})
            first_ms = 1000.0 * (time.perf_counter() - t0)
            assert not first.isError, first.content[0].text
            first_data = json.loads(first.content[0].text)
            assert "objects" in first_data
            assert first_ms < 500.0, f"Expected pre-warmed first inspect_scene < 500 ms, got {first_ms:.1f} ms"
            print(f"pre-warmed first inspect_scene: {first_ms:.1f} ms")

            # 2. Default execute() without save/preview_mode returns a single JSON text block.
            plain = await client.call_tool("execute", {"code": "result = {'ok': 42}"})
            assert not plain.isError, plain.content[0].text
            assert len(plain.content) == 1 and plain.content[0].type == "text"
            plain_data = json.loads(plain.content[0].text)
            assert plain_data["result"] == {"ok": 42}
            assert "revision" in plain_data
            assert "saved" not in plain_data and "preview" not in plain_data

            # 3. Single-shot compound execute(): build solid with location offset, save .blend,
            # and render clay quad preview in ONE MCP call.
            t1 = time.perf_counter()
            compound = await client.call_tool(
                "execute",
                {
                    "code": """
from solids import box, cylinder
result = box(6, 4, 1).cut(cylinder(0.3, 2), [(-1, 0, 0), (1, 0, 0)]).commit(
    "Bracket", location=(1.5, -2.0, 0.5)
)
""",
                    "save": "oneshot.blend",
                    "overwrite": True,
                    "preview_mode": "clay",
                    "preview_view": "quad",
                    "preview_width": 384,
                    "preview_samples": 1,
                    "preview_target": "Bracket",
                },
            )
            compound_ms = 1000.0 * (time.perf_counter() - t1)
            assert not compound.isError, compound.content[0].text
            assert len(compound.content) == 2, f"Expected 2 content blocks, got {len(compound.content)}"
            text_block, img_block = compound.content
            assert text_block.type == "text"
            assert img_block.type == "image" and img_block.mimeType == "image/png"

            payload = json.loads(text_block.text)
            assert "preview" not in payload
            assert "revision" in payload

            # Verify solids.commit() enriched metadata
            res = payload["result"]
            for key in (
                "name",
                "route",
                "volume",
                "triangles",
                "euler",
                "dims",
                "center",
                "boundary_edges",
                "non_manifold_edges",
                "inconsistent_winding_edges",
            ):
                assert key in res, f"Missing key {key!r} in commit() result"
            assert res["name"] == "Bracket"
            assert res["route"] == "profile"
            assert _approx_vec(res["dims"], [6.0, 4.0, 1.0]), f"Unexpected dims: {res['dims']}"
            assert _approx_vec(res["center"], [1.5, -2.0, 0.5]), f"Unexpected center: {res['center']}"
            assert res["boundary_edges"] == 0
            assert res["non_manifold_edges"] == 0
            assert res["inconsistent_winding_edges"] == 0

            # Cross-check against inspect_scene(geometry=True)
            insp = await client.call_tool("inspect_scene", {"name": "Bracket", "geometry": True})
            assert not insp.isError, insp.content[0].text
            geo = json.loads(insp.content[0].text)["geometry"]
            assert geo["triangles"] == res["triangles"]
            assert geo["boundary_edges"] == res["boundary_edges"] == 0
            assert geo["non_manifold_edges"] == res["non_manifold_edges"] == 0
            assert geo["inconsistent_winding_edges"] == res["inconsistent_winding_edges"] == 0

            # Verify saved .blend file
            saved = payload["saved"]
            blend_path = Path(saved["path"])
            assert blend_path == (Path(tmp) / "oneshot.blend").resolve()
            assert blend_path.is_file()
            assert saved["bytes"] > 0 and blend_path.stat().st_size == saved["bytes"]

            # Verify inline PNG image block
            img = Image.open(io.BytesIO(base64.b64decode(img_block.data))).convert("RGB")
            assert img.width == 384 and img.height > 384
            assert max(hi - lo for lo, hi in img.getextrema()) > 60
            print(f"compound execute (build+save+quad clay 384px): {compound_ms:.1f} ms, img={img.size}, blend={saved['bytes']} B")

            # Verify overwrite=False guard still triggers in compound execute
            dup = await client.call_tool(
                "execute",
                {"code": "result = 1", "save": "oneshot.blend", "overwrite": False},
            )
            assert dup.isError and "overwrite=True" in dup.content[0].text

            # Bad arguments must be rejected before the code runs
            async def revision():
                state = await client.call_tool("inspect_scene", {})
                return json.loads(state.content[0].text)["revision"]

            before = await revision()
            for bad, hint in (
                ({"preview_mode": "camera", "preview_samples": 65}, "samples 1..64"),
                ({"preview_mode": "clay", "preview_width": 4096}, "width 64..2048"),
                ({"preview_mode": "clay", "preview_view": "quad", "preview_width": 385}, "even width"),
                ({"preview_mode": "camera", "preview_target": "Bracket"}, "diagnostic mode"),
                ({"save": "nested/bad.blend"}, "basename"),
                ({"save": "oneshot.blend"}, "overwrite=True"),
            ):
                reply = await client.call_tool(
                    "execute", {"code": "bpy.data.meshes.new('MustNotExist')", **bad}
                )
                assert reply.isError and hint in reply.content[0].text, (bad, reply.content[0].text)
            assert await revision() == before
            check = await client.call_tool(
                "execute", {"code": "result = 'MustNotExist' in bpy.data.meshes"}
            )
            assert json.loads(check.content[0].text)["result"] is False

            # A preview that fails after the code ran keeps the result and the saved file
            late = await client.call_tool(
                "execute",
                {
                    "code": "result = 'kept'",
                    "save": "late.blend",
                    "preview_mode": "clay",
                    "preview_target": "Missing",
                },
            )
            assert not late.isError, late.content[0].text
            late_data = json.loads(late.content[0].text)
            assert late_data["result"] == "kept" and "Missing" in late_data["preview_error"]
            assert Path(late_data["saved"]["path"]).is_file()

            # Saved projects must not contain the home folder
            # The earlier saves cleaned the session. Write an uncompressed copy to read its bytes.
            copy = str(Path(tmp) / "private.blend")
            private = await client.call_tool(
                "execute",
                {
                    "code": f"bpy.ops.wm.save_as_mainfile(filepath={copy!r}, copy=True, compress=False)"
                },
            )
            assert not private.isError, private.content[0].text
            data = (Path(tmp) / "private.blend").read_bytes()
            assert data.startswith(b"BLENDER")
            home = os.fsencode(os.path.expanduser("~"))
            assert home not in data.replace(os.fsencode(str(Path(tmp).resolve())), b"")

            print("PASS")


if __name__ == "__main__":
    asyncio.run(main())
