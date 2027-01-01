"""MCP tool definitions and HTTP dispatch layer for OmniBot-Pi (14 tools)."""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional

from .client import (
    OmniBotClient,
    OmniBotConfigError,
    OmniBotConnectionError,
    OmniBotHTTPError,
)

_OCR_ROI_SCHEMA: Dict[str, Any] = {
    "type": "array",
    "minItems": 4,
    "maxItems": 4,
    "items": {"type": "number"},
    "description": "Optional normalized [x, y, w, h] ROI for local Tesseract OCR.",
}

_STEP_ITEM_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["op"],
    "properties": {
        "op": {
            "type": "string",
            "enum": ["keys", "type_text", "mouse_rel", "mouse_abs", "sleep", "wait_stable", "release_all"],
            "description": "Step operation kind.",
        },
        "keys": {"type": "array", "items": {"type": "string"}, "description": "For op='keys': non-modifier keys."},
        "modifiers": {"type": "array", "items": {"type": "string"}, "description": "For op='keys': ctrl/shift/alt/win."},
        "hold_ms": {"type": "integer", "minimum": 10, "maximum": 2000},
        "repeat": {"type": "integer", "minimum": 1, "maximum": 20},
        "interval_ms": {"type": "integer", "minimum": 0, "maximum": 2000},
        "text": {"type": "string", "minLength": 1, "maxLength": 2048, "description": "For op='type_text': ASCII string."},
        "press_enter": {"type": "boolean", "description": "For op='type_text': append Enter."},
        "dx": {"type": "integer", "minimum": -4000, "maximum": 4000, "description": "For op='mouse_rel'."},
        "dy": {"type": "integer", "minimum": -4000, "maximum": 4000, "description": "For op='mouse_rel'."},
        "x": {"type": "number", "minimum": 0.0, "maximum": 1.0, "description": "For op='mouse_abs'."},
        "y": {"type": "number", "minimum": 0.0, "maximum": 1.0, "description": "For op='mouse_abs'."},
        "buttons": {"type": "array", "items": {"type": "string"}, "description": "Held buttons: left/right/middle."},
        "click": {"type": "string", "enum": ["left", "right", "middle", "double_left"]},
        "wheel": {"type": "integer", "minimum": -127, "maximum": 127},
        "ms": {"type": "integer", "minimum": 1, "maximum": 10000, "description": "For op='sleep': delay ms."},
        "timeout_ms": {"type": "integer", "minimum": 200, "maximum": 30000, "description": "For op='wait_stable'."},
        "diff_threshold": {"type": "number", "minimum": 0.0001, "maximum": 0.5},
        "poll_interval_ms": {"type": "integer", "minimum": 50, "maximum": 2000},
        "stable_frames_required": {"type": "integer", "minimum": 1, "maximum": 10},
        "min_wait_ms": {"type": "integer", "minimum": 0, "maximum": 10000},
        "rectify": {"type": "boolean"},
    },
}

TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "omni_discover",
        "description": "Discover an online OmniBot-Pi device on the LAN (mDNS raspi.local / omnibot.local or custom URLs) via GET /v1/health.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "urls": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional candidate base URLs (e.g. ['http://192.0.2.10:8765']).",
                },
                "timeout_s": {
                    "type": "number",
                    "minimum": 0.5,
                    "maximum": 10.0,
                    "default": 2.5,
                },
            },
        },
    },
    {
        "name": "omni_health",
        "description": "Read OmniBot-Pi device health: camera state, CH9329 HID connection & LEDs/E-STOP, UPS battery telemetry, and Pi thermals.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "omni_capture",
        "description": "Capture a frame from Camera Module 3. Defaults to fast low-res (~80ms, highres=false) for navigation. Set highres=true, ocr=true (with optional ocr_roi=[x,y,w,h]) to extract text directly in the same turn.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "rectify": {"type": "boolean", "default": False},
                "highres": {"type": "boolean", "default": False},
                "autofocus": {
                    "type": "boolean",
                    "description": "Whether to run autofocus before capture (defaults to true when highres=true, false otherwise).",
                },
                "max_width": {"type": "integer", "minimum": 160, "maximum": 4608, "default": 1024},
                "quality": {"type": "integer", "minimum": 30, "maximum": 100, "default": 80},
                "ocr": {"type": "boolean", "default": False},
                "ocr_mode": {
                    "type": "string",
                    "enum": ["general", "screen"],
                    "default": "general",
                    "description": "OCR preprocessing mode: 'general' (natural/real-world text, no inversion/rectification) or 'screen' (auto screen-quad detection + dark-theme OCR inversion on internal copy only).",
                },
                "ocr_roi": _OCR_ROI_SCHEMA,
            },
        },
    },
    {
        "name": "omni_zoom",
        "description": "Crop 1 ROI (x,y,w,h) OR up to 6 ROIs (boxes=[{x,y,w,h},...]) from a cached high-res frame in ONE call (mutually exclusive). Set ocr=true to return Tesseract text alongside the cropped ImageContent block(s).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "x": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                "y": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                "w": {"type": "number", "exclusiveMinimum": 0.0, "maximum": 1.0},
                "h": {"type": "number", "exclusiveMinimum": 0.0, "maximum": 1.0},
                "boxes": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 6,
                    "items": {
                        "type": "object",
                        "required": ["x", "y", "w", "h"],
                        "properties": {
                            "x": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                            "y": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                            "w": {"type": "number", "exclusiveMinimum": 0.0, "maximum": 1.0},
                            "h": {"type": "number", "exclusiveMinimum": 0.0, "maximum": 1.0},
                        },
                    },
                    "description": "Batch crop up to 6 regions in one call via /v1/vision/zoom_batch.",
                },
                "frame_id": {"type": "string"},
                "max_width": {
                    "type": "integer",
                    "minimum": 160,
                    "maximum": 4608,
                    "description": "Max output width in pixels (defaults to 1600 for single ROI, 1400 for multi-box boxes).",
                },
                "quality": {"type": "integer", "minimum": 30, "maximum": 100, "default": 92},
                "ocr": {"type": "boolean", "default": False},
                "ocr_mode": {"type": "string", "enum": ["general", "screen"], "default": "general"},
            },
        },
    },
    {
        "name": "omni_wait_stable",
        "description": "Poll camera frames until screen motion settles, then return the stabilized JPEG ImageContent.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "timeout_ms": {"type": "integer", "minimum": 200, "maximum": 30000, "default": 4000},
                "diff_threshold": {"type": "number", "minimum": 0.0001, "maximum": 0.5, "default": 0.01},
                "poll_interval_ms": {"type": "integer", "minimum": 50, "maximum": 2000, "default": 120},
                "stable_frames_required": {"type": "integer", "minimum": 1, "maximum": 10, "default": 2},
                "min_wait_ms": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0},
                "rectify": {"type": "boolean", "default": True},
                "max_width": {"type": "integer", "minimum": 160, "maximum": 4608, "default": 1280},
                "quality": {"type": "integer", "minimum": 30, "maximum": 100, "default": 85},
                "ocr": {"type": "boolean", "default": False},
                "ocr_mode": {"type": "string", "enum": ["general", "screen"], "default": "general"},
                "ocr_roi": _OCR_ROI_SCHEMA,
            },
        },
    },
    {
        "name": "omni_calibrate_screen",
        "description": "Manage screen perspective calibration (Homography): inspect status, auto-detect, set manual 4 corners [TL,TR,BR,BL], or clear.",
        "inputSchema": {
            "type": "object",
            "required": ["action"],
            "properties": {
                "action": {"type": "string", "enum": ["status", "auto", "manual", "clear"]},
                "corners": {
                    "type": "array",
                    "minItems": 4,
                    "maxItems": 4,
                    "items": {
                        "type": "array",
                        "minItems": 2,
                        "maxItems": 2,
                        "items": {"type": "number"},
                    },
                    "description": "Required when action='manual': 4 normalized [x, y] corners.",
                },
                "output_width": {"type": "integer", "minimum": 320, "maximum": 3840, "default": 1920},
                "output_height": {"type": "integer", "minimum": 240, "maximum": 2160, "default": 1080},
            },
        },
    },
    {
        "name": "omni_focus",
        "description": "Fast ROI-targeted SmartFocus control on Camera Module 3 (immune to monitor PDAF hunting). Default action='auto' runs optical-sharpness autofocus on normalized point (x, y) (or full frame if omitted) and locks the VCM lens; action='continuous' enables anti-hunting smart continuous tracking; action='manual' locks a specific dioptre lens_position; action='status' reads focus telemetry.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["auto", "manual", "continuous", "status"],
                    "default": "auto",
                },
                "x": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.0,
                    "description": "Optional normalized target X [0..1] for point autofocus (must be paired with y).",
                },
                "y": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.0,
                    "description": "Optional normalized target Y [0..1] for point autofocus (must be paired with x).",
                },
                "box_ratio": {
                    "type": "number",
                    "minimum": 0.08,
                    "maximum": 0.8,
                    "description": "Optional ROI box fraction of frame dimensions (default 0.16).",
                },
                "af_range": {
                    "type": "string",
                    "enum": ["normal", "macro", "full"],
                    "description": "Focus sweep range: normal (12cm-inf), macro (10-40cm), full (10cm-inf).",
                },
                "lens_position": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 10.0,
                    "description": "Required when action='manual': target dioptres (1/m; 0=infinity, 2.7=~37cm, 10=10cm).",
                },
                "persist": {
                    "type": "boolean",
                    "default": False,
                    "description": "Whether to persist the resulting focus setting to device config.",
                },
            },
        },
    },
    {
        "name": "omni_press_keys",
        "description": "Press HID key(s) with optional modifiers. Accepts common aliases (win/left_gui, equal, minus, spacebar, etc.). Pass wait_after_ms + capture_after=true (+ optional ocr=true) to inspect the result in one round-trip. L2 combos (F10, Ctrl+Alt+Del, Alt+F4) return l2_confirmation_required + confirm_token.",
        "inputSchema": {
            "type": "object",
            "required": ["keys"],
            "properties": {
                "keys": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "modifiers": {"type": "array", "items": {"type": "string"}, "default": []},
                "hold_ms": {"type": "integer", "minimum": 10, "maximum": 2000, "default": 50},
                "repeat": {"type": "integer", "minimum": 1, "maximum": 20, "default": 1},
                "interval_ms": {"type": "integer", "minimum": 10, "maximum": 2000, "default": 80},
                "confirm_token": {"type": "string"},
                "wait_after_ms": {"type": "integer", "minimum": 0, "maximum": 5000, "default": 0},
                "capture_after": {"type": "boolean", "default": False},
                "highres": {"type": "boolean", "default": False},
                "rectify": {"type": "boolean", "default": False},
                "max_width": {"type": "integer", "minimum": 160, "maximum": 4608, "default": 1024},
                "quality": {"type": "integer", "minimum": 30, "maximum": 100, "default": 80},
                "ocr": {"type": "boolean", "default": False},
                "ocr_mode": {"type": "string", "enum": ["general", "screen"], "default": "screen"},
                "ocr_roi": _OCR_ROI_SCHEMA,
            },
        },
    },
    {
        "name": "omni_run_sequence",
        "description": "PREFERRED for multi-step UI flows in ONE round-trip on the Pi. Automatically turns CapsLock OFF before alphabetic typing (ensure_caps_lock_off=true). Set ocr=true to get Tesseract text directly in the same turn (defaults to ocr_mode='screen'). Any L2 key aborts the whole batch pre-flight (409, zero input).",
        "inputSchema": {
            "type": "object",
            "required": ["steps"],
            "properties": {
                "steps": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 32,
                    "items": _STEP_ITEM_SCHEMA,
                },
                "ensure_caps_lock_off": {"type": "boolean", "default": True},
                "capture_after": {"type": "boolean", "default": True},
                "highres": {"type": "boolean", "default": False},
                "rectify": {"type": "boolean", "default": False},
                "max_width": {"type": "integer", "minimum": 160, "maximum": 4608, "default": 1024},
                "quality": {"type": "integer", "minimum": 30, "maximum": 100, "default": 80},
                "ocr": {"type": "boolean", "default": False},
                "ocr_mode": {"type": "string", "enum": ["general", "screen"], "default": "screen"},
                "ocr_roi": _OCR_ROI_SCHEMA,
            },
        },
    },
    {
        "name": "omni_spam_key",
        "description": "Alternate non-destructive boot/nav keys locally on the Pi (default ['f2', 'delete']) at high frequency to catch narrow BIOS/UEFI windows. Hard-capped at 30s; forbids F10/Enter/modifiers; supports visual early-stop.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "maxItems": 4,
                    "default": ["f2", "delete"],
                },
                "duration_ms": {"type": "integer", "minimum": 500, "maximum": 30000, "default": 12000},
                "hold_ms": {"type": "integer", "minimum": 15, "maximum": 200, "default": 40},
                "interval_ms": {"type": "integer", "minimum": 20, "maximum": 500, "default": 80},
                "stop_on_stable": {"type": "boolean", "default": False},
                "min_duration_ms": {"type": "integer", "minimum": 500, "maximum": 15000, "default": 3000},
                "diff_threshold": {"type": "number", "minimum": 0.001, "maximum": 0.2, "default": 0.015},
                "stable_checks": {"type": "integer", "minimum": 2, "maximum": 10, "default": 3},
                "capture_after": {"type": "boolean", "default": True},
                "max_width": {"type": "integer", "minimum": 160, "maximum": 4608, "default": 1280},
                "quality": {"type": "integer", "minimum": 30, "maximum": 100, "default": 85},
            },
        },
    },
    {
        "name": "omni_type_text",
        "description": "Type ASCII text via CH9329 USB HID keyboard using US QWERTY layout (max 2048 chars, default interval_ms=10). Automatically turns CapsLock OFF before alphabetic input (ensure_caps_lock_off=true). Pass wait_after_ms + capture_after=true (+ optional ocr=true) to verify in one call.",
        "inputSchema": {
            "type": "object",
            "required": ["text"],
            "properties": {
                "text": {"type": "string", "minLength": 1, "maxLength": 2048},
                "interval_ms": {"type": "integer", "minimum": 0, "maximum": 500, "default": 10},
                "press_enter": {"type": "boolean", "default": False},
                "ensure_caps_lock_off": {"type": "boolean", "default": True},
                "wait_after_ms": {"type": "integer", "minimum": 0, "maximum": 5000, "default": 0},
                "capture_after": {"type": "boolean", "default": False},
                "highres": {"type": "boolean", "default": False},
                "rectify": {"type": "boolean", "default": False},
                "max_width": {"type": "integer", "minimum": 160, "maximum": 4608, "default": 1024},
                "quality": {"type": "integer", "minimum": 30, "maximum": 100, "default": 80},
                "ocr": {"type": "boolean", "default": False},
                "ocr_mode": {"type": "string", "enum": ["general", "screen"], "default": "screen"},
                "ocr_roi": _OCR_ROI_SCHEMA,
            },
        },
    },
    {
        "name": "omni_mouse_rel",
        "description": "Move relative mouse pointer (auto-chunked for large deltas), optionally click, scroll, wait_after_ms, capture_after, and ocr.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dx": {"type": "integer", "minimum": -4000, "maximum": 4000, "default": 0},
                "dy": {"type": "integer", "minimum": -4000, "maximum": 4000, "default": 0},
                "buttons": {"type": "array", "items": {"type": "string"}, "default": []},
                "click": {"type": "string", "enum": ["left", "right", "middle", "double_left"]},
                "wheel": {"type": "integer", "minimum": -127, "maximum": 127, "default": 0},
                "wait_after_ms": {"type": "integer", "minimum": 0, "maximum": 5000, "default": 0},
                "capture_after": {"type": "boolean", "default": False},
                "highres": {"type": "boolean", "default": False},
                "rectify": {"type": "boolean", "default": False},
                "max_width": {"type": "integer", "minimum": 160, "maximum": 4608, "default": 1024},
                "quality": {"type": "integer", "minimum": 30, "maximum": 100, "default": 80},
                "ocr": {"type": "boolean", "default": False},
                "ocr_mode": {"type": "string", "enum": ["general", "screen"], "default": "screen"},
                "ocr_roi": _OCR_ROI_SCHEMA,
            },
        },
    },
    {
        "name": "omni_mouse_abs",
        "description": "Move mouse pointer to normalized absolute [0..1] screen coordinates, optionally click, scroll, wait_after_ms, capture_after, and ocr.",
        "inputSchema": {
            "type": "object",
            "required": ["x", "y"],
            "properties": {
                "x": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                "y": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                "buttons": {"type": "array", "items": {"type": "string"}, "default": []},
                "click": {"type": "string", "enum": ["left", "right", "middle", "double_left"]},
                "wheel": {"type": "integer", "minimum": -127, "maximum": 127, "default": 0},
                "wait_after_ms": {"type": "integer", "minimum": 0, "maximum": 5000, "default": 0},
                "capture_after": {"type": "boolean", "default": False},
                "highres": {"type": "boolean", "default": False},
                "rectify": {"type": "boolean", "default": False},
                "max_width": {"type": "integer", "minimum": 160, "maximum": 4608, "default": 1024},
                "quality": {"type": "integer", "minimum": 30, "maximum": 100, "default": 80},
                "ocr": {"type": "boolean", "default": False},
                "ocr_mode": {"type": "string", "enum": ["general", "screen"], "default": "screen"},
                "ocr_roi": _OCR_ROI_SCHEMA,
            },
        },
    },
    {
        "name": "omni_release_all",
        "description": "Immediately release all held keyboard keys and mouse buttons (safe even during E-STOP).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "omni_estop",
        "description": "Emergency stop: action='trigger' aborts active typing/mashing, releases all keys, and locks HID writes (HTTP 423); action='clear' unlocks.",
        "inputSchema": {
            "type": "object",
            "required": ["action"],
            "properties": {
                "action": {"type": "string", "enum": ["trigger", "clear"]},
                "reason": {"type": "string", "default": "mcp_estop"},
            },
        },
    },
]


