# `omnibot_mcp` — Zero-Dependency Stdlib MCP Server (`v0.6.0`)

Control-host **pure Python (`≥ 3.9`) standard-library MCP stdio server** exposing **15 tools** for **OmniBot-Pi** (`omnibot_device v0.8.0`) — zero third-party packages required (runs directly on macOS `/usr/bin/python3`).

> Full architecture & protocol contract: [OmniBot-Pi Technical Design Doc (Feishu Wiki)](https://my.feishu.cn/wiki/RBqVw1BNGirLrmkZ3RTcCQoJnkd) · Monorepo Quickstart: [`../README.md`](../README.md)

---

## 1. Key Capabilities (`v0.6.0`)

- **Zero external dependencies**: Pure Python stdlib (`http.client`, `urllib.request`, `select.poll`, `json`, `uuid`).
- **Negotiated Keep-Alive & DNS Hygiene**: Caches resolved IPv4 with **60s TTL** (and error-path eviction); negotiates idle pool TTL from `/v1/health` `keepalive_timeout_s` (`min(srv - 5s, 60s) = 60.0s`); pre-evicts server-closed sockets via `select.poll()` before sending.
- **Strict Non-Idempotent Write Safety**: Only `GET` and the 4 read-only vision `POST` routes (`capture`, `zoom`, `zoom_batch`, `wait_stable`) retry once on dead Keep-Alive sockets. All other `POST`/`DELETE` requests (including `POST /v1/vision/focus` and all HID routes) execute **at most once**.
- **End-to-End Traceability**: Injects `X-Request-Id` on every request; set `OMNIBOT_DEBUG=1` for redacted stderr diagnostics.
- **Cross-Client AuthKey Resolution**: `OMNIBOT_AUTH_KEY` > `OMNIBOT_AUTH_KEY_FILE` > **`~/.config/omnibot/auth.key`** (recommended `0600`) > `~/.gemini/config/secrets/omnibot.key`.
- **Strict Input & Protocol Validation**: JSON-RPC 2.0 batch support & standard error codes (`-32600`/`-32602`/`-32603`), strict type validation (rejects `bool` as `int`, `NaN`/`Inf`), mutually exclusive `omni_zoom` single/multi-box params, flat structured `steps` schema, and full `ocr`/`ocr_mode`/`ocr_roi` parity across `omni_mouse_rel` & `omni_mouse_abs`.

---

## 2. 15 Standard MCP Tools

| Group / Risk | Tool | Device Route | Key Defaults & Behavior |
| :--- | :--- | :--- | :--- |
| Discovery (`L0`) | `omni_discover` | `GET /v1/health` | Probes `OMNIBOT_URL` / `raspi.local` / `omnibot.local` (`timeout_s=2.5`), negotiates Keep-Alive TTL |
| Health (`L0`) | `omni_health` | `GET /v1/health` | Camera, CH9329 (LED/E-STOP), UPS, thermals & `api_version` capabilities |
| Vision (`L0`) | `omni_capture` | `POST /v1/vision/capture` | Fast low-res by default (`highres=false, max_width=1024, quality=80, ocr_mode="general"`); pass `highres=true` for 12MP |
| Focus (`L0/L1`) | `omni_focus` | `POST /v1/vision/focus` | ROI `SmartFocusEngine` (`action="auto"\|"manual"\|"continuous"\|"status"`, `x?, y?`, `box_ratio=0.16`, `af_range`, `lens_position?`); immune to LCD PDAF hunting; no auto-retry |
| Vision (`L0`) | `omni_zoom` | `POST /v1/vision/zoom[_batch]` | Single `(x,y,w,h)` (1600px) **or** `boxes[1..6]` (1400px) — mutually exclusive; optional `ocr` |
| Vision (`L0`) | `omni_wait_stable` | `POST /v1/vision/wait_stable` | Waits for frame convergence (`timeout_ms=4000, poll_interval_ms=120, min_wait_ms=0, rectify=true`) |
| Calibration (`L0`) | `omni_calibrate_screen` | `GET/POST/DELETE .../calibrat*` | `action: "status" \| "auto" \| "manual" \| "clear"` |
| Batch (`L1`) | `omni_run_sequence` | `POST /v1/hid/batch` | **Preferred**: 1–32 structured `steps`, preflight L2 check, `ensure_caps_lock_off=true`, `capture_after=true`, `ocr_mode="screen"` |
| Firmware (`L1`) | `omni_spam_key` | `POST /v1/hid/spam_key` | On-device alternating tap (`keys=["f2","delete"]`, `≤30s`, `stop_on_stable`) |
| Input (`L1`) | `omni_type_text` | `POST /v1/hid/type_text` | US QWERTY ASCII (`≤2048` chars, `interval_ms=10`, `ensure_caps_lock_off=true`, `ocr_mode="screen"`) |
| Mouse (`L1`) | `omni_mouse_rel` | `POST /v1/hid/mouse_rel` | Relative move (`±4000` auto-chunked), click/drag/wheel, `capture_after` + `ocr/ocr_mode/ocr_roi` |
| Mouse (`L1`) | `omni_mouse_abs` | `POST /v1/hid/mouse_abs` | Normalized `[0..1]` move/click/drag/wheel, `capture_after` + `ocr/ocr_mode/ocr_roi` |
| High-Risk (`L1/L2`) | `omni_press_keys` | `POST /v1/hid/keys` | Key combos; L2 hits return `409` + 60s `confirm_token` for explicit human approval |
| Reset | `omni_release_all` | `POST /v1/hid/release_all` | Releases all keys/buttons (allowed even while E-STOP is active) |
| Emergency | `omni_estop` | `POST /v1/system/estop[/clear]` | `action: "trigger"` (locks writes `423`) or `"clear"` |

---

## 3. Setup & Client Config

1. **Save device `AuthKey` (`0600`)**:
   ```bash
   mkdir -p ~/.config/omnibot && chmod 700 ~/.config/omnibot
   scp <pi-user>@raspi.local:/opt/omnibot/data/auth.key ~/.config/omnibot/auth.key
   chmod 600 ~/.config/omnibot/auth.key
   ```

2. **Register in your AI client** (see root [`../README.md`](../README.md#step-4--install-skill-symlinks--register-omnibot_mcp) for copy-paste JSON/TOML/YAML snippets for Antigravity, Claude Code, Codex, and `dsh` using `PYTHONPATH=/path/to/omnibot/omnibot_mcp`).

---

## 4. Verification

```bash
cd omnibot_mcp
PYTHONPATH=. /usr/bin/python3 -W error -m unittest discover -s tests -v
```
