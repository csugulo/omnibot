"""Singleton CameraManager: hardware V4L2 MJPEG zero-copy streaming + live tuning + AF-locked stills."""

from __future__ import annotations

import abc
import io
import math
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import contextmanager
from typing import Any, Iterator

import cv2
import numpy as np

from .config import VALID_ROTATIONS, Settings, load_camera_config, save_camera_config
from .focus import (
    FocusSample,
    RANGE_BOUNDS,
    SmartFocusResult,
    display_point_to_frame_xy,
    run_smart_focus,
    score_y_plane_multiscale,
)
from .vision import (
    ScreenCalibration,
    apply_rotation,
    compute_frame_diff_gray,
    delete_calibration,
    downsample_gray_320,
    draw_debug_overlay,
    encode_jpeg,
    load_calibration,
    map_display_point_to_sensor_window,
    rectify_frame,
    save_calibration,
)

# Full-FOV sensor mode (2304x1296 2x2 binned, max 56 fps) locked for all preview presets.
# Pi 4 /dev/video11 HW MJPEG caps width at 1920px and saturates around ~30fps at 1080p.
FULL_FOV_SENSOR_SIZE: tuple[int, int] = (2304, 1296)
PREVIEW_MAX_FPS_BY_SIZE: dict[tuple[int, int], int] = {
    (640, 360): 56,
    (1280, 720): 56,
    (1920, 1080): 30,
}
PREVIEW_SIZE_PRESETS: tuple[tuple[int, int], ...] = tuple(PREVIEW_MAX_FPS_BY_SIZE.keys())
STILL_SIZE_PRESETS: tuple[tuple[int, int], ...] = (
    (2304, 1296),
    (4608, 2592),
)
AF_MODES: tuple[str, ...] = ("continuous", "auto", "manual")
AF_RANGES: tuple[str, ...] = ("normal", "macro", "full")
FOCUS_ACTIONS: tuple[str, ...] = ("auto", "manual", "continuous", "status")


def _lores_size_for_main(main_size: tuple[int, int]) -> tuple[int, int]:
    """Return 16-aligned hardware lores YUV420 dimensions <= main_size for zero-copy Smart AF."""
    mw, mh = int(main_size[0]), int(main_size[1])
    if mw >= 1280 and mh >= 720:
        return (960, 544)
    return (min(mw, 640), min(mh, 368))

# Frames larger than 8 MB (e.g. 12MP raw BGR = 35.8 MB) are demoted to JPEG q=96 (~1.5 MB)
# once a newer frame is cached, slashing ring-buffer RSS by ~85% while keeping zoom instant on latest frame.
_HIGHRES_DEMOTE_BYTES = 8_000_000


def max_fps_for_preview_size(size: tuple[int, int]) -> int:
    return PREVIEW_MAX_FPS_BY_SIZE.get((int(size[0]), int(size[1])), 30)


def _presets_payload() -> dict[str, Any]:
    return {
        "preview_sizes": [list(s) for s in PREVIEW_SIZE_PRESETS],
        "preview_max_fps": {f"{w}x{h}": fps for (w, h), fps in PREVIEW_MAX_FPS_BY_SIZE.items()},
        "still_sizes": [list(s) for s in STILL_SIZE_PRESETS],
        "af_modes": list(AF_MODES),
        "af_ranges": list(AF_RANGES),
        "rotations": list(VALID_ROTATIONS),
        "fps_range": [1, max(PREVIEW_MAX_FPS_BY_SIZE.values())],
        "quality_range": [40, 95],
        "lens_position_range": [0.0, 10.0],
    }


def _quality_bucket(q: int) -> str:
    if q < 50:
        return "very_low"
    if q < 65:
        return "low"
    if q < 80:
        return "medium"
    if q < 90:
        return "high"
    return "very_high"


def _picamera2_quality(q: int) -> Any:
    from picamera2.encoders import Quality  # type: ignore

    mapping = {
        "very_low": Quality.VERY_LOW,
        "low": Quality.LOW,
        "medium": Quality.MEDIUM,
        "high": Quality.HIGH,
        "very_high": Quality.VERY_HIGH,
    }
    return mapping[_quality_bucket(q)]


def _hw_transform(rotate: int) -> Any:
    from libcamera import Transform  # type: ignore

    if rotate == 180:
        return Transform(hflip=1, vflip=1)
    return Transform()


class _SharedMjpegOutput(io.BufferedIOBase):
    """Receives hardware-encoded JPEG frames once from /dev/video11 and fans out bytes to all clients."""

    def __init__(self, on_frame: Any) -> None:
        super().__init__()
        self._on_frame = on_frame

    def writable(self) -> bool:
        return True

    def write(self, buf: Any) -> int:
        data = bytes(buf)
        if data:
            self._on_frame(data)
        return len(data)


class CachedFrame:
    """Memory-bounded frame cache entry supporting transparent JPEG demotion for older high-res stills."""

    def __init__(
        self,
        frame_id: str,
        bgr_highres: np.ndarray,
        rectified: bool,
        created_at: float,
        meta: dict[str, Any],
        rotate: int,
    ) -> None:
        self.frame_id = frame_id
        self._bgr: np.ndarray | None = bgr_highres
        self._jpeg_compressed: bytes | None = None
        self.rectified = rectified
        self.created_at = created_at
        self.meta = meta
        self.rotate = rotate

    @property
    def is_compressed(self) -> bool:
        return self._bgr is None and self._jpeg_compressed is not None

    @property
    def bgr_highres(self) -> np.ndarray:
        arr = self._bgr
        if arr is not None:
            return arr
        jpg = self._jpeg_compressed
        if jpg is None:
            raise RuntimeError("CachedFrame buffer is empty")
        decoded = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
        if decoded is None:
            raise RuntimeError("CachedFrame JPEG decode failed")
        return decoded

    def demote_to_jpeg(self, quality: int = 96) -> bool:
        """Compress large raw BGR buffers to JPEG q=96 and drop raw ndarray (race-free)."""
        arr = self._bgr
        if arr is None or arr.nbytes <= _HIGHRES_DEMOTE_BYTES:
            return False
        jpg = encode_jpeg(arr, quality=quality)
        # Assign compressed bytes BEFORE dropping _bgr so concurrent readers never observe both None
        self._jpeg_compressed = jpg
        self._bgr = None
        return True