# ----------------------------------------------------------------------
# Strict argument coercion / validation helpers (reject bool("false"),
# str(None), list("enter"), NaN/Inf, and out-of-range values early)
# ----------------------------------------------------------------------
def _strict_bool(args: Dict[str, Any], key: str, default: bool) -> bool:
    if key not in args or args[key] is None:
        return default
    val = args[key]
    if not isinstance(val, bool):
        raise ValueError(f"'{key}' must be a boolean, got {type(val).__name__}")
    return val


def _strict_int(
    args: Dict[str, Any],
    key: str,
    default: Optional[int] = None,
    lo: Optional[int] = None,
    hi: Optional[int] = None,
) -> int:
    if key not in args or args[key] is None:
        if default is None:
            raise ValueError(f"Missing required integer parameter '{key}'")
        val = default
    else:
        raw = args[key]
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValueError(f"'{key}' must be an integer, got {type(raw).__name__}")
        val = raw
    if lo is not None and val < lo:
        raise ValueError(f"'{key}' must be >= {lo}, got {val}")
    if hi is not None and val > hi:
        raise ValueError(f"'{key}' must be <= {hi}, got {val}")
    return val


def _strict_float(
    args: Dict[str, Any],
    key: str,
    default: Optional[float] = None,
    lo: Optional[float] = None,
    hi: Optional[float] = None,
    exclusive_lo: bool = False,
) -> float:
    if key not in args or args[key] is None:
        if default is None:
            raise ValueError(f"Missing required numeric parameter '{key}'")
        val = float(default)
    else:
        raw = args[key]
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ValueError(f"'{key}' must be a finite number, got {type(raw).__name__}")
        val = float(raw)
    if not math.isfinite(val):
        raise ValueError(f"'{key}' must be a finite number")
    if lo is not None:
        if exclusive_lo and val <= lo:
            raise ValueError(f"'{key}' must be > {lo}, got {val}")
        if not exclusive_lo and val < lo:
            raise ValueError(f"'{key}' must be >= {lo}, got {val}")
    if hi is not None and val > hi:
        raise ValueError(f"'{key}' must be <= {hi}, got {val}")
    return val


