"""FastAPI application for omnibot-daemon (Stage 3A: Vision + Telemetry + CH9329 HID)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Literal

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from . import __version__
from .camera import CameraBackend, PiCameraManager
from .config import VALID_ROTATIONS, Settings
from .debug_ui import DEBUG_HTML, LOGIN_HTML
from .hid import (
    CH9329Controller,
    EstopActiveError,
    HIDBackend,
    HIDTransportError,
    L2ConfirmationError,
)
from .power import PowerMonitor
from .vision import (
    compute_frame_diff,
    crop_roi_normalized,
    detect_screen_corners,
    encode_jpeg,
    make_calibration,
    run_ocr_bgr,
    validate_ocr_roi,
)

COOKIE_NAME = "omnibot_auth"
KEEPALIVE_TIMEOUT_S = 300
API_VERSION = "1.1"
DAEMON_CAPABILITIES: tuple[str, ...] = (
    "vision_capture",
    "vision_zoom_batch",
    "vision_wait_stable",
    "vision_ocr_modes",
    "vision_smart_focus",
    "hid_ch9329",
    "hid_batch",
    "hid_spam_key",
    "hid_l2_confirm",
    "estop_async",
    "request_id",
)

_TOKEN_QUERY_RE = re.compile(r"([?&]token=)[^&\s\"']+")
_REQ_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RedactTokenLogFilter(logging.Filter):
    """Redacts ?token=<AuthKey> query params from Uvicorn access logs."""

    @staticmethod
    def _scrub(val: Any) -> Any:
        if isinstance(val, str) and "token=" in val:
            return _TOKEN_QUERY_RE.sub(r"\1REDACTED", val)
        return val

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str) and "token=" in record.msg:
            record.msg = self._scrub(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._scrub(a) for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: self._scrub(v) for k, v in record.args.items()}
        return True


def install_access_log_redaction() -> RedactTokenLogFilter:
    """Attach token redaction filter once to uvicorn.access logger."""
    logger = logging.getLogger("uvicorn.access")
    for flt in logger.filters:
        if isinstance(flt, RedactTokenLogFilter):
            return flt
    flt = RedactTokenLogFilter()
    logger.addFilter(flt)
    return flt


def _cookie_token(auth_key: str) -> str:
    return hmac.new(auth_key.encode("utf-8"), b"omnibot-debug-cookie-v1", hashlib.sha256).hexdigest()


def _set_auth_cookie(resp: Response, auth_key: str) -> None:
    resp.set_cookie(
        key=COOKIE_NAME,
        value=_cookie_token(auth_key),
        httponly=True,
        samesite="strict",
        max_age=7 * 24 * 3600,
    )


def _extract_bearer(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def _is_authenticated(request: Request, settings: Settings) -> bool:
    expected = settings.auth_key
    bearer = _extract_bearer(request)
    if bearer and hmac.compare_digest(bearer, expected):
        return True
    q_token = request.query_params.get("token", "").strip()
    if q_token and hmac.compare_digest(q_token, expected):
        return True
    cookie_val = request.cookies.get(COOKIE_NAME, "").strip()
    if cookie_val and hmac.compare_digest(cookie_val, _cookie_token(expected)):
        return True
    return False


class _OcrRoiMixin(BaseModel):
    ocr_roi: list[float] | None = None

    @field_validator("ocr_roi")
    @classmethod
    def _check_ocr_roi(cls, v: list[float] | None) -> list[float] | None:
        return validate_ocr_roi(v)


class CaptureReq(_OcrRoiMixin):
    source: str = "csi0"
    rectify: bool = True
    highres: bool = True
    autofocus: bool = True
    max_width: int = Field(default=1280, ge=160, le=4608)
    quality: int = Field(default=85, ge=30, le=100)
    ocr: bool = False
    ocr_mode: Literal["general", "screen"] = "general"


class ZoomBox(BaseModel):
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    w: float = Field(gt=0.0, le=1.0)
    h: float = Field(gt=0.0, le=1.0)


class ZoomReq(BaseModel):
    frame_id: str | None = None
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    w: float = Field(gt=0.0, le=1.0)
    h: float = Field(gt=0.0, le=1.0)
    max_width: int = Field(default=1600, ge=160, le=4608)
    quality: int = Field(default=92, ge=30, le=100)
    ocr: bool = False
    ocr_mode: Literal["general", "screen"] = "general"


class ZoomBatchReq(BaseModel):
    frame_id: str | None = None
    boxes: list[ZoomBox] = Field(min_length=1, max_length=6)
    max_width: int = Field(default=1400, ge=160, le=4608)
    quality: int = Field(default=92, ge=30, le=100)
    ocr: bool = False
    ocr_mode: Literal["general", "screen"] = "general"


class WaitStableReq(_OcrRoiMixin):
    timeout_ms: int = Field(default=4000, ge=200, le=30000)
    diff_threshold: float = Field(default=0.01, ge=0.0001, le=0.5)
    poll_interval_ms: int = Field(default=120, ge=50, le=2000)
    stable_frames_required: int = Field(default=2, ge=1, le=10)
    min_wait_ms: int = Field(default=0, ge=0, le=10000)
    rectify: bool = True
    max_width: int = Field(default=1280, ge=160, le=4608)
    quality: int = Field(default=85, ge=30, le=100)
    ocr: bool = False
    ocr_mode: Literal["general", "screen"] = "general"


class CalibrateReq(BaseModel):
    mode: Literal["auto", "manual"] = "auto"
    corners: list[list[float]] | None = None
    output_width: int = Field(default=1920, ge=320, le=3840)
    output_height: int = Field(default=1080, ge=240, le=2160)


class FocusReq(BaseModel):
    action: Literal["auto", "manual", "continuous", "status"] = "auto"
    x: float | None = Field(default=None, ge=0.0, le=1.0)
    y: float | None = Field(default=None, ge=0.0, le=1.0)
    box_ratio: float | None = Field(default=None, ge=0.08, le=0.8)
    af_range: Literal["normal", "macro", "full"] | None = None
    lens_position: float | None = Field(default=None, ge=0.0, le=10.0)
    persist: bool = False


class DebugLoginReq(BaseModel):
    token: str


class DebugAfReq(BaseModel):
    x: float | None = Field(default=None, ge=0.0, le=1.0)
    y: float | None = Field(default=None, ge=0.0, le=1.0)


class DebugConfigReq(BaseModel):
    rotate: int | None = None
    grid: bool | None = None
    preview_fps: int | None = Field(default=None, ge=1, le=120)
    preview_quality: int | None = Field(default=None, ge=40, le=95)
    preview_size: list[int] | None = None
    still_size: list[int] | None = None
    af_mode: str | None = None
    af_range: str | None = None
    lens_position: float | None = Field(default=None, ge=0.0, le=10.0)


class HidKeysReq(_OcrRoiMixin):
    keys: list[str] = Field(default_factory=list)
    modifiers: list[str] = Field(default_factory=list)
    hold_ms: int = Field(default=50, ge=10, le=2000)
    repeat: int = Field(default=1, ge=1, le=20)
    interval_ms: int = Field(default=80, ge=10, le=2000)
    confirm_token: str | None = None
    wait_after_ms: int = Field(default=0, ge=0, le=5000)
    capture_after: bool = False
    highres: bool = False
    rectify: bool = False
    max_width: int = Field(default=1024, ge=160, le=4608)
    quality: int = Field(default=80, ge=30, le=100)
    ocr: bool = False
    ocr_mode: Literal["general", "screen"] = "screen"


class HidSpamKeyReq(BaseModel):
    keys: list[str] = Field(default_factory=lambda: ["f2", "delete"], min_length=1, max_length=4)
    duration_ms: int = Field(default=12000, ge=500, le=30000)
    hold_ms: int = Field(default=40, ge=15, le=200)
    interval_ms: int = Field(default=80, ge=20, le=500)
    stop_on_stable: bool = False
    min_duration_ms: int = Field(default=3000, ge=500, le=15000)
    diff_threshold: float = Field(default=0.015, ge=0.001, le=0.2)
    stable_checks: int = Field(default=3, ge=2, le=10)
    capture_after: bool = False
    max_width: int = Field(default=1280, ge=160, le=4608)
    quality: int = Field(default=85, ge=30, le=100)


class HidTypeTextReq(_OcrRoiMixin):
    text: str = Field(min_length=1, max_length=2048)
    interval_ms: int = Field(default=10, ge=0, le=500)
    press_enter: bool = False
    ensure_caps_lock_off: bool = True
    wait_after_ms: int = Field(default=0, ge=0, le=5000)
    capture_after: bool = False
    highres: bool = False
    rectify: bool = False
    max_width: int = Field(default=1024, ge=160, le=4608)
    quality: int = Field(default=80, ge=30, le=100)
    ocr: bool = False
    ocr_mode: Literal["general", "screen"] = "screen"


class HidMouseRelReq(_OcrRoiMixin):
    dx: int = Field(default=0, ge=-4000, le=4000)
    dy: int = Field(default=0, ge=-4000, le=4000)
    buttons: list[str] = Field(default_factory=list)
    click: Literal["left", "right", "middle", "double_left"] | None = None
    wheel: int = Field(default=0, ge=-127, le=127)
    wait_after_ms: int = Field(default=0, ge=0, le=5000)
    capture_after: bool = False
    highres: bool = False
    rectify: bool = False
    max_width: int = Field(default=1024, ge=160, le=4608)
    quality: int = Field(default=80, ge=30, le=100)
    ocr: bool = False
    ocr_mode: Literal["general", "screen"] = "screen"


class HidMouseAbsReq(_OcrRoiMixin):
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    buttons: list[str] = Field(default_factory=list)
    click: Literal["left", "right", "middle", "double_left"] | None = None
    wheel: int = Field(default=0, ge=-127, le=127)
    wait_after_ms: int = Field(default=0, ge=0, le=5000)
    capture_after: bool = False
    highres: bool = False
    rectify: bool = False
    max_width: int = Field(default=1024, ge=160, le=4608)
    quality: int = Field(default=80, ge=30, le=100)
    ocr: bool = False
    ocr_mode: Literal["general", "screen"] = "screen"


class HidBatchReq(_OcrRoiMixin):
    steps: list[dict[str, Any]] = Field(min_length=1, max_length=32)
    ensure_caps_lock_off: bool = True
    capture_after: bool = True
    highres: bool = False
    rectify: bool = False
    max_width: int = Field(default=1024, ge=160, le=4608)
    quality: int = Field(default=80, ge=30, le=100)
    ocr: bool = False
    ocr_mode: Literal["general", "screen"] = "screen"


class EstopReq(BaseModel):
    reason: str = Field(default="manual_estop", max_length=200)


class SpeakReq(BaseModel):
    text: str = ""
    priority: str = "normal"


class ActuatorExecReq(BaseModel):
    action: str = ""
    angle: float | None = None
    pose: str | None = None
    confirm_token: str | None = None


def create_app(
    settings: Settings | None = None,
    camera: CameraBackend | None = None,
    power: PowerMonitor | None = None,
    hid: HIDBackend | None = None,
) -> FastAPI:
    cfg = (settings or Settings.from_env()).ensure_initialized()
    cam = camera or PiCameraManager(cfg)
    pwr = power or PowerMonitor(
        i2c_bus=cfg.i2c_bus,
        ina219_addr=cfg.ina219_addr,
        mcu_addr=cfg.mcu_addr,
        shunt_ohms=cfg.shunt_ohms,
        serial_port=cfg.serial_port,
        serial_baud=cfg.serial_baud,
    )
    hid_ctrl = hid or CH9329Controller(cfg)

    install_access_log_redaction()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        cam.start()
        try:
            yield
        finally:
            hid_ctrl.shutdown()
            cam.shutdown()

    app = FastAPI(title="omnibot-daemon", version=__version__, lifespan=lifespan)
    app.state.settings = cfg
    app.state.camera = cam
    app.state.power = pwr
    app.state.hid = hid_ctrl

    @app.middleware("http")
    async def _security_and_request_id_middleware(request: Request, call_next: Any) -> Response:
        incoming_id = request.headers.get("x-request-id", "").strip()
        req_id = incoming_id if _REQ_ID_RE.match(incoming_id) else uuid.uuid4().hex[:12]
        request.state.request_id = req_id
        resp: Response = await call_next(request)
        resp.headers.setdefault("X-Request-Id", req_id)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        return resp

    def require_api_auth(request: Request) -> None:
        if not _is_authenticated(request, cfg):
            raise HTTPException(status_code=401, detail="Invalid or missing AuthKey")

    def require_debug_auth(request: Request) -> None:
        if cfg.debug_no_auth:
            return
        if not _is_authenticated(request, cfg):
            raise HTTPException(status_code=401, detail="Invalid or missing AuthKey")

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse(url="/debug")

    # ------------------------------------------------------------------
    # Core API (/v1/*)
    # ------------------------------------------------------------------
    @app.get("/v1/health", dependencies=[Depends(require_api_auth)])
    def v1_health() -> dict[str, Any]:
        hw = pwr.snapshot_all(include_hid=False)
        return {
            "service": "omnibot-daemon",
            "stage": 3,
            "version": __version__,
            "api_version": API_VERSION,
            "keepalive_timeout_s": KEEPALIVE_TIMEOUT_S,
            "capabilities": list(DAEMON_CAPABILITIES),
            "camera": cam.get_status(),
            "hid": hid_ctrl.get_status(),
            **hw,
        }

    @app.post("/v1/vision/capture", dependencies=[Depends(require_api_auth)])
    def v1_vision_capture(req: CaptureReq) -> dict[str, Any]:
        if req.source != "csi0":
            raise HTTPException(status_code=400, detail=f"Unsupported source: {req.source}")
        t0 = time.monotonic()
        entry = cam.capture(rectify=req.rectify, highres=req.highres, autofocus=req.autofocus)
        bgr = entry.bgr_highres
        jpeg = encode_jpeg(bgr, quality=req.quality, max_width=req.max_width)
        h, w = bgr.shape[:2]
        out: dict[str, Any] = {
            "frame_id": entry.frame_id,
            "source": req.source,
            "rectified": entry.rectified,
            "rotate": entry.rotate,
            "orig_width": w,
            "orig_height": h,
            "elapsed_ms": int((time.monotonic() - t0) * 1000),
            "meta": entry.meta,
            "image_b64": base64.b64encode(jpeg).decode("ascii"),
        }
        if req.ocr:
            out["ocr"] = run_ocr_bgr(
                bgr,
                roi=req.ocr_roi,
                mode=req.ocr_mode,
                auto_rectify=not entry.rectified,
            )
        return out

    @app.post("/v1/vision/focus", dependencies=[Depends(require_api_auth)])
    def v1_vision_focus(req: FocusReq | None = None) -> dict[str, Any]:
        r = req or FocusReq()
        try:
            return cam.smart_focus(
                action=r.action,
                x=r.x,
                y=r.y,
                box_ratio=r.box_ratio,
                af_range=r.af_range,
                lens_position=r.lens_position,
                persist=r.persist,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/v1/vision/zoom", dependencies=[Depends(require_api_auth)])
    def v1_vision_zoom(req: ZoomReq) -> dict[str, Any]:
        entry = cam.get_cached_frame(req.frame_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="frame_id not found or expired")
        crop, box = crop_roi_normalized(
            entry.bgr_highres, req.x, req.y, req.w, req.h, max_width=req.max_width
        )
        jpeg = encode_jpeg(crop, quality=req.quality)
        out: dict[str, Any] = {
            "frame_id": entry.frame_id,
            "rectified": entry.rectified,
            "crop_box": box,
            "crop_width": int(crop.shape[1]),
            "crop_height": int(crop.shape[0]),
            "image_b64": base64.b64encode(jpeg).decode("ascii"),
        }
        if req.ocr:
            # Zoomed ROI crops must never run whole-screen quad re-rectification
            out["ocr"] = run_ocr_bgr(crop, mode=req.ocr_mode, auto_rectify=False)
        return out

    @app.post("/v1/vision/zoom_batch", dependencies=[Depends(require_api_auth)])
    def v1_vision_zoom_batch(req: ZoomBatchReq) -> dict[str, Any]:
        entry = cam.get_cached_frame(req.frame_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="frame_id not found or expired")
        bgr = entry.bgr_highres
        crops: list[dict[str, Any]] = []
        for idx, b in enumerate(req.boxes):
            crop, box = crop_roi_normalized(
                bgr, b.x, b.y, b.w, b.h, max_width=req.max_width
            )
            jpeg = encode_jpeg(crop, quality=req.quality)
            item: dict[str, Any] = {
                "index": idx,
                "crop_box": box,
                "crop_width": int(crop.shape[1]),
                "crop_height": int(crop.shape[0]),
                "image_b64": base64.b64encode(jpeg).decode("ascii"),
            }
            if req.ocr:
                item["ocr"] = run_ocr_bgr(crop, mode=req.ocr_mode, auto_rectify=False)
            crops.append(item)
        return {"frame_id": entry.frame_id, "rectified": entry.rectified, "crops": crops}

    @app.post("/v1/vision/wait_stable", dependencies=[Depends(require_api_auth)])
    def v1_vision_wait_stable(req: WaitStableReq) -> dict[str, Any]:
        res = cam.wait_stable(
            timeout_ms=req.timeout_ms,
            diff_threshold=req.diff_threshold,
            poll_interval_ms=req.poll_interval_ms,
            stable_frames_required=req.stable_frames_required,
            rectify=req.rectify,
            min_wait_ms=req.min_wait_ms,
        )
        entry = res["frame"]
        bgr = entry.bgr_highres
        jpeg = encode_jpeg(bgr, quality=req.quality, max_width=req.max_width)
        h, w = bgr.shape[:2]
        out: dict[str, Any] = {
            "frame_id": entry.frame_id,
            "stable": res["stable"],
            "saw_change": res.get("saw_change", False),
            "last_diff": res["last_diff"],
            "elapsed_ms": res["elapsed_ms"],
            "rectified": entry.rectified,
            "orig_width": w,
            "orig_height": h,
            "image_b64": base64.b64encode(jpeg).decode("ascii"),
        }
        if req.ocr:
            out["ocr"] = run_ocr_bgr(
                bgr,
                roi=req.ocr_roi,
                mode=req.ocr_mode,
                auto_rectify=not entry.rectified,
            )
        return out

    @app.get("/v1/vision/calibration", dependencies=[Depends(require_api_auth)])
    def v1_vision_get_calibration() -> dict[str, Any]:
        calib = cam.get_calibration()
        return {"calibrated": calib is not None, "calibration": calib.to_dict() if calib else None}

    @app.delete("/v1/vision/calibration", dependencies=[Depends(require_api_auth)])
    def v1_vision_delete_calibration() -> dict[str, Any]:
        deleted = cam.clear_calibration()
        return {"ok": True, "deleted": deleted, "calibrated": False}

    @app.post("/v1/vision/calibrate", dependencies=[Depends(require_api_auth)])
    def v1_vision_calibrate(req: CalibrateReq) -> dict[str, Any]:
        if req.mode == "manual":
            if not req.corners or len(req.corners) != 4:
                raise HTTPException(status_code=400, detail="manual mode requires exactly 4 corners")
            try:
                calib = make_calibration(
                    req.corners,
                    rotate=cam.rotate,
                    source="manual",
                    output_width=req.output_width,
                    output_height=req.output_height,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            cam.set_calibration(calib)
            return {"ok": True, "calibration": calib.to_dict()}

        # capture_raw() already returns a BGR frame rotated to match cam.rotate
        rot_bgr, _ = cam.capture_raw(highres=False, autofocus=False)
        corners = detect_screen_corners(rot_bgr)
        if corners is None:
            raise HTTPException(
                status_code=422,
                detail="Auto screen detection failed; adjust framing or calibrate manually in /debug",
            )
        calib = make_calibration(
            corners,
            rotate=cam.rotate,
            source="auto",
            output_width=req.output_width,
            output_height=req.output_height,
        )
        cam.set_calibration(calib)
        return {"ok": True, "calibration": calib.to_dict()}

    # ------------------------------------------------------------------
    # Stage 3A CH9329 HID Control & Safety Routes (/v1/hid/*, /v1/system/*)
    # ------------------------------------------------------------------
    def _attach_frame(
        res: dict[str, Any],
        entry: Any,
        max_width: int,
        quality: int,
        ocr: bool = False,
        ocr_roi: list[float] | None = None,
        ocr_mode: str = "screen",
    ) -> dict[str, Any]:
        bgr = entry.bgr_highres
        jpeg = encode_jpeg(bgr, quality=quality, max_width=max_width)
        h, w = bgr.shape[:2]
        res.update(
            {
                "frame_id": entry.frame_id,
                "rectified": entry.rectified,
                "orig_width": w,
                "orig_height": h,
                "image_b64": base64.b64encode(jpeg).decode("ascii"),
            }
        )
        if ocr:
            res["ocr"] = run_ocr_bgr(
                bgr,
                roi=ocr_roi,
                mode=ocr_mode,
                auto_rectify=not entry.rectified,
            )
        return res

    def _maybe_wait_and_capture(
        res: dict[str, Any],
        wait_after_ms: int,
        capture_after: bool,
        highres: bool,
        rectify: bool,
        max_width: int,
        quality: int,
        ocr: bool = False,
        ocr_roi: list[float] | None = None,
        ocr_mode: str = "screen",
    ) -> dict[str, Any]:
        if res.get("interrupted_by_estop") or hid_ctrl.is_estopped():
            res["interrupted_by_estop"] = True
            return res
        if wait_after_ms > 0:
            if hid_ctrl.wait_estop(wait_after_ms / 1000.0):
                res["interrupted_by_estop"] = True
                return res
        if capture_after and not hid_ctrl.is_estopped():
            entry = cam.capture(rectify=rectify, highres=highres, autofocus=False)
            _attach_frame(
                res,
                entry,
                max_width=max_width,
                quality=quality,
                ocr=ocr,
                ocr_roi=ocr_roi,
                ocr_mode=ocr_mode,
            )
        return res

    def _raise_hid_http_error(exc: Exception) -> None:
        if isinstance(exc, EstopActiveError):
            raise HTTPException(
                status_code=423,
                detail={"error": "estop_active", "reason": exc.reason, "estop_at": exc.estop_at},
            )
        if isinstance(exc, L2ConfirmationError):
            raise HTTPException(status_code=409, detail=exc.to_detail())
        if isinstance(exc, HIDTransportError):
            raise HTTPException(
                status_code=503,
                detail={"error": "hid_transport_error", "detail": str(exc)},
            )
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=400, detail=str(exc))
        raise exc

    @app.post("/v1/hid/keys", dependencies=[Depends(require_api_auth)])
    def v1_hid_keys(req: HidKeysReq) -> dict[str, Any]:
        try:
            res = hid_ctrl.press_keys(
                keys=req.keys,
                modifiers=req.modifiers,
                hold_ms=req.hold_ms,
                repeat=req.repeat,
                interval_ms=req.interval_ms,
                confirm_token=req.confirm_token,
            )
            return _maybe_wait_and_capture(
                res,
                req.wait_after_ms,
                req.capture_after,
                req.highres,
                req.rectify,
                req.max_width,
                req.quality,
                ocr=req.ocr,
                ocr_roi=req.ocr_roi,
                ocr_mode=req.ocr_mode,
            )
        except (EstopActiveError, L2ConfirmationError, HIDTransportError, ValueError) as exc:
            _raise_hid_http_error(exc)
            raise  # unreachable

    @app.post("/v1/hid/type_text", dependencies=[Depends(require_api_auth)])
    def v1_hid_type_text(req: HidTypeTextReq) -> dict[str, Any]:
        try:
            res = hid_ctrl.type_text(
                text=req.text,
                interval_ms=req.interval_ms,
                press_enter=req.press_enter,
                ensure_caps_lock_off=req.ensure_caps_lock_off,
            )
            return _maybe_wait_and_capture(
                res,
                req.wait_after_ms,
                req.capture_after,
                req.highres,
                req.rectify,
                req.max_width,
                req.quality,
                ocr=req.ocr,
                ocr_roi=req.ocr_roi,
                ocr_mode=req.ocr_mode,
            )
        except (EstopActiveError, HIDTransportError, ValueError) as exc:
            _raise_hid_http_error(exc)
            raise

    @app.post("/v1/hid/spam_key", dependencies=[Depends(require_api_auth)])
    def v1_hid_spam_key(req: HidSpamKeyReq) -> dict[str, Any]:
        should_stop = None
        if req.stop_on_stable:
            t_start = time.monotonic()
            state: dict[str, Any] = {"prev": None, "saw_transition": False, "stable_hits": 0}
            transition_thresh = max(req.diff_threshold * 3.0, 0.04)

            def _visual_check() -> bool:
                curr, _ = cam.capture_raw(highres=False, autofocus=False)
                prev = state["prev"]
                state["prev"] = curr
                mean_luma = float(curr.mean())
                if prev is None:
                    if mean_luma < 18.0:
                        state["saw_transition"] = True
                    return False
                diff = compute_frame_diff(prev, curr)
                if diff > transition_thresh or mean_luma < 18.0:
                    state["saw_transition"] = True
                    state["stable_hits"] = 0
                    return False
                elapsed_ms = (time.monotonic() - t_start) * 1000.0
                if state["saw_transition"] and elapsed_ms >= req.min_duration_ms:
                    if diff <= req.diff_threshold:
                        state["stable_hits"] += 1
                        return state["stable_hits"] >= req.stable_checks
                    state["stable_hits"] = 0
                return False

            should_stop = _visual_check

        try:
            res = hid_ctrl.spam_keys(
                keys=req.keys,
                duration_ms=req.duration_ms,
                hold_ms=req.hold_ms,
                interval_ms=req.interval_ms,
                should_stop=should_stop,
            )
        except (EstopActiveError, HIDTransportError, ValueError) as exc:
            _raise_hid_http_error(exc)
            raise

        if req.capture_after and not res.get("interrupted_by_estop") and not hid_ctrl.is_estopped():
            entry = cam.capture(rectify=False, highres=False, autofocus=False)
            bgr = entry.bgr_highres
            jpeg = encode_jpeg(bgr, quality=req.quality, max_width=req.max_width)
            h, w = bgr.shape[:2]
            res.update(
                {
                    "frame_id": entry.frame_id,
                    "orig_width": w,
                    "orig_height": h,
                    "image_b64": base64.b64encode(jpeg).decode("ascii"),
                }
            )
        return res

    @app.post("/v1/hid/mouse_rel", dependencies=[Depends(require_api_auth)])
    def v1_hid_mouse_rel(req: HidMouseRelReq) -> dict[str, Any]:
        try:
            res = hid_ctrl.mouse_rel(
                dx=req.dx,
                dy=req.dy,
                buttons=req.buttons,
                click=req.click,
                wheel=req.wheel,
            )
            return _maybe_wait_and_capture(
                res,
                req.wait_after_ms,
                req.capture_after,
                req.highres,
                req.rectify,
                req.max_width,
                req.quality,
                ocr=req.ocr,
                ocr_roi=req.ocr_roi,
                ocr_mode=req.ocr_mode,
            )
        except (EstopActiveError, HIDTransportError, ValueError) as exc:
            _raise_hid_http_error(exc)
            raise

    @app.post("/v1/hid/mouse_abs", dependencies=[Depends(require_api_auth)])
    def v1_hid_mouse_abs(req: HidMouseAbsReq) -> dict[str, Any]:
        try:
            res = hid_ctrl.mouse_abs(
                x=req.x,
                y=req.y,
                buttons=req.buttons,
                click=req.click,
                wheel=req.wheel,
            )
            return _maybe_wait_and_capture(
                res,
                req.wait_after_ms,
                req.capture_after,
                req.highres,
                req.rectify,
                req.max_width,
                req.quality,
                ocr=req.ocr,
                ocr_roi=req.ocr_roi,
                ocr_mode=req.ocr_mode,
            )
        except (EstopActiveError, HIDTransportError, ValueError) as exc:
            _raise_hid_http_error(exc)
            raise

    @app.post("/v1/hid/batch", dependencies=[Depends(require_api_auth)])
    def v1_hid_batch(req: HidBatchReq) -> dict[str, Any]:
        try:
            res = hid_ctrl.run_batch(
                steps=req.steps,
                wait_stable_cb=cam.wait_stable,
                ensure_caps_lock_off=req.ensure_caps_lock_off,
            )
        except (EstopActiveError, L2ConfirmationError, HIDTransportError, ValueError) as exc:
            _raise_hid_http_error(exc)
            raise

        last_frame = res.pop("last_frame", None)
        if req.capture_after and not res.get("interrupted_by_estop") and not hid_ctrl.is_estopped():
            if last_frame is not None and not req.highres:
                entry = last_frame
            else:
                entry = cam.capture(rectify=req.rectify, highres=req.highres, autofocus=False)
            _attach_frame(
                res,
                entry,
                max_width=req.max_width,
                quality=req.quality,
                ocr=req.ocr,
                ocr_roi=req.ocr_roi,
                ocr_mode=req.ocr_mode,
            )
        return res

    @app.post("/v1/hid/release_all", dependencies=[Depends(require_api_auth)])
    async def v1_hid_release_all() -> dict[str, Any]:
        try:
            return await asyncio.to_thread(hid_ctrl.release_all, True)
        except HIDTransportError as exc:
            _raise_hid_http_error(exc)
            raise

    @app.post("/v1/system/estop", dependencies=[Depends(require_api_auth)])
    async def v1_system_estop(req: EstopReq | None = None) -> dict[str, Any]:
        reason = req.reason if req else "manual_estop"
        # Flip E-STOP event immediately on the async loop even if all worker threads are busy
        estop_at = hid_ctrl.mark_estop(reason)
        return await asyncio.to_thread(hid_ctrl.complete_estop_release, reason, estop_at)

    @app.post("/v1/system/estop/clear", dependencies=[Depends(require_api_auth)])
    async def v1_system_estop_clear() -> dict[str, Any]:
        return await asyncio.to_thread(hid_ctrl.clear_estop)

    # Phase 2 reserved placeholders (501 Not Implemented)
    @app.post("/v1/audio/speak", dependencies=[Depends(require_api_auth)])
    def v1_audio_speak(_req: SpeakReq | None = None) -> dict[str, Any]:
        raise HTTPException(status_code=501, detail="Phase 2 audio module not enabled")

    @app.post("/v1/actuators/{actuator_id}/exec", dependencies=[Depends(require_api_auth)])
    def v1_actuator_exec(actuator_id: str, _req: ActuatorExecReq | None = None) -> dict[str, Any]:
        raise HTTPException(
            status_code=501,
            detail=f"Phase 2 actuator module not enabled ({actuator_id})",
        )

    # ------------------------------------------------------------------
    # Built-in Web Debug Console (/debug*)
    # ------------------------------------------------------------------
    @app.get("/debug", response_class=HTMLResponse)
    def debug_page(request: Request) -> Response:
        if _is_authenticated(request, cfg):
            # If opened with ?token=..., exchange for HttpOnly SameSite=Strict cookie and strip URL query
            if request.query_params.get("token"):
                redir = RedirectResponse(url="/debug", status_code=303)
                _set_auth_cookie(redir, cfg.auth_key)
                return redir
            resp = HTMLResponse(DEBUG_HTML)
            _set_auth_cookie(resp, cfg.auth_key)
            return resp
        if cfg.debug_no_auth:
            # Never mint an API-valid omnibot_auth cookie when OMNIBOT_DEBUG_NO_AUTH=1
            return HTMLResponse(DEBUG_HTML)
        return HTMLResponse(LOGIN_HTML)

    @app.post("/debug/login")
    def debug_login(req: DebugLoginReq) -> Response:
        if not hmac.compare_digest(req.token.strip(), cfg.auth_key):
            raise HTTPException(status_code=401, detail="Invalid AuthKey")
        resp = JSONResponse({"ok": True})
        _set_auth_cookie(resp, cfg.auth_key)
        return resp

    @app.post("/debug/logout")
    def debug_logout() -> Response:
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE_NAME)
        return resp

    @app.get("/debug/status", dependencies=[Depends(require_debug_auth)])
    def debug_status() -> dict[str, Any]:
        return {
            "camera": cam.get_status(),
            "ups": pwr.read_ups_status(),
            "thermals": pwr.read_pi_thermals(),
            "hid": hid_ctrl.get_status(),
        }

    @app.post("/debug/config", dependencies=[Depends(require_debug_auth)])
    def debug_config(req: DebugConfigReq) -> dict[str, Any]:
        if req.rotate is not None and req.rotate not in VALID_ROTATIONS:
            raise HTTPException(status_code=400, detail=f"rotate must be one of {VALID_ROTATIONS}")
        ps = (req.preview_size[0], req.preview_size[1]) if (req.preview_size and len(req.preview_size) == 2) else None
        ss = (req.still_size[0], req.still_size[1]) if (req.still_size and len(req.still_size) == 2) else None
        if req.preview_size is not None and ps is None:
            raise HTTPException(status_code=400, detail="preview_size must be [width, height]")
        if req.still_size is not None and ss is None:
            raise HTTPException(status_code=400, detail="still_size must be [width, height]")
        try:
            return cam.set_config(
                rotate=req.rotate,
                grid=req.grid,
                preview_fps=req.preview_fps,
                preview_quality=req.preview_quality,
                preview_size=ps,
                still_size=ss,
                af_mode=req.af_mode,
                af_range=req.af_range,
                lens_position=req.lens_position,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/debug/af", dependencies=[Depends(require_debug_auth)])
    def debug_af(req: DebugAfReq | None = None) -> dict[str, Any]:
        x = req.x if req else None
        y = req.y if req else None
        return cam.trigger_af(x=x, y=y)

    @app.get("/debug/snapshot.jpg", dependencies=[Depends(require_debug_auth)])
    def debug_snapshot(grid: bool = False, quality: int = 92) -> Response:
        data = cam.get_snapshot_jpeg(with_grid=grid, quality=quality)
        return Response(content=data, media_type="image/jpeg")

    @app.get("/debug/stream.mjpg", dependencies=[Depends(require_debug_auth)])
    async def debug_stream(request: Request) -> StreamingResponse:
        async def gen():
            cam.register_stream_client()
            seq = -1
            try:
                while not cam.is_stopping():
                    if await request.is_disconnected():
                        break
                    seq, jpg = await asyncio.to_thread(cam.wait_next_preview_jpeg, seq, 0.5)
                    if cam.is_stopping() or not jpg:
                        continue
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        b"Content-Length: " + str(len(jpg)).encode("ascii") + b"\r\n\r\n"
                        + jpg
                        + b"\r\n"
                    )
            finally:
                cam.unregister_stream_client()

        return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")

    return app


def main() -> None:
    install_access_log_redaction()
    settings = Settings.from_env()
    app = create_app(settings=settings)
    print(
        f"Starting omnibot-daemon v{__version__} on http://{settings.host}:{settings.port} "
        f"(auth_key_file={settings.auth_key_path})",
        flush=True,
    )
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level="info",
        timeout_keep_alive=KEEPALIVE_TIMEOUT_S,
    )


if __name__ == "__main__":
    main()
