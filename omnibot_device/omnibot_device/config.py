"""Runtime configuration for omnibot-daemon."""

from __future__ import annotations

import json
import os
import secrets
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VALID_ROTATIONS = (0, 90, 180, 270)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw.strip())


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return float(raw.strip())


def atomic_write_text(path: Path, text: str, mode: int | None = None) -> None:
    """Atomically write UTF-8 text via a unique temp file in the same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            if mode is not None:
                try:
                    os.chmod(tmp_path, mode)
                except OSError:
                    pass
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def load_or_create_auth_key(key_file: Path) -> str:
    """Load an existing AuthKey or atomically create a new 0600 key without a world-readable window."""
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        key = key_file.read_text(encoding="utf-8").strip()
        if key:
            return key
    key = secrets.token_urlsafe(24)
    fd = os.open(str(key_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(key + "\n")
            fh.flush()
            os.fsync(fh.fileno())
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return key


def load_camera_config(path: Path) -> dict[str, Any]:
    """Load persisted runtime camera settings; return empty dict if absent or invalid."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_camera_config(path: Path, data: dict[str, Any]) -> None:
    """Atomically persist runtime camera settings to JSON."""
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


@dataclass
class Settings:
    host: str = "0.0.0.0"
    port: int = 8765
    data_dir: Path = field(default_factory=lambda: Path("/opt/omnibot/data"))
    auth_key: str = ""
    debug_no_auth: bool = False
    camera_rotate: int = 0
    camera_rotate_env_override: int | None = None
    preview_size: tuple[int, int] = (1920, 1080)
    preview_fps: int = 30
    preview_fps_env_override: int | None = None
    still_size: tuple[int, int] = (4608, 2592)
    frame_cache_size: int = 5
    preview_idle_timeout_s: float = 15.0
    watchdog_timeout_s: float = 3.0
    i2c_bus: int = 1
    ina219_addr: int = 0x43
    mcu_addr: int = 0x2D
    shunt_ohms: float = 0.01
    serial_port: str = "/dev/ttyUSB0"
    serial_baud: int = 9600
    hid_audit_max_bytes: int = 5 * 1024 * 1024
    hid_audit_backups: int = 3

    @property
    def auth_key_path(self) -> Path:
        return self.data_dir / "auth.key"

    @property
    def calibration_path(self) -> Path:
        return self.data_dir / "calibration.json"

    @property
    def camera_config_path(self) -> Path:
        return self.data_dir / "camera_config.json"

    def ensure_initialized(self) -> "Settings":
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if not self.auth_key:
            self.auth_key = load_or_create_auth_key(self.auth_key_path)
        if self.camera_rotate not in VALID_ROTATIONS:
            self.camera_rotate = 0
        return self

    @classmethod
    def from_env(cls) -> "Settings":
        data_dir = Path(os.getenv("OMNIBOT_DATA_DIR", "/opt/omnibot/data"))
        raw_rotate = os.getenv("OMNIBOT_CAMERA_ROTATE", "").strip()
        rotate = 0
        rotate_env_override: int | None = None
        if raw_rotate:
            try:
                parsed = int(raw_rotate)
            except ValueError:
                parsed = -1
            if parsed in VALID_ROTATIONS:
                rotate = parsed
                rotate_env_override = parsed

        raw_fps = os.getenv("OMNIBOT_PREVIEW_FPS", "").strip()
        preview_fps = 30
        preview_fps_env_override: int | None = None
        if raw_fps:
            preview_fps = max(1, min(56, int(raw_fps)))
            preview_fps_env_override = preview_fps

        settings = cls(
            host=os.getenv("OMNIBOT_HOST", "0.0.0.0"),
            port=_env_int("OMNIBOT_PORT", 8765),
            data_dir=data_dir,
            auth_key=os.getenv("OMNIBOT_AUTH_KEY", "").strip(),
            debug_no_auth=_env_bool("OMNIBOT_DEBUG_NO_AUTH", False),
            camera_rotate=rotate,
            camera_rotate_env_override=rotate_env_override,
            preview_fps=preview_fps,
            preview_fps_env_override=preview_fps_env_override,
            frame_cache_size=max(2, _env_int("OMNIBOT_FRAME_CACHE_SIZE", 5)),
            preview_idle_timeout_s=max(3.0, _env_float("OMNIBOT_PREVIEW_IDLE_S", 15.0)),
            watchdog_timeout_s=max(1.5, _env_float("OMNIBOT_WATCHDOG_S", 3.0)),
            serial_port=os.getenv("OMNIBOT_SERIAL_PORT", "/dev/ttyUSB0"),
            hid_audit_max_bytes=max(1024, _env_int("OMNIBOT_AUDIT_MAX_BYTES", 5 * 1024 * 1024)),
            hid_audit_backups=max(1, _env_int("OMNIBOT_AUDIT_BACKUPS", 3)),
        )
        return settings.ensure_initialized()