def _strict_str(
    args: Dict[str, Any],
    key: str,
    default: Optional[str] = None,
    min_len: int = 1,
    max_len: Optional[int] = None,
) -> str:
    if key not in args or args[key] is None:
        if default is None:
            raise ValueError(f"Missing required string parameter '{key}'")
        val = default
    else:
        raw = args[key]
        if not isinstance(raw, str):
            raise ValueError(f"'{key}' must be a string, got {type(raw).__name__}")
        val = raw
    if len(val) < min_len:
        raise ValueError(f"'{key}' must have length >= {min_len}")
    if max_len is not None and len(val) > max_len:
        raise ValueError(f"'{key}' must have length <= {max_len}")
    return val


def _strict_str_list(
    args: Dict[str, Any],
    key: str,
    default: Optional[List[str]] = None,
    required: bool = False,
    min_items: int = 0,
    max_items: Optional[int] = None,
) -> List[str]:
    if key not in args or args[key] is None:
        if required:
            raise ValueError(f"Missing required list parameter '{key}'")
        out = list(default or [])
    else:
        raw = args[key]
        if isinstance(raw, str) or not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
            raise ValueError(f"'{key}' must be an array of strings")
        out = list(raw)
    if len(out) < min_items:
        raise ValueError(f"'{key}' must contain at least {min_items} item(s)")
    if max_items is not None and len(out) > max_items:
        raise ValueError(f"'{key}' must contain at most {max_items} item(s)")
    return out


def _strict_ocr_mode(args: Dict[str, Any], default: str) -> str:
    val = _strict_str(args, "ocr_mode", default=default, min_len=1).strip().lower()
    if val not in ("general", "screen"):
        raise ValueError(f"'ocr_mode' must be 'general' or 'screen', got {val!r}")
    return val


def _strict_ocr_roi(args: Dict[str, Any]) -> Optional[List[float]]:
    raw = args.get("ocr_roi")
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) != 4:
        raise ValueError("'ocr_roi' must be a 4-element numeric array [x, y, w, h]")
    vals: List[float] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError("'ocr_roi' elements must be finite numbers")
        fv = float(item)
        if not math.isfinite(fv):
            raise ValueError("'ocr_roi' elements must be finite numbers")
        vals.append(fv)
    x, y, w, h = vals
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and 0.0 < w <= 1.0 and 0.0 < h <= 1.0):
        raise ValueError("'ocr_roi' must satisfy 0<=x,y<=1 and 0<w,h<=1")
    return vals


