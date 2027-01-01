# AGENTS.md — OmniBot-Pi Monorepo Engineering Constitution

> **Client-agnostic root onboarding guide** for **Antigravity**, **Claude Code** (loaded via `CLAUDE.md`), **Codex**, and **DeepSeek Harness (`dsh`)**.
> Read this file first before editing any code, CAD, skill, benchmark, or documentation in this repository. Subproject-specific invariants live in each subdirectory's `AGENTS.md`.

---

## 1. Repository Map & Dependency Boundaries

- **Authoritative System Design Doc**: [OmniBot-Pi Feishu Wiki](https://my.feishu.cn/wiki/RBqVw1BNGirLrmkZ3RTcCQoJnkd) (Ch. 1–6).
- **Strict one-way architecture** — never invert or blur layer responsibilities:

```text
[AI Clients: Antigravity / Claude Code / Codex / dsh]
   ├── loads Strategy  --> omnibot_skill/       (v3.2  · generic SOP, 15 tools, zero task hints)
   └── calls MCP stdio --> omnibot_mcp/         (v0.6.0 · zero-dep Python >=3.9, 15 tools)
                              └── HTTP + Bearer AuthKey + X-Request-Id (LAN mDNS / IP)
                                     └── omnibot_device/  (v0.8.0 · Pi 4B ARM64 Docker, 29 routes)
                                            └── housed in enclosure_v3_final/ (v3.4 · passive CAD · assembled & verified)

[Black-Box Evaluation Only]
   omnibot_benchmark/ (v0.1.0 · zero-dep Python >=3.9) --evaluates--> device + mcp + skill
   (NEVER import or copy benchmark tasks/prompts into omnibot_skill or omnibot_mcp!)
```

| Directory | Current Version | Owns | Subproject Agent Guide |
| :--- | :---: | :--- | :--- |
| `enclosure_v3_final/` | `v3.4` | Build123d CAD source, 3 PA12 MJF STLs + `fdm_petg/` 3 pre-oriented FDM PETG STLs, STEP, 3D HLR IKEA manual PDF, 1:1 A4 sheet | [`enclosure_v3_final/AGENTS.md`](enclosure_v3_final/AGENTS.md) |
| `omnibot_device/` | `v0.8.0` | FastAPI daemon, SmartFocusEngine, full-FOV `1080p + lores` dual-stream, BMP OCR, CH9329 HID, UPS/thermals, `/debug` | [`omnibot_device/AGENTS.md`](omnibot_device/AGENTS.md) |
| `omnibot_mcp/` | `v0.6.0` | Stdlib MCP stdio server, Keep-Alive negotiation, 15 tools (`+ omni_focus`), JSON-RPC 2.0 | [`omnibot_mcp/AGENTS.md`](omnibot_mcp/AGENTS.md) |
| `omnibot_skill/` | `v3.2` | Single source of truth `SKILL.md` + `install_links.sh` (4-client symlinks) | [`omnibot_skill/AGENTS.md`](omnibot_skill/AGENTS.md) |
| `omnibot_benchmark/` | `v0.1.0` | Micro-benchmark suite (`M1–M5`), E2E tasks, DQ rubric, baseline ledger, CI firewall | [`omnibot_benchmark/AGENTS.md`](omnibot_benchmark/AGENTS.md) |

---

## 2. Shared Monorepo Rules (Applies to Every Subproject)

### 2.1 Four-Way Strict Alignment
Any change to versions, HTTP routes, MCP tool schemas/defaults, CAD dimensions, or benchmark criteria **must** be synchronized across all four surfaces:
1. **Source Code / CAD**
2. **Feishu Technical Design Doc** (`https://my.feishu.cn/wiki/RBqVw1BNGirLrmkZ3RTcCQoJnkd`)
3. **Root & Subproject `README.md`** (practical usage & quickstart only; link to Feishu Wiki for deep rationale)
4. **Root & Subproject `AGENTS.md`** (invariants, redlines, and exact verification commands)

### 2.2 Dual Human + Agent Documentation Standard
- Never write dense walls of prose (`≥ 150` chars per paragraph/bullet); prefer scannable **tables, decision matrices, and focused diagrams**.
- Keep a single source of truth per fact — cross-reference instead of duplicating shared policies across multiple `AGENTS.md` or `README.md` files.

### 2.3 Anti-Overfitting Firewall (Hard CI Rule)
- **Never** hardcode benchmark task recipes, OS-specific shortcuts (`Win+R`, `Win+X`, `Win+L`), OS commands (`powershell`, `wmic`, `msinfo32`, `dxdiag`), or benchmark target fields into `omnibot_skill/SKILL.md` or `omnibot_mcp/`.
- All performance gains must come from general protocol, hardware, vision, or cross-OS interaction primitives.
- Enforced automatically by `omnibot_benchmark/tests/test_benchmark.py::TestAntiOverfittingFirewall`.

### 2.4 Hardware & Safety Redlines
- **Zero auto-retry on non-idempotent writes**: `POST` / `DELETE` HID and state-mutating calls must execute **at most once** across the network boundary (only `GET` and the 4 read-only vision `POST` routes may retry once on dead Keep-Alive sockets).
- **On-device L2 enforcement**: `F10`, `Ctrl+Alt+Del`, and `Alt+F4` are enforced by `omnibot_device` (`HTTP 409` + 60s single-use SHA-256 `confirm_token`; blocked outright in `/v1/hid/batch`). Agents must **never** auto-consume a `confirm_token` without showing the current screen and action summary to a human and getting explicit approval.
- **Async E-STOP & cleanup**: `POST /v1/system/estop` sets `_estop_event` without blocking on `_op_lock`, interrupts in-flight sequences, releases all keys, and locks writes (`HTTP 423`) until explicit `/v1/system/estop/clear`.
- **No CAPTCHA bypass**: Immediately stop and hand off to a human on any slider, puzzle, click, hold, or Turnstile/reCAPTCHA challenge.
- **No unsolicited live HID writes**: Offline unit tests must use mocks; live hardware verification defaults to strictly read-only (`micro_runner` skips `M5_hid_burst` unless `--allow-hid` is explicitly requested).

### 2.5 Privacy, Secret Hygiene & Git Discipline
- **Never** commit, log, print, or document plaintext `AuthKey` values, target PC passwords/PINs, Docker Hub tokens, private LAN IPs (`192.168.x.x` — use `raspi.local` or RFC 5737 `192.0.2.x`), or personal local paths (`/Users/<username>`).
- Cross-client default `AuthKey` path on control hosts is **`~/.config/omnibot/auth.key`** (`0600`), with fallback to `~/.gemini/config/secrets/omnibot.key`.
- **Never** run `git push`, publish containers, or modify external services unless the user explicitly instructs you to.

### 2.6 Python & Zero-Dependency Boundaries
- **`omnibot_mcp`** and **`omnibot_benchmark`** must remain **100% Python `≥ 3.9` standard library only** (`dependencies = []`) and pass cleanly under `/usr/bin/python3 -W error` (no Python 3.10+ runtime union `isinstance(x, int | float)` or `match/case`).
- **`omnibot_device`** targets **Debian 13 (`trixie`) `linux/arm64` Docker** with zero host `apt`/`venv` business dependencies; `enclosure_v3_final` targets **Build123d / OpenCASCADE** pure passive cooling.

---

## 3. Universal Verification Commands

Run the matching suite(s) before claiming any change complete:

```bash
# 1. omnibot_mcp (host, zero external deps, warnings-as-errors)
PYTHONPATH=omnibot_mcp /usr/bin/python3 -W error -m unittest discover -s omnibot_mcp/tests -v

# 2. omnibot_benchmark + CI anti-overfitting firewall + ledger validation
PYTHONPATH=omnibot_benchmark /usr/bin/python3 -W error -m unittest discover -s omnibot_benchmark/tests -v
PYTHONPATH=omnibot_benchmark /usr/bin/python3 -m omnibot_benchmark.ledger validate

# 3. omnibot_device (inside Raspberry Pi ARM64 container or Linux Python env with FastAPI/OpenCV)
docker exec omnibot_device python3 -m unittest discover -s /app/tests -v

# 4. Safe read-only live micro-benchmarks on Raspberry Pi (M1–M4, zero HID writes)
PYTHONPATH=omnibot_benchmark /usr/bin/python3 -m omnibot_benchmark.micro_runner --url http://raspi.local:8765

# 5. Enclosure CAD (requires Build123d + OpenCASCADE / GemCAD MCP; see enclosure_v3_final/AGENTS.md)
# Must pass: 41/41 valid solids, 0/820 collisions, 400-ray printable MJF DFM 0 findings, dynamic sweeps 0.0 mm^3, 3+3 watertight STLs (MJF & FDM PETG)
```

---

## 4. Cross-Client Landing Notes

| Client | Root Instructions Loaded | Skill Symlink Path | MCP Config File |
| :--- | :--- | :--- | :--- |
| **Antigravity** | `AGENTS.md` | `~/.gemini/config/skills/omnibot` | `~/.gemini/config/mcp_config.json` |
| **Claude Code** | `CLAUDE.md` → `@AGENTS.md` | `~/.claude/skills/omnibot` | `~/.claude.json` / `.mcp.json` |
| **Codex** | `AGENTS.md` | `~/.agents/skills/omnibot` | `~/.codex/config.toml` |
| **DeepSeek Harness (`dsh`)** | `AGENTS.md` | `~/.dsh/skills/omnibot` | `~/.dsh/cordis.patch.yml` |
