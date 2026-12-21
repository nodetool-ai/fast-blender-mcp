# SPDX-License-Identifier: GPL-2.0-or-later
"""End-to-end agentic Blender MCP evaluation harness for `codex` and `agy` CLIs.

Runs real tool-using `codex` / `agy` agents against a live `fast-blender-mcp` stdio server
across realistic Blender workflows (multi-part assemblies, PBR materials, lighting, camera
framing, visual preview inspection, iterative scene editing, and `.blend` export), then
independently scores each `.blend` across 5 axes with `verify_scene.py`.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from scenes import BLENDER_TASKS, TASK_BY_ID, BlenderTask  # noqa: E402
from verify_scene import verify_blend_scene  # noqa: E402

BRIDGE_PY = HERE / "bridge.py"
RESULTS_DIR = HERE / "results"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def parse_agent(spec: str) -> Tuple[str, Optional[str]]:
    if spec == "codex":
        return "codex", None
    if spec.startswith("codex:"):
        return "codex", spec.split(":", 1)[1].strip() or None
    if spec == "agy":
        return "agy", None
    if spec.startswith("agy:"):
        return "agy", spec.split(":", 1)[1].strip() or None
    raise ValueError(f"Unsupported agent spec {spec!r}. Use 'codex', 'codex:<model>', 'agy', or 'agy:<model>'.")


def build_agent_prompt(task: BlenderTask, port: int, out_dir: Path, blend_name: str, mcp_kind: str = "fast") -> str:
    py = sys.executable
    blend_abs = out_dir / blend_name
    if mcp_kind == "stock":
        save_hint = (
            f"Save your final `.blend` file to `{blend_abs}` "
            f"(e.g. via `bpy.ops.wm.save_as_mainfile(filepath={str(blend_abs)!r})` in `execute_blender_code`)."
        )
        server_label = "stock `blender-mcp`"
    elif mcp_kind == "rust":
        save_hint = (
            f"Save your final `.blend` file to `{blend_abs}` "
            f"(e.g. via the `file` tool with `action=\"save\"` and `path={str(blend_abs)!r}`)."
        )
        server_label = "`rust-blender-mcp`"
    else:
        save_hint = f"Save your final `.blend` file as `{blend_name}` (BLENDER_OUTPUT is already set to `{out_dir}`)."
        server_label = "`fast-blender-mcp`"
    return f"""You are a 3D artist/engineer using {server_label} through a local MCP bridge on port `{port}`.

RULES:
- Do NOT read source files in the repository. Discover MCP tools strictly via the bridge `tools` command.
- Perform all Blender operations exclusively through the MCP bridge on port `{port}`.
- {save_hint}

MCP BRIDGE COMMANDS:
1. List tools & schemas:
   `{py} {BRIDGE_PY} tools --port {port}`
2. Call a tool:
   `{py} {BRIDGE_PY} call --port {port} --tool <TOOL_NAME> --args '<JSON>'`
   (Or write JSON args to `{out_dir}/args.json` and pass `--args-file {out_dir}/args.json`.)

TASK — {task.title} (`{task.id}`):
{task.prompt}

