# Canonical 12-Task Exact-Dimension Benchmark & Multi-Model LLM Evals

## Attribution

`tasks.py`, `verify.py`, `ref_meshes/*.glb`, `eval_baseline.py`, `eval_ablation.py`,
and `eval_matrix.py` are copied/adapted with attribution from
[**wrong-nebula/sculta**](https://github.com/wrong-nebula/sculta) (commit
`b3771a1bf0fa4f49a01517f9fd2a080230b3bc8c`, licensed under `GPL-3.0-or-later`).

## Tasks

12 exact-dimension 3D modeling tasks across three categories (Z-up, meters):
- **Hard-surface booleans:** `flange_plate`, `l_bracket`, `pipe_tee`, `slotted_block`, `hex_nut`
- **Assemblies:** `stepped_shaft`, `table_frame`, `arched_bridge`, `beveled_enclosure`
- **Subdiv / organic:** `chess_pawn`, `pedestal_bowl`, `subdiv_mug`

## 1. Deterministic 12-Task Verification (`fast-blender-mcp`)

```sh
uv run --no-sync --with trimesh --with scipy --with numpy python benchmarks/canonical12/run_fast_blender_mcp.py
```

## 2. Multi-Model LLM Eval Harnesses (`codex`, `agy`, or OpenRouter)

All harnesses route through `llm_providers.py`, which supports:
- **Codex CLI:** `codex` (default model) or `codex:<model>` (e.g. `codex:gpt-5.4`)
- **Antigravity CLI (`agy`):** `agy` (default model) or `agy:<model>` (e.g. `agy:Gemini Neon (Medium)`)
- **OpenRouter:** any OpenRouter model ID (requires `OPENROUTER_API_KEY`)

### Run `fast-blender-mcp` with local `codex` & `agy` CLIs (no API key needed)

```sh
# Quick smoke test on 1 task
uv run --no-sync --with trimesh --with scipy --with numpy --with tiktoken \
  python benchmarks/canonical12/eval_fast_blender.py --models codex agy --tasks flange_plate

# Full 12-task run on codex + agy
uv run --no-sync --with trimesh --with scipy --with numpy --with tiktoken \
  python benchmarks/canonical12/eval_fast_blender.py --models codex agy --effort low
```

### Run OpenRouter / Baseline / Sculta Ablation

```sh
# Stock headless Blender (bpy) baseline
OPENROUTER_API_KEY=... uv run --no-sync --with trimesh --with scipy --with numpy --with tiktoken \
  python benchmarks/canonical12/eval_baseline.py

# Sculta-Pipe / Sculta-DSL ablation (set SCULTA_BIN=/path/to/sculta)
OPENROUTER_API_KEY=... SCULTA_BIN=/path/to/sculta uv run --no-sync --with trimesh --with scipy --with numpy --with tiktoken \
  python benchmarks/canonical12/eval_ablation.py

# Extended 12-model cross-lab & reasoning-effort matrix
OPENROUTER_API_KEY=... SCULTA_BIN=/path/to/sculta uv run --no-sync --with trimesh --with scipy --with numpy --with tiktoken \
  python benchmarks/canonical12/eval_matrix.py cross_lab
```
