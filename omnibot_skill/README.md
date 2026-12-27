# `omnibot_skill` — Cross-Client Unified Skill (`v3.1`)

Single source of truth for **OmniBot-Pi**'s task-agnostic, client-neutral operation guide ([`SKILL.md`](SKILL.md), 55 lines), distributed via symlinks to **Antigravity**, **Claude Code**, **Codex**, and **DeepSeek Harness (`dsh`)**.

> Full system design: [OmniBot-Pi Technical Design Doc (Feishu Wiki)](https://my.feishu.cn/wiki/RBqVw1BNGirLrmkZ3RTcCQoJnkd) · Monorepo Quickstart: [`../README.md`](../README.md)

## Install Symlinks

```bash
# Install for all 4 clients (protects existing non-symlink directories)
./omnibot_skill/install_links.sh --all

# Preview without changing filesystem
./omnibot_skill/install_links.sh --all --dry-run

# Select specific clients or auto-backup existing directories
./omnibot_skill/install_links.sh --targets claude,codex --backup
```

| Client | Target Key | Symlink Target Path |
| :--- | :---: | :--- |
| **Antigravity** | `antigravity` | `~/.gemini/config/skills/omnibot` |
| **Claude Code** | `claude` | `~/.claude/skills/omnibot` |
| **Codex** | `codex` | `~/.agents/skills/omnibot` |
| **DeepSeek Harness (`dsh`)** | `dsh` | `~/.dsh/skills/omnibot` |