def _text_result(payload: Any, is_error: bool = False) -> Dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _image_and_text_result(data: Dict[str, Any]) -> Dict[str, Any]:
    meta = dict(data)
    b64 = meta.pop("image_b64", None)
    content: List[Dict[str, Any]] = []
    if b64:
        content.append({"type": "image", "data": b64, "mimeType": "image/jpeg"})
    content.append({"type": "text", "text": json.dumps(meta, ensure_ascii=False, indent=2)})
    return {"content": content, "isError": False}


def _handle_http_error(name: str, exc: OmniBotHTTPError) -> Dict[str, Any]:
    body = exc.body if isinstance(exc.body, dict) else {"detail": exc.body}
    detail = body.get("detail", body)

    # L2 high-risk confirmation interception (structured, non-fatal protocol response)
    if name in ("omni_press_keys", "omni_run_sequence") and exc.status_code == 409:
        detail_dict = detail if isinstance(detail, dict) else {"reason": str(detail)}
        out: Dict[str, Any] = {
            "ok": False,
            "blocked": detail_dict.get("error", "l2_confirmation_required"),
            **detail_dict,
            "instruction": (
                "STOP: This is an L2 high-risk action. Show the current screenshot and "
                "action_summary to the human user, obtain explicit confirmation, then call "
                "omni_press_keys individually (with confirm_token if returned)."
            ),
        }
        return _text_result(out, is_error=False)

    if exc.status_code == 423:
        detail_dict = detail if isinstance(detail, dict) else {"reason": str(detail)}
        return _text_result(
            {
                "ok": False,
                "error": "estop_active",
                **detail_dict,
                "recovery": "Verify the target screen is safe, then call omni_estop(action='clear') to resume HID control.",
            },
            is_error=True,
        )

    return _text_result(
        {"ok": False, "status_code": exc.status_code, "detail": detail},
        is_error=True,
    )


