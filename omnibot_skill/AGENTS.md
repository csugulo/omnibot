# AGENTS.md — `omnibot_skill` (`v3.1`)

> Shared monorepo rules (4-way sync, anti-overfitting firewall, safety redlines, privacy) live in root [`../AGENTS.md`](../AGENTS.md). This file specifies skill-packaging invariants only.

## Invariants

1. **Single source of truth**: `SKILL.md` is mounted via `install_links.sh` into all 4 AI clients — keep it client-agnostic (no Antigravity/Claude/Codex-only tool names or internal phrasing) and aligned 1:1 with `../omnibot_mcp/omnibot_mcp/tools.py`'s 14 tools and defaults.
2. **Strict anti-overfitting**: Never add benchmark-specific OS shortcuts, commands, field names, or target workflows. Every edit **must** pass the automated CI firewall below.
3. **Safe symlink installer**: `install_links.sh` resolves its own path dynamically (`BASH_SOURCE[0]`) and refuses to overwrite real non-symlink directories unless `--backup` is passed.

## Mandatory Verification

```bash
# Verify 0 benchmark hint leaks into SKILL.md
PYTHONPATH=omnibot_benchmark /usr/bin/python3 -W error -m unittest omnibot_benchmark.tests.test_benchmark.TestAntiOverfittingFirewall -v

# Dry-run symlink installer
./omnibot_skill/install_links.sh --all --dry-run
```
