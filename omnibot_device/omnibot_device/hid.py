"""CH9329 USB HID controller with L2 one-time confirmation tokens, E-STOP lock, watchdog, and audit log."""

from __future__ import annotations

import abc
import hashlib
import inspect
import json
import math
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from .config import Settings

# CH9329 command codes
CMD_GET_INFO = 0x01
CMD_SEND_KB_GENERAL = 0x02
CMD_SEND_MS_ABS = 0x04
CMD_SEND_MS_REL = 0x05

HEADER = bytes([0x57, 0xAB])
ADDR_DEFAULT = 0x00

L2_TOKEN_TTL_S = 60.0
L2_TOKEN_MAX_PENDING = 64
STUCK_KEY_WATCHDOG_S = 5.0

MODIFIER_ALIASES: dict[str, tuple[str, int]] = {
    "ctrl": ("lctrl", 0x01),
    "control": ("lctrl", 0x01),
    "lctrl": ("lctrl", 0x01),
    "left_ctrl": ("lctrl", 0x01),
    "leftctrl": ("lctrl", 0x01),
    "ctrl_l": ("lctrl", 0x01),
    "control_l": ("lctrl", 0x01),
    "shift": ("lshift", 0x02),
    "lshift": ("lshift", 0x02),
    "left_shift": ("lshift", 0x02),
    "leftshift": ("lshift", 0x02),
    "shift_l": ("lshift", 0x02),
    "alt": ("lalt", 0x04),
    "option": ("lalt", 0x04),
    "lalt": ("lalt", 0x04),
    "left_alt": ("lalt", 0x04),
    "leftalt": ("lalt", 0x04),
    "alt_l": ("lalt", 0x04),
    "win": ("lwin", 0x08),
    "lwin": ("lwin", 0x08),
    "left_win": ("lwin", 0x08),
    "leftwin": ("lwin", 0x08),
    "win_l": ("lwin", 0x08),
    "windows": ("lwin", 0x08),
    "super": ("lwin", 0x08),
    "lsuper": ("lwin", 0x08),
    "left_super": ("lwin", 0x08),
    "meta": ("lwin", 0x08),
    "lmeta": ("lwin", 0x08),
    "left_meta": ("lwin", 0x08),
    "gui": ("lwin", 0x08),
    "left_gui": ("lwin", 0x08),
    "leftgui": ("lwin", 0x08),
    "gui_l": ("lwin", 0x08),
    "cmd": ("lwin", 0x08),
    "lcmd": ("lwin", 0x08),
    "command": ("lwin", 0x08),
    "rctrl": ("rctrl", 0x10),
    "right_ctrl": ("rctrl", 0x10),
    "rightctrl": ("rctrl", 0x10),
    "ctrl_r": ("rctrl", 0x10),
    "control_r": ("rctrl", 0x10),
    "rshift": ("rshift", 0x20),
    "right_shift": ("rshift", 0x20),
    "rightshift": ("rshift", 0x20),
    "shift_r": ("rshift", 0x20),
    "ralt": ("ralt", 0x40),
    "right_alt": ("ralt", 0x40),
    "rightalt": ("ralt", 0x40),
    "alt_r": ("ralt", 0x40),
    "altgr": ("ralt", 0x40),
    "rwin": ("rwin", 0x80),
    "right_win": ("rwin", 0x80),
    "rightwin": ("rwin", 0x80),
    "win_r": ("rwin", 0x80),
    "right_gui": ("rwin", 0x80),
    "rightgui": ("rwin", 0x80),
    "gui_r": ("rwin", 0x80),
    "right_super": ("rwin", 0x80),
    "right_meta": ("rwin", 0x80),
    "rcmd": ("rwin", 0x80),
}

KEY_ALIASES: dict[str, str] = {
    "return": "enter",
    "ret": "enter",
    "cr": "enter",
    "escape": "esc",
    "bksp": "backspace",
    "del": "delete",
    "ins": "insert",
    "pgup": "pageup",
    "page_up": "pageup",
    "pgdn": "pagedown",
    "page_down": "pagedown",
    "printscreen": "prtsc",
    "print_screen": "prtsc",
    "scroll_lock": "scrolllock",
    "caps": "capslock",
    "caps_lock": "capslock",
    "spacebar": "space",
    "equal": "=",
    "equals": "=",
    "plus": "=",
    "minus": "-",
    "dash": "-",
    "hyphen": "-",
    "slash": "/",
    "forwardslash": "/",
    "backslash": "\\",
    "comma": ",",
    "period": ".",
    "dot": ".",
    "semicolon": ";",
    "quote": "'",
    "apostrophe": "'",
    "grave": "`",
    "backtick": "`",
    "lbracket": "[",
    "rbracket": "]",
    "arrowup": "up",
    "arrow_up": "up",
    "arrowdown": "down",
    "arrow_down": "down",
    "arrowleft": "left",
    "arrow_left": "left",
    "arrowright": "right",
    "arrow_right": "right",
}

# USB HID Usage Page 0x07 (Keyboard/Keypad)
KEY_CODES: dict[str, int] = {
    **{chr(ord("a") + i): 0x04 + i for i in range(26)},
    "1": 0x1E,
    "2": 0x1F,
    "3": 0x20,
    "4": 0x21,
    "5": 0x22,
    "6": 0x23,
    "7": 0x24,
    "8": 0x25,
    "9": 0x26,
    "0": 0x27,
    "enter": 0x28,
    "esc": 0x29,
    "backspace": 0x2A,
    "tab": 0x2B,
    "space": 0x2C,
    "-": 0x2D,
    "=": 0x2E,
    "[": 0x2F,
    "]": 0x30,
    "\\": 0x31,
    ";": 0x33,
    "'": 0x34,
    "`": 0x35,
    ",": 0x36,
    ".": 0x37,
    "/": 0x38,
    "capslock": 0x39,
    "f1": 0x3A,
    "f2": 0x3B,
    "f3": 0x3C,
    "f4": 0x3D,
    "f5": 0x3E,
    "f6": 0x3F,
    "f7": 0x40,
    "f8": 0x41,
    "f9": 0x42,
    "f10": 0x43,
    "f11": 0x44,
    "f12": 0x45,
    "prtsc": 0x46,
    "scrolllock": 0x47,
    "pause": 0x48,
    "insert": 0x49,
    "home": 0x4A,
    "pageup": 0x4B,
    "delete": 0x4C,
    "end": 0x4D,
    "pagedown": 0x4E,
    "right": 0x4F,
    "left": 0x50,
    "down": 0x51,
    "up": 0x52,
}

# Printable US QWERTY ASCII -> (modifier_mask, hid_keycode)
_SHIFT = 0x02
ASCII_TO_HID: dict[str, tuple[int, int]] = {
    **{chr(ord("a") + i): (0x00, 0x04 + i) for i in range(26)},
    **{chr(ord("A") + i): (_SHIFT, 0x04 + i) for i in range(26)},
    "1": (0x00, 0x1E),
    "2": (0x00, 0x1F),
    "3": (0x00, 0x20),
    "4": (0x00, 0x21),
    "5": (0x00, 0x22),
    "6": (0x00, 0x23),
    "7": (0x00, 0x24),
    "8": (0x00, 0x25),
    "9": (0x00, 0x26),
    "0": (0x00, 0x27),
    "!": (_SHIFT, 0x1E),
    "@": (_SHIFT, 0x1F),
    "#": (_SHIFT, 0x20),
    "$": (_SHIFT, 0x21),
    "%": (_SHIFT, 0x22),
    "^": (_SHIFT, 0x23),
    "&": (_SHIFT, 0x24),
    "*": (_SHIFT, 0x25),
    "(": (_SHIFT, 0x26),
    ")": (_SHIFT, 0x27),
    "\n": (0x00, 0x28),
    "\t": (0x00, 0x2B),
    " ": (0x00, 0x2C),
    "-": (0x00, 0x2D),
    "_": (_SHIFT, 0x2D),
    "=": (0x00, 0x2E),
    "+": (_SHIFT, 0x2E),
    "[": (0x00, 0x2F),
    "{": (_SHIFT, 0x2F),
    "]": (0x00, 0x30),
    "}": (_SHIFT, 0x30),
    "\\": (0x00, 0x31),
    "|": (_SHIFT, 0x31),
    ";": (0x00, 0x33),
    ":": (_SHIFT, 0x33),
    "'": (0x00, 0x34),
    '"': (_SHIFT, 0x34),
    "`": (0x00, 0x35),
    "~": (_SHIFT, 0x35),
    ",": (0x00, 0x36),
    "<": (_SHIFT, 0x36),
    ".": (0x00, 0x37),
    ">": (_SHIFT, 0x37),
    "/": (0x00, 0x38),
    "?": (_SHIFT, 0x38),
}