def dispatch_tool(
    client: OmniBotClient,
    name: str,
    arguments: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if arguments is not None and not isinstance(arguments, dict):
        return _text_result({"ok": False, "error": "Tool arguments must be a JSON object"}, is_error=True)
    args: Dict[str, Any] = arguments or {}

    try:
        if name == "omni_discover":
            urls = _strict_str_list(args, "urls") if "urls" in args and args["urls"] is not None else None
            timeout_s = _strict_float(args, "timeout_s", default=2.5, lo=0.5, hi=10.0)
            res = client.discover(urls=urls, timeout=timeout_s)
            return _text_result(res, is_error=False)

        if name == "omni_health":
            return _text_result(client.request_json("GET", "/v1/health", timeout=10.0))

        if name == "omni_capture":
            highres = _strict_bool(args, "highres", False)
            payload: Dict[str, Any] = {
                "source": "csi0",
                "rectify": _strict_bool(args, "rectify", False),
                "highres": highres,
                "autofocus": _strict_bool(args, "autofocus", highres),
                "max_width": _strict_int(args, "max_width", default=1024, lo=160, hi=4608),
                "quality": _strict_int(args, "quality", default=80, lo=30, hi=100),
                "ocr": _strict_bool(args, "ocr", False),
                "ocr_mode": _strict_ocr_mode(args, "general"),
            }
            roi = _strict_ocr_roi(args)
            if roi is not None:
                payload["ocr_roi"] = roi
            return _image_and_text_result(
                client.request_json("POST", "/v1/vision/capture", payload=payload, timeout=30.0)
            )

        if name == "omni_zoom":
            has_boxes = "boxes" in args and args["boxes"] is not None
            single_keys = ("x", "y", "w", "h")
            has_any_single = any(k in args and args[k] is not None for k in single_keys)
            if has_boxes and has_any_single:
                raise ValueError("Provide either 'boxes' OR single-box 'x,y,w,h', not both")
            if not has_boxes and not all(k in args and args[k] is not None for k in single_keys):
                raise ValueError("Provide either 'boxes' (1..6 boxes) or all four of 'x', 'y', 'w', 'h'")

            frame_id = _strict_str(args, "frame_id", min_len=1) if args.get("frame_id") is not None else None
            ocr_flag = _strict_bool(args, "ocr", False)
            ocr_mode = _strict_ocr_mode(args, "general")
            quality = _strict_int(args, "quality", default=92, lo=30, hi=100)

            if has_boxes:
                raw_boxes = args["boxes"]
                if not isinstance(raw_boxes, list) or not (1 <= len(raw_boxes) <= 6):
                    raise ValueError("'boxes' must be an array of 1 to 6 box objects")
                clean_boxes: List[Dict[str, float]] = []
                for idx, b in enumerate(raw_boxes):
                    if not isinstance(b, dict):
                        raise ValueError(f"boxes[{idx}] must be an object with x, y, w, h")
                    clean_boxes.append(
                        {
                            "x": _strict_float(b, "x", lo=0.0, hi=1.0),
                            "y": _strict_float(b, "y", lo=0.0, hi=1.0),
                            "w": _strict_float(b, "w", lo=0.0, hi=1.0, exclusive_lo=True),
                            "h": _strict_float(b, "h", lo=0.0, hi=1.0, exclusive_lo=True),
                        }
                    )
                zb_payload: Dict[str, Any] = {
                    "boxes": clean_boxes,
                    "max_width": _strict_int(args, "max_width", default=1400, lo=160, hi=4608),
                    "quality": quality,
                    "ocr": ocr_flag,
                    "ocr_mode": ocr_mode,
                }
                if frame_id is not None:
                    zb_payload["frame_id"] = frame_id
                data = client.request_json("POST", "/v1/vision/zoom_batch", payload=zb_payload, timeout=25.0)
                content: List[Dict[str, Any]] = []
                meta_crops: List[Dict[str, Any]] = []
                for crop in data.get("crops", []):
                    c_meta = dict(crop)
                    b64 = c_meta.pop("image_b64", None)
                    if b64:
                        content.append({"type": "image", "data": b64, "mimeType": "image/jpeg"})
                    meta_crops.append(c_meta)
                content.append(
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "frame_id": data.get("frame_id"),
                                "rectified": data.get("rectified"),
                                "crops": meta_crops,
                            },
                            ensure_ascii=False,
                            indent=2,
                        ),
                    }
                )
                return {"content": content, "isError": False}

            payload = {
                "x": _strict_float(args, "x", lo=0.0, hi=1.0),
                "y": _strict_float(args, "y", lo=0.0, hi=1.0),
                "w": _strict_float(args, "w", lo=0.0, hi=1.0, exclusive_lo=True),
                "h": _strict_float(args, "h", lo=0.0, hi=1.0, exclusive_lo=True),
                "max_width": _strict_int(args, "max_width", default=1600, lo=160, hi=4608),
                "quality": quality,
                "ocr": ocr_flag,
                "ocr_mode": ocr_mode,
            }
            if frame_id is not None:
                payload["frame_id"] = frame_id
            return _image_and_text_result(
                client.request_json("POST", "/v1/vision/zoom", payload=payload, timeout=20.0)
            )

        if name == "omni_wait_stable":
            timeout_ms = _strict_int(args, "timeout_ms", default=4000, lo=200, hi=30000)
            payload = {
                "timeout_ms": timeout_ms,
                "diff_threshold": _strict_float(args, "diff_threshold", default=0.01, lo=0.0001, hi=0.5),
                "poll_interval_ms": _strict_int(args, "poll_interval_ms", default=120, lo=50, hi=2000),
                "stable_frames_required": _strict_int(args, "stable_frames_required", default=2, lo=1, hi=10),
                "min_wait_ms": _strict_int(args, "min_wait_ms", default=0, lo=0, hi=10000),
                "rectify": _strict_bool(args, "rectify", True),
                "max_width": _strict_int(args, "max_width", default=1280, lo=160, hi=4608),
                "quality": _strict_int(args, "quality", default=85, lo=30, hi=100),
                "ocr": _strict_bool(args, "ocr", False),
                "ocr_mode": _strict_ocr_mode(args, "general"),
            }
            roi = _strict_ocr_roi(args)
            if roi is not None:
                payload["ocr_roi"] = roi
            return _image_and_text_result(
                client.request_json(
                    "POST",
                    "/v1/vision/wait_stable",
                    payload=payload,
                    timeout=max(15.0, timeout_ms / 1000.0 + 10.0),
                )
            )

        if name == "omni_calibrate_screen":
            action = _strict_str(args, "action", min_len=1).strip().lower()
            if action == "status":
                return _text_result(client.request_json("GET", "/v1/vision/calibration", timeout=10.0))
            if action == "clear":
                return _text_result(client.request_json("DELETE", "/v1/vision/calibration", timeout=10.0))
            if action == "auto":
                payload = {
                    "mode": "auto",
                    "output_width": _strict_int(args, "output_width", default=1920, lo=320, hi=3840),
                    "output_height": _strict_int(args, "output_height", default=1080, lo=240, hi=2160),
                }
                return _text_result(client.request_json("POST", "/v1/vision/calibrate", payload=payload, timeout=15.0))
            if action == "manual":
                corners = args.get("corners")
                if not isinstance(corners, list) or len(corners) != 4:
                    raise ValueError("manual calibration requires 'corners' as 4 [x, y] pairs")
                payload = {
                    "mode": "manual",
                    "corners": corners,
                    "output_width": _strict_int(args, "output_width", default=1920, lo=320, hi=3840),
                    "output_height": _strict_int(args, "output_height", default=1080, lo=240, hi=2160),
                }
                return _text_result(client.request_json("POST", "/v1/vision/calibrate", payload=payload, timeout=15.0))
            return _text_result(f"Unsupported calibrate action: {action!r}", is_error=True)

        if name == "omni_focus":
            action = _strict_str(args, "action", default="auto", min_len=1).strip().lower()
            if action not in ("auto", "manual", "continuous", "status"):
                raise ValueError("action must be one of 'auto', 'manual', 'continuous', 'status'")
            has_x = args.get("x") is not None
            has_y = args.get("y") is not None
            if has_x != has_y:
                raise ValueError("Provide both 'x' and 'y' for point autofocus, or omit both for full-frame autofocus")
            payload: Dict[str, Any] = {
                "action": action,
                "persist": _strict_bool(args, "persist", False),
            }
            if has_x and has_y:
                payload["x"] = _strict_float(args, "x", lo=0.0, hi=1.0)
                payload["y"] = _strict_float(args, "y", lo=0.0, hi=1.0)
            if args.get("box_ratio") is not None:
                payload["box_ratio"] = _strict_float(args, "box_ratio", lo=0.08, hi=0.8)
            if args.get("af_range") is not None:
                af_range = _strict_str(args, "af_range", min_len=1).strip().lower()
                if af_range not in ("normal", "macro", "full"):
                    raise ValueError("af_range must be one of 'normal', 'macro', 'full'")
                payload["af_range"] = af_range
            if action == "manual":
                if args.get("lens_position") is None:
                    raise ValueError("lens_position is required when action='manual'")
                payload["lens_position"] = _strict_float(args, "lens_position", lo=0.0, hi=10.0)
            elif args.get("lens_position") is not None:
                payload["lens_position"] = _strict_float(args, "lens_position", lo=0.0, hi=10.0)
            return _text_result(
                client.request_json("POST", "/v1/vision/focus", payload=payload, timeout=15.0)
            )

        if name == "omni_press_keys":
            keys = _strict_str_list(args, "keys", required=True, min_items=1)
            modifiers = _strict_str_list(args, "modifiers", default=[])
            hold_ms = _strict_int(args, "hold_ms", default=50, lo=10, hi=2000)
            repeat = _strict_int(args, "repeat", default=1, lo=1, hi=20)
            interval_ms = _strict_int(args, "interval_ms", default=80, lo=10, hi=2000)
            wait_after_ms = _strict_int(args, "wait_after_ms", default=0, lo=0, hi=5000)
            payload = {
                "keys": keys,
                "modifiers": modifiers,
                "hold_ms": hold_ms,
                "repeat": repeat,
                "interval_ms": interval_ms,
                "wait_after_ms": wait_after_ms,
                "capture_after": _strict_bool(args, "capture_after", False),
                "highres": _strict_bool(args, "highres", False),
                "rectify": _strict_bool(args, "rectify", False),
                "max_width": _strict_int(args, "max_width", default=1024, lo=160, hi=4608),
                "quality": _strict_int(args, "quality", default=80, lo=30, hi=100),
                "ocr": _strict_bool(args, "ocr", False),
                "ocr_mode": _strict_ocr_mode(args, "screen"),
            }
            roi = _strict_ocr_roi(args)
            if roi is not None:
                payload["ocr_roi"] = roi
            if args.get("confirm_token") is not None:
                payload["confirm_token"] = _strict_str(args, "confirm_token", min_len=1)
            timeout_s = max(
                30.0,
                repeat * ((hold_ms + interval_ms) / 1000.0 + 0.1) + wait_after_ms / 1000.0 + 15.0,
            )
            data = client.request_json("POST", "/v1/hid/keys", payload=payload, timeout=timeout_s)
            return _image_and_text_result(data) if data.get("image_b64") else _text_result(data)

        if name == "omni_run_sequence":
            raw_steps = args.get("steps")
            if not isinstance(raw_steps, list) or not (1 <= len(raw_steps) <= 32):
                raise ValueError("'steps' must be a list of 1 to 32 step objects")
            est_s = 20.0
            for idx, st in enumerate(raw_steps):
                if not isinstance(st, dict):
                    raise ValueError(f"steps[{idx}] must be an object")
                op = _strict_str(st, "op", min_len=1).strip().lower()
                if op == "type_text":
                    st_text = _strict_str(st, "text", min_len=1, max_len=2048)
                    st_int = _strict_int(st, "interval_ms", default=10, lo=0, hi=500)
                    est_s += len(st_text) * max(0.12, (st_int / 1000.0) + 0.08)
                elif op == "sleep":
                    est_s += _strict_int(st, "ms", lo=1, hi=10000) / 1000.0
                elif op == "wait_stable":
                    est_s += _strict_int(st, "timeout_ms", default=4000, lo=200, hi=30000) / 1000.0
                elif op == "keys":
                    rep = _strict_int(st, "repeat", default=1, lo=1, hi=20)
                    h_ms = _strict_int(st, "hold_ms", default=50, lo=10, hi=2000)
                    i_ms = _strict_int(st, "interval_ms", default=80, lo=10, hi=2000)
                    est_s += rep * ((h_ms + i_ms) / 1000.0 + 0.25)
                else:
                    est_s += 0.4
            payload = {
                "steps": raw_steps,
                "ensure_caps_lock_off": _strict_bool(args, "ensure_caps_lock_off", True),
                "capture_after": _strict_bool(args, "capture_after", True),
                "highres": _strict_bool(args, "highres", False),
                "rectify": _strict_bool(args, "rectify", False),
                "max_width": _strict_int(args, "max_width", default=1024, lo=160, hi=4608),
                "quality": _strict_int(args, "quality", default=80, lo=30, hi=100),
                "ocr": _strict_bool(args, "ocr", False),
                "ocr_mode": _strict_ocr_mode(args, "screen"),
            }
            roi = _strict_ocr_roi(args)
            if roi is not None:
                payload["ocr_roi"] = roi
            data = client.request_json(
                "POST", "/v1/hid/batch", payload=payload, timeout=max(30.0, est_s)
            )
            return _image_and_text_result(data) if data.get("image_b64") else _text_result(data)

        if name == "omni_spam_key":
            duration_ms = _strict_int(args, "duration_ms", default=12000, lo=500, hi=30000)
            payload = {
                "keys": _strict_str_list(args, "keys", default=["f2", "delete"], min_items=1, max_items=4),
                "duration_ms": duration_ms,
                "hold_ms": _strict_int(args, "hold_ms", default=40, lo=15, hi=200),
                "interval_ms": _strict_int(args, "interval_ms", default=80, lo=20, hi=500),
                "stop_on_stable": _strict_bool(args, "stop_on_stable", False),
                "min_duration_ms": _strict_int(args, "min_duration_ms", default=3000, lo=500, hi=15000),
                "diff_threshold": _strict_float(args, "diff_threshold", default=0.015, lo=0.001, hi=0.2),
                "stable_checks": _strict_int(args, "stable_checks", default=3, lo=2, hi=10),
                "capture_after": _strict_bool(args, "capture_after", True),
                "max_width": _strict_int(args, "max_width", default=1280, lo=160, hi=4608),
                "quality": _strict_int(args, "quality", default=85, lo=30, hi=100),
            }
            data = client.request_json(
                "POST",
                "/v1/hid/spam_key",
                payload=payload,
                timeout=max(35.0, duration_ms / 1000.0 + 15.0),
            )
            return _image_and_text_result(data) if data.get("image_b64") else _text_result(data)

        if name == "omni_type_text":
            text = _strict_str(args, "text", min_len=1, max_len=2048)
            interval_ms = _strict_int(args, "interval_ms", default=10, lo=0, hi=500)
            wait_after_ms = _strict_int(args, "wait_after_ms", default=0, lo=0, hi=5000)
            payload = {
                "text": text,
                "interval_ms": interval_ms,
                "press_enter": _strict_bool(args, "press_enter", False),
                "ensure_caps_lock_off": _strict_bool(args, "ensure_caps_lock_off", True),
                "wait_after_ms": wait_after_ms,
                "capture_after": _strict_bool(args, "capture_after", False),
                "highres": _strict_bool(args, "highres", False),
                "rectify": _strict_bool(args, "rectify", False),
                "max_width": _strict_int(args, "max_width", default=1024, lo=160, hi=4608),
                "quality": _strict_int(args, "quality", default=80, lo=30, hi=100),
                "ocr": _strict_bool(args, "ocr", False),
                "ocr_mode": _strict_ocr_mode(args, "screen"),
            }
            roi = _strict_ocr_roi(args)
            if roi is not None:
                payload["ocr_roi"] = roi
            timeout_s = max(
                25.0,
                len(text) * max(0.11, (interval_ms / 1000.0) + 0.08) + wait_after_ms / 1000.0 + 15.0,
            )
            data = client.request_json("POST", "/v1/hid/type_text", payload=payload, timeout=timeout_s)
            return _image_and_text_result(data) if data.get("image_b64") else _text_result(data)

        if name == "omni_mouse_rel":
            wait_after_ms = _strict_int(args, "wait_after_ms", default=0, lo=0, hi=5000)
            payload = {
                "dx": _strict_int(args, "dx", default=0, lo=-4000, hi=4000),
                "dy": _strict_int(args, "dy", default=0, lo=-4000, hi=4000),
                "buttons": _strict_str_list(args, "buttons", default=[]),
                "wheel": _strict_int(args, "wheel", default=0, lo=-127, hi=127),
                "wait_after_ms": wait_after_ms,
                "capture_after": _strict_bool(args, "capture_after", False),
                "highres": _strict_bool(args, "highres", False),
                "rectify": _strict_bool(args, "rectify", False),
                "max_width": _strict_int(args, "max_width", default=1024, lo=160, hi=4608),
                "quality": _strict_int(args, "quality", default=80, lo=30, hi=100),
                "ocr": _strict_bool(args, "ocr", False),
                "ocr_mode": _strict_ocr_mode(args, "screen"),
            }
            roi = _strict_ocr_roi(args)
            if roi is not None:
                payload["ocr_roi"] = roi
            if args.get("click") is not None:
                payload["click"] = _strict_str(args, "click", min_len=1)
            data = client.request_json(
                "POST", "/v1/hid/mouse_rel", payload=payload, timeout=max(20.0, wait_after_ms / 1000.0 + 15.0)
            )
            return _image_and_text_result(data) if data.get("image_b64") else _text_result(data)

        if name == "omni_mouse_abs":
            wait_after_ms = _strict_int(args, "wait_after_ms", default=0, lo=0, hi=5000)
            payload = {
                "x": _strict_float(args, "x", lo=0.0, hi=1.0),
                "y": _strict_float(args, "y", lo=0.0, hi=1.0),
                "buttons": _strict_str_list(args, "buttons", default=[]),
                "wheel": _strict_int(args, "wheel", default=0, lo=-127, hi=127),
                "wait_after_ms": wait_after_ms,
                "capture_after": _strict_bool(args, "capture_after", False),
                "highres": _strict_bool(args, "highres", False),
                "rectify": _strict_bool(args, "rectify", False),
                "max_width": _strict_int(args, "max_width", default=1024, lo=160, hi=4608),
                "quality": _strict_int(args, "quality", default=80, lo=30, hi=100),
                "ocr": _strict_bool(args, "ocr", False),
                "ocr_mode": _strict_ocr_mode(args, "screen"),
            }
            roi = _strict_ocr_roi(args)
            if roi is not None:
                payload["ocr_roi"] = roi
            if args.get("click") is not None:
                payload["click"] = _strict_str(args, "click", min_len=1)
            data = client.request_json(
                "POST", "/v1/hid/mouse_abs", payload=payload, timeout=max(20.0, wait_after_ms / 1000.0 + 15.0)
            )
            return _image_and_text_result(data) if data.get("image_b64") else _text_result(data)

        if name == "omni_release_all":
            return _text_result(client.request_json("POST", "/v1/hid/release_all", payload={}, timeout=10.0))

        if name == "omni_estop":
            action = _strict_str(args, "action", min_len=1).strip().lower()
            if action == "trigger":
                reason = _strict_str(args, "reason", default="mcp_estop", min_len=1, max_len=200)
                return _text_result(
                    client.request_json("POST", "/v1/system/estop", payload={"reason": reason}, timeout=10.0)
                )
            if action == "clear":
                return _text_result(
                    client.request_json("POST", "/v1/system/estop/clear", payload={}, timeout=10.0)
                )
            return _text_result(f"Unsupported estop action: {action!r}", is_error=True)

        return _text_result(f"Unknown tool: {name!r}", is_error=True)

    except OmniBotHTTPError as exc:
        return _handle_http_error(name, exc)
    except (OmniBotConfigError, OmniBotConnectionError, KeyError, ValueError, TypeError) as exc:
        return _text_result({"ok": False, "error": str(exc)}, is_error=True)