Finish with a brief confirmation of the saved file and preview check."""


def run_agent_cli(agent: str, model: Optional[str], effort: str, prompt: str, work_dir: Path, timeout: int = 300) -> Dict[str, Any]:
    t0 = time.perf_counter()
    if agent == "codex":
        bin_path = os.environ.get("CODEX_BIN") or shutil.which("codex")
        if not bin_path:
            raise RuntimeError("codex CLI not found on PATH")
        cmd = [
            bin_path,
            "exec",
            "--ephemeral",
            "--skip-git-repo-check",
            "--ignore-user-config",
            "--dangerously-bypass-approvals-and-sandbox",
            "--json",
            "-C",
            str(work_dir),
        ]
        if model:
            cmd.extend(["-m", model])
        if effort and effort != "none":
            cmd.extend(["-c", f"model_reasoning_effort={effort}"])
        cmd.append("-")
        try:
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {
                "rc": -1,
                "timed_out": True,
                "wall_s": round(time.perf_counter() - t0, 2),
                "turns": 0,
                "input_tokens": 0,
                "cache_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "total_tokens": 0,
            }
        wall_s = time.perf_counter() - t0
        in_tok = out_tok = cache_tok = reason_tok = turns = 0
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "turn.completed" and isinstance(ev.get("usage"), dict):
                u = ev["usage"]
                turns += 1
                in_tok += int(u.get("input_tokens", 0))
                out_tok += int(u.get("output_tokens", 0))
                cache_tok += int(u.get("cached_input_tokens", 0))
                reason_tok += int(u.get("reasoning_output_tokens", 0))
        return {
            "rc": proc.returncode,
            "wall_s": round(wall_s, 2),
            "turns": turns,
            "input_tokens": in_tok,
            "cache_tokens": cache_tok,
            "output_tokens": out_tok,
            "reasoning_tokens": reason_tok,
            "total_tokens": in_tok + out_tok,
        }

    if agent == "agy":
        bin_path = os.environ.get("AGY_BIN") or shutil.which("agy")
        if not bin_path:
            raise RuntimeError("agy CLI not found on PATH")
        cmd = [
            bin_path,
            "--output-format",
            "json",
            "--disable-slash-commands",
            "--dangerously-skip-permissions",
            "--add-dir",
            str(work_dir),
        ]
        if model:
            cmd.extend(["--model", model])
        if effort:
            cmd.extend(["--effort", effort])
        cmd.append(f"-p={prompt}")
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(work_dir))
        except subprocess.TimeoutExpired:
            return {
                "rc": -1,
                "timed_out": True,
                "wall_s": round(time.perf_counter() - t0, 2),
                "turns": 0,
                "input_tokens": 0,
                "cache_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "total_tokens": 0,
            }
        wall_s = time.perf_counter() - t0
        data: Dict[str, Any] = {}
        for line in reversed(proc.stdout.splitlines()):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    data = json.loads(line)
                    break
                except json.JSONDecodeError:
                    continue
        u = data.get("usage") or {}
        return {
            "rc": proc.returncode,
            "wall_s": round(wall_s, 2),
            "turns": int(data.get("num_turns", 0)),
            "input_tokens": int(u.get("input_tokens", 0)),
            "cache_tokens": int(u.get("cache_read_tokens", 0)),
            "output_tokens": int(u.get("output_tokens", 0)),
            "reasoning_tokens": int(u.get("thinking_tokens", 0)),
            "total_tokens": int(u.get("total_tokens", 0)),
        }

    raise ValueError(f"Unknown agent {agent}")


def summarize_mcp_log(log_file: Path) -> Dict[str, Any]:
    if not log_file.exists():
        return {"calls": 0, "errors": 0, "mcp_ms": 0.0, "tools_used": []}
    events = [json.loads(l) for l in log_file.read_text().splitlines() if l.strip()]
    calls = [e for e in events if e.get("event") in ("call", "call_error")]
    return {
        "calls": len(calls),
        "errors": sum(1 for c in calls if c.get("isError") or c.get("event") == "call_error"),
        "mcp_ms": round(sum(c.get("duration_ms", 0.0) for c in calls), 2),
        "tools_used": [c.get("tool") for c in calls],
    }


def start_stock_blender(stock_repo: Path, blender_port: int, trial_dir: Path) -> subprocess.Popen:
    addon_py = stock_repo / "addon.py"
    if not addon_py.is_file():
        raise FileNotFoundError(f"Stock blender-mcp addon.py not found at {addon_py}")
    launcher = trial_dir / "start_stock_blender.py"
    launcher.write_text(
        f"import importlib.util, sys, bpy\n"
        f"spec = importlib.util.spec_from_file_location('blender_mcp_addon', {str(addon_py)!r})\n"
        f"mod = importlib.util.module_from_spec(spec)\n"
        f"sys.modules['blender_mcp_addon'] = mod\n"
        f"spec.loader.exec_module(mod)\n"
        f"mod.register()\n"
        f"def _go():\n"
        f"    srv = getattr(bpy.types, 'blendermcp_server', None)\n"
        f"    if srv is None or not getattr(srv, 'running', False):\n"
        f"        if srv is None:\n"
        f"            bpy.types.blendermcp_server = mod.BlenderMCPServer(port={blender_port})\n"
        f"        bpy.types.blendermcp_server.start()\n"
        f"        bpy.context.scene.blendermcp_server_running = True\n"
        f"    print('STOCK_BLENDER_READY', flush=True)\n"
        f"    return None\n"
        f"bpy.app.timers.register(_go, first_interval=0.5)\n"
    )
    proc = subprocess.Popen(
        ["blender", "--factory-startup", "--python", str(launcher)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    assert proc.stdout is not None
    deadline = time.time() + 30.0
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            break
        if "STOCK_BLENDER_READY" in line or f"started on localhost:{blender_port}" in line:
            return proc
    proc.kill()
    raise RuntimeError("Stock Blender GUI failed to start BlenderMCPServer within 30s")


def run_trial(
    agent_spec: str,
    task: BlenderTask,
    effort: str,
    artifacts_dir: Path,
    timeout: int,
    mcp_kind: str = "fast",
    stock_repo: Optional[Path] = None,
    rust_bin: Optional[Path] = None,
) -> Dict[str, Any]:
    agent, model = parse_agent(agent_spec)
    safe_agent = agent_spec.replace(":", "_").replace("/", "_").replace(" ", "_")
    trial_dir = artifacts_dir / f"{mcp_kind}__{safe_agent}__{task.id}"
    trial_dir.mkdir(parents=True, exist_ok=True)
    log_file = trial_dir / "mcp_calls.jsonl"
    img_dir = trial_dir / "mcp_images"
    blend_name = f"{task.id}.blend"
    blend_path = trial_dir / blend_name
    port = free_port()

    setup_file = ""
    if task.setup_code:
        sf = trial_dir / "setup.py"
        sf.write_text(task.setup_code)
        setup_file = str(sf)

    stock_proc: Optional[subprocess.Popen] = None
    mcp_cmd = sys.executable
    if mcp_kind == "stock":
        if stock_repo is None:
            raise ValueError("--stock-repo (or BLENDER_MCP_REPO) is required for --mcp stock")
        blender_port = 9876
        stock_proc = start_stock_blender(stock_repo, blender_port, trial_dir)
        mcp_args = ["-m", "blender_mcp.server"]
        mcp_env = {
            "PYTHONPATH": str(stock_repo / "src"),
            "BLENDER_PORT": str(blender_port),
            "BLENDERMCP_NO_TELEMETRY": "1",
            "DISABLE_TELEMETRY": "true",
        }
    elif mcp_kind == "rust":
        if rust_bin is None or not rust_bin.is_file():
            raise ValueError("--rust-bin (or RUST_BLENDER_MCP_BIN) is required for --mcp rust")
        from fast_blender_mcp.server import find_blender
        blender_path = find_blender()
        mcp_cmd = str(rust_bin)
        mcp_args = ["--factory-startup", "--blender", blender_path, "--exec", "full"]
        mcp_env = {}
    else:
        mcp_args = ["-m", "fast_blender_mcp.server"]
        mcp_env = {"BLENDER_OUTPUT": str(trial_dir)}

    bridge_cmd = [
        sys.executable,
        str(BRIDGE_PY),
        "serve",
        "--port",
        str(port),
        "--cmd",
        mcp_cmd,
        "--args-json",
        json.dumps(mcp_args),
        "--env-json",
        json.dumps(mcp_env),
        "--log-file",
        str(log_file),
        "--img-dir",
        str(img_dir),
    ]
    if setup_file and mcp_kind == "fast":
        bridge_cmd.extend(["--setup-file", setup_file])

    bridge = subprocess.Popen(bridge_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    rust_launched_pid: Optional[int] = None
    try:
        ready = False
        assert bridge.stdout is not None
        for line in bridge.stdout:
            if line.startswith("BRIDGE_READY"):
                ready = True
                break
        if not ready:
            raise RuntimeError(f"MCP bridge failed to start: {bridge.stderr.read() if bridge.stderr else ''}")

        if mcp_kind == "rust":
            launch_out = subprocess.check_output(
                [
                    sys.executable,
                    str(BRIDGE_PY),
                    "call",
                    "--port",
                    str(port),
                    "--tool",
                    "session",
                    "--args",
                    json.dumps({"action": "launch", "headless": True}),
                ],
                text=True,
            )
            import re
            m = re.search(r"pid\s+(\d+)", launch_out)
            if m:
                rust_launched_pid = int(m.group(1))
            if setup_file:
                subprocess.run(
                    [
                        sys.executable,
                        str(BRIDGE_PY),
                        "call",
                        "--port",
                        str(port),
                        "--tool",
                        "exec",
                        "--args",
                        json.dumps({"code": task.setup_code}),
                    ],
                    check=True,
                    capture_output=True,
                )
            # Clear pre-launch setup calls from the agent's MCP call log
            if log_file.exists():
                lines = [l for l in log_file.read_text().splitlines() if '"event": "init"' in l]
                log_file.write_text("\n".join(lines) + ("\n" if lines else ""))

        if setup_file and mcp_kind == "stock":
            subprocess.run(
                [
                    sys.executable,
                    str(BRIDGE_PY),
                    "call",
                    "--port",
                    str(port),
                    "--tool",
                    "execute_blender_code",
                    "--args",
                    json.dumps({"code": task.setup_code}),
                ],
                check=True,
                capture_output=True,
            )

        prompt = build_agent_prompt(task, port, trial_dir, blend_name, mcp_kind=mcp_kind)
        cli_stats = run_agent_cli(agent, model, effort, prompt, trial_dir, timeout=timeout)
    finally:
        bridge.terminate()
        try:
            bridge.wait(timeout=5)
        except subprocess.TimeoutExpired:
            bridge.kill()
        if stock_proc is not None:
            stock_proc.terminate()
            try:
                stock_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                stock_proc.kill()
        if rust_launched_pid is not None:
            try:
                os.kill(rust_launched_pid, 15)
            except ProcessLookupError:
                pass

    mcp_stats = summarize_mcp_log(log_file)
    score = verify_blend_scene(task, blend_path, render_out=trial_dir / f"{task.id}_verify.png")
    return {
        "mcp_server": mcp_kind,
        "agent": agent_spec,
        "task_id": task.id,
        "category": task.category,
        "passed": score.passed,
        "score": asdict(score),
        "cli": cli_stats,
        "mcp": mcp_stats,
        "blend_path": str(blend_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Realistic agentic Blender MCP evals for codex and agy.")
    parser.add_argument("--mcp", choices=["fast", "stock", "rust"], default="fast", help="MCP server under test (fast, stock, or rust).")
    parser.add_argument("--stock-repo", default=os.environ.get("BLENDER_MCP_REPO", ""), help="Path to cloned ahujasid/blender-mcp repo (for --mcp stock).")
    parser.add_argument("--rust-bin", default=os.environ.get("RUST_BLENDER_MCP_BIN", ""), help="Path to rust-blender-mcp binary (for --mcp rust).")
    parser.add_argument("--models", nargs="+", default=["codex:gpt-6.3-astra", "agy:Gemini Neon (Medium)"], help="Agent specs (codex, codex:<model>, agy, agy:<model>).")
    parser.add_argument("--tasks", nargs="+", default=None, help=f"Subset of tasks: {', '.join(TASK_BY_ID.keys())}")
    parser.add_argument("--effort", default="low", help="Reasoning effort (none|low|medium|high).")
    parser.add_argument("--timeout", type=int, default=300, help="Per-task agent timeout in seconds.")
    parser.add_argument("--out", default=None, help="Output directory for results and verification renders.")
    args = parser.parse_args()

    selected = [TASK_BY_ID[t] for t in args.tasks] if args.tasks else BLENDER_TASKS
    out_dir = Path(args.out) if args.out else RESULTS_DIR / time.strftime(f"{args.mcp}_%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    stock_repo = Path(args.stock_repo) if args.stock_repo else None
    rust_bin = Path(args.rust_bin) if args.rust_bin else None

    records = []
    print(
        f"{'MCP':6s} {'Agent':12s} {'Task':20s} {'Pass':5s} {'Score':>6s} "
        f"{'Hyg':>4s} {'Geo':>4s} {'Mat':>4s} {'Vis':>4s} {'Bld':>4s} "
        f"{'Wall':>6s} {'MCP':>7s} {'Calls':>5s} {'Tokens':>8s}"
    )
    print("-" * 110)
    for agent_spec in args.models:
        for task in selected:
            rec = run_trial(
                agent_spec,
                task,
                args.effort,
                out_dir,
                args.timeout,
                mcp_kind=args.mcp,
                stock_repo=stock_repo,
                rust_bin=rust_bin,
            )
            records.append(rec)
            s = rec["score"]
            c = rec["cli"]
            m = rec["mcp"]
            print(
                f"{args.mcp:6s} {agent_spec:12s} {task.id:20s} {'PASS' if rec['passed'] else 'FAIL':5s} {s['total_score']:6.1f} "
                f"{s['hygiene_score']:4.0f} {s['geometry_score']:4.0f} {s['material_score']:4.0f} "
                f"{s['visual_score']:4.0f} {s['blend_score']:4.0f} "
                f"{c['wall_s']:5.1f}s {m['mcp_ms']:6.0f}ms {m['calls']:5d} {c['total_tokens']:8d}"
            )
            if s["issues"]:
                print(f"   issues: {'; '.join(s['issues'][:4])}")

    report_path = out_dir / "report.json"
    report_path.write_text(json.dumps(records, indent=2))
    passed = sum(1 for r in records if r["passed"])
    print("-" * 110)
    print(f"Summary: {passed}/{len(records)} PASS | Report saved to {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
