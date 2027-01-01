# OmniBot-Pi

**Out-of-band (OOB) embodied AI hardware peripheral** built on a Raspberry Pi 4B: lets any MCP-compatible AI Agent (**Antigravity**, **Claude Code**, **Codex**, **DeepSeek Harness `dsh`**) visually observe physical screens or real-world scenes (12MP autofocus Camera Module 3 + local OCR) and drive standard USB Boot keyboard/mouse inputs (CH340 + CH9329) — **with zero software installed on the target machine**, working from power-on POST / BIOS / UEFI through OS desktop recovery.

> **Full Architecture, Electrical Spec, BOM Links & Benchmark Methodology**:
> [OmniBot-Pi Technical Design Doc (Feishu Wiki)](https://my.feishu.cn/wiki/RBqVw1BNGirLrmkZ3RTcCQoJnkd)

| Enclosure v3.4 4-View (`PA12 MJF/SLS` & `FDM PETG`) | XZ Cross-Section (Inverted CM3, 150 mm Ribbon Arch, 0 Collisions) |
| :---: | :---: |
| ![Enclosure v3.4 4-View](enclosure_v3_final/omnibot_v3_assembly_views.png) | ![Enclosure v3.4 XZ Section](enclosure_v3_final/omnibot_v3_assembly_section_views.png) |

---

## Repository Layout (5 Subprojects)

| Directory | Version | Role | Verification Status |
| :--- | :---: | :--- | :--- |
| [`enclosure_v3_final/`](enclosure_v3_final/README.md) | `v3.4` | Build123d 3-piece passive-cooling enclosure (`PA12 MJF/SLS` + `fdm_petg/` Bambu PETG) + true 3D HLR IKEA manual PDF | OpenCASCADE `41/41` valid solids, `0/820` collisions, 400-ray MJF DFM `0` findings, FDM PETG `top_shell 1.3%` / `gpio 0.0%` overhang, 1:1 A4 physical photo verified |
| [`omnibot_device/`](omnibot_device/README.md) | `v0.8.0` | Self-contained ARM64 Docker hardware daemon (29 REST routes + `/debug` UI, SmartFocusEngine, full-FOV `1080p + lores` dual-stream) | `47/47` unit tests PASS; T1–T8 live AF PASS; published on Docker Hub (`csugulo/omnibot_device:0.8.0`) |
| [`omnibot_mcp/`](omnibot_mcp/README.md) | `v0.6.0` | Zero-dependency Python (`≥ 3.9`) stdlib MCP stdio server (15 tools incl. `omni_focus`) | `7/7` `-W error` unit & stdio tests PASS |
| [`omnibot_skill/`](omnibot_skill/README.md) | `v3.2` | Cross-client, task-agnostic operation SOP (`SKILL.md`, 15 tools) + symlink installer | `install_links.sh` verified across 4 AI clients; CI firewall 0 leaks |
| [`omnibot_benchmark/`](omnibot_benchmark/README.md) | `v0.1.0` | Standalone micro-benchmarks, E2E hard-gate DQ rubric, ledger & CI firewall | `7/7` `-W error` tests PASS; E2E `327s → 203s` (`+37.9%`, 0 errors, `6/6`) |

---

## Hardware Prerequisites (Phase 1)

See [Feishu Wiki Ch. 4](https://my.feishu.cn/wiki/RBqVw1BNGirLrmkZ3RTcCQoJnkd) for full specs, electrical pinouts, and shopping links.

| Component | Required Spec |
| :--- | :--- |
| **Compute** | Raspberry Pi 4B (4 GB+, Debian 13 `trixie` ARM64 + Docker Engine) + 5× thin aluminum heatsinks |
| **Vision** | Official Raspberry Pi Camera Module 3 (Sony `IMX708` 12MP AF, 75° standard, mounted 180° inverted — set `OMNIBOT_CAMERA_ROTATION=180`) + stock 150 mm stiff PET CSI ribbon |
| **HID Bridge** | USB-A to USB-A `CH340 + CH9329` hardware HID cable (`/dev/ttyUSB0`, zero power backfeed) |
| **UPS Power** | Waveshare UPS HAT (D) (`INA219 @ 0x43`, `MCU @ 0x2d`, 2× 21700 cells) + 5V/3A USB-C PSU |
| **Enclosure & Mount** | 3D-printed `v3.4` 3-piece shell (`PA12 MJF / SLS 3201PA-F` or Bambu `FDM PETG`) + `1/4"-20` tripod (`5.60 mm` thick hex nut, e.g. Ulanzi MT-08) + `4× M2.5×20` & `4× M2×8` screws (zero M2.5 nuts) |

---

## Quick Start (Zero to Working in 5 Steps)

### Step 1 — Clone Repository (& Optional 3D Print)

```bash
git clone https://github.com/csugulo/omnibot.git
cd omnibot
```

If 3D printing the enclosure, choose one of the two verified `v3.4` manufacturing packages in [`enclosure_v3_final/`](enclosure_v3_final/README.md) and follow the 4-page 3D illustrated manual ([`omnibot_v3_4_assembly_manual.pdf`](enclosure_v3_final/omnibot_v3_4_assembly_manual.pdf)):
- **Industrial Nylon (`PA12 MJF` or `SLS 3201PA-F`)**: upload the 3 STLs in `enclosure_v3_final/` (`omnibot_v3_bottom_chassis.stl`, `omnibot_v3_top_shell.stl`, `omnibot_v3_gpio_cover.stl`) — includes integrated PA12 tripod snap-tongue.
- **Budget FDM (`Bambu PETG`, ~¥30 shipped)**: send the 3 pre-oriented (`Z=0`) STLs in `enclosure_v3_final/fdm_petg/` (`4 wall loops`, `25% Gyroid`, `On Build Plate Only` support on `bottom_chassis` only).

### Step 2 — Start `omnibot_device` on Raspberry Pi

On your Raspberry Pi 4B (with Docker installed, `/dev/i2c-1` enabled, CM3 connected, and CH9329 plugged into a Pi USB-A port and the target PC USB port):

```bash
cd omnibot/omnibot_device
cp .env.example .env && chmod 600 .env

# Option A: Pull prebuilt linux/arm64 image from Docker Hub (fastest)
docker pull csugulo/omnibot_device:0.8.0
docker compose up -d

# Option B: Build locally on Pi
# docker compose up -d --build

# Retrieve the auto-generated 0600 AuthKey
cat /opt/omnibot/data/auth.key
```

Open **`http://raspi.local:8765/debug`** in your browser and paste the `AuthKey` to verify live hardware-accelerated MJPEG preview, focus, UPS telemetry, and CH9329 status.

### Step 3 — Save `AuthKey` on Control Host (Mac / Linux)

Store the device `AuthKey` in the cross-client default location (`0600` permissions — never paste keys into JSON configs):

```bash
mkdir -p ~/.config/omnibot && chmod 700 ~/.config/omnibot
scp <pi-user>@raspi.local:/opt/omnibot/data/auth.key ~/.config/omnibot/auth.key
chmod 600 ~/.config/omnibot/auth.key
```

### Step 4 — Install Skill Symlinks & Register `omnibot_mcp`

Install the unified `omnibot_skill` symlink across your AI clients:

```bash
./omnibot_skill/install_links.sh --all
# Or select specific clients: ./omnibot_skill/install_links.sh --targets claude,codex
```

Register the zero-dependency `omnibot_mcp` stdio server (replace `/path/to/omnibot` with your actual clone path; no third-party Python packages required):

<details>
<summary><b>Antigravity</b> (<code>~/.gemini/config/mcp_config.json</code>)</summary>

```json
{
  "mcpServers": {
    "omnibot": {
      "command": "/usr/bin/python3",
      "args": ["-m", "omnibot_mcp.server"],
      "env": {
        "PYTHONPATH": "/path/to/omnibot/omnibot_mcp"
      }
    }
  }
}
```
</details>

<details>
<summary><b>Claude Code</b> (<code>~/.claude.json</code> or project <code>.mcp.json</code>)</summary>

```json
{
  "mcpServers": {
    "omnibot": {
      "type": "stdio",
      "command": "/usr/bin/python3",
      "args": ["-m", "omnibot_mcp.server"],
      "env": {
        "PYTHONPATH": "/path/to/omnibot/omnibot_mcp"
      }
    }
  }
}
```
</details>

<details>
<summary><b>Codex</b> (<code>~/.codex/config.toml</code>)</summary>

```toml
[mcp_servers.omnibot]
command = "/usr/bin/python3"
args = ["-m", "omnibot_mcp.server"]

[mcp_servers.omnibot.env]
PYTHONPATH = "/path/to/omnibot/omnibot_mcp"
```
</details>

<details>
<summary><b>DeepSeek Harness (<code>dsh</code>)</b> (<code>~/.dsh/cordis.patch.yml</code>)</summary>

```yaml
mcpServers:
  omnibot:
    command: /usr/bin/python3
    args: ["-m", "omnibot_mcp.server"]
    env:
      PYTHONPATH: /path/to/omnibot/omnibot_mcp
```
</details>

### Step 5 — Verify Offline Suites & Safe Read-Only Live Health

```bash
# Control-host offline unit tests (0 warnings, includes CI anti-overfitting firewall)
PYTHONPATH=omnibot_mcp /usr/bin/python3 -W error -m unittest discover -s omnibot_mcp/tests -v
PYTHONPATH=omnibot_benchmark /usr/bin/python3 -W error -m unittest discover -s omnibot_benchmark/tests -v
PYTHONPATH=omnibot_benchmark /usr/bin/python3 -m omnibot_benchmark.ledger validate

# Safe read-only live micro-benchmarks against your Pi (M1–M4; zero HID writes)
PYTHONPATH=omnibot_benchmark /usr/bin/python3 -m omnibot_benchmark.micro_runner --url http://raspi.local:8765

# Device-side unit tests inside Raspberry Pi container
# docker exec omnibot_device python3 -m unittest discover -s /app/tests -v
```

---

## Contributing & Agent Onboarding

All cross-project invariants, safety redlines, and 4-way synchronization rules live in [`AGENTS.md`](AGENTS.md) (also loaded automatically by Claude Code via [`CLAUDE.md`](CLAUDE.md)). Subproject-specific contracts live in each directory's own `AGENTS.md`.

## License

[MIT](LICENSE)
