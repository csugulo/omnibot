# `omnibot_benchmark` — Agent Engineering Guide

> Shared monorepo conventions (4-way doc alignment, staged delivery, privacy rules) live in root [`../AGENTS.md`](../AGENTS.md). This guide defines benchmark-specific isolation and safety boundaries.

## 1. Anti-Overfitting Firewall (Hard Rule)

1. **One-way dependency only**: `omnibot_benchmark/` evaluates `omnibot_device` + `omnibot_mcp` + `omnibot_skill` as a black box.
2. **Never leak benchmark recipes**: NEVER copy any task prompts, OS shortcuts (`Win+R`/`Win+X`/`Win+L`), CLI commands (`powershell`, `wmic`, `Get-CimInstance`, `msinfo32`, `dxdiag`, `taskmgr`), or target-specific workflows from `tasks/` into `../omnibot_skill/SKILL.md` or `../omnibot_mcp/`.
3. **Automated CI enforcement**: `tests/test_benchmark.py::TestAntiOverfittingFirewall` scans `../omnibot_skill/SKILL.md` against `tasks/e2e_win11_hw_inventory.json::forbidden_prompt_hints` and fails if any hint leaks. Always run it after editing either `omnibot_skill/` or `omnibot_benchmark/`.

## 2. Safety & Privacy Redlines

- **Read-only by default**: `micro_runner.py` skips `M5_hid_burst` unless `--allow-hid` is passed explicitly. Never pass `--allow-hid` unless the user explicitly approves and the target PC cursor is in a safe scratch text field.
- **Always reset camera AF**: `M4_tap_to_focus` must keep its `try ... finally` full-frame `POST /debug/af {}` reset so benchmarks never leave a stale AF reticle on the user's device.
- **Zero credentials in repo**: Never commit target passwords, PINs, private LAN host IPs, or `AuthKey` values into `tasks/`, `results/`, or `runs/` (git-ignored). `ledger.py validate` enforces `scan_for_secrets()`.

## 3. Zero-Dependency Constraint & Verification Gate

- Keep `omnibot_benchmark/` **100% Python `≥ 3.9` stdlib only** (`dependencies = []` in `pyproject.toml`).
- Required verification after any change:

```bash
cd omnibot_benchmark
PYTHONPATH=. /usr/bin/python3 -W error -m unittest discover -s tests -v
PYTHONPATH=. /usr/bin/python3 -m omnibot_benchmark.ledger validate
```