MOUSE_BUTTON_BITS: dict[str, int] = {
    "left": 0x01,
    "right": 0x02,
    "middle": 0x04,
}

# Safe non-destructive keys allowed for high-frequency BIOS entry mashing
# (explicitly excludes F10 [L2], Enter, Space, Backspace, letters/digits, and modifiers)
SPAM_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "f1",
        "f2",
        "f3",
        "f4",
        "f5",
        "f6",
        "f7",
        "f8",
        "f9",
        "f11",
        "f12",
        "delete",
        "esc",
        "tab",
        "insert",
        "home",
        "end",
        "up",
        "down",
        "left",
        "right",
    }
)


def parse_spam_keys(keys: list[str]) -> list[tuple[str, int]]:
    """Validate 1..4 non-destructive boot/nav keys for alternating single-key spam."""
    if not keys or len(keys) > 4:
        raise ValueError("spam_keys requires 1 to 4 keys")
    out: list[tuple[str, int]] = []
    seen: set[str] = set()
    for raw in keys:
        tok = str(raw).strip().lower()
        if not tok:
            continue
        if tok in MODIFIER_ALIASES:
            raise ValueError(f"Modifier key not allowed in spam_keys: {raw!r}")
        tok = KEY_ALIASES.get(tok, tok)
        if tok not in SPAM_ALLOWED_KEYS:
            raise ValueError(f"Key not allowed in spam_keys: {raw!r}")
        if tok not in seen:
            seen.add(tok)
            out.append((tok, KEY_CODES[tok]))
    if not out:
        raise ValueError("spam_keys requires at least one valid key")
    return out


def build_ch9329_frame(cmd: int, data: bytes, addr: int = ADDR_DEFAULT) -> bytes:
    """Wrap payload bytes in CH9329 frame with trailing 8-bit sum checksum."""
    body = bytes([HEADER[0], HEADER[1], addr & 0xFF, cmd & 0xFF, len(data) & 0xFF]) + data
    checksum = sum(body) & 0xFF
    return body + bytes([checksum])


def build_kb_frame(modifier_mask: int, keycodes: list[int]) -> bytes:
    """Build 14-byte CH9329 SEND_KB_GENERAL_DATA frame."""
    padded = [int(k) & 0xFF for k in keycodes[:6]]
    while len(padded) < 6:
        padded.append(0x00)
    data = bytes([modifier_mask & 0xFF, 0x00, *padded])
    return build_ch9329_frame(CMD_SEND_KB_GENERAL, data)


def build_kb_release_frame() -> bytes:
    return build_kb_frame(0x00, [])


def build_mouse_rel_frame(dx: int, dy: int, buttons: int = 0, wheel: int = 0) -> bytes:
    """Build 11-byte CH9329 SEND_MS_REL_DATA frame (signed int8 deltas clamped to -127..127)."""
    cdx = max(-127, min(127, int(dx)))
    cdy = max(-127, min(127, int(dy)))
    cw = max(-127, min(127, int(wheel)))
    data = bytes([0x01, buttons & 0x07, cdx & 0xFF, cdy & 0xFF, cw & 0xFF])
    return build_ch9329_frame(CMD_SEND_MS_REL, data)


def build_mouse_abs_frame(x_norm: float, y_norm: float, buttons: int = 0, wheel: int = 0) -> bytes:
    """Build 13-byte CH9329 SEND_MS_ABS_DATA frame mapping normalized [0,1] coords to 0..4095."""
    nx = max(0.0, min(1.0, float(x_norm)))
    ny = max(0.0, min(1.0, float(y_norm)))
    x = int(round(nx * 4095))
    y = int(round(ny * 4095))
    cw = max(-127, min(127, int(wheel)))
    data = bytes(
        [
            0x02,
            buttons & 0x07,
            x & 0xFF,
            (x >> 8) & 0xFF,
            y & 0xFF,
            (y >> 8) & 0xFF,
            cw & 0xFF,
        ]
    )
    return build_ch9329_frame(CMD_SEND_MS_ABS, data)


def split_rel_motion(dx: int, dy: int, max_step: int = 127) -> list[tuple[int, int]]:
    """Split arbitrary relative mouse deltas into CH9329-safe int8 chunks."""
    rx = int(dx)
    ry = int(dy)
    if rx == 0 and ry == 0:
        return [(0, 0)]
    chunks: list[tuple[int, int]] = []
    while rx != 0 or ry != 0:
        sx = max(-max_step, min(max_step, rx))
        sy = max(-max_step, min(max_step, ry))
        chunks.append((sx, sy))
        rx -= sx
        ry -= sy
    return chunks


def parse_mouse_buttons(buttons: list[str] | None) -> int:
    mask = 0
    for b in buttons or []:
        key = str(b).strip().lower()
        if key not in MOUSE_BUTTON_BITS:
            raise ValueError(f"Unknown mouse button: {b!r}")
        mask |= MOUSE_BUTTON_BITS[key]
    return mask


def parse_keys_and_modifiers(
    keys: list[str],
    modifiers: list[str] | None = None,
) -> tuple[int, list[int], list[str], list[str]]:
    """Normalize key and modifier names into HID modifier mask and up to 6 usage keycodes."""
    mod_mask = 0
    norm_mods: set[str] = set()
    for raw in modifiers or []:
        tok = str(raw).strip().lower()
        if not tok:
            continue
        if tok not in MODIFIER_ALIASES:
            raise ValueError(f"Unknown modifier: {raw!r}")
        canon, bit = MODIFIER_ALIASES[tok]
        mod_mask |= bit
        norm_mods.add(canon)

    norm_keys: list[str] = []
    keycodes: list[int] = []
    for raw in keys or []:
        tok = str(raw).strip().lower()
        if not tok:
            continue
        if tok in MODIFIER_ALIASES:
            canon, bit = MODIFIER_ALIASES[tok]
            mod_mask |= bit
            norm_mods.add(canon)
            continue
        tok = KEY_ALIASES.get(tok, tok)
        if tok not in KEY_CODES:
            raise ValueError(f"Unknown key: {raw!r}")
        code = KEY_CODES[tok]
        if code not in keycodes:
            keycodes.append(code)
            norm_keys.append(tok)

    if len(keycodes) > 6:
        raise ValueError(f"At most 6 simultaneous non-modifier keys supported (got {len(keycodes)})")
    if not keycodes and mod_mask == 0:
        raise ValueError("At least one key or modifier is required")

    return mod_mask, keycodes, sorted(norm_keys), sorted(norm_mods)


def detect_l2_risk(norm_keys: list[str], norm_mods: list[str]) -> str | None:
    """Return risk reason string if key combo belongs to L2 high-risk actions."""
    keys_set = set(norm_keys)
    mods_set = set(norm_mods)
    has_ctrl = "lctrl" in mods_set or "rctrl" in mods_set
    has_alt = "lalt" in mods_set or "ralt" in mods_set

    if "f10" in keys_set:
        return "L2 high-risk key: F10 (BIOS Save & Exit / critical menu action)"
    if has_ctrl and has_alt and "delete" in keys_set:
        return "L2 high-risk combo: Ctrl+Alt+Del (system interrupt / reboot)"
    if has_alt and "f4" in keys_set:
        return "L2 high-risk combo: Alt+F4 (close foreground window / shutdown)"
    return None