class CameraBackend(abc.ABC):
    """Interface implemented by PiCameraManager (hardware) and MockCameraManager (tests)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.rotate: int = settings.camera_rotate
        self._rotate_source: str = "default"
        self.grid: bool = True
        self.preview_size: tuple[int, int] = settings.preview_size
        self.still_size: tuple[int, int] = settings.still_size
        self.preview_fps: int = settings.preview_fps
        self.preview_quality: int = 80
        self.af_mode: str = "continuous"
        self.af_range: str = "normal"
        self.manual_lens_position: float = 2.5
        self.af_window_norm: list[float] | None = None
        self._focus_box_ratio: float = 0.16

        self._load_persisted_camera_config()

        # Priority: explicit non-empty env > /data/camera_config.json > neutral default (0°)
        if settings.camera_rotate_env_override is not None:
            self.rotate = settings.camera_rotate_env_override
            self._rotate_source = "env"
        if settings.preview_fps_env_override is not None:
            self.preview_fps = min(
                settings.preview_fps_env_override,
                max_fps_for_preview_size(self.preview_size),
            )

        self._cache_lock = threading.Lock()
        self._cache: OrderedDict[str, CachedFrame] = OrderedDict()
        self._calib: ScreenCalibration | None = load_calibration(settings.calibration_path)

    def _load_persisted_camera_config(self) -> None:
        saved = load_camera_config(self.settings.camera_config_path)
        if not saved:
            return
        try:
            rot = saved.get("rotate")
            if isinstance(rot, int) and not isinstance(rot, bool) and rot in VALID_ROTATIONS:
                self.rotate = rot
                self._rotate_source = "persisted"
            if isinstance(saved.get("grid"), bool):
                self.grid = saved["grid"]
            ps = saved.get("preview_size")
            if isinstance(ps, list) and len(ps) == 2:
                sz = (int(ps[0]), int(ps[1]))
                # Auto-migrate legacy 2304x1296 preview (exceeded Pi 4 /dev/video11 1920px HW width limit)
                if sz == (2304, 1296):
                    sz = (1920, 1080)
                if sz in PREVIEW_SIZE_PRESETS:
                    self.preview_size = sz
            ss = saved.get("still_size")
            if isinstance(ss, list) and len(ss) == 2:
                sz = (int(ss[0]), int(ss[1]))
                if sz in STILL_SIZE_PRESETS:
                    self.still_size = sz
            max_fps = max_fps_for_preview_size(self.preview_size)
            fps = saved.get("preview_fps")
            if isinstance(fps, int) and not isinstance(fps, bool):
                self.preview_fps = max(1, min(max_fps, fps))
            elif self.preview_fps > max_fps:
                self.preview_fps = max_fps
            q = saved.get("preview_quality")
            if isinstance(q, int) and not isinstance(q, bool) and 40 <= q <= 95:
                self.preview_quality = q
            if saved.get("af_mode") in AF_MODES:
                self.af_mode = saved["af_mode"]
            if saved.get("af_range") in AF_RANGES:
                self.af_range = saved["af_range"]
            lp = saved.get("manual_lens_position")
            if isinstance(lp, (int, float)) and not isinstance(lp, bool) and 0.0 <= float(lp) <= 10.0:
                self.manual_lens_position = round(float(lp), 3)
        except Exception:
            pass

    def _persist_camera_config(self) -> None:
        save_camera_config(
            self.settings.camera_config_path,
            {
                "rotate": self.rotate,
                "grid": self.grid,
                "preview_size": list(self.preview_size),
                "still_size": list(self.still_size),
                "preview_fps": self.preview_fps,
                "preview_quality": self.preview_quality,
                "af_mode": self.af_mode,
                "af_range": self.af_range,
                "manual_lens_position": self.manual_lens_position,
                "updated_at": round(time.time(), 3),
            },
        )

    @abc.abstractmethod
    def start(self) -> None: ...

    @abc.abstractmethod
    def shutdown(self) -> None: ...

    def is_stopping(self) -> bool:
        return False

    @abc.abstractmethod
    def get_status(self) -> dict[str, Any]: ...

    @abc.abstractmethod
    def capture_raw(self, highres: bool = True, autofocus: bool = True) -> tuple[np.ndarray, dict[str, Any]]:
        """Return a BGR image already rotated to match self.rotate, plus formatted metadata."""

    @abc.abstractmethod
    def trigger_af(self, x: float | None = None, y: float | None = None) -> dict[str, Any]: ...

    @abc.abstractmethod
    def smart_focus(
        self,
        action: str = "auto",
        x: float | None = None,
        y: float | None = None,
        box_ratio: float | None = None,
        af_range: str | None = None,
        lens_position: float | None = None,
        persist: bool = False,
    ) -> dict[str, Any]: ...

    @abc.abstractmethod
    def register_stream_client(self) -> None: ...

    @abc.abstractmethod
    def unregister_stream_client(self) -> None: ...

    @abc.abstractmethod
    def wait_next_preview_jpeg(self, last_seq: int, timeout: float = 1.0) -> tuple[int, bytes | None]: ...

    def get_calibration(self) -> ScreenCalibration | None:
        with self._cache_lock:
            return self._calib

    def set_calibration(self, calib: ScreenCalibration) -> None:
        save_calibration(self.settings.calibration_path, calib)
        with self._cache_lock:
            self._calib = calib

    def clear_calibration(self) -> bool:
        deleted = delete_calibration(self.settings.calibration_path)
        with self._cache_lock:
            self._calib = None
        return deleted

    def _validate_and_apply_config(
        self,
        rotate: int | None = None,
        grid: bool | None = None,
        preview_fps: int | None = None,
        preview_quality: int | None = None,
        preview_size: tuple[int, int] | None = None,
        still_size: tuple[int, int] | None = None,
        af_mode: str | None = None,
        af_range: str | None = None,
        lens_position: float | None = None,
    ) -> dict[str, bool]:
        changed = {
            "preview_size": False,
            "still_size": False,
            "rotate": False,
            "quality_bucket": False,
            "controls": False,
        }
        if rotate is not None:
            if rotate not in VALID_ROTATIONS:
                raise ValueError(f"rotate must be one of {VALID_ROTATIONS}")
            if rotate != self.rotate:
                self.rotate = rotate
                changed["rotate"] = True
        if grid is not None:
            self.grid = bool(grid)

        if preview_size is not None:
            sz = (int(preview_size[0]), int(preview_size[1]))
            if sz not in PREVIEW_SIZE_PRESETS:
                raise ValueError(f"preview_size must be one of {[list(p) for p in PREVIEW_SIZE_PRESETS]}")
            if sz != self.preview_size:
                self.preview_size = sz
                changed["preview_size"] = True

        max_fps = max_fps_for_preview_size(self.preview_size)
        if preview_fps is not None:
            fps = int(preview_fps)
            if not (1 <= fps <= max_fps):
                raise ValueError(
                    f"preview_fps for {self.preview_size[0]}x{self.preview_size[1]} must be between 1 and {max_fps}"
                )
            if fps != self.preview_fps:
                self.preview_fps = fps
                changed["controls"] = True
        elif self.preview_fps > max_fps:
            self.preview_fps = max_fps
            changed["controls"] = True

        if preview_quality is not None:
            q = int(preview_quality)
            if not (40 <= q <= 95):
                raise ValueError("preview_quality must be between 40 and 95")
            if _quality_bucket(q) != _quality_bucket(self.preview_quality):
                changed["quality_bucket"] = True
            self.preview_quality = q

        if still_size is not None:
            sz = (int(still_size[0]), int(still_size[1]))
            if sz not in STILL_SIZE_PRESETS:
                raise ValueError(f"still_size must be one of {[list(p) for p in STILL_SIZE_PRESETS]}")
            if sz != self.still_size:
                self.still_size = sz
                changed["still_size"] = True
        if af_mode is not None:
            if af_mode not in AF_MODES:
                raise ValueError(f"af_mode must be one of {AF_MODES}")
            if af_mode != self.af_mode:
                self.af_mode = af_mode
                changed["controls"] = True
        if af_range is not None:
            if af_range not in AF_RANGES:
                raise ValueError(f"af_range must be one of {AF_RANGES}")
            if af_range != self.af_range:
                self.af_range = af_range
                changed["controls"] = True
        if lens_position is not None:
            lp = float(lens_position)
            if not (0.0 <= lp <= 10.0):
                raise ValueError("lens_position must be between 0.0 and 10.0")
            self.manual_lens_position = round(lp, 3)
            changed["controls"] = True
        if rotate is not None and self.settings.camera_rotate_env_override is None:
            self._rotate_source = "persisted"
        self._persist_camera_config()
        return changed

    def set_config(
        self,
        rotate: int | None = None,
        grid: bool | None = None,
        preview_fps: int | None = None,
        preview_quality: int | None = None,
        preview_size: tuple[int, int] | None = None,
        still_size: tuple[int, int] | None = None,
        af_mode: str | None = None,
        af_range: str | None = None,
        lens_position: float | None = None,
    ) -> dict[str, Any]:
        self._validate_and_apply_config(
            rotate=rotate,
            grid=grid,
            preview_fps=preview_fps,
            preview_quality=preview_quality,
            preview_size=preview_size,
            still_size=still_size,
            af_mode=af_mode,
            af_range=af_range,
            lens_position=lens_position,
        )
        return self.get_status()

    def _store_frame(self, bgr: np.ndarray, rectified: bool, meta: dict[str, Any]) -> CachedFrame:
        fid = uuid.uuid4().hex[:12]
        entry = CachedFrame(
            frame_id=fid,
            bgr_highres=bgr,
            rectified=rectified,
            created_at=time.time(),
            meta=meta,
            rotate=self.rotate,
        )
        to_demote: list[CachedFrame] = []
        with self._cache_lock:
            for existing in self._cache.values():
                if existing._bgr is not None and existing._bgr.nbytes > _HIGHRES_DEMOTE_BYTES:
                    to_demote.append(existing)
            self._cache[fid] = entry
            self._cache.move_to_end(fid)
            while len(self._cache) > self.settings.frame_cache_size:
                self._cache.popitem(last=False)
        # Demote older >8MB frames to JPEG q=96 outside _cache_lock so readers never stall
        for old in to_demote:
            try:
                old.demote_to_jpeg(quality=96)
            except Exception:
                pass
        return entry

    def get_cached_frame(self, frame_id: str | None = None) -> CachedFrame | None:
        with self._cache_lock:
            if not self._cache:
                return None
            if frame_id is None:
                return next(reversed(self._cache.values()))
            return self._cache.get(frame_id)

    def capture(
        self,
        rectify: bool = True,
        highres: bool = True,
        autofocus: bool = True,
    ) -> CachedFrame:
        # capture_raw() already applies self.rotate (via ISP Transform or software rotate)
        img, meta = self.capture_raw(highres=highres, autofocus=autofocus)
        applied_rectify = False
        calib = self.get_calibration()
        if rectify and calib is not None:
            img = rectify_frame(img, calib)
            applied_rectify = True
        return self._store_frame(img, applied_rectify, meta)

    def get_snapshot_jpeg(self, with_grid: bool = False, quality: int = 90) -> bytes:
        img, _ = self.capture_raw(highres=False, autofocus=False)
        if with_grid:
            img = draw_debug_overlay(img, self.get_calibration(), show_grid=self.grid)
        return encode_jpeg(img, quality=quality)

    def wait_stable(
        self,
        timeout_ms: int = 4000,
        diff_threshold: float = 0.01,
        poll_interval_ms: int = 250,
        stable_frames_required: int = 2,
        rectify: bool = True,
        min_wait_ms: int = 0,
        abort_event: threading.Event | None = None,
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        deadline = t0 + max(0.2, timeout_ms / 1000.0)
        poll_s = max(0.05, poll_interval_ms / 1000.0)
        min_wait_s = max(0.0, min_wait_ms / 1000.0)
        grace_s = min(0.9, max(0.3, (timeout_ms / 1000.0) / 4.0))
        post_change_req = max(stable_frames_required, 3) if poll_interval_ms <= 150 else stable_frames_required

        prev_img, meta = self.capture_raw(highres=False, autofocus=False)
        prev_gray = downsample_gray_320(prev_img)
        stable_count = 0
        saw_change = False
        aborted = False
        last_diff = 1.0

        while time.monotonic() < deadline:
            if abort_event is not None and abort_event.is_set():
                aborted = True
                break
            if abort_event is not None:
                if abort_event.wait(timeout=poll_s):
                    aborted = True
                    break
            else:
                time.sleep(poll_s)
            curr_img, meta = self.capture_raw(highres=False, autofocus=False)
            curr_gray = downsample_gray_320(curr_img)
            last_diff = compute_frame_diff_gray(prev_gray, curr_gray)
            prev_img = curr_img
            prev_gray = curr_gray
            if last_diff <= diff_threshold:
                stable_count += 1
                elapsed_s = time.monotonic() - t0
                needed = post_change_req if saw_change else stable_frames_required
                if stable_count >= needed and elapsed_s >= min_wait_s:
                    if saw_change or elapsed_s >= grace_s:
                        break
            else:
                saw_change = True
                stable_count = 0

        img = prev_img
        applied_rectify = False
        calib = self.get_calibration()
        if rectify and calib is not None and not aborted:
            img = rectify_frame(img, calib)
            applied_rectify = True
        entry = self._store_frame(img, applied_rectify, meta)
        needed_final = post_change_req if saw_change else stable_frames_required
        return {
            "frame": entry,
            "stable": (not aborted) and (stable_count >= needed_final),
            "saw_change": saw_change,
            "aborted": aborted,
            "last_diff": round(last_diff, 5),
            "elapsed_ms": int((time.monotonic() - t0) * 1000),
        }


def _stream_array_to_bgr(
    arr: np.ndarray,
    is_yuv420: bool = False,
    target_width: int | None = None,
) -> np.ndarray:
    """Convert Picamera2 main stream arrays (I420 YUV420, RGBA, or BGR-ordered RGB888) to 3-channel BGR."""
    if is_yuv420 or arr.ndim == 2:
        bgr = cv2.cvtColor(arr, cv2.COLOR_YUV2BGR_I420)
        if target_width is not None and bgr.shape[1] > target_width:
            bgr = bgr[:, :target_width]
        return bgr
    if arr.ndim == 3 and arr.shape[2] == 4:
        return cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
    # Picamera2 RGB888 maps directly to OpenCV BGR byte order in memory
    return arr.copy()


def _format_meta(md: dict[str, Any]) -> dict[str, Any]:
    lp = float(md.get("LensPosition", 0.0) or 0.0)
    dist_cm = round(100.0 / lp, 1) if lp > 0.05 else None
    return {
        "lens_position": round(lp, 3),
        "dist_cm": dist_cm,
        "focus_fom": int(md.get("FocusFoM", 0) or 0),
        "af_state": int(md.get("AfState", -1)),
        "exposure_us": int(md.get("ExposureTime", 0) or 0),
        "gain": round(float(md.get("AnalogueGain", 0.0) or 0.0), 2),
        "sensor_temp_c": round(float(md.get("SensorTemperature", 0.0) or 0.0), 1)
        if md.get("SensorTemperature") is not None
        else None,
    }


def _libcamera_af_controls(
    af_mode: str,
    af_range: str,
    lens_position: float,
    frame_duration_us: int,
    af_window: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """Drive IMX708 VCM in deterministic Manual+Fast mode so SmartFocusEngine owns AF (zero PDAF hunting)."""
    from libcamera import controls  # type: ignore

    _ = (af_mode, af_range, af_window)
    return {
        "AfMode": controls.AfModeEnum.Manual,
        "AfSpeed": controls.AfSpeedEnum.Fast,
        "AfMetering": controls.AfMeteringEnum.Auto,
        "LensPosition": round(max(0.0, min(10.0, float(lens_position))), 3),
        "FrameDurationLimits": (frame_duration_us, frame_duration_us),
    }


def _thumb_diff(a: np.ndarray | None, b: np.ndarray | None) -> float:
    if a is None or b is None or a.shape != b.shape:
        return 0.0
    return float(np.mean(cv2.absdiff(a, b))) / 255.0


def _roi_thumb_diff(
    a: np.ndarray | None,
    b: np.ndarray | None,
    fx: float,
    fy: float,
    ratio: float,
) -> float:
    if a is None or b is None or a.shape != b.shape:
        return 0.0
    h, w = a.shape[:2]
    r = max(0.16, min(0.60, float(ratio)))
    bw = max(16, int(round(w * r)))
    bh = max(12, int(round(h * r)))
    cx = int(round(max(0.0, min(1.0, fx)) * w))
    cy = int(round(max(0.0, min(1.0, fy)) * h))
    x0 = max(0, min(w - bw, cx - bw // 2))
    y0 = max(0, min(h - bh, cy - bh // 2))
    return float(np.mean(cv2.absdiff(a[y0 : y0 + bh, x0 : x0 + bw], b[y0 : y0 + bh, x0 : x0 + bw]))) / 255.0


class PiCameraManager(CameraBackend):
    """Hardware Picamera2 singleton with full-FOV 1080p/720p V4L2 MJPEG + zero-copy lores SmartFocus."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._hw_lock = threading.RLock()
        self._cond = threading.Condition()
        self._pause_lock = threading.Lock()
        self._pause_count = 0
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._picam2: Any = None
        self._encoder: Any = None
        self._streaming_active = False
        self._hw_encoding = False
        self._has_lores = False
        self._lores_size: tuple[int, int] = _lores_size_for_main(self.preview_size)
        self._encoder_mode = "idle"

        self._stream_clients = 0
        self._last_demand_ts = 0.0
        self._last_frame_ts = 0.0
        self._latest_jpeg: bytes | None = None
        self._latest_meta: dict[str, Any] = {}
        self._frame_seq = 0
        self._fps = 0.0
        self._fps_t0 = time.monotonic()
        self._fps_n = 0
        self._watchdog_alert: str | None = None
        self._last_reconnect_ts = 0.0
        self._reconnect_failures = 0
        self._next_reconnect_after = 0.0
        self._hw_output = _SharedMjpegOutput(self._on_encoded_jpeg)

        # SmartFocusEngine state
        self._locked_lp: float | None = self.manual_lens_position if self.af_mode == "manual" else None
        self._locked_sharpness: float = 0.0
        self._locked_wide_sharpness: float = 0.0
        self._smart_af_ok: bool = self.af_mode == "manual"
        self._smart_low_texture: bool = False
        self._smart_roi_fallback: str | None = None
        self._smart_method: str | None = "manual" if self.af_mode == "manual" else None
        self._smart_elapsed_ms: int | None = None
        self._smart_samples: list[list[float]] = []
        self._last_af_ts: float = 0.0

        # Active Smart AF probe synchronization (protected by self._cond)
        self._af_probe_active: bool = False
        self._af_probe_roi: tuple[float, float, float] = (0.5, 0.5, 0.16)
        self._af_frame_seq: int = 0
        self._af_latest_sample: tuple[int, float, float, float, float, float, int] | None = None
        self._af_latest_thumb: np.ndarray | None = None

        # Anti-hunting continuous AF scene monitor state
        self._mon_last_ts: float = 0.0
        self._mon_prev_thumb: np.ndarray | None = None
        self._mon_lock_thumb: np.ndarray | None = None
        self._mon_saw_big_move: bool = False
        self._mon_calm_ticks: int = 0
        self._mon_blur_ticks: int = 0
        self._mon_last_sharpness: float = 0.0
        self._continuous_refocus_needed: bool = False

    @contextmanager
    def _pause_preview_loop(self) -> Iterator[None]:
        with self._pause_lock:
            self._pause_count += 1
        try:
            yield
        finally:
            with self._pause_lock:
                self._pause_count = max(0, self._pause_count - 1)

    def _is_preview_paused(self) -> bool:
        with self._pause_lock:
            return self._pause_count > 0

    def is_stopping(self) -> bool:
        return self._stop_event.is_set()

    def _frame_duration_us(self) -> int:
        return int(round(1_000_000 / max(1, self.preview_fps)))

    def _use_hw_mjpeg(self) -> bool:
        return self.rotate in (0, 180)

    def _active_lens_position(self) -> float:
        if self.af_mode == "manual":
            return self.manual_lens_position
        if self._locked_lp is not None:
            return self._locked_lp
        return self.manual_lens_position

    def _reset_continuous_monitor(self, lock_thumb: np.ndarray | None = None) -> None:
        self._mon_saw_big_move = False
        self._mon_calm_ticks = 0
        self._mon_blur_ticks = 0
        self._continuous_refocus_needed = False
        if lock_thumb is not None:
            self._mon_lock_thumb = lock_thumb.copy()
            self._mon_prev_thumb = lock_thumb.copy()

    def _on_encoded_jpeg(self, data: bytes) -> None:
        now = time.monotonic()
        with self._cond:
            self._latest_jpeg = data
            self._frame_seq += 1
            self._last_frame_ts = now
            self._watchdog_alert = None
            self._reconnect_failures = 0
            self._next_reconnect_after = 0.0
            self._fps_n += 1
            dt = now - self._fps_t0
            if dt >= 1.0:
                self._fps = self._fps_n / dt
                self._fps_n = 0
                self._fps_t0 = now
            self._cond.notify_all()

    def _post_meta_callback(self, request: Any) -> None:
        try:
            md = request.get_metadata()
            now = time.monotonic()
            with self._cond:
                self._latest_meta = md
                probe_active = self._af_probe_active
                probe_roi = self._af_probe_roi
                has_lores = self._has_lores and self._streaming_active
                lw, lh = self._lores_size
                need_mon = (
                    has_lores
                    and not probe_active
                    and self.af_mode == "continuous"
                    and self._locked_lp is not None
                    and not self._continuous_refocus_needed
                    and (now - self._mon_last_ts) >= 0.25
                )
                if need_mon:
                    self._mon_last_ts = now

            if has_lores and (probe_active or need_mon):
                try:
                    from picamera2 import MappedArray  # type: ignore

                    with MappedArray(request, "lores") as m:
                        arr = m.array
                        y_h = min(lh, arr.shape[0])
                        y_w = min(lw, arr.shape[1])
                        y_plane = arr[:y_h, :y_w]

                        if probe_active:
                            fx, fy, box_r = probe_roi
                            s_t, s_m, s_w, ed = score_y_plane_multiscale(y_plane, fx, fy, box_r)
                            thumb = cv2.resize(y_plane, (160, 90), interpolation=cv2.INTER_AREA)
                            lp = float(md.get("LensPosition", 0.0) or 0.0)
                            fom = int(md.get("FocusFoM", 0) or 0)
                            with self._cond:
                                self._af_frame_seq += 1
                                self._af_latest_sample = (self._af_frame_seq, lp, s_t, s_m, s_w, ed, fom)
                                self._af_latest_thumb = thumb
                                self._cond.notify_all()
                        elif need_mon:
                            nx, ny = self.af_window_norm if self.af_window_norm else (0.5, 0.5)
                            fx, fy = display_point_to_frame_xy(nx, ny, self.rotate, hw_flipped_180=self._hw_encoding)
                            s_t, s_m, s_w, ed = score_y_plane_multiscale(y_plane, fx, fy, self._focus_box_ratio)
                            thumb = cv2.resize(y_plane, (160, 90), interpolation=cv2.INTER_AREA)
                            is_pt = self.af_window_norm is not None
                            cur_target = s_t if (is_pt and self._smart_roi_fallback == "exact") else (
                                s_m if (is_pt and self._smart_roi_fallback == "expanded_36pct") else s_w
                            )
                            with self._cond:
                                self._mon_last_sharpness = cur_target
                                if self._mon_lock_thumb is None:
                                    self._mon_lock_thumb = thumb
                                    self._mon_prev_thumb = thumb
                                else:
                                    f_diff = _thumb_diff(thumb, self._mon_prev_thumb)
                                    r_diff = _thumb_diff(thumb, self._mon_lock_thumb)
                                    roi_f_diff = _roi_thumb_diff(
                                        thumb, self._mon_prev_thumb, fx, fy, self._focus_box_ratio
                                    )
                                    roi_r_diff = _roi_thumb_diff(
                                        thumb, self._mon_lock_thumb, fx, fy, self._focus_box_ratio
                                    )
                                    self._mon_prev_thumb = thumb

                                    if f_diff > 0.085:
                                        self._mon_saw_big_move = True
                                        self._mon_calm_ticks = 0
                                        self._mon_blur_ticks = 0
                                    elif f_diff < 0.020:
                                        self._mon_calm_ticks += 1
                                    else:
                                        self._mon_calm_ticks = 0

                                    # Sustained calm defocus on a changed subject (ignores moving video/scrolling)
                                    if (
                                        self._locked_sharpness > 25.0
                                        and roi_f_diff < 0.020
                                        and roi_r_diff > 0.14
                                        and cur_target < self._locked_sharpness * 0.52
                                        and (s_w < self._locked_wide_sharpness * 0.80 or ed > 0.015)
                                    ):
                                        self._mon_blur_ticks += 1
                                    else:
                                        self._mon_blur_ticks = 0

                                    if (now - self._last_af_ts) >= 2.5:
                                        pan_settled = self._mon_saw_big_move and self._mon_calm_ticks >= 2 and r_diff > 0.12
                                        static_defocus = self._mon_blur_ticks >= 3
                                        if pan_settled or static_defocus:
                                            self._continuous_refocus_needed = True
                except Exception:
                    pass
        except Exception:
            pass

    def _current_af_window(self) -> tuple[int, int, int, int] | None:
        if self.af_window_norm is None or self._picam2 is None:
            return None
        with self._cond:
            live_crop = self._latest_meta.get("ScalerCrop")
        if (
            isinstance(live_crop, (list, tuple))
            and len(live_crop) == 4
            and int(live_crop[2]) > 0
            and int(live_crop[3]) > 0
        ):
            active_crop = (int(live_crop[0]), int(live_crop[1]), int(live_crop[2]), int(live_crop[3]))
        else:
            active_crop = tuple(
                self._picam2.camera_properties.get("ScalerCropMaximum", (16, 24, 4608, 2592))
            )
        return map_display_point_to_sensor_window(
            self.af_window_norm[0],
            self.af_window_norm[1],
            self.rotate,
            active_crop,  # type: ignore[arg-type]
            hw_flipped_180=True,
        )

    def _apply_live_controls(self) -> None:
        if self._picam2 is None or not self._streaming_active:
            return
        ctrls = _libcamera_af_controls(
            self.af_mode,
            self.af_range,
            self._active_lens_position(),
            self._frame_duration_us(),
            af_window=self._current_af_window(),
        )
        self._picam2.set_controls(ctrls)

    def _init_picam2(self) -> None:
        from picamera2 import Picamera2  # type: ignore

        if self._picam2 is not None:
            self._stop_stream_hw()
            try:
                self._picam2.close()
            except Exception:
                pass
            self._picam2 = None
            # Let kernel unicam (/dev/video0) and bcm2835-codec release DMA buffers cleanly after EIO
            time.sleep(0.6)

        picam2 = Picamera2()
        picam2.post_callback = self._post_meta_callback
        self._picam2 = picam2
        self._streaming_active = False
        self._hw_encoding = False
        self._has_lores = False
        self._encoder_mode = "idle"

    def _sync_actual_lores_size(self, fallback: tuple[int, int]) -> None:
        try:
            cfg = self._picam2.camera_configuration() or {}
            lores_cfg = cfg.get("lores")
            if isinstance(lores_cfg, dict) and lores_cfg.get("size"):
                sz = lores_cfg["size"]
                self._lores_size = (int(sz[0]), int(sz[1]))
                return
        except Exception:
            pass
        self._lores_size = fallback

    def _start_stream_hw(self) -> None:
        if self._picam2 is None:
            self._init_picam2()
        if self._streaming_active:
            return

        with self._cond:
            self._fps_t0 = time.monotonic()
            self._fps_n = 0

        lores_req = _lores_size_for_main(self.preview_size)

        if self._use_hw_mjpeg():
            try:
                from picamera2.encoders import MJPEGEncoder  # type: ignore
                from picamera2.outputs import FileOutput  # type: ignore

                vcfg = self._picam2.create_video_configuration(
                    main={"size": self.preview_size, "format": "YUV420"},
                    lores={"size": lores_req, "format": "YUV420"},
                    sensor={"output_size": FULL_FOV_SENSOR_SIZE},
                    transform=_hw_transform(self.rotate),
                    buffer_count=3,
                    encode="main",
                    controls={"FrameDurationLimits": (self._frame_duration_us(), self._frame_duration_us())},
                )
                self._picam2.configure(vcfg)
                self._sync_actual_lores_size(lores_req)
                enc = MJPEGEncoder()
                enc.framerate = min(self.preview_fps, 60)
                self._picam2.start_recording(
                    enc,
                    FileOutput(self._hw_output),
                    quality=_picamera2_quality(self.preview_quality),
                )
                self._encoder = enc
                self._streaming_active = True
                self._hw_encoding = True
                self._has_lores = True
                self._encoder_mode = "hw_v4l2_mjpeg"
                self._last_frame_ts = time.monotonic()
                self._apply_live_controls()
                return
            except Exception as exc:
                self._watchdog_alert = f"HW MJPEG fallback to SW: {exc}"
                self._stop_stream_hw()

        # Software single-encode fallback (used for 90°/270° rotation or if V4L2 encoder unavailable)
        pcfg = self._picam2.create_preview_configuration(
            main={"size": self.preview_size, "format": "RGB888"},
            lores={"size": lores_req, "format": "YUV420"},
            sensor={"output_size": FULL_FOV_SENSOR_SIZE},
            transform=_hw_transform(self.rotate),
        )
        self._picam2.configure(pcfg)
        self._sync_actual_lores_size(lores_req)
        self._picam2.start()
        self._streaming_active = True
        self._hw_encoding = False
        self._has_lores = True
        self._encoder_mode = "sw_shared_mjpeg"
        self._last_frame_ts = time.monotonic()
        self._apply_live_controls()

    def _stop_stream_hw(self) -> None:
        if self._picam2 is None:
            return
        with self._cond:
            self._has_lores = False
            self._streaming_active = False
        if self._hw_encoding:
            try:
                self._picam2.stop_recording()
            except Exception:
                pass
            self._hw_encoding = False
            self._encoder = None
        else:
            try:
                self._picam2.stop()
            except Exception:
                pass
        self._encoder_mode = "idle"

    def set_config(
        self,
        rotate: int | None = None,
        grid: bool | None = None,
        preview_fps: int | None = None,
        preview_quality: int | None = None,
        preview_size: tuple[int, int] | None = None,
        still_size: tuple[int, int] | None = None,
        af_mode: str | None = None,
        af_range: str | None = None,
        lens_position: float | None = None,
    ) -> dict[str, Any]:
        changed = self._validate_and_apply_config(
            rotate=rotate,
            grid=grid,
            preview_fps=preview_fps,
            preview_quality=preview_quality,
            preview_size=preview_size,
            still_size=still_size,
            af_mode=af_mode,
            af_range=af_range,
            lens_position=lens_position,
        )
        if self.af_mode == "manual" and lens_position is not None:
            self._locked_lp = self.manual_lens_position
            self._smart_af_ok = True
            self._smart_low_texture = False
            self._smart_method = "manual"
            self._reset_continuous_monitor()
        elif af_mode == "continuous" and self._locked_lp is None:
            self._continuous_refocus_needed = True
        elif af_mode in ("auto", "manual"):
            self._reset_continuous_monitor()

        needs_restart = changed["preview_size"] or changed["rotate"] or (
            changed["quality_bucket"] and self._hw_encoding
        )
        if needs_restart:
            with self._pause_preview_loop():
                with self._hw_lock:
                    if self._picam2 is not None and self._streaming_active:
                        self._stop_stream_hw()
                        with self._cond:
                            self._latest_jpeg = None
                        self._start_stream_hw()
        elif changed["controls"]:
            # Zero-interruption live update (FPS, AF mode, AF range, manual lens_position)
            with self._hw_lock:
                if self._picam2 is not None and self._streaming_active:
                    self._apply_live_controls()
        return self.get_status()

    def start(self) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="omnibot-camera", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        self._stop_event.set()
        with self._cond:
            self._cond.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        with self._hw_lock:
            self._stop_stream_hw()
            if self._picam2 is not None:
                try:
                    self._picam2.close()
                except Exception:
                    pass
                self._picam2 = None

    def _wants_preview(self) -> bool:
        if self._stream_clients > 0:
            return True
        return (time.monotonic() - self._last_demand_ts) < self.settings.preview_idle_timeout_s

    def _maybe_reconnect_hw(self, reason: str) -> None:
        now = time.monotonic()
        if now < self._next_reconnect_after:
            return
        self._reconnect_failures += 1
        backoff = min(10.0, 2.0 * (2 ** min(self._reconnect_failures - 1, 3)))
        self._last_reconnect_ts = now
        self._next_reconnect_after = now + backoff
        try:
            self._init_picam2()
        except Exception as re_exc:
            self._watchdog_alert = f"{reason}; CSI reconnect failed (retry in {backoff:.0f}s): {re_exc}"

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            if self._is_preview_paused():
                self._stop_event.wait(timeout=0.05)
                continue

            if not self._wants_preview():
                with self._hw_lock:
                    if self._streaming_active:
                        self._stop_stream_hw()
                        with self._cond:
                            self._fps = 0.0
                self._stop_event.wait(timeout=0.15)
                continue

            # Never sleep while holding _hw_lock so capture/AF/shutdown acquire it promptly
            sleep_after = 0.0
            run_bg_af = False
            with self._hw_lock:
                if self._stop_event.is_set() or self._is_preview_paused():
                    continue
                if not self._streaming_active:
                    try:
                        self._start_stream_hw()
                    except Exception as exc:
                        reason = f"CSI start error: {type(exc).__name__}: {exc}"
                        self._watchdog_alert = reason
                        self._maybe_reconnect_hw(reason)
                        sleep_after = 0.4
                elif self._hw_encoding:
                    stale = time.monotonic() - self._last_frame_ts
                    if stale > self.settings.watchdog_timeout_s:
                        reason = f"No HW MJPEG frame for {stale:.1f}s (check camera ribbon)"
                        self._watchdog_alert = reason
                        self._maybe_reconnect_hw(reason)
                    elif (
                        self.af_mode == "continuous"
                        and (self._locked_lp is None or self._continuous_refocus_needed)
                        and self._frame_seq >= 2
                    ):
                        run_bg_af = True
                    sleep_after = 0.0 if run_bg_af else 0.12
                else:
                    try:
                        req = self._picam2.capture_request()
                        try:
                            arr = req.make_array("main")
                            md = req.get_metadata()
                        finally:
                            req.release()
                        bgr = apply_rotation(arr, self.rotate) if self.rotate in (90, 270) else arr
                        jpg = encode_jpeg(bgr, quality=self.preview_quality)
                        with self._cond:
                            self._latest_meta = md
                        self._on_encoded_jpeg(jpg)
                        if (
                            self.af_mode == "continuous"
                            and (self._locked_lp is None or self._continuous_refocus_needed)
                            and self._frame_seq >= 2
                        ):
                            run_bg_af = True
                    except Exception as exc:
                        reason = f"CSI capture error: {type(exc).__name__}: {exc}"
                        self._watchdog_alert = reason
                        self._maybe_reconnect_hw(reason)
                        sleep_after = 0.3

            if run_bg_af and not self._stop_event.is_set() and not self._is_preview_paused():
                try:
                    pt = self.af_window_norm
                    self._run_smart_focus_locked(
                        x=pt[0] if pt else None,
                        y=pt[1] if pt else None,
                        box_ratio=self._focus_box_ratio,
                        af_range=self.af_range,
                        force_full_scan=(self._locked_lp is None),
                        persist=False,
                    )
                except Exception:
                    with self._cond:
                        self._continuous_refocus_needed = False
                        self._last_af_ts = time.monotonic()

            if sleep_after > 0.0:
                self._stop_event.wait(timeout=sleep_after)

    def register_stream_client(self) -> None:
        with self._cond:
            self._stream_clients += 1
            self._last_demand_ts = time.monotonic()
            self._cond.notify_all()

    def unregister_stream_client(self) -> None:
        with self._cond:
            self._stream_clients = max(0, self._stream_clients - 1)
            self._last_demand_ts = time.monotonic()

    def wait_next_preview_jpeg(self, last_seq: int, timeout: float = 1.0) -> tuple[int, bytes | None]:
        with self._cond:
            if self._stop_event.is_set():
                return self._frame_seq, None
            self._last_demand_ts = time.monotonic()
            self._cond.wait_for(
                lambda: self._frame_seq != last_seq or self._stop_event.is_set(),
                timeout=timeout,
            )
            if self._stop_event.is_set():
                return self._frame_seq, None
            return self._frame_seq, self._latest_jpeg

    def get_snapshot_jpeg(self, with_grid: bool = False, quality: int = 90) -> bytes:
        with self._cond:
            self._last_demand_ts = time.monotonic()
            jpg = self._latest_jpeg if self._streaming_active else None
        if jpg is not None and not with_grid:
            return jpg
        img, _ = self.capture_raw(highres=False, autofocus=False)
        if with_grid:
            img = draw_debug_overlay(img, self.get_calibration(), show_grid=self.grid)
        return encode_jpeg(img, quality=quality)

    def _sample_at_lp_locked(
        self,
        target_lp: float,
        settle: bool,
        fx: float,
        fy: float,
        box_ratio: float,
        first_read: bool = False,
    ) -> FocusSample:
        """Drive VCM to target_lp and read synchronized zero-copy lores ROI sharpness."""
        from libcamera import controls  # type: ignore

        target_lp = round(max(0.0, min(10.0, float(target_lp))), 3)

        with self._cond:
            cur_sample = self._af_latest_sample
            start_seq = self._af_frame_seq
            cur_lp = cur_sample[1] if cur_sample is not None else float(self._latest_meta.get("LensPosition", -1.0) or -1.0)
            fps_est = self._fps if self._fps > 5.0 else float(self.preview_fps)

        # If starting already at target_lp, just wait for 1 fresh lores measurement (0 VCM motion)
        if first_read and cur_lp >= 0.0 and abs(cur_lp - target_lp) <= 0.08:
            with self._cond:
                self._cond.wait_for(
                    lambda: (self._af_latest_sample is not None and self._af_frame_seq > start_seq)
                    or self._stop_event.is_set(),
                    timeout=0.35,
                )
                samp = self._af_latest_sample
            if samp is not None:
                return FocusSample(
                    lp=round(samp[1], 3),
                    tight=samp[2],
                    mid=samp[3],
                    wide=samp[4],
                    edge_density=samp[5],
                    fom=samp[6],
                    settled=True,
                )

        # Issue fast manual VCM move
        self._picam2.set_controls(
            {
                "AfMode": controls.AfModeEnum.Manual,
                "AfSpeed": controls.AfSpeedEnum.Fast,
                "LensPosition": target_lp,
            }
        )

        # Extra frames after metadata LensPosition arrives so DW9807 VCM finishes mechanical damping.
        # Measured on IMX708: metadata LensPosition leads optical image by 1 frame at 30fps, 2 at 56fps.
        lag_frames = 2 if fps_est > 38.0 else 1
        extra_frames = lag_frames

        delta = abs(target_lp - cur_lp) if cur_lp >= 0.0 else 5.0
        timeout_s = 0.70 if delta > 3.0 else 0.45
        deadline = time.monotonic() + timeout_s
        reached_seq: int | None = None
        last_seen_seq = start_seq

        while time.monotonic() < deadline and not self._stop_event.is_set():
            rem = max(0.01, deadline - time.monotonic())
            with self._cond:
                self._cond.wait_for(
                    lambda: self._af_frame_seq > last_seen_seq or self._stop_event.is_set(),
                    timeout=rem,
                )
                samp = self._af_latest_sample
                if samp is None or samp[0] <= last_seen_seq:
                    continue
                last_seen_seq = samp[0]
            if reached_seq is None:
                if abs(samp[1] - target_lp) <= 0.11:
                    reached_seq = samp[0]
                    if extra_frames == 0:
                        return FocusSample(
                            lp=round(samp[1], 3),
                            tight=samp[2],
                            mid=samp[3],
                            wide=samp[4],
                            edge_density=samp[5],
                            fom=samp[6],
                            settled=True,
                        )
            elif (samp[0] - reached_seq) >= extra_frames:
                return FocusSample(
                    lp=round(samp[1], 3),
                    tight=samp[2],
                    mid=samp[3],
                    wide=samp[4],
                    edge_density=samp[5],
                    fom=samp[6],
                    settled=True,
                )

        # Timeout fallback: return latest sample if available, else score decoded JPEG
        with self._cond:
            samp = self._af_latest_sample
            jpg = self._latest_jpeg
            md = dict(self._latest_meta)
        if samp is not None:
            return FocusSample(
                lp=round(samp[1], 3),
                tight=samp[2],
                mid=samp[3],
                wide=samp[4],
                edge_density=samp[5],
                fom=samp[6],
                settled=settle,
            )
        if jpg is not None:
            gray = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            if gray is not None:
                s_t, s_m, s_w, ed = score_y_plane_multiscale(gray, fx, fy, box_ratio)
                return FocusSample(
                    lp=round(float(md.get("LensPosition", target_lp) or target_lp), 3),
                    tight=s_t,
                    mid=s_m,
                    wide=s_w,
                    edge_density=ed,
                    fom=int(md.get("FocusFoM", 0) or 0),
                    settled=settle,
                )
        return FocusSample(lp=target_lp, tight=0.0, mid=0.0, wide=0.0, edge_density=0.0, fom=0, settled=settle)

    def _sweep_lps_locked(
        self,
        targets: list[float],
        early_stop_cb: Any,
        fx: float,
        fy: float,
        box_ratio: float,
    ) -> list[FocusSample]:
        """Pipeline a sequence of VCM LensPositions without paying per-step queue flush latency."""
        from libcamera import controls  # type: ignore

        if not targets:
            return []
        if not self._has_lores:
            out_fb: list[FocusSample] = []
            for t in targets:
                out_fb.append(self._sample_at_lp_locked(t, True, fx, fy, box_ratio))
                if early_stop_cb is not None and early_stop_cb(out_fb):
                    break
            return out_fb

        with self._cond:
            cur_sample = self._af_latest_sample
            cur_seq = self._af_frame_seq
            cur_lp = cur_sample[1] if cur_sample is not None else float(self._latest_meta.get("LensPosition", 2.5) or 2.5)
            fps_est = self._fps if self._fps > 5.0 else float(self.preview_fps)

        lag_frames = 2 if fps_est > 38.0 else 1
        pace_frames = 3 if fps_est > 38.0 else 2

        pending: list[dict[str, Any]] = []
        collected: list[FocusSample] = []
        match_idx = 0
        next_send_idx = 0
        last_sent_lp = cur_lp

        def _issue_target(t_lp: float, seq_now: int) -> int:
            clamped = round(max(0.0, min(10.0, float(t_lp))), 3)
            self._picam2.set_controls(
                {
                    "AfMode": controls.AfModeEnum.Manual,
                    "AfSpeed": controls.AfSpeedEnum.Fast,
                    "LensPosition": clamped,
                }
            )
            pending.append({"target": clamped, "sent_seq": seq_now, "matched_seq": None})
            slew_frames = int(math.ceil(abs(clamped - last_sent_lp) / 1.75))
            return seq_now + max(pace_frames, slew_frames + lag_frames)

        # Immediately issue the first target to start filling the pipeline
        next_send_seq = _issue_target(targets[0], cur_seq)
        last_sent_lp = targets[0]
        next_send_idx = 1

        max_wall_s = min(2.2, 0.50 + 0.14 * len(targets))
        deadline = time.monotonic() + max_wall_s
        last_seen_seq = cur_seq
        early_stopped = False

        while (
            time.monotonic() < deadline
            and not self._stop_event.is_set()
            and (match_idx < len(targets) if not early_stopped else False)
        ):
            rem = max(0.01, deadline - time.monotonic())
            with self._cond:
                self._cond.wait_for(
                    lambda: self._af_frame_seq > last_seen_seq or self._stop_event.is_set(),
                    timeout=rem,
                )
                samp = self._af_latest_sample
                if samp is None or samp[0] <= last_seen_seq:
                    continue
                last_seen_seq = samp[0]

            s_seq, s_lp, s_t, s_m, s_w, s_ed, s_fom = samp

            # 1. Check pending targets for lag-compensated arrival
            while match_idx < len(pending):
                item = pending[match_idx]
                if item["matched_seq"] is None:
                    if s_seq > item["sent_seq"] and abs(s_lp - item["target"]) <= 0.11:
                        item["matched_seq"] = s_seq
                    elif (
                        match_idx + 1 < len(pending)
                        and s_seq > pending[match_idx + 1]["sent_seq"]
                        and abs(s_lp - pending[match_idx + 1]["target"]) <= 0.11
                    ):
                        # Next target already arrived; skip overtaken item to prevent stall
                        match_idx += 1
                        continue
                    else:
                        break
                if (s_seq - item["matched_seq"]) >= lag_frames:
                    collected.append(
                        FocusSample(
                            lp=round(item["target"], 3),
                            tight=s_t,
                            mid=s_m,
                            wide=s_w,
                            edge_density=s_ed,
                            fom=s_fom,
                            settled=True,
                        )
                    )
                    match_idx += 1
                    if early_stop_cb is not None and early_stop_cb(collected):
                        early_stopped = True
                        break
                    # Check if the very next pending target already arrived on this same frame
                    continue
                break

            if early_stopped:
                break

            # 2. Pipeline the next target on schedule
            if next_send_idx < len(targets) and s_seq >= next_send_seq:
                t_lp = targets[next_send_idx]
                next_send_seq = _issue_target(t_lp, s_seq)
                last_sent_lp = t_lp
                next_send_idx += 1

        return collected

    def _run_smart_focus_locked(
        self,
        *,
        x: float | None = None,
        y: float | None = None,
        box_ratio: float | None = None,
        af_range: str | None = None,
        force_full_scan: bool = False,
        persist: bool = False,
    ) -> dict[str, Any]:
        """Run SmartFocusEngine on live zero-copy lores stream under _pause_preview_loop + _hw_lock."""
        t0 = time.monotonic()
        with self._cond:
            self._last_demand_ts = t0

        rng = af_range if (af_range in RANGE_BOUNDS) else self.af_range
        box_r = round(max(0.08, min(0.80, float(box_ratio))), 3) if box_ratio is not None else self._focus_box_ratio
        self._focus_box_ratio = box_r

        is_point_af = x is not None and y is not None
        if is_point_af:
            nx = round(max(0.0, min(1.0, float(x))), 4)
            ny = round(max(0.0, min(1.0, float(y))), 4)
            self.af_window_norm = [nx, ny]
        else:
            nx, ny = 0.5, 0.5
            self.af_window_norm = None

        with self._pause_preview_loop():
            with self._hw_lock:
                if self._picam2 is None:
                    self._init_picam2()
                if not self._streaming_active:
                    self._start_stream_hw()
                    with self._cond:
                        self._cond.wait_for(
                            lambda: (self._latest_jpeg is not None or self._frame_seq > 0)
                            or self._stop_event.is_set(),
                            timeout=1.5,
                        )

                fx, fy = display_point_to_frame_xy(nx, ny, self.rotate, hw_flipped_180=self._hw_encoding)
                cur_lp = self._locked_lp
                if cur_lp is None:
                    with self._cond:
                        md_lp = float(self._latest_meta.get("LensPosition", 0.0) or 0.0)
                    cur_lp = md_lp if md_lp > 0.05 else None

                sample_idx = 0

                def _sample_cb(lp_req: float, settle: bool) -> FocusSample:
                    nonlocal sample_idx
                    is_first = sample_idx == 0
                    sample_idx += 1
                    return self._sample_at_lp_locked(lp_req, settle, fx, fy, box_r, first_read=is_first)

                def _sweep_cb(targets: list[float], early_stop_cb: Any) -> list[FocusSample]:
                    return self._sweep_lps_locked(targets, early_stop_cb, fx, fy, box_r)

                with self._cond:
                    self._af_probe_roi = (fx, fy, box_r)
                    self._af_latest_sample = None
                    self._af_probe_active = True

                try:
                    result: SmartFocusResult = run_smart_focus(
                        _sample_cb,
                        af_range=rng,
                        current_lp=cur_lp,
                        is_point_af=is_point_af,
                        force_full_scan=force_full_scan,
                        sweep_fn=_sweep_cb,
                    )
                    with self._cond:
                        final_sample = self._af_latest_sample
                        final_thumb = self._af_latest_thumb
                finally:
                    with self._cond:
                        self._af_probe_active = False

                self._locked_lp = result.lens_position
                self._locked_sharpness = result.sharpness
                self._locked_wide_sharpness = final_sample[4] if final_sample is not None else result.sharpness
                self._smart_af_ok = result.ok
                self._smart_low_texture = result.low_texture
                self._smart_roi_fallback = result.roi_fallback
                self._smart_method = result.method
                self._smart_samples = result.samples
                self._smart_elapsed_ms = int((time.monotonic() - t0) * 1000)
                self._last_af_ts = time.monotonic()
                if self.af_mode == "manual":
                    self.manual_lens_position = result.lens_position
                self._reset_continuous_monitor(lock_thumb=final_thumb)
                self._apply_live_controls()
                if persist:
                    self.manual_lens_position = result.lens_position
                    self._persist_camera_config()

        st = self.get_status()
        st["ok"] = result.ok
        st["af_cycle_ok"] = result.ok
        st["af_elapsed_ms"] = self._smart_elapsed_ms
        st["sharpness"] = result.sharpness
        st["low_texture"] = result.low_texture
        st["roi_fallback"] = result.roi_fallback
        st["method"] = result.method
        st["samples"] = result.samples
        return st

    def _current_lores_sharpness_drop(self) -> bool:
        """Return True if SmartFocus has never locked, refocus is pending, or live sharpness dropped."""
        if self._locked_lp is None or self._continuous_refocus_needed:
            return True
        if (time.monotonic() - self._last_af_ts) < 2.0:
            return False
        if self._locked_sharpness > 25.0 and self._mon_last_sharpness > 0.0:
            return self._mon_last_sharpness < self._locked_sharpness * 0.72
        return False

    def capture_raw(self, highres: bool = True, autofocus: bool = True) -> tuple[np.ndarray, dict[str, Any]]:
        from libcamera import controls  # type: ignore

        with self._cond:
            self._last_demand_ts = time.monotonic()

        # Fast non-disruptive path for low-res frame grabs while hardware encoder is streaming
        if not highres and not autofocus:
            with self._cond:
                jpg = self._latest_jpeg if self._streaming_active else None
                md = dict(self._latest_meta)
            if jpg is not None:
                arr = np.frombuffer(jpg, dtype=np.uint8)
                bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if bgr is not None:
                    return bgr, self._decorate_meta(_format_meta(md))

        # Run SmartFocusEngine before capture only when requested and needed (never re-hunts locked scene!)
        if autofocus and self.af_mode != "manual" and self._current_lores_sharpness_drop():
            pt = self.af_window_norm
            self._run_smart_focus_locked(
                x=pt[0] if pt else None,
                y=pt[1] if pt else None,
                box_ratio=self._focus_box_ratio,
                af_range=self.af_range,
                force_full_scan=(self._locked_lp is None),
                persist=False,
            )

        with self._pause_preview_loop():
            try:
                with self._hw_lock:
                    if self._picam2 is None:
                        self._init_picam2()

                    was_streaming = self._streaming_active

                    if not highres:
                        if not was_streaming:
                            self._start_stream_hw()
                            if self._hw_encoding:
                                with self._cond:
                                    self._cond.wait_for(lambda: self._latest_jpeg is not None, timeout=1.5)
                            else:
                                time.sleep(0.25)
                        with self._cond:
                            jpg = self._latest_jpeg
                            md = dict(self._latest_meta)
                        if jpg is not None:
                            bgr = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
                            if bgr is not None:
                                return bgr, self._decorate_meta(_format_meta(md))
                        req = self._picam2.capture_request()
                        try:
                            arr = req.make_array("main")
                            md = req.get_metadata()
                        finally:
                            req.release()
                        bgr = _stream_array_to_bgr(
                            arr,
                            is_yuv420=self._hw_encoding,
                            target_width=self.preview_size[0],
                        )
                        return (
                            apply_rotation(bgr, self.rotate) if self.rotate in (90, 270) else bgr,
                            self._decorate_meta(_format_meta(md)),
                        )

                    # High-res 12MP/3MP capture: reuse exact SmartFocus-locked LensPosition (zero rescan!)
                    lp = self._active_lens_position()
                    self._stop_stream_hw()

                    still_cfg = self._picam2.create_still_configuration(
                        main={"size": self.still_size, "format": "RGB888"},
                        transform=_hw_transform(self.rotate),
                    )
                    self._picam2.configure(still_cfg)
                    self._picam2.start()
                    try:
                        self._picam2.set_controls(
                            {
                                "AfMode": controls.AfModeEnum.Manual,
                                "AfSpeed": controls.AfSpeedEnum.Fast,
                                "LensPosition": float(lp),
                            }
                        )
                        time.sleep(0.08)
                        req = self._picam2.capture_request()
                        try:
                            bgr = req.make_array("main")
                            md_still = req.get_metadata()
                        finally:
                            req.release()
                    finally:
                        self._picam2.stop()

                    if self.rotate in (90, 270):
                        bgr = apply_rotation(bgr, self.rotate)

                    with self._cond:
                        self._latest_meta = md_still
                        self._last_frame_ts = time.monotonic()
                        self._last_demand_ts = time.monotonic()

                    # Background _loop() restarts full-FOV preview stream holding exact locked lp
                    return bgr, self._decorate_meta(_format_meta(md_still))
            except Exception as exc:
                self._watchdog_alert = f"Still capture failed: {type(exc).__name__}: {exc}"
                try:
                    with self._hw_lock:
                        self._init_picam2()
                except Exception:
                    pass
                raise

    def trigger_af(self, x: float | None = None, y: float | None = None) -> dict[str, Any]:
        """Tap-to-Focus or Full-Frame AF via SmartFocusEngine while preserving current UI af_mode."""
        return self._run_smart_focus_locked(
            x=x,
            y=y,
            box_ratio=self._focus_box_ratio,
            af_range=self.af_range,
            force_full_scan=False,
            persist=False,
        )

    def smart_focus(
        self,
        action: str = "auto",
        x: float | None = None,
        y: float | None = None,
        box_ratio: float | None = None,
        af_range: str | None = None,
        lens_position: float | None = None,
        persist: bool = False,
    ) -> dict[str, Any]:
        if action not in FOCUS_ACTIONS:
            raise ValueError(f"action must be one of {FOCUS_ACTIONS}")
        if af_range is not None and af_range not in AF_RANGES:
            raise ValueError(f"af_range must be one of {AF_RANGES}")

        if action == "status":
            st = self.get_status()
            st["ok"] = True
            st["method"] = "status"
            return st

        if action == "manual":
            if lens_position is None:
                raise ValueError("lens_position is required when action='manual'")
            lp = round(max(0.0, min(10.0, float(lens_position))), 3)
            self.af_mode = "manual"
            if af_range is not None:
                self.af_range = af_range
            self.manual_lens_position = lp
            self._locked_lp = lp
            self._smart_af_ok = True
            self._smart_low_texture = False
            self._smart_method = "manual"
            self._smart_roi_fallback = None
            self._smart_elapsed_ms = 0
            self._smart_samples = []
            self._last_af_ts = time.monotonic()
            self._reset_continuous_monitor()
            with self._hw_lock:
                if self._picam2 is not None and self._streaming_active:
                    self._apply_live_controls()
            if persist:
                self._persist_camera_config()
            st = self.get_status()
            st["ok"] = True
            st["af_cycle_ok"] = True
            st["af_elapsed_ms"] = 0
            st["method"] = "manual"
            st["samples"] = []
            return st

        # action in ("auto", "continuous")
        self.af_mode = action
        if af_range is not None:
            self.af_range = af_range
        return self._run_smart_focus_locked(
            x=x,
            y=y,
            box_ratio=box_ratio,
            af_range=self.af_range,
            force_full_scan=False,
            persist=persist,
        )

    def _effective_af_state(self) -> int:
        if self._af_probe_active:
            return 1
        if self._smart_low_texture:
            return 3
        if self._locked_lp is not None and self._smart_af_ok:
            return 2
        return 0

    def _decorate_meta(self, fmt: dict[str, Any]) -> dict[str, Any]:
        fmt = dict(fmt)
        fmt["af_state"] = self._effective_af_state()
        if fmt["lens_position"] <= 0.05 and self._locked_lp is not None:
            fmt["lens_position"] = round(self._locked_lp, 3)
            fmt["dist_cm"] = round(100.0 / self._locked_lp, 1) if self._locked_lp > 0.05 else None
        fmt["sharpness"] = round(self._locked_sharpness, 1)
        return fmt

    def get_status(self) -> dict[str, Any]:
        with self._cond:
            md = dict(self._latest_meta)
            fps = self._fps
            seq = self._frame_seq
            clients = self._stream_clients
            active = self._streaming_active
            last_ts = self._last_frame_ts
            alert = self._watchdog_alert
            enc_mode = self._encoder_mode
            lores_sz = list(self._lores_size)

        stale_s = round(time.monotonic() - last_ts, 2) if (active and last_ts > 0) else None
        if stale_s is not None and stale_s > self.settings.watchdog_timeout_s and alert is None:
            alert = f"No CSI frame for {stale_s:.1f}s (check camera ribbon)"

        calib = self.get_calibration()
        fmt = self._decorate_meta(_format_meta(md))
        return {
            "online": alert is None,
            "streaming_active": active,
            "encoder_mode": enc_mode,
            "stream_clients": clients,
            "rotate": self.rotate,
            "rotate_source": self._rotate_source,
            "rotate_locked_by_env": self.settings.camera_rotate_env_override is not None,
            "grid": self.grid,
            "fps": round(fps, 1),
            "target_fps": self.preview_fps,
            "max_fps": max_fps_for_preview_size(self.preview_size),
            "preview_quality": self.preview_quality,
            "frame_seq": seq,
            "preview_size": list(self.preview_size),
            "lores_size": lores_sz,
            "still_size": list(self.still_size),
            "af_engine": "smart_roi",
            "af_mode": self.af_mode,
            "af_range": self.af_range,
            "manual_lens_position": self.manual_lens_position,
            "af_window_norm": self.af_window_norm,
            "low_texture": self._smart_low_texture,
            "roi_fallback": self._smart_roi_fallback,
            "af_method": self._smart_method,
            "af_elapsed_ms": self._smart_elapsed_ms,
            "presets": _presets_payload(),
            "watchdog_alert": alert,
            "frame_stale_s": stale_s,
            "calibrated": calib is not None,
            "calibration_rotate_mismatch": bool(calib is not None and calib.rotate != self.rotate),
            "calibration": calib.to_dict() if calib else None,
            **fmt,
        }


