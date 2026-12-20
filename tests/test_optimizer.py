# SPDX-License-Identifier: GPL-2.0-or-later
"""Run real Blender sessions against a temporary optimizer cache."""
import asyncio
import json
import os
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(root, fail=False, cached=False):
    env = dict(os.environ)
    env.pop("BLENDER_SOLIDS_PATH", None)
    env.pop("BLENDER_SOLIDS_AUTO", None)
    if fail or cached:
        env["UV"] = str(root / "missing-uv")
    config = StdioServerParameters(command="fast-blender-mcp", env=env)
    async with stdio_client(config) as streams, ClientSession(*streams) as client:
        await client.initialize()
        setup = await client.call_tool("execute", {"code": f"""
import optimizer
from pathlib import Path
optimizer.cache_root = lambda: Path({str(root)!r})
"""})
        assert not setup.isError
        reply = await client.call_tool("execute", {"code": """
from solids import box, cylinder, m
result = [m.__file__, box(4,4,1).cut(cylinder(.3,2), [(0,0,0)]).commit('Plate')]
"""})
        if fail:
            assert reply.isError and "Cannot install" in reply.content[0].text
            assert not (await client.call_tool("inspect_scene", {})).isError
        else:
            assert not reply.isError, reply.content[0].text
            path, plate = json.loads(reply.content[0].text)["result"]
            assert Path(path).is_relative_to(root)
            assert plate["route"] == "profile" and plate["euler"] == 0


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        await check(root, fail=True)
        await check(root)
        await check(root, cached=True)
        print("PASS failure recovery, automatic installation and offline reuse")


if __name__ == "__main__":
    asyncio.run(main())