def _action_digest(norm_keys: list[str], norm_mods: list[str], repeat: int) -> str:
    canonical = json.dumps(
        {"keys": norm_keys, "modifiers": norm_mods, "repeat": int(repeat)},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class EstopActiveError(Exception):
    """Raised when HID write operations are blocked by active E-STOP."""

    def __init__(self, reason: str, estop_at: float | None) -> None:
        super().__init__(f"E-STOP active: {reason}")
        self.reason = reason
        self.estop_at = estop_at


class HIDTransportError(RuntimeError):
    """Raised when the CH9329 serial link is disconnected or fails I/O (maps to HTTP 503)."""


class L2ConfirmationError(Exception):
    """Raised when an L2 high-risk action lacks a valid one-time confirm_token."""

    def __init__(
        self,
        error_code: str,
        reason: str,
        action_summary: str,
        confirm_token: str | None = None,
        expires_in_s: int = int(L2_TOKEN_TTL_S),
    ) -> None:
        super().__init__(reason)
        self.error_code = error_code
        self.reason = reason
        self.action_summary = action_summary
        self.confirm_token = confirm_token
        self.expires_in_s = expires_in_s

    def to_detail(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "error": self.error_code,
            "reason": self.reason,
            "action_summary": self.action_summary,
        }
        if self.confirm_token is not None:
            payload["confirm_token"] = self.confirm_token
            payload["expires_in_s"] = self.expires_in_s
        return payload


class HIDBackend(abc.ABC):
    """Common safety, L2 token, E-STOP, watchdog, and audit layer for CH9329 HID."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.audit_path: Path = settings.data_dir / "hid_audit.jsonl"

        self._op_lock = threading.RLock()
        self._state_lock = threading.Lock()
        self._audit_lock = threading.Lock()
        self._pending_tokens: dict[str, dict[str, Any]] = {}
        self._estop_event = threading.Event()
        self._estop_reason: str | None = None
        self._estop_at: float | None = None
        self._watchdog_timer: threading.Timer | None = None
        self._kb_held = False
        self._mouse_held = False
        self._last_error: str | None = None

    @property
    def _keys_held(self) -> bool:
        return self._kb_held or self._mouse_held

    def is_estopped(self) -> bool:
        return self._estop_event.is_set()

    def wait_estop(self, timeout_s: float) -> bool:
        return self._estop_event.wait(timeout=max(0.0, float(timeout_s)))

    @abc.abstractmethod
    def _send_frame(self, frame: bytes, expect_reply_len: int = 7) -> bytes: ...

    @abc.abstractmethod
    def probe_status(self) -> dict[str, Any]: ...

    @abc.abstractmethod
    def _close_transport(self) -> None: ...

    def _rotate_audit_if_needed_locked(self) -> None:
        max_bytes = max(1024, int(self.settings.hid_audit_max_bytes))
        backups = max(1, int(self.settings.hid_audit_backups))
        try:
            if not self.audit_path.exists() or self.audit_path.stat().st_size < max_bytes:
                return
            for i in range(backups - 1, 0, -1):
                src = self.audit_path.with_name(f"{self.audit_path.name}.{i}")
                dst = self.audit_path.with_name(f"{self.audit_path.name}.{i + 1}")
                if src.exists():
                    os.replace(src, dst)
            os.replace(self.audit_path, self.audit_path.with_name(f"{self.audit_path.name}.1"))
        except OSError:
            pass

    def _append_audit(self, event: str, payload: dict[str, Any]) -> None:
        rec = {"ts": round(time.time(), 3), "event": event, **payload}
        try:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True)
            line = json.dumps(rec, ensure_ascii=False) + "\n"
            with self._audit_lock:
                self._rotate_audit_if_needed_locked()
                with self.audit_path.open("a", encoding="utf-8") as fh:
                    fh.write(line)
        except Exception:
            pass

    def _arm_watchdog(self, kind: str = "kb") -> None:
        with self._state_lock:
            if kind == "mouse":
                self._mouse_held = True
            else:
                self._kb_held = True
            if self._watchdog_timer is not None:
                self._watchdog_timer.cancel()
            t = threading.Timer(STUCK_KEY_WATCHDOG_S, self._watchdog_release)
            t.daemon = True
            self._watchdog_timer = t
            t.start()

    def _cancel_watchdog(self, kind: str = "all") -> None:
        with self._state_lock:
            if kind == "kb":
                self._kb_held = False
            elif kind == "mouse":
                self._mouse_held = False
            else:
                self._kb_held = False
                self._mouse_held = False
            if not (self._kb_held or self._mouse_held):
                if self._watchdog_timer is not None:
                    self._watchdog_timer.cancel()
                    self._watchdog_timer = None

    def _watchdog_release(self) -> None:
        with self._state_lock:
            held = self._kb_held or self._mouse_held
            self._watchdog_timer = None
        if held:
            self._append_audit("watchdog_release", {"reason": "stuck_key_timeout_5s"})
            try:
                self.release_all(bypass_estop=True)
            except Exception:
                pass

    def _check_not_estopped(self) -> None:
        if self._estop_event.is_set():
            raise EstopActiveError(self._estop_reason or "estop_active", self._estop_at)

    def _purge_expired_tokens_locked(self, now: float) -> None:
        expired = [tok for tok, meta in self._pending_tokens.items() if meta["expires_at"] <= now]
        for tok in expired:
            del self._pending_tokens[tok]
        while len(self._pending_tokens) > L2_TOKEN_MAX_PENDING:
            oldest = min(self._pending_tokens.items(), key=lambda kv: kv[1]["expires_at"])[0]
            del self._pending_tokens[oldest]

    def _verify_or_issue_l2_token(
        self,
        norm_keys: list[str],
        norm_mods: list[str],
        repeat: int,
        confirm_token: str | None,
        risk_reason: str,
    ) -> None:
        digest = _action_digest(norm_keys, norm_mods, repeat)
        summary = "+".join([*norm_mods, *norm_keys]) + (f" x{repeat}" if repeat > 1 else "")
        now = time.monotonic()

        audit_event: str | None = None
        audit_payload: dict[str, Any] = {}
        err_to_raise: L2ConfirmationError | None = None

        with self._state_lock:
            self._purge_expired_tokens_locked(now)
            if not confirm_token:
                tok = secrets.token_urlsafe(18)
                self._pending_tokens[tok] = {
                    "digest": digest,
                    "expires_at": now + L2_TOKEN_TTL_S,
                    "summary": summary,
                }
                audit_event = "l2_blocked"
                audit_payload = {"action": summary, "reason": risk_reason, "token_issued": True}
                err_to_raise = L2ConfirmationError(
                    error_code="l2_confirmation_required",
                    reason=risk_reason,
                    action_summary=summary,
                    confirm_token=tok,
                    expires_in_s=int(L2_TOKEN_TTL_S),
                )
            else:
                meta = self._pending_tokens.get(confirm_token)
                if meta is None:
                    audit_event = "l2_invalid_token"
                    audit_payload = {"action": summary, "reason": "unknown_or_expired_or_replayed"}
                    err_to_raise = L2ConfirmationError(
                        error_code="l2_token_invalid",
                        reason="confirm_token is invalid, expired, or already used",
                        action_summary=summary,
                    )
                elif meta["digest"] != digest:
                    audit_event = "l2_token_mismatch"
                    audit_payload = {"action": summary, "expected": meta["summary"]}
                    err_to_raise = L2ConfirmationError(
                        error_code="l2_token_mismatch",
                        reason="confirm_token does not match requested action",
                        action_summary=summary,
                    )
                else:
                    # Single-use consumption
                    del self._pending_tokens[confirm_token]
                    audit_event = "l2_confirmed"
                    audit_payload = {"action": summary, "reason": risk_reason}

        # Always perform disk audit I/O outside _state_lock
        if audit_event is not None:
            self._append_audit(audit_event, audit_payload)
        if err_to_raise is not None:
            raise err_to_raise

    def get_status(self) -> dict[str, Any]:
        info = self.probe_status()
        with self._state_lock:
            estop_active = self._estop_event.is_set()
            estop_reason = self._estop_reason
            estop_at = self._estop_at
            pending = len(self._pending_tokens)
            keys_held = self._keys_held
        info.update(
            {
                "mode": "active_stage3",
                "estop_active": estop_active,
                "estop_reason": estop_reason,
                "estop_at": estop_at,
                "pending_l2_tokens": pending,
                "keys_held": keys_held,
                "audit_path": str(self.audit_path),
            }
        )
        return info

    def release_all(self, bypass_estop: bool = True) -> dict[str, Any]:
        if not bypass_estop:
            self._check_not_estopped()
        kb_ack = self._send_frame(build_kb_release_frame(), expect_reply_len=7)
        ms_ack = self._send_frame(build_mouse_rel_frame(0, 0, buttons=0, wheel=0), expect_reply_len=7)
        self._cancel_watchdog()
        ok = _is_write_ack_ok(kb_ack, CMD_SEND_KB_GENERAL) and _is_write_ack_ok(ms_ack, CMD_SEND_MS_REL)
        self._append_audit("release_all", {"ack_ok": ok})
        return {"ok": True, "ack_ok": ok}

    def mark_estop(self, reason: str = "manual_estop") -> float:
        """Non-blocking E-STOP signal safe to execute directly on the async event loop."""
        now = round(time.time(), 3)
        with self._state_lock:
            self._estop_reason = reason
            self._estop_at = now
            self._estop_event.set()
            self._pending_tokens.clear()
        return now

    def complete_estop_release(self, reason: str, estop_at: float) -> dict[str, Any]:
        release_ok = False
        release_err: str | None = None
        try:
            res = self.release_all(bypass_estop=True)
            release_ok = bool(res.get("ack_ok"))
        except Exception as exc:
            release_err = f"{type(exc).__name__}: {exc}"
        self._append_audit(
            "estop",
            {"reason": reason, "release_ok": release_ok, "release_err": release_err},
        )
        return {
            "ok": True,
            "estop_active": True,
            "reason": reason,
            "estop_at": estop_at,
            "release_ok": release_ok,
            "release_err": release_err,
        }

    def estop(self, reason: str = "manual_estop") -> dict[str, Any]:
        estop_at = self.mark_estop(reason)
        return self.complete_estop_release(reason, estop_at)

    def clear_estop(self) -> dict[str, Any]:
        with self._state_lock:
            self._estop_event.clear()
            self._estop_reason = None
            self._estop_at = None
        self._append_audit("estop_clear", {})
        return {"ok": True, "estop_active": False}

    def press_keys(
        self,
        keys: list[str],
        modifiers: list[str] | None = None,
        hold_ms: int = 50,
        repeat: int = 1,
        interval_ms: int = 80,
        confirm_token: str | None = None,
    ) -> dict[str, Any]:
        with self._op_lock:
            self._check_not_estopped()
            mod_mask, keycodes, norm_keys, norm_mods = parse_keys_and_modifiers(keys, modifiers)
            repeat_n = max(1, min(20, int(repeat)))
            hold_s = max(0.01, min(2.0, int(hold_ms) / 1000.0))
            interval_s = max(0.01, min(2.0, int(interval_ms) / 1000.0))

            risk = detect_l2_risk(norm_keys, norm_mods)
            if risk is not None:
                self._verify_or_issue_l2_token(norm_keys, norm_mods, repeat_n, confirm_token, risk)

            down_frame = build_kb_frame(mod_mask, keycodes)
            up_frame = build_kb_release_frame()
            sent = 0
            ack_ok = True
            interrupted = False

            for i in range(repeat_n):
                if self._estop_event.is_set():
                    interrupted = True
                    break
                self._arm_watchdog("kb")
                try:
                    ack_d = self._send_frame(down_frame, expect_reply_len=7)
                    ack_ok = ack_ok and _is_write_ack_ok(ack_d, CMD_SEND_KB_GENERAL)
                    if self._estop_event.wait(timeout=hold_s):
                        interrupted = True
                finally:
                    try:
                        ack_u = self._send_frame(up_frame, expect_reply_len=7)
                        ack_ok = ack_ok and _is_write_ack_ok(ack_u, CMD_SEND_KB_GENERAL)
                    finally:
                        self._cancel_watchdog("kb")
                sent += 1
                if interrupted:
                    break
                if i + 1 < repeat_n:
                    if self._estop_event.wait(timeout=interval_s):
                        interrupted = True
                        break

            self._append_audit(
                "keys",
                {
                    "keys": norm_keys,
                    "modifiers": norm_mods,
                    "repeat_sent": sent,
                    "l2": risk is not None,
                    "ack_ok": ack_ok,
                    "interrupted": interrupted,
                },
            )
            return {
                "ok": not interrupted,
                "ack_ok": ack_ok,
                "keys": norm_keys,
                "modifiers": norm_mods,
                "repeat_sent": sent,
                "l2_risk": risk is not None,
                "interrupted_by_estop": interrupted,
            }

    def spam_keys(
        self,
        keys: list[str],
        duration_ms: int = 12000,
        hold_ms: int = 40,
        interval_ms: int = 80,
        should_stop: Any = None,
        check_interval_s: float = 0.5,
    ) -> dict[str, Any]:
        """Alternate single-key presses locally for BIOS entry with E-STOP and optional visual early-stop."""
        with self._op_lock:
            self._check_not_estopped()
            parsed = parse_spam_keys(keys)
            duration_s = max(0.5, min(30.0, int(duration_ms) / 1000.0))
            hold_s = max(0.015, min(0.2, int(hold_ms) / 1000.0))
            interval_s = max(0.02, min(0.5, int(interval_ms) / 1000.0))

            t0 = time.monotonic()
            deadline = t0 + duration_s
            next_visual_check = t0 + max(0.1, float(check_interval_s))
            up_frame = build_kb_release_frame()

            beats_sent = 0
            ack_ok_count = 0
            ack_fail_count = 0
            consecutive_errors = 0
            stop_reason = "duration_elapsed"
            idx = 0

            try:
                while time.monotonic() < deadline:
                    if self._estop_event.is_set():
                        stop_reason = "estop"
                        break
                    now = time.monotonic()
                    if should_stop is not None and now >= next_visual_check:
                        next_visual_check = now + max(0.1, float(check_interval_s))
                        try:
                            if should_stop():
                                stop_reason = "visual_stable"
                                break
                        except Exception:
                            pass

                    _name, keycode = parsed[idx % len(parsed)]
                    idx += 1
                    down_frame = build_kb_frame(0x00, [keycode])
                    beat_ok = False
                    self._arm_watchdog("kb")
                    try:
                        ack_d = self._send_frame(down_frame, expect_reply_len=7)
                        ok_d = _is_write_ack_ok(ack_d, CMD_SEND_KB_GENERAL)
                        self._estop_event.wait(timeout=hold_s)
                        ack_u = self._send_frame(up_frame, expect_reply_len=7)
                        ok_u = _is_write_ack_ok(ack_u, CMD_SEND_KB_GENERAL)
                        beat_ok = ok_d and ok_u
                    except Exception:
                        beat_ok = False
                        try:
                            self._send_frame(up_frame, expect_reply_len=7)
                        except Exception:
                            pass
                    finally:
                        self._cancel_watchdog("kb")

                    beats_sent += 1
                    if beat_ok:
                        ack_ok_count += 1
                        consecutive_errors = 0
                    else:
                        ack_fail_count += 1
                        consecutive_errors += 1
                        # Tolerate transient USB re-enumeration during POST; abort on prolonged disconnect
                        if consecutive_errors >= 25:
                            stop_reason = "transport_error"
                            break

                    if self._estop_event.wait(timeout=interval_s):
                        stop_reason = "estop"
                        break
            finally:
                try:
                    self.release_all(bypass_estop=True)
                except Exception:
                    pass

            elapsed_ms = int((time.monotonic() - t0) * 1000)
            key_names = [k for k, _ in parsed]
            self._append_audit(
                "spam_keys",
                {
                    "keys": key_names,
                    "beats_sent": beats_sent,
                    "ack_ok_count": ack_ok_count,
                    "ack_fail_count": ack_fail_count,
                    "stop_reason": stop_reason,
                    "elapsed_ms": elapsed_ms,
                },
            )
            return {
                "ok": stop_reason in ("duration_elapsed", "visual_stable"),
                "keys": key_names,
                "beats_sent": beats_sent,
                "ack_ok_count": ack_ok_count,
                "ack_fail_count": ack_fail_count,
                "stop_reason": stop_reason,
                "interrupted_by_estop": stop_reason == "estop",
                "elapsed_ms": elapsed_ms,
            }

    def ensure_caps_lock_off(self) -> bool:
        """Probe CH9329 CapsLock LED; tap capslock once if currently ON. Returns True if toggled."""
        info = self.probe_status()
        leds = info.get("leds") or {}
        if not info.get("online") or not leds.get("caps_lock"):
            return False
        down_frame = build_kb_frame(0x00, [KEY_CODES["capslock"]])
        up_frame = build_kb_release_frame()
        self._arm_watchdog()
        try:
            self._send_frame(down_frame, expect_reply_len=7)
            time.sleep(0.04)
        finally:
            self._send_frame(up_frame, expect_reply_len=7)
            self._cancel_watchdog()
        time.sleep(0.06)
        self._append_audit("auto_capslock_off", {"toggled": True})
        return True

    def _send_frames_burst(
        self,
        frames: list[bytes],
        expect_reply_len: int = 7,
        pacing_s: float = 0.018,
        window: int = 4,
    ) -> tuple[int, bool, bool]:
        """Send a sequence of write frames (default fallback: synchronous per frame).

        Returns (frames_sent, all_ack_ok, interrupted_by_estop).
        """
        sent = 0
        ack_ok = True
        for f in frames:
            if self._estop_event.is_set():
                return sent, ack_ok, True
            resp = self._send_frame(f, expect_reply_len=expect_reply_len)
            cmd = f[3] if len(f) >= 4 else 0
            ack_ok = ack_ok and _is_write_ack_ok(resp, cmd)
            sent += 1
        return sent, ack_ok, False

    def type_text(
        self,
        text: str,
        interval_ms: int = 10,
        press_enter: bool = False,
        ensure_caps_lock_off: bool = True,
        fast_rollover: bool = True,
    ) -> dict[str, Any]:
        with self._op_lock:
            self._check_not_estopped()
            if not isinstance(text, str) or not text:
                raise ValueError("text must be a non-empty string")
            if len(text) > 2048:
                raise ValueError("text length must be <= 2048 characters")

            seq: list[tuple[int, int]] = []
            for ch in text:
                if ch not in ASCII_TO_HID:
                    raise ValueError(f"Unsupported non-ASCII/control character: {ch!r}")
                seq.append(ASCII_TO_HID[ch])
            if press_enter:
                seq.append(ASCII_TO_HID["\n"])

            caps_toggled = False
            if ensure_caps_lock_off and any(c.isalpha() for c in text):
                caps_toggled = self.ensure_caps_lock_off()

            # At 9600 bps, each 14B CH9329 TX frame takes 14.6ms on the wire
            extra_ms = max(0, int(interval_ms) - 10)
            hold_s = 0.0 if extra_ms == 0 else min(0.04, extra_ms / 2500.0)
            gap_s = 0.0 if extra_ms == 0 else min(0.5, extra_ms / 1000.0)
            up_frame = build_kb_release_frame()
            enter_kc = KEY_CODES["enter"]

            typed = 0
            ack_ok = True
            interrupted = False
            key_down = False

            self._arm_watchdog("kb")
            last_watchdog_refresh = time.monotonic()
            try:
                if fast_rollover and hold_s == 0.0 and gap_s == 0.0:
                    frames: list[bytes] = []
                    frame_event_counts: list[int] = []
                    for i, (mod_mask, keycode) in enumerate(seq):
                        frames.append(build_kb_frame(mod_mask, [keycode]))
                        frame_event_counts.append(1)
                        can_rollover = False
                        if i + 1 < len(seq):
                            next_mod, next_kc = seq[i + 1]
                            if (
                                next_mod == mod_mask
                                and next_kc != keycode
                                and keycode != enter_kc
                                and next_kc != enter_kc
                            ):
                                can_rollover = True
                        if not can_rollover:
                            frames.append(up_frame)
                            frame_event_counts.append(0)

                    key_down = True
                    chunk_size = 32
                    for start in range(0, len(frames), chunk_size):
                        if self._estop_event.is_set():
                            interrupted = True
                            break
                        now = time.monotonic()
                        if now - last_watchdog_refresh >= 2.0:
                            self._arm_watchdog("kb")
                            last_watchdog_refresh = now
                        chunk = frames[start : start + chunk_size]
                        sent_n, c_ack, c_int = self._send_frames_burst(
                            chunk, expect_reply_len=7, pacing_s=0.0145, window=4
                        )
                        typed += sum(frame_event_counts[start : start + sent_n])
                        ack_ok = ack_ok and c_ack
                        if c_int:
                            interrupted = True
                            break
                    if not interrupted:
                        key_down = False
                else:
                    for i, (mod_mask, keycode) in enumerate(seq):
                        if self._estop_event.is_set():
                            interrupted = True
                            break
                        now = time.monotonic()
                        if now - last_watchdog_refresh >= 2.0:
                            self._arm_watchdog("kb")
                            last_watchdog_refresh = now

                        ack_d = self._send_frame(build_kb_frame(mod_mask, [keycode]), expect_reply_len=7)
                        ack_ok = ack_ok and _is_write_ack_ok(ack_d, CMD_SEND_KB_GENERAL)
                        key_down = True
                        if hold_s > 0.0 and self._estop_event.wait(timeout=hold_s):
                            interrupted = True
                            break

                        can_rollover = False
                        if fast_rollover and gap_s == 0.0 and i + 1 < len(seq):
                            next_mod, next_kc = seq[i + 1]
                            if (
                                next_mod == mod_mask
                                and next_kc != keycode
                                and keycode != enter_kc
                                and next_kc != enter_kc
                            ):
                                can_rollover = True

                        if not can_rollover:
                            ack_u = self._send_frame(up_frame, expect_reply_len=7)
                            ack_ok = ack_ok and _is_write_ack_ok(ack_u, CMD_SEND_KB_GENERAL)
                            key_down = False

                        typed += 1
                        if i + 1 < len(seq):
                            if gap_s > 0.0:
                                if self._estop_event.wait(timeout=gap_s):
                                    interrupted = True
                                    break
                            elif self._estop_event.is_set():
                                interrupted = True
                                break
            finally:
                if key_down:
                    try:
                        ack_u = self._send_frame(up_frame, expect_reply_len=7)
                        ack_ok = ack_ok and _is_write_ack_ok(ack_u, CMD_SEND_KB_GENERAL)
                    except Exception:
                        pass
                self._cancel_watchdog("kb")

            self._append_audit(
                "type_text",
                {
                    "length": len(text),
                    "press_enter": press_enter,
                    "typed_events": typed,
                    "auto_capslock_toggled": caps_toggled,
                    "fast_rollover": fast_rollover,
                    "ack_ok": ack_ok,
                    "interrupted": interrupted,
                },
            )
            return {
                "ok": not interrupted,
                "ack_ok": ack_ok,
                "chars": len(text),
                "press_enter": press_enter,
                "typed_events": typed,
                "auto_capslock_toggled": caps_toggled,
                "interrupted_by_estop": interrupted,
            }

    def run_batch(
        self,
        steps: list[dict[str, Any]],
        wait_stable_cb: Any = None,
        ensure_caps_lock_off: bool = True,
    ) -> dict[str, Any]:
        """Validate all steps strictly pre-flight (rejecting any L2 key or bad type/range) then execute."""
        with self._op_lock:
            self._check_not_estopped()
            if not isinstance(steps, list) or not steps or len(steps) > 32:
                raise ValueError("batch requires 1 to 32 steps")

            def _req_int(step: dict[str, Any], idx: int, field: str, default: int, lo: int, hi: int) -> int:
                raw = step.get(field, default)
                if isinstance(raw, bool) or not isinstance(raw, int):
                    raise ValueError(f"step[{idx}] '{field}' must be an integer")
                if not (lo <= raw <= hi):
                    raise ValueError(f"step[{idx}] '{field}' must be in [{lo}, {hi}]")
                return raw

            def _req_float(
                step: dict[str, Any], idx: int, field: str, default: float | None, lo: float, hi: float
            ) -> float:
                if default is None and field not in step:
                    raise ValueError(f"step[{idx}] missing required field '{field}'")
                raw = step.get(field, default)
                if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                    raise ValueError(f"step[{idx}] '{field}' must be a finite number")
                fv = float(raw)
                if not math.isfinite(fv) or not (lo <= fv <= hi):
                    raise ValueError(f"step[{idx}] '{field}' must be in [{lo}, {hi}]")
                return fv

            def _req_str_list(step: dict[str, Any], idx: int, field: str) -> list[str]:
                raw = step.get(field)
                if raw is None:
                    return []
                if isinstance(raw, str) or not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
                    raise ValueError(f"step[{idx}] '{field}' must be a list of strings")
                return list(raw)

            def _req_bool(step: dict[str, Any], idx: int, field: str, default: bool) -> bool:
                raw = step.get(field, default)
                if not isinstance(raw, bool):
                    raise ValueError(f"step[{idx}] '{field}' must be a boolean")
                return raw

            supported_ops = ("keys", "type_text", "mouse_rel", "mouse_abs", "sleep", "wait_stable", "release_all")
            normalized: list[tuple[str, dict[str, Any]]] = []
            total_sleep_ms = 0
            total_wait_stable_ms = 0

            # Strict pre-flight validation BEFORE emitting a single CH9329 frame
            for idx, step in enumerate(steps):
                if not isinstance(step, dict):
                    raise ValueError(f"step[{idx}] must be an object")
                op = str(step.get("op", "")).strip().lower()
                if op not in supported_ops:
                    raise ValueError(f"step[{idx}] unsupported op: {op!r}")

                if op == "keys":
                    keys_list = _req_str_list(step, idx, "keys")
                    mods_list = _req_str_list(step, idx, "modifiers")
                    _, _, norm_keys, norm_mods = parse_keys_and_modifiers(keys_list, mods_list)
                    risk = detect_l2_risk(norm_keys, norm_mods)
                    if risk is not None:
                        summary = f"step[{idx}]: " + "+".join([*norm_mods, *norm_keys])
                        self._append_audit("batch_l2_blocked", {"action": summary, "reason": risk})
                        raise L2ConfirmationError(
                            error_code="l2_not_allowed_in_batch",
                            reason=f"{risk} (execute L2 actions individually via POST /v1/hid/keys)",
                            action_summary=summary,
                        )
                    normalized.append(
                        (
                            op,
                            {
                                "keys": keys_list,
                                "modifiers": mods_list,
                                "hold_ms": _req_int(step, idx, "hold_ms", 50, 10, 2000),
                                "repeat": _req_int(step, idx, "repeat", 1, 1, 20),
                                "interval_ms": _req_int(step, idx, "interval_ms", 80, 10, 2000),
                            },
                        )
                    )
                elif op == "type_text":
                    raw_text = step.get("text")
                    if not isinstance(raw_text, str) or not raw_text:
                        raise ValueError(f"step[{idx}] type_text requires non-empty string 'text'")
                    if len(raw_text) > 2048:
                        raise ValueError(f"step[{idx}] type_text length must be <= 2048")
                    for ch in raw_text:
                        if ch not in ASCII_TO_HID:
                            raise ValueError(f"step[{idx}] unsupported non-ASCII character: {ch!r}")
                    normalized.append(
                        (
                            op,
                            {
                                "text": raw_text,
                                "interval_ms": _req_int(step, idx, "interval_ms", 10, 0, 500),
                                "press_enter": _req_bool(step, idx, "press_enter", False),
                            },
                        )
                    )
                elif op == "mouse_rel":
                    btns = _req_str_list(step, idx, "buttons")
                    parse_mouse_buttons(btns)
                    click = step.get("click")
                    if click is not None and click not in ("left", "right", "middle", "double_left"):
                        raise ValueError(f"step[{idx}] unsupported click: {click!r}")
                    normalized.append(
                        (
                            op,
                            {
                                "dx": _req_int(step, idx, "dx", 0, -4000, 4000),
                                "dy": _req_int(step, idx, "dy", 0, -4000, 4000),
                                "buttons": btns,
                                "click": click,
                                "wheel": _req_int(step, idx, "wheel", 0, -127, 127),
                            },
                        )
                    )
                elif op == "mouse_abs":
                    x = _req_float(step, idx, "x", None, 0.0, 1.0)
                    y = _req_float(step, idx, "y", None, 0.0, 1.0)
                    btns = _req_str_list(step, idx, "buttons")
                    parse_mouse_buttons(btns)
                    click = step.get("click")
                    if click is not None and click not in ("left", "right", "middle", "double_left"):
                        raise ValueError(f"step[{idx}] unsupported click: {click!r}")
                    normalized.append(
                        (
                            op,
                            {
                                "x": x,
                                "y": y,
                                "buttons": btns,
                                "click": click,
                                "wheel": _req_int(step, idx, "wheel", 0, -127, 127),
                            },
                        )
                    )
                elif op == "sleep":
                    ms = _req_int(step, idx, "ms", 0, 1, 10000)
                    total_sleep_ms += ms
                    if total_sleep_ms > 30000:
                        raise ValueError("total batch sleep duration must be <= 30000 ms")
                    normalized.append((op, {"ms": ms}))
                elif op == "wait_stable":
                    t_ms = _req_int(step, idx, "timeout_ms", 4000, 200, 30000)
                    total_wait_stable_ms += t_ms
                    if total_wait_stable_ms > 60000:
                        raise ValueError("total batch wait_stable timeout budget must be <= 60000 ms")
                    normalized.append(
                        (
                            op,
                            {
                                "timeout_ms": t_ms,
                                "diff_threshold": _req_float(step, idx, "diff_threshold", 0.01, 0.0001, 0.5),
                                "poll_interval_ms": _req_int(step, idx, "poll_interval_ms", 120, 50, 2000),
                                "stable_frames_required": _req_int(step, idx, "stable_frames_required", 2, 1, 10),
                                "rectify": _req_bool(step, idx, "rectify", False),
                                "min_wait_ms": _req_int(step, idx, "min_wait_ms", 0, 0, 10000),
                            },
                        )
                    )
                else:
                    normalized.append((op, {}))

            t0 = time.monotonic()
            results: list[dict[str, Any]] = []
            interrupted = False
            last_frame: Any = None

            caps_toggled = False
            has_alpha_type = any(
                op == "type_text" and any(c.isalpha() for c in cfg["text"]) for op, cfg in normalized
            )
            if ensure_caps_lock_off and has_alpha_type:
                caps_toggled = self.ensure_caps_lock_off()

            ws_supports_abort = False
            if wait_stable_cb is not None:
                try:
                    sig = inspect.signature(wait_stable_cb)
                    ws_supports_abort = "abort_event" in sig.parameters or any(
                        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                    )
                except (TypeError, ValueError):
                    ws_supports_abort = False

            for op, cfg in normalized:
                if self._estop_event.is_set():
                    interrupted = True
                    break
                if op == "keys":
                    r = self.press_keys(**cfg)
                elif op == "type_text":
                    r = self.type_text(**cfg, ensure_caps_lock_off=False)
                elif op == "mouse_rel":
                    r = self.mouse_rel(**cfg)
                elif op == "mouse_abs":
                    r = self.mouse_abs(**cfg)
                elif op == "sleep":
                    ms = cfg["ms"]
                    hit = self._estop_event.wait(timeout=ms / 1000.0)
                    r = {"ok": not hit, "op": "sleep", "ms": ms, "interrupted_by_estop": hit}
                    if hit:
                        interrupted = True
                elif op == "wait_stable":
                    if wait_stable_cb is None:
                        r = {"ok": True, "op": "wait_stable", "skipped": True}
                    else:
                        ws_kwargs = dict(cfg)
                        if ws_supports_abort:
                            ws_kwargs["abort_event"] = self._estop_event
                        ws = wait_stable_cb(**ws_kwargs)
                        aborted = bool(ws.get("aborted")) or self._estop_event.is_set()
                        last_frame = None if aborted else ws.get("frame")
                        r = {
                            "ok": not aborted,
                            "op": "wait_stable",
                            "stable": ws["stable"],
                            "saw_change": ws.get("saw_change", False),
                            "last_diff": ws["last_diff"],
                            "elapsed_ms": ws["elapsed_ms"],
                            "interrupted_by_estop": aborted,
                        }
                else:  # release_all
                    r = self.release_all(bypass_estop=True)
                    r["op"] = "release_all"

                if "op" not in r:
                    r["op"] = op
                results.append(r)
                if r.get("interrupted_by_estop"):
                    interrupted = True
                    break

            elapsed_ms = int((time.monotonic() - t0) * 1000)
            self._append_audit(
                "batch",
                {
                    "total_steps": len(normalized),
                    "steps_executed": len(results),
                    "interrupted": interrupted,
                    "elapsed_ms": elapsed_ms,
                },
            )
            return {
                "ok": not interrupted,
                "steps_executed": len(results),
                "total_steps": len(normalized),
                "auto_capslock_toggled": caps_toggled,
                "interrupted_by_estop": interrupted,
                "elapsed_ms": elapsed_ms,
                "results": results,
                "last_frame": last_frame,
            }

    def mouse_rel(
        self,
        dx: int = 0,
        dy: int = 0,
        buttons: list[str] | None = None,
        click: str | None = None,
        wheel: int = 0,
    ) -> dict[str, Any]:
        with self._op_lock:
            self._check_not_estopped()
            btn_mask = parse_mouse_buttons(buttons)
            chunks = split_rel_motion(dx, dy)
            ack_ok = True
            interrupted = False

            if btn_mask != 0 and not click:
                self._arm_watchdog("mouse")

            for i, (sx, sy) in enumerate(chunks):
                if self._estop_event.is_set():
                    interrupted = True
                    break
                w = wheel if i == len(chunks) - 1 else 0
                ack = self._send_frame(
                    build_mouse_rel_frame(sx, sy, buttons=btn_mask, wheel=w),
                    expect_reply_len=7,
                )
                ack_ok = ack_ok and _is_write_ack_ok(ack, CMD_SEND_MS_REL)

            if btn_mask == 0 and not click and not interrupted:
                self._cancel_watchdog("mouse")

            if not interrupted and click:
                click_ok, click_int = self._perform_mouse_click(click, abs_xy=None)
                ack_ok = ack_ok and click_ok
                interrupted = interrupted or click_int

            self._append_audit(
                "mouse_rel",
                {
                    "dx": int(dx),
                    "dy": int(dy),
                    "chunks": len(chunks),
                    "buttons": buttons or [],
                    "click": click,
                    "wheel": int(wheel),
                    "ack_ok": ack_ok,
                    "interrupted": interrupted,
                },
            )
            return {
                "ok": not interrupted,
                "ack_ok": ack_ok,
                "dx": int(dx),
                "dy": int(dy),
                "chunks": len(chunks),
                "click": click,
                "interrupted_by_estop": interrupted,
            }

    def mouse_abs(
        self,
        x: float,
        y: float,
        buttons: list[str] | None = None,
        click: str | None = None,
        wheel: int = 0,
    ) -> dict[str, Any]:
        with self._op_lock:
            self._check_not_estopped()
            btn_mask = parse_mouse_buttons(buttons)
            interrupted = False

            if btn_mask != 0 and not click:
                self._arm_watchdog("mouse")

            ack = self._send_frame(
                build_mouse_abs_frame(x, y, buttons=btn_mask, wheel=wheel),
                expect_reply_len=7,
            )
            ack_ok = _is_write_ack_ok(ack, CMD_SEND_MS_ABS)

            if btn_mask == 0 and not click:
                self._cancel_watchdog("mouse")

            if click:
                if self._estop_event.is_set():
                    interrupted = True
                else:
                    click_ok, click_int = self._perform_mouse_click(click, abs_xy=(x, y))
                    ack_ok = ack_ok and click_ok
                    interrupted = click_int

            self._append_audit(
                "mouse_abs",
                {
                    "x": round(float(x), 4),
                    "y": round(float(y), 4),
                    "buttons": buttons or [],
                    "click": click,
                    "wheel": int(wheel),
                    "ack_ok": ack_ok,
                    "interrupted": interrupted,
                },
            )
            return {
                "ok": not interrupted,
                "ack_ok": ack_ok,
                "x": round(float(x), 4),
                "y": round(float(y), 4),
                "click": click,
                "interrupted_by_estop": interrupted,
            }

    def _perform_mouse_click(
        self,
        click: str,
        abs_xy: tuple[float, float] | None,
    ) -> tuple[bool, bool]:
        if click == "double_left":
            btn = MOUSE_BUTTON_BITS["left"]
            count = 2
        elif click in MOUSE_BUTTON_BITS:
            btn = MOUSE_BUTTON_BITS[click]
            count = 1
        else:
            raise ValueError(f"Unsupported click type: {click!r}")

        def _frame(buttons_mask: int) -> tuple[bytes, int]:
            if abs_xy is not None:
                return build_mouse_abs_frame(abs_xy[0], abs_xy[1], buttons=buttons_mask), CMD_SEND_MS_ABS
            return build_mouse_rel_frame(0, 0, buttons=buttons_mask), CMD_SEND_MS_REL

        ok = True
        interrupted = False
        for i in range(count):
            if self._estop_event.is_set():
                interrupted = True
                break
            f_down, cmd = _frame(btn)
            f_up, _ = _frame(0)
            self._arm_watchdog("mouse")
            try:
                ack_d = self._send_frame(f_down, expect_reply_len=7)
                ok = ok and _is_write_ack_ok(ack_d, cmd)
                if self._estop_event.wait(timeout=0.04):
                    interrupted = True
            finally:
                try:
                    ack_u = self._send_frame(f_up, expect_reply_len=7)
                    ok = ok and _is_write_ack_ok(ack_u, cmd)
                finally:
                    self._cancel_watchdog("mouse")
            if interrupted:
                break
            if i + 1 < count:
                if self._estop_event.wait(timeout=0.06):
                    interrupted = True
                    break
        return ok, interrupted

    def shutdown(self) -> None:
        self._cancel_watchdog("all")
        try:
            self.release_all(bypass_estop=True)
        except Exception:
            pass
        self._close_transport()


def _is_write_ack_ok(resp: bytes, cmd: int) -> bool:
    return (
        len(resp) == 7
        and resp[:2] == HEADER
        and resp[3] == ((cmd | 0x80) & 0xFF)
        and resp[4] == 0x01
        and resp[5] == 0x00
        and (sum(resp[:6]) & 0xFF) == resp[6]
    )


def _parse_ch9329_acks(buf: bytes, expected_cmds: list[int]) -> tuple[bool, bool]:
    """Header-resyncing CH9329 ACK parser; returns (all_expected_ok, had_desync)."""
    frames: list[bytes] = []
    pos = 0
    n = len(buf)
    desync = False
    while pos + 6 <= n:
        idx = buf.find(HEADER, pos)
        if idx < 0:
            if pos < n:
                desync = True
            break
        if idx != pos:
            desync = True
        pos = idx
        if pos + 5 > n:
            desync = True
            break
        data_len = buf[pos + 4]
        frame_len = 6 + data_len
        if data_len > 64 or pos + frame_len > n:
            desync = True
            pos += 2
            continue
        frame = buf[pos : pos + frame_len]
        if (sum(frame[:-1]) & 0xFF) != frame[-1]:
            desync = True
            pos += 2
            continue
        frames.append(frame)
        pos += frame_len
    if pos < n:
        desync = True
    if len(frames) != len(expected_cmds):
        return False, True
    all_ok = all(_is_write_ack_ok(frame, cmd) for frame, cmd in zip(frames, expected_cmds))
    return all_ok, desync


class CH9329Controller(HIDBackend):
    """Single-lock serial CH9329 HID controller over /dev/ttyUSB0."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.port = settings.serial_port
        self.baud = settings.serial_baud
        self._io_lock = threading.RLock()
        self._serial: Any = None

    def _is_fd_alive(self, ser: Any) -> bool:
        try:
            fd = ser.fileno()
            return os.fstat(fd).st_nlink > 0
        except Exception:
            return False

    def _ensure_open_locked(self) -> Any:
        import serial  # type: ignore

        if self._serial is not None and getattr(self._serial, "is_open", False):
            if self._is_fd_alive(self._serial):
                return self._serial
            self._close_locked()
        try:
            self._serial = serial.Serial(self.port, self.baud, timeout=0.4)
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise HIDTransportError(f"Failed to open CH9329 port {self.port}: {exc}") from exc
        return self._serial

    def _close_locked(self) -> None:
        if self._serial is not None:
            try:
                self._serial.close()
            except Exception:
                pass
            self._serial = None

    def _close_transport(self) -> None:
        with self._io_lock:
            self._close_locked()

    def _send_frame(self, frame: bytes, expect_reply_len: int = 7) -> bytes:
        with self._io_lock:
            try:
                ser = self._ensure_open_locked()
                if getattr(ser, "in_waiting", 0) > 0:
                    ser.reset_input_buffer()
                ser.write(frame)
                ser.flush()
                resp = ser.read(expect_reply_len)
                self._last_error = None
                return resp
            except HIDTransportError:
                raise
            except Exception as exc:
                self._last_error = f"{type(exc).__name__}: {exc}"
                self._close_locked()
                raise HIDTransportError(f"CH9329 serial I/O error: {exc}") from exc

    def _send_frames_burst(
        self,
        frames: list[bytes],
        expect_reply_len: int = 7,
        pacing_s: float = 0.0145,
        window: int = 4,
    ) -> tuple[int, bool, bool]:
        """Full-duplex pipelined UART TX with 57 AB header-resync ACK parsing."""
        if not frames:
            return 0, True, False
        sent = 0
        ack_ok = True
        interrupted = False
        pending_cmds: list[int] = []

        with self._io_lock:
            try:
                ser = self._ensure_open_locked()
                if getattr(ser, "in_waiting", 0) > 0:
                    ser.reset_input_buffer()

                def _drain(count: int) -> bool:
                    nonlocal pending_cmds
                    if count <= 0:
                        return True
                    cmds = pending_cmds[:count]
                    pending_cmds = pending_cmds[count:]
                    expected = expect_reply_len * count
                    raw = ser.read(expected)
                    ok_all, desync = _parse_ch9329_acks(raw, cmds)
                    if desync:
                        try:
                            if getattr(ser, "in_waiting", 0) > 0:
                                ser.reset_input_buffer()
                        except Exception:
                            pass
                    return ok_all

                for f in frames:
                    if self._estop_event.is_set():
                        interrupted = True
                        break
                    ser.write(f)
                    ser.flush()
                    pending_cmds.append(f[3] if len(f) >= 4 else 0)
                    sent += 1
                    if len(pending_cmds) >= max(1, int(window)):
                        ack_ok = _drain(len(pending_cmds)) and ack_ok
                    elif pacing_s > 0.0:
                        if self._estop_event.wait(timeout=pacing_s):
                            interrupted = True
                            break

                if pending_cmds:
                    ack_ok = _drain(len(pending_cmds)) and ack_ok
                self._last_error = None
                return sent, ack_ok, interrupted
            except HIDTransportError:
                raise
            except Exception as exc:
                self._last_error = f"{type(exc).__name__}: {exc}"
                self._close_locked()
                raise HIDTransportError(f"CH9329 burst serial I/O error: {exc}") from exc

    def probe_status(self) -> dict[str, Any]:
        exists = Path(self.port).exists()
        result: dict[str, Any] = {
            "port": self.port,
            "port_exists": exists,
            "online": False,
            "usb_connected": False,
            "chip_version": None,
            "leds": None,
            "error": None,
        }
        if not exists:
            self._close_transport()
            return result
        try:
            resp = self._send_frame(build_ch9329_frame(CMD_GET_INFO, b""), expect_reply_len=14)
            if len(resp) >= 8 and resp[:2] == HEADER and resp[3] == 0x81:
                led_byte = resp[7]
                result.update(
                    {
                        "online": True,
                        "chip_version": f"0x{resp[5]:02x}",
                        "usb_connected": bool(resp[6]),
                        "leds": {
                            "num_lock": bool(led_byte & 0x01),
                            "caps_lock": bool(led_byte & 0x02),
                            "scroll_lock": bool(led_byte & 0x04),
                        },
                    }
                )
            else:
                result["error"] = f"unexpected_resp:{resp.hex()}"
        except Exception as exc:
            result["error"] = f"{type(exc).__name__}: {exc}"
        return result


class MockHIDController(HIDBackend):
    """In-memory CH9329 mock for unit tests (never touches /dev/ttyUSB0)."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.sent_frames: list[bytes] = []
        self.online = True
        self.usb_connected = True
        self.chip_version = "0x38"
        self.caps_lock = False

    def _send_frame(self, frame: bytes, expect_reply_len: int = 7) -> bytes:
        self.sent_frames.append(frame)
        cmd = frame[3] if len(frame) >= 4 else 0
        if cmd == CMD_SEND_KB_GENERAL and len(frame) >= 13 and frame[7] == KEY_CODES["capslock"]:
            self.caps_lock = not self.caps_lock
        if cmd == CMD_GET_INFO:
            led_byte = 0x02 if self.caps_lock else 0x00
            return build_ch9329_frame(0x81, bytes([0x38, 0x01, led_byte, 0, 0, 0, 0, 0]))
        return build_ch9329_frame((cmd | 0x80) & 0xFF, b"\x00")

    def probe_status(self) -> dict[str, Any]:
        return {
            "port": self.settings.serial_port,
            "port_exists": self.online,
            "online": self.online,
            "usb_connected": self.usb_connected,
            "chip_version": self.chip_version,
            "leds": {"num_lock": False, "caps_lock": self.caps_lock, "scroll_lock": False},
            "error": None,
        }

    def _close_transport(self) -> None:
        pass