class MockCameraManager(CameraBackend):
    """Deterministic in-memory backend for unit tests."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._seq = 0
        self._clients = 0
        self._stopping = False
        self._base_img = self._make_synthetic_screen()
        self._locked_lp: float = self.manual_lens_position if self.af_mode == "manual" else 2.7
        self._last_sharpness: float = 18500.0
        self._low_texture: bool = False
        self._roi_fallback: str | None = "exact"
        self._af_method: str | None = "smart_local_3pt"

    def _make_synthetic_screen(self) -> np.ndarray:
        img = np.full((720, 1280, 3), 24, dtype=np.uint8)
        cv2.rectangle(img, (180, 90), (1100, 630), (235, 240, 245), -1)
        cv2.putText(img, "OMNIBOT STAGE 2 TEST", (280, 320), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (20, 40, 120), 4)
        cv2.putText(img, "BIOS SVM Mode: Enabled", (300, 420), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (10, 10, 10), 2)
        return img

    def start(self) -> None:
        self._stopping = False

    def shutdown(self) -> None:
        self._stopping = True

    def is_stopping(self) -> bool:
        return self._stopping

    def register_stream_client(self) -> None:
        self._clients += 1

    def unregister_stream_client(self) -> None:
        self._clients = max(0, self._clients - 1)

    def wait_next_preview_jpeg(self, last_seq: int, timeout: float = 1.0) -> tuple[int, bytes | None]:
        if self._stopping:
            return self._seq, None
        self._seq += 1
        img = apply_rotation(self._base_img, self.rotate)
        img = cv2.resize(img, self.preview_size, interpolation=cv2.INTER_AREA)
        return self._seq, encode_jpeg(img, quality=self.preview_quality)

    def capture_raw(self, highres: bool = True, autofocus: bool = True) -> tuple[np.ndarray, dict[str, Any]]:
        self._seq += 1
        img = self._base_img.copy()
        if highres:
            img = cv2.resize(img, self.still_size, interpolation=cv2.INTER_CUBIC)
        img = apply_rotation(img, self.rotate)
        lp = self.manual_lens_position if self.af_mode == "manual" else self._locked_lp
        meta = {
            "lens_position": lp,
            "dist_cm": round(100.0 / lp, 1) if lp > 0.05 else None,
            "focus_fom": 12345,
            "sharpness": self._last_sharpness,
            "af_state": 3 if self._low_texture else 2,
            "exposure_us": 15000,
            "gain": 1.1,
            "sensor_temp_c": 34.0,
        }
        return img, meta

    def trigger_af(self, x: float | None = None, y: float | None = None) -> dict[str, Any]:
        if x is not None and y is not None:
            self.af_window_norm = [round(max(0.0, min(1.0, float(x))), 4), round(max(0.0, min(1.0, float(y))), 4)]
            self._roi_fallback = "exact"
        else:
            self.af_window_norm = None
            self._roi_fallback = "full_frame"
        self._low_texture = False
        self._af_method = "smart_local_3pt"
        st = self.get_status()
        st["ok"] = True
        st["af_cycle_ok"] = True
        st["af_elapsed_ms"] = 180
        st["method"] = self._af_method
        st["samples"] = [[2.25, 9200.0], [2.7, 18500.0], [3.15, 9800.0]]
        return st

    def smart_focus(
        self,
        action: str = "auto",
        x: float | None = None,
        y: float | None = None,
        box_ratio: float | None = None,
        af_range: str | None = None,
        lens_position: float | None = None,
        persist: bool = False,
    ) -> dict[str, Any]:
        if action not in FOCUS_ACTIONS:
            raise ValueError(f"action must be one of {FOCUS_ACTIONS}")
        if af_range is not None and af_range not in AF_RANGES:
            raise ValueError(f"af_range must be one of {AF_RANGES}")
        if box_ratio is not None:
            self._focus_box_ratio = round(max(0.08, min(0.80, float(box_ratio))), 3)

        if action == "status":
            st = self.get_status()
            st["ok"] = True
            st["method"] = "status"
            return st

        if action == "manual":
            if lens_position is None:
                raise ValueError("lens_position is required when action='manual'")
            lp = round(max(0.0, min(10.0, float(lens_position))), 3)
            self.af_mode = "manual"
            if af_range is not None:
                self.af_range = af_range
            self.manual_lens_position = lp
            self._locked_lp = lp
            self._low_texture = False
            self._roi_fallback = None
            self._af_method = "manual"
            if persist:
                self._persist_camera_config()
            st = self.get_status()
            st["ok"] = True
            st["af_cycle_ok"] = True
            st["af_elapsed_ms"] = 0
            st["method"] = "manual"
            st["samples"] = []
            return st

        self.af_mode = action
        if af_range is not None:
            self.af_range = af_range
        if persist:
            self.manual_lens_position = self._locked_lp
            self._persist_camera_config()
        return self.trigger_af(x=x, y=y)

    def get_status(self) -> dict[str, Any]:
        calib = self.get_calibration()
        lp = self.manual_lens_position if self.af_mode == "manual" else self._locked_lp
        return {
            "online": True,
            "streaming_active": self._clients > 0,
            "encoder_mode": "mock",
            "stream_clients": self._clients,
            "rotate": self.rotate,
            "rotate_source": self._rotate_source,
            "rotate_locked_by_env": self.settings.camera_rotate_env_override is not None,
            "grid": self.grid,
            "fps": float(self.preview_fps) if self._clients > 0 else 0.0,
            "target_fps": self.preview_fps,
            "max_fps": max_fps_for_preview_size(self.preview_size),
            "preview_quality": self.preview_quality,
            "frame_seq": self._seq,
            "preview_size": list(self.preview_size),
            "lores_size": list(_lores_size_for_main(self.preview_size)),
            "still_size": list(self.still_size),
            "af_engine": "smart_roi",
            "af_mode": self.af_mode,
            "af_range": self.af_range,
            "manual_lens_position": self.manual_lens_position,
            "af_window_norm": self.af_window_norm,
            "low_texture": self._low_texture,
            "roi_fallback": self._roi_fallback,
            "af_method": self._af_method,
            "af_elapsed_ms": 180,
            "presets": _presets_payload(),
            "watchdog_alert": None,
            "frame_stale_s": 0.0,
            "calibrated": calib is not None,
            "calibration_rotate_mismatch": bool(calib is not None and calib.rotate != self.rotate),
            "calibration": calib.to_dict() if calib else None,
            "lens_position": lp,
            "dist_cm": round(100.0 / lp, 1) if lp > 0.05 else None,
            "focus_fom": 12345,
            "sharpness": self._last_sharpness,
            "af_state": 3 if self._low_texture else 2,
            "exposure_us": 15000,
            "gain": 1.1,
            "sensor_temp_c": 34.0,
        }
