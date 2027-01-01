# AGENTS.md — `omnibot_device` (`v0.8.0`)

> Shared monorepo rules (4-way sync, safety/L2 discipline, privacy, staged delivery) live in root [`../AGENTS.md`](../AGENTS.md). This file specifies Raspberry Pi hardware daemon invariants only.

## 1. Module Map

| File | Responsibility |
| :--- | :--- |
| `Dockerfile`, `docker-compose.yml`, `.env.example` | Debian 13 (`trixie`) `linux/arm64` self-contained image & runtime mounts (`stop_grace_period: 15s`, `uvicorn --timeout-keep-alive 300`) |
| `omnibot_device/config.py` | `Settings`, `auth.key` (`0600`) init, loopback-only `OMNIBOT_NO_AUTH` guard, atomic `camera_config.json` persistence |
| `omnibot_device/camera.py` | Singleton `PiCameraManager`, full-FOV `sensor=(2304, 1296)` lock + `1920×1080` main / `960×544` zero-copy `lores` (`MappedArray`) dual-stream, `/dev/video11` HW `MJPEGEncoder` fan-out (`_SharedMjpegOutput`), `PREVIEW_MAX_FPS_BY_SIZE` (`1080p≤30`, `720p/360p≤56`), pipelined `_sweep_lps_locked` with 1-frame (30fps) / 2-frame (56fps) VCM lag compensation, 4 Hz anti-hunting `smart_continuous`, 12MP lock-focus capture, `CachedFrame` (JPEG q=96), 3.0s frame watchdog |
| `omnibot_device/focus.py` | `SmartFocusEngine`: Gaussian-weighted noise-floored Tenengrad sharpness, `display_point_to_frame_xy`, 3-pt Lagrange parabolic refinement, hot local 3-pt shortcut, directional early-stop sweep, glare rejection & 3-scale fallback (`exact` → `expanded_36pct` → `full_frame` → `low_texture`) |
| `omnibot_device/vision.py` | Rotation/inverse mapping, screen corner detection, Homography, ROI cropping, BMP-piped local Tesseract OCR (`general` vs `screen`, `auto_rectify=not rectified`) |
| `omnibot_device/hid.py` | `CH9329Controller` / `MockHIDController`, `_op_lock` + lock-free `_estop_event`, `fast_rollover` + `window=4` burst, L2 SHA-256 tokens, 5s stuck-key watchdog, 5 MB × 3 rotating `hid_audit.jsonl` |
| `omnibot_device/power.py` | Waveshare UPS HAT (D) (`INA219 @ 0x43`, `MCU @ 0x2d`), `sysfs` thermal read + `vcgencmd` 1.0s TTL cache |
| `omnibot_device/debug_ui.py` | Zero-CDN `/debug` HTML/JS + Canvas overlay (grid, calibration corners, Tap-to-Focus, E-STOP / Release All) |
| `omnibot_device/app.py` | 29 FastAPI routes (incl. `POST /v1/vision/focus`), `/v1/health` v1.1 (11 capabilities incl. `vision_smart_focus`), `X-Request-Id` middleware, `303` `?token=` strip + log redaction, `503` transport error propagation |
| `tests/test_{api,focus,hid,vision}.py` | 47 offline unit tests using mocks (never touch live `/dev/ttyUSB0` or camera in `unittest`) |

## 2. Subproject-Specific Engineering Invariants

1. **`capture_raw()` pre-rotated contract**: `PiCameraManager.capture_raw()` returns frames **already** rotated (`0°/180°` via ISP `libcamera.Transform`, `90°/270°` via `apply_rotation()`). Callers (`capture()`, `wait_stable()`, `calibrate(auto)`) must **never** call `apply_rotation()` a second time.
2. **SmartFocusEngine & full-FOV dual-stream**: Lock `sensor={"output_size": (2304, 1296)}` with `main` (default `1920×1080 @ 30fps`) + zero-copy `lores=(960, 544)` (`MappedArray`). Never reintroduce the distorted `2304×1296` preview preset (Pi 4 `/dev/video11` caps width at `1920 px`). Route both `POST /v1/vision/focus` and `POST /debug/af` through `SmartFocusEngine` using `display_point_to_frame_xy(..., hw_flipped_180=True)` so `rotate=180°` is not flipped twice, and keep 1-frame (30fps) / 2-frame (56fps) VCM lag compensation in `_sweep_lps_locked`.
3. **HW V4L2 MJPEG zero-copy fan-out**: Keep `0°/180°` streaming on `/dev/video11` `MJPEGEncoder` + `_SharedMjpegOutput` (`1080p@56fps` ~39% CPU) and client-side Canvas overlays — never encode per-client JPEG or draw grids onto raw frames.
4. **Concurrency & async E-STOP**: All HID writes serialize via `_op_lock`; `POST /v1/system/estop` must set `_estop_event` **without** waiting on `_op_lock` so active `spam_key` / `batch` loops abort immediately. Serial transport failures must propagate HTTP `503`, never fake `200`.
5. **Auth & redaction**: `OMNIBOT_NO_AUTH=1` must reject non-loopback `OMNIBOT_HOST`; `GET /debug?token=` must issue `HttpOnly; SameSite=strict` Cookie + `303` redirect to `/debug`; uvicorn access logs must redact `token=REDACTED`.
6. **Debian 13 (`trixie`) Dockerfile rules**: Retain `raspberrypi-archive-keyring_2025.1+rpt1_all.deb` (avoids `sqv` SHA1 rejection), explicitly install `libcamera-ipa` and `raspi-utils-core` under `--no-install-recommends`, and keep `libcamera`/`picamera2` from apt + Web stack via pip (`--break-system-packages`).
7. **Single serial holder & mock isolation**: `/dev/ttyUSB0` is owned solely by `CH9329Controller` (`app.py` calls `pwr.snapshot_all(include_hid=False)`); all tests inject `MockHIDController`.
8. **Spam whitelist**: `POST /v1/hid/spam_key` allows only non-destructive keys in `SPAM_ALLOWED_KEYS` (never `F10`, `Enter`, or modifiers), capped at `30s`, with immediate `estop` abort and `release_all()` on exit.
9. **Graceful Pi restart**: Always restart via `docker compose restart` (never `pkill -f` over SSH); keep `stop_grace_period: 15s` so `Picamera2` releases `/dev/video*` cleanly (~1.9s).

## 3. Mandatory Verification

```bash
# Inside Raspberry Pi container (must pass 47/47)
docker exec omnibot_device python3 -m unittest discover -s /app/tests -v

# Read-only live health check
docker exec omnibot_device curl -sf \
  -H "Authorization: Bearer $(cat /opt/omnibot/data/auth.key)" \
  http://127.0.0.1:8765/v1/health | python3 -m json.tool
```
