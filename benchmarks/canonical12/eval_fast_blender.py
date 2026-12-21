# SPDX-License-Identifier: GPL-3.0-or-later
# Multi-model LLM evaluation harness for fast-blender-mcp, adapted from
# wrong-nebula/sculta (https://github.com/wrong-nebula/sculta, commit b3771a1bf0fa4f49a01517f9fd2a080230b3bc8c).
"""Multi-model LLM evaluation harness for fast-blender-mcp on the Canonical 12 tasks.

Supports local Codex CLI (`codex`, `codex:<model>`), Antigravity CLI (`agy`, `agy:<model>`),
and OpenRouter models (`anthropic/...`, `google/...`, `openai/...`).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from eval_baseline import (  # noqa: E402
    MODELS,
    classify_failure,
    count_toks,
    extract_python,
)
from llm_providers import call_llm, load_openrouter_key, parse_provider_model  # noqa: E402
from tasks import REF_DIR, TASK_BY_ID, TASKS, TaskSpec  # noqa: E402
from verify import VerifyResult, verify_mesh  # noqa: E402

RESULTS_DIR = HERE / "results"

SYSTEM_PROMPT_FAST_BLENDER = """You are a 3D modeling agent writing Blender Python (`bpy` / `bmesh` / `solids`) for `fast-blender-mcp`.
Available fast solid-modeling helper (preferred for Z-aligned prisms & batched boolean cuts):
  from solids import box, cylinder
  box(x, y, z) / cylinder(radius, height, segments=32)
  .cut(tool, at=[(x, y, z), ...])  # centered Z-aligned cuts
  .commit(name, force_3d=False, location=(0, 0, 0)) -> {name, route, volume, triangles, euler, dims, center, boundary_edges, non_manifold_edges, inconsistent_winding_edges}

Requirements:
- Start from an empty scene (`bpy.ops.wm.read_factory_settings(use_empty=True)`).
- Use right-handed Z-up coordinates in meters.
- Export the final mesh to the filepath stored in global variable `OUT_PATH` using:
  `bpy.ops.export_scene.gltf(filepath=OUT_PATH, export_format='GLB', export_yup=False)`
