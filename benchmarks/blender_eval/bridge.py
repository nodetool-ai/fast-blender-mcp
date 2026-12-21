# SPDX-License-Identifier: GPL-2.0-or-later
"""Lightweight persistent TCP-to-stdio MCP bridge for agentic Blender MCP evaluations."""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import socket
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def serve(port: int, cmd: str, cmd_args: list[str], env_extra: dict[str, str], log_file: Path, img_dir: Path, setup_code: str = ""):
    log_file.parent.mkdir(parents=True, exist_ok=True)
    img_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update(env_extra)
    params = StdioServerParameters(command=cmd, args=cmd_args, env=env)
    lock = asyncio.Lock()
    img_counter = [0]

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_res = await session.list_tools()
            tools_list = [
                {"name": t.name, "description": t.description or "", "inputSchema": t.inputSchema}
                for t in tools_res.tools
            ]
            if setup_code.strip():
                await session.call_tool("execute", {"code": setup_code})

            with log_file.open("a") as f:
                f.write(json.dumps({
                    "event": "init",
                    "ts": time.time(),
                    "tool_count": len(tools_list),
                    "schema_chars": len(json.dumps(tools_list)),
                }) + "\n")

            async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
                try:
                    raw = await reader.readline()
                    if not raw:
                        return
                    req = json.loads(raw.decode("utf-8"))
                    action = req.get("action")
                    if action == "tools":
                        resp = {"ok": True, "tools": tools_list}
                    elif action == "call":
                        tool = req["tool"]
                        args = req.get("arguments", {})
                        async with lock:
                            t0 = time.perf_counter()
                            try:
                                result = await session.call_tool(tool, args)
                                dt = (time.perf_counter() - t0) * 1000.0
                                blocks = []
                                saved_imgs = []
                                for b in result.content:
                                    bt = getattr(b, "type", None)
                                    if bt == "text":
                                        blocks.append({"type": "text", "text": b.text})
                                    elif bt == "image":
                                        img_counter[0] += 1
                                        mime = getattr(b, "mimeType", "image/png") or "image/png"
                                        ext = "jpg" if "jpeg" in mime else "png"
                                        p = img_dir / f"{img_counter[0]:02d}_{tool}.{ext}"
                                        raw_bytes = base64.b64decode(b.data)
                                        p.write_bytes(raw_bytes)
                                        saved_imgs.append(str(p))
                                        blocks.append({"type": "image", "saved_path": str(p), "bytes": len(raw_bytes)})
                                resp = {"ok": True, "isError": bool(result.isError), "duration_ms": round(dt, 2), "content": blocks}
                                with log_file.open("a") as f:
                                    f.write(json.dumps({
                                        "event": "call",
                                        "ts": time.time(),
                                        "tool": tool,
                                        "duration_ms": round(dt, 2),
                                        "isError": bool(result.isError),
                                        "args_chars": len(json.dumps(args)),
                                        "resp_chars": len(json.dumps(blocks)),
                                        "saved_images": saved_imgs,
                                    }) + "\n")
                            except Exception as e:
                                dt = (time.perf_counter() - t0) * 1000.0
                                resp = {"ok": False, "isError": True, "duration_ms": round(dt, 2), "error": repr(e)}
                                with log_file.open("a") as f:
                                    f.write(json.dumps({
                                        "event": "call_error",
                                        "ts": time.time(),
                                        "tool": tool,
                                        "duration_ms": round(dt, 2),
                                        "error": repr(e),
                                    }) + "\n")
                    else:
                        resp = {"ok": False, "error": f"Unknown action: {action}"}
                    writer.write((json.dumps(resp) + "\n").encode("utf-8"))
                    await writer.drain()
                finally:
                    writer.close()
                    await writer.wait_closed()

            server = await asyncio.start_server(handle, "127.0.0.1", port)
            print(f"BRIDGE_READY port={port} tools={len(tools_list)}", flush=True)
            async with server:
                await server.serve_forever()


def send_req(port: int, payload: dict) -> dict:
    with socket.create_connection(("127.0.0.1", port), timeout=180) as sock:
        sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
            if b"\n" in data:
                break
    return json.loads(b"".join(chunks).decode("utf-8"))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="sub", required=True)
    ps = sub.add_parser("serve")
    ps.add_argument("--port", type=int, required=True)
    ps.add_argument("--cmd", required=True)
    ps.add_argument("--args-json", default="[]")
    ps.add_argument("--env-json", default="{}")
    ps.add_argument("--log-file", required=True)
    ps.add_argument("--img-dir", required=True)
    ps.add_argument("--setup-file", default="")

    pt = sub.add_parser("tools")
    pt.add_argument("--port", type=int, required=True)

    pc = sub.add_parser("call")
    pc.add_argument("--port", type=int, required=True)
    pc.add_argument("--tool", required=True)
    pc.add_argument("--args", default="{}")
    pc.add_argument("--args-file", default="")

    args = p.parse_args()
    if args.sub == "serve":
        setup = Path(args.setup_file).read_text() if args.setup_file else ""
        asyncio.run(serve(
            args.port, args.cmd, json.loads(args.args_json), json.loads(args.env_json),
            Path(args.log_file), Path(args.img_dir), setup,
        ))
    elif args.sub == "tools":
        print(json.dumps(send_req(args.port, {"action": "tools"}), indent=2))
    elif args.sub == "call":
        targs = json.loads(Path(args.args_file).read_text()) if args.args_file else json.loads(args.args)
        print(json.dumps(send_req(args.port, {"action": "call", "tool": args.tool, "arguments": targs}), indent=2))


if __name__ == "__main__":
    main()
