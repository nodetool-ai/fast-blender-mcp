# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the Canonical 12-Task benchmark through fast-blender-mcp and verify each mesh."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from tasks import EXPORT_FOOTER, HEADER_BPY, REF_DIR, TASKS  # noqa: E402
from verify import verify_mesh  # noqa: E402


async def run_all(strict_topology: bool = True) -> int:
    with tempfile.TemporaryDirectory(prefix="canonical12_") as tmp_dir:
        tmp = Path(tmp_dir)
        env = dict(os.environ)
        env["BLENDER_OUTPUT"] = str(tmp)
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "fast_blender_mcp.server"],
            env=env,
        )

        results = []
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                # Small warmup call to ensure worker is ready before timing tasks
                await session.call_tool("inspect_scene", {})

                for task in TASKS:
                    out_glb = tmp / f"{task.id}.glb"
                    code = (
                        f"OUT_PATH = {str(out_glb)!r}\n"
                        + HEADER_BPY
                        + "\n"
                        + task.ref_bpy
                        + "\n"
                        + EXPORT_FOOTER
                        + "\nresult = {'task': "
                        + repr(task.id)
                        + ", 'objects': len(bpy.data.objects)}\n"
                    )
                    t0 = time.perf_counter()
                    call_res = await session.call_tool("execute", {"code": code})
                    mcp_ms = (time.perf_counter() - t0) * 1000.0
                    if call_res.isError:
                        print(f"{task.id:18s} MCP_ERROR ({mcp_ms:6.1f} ms): {call_res.content[0].text}")
                        results.append((task, mcp_ms, None))
                        continue

                    ref_glb = REF_DIR / f"{task.id}.glb"
                    vres = verify_mesh(
                        out_glb,
                        ref_glb,
                        expected_bbox=task.expected_bbox,
                        strict_topology=strict_topology,
                    )
                    results.append((task, mcp_ms, vres))

        passed = 0
        total_ms = 0.0
        print(
            f"{'Task':18s} {'Cat':9s} {'Status':6s} {'MCP ms':>8s} "
            f"{'Verts':>6s} {'Faces':>6s} {'IoU':>6s} {'Chamfer':>9s} {'H99':>8s} {'NormC':>6s} {'BBoxErr':>8s}"
        )
        print("-" * 106)
        for task, mcp_ms, vres in results:
            total_ms += mcp_ms
            if vres is None:
                print(f"{task.id:18s} {task.category:9s} {'ERROR':6s} {mcp_ms:8.1f}")
                continue
            status = "PASS" if vres.passed else "FAIL"
            if vres.passed:
                passed += 1
            print(
                f"{task.id:18s} {task.category:9s} {status:6s} {mcp_ms:8.1f} "
                f"{vres.vertices:6d} {vres.faces:6d} {vres.volumetric_iou:6.4f} "
                f"{vres.chamfer:9.5f} {vres.hausdorff_99:8.5f} {vres.normal_consistency:6.4f} {vres.bbox_err:8.5f}"
            )
            if not vres.passed:
                print(f"   fail_reasons: {', '.join(vres.fail_reasons)}")

        print("-" * 106)
        print(f"Summary: {passed}/{len(TASKS)} PASS | Total MCP time: {total_ms:.1f} ms | Median: {sorted(r[1] for r in results)[len(results)//2]:.1f} ms")
        return 0 if passed == len(TASKS) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_all()))
