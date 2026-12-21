# SPDX-License-Identifier: GPL-3.0-or-later
"""Unified LLM provider adapter supporting Codex CLI (`codex`), Antigravity CLI (`agy`), and OpenRouter."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def format_messages_prompt(messages: List[Dict[str, str]]) -> str:
    """Flatten chat messages into a single structured prompt for CLI agents."""
    parts: List[str] = []
    for msg in messages:
        role = msg.get("role", "user").upper()
        content = (msg.get("content") or "").strip()
        if not content:
            continue
        if role == "SYSTEM":
            parts.append(f"SYSTEM INSTRUCTIONS:\n{content}")
        elif role == "USER":
            parts.append(f"USER:\n{content}")
        elif role == "ASSISTANT":
            parts.append(f"PREVIOUS ASSISTANT RESPONSE:\n{content}")
        else:
            parts.append(f"{role}:\n{content}")
    parts.append(
        "IMPORTANT: Do NOT call any tools, read files, or run commands. "
        "Respond directly with the requested code block only."
    )
    return "\n\n---\n\n".join(parts)


def parse_provider_model(model_spec: str) -> Tuple[str, Optional[str]]:
    """Parse 'codex', 'codex:gpt-5.4', 'agy', 'agy:Gemini Neon (Medium)', or OpenRouter model id."""
    spec = model_spec.strip()
    env_provider = os.environ.get("EVAL_PROVIDER", "").strip().lower()
    if spec == "codex":
        return "codex", None
    if spec.startswith("codex:"):
        return "codex", spec.split(":", 1)[1].strip() or None
    if spec == "agy":
        return "agy", None
    if spec.startswith("agy:"):
        return "agy", spec.split(":", 1)[1].strip() or None
    if spec.startswith("openrouter:"):
        return "openrouter", spec.split(":", 1)[1].strip()
    if env_provider in ("codex", "agy"):
        return env_provider, spec or None
    return "openrouter", spec


def call_codex(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    effort: Optional[str] = None,
    timeout: int = 180,
) -> Tuple[str, Dict[str, Any]]:
    codex_bin = os.environ.get("CODEX_BIN") or shutil.which("codex")
    if not codex_bin:
        raise RuntimeError("codex CLI not found on PATH (set CODEX_BIN to override)")

    cmd = [
        codex_bin,
        "exec",
        "--ephemeral",
        "--skip-git-repo-check",
        "--ignore-user-config",
        "--sandbox",
        "read-only",
        "--json",
    ]
    if model:
        cmd.extend(["-m", model])
    if effort and effort != "none":
        cmd.extend(["-c", f"model_reasoning_effort={effort}"])
    cmd.append("-")

    prompt = format_messages_prompt(messages)
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        input=prompt,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    dt_ms = (time.perf_counter() - t0) * 1000.0

    last_text = ""
    usage: Dict[str, Any] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "item.completed":
            item = ev.get("item") or {}
            if item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                last_text = item["text"]
        elif ev.get("type") == "turn.completed" and isinstance(ev.get("usage"), dict):
            usage = ev["usage"]

    if proc.returncode != 0 and not last_text:
        err = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise RuntimeError(f"codex exec failed (rc={proc.returncode}): {err}")

    return last_text, {
        "provider": "codex",
        "prompt_tokens": int(usage.get("input_tokens", 0)),
        "completion_tokens": int(usage.get("output_tokens", 0)),
        "cached_input_tokens": int(usage.get("cached_input_tokens", 0)),
        "reasoning_tokens": int(usage.get("reasoning_output_tokens", 0)),
        "latency_ms": dt_ms,
    }


def call_agy(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    effort: Optional[str] = None,
    timeout: int = 180,
) -> Tuple[str, Dict[str, Any]]:
    agy_bin = os.environ.get("AGY_BIN") or shutil.which("agy")
    if not agy_bin:
        raise RuntimeError("agy CLI not found on PATH (set AGY_BIN to override)")

    prompt = format_messages_prompt(messages)
    cmd = [
        agy_bin,
        "--output-format",
        "json",
        "--disable-slash-commands",
        "--sandbox",
    ]
    if model:
        cmd.extend(["--model", model])
    if effort:
        cmd.extend(["--effort", effort])
    cmd.append(f"-p={prompt}")

    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    dt_ms = (time.perf_counter() - t0) * 1000.0

    data: Optional[Dict[str, Any]] = None
    for line in reversed(proc.stdout.splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                data = json.loads(line)
                break
            except json.JSONDecodeError:
                continue

    if data is None or (proc.returncode != 0 and not data.get("response")):
        err = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise RuntimeError(f"agy failed (rc={proc.returncode}): {err}")

    usage = data.get("usage") or {}
    return str(data.get("response") or ""), {
        "provider": "agy",
        "prompt_tokens": int(usage.get("input_tokens", 0)),
        "completion_tokens": int(usage.get("output_tokens", 0)),
        "cached_input_tokens": int(usage.get("cache_read_tokens", 0)),
        "reasoning_tokens": int(usage.get("thinking_tokens", 0)),
        "latency_ms": dt_ms,
    }


def load_openrouter_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if key:
        return key
    for base in (Path(__file__).resolve().parent.parent, Path(__file__).resolve().parent.parent.parent):
        local_env = base / ".env"
        if local_env.exists():
            for line in local_env.read_text().splitlines():
                if line.startswith("OPENROUTER_API_KEY="):
                    return line.split("=", 1)[1].strip()
    raise RuntimeError("OPENROUTER_API_KEY not found in environment or .env file")


def call_openrouter_api(
    api_key: str,
    model: str,
    messages: List[Dict[str, str]],
    max_tokens: int = 3200,
    temperature: float = 0.0,
    effort: Optional[str] = None,
) -> Tuple[str, Dict[str, Any]]:
    if effort == "none" or (effort is None and "hy4" in model):
        reasoning_cfg: Dict[str, Any] = {"enabled": False}
    else:
        reasoning_cfg = {"effort": effort or "low"}
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "reasoning": reasoning_cfg,
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/nodetool-ai/fast-blender-mcp",
            "X-Title": "fast-blender-mcp-bench",
        },
        method="POST",
    )
    last_err = None
    for attempt in range(2):
        try:
            t0 = time.perf_counter()
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            dt_ms = (time.perf_counter() - t0) * 1000.0
            choice = raw["choices"][0]["message"]
            content = choice.get("content") or ""
            usage = raw.get("usage") or {}
            return content, {
                "provider": "openrouter",
                "prompt_tokens": int(usage.get("prompt_tokens", 0)),
                "completion_tokens": int(usage.get("completion_tokens", 0)),
                "latency_ms": dt_ms,
            }
        except Exception as e:
            last_err = e
            if attempt == 0:
                time.sleep(2.0)
    raise RuntimeError(f"OpenRouter call failed for {model}: {last_err}")


def call_llm(
    model_spec: str,
    messages: List[Dict[str, str]],
    *,
    api_key: str = "",
    max_tokens: int = 3200,
    temperature: float = 0.0,
    effort: Optional[str] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Route a completion request to codex CLI, agy CLI, or OpenRouter."""
    provider, model_name = parse_provider_model(model_spec)
    if provider == "codex":
        return call_codex(messages, model=model_name, effort=effort)
    if provider == "agy":
        return call_agy(messages, model=model_name, effort=effort)
    key = api_key or load_openrouter_key()
    assert model_name is not None
    return call_openrouter_api(
        key,
        model_name,
        messages,
        max_tokens=max_tokens,
        temperature=temperature,
        effort=effort,
    )
