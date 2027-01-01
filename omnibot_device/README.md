# `omnibot_device` — Raspberry Pi Docker Hardware Daemon (`v0.8.0`)

Self-contained ARM64 Docker microservice for **OmniBot-Pi** exposing **29 REST/Debug routes** (`api_version="1.1"`): full-FOV `sensor=(2304, 1296)` locked `1920×1080` `/dev/video11` hardware V4L2 MJPEG preview fan-out + `960×544` zero-copy `lores` (`MappedArray`) dual-stream, **SmartFocusEngine** (`focus.py`, ROI Tenengrad + pipelined VCM lag compensation + anti-hunting `smart_continuous`), 12MP lock-focus still capture (`CachedFrame` q=96 JPEG cache), local BMP-piped Tesseract OCR (`ocr_mode="general"|"screen"`), Waveshare UPS HAT (D) + `sysfs` thermal telemetry, and CH9329 USB Boot HID (`4.4×` pipelined burst, atomic batch, L2 `409` confirmation, async E-STOP `423`, 5s/3s watchdogs, rotating audit log).

> Full system architecture, protocol timing & hardware specs: [OmniBot-Pi Technical Design Doc (Feishu Wiki)](https://my.feishu.cn/wiki/RBqVw1BNGirLrmkZ3RTcCQoJnkd) · Monorepo Quickstart: [`../README.md`](../README.md)

---

## 1. Quick Start on Raspberry Pi 4B

```bash
cd omnibot_device
cp .env.example .env && chmod 600 .env

# Pull prebuilt linux/arm64 image (recommended)
docker pull csugulo/omnibot_device:0.8.0
docker compose up -d

# Or build locally on Pi
# docker compose up -d --build

# Check container health and retrieve auto-generated 0600 AuthKey
docker compose ps
cat /opt/omnibot/data/auth.key
```

Open **`http://raspi.local:8765/debug`** in a browser (sign in via login form or `?token=<AuthKey>`, which sets an `HttpOnly; SameSite=strict` Cookie and immediately redirects `303 See Other` to `/debug` to strip the token from the URL bar).

> **Required host mounts** (`docker-compose.yml`): `network_mode: host`, `privileged: true`, `/dev:/dev`, `/run/udev:/run/udev:ro` (required for `libcamera` `imx708` enumeration), `/run/dbus:/run/dbus` (Stage 5 BLE reserve), `/opt/omnibot/data:/data`, `stop_grace_period: 15s`.

---

## 2. Authentication & Environment Variables

`AuthKey` resolution: `OMNIBOT_AUTH_KEY` env var > `${OMNIBOT_DATA_DIR}/auth.key` (auto-generated `0600` if absent). Authenticated routes accept `Authorization: Bearer <AuthKey>`, `?token=<AuthKey>`, or `omnibot_auth` `HttpOnly; SameSite=strict` Cookie.

| Variable | Default | Notes |
| :--- | :--- | :--- |
| `OMNIBOT_AUTH_KEY` | empty (reads/creates `/data/auth.key`) | Explicit API & `/debug` secret |
| `OMNIBOT_DATA_DIR` | `/data` | Persists `auth.key`, `calibration.json`, `camera_config.json`, `hid_audit.jsonl` (5 MB × 3 rotation) |
| `OMNIBOT_HOST` / `OMNIBOT_PORT` | `0.0.0.0` / `8765` | Bind address & port |
| `OMNIBOT_NO_AUTH` | `0` | Disables all auth — **strictly refuses startup unless `OMNIBOT_HOST` is loopback (`127.0.0.1` / `localhost` / `::1`)** |
| `OMNIBOT_DEBUG_NO_AUTH` | `0` | Disables auth on `/debug*` only (`/v1/*` still authenticated) |
| `OMNIBOT_CAMERA_ROTATE` | empty (`0°`) | `0/90/180/270`; precedence: non-empty env > `/data/camera_config.json` > `0°` |
| `OMNIBOT_PREVIEW_FPS` | empty (`30`) | `1..56` (clamped by `PREVIEW_MAX_FPS_BY_SIZE`: `1080p ≤ 30`, `720p/360p ≤ 56`); precedence: non-empty env > `/data/camera_config.json` > `30` |
| `OMNIBOT_SERIAL_PORT` | `/dev/ttyUSB0` | CH340/CH9329 UART device |
| `OMNIBOT_OCR_THREADS` | `2` | Tesseract `OMP_THREAD_LIMIT` cap |

---

## 3. HTTP API Summary (29 Routes, `X-Request-Id` on Every Response)

| Group | Routes | Highlights (`v0.8.0`) |
| :--- | :--- | :--- |
| **Health & System (4)** | `GET /v1/health`, `POST /v1/system/estop`, `POST /v1/system/estop/clear`, `POST /v1/hid/release_all` | `/v1/health` returns `version="0.8.0"`, `api_version="1.1"`, `keepalive_timeout_s=300`, 11 `capabilities` (incl. `vision_smart_focus`); `/system/estop` sets `_estop_event` immediately without blocking on `_op_lock` |
| **HID Control (6)** | `POST /v1/hid/{keys,type_text,spam_key,mouse_rel,mouse_abs,batch}` | `_op_lock` serialized; `type_text` `fast_rollover` + `window=4` burst (`~23–24 ms/char`); L2 (`F10`/`Ctrl+Alt+Del`/`Alt+F4`) returns `409` + 60s SHA-256 `confirm_token` (`batch` preflight rejects `409` with 0 frames); transport errors return `503` (never fake `200`) |
| **Vision & Calibration (8)** | `POST /v1/vision/{capture,focus,zoom,zoom_batch,wait_stable,calibrate}`, `GET/DELETE /v1/vision/calibration` | `POST /v1/vision/focus` drives `SmartFocusEngine` (`auto`/`manual`/`continuous`/`status`); 12MP lock-focus still (`~542 ms`, `0.000 D` drift), `CachedFrame` q=96 JPEG, BMP Tesseract OCR (`general` vs `screen`, `auto_rectify=not rectified`) |
| **Built-in Web UI (9)** | `GET /`, `GET /debug`, `POST /debug/{login,logout,config,af}`, `GET /debug/{status,snapshot.jpg,stream.mjpg}` | Zero external CDNs; `GET /debug?token=` sets `SameSite=strict` Cookie + `303` redirect; `/debug/af` delegates to `SmartFocusEngine`; removed distorted `2304×1296` preview preset (auto-migrates to `1920×1080`) |
| **Phase 2 Reserves (2)** | `POST /v1/audio/speak`, `POST /v1/actuators/{actuator_id}/exec` | Return `501 Not Implemented` |

---

## 4. Testing & Building Multi-Platform ARM64 Images

```bash
# Run offline unit tests inside Raspberry Pi container (47/47 PASS)
docker exec omnibot_device python3 -m unittest discover -s /app/tests -v

# Build and push linux/arm64 image from Apple Silicon Mac to Docker Hub
docker buildx create --use --name omnibot-builder 2>/dev/null || docker buildx use omnibot-builder
docker buildx build \
  --platform linux/arm64 \
  -t csugulo/omnibot_device:0.8.0 \
  -t csugulo/omnibot_device:latest \
  --push .
```