- Output ONLY a single ```python ... ``` code block (no prose outside the block)."""


class PersistentFastBlenderRunner:
    """Thread-safe wrapper around one persistent fast-blender-mcp stdio session."""

    def __init__(self, output_dir: Path):
        self._output_dir = output_dir
        self._loop = asyncio.new_event_loop()
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._stop_fut: Optional[asyncio.Future] = None
        self._session: Optional[ClientSession] = None
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=30)

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._serve())

    async def _serve(self):
        env = dict(os.environ)
        env["BLENDER_OUTPUT"] = str(self._output_dir)
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "fast_blender_mcp.server"],
            env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await session.call_tool("inspect_scene", {})
                self._session = session
                self._stop_fut = self._loop.create_future()
                self._ready.set()
                await self._stop_fut

    def execute(self, code: str, out_path: Path) -> Tuple[bool, str, float]:
        wrapped = f"OUT_PATH = {str(out_path)!r}\n" + code
        with self._lock:
            fut = asyncio.run_coroutine_threadsafe(self._call(wrapped, out_path), self._loop)
            return fut.result(timeout=60)

    async def _call(self, code: str, out_path: Path) -> Tuple[bool, str, float]:
        assert self._session is not None
        t0 = time.perf_counter()
        res = await self._session.call_tool("execute", {"code": code})
        dt = (time.perf_counter() - t0) * 1000.0
        text = "\n".join(getattr(b, "text", "") for b in res.content).strip()
        ok = (not res.isError) and out_path.exists() and out_path.stat().st_size > 0
        if not ok and not text:
            text = "Script did not export a non-empty GLB at OUT_PATH."
        return ok, text, dt

    def close(self):
        if self._stop_fut and not self._stop_fut.done():
            self._loop.call_soon_threadsafe(self._stop_fut.set_result, None)
        self._thread.join(timeout=5)


def evaluate_task(
    api_key: str,
    runner: PersistentFastBlenderRunner,
    model: str,
    task: TaskSpec,
    max_turns: int = 3,
    effort: Optional[str] = "low",
) -> Dict[str, Any]:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT_FAST_BLENDER},
        {"role": "user", "content": task.prompt},
    ]
    ref_path = REF_DIR / f"{task.id}.glb"
    turns: List[Dict[str, Any]] = []
    tot_in = tot_out = tot_tik = 0
    tot_exec_ms = tot_llm_ms = 0.0
    final_vr: Optional[VerifyResult] = None
    final_tax = "unknown"

    with tempfile.TemporaryDirectory(prefix=f"fbm_{task.id}_") as tmp:
        for turn in range(1, max_turns + 1):
            reply, meta = call_llm(model, messages, api_key=api_key, effort=effort)
            tot_llm_ms += meta.get("latency_ms", 0.0)
            tot_in += meta.get("prompt_tokens", 0)
            tot_out += meta.get("completion_tokens", 0)
            tot_tik += count_toks(reply)

            code = extract_python(reply)
            out_glb = Path(tmp) / f"turn_{turn}.glb"
            exec_ok, diag, exec_ms = runner.execute(code, out_glb)
            tot_exec_ms += exec_ms

            vr = (
                verify_mesh(out_glb, ref_path, expected_bbox=task.expected_bbox)
                if exec_ok
                else None
            )
            tax = classify_failure(exec_ok, diag, vr)
            final_vr, final_tax = vr, tax
            turns.append({
                "turn": turn,
                "exec_ok": exec_ok,
                "exec_ms": round(exec_ms, 2),
                "llm_ms": round(meta.get("latency_ms", 0.0), 2),
                "taxonomy": tax,
                "verify": asdict(vr) if vr else None,
            })
            if vr and vr.passed:
                break

            feedback = (
                f"Execution failed:\n{diag[-800:]}"
                if not exec_ok
                else f"Mesh verification failed: {', '.join(vr.fail_reasons)} "
                f"(bbox={vr.bbox_min}..{vr.bbox_max}, iou={vr.volumetric_iou:.3f}, "
                f"watertight={vr.watertight}, nm_edges={vr.non_manifold_edges}). Fix and output the complete corrected script."
            )
            messages.append({"role": "assistant", "content": reply})
            messages.append({"role": "user", "content": feedback})

    return {
        "backend": "fast_blender_mcp",
        "model": model,
        "task_id": task.id,
        "category": task.category,
        "passed": bool(final_vr and final_vr.passed),
        "turns_used": len(turns),
        "taxonomy": final_tax,
        "prompt_tokens": tot_in,
        "completion_tokens": tot_out,
        "tiktoken_output": tot_tik,
        "exec_ms": round(tot_exec_ms, 2),
        "llm_ms": round(tot_llm_ms, 2),
        "final_verify": asdict(final_vr) if final_vr else None,
        "turns": turns,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate LLMs (codex CLI, agy CLI, or OpenRouter) on fast-blender-mcp."
    )
    parser.add_argument(
        "--models",
        nargs="+",
        default=["codex", "agy"],
        help="Model specs: e.g. 'codex', 'codex:gpt-5.4', 'agy', 'agy:Gemini Neon (Medium)', or OpenRouter IDs.",
    )
    parser.add_argument(
        "--tasks",
        nargs="+",
        default=None,
        help="Subset of task IDs to run (default: all 12 canonical tasks).",
    )
    parser.add_argument("--effort", default="low", help="Reasoning effort (none|low|medium|high).")
    parser.add_argument("--max-turns", type=int, default=3, help="Max repair turns per task.")
    parser.add_argument("--out", default=None, help="Output JSON path (default: results/fast_blender_mcp.json).")
    args = parser.parse_args()

    needs_openrouter = any(parse_provider_model(m)[0] == "openrouter" for m in args.models)
    api_key = load_openrouter_key() if needs_openrouter else ""

    selected_tasks = [TASK_BY_ID[tid] for tid in args.tasks] if args.tasks else TASKS
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = Path(args.out) if args.out else RESULTS_DIR / "fast_blender_mcp.json"

    with tempfile.TemporaryDirectory(prefix="fbm_eval_out_") as out_dir:
        runner = PersistentFastBlenderRunner(Path(out_dir))
        try:
            records = []
            for model in args.models:
                print(f"=== Evaluating {model} on fast-blender-mcp ({len(selected_tasks)} tasks) ===")
                for task in selected_tasks:
                    rec = evaluate_task(
                        api_key,
                        runner,
                        model,
                        task,
                        max_turns=args.max_turns,
                        effort=args.effort,
                    )
                    records.append(rec)
                    status = "PASS" if rec["passed"] else f"FAIL({rec['taxonomy']})"
                    iou = rec["final_verify"]["volumetric_iou"] if rec["final_verify"] else 0.0
                    print(
                        f"  {task.id:18s} {status:20s} turns={rec['turns_used']} "
                        f"iou={iou:.4f} exec={rec['exec_ms']:6.1f}ms llm={rec['llm_ms']/1000:5.1f}s "
                        f"in={rec['prompt_tokens']} out={rec['completion_tokens']}"
                    )
            out_file.write_text(json.dumps(records, indent=2))
            passed = sum(1 for r in records if r["passed"])
            print(f"\nSaved {len(records)} trials ({passed}/{len(records)} PASS) to {out_file}")
        finally:
            runner.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
