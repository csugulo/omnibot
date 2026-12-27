"""Pure unit tests for CH9329 HID framing, US keymap, motion splitting, and L2 risk detection."""

from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path

from omnibot_device.config import Settings
from omnibot_device.hid import (
    ASCII_TO_HID,
    CMD_SEND_KB_GENERAL,
    CMD_SEND_MS_ABS,
    CMD_SEND_MS_REL,
    MockHIDController,
    _is_write_ack_ok,
    _parse_ch9329_acks,
    build_ch9329_frame,
    build_kb_frame,
    build_kb_release_frame,
    build_mouse_abs_frame,
    build_mouse_rel_frame,
    detect_l2_risk,
    parse_keys_and_modifiers,
    parse_spam_keys,
    split_rel_motion,
)


class TestHIDProtocol(unittest.TestCase):
    def test_kb_frames_match_ch9329_spec_checksums(self) -> None:
        # Press Del (0x4C) -> exact frame from technical design doc
        del_frame = build_kb_frame(0x00, [0x4C])
        self.assertEqual(
            del_frame,
            bytes.fromhex("57 AB 00 02 08 00 00 4C 00 00 00 00 00 58"),
        )
        # Release all keys
        rel_frame = build_kb_release_frame()
        self.assertEqual(
            rel_frame,
            bytes.fromhex("57 AB 00 02 08 00 00 00 00 00 00 00 00 0C"),
        )
        self.assertEqual(del_frame[3], CMD_SEND_KB_GENERAL)

    def test_mouse_rel_and_split_motion(self) -> None:
        chunks = split_rel_motion(300, -200)
        self.assertEqual(sum(x for x, _ in chunks), 300)
        self.assertEqual(sum(y for _, y in chunks), -200)
        for sx, sy in chunks:
            self.assertTrue(-127 <= sx <= 127)
            self.assertTrue(-127 <= sy <= 127)
        self.assertEqual(split_rel_motion(0, 0), [(0, 0)])

        f = build_mouse_rel_frame(-10, 20, buttons=0x01, wheel=-1)
        self.assertEqual(len(f), 11)
        self.assertEqual(f[5], 0x01)  # relative sub-command
        self.assertEqual(f[6], 0x01)  # left button
        self.assertEqual(f[7], (-10) & 0xFF)
        self.assertEqual(f[8], 20)
        self.assertEqual(f[9], (-1) & 0xFF)
        self.assertEqual(f[-1], sum(f[:-1]) & 0xFF)

    def test_mouse_abs_frame_encoding(self) -> None:
        f = build_mouse_abs_frame(0.5, 0.25, buttons=0x00, wheel=0)
        self.assertEqual(len(f), 13)
        self.assertEqual(f[3], CMD_SEND_MS_ABS)
        self.assertEqual(f[5], 0x02)  # absolute sub-command
        x = f[7] | (f[8] << 8)
        y = f[9] | (f[10] << 8)
        self.assertEqual(x, round(0.5 * 4095))
        self.assertEqual(y, round(0.25 * 4095))
        self.assertEqual(f[-1], sum(f[:-1]) & 0xFF)

    def test_ascii_keymap_and_parse(self) -> None:
        self.assertEqual(ASCII_TO_HID["a"], (0x00, 0x04))
        self.assertEqual(ASCII_TO_HID["A"], (0x02, 0x04))
        self.assertEqual(ASCII_TO_HID["!"], (0x02, 0x1E))
        self.assertEqual(ASCII_TO_HID["0"], (0x00, 0x27))
        self.assertEqual(ASCII_TO_HID[" "], (0x00, 0x2C))
        self.assertEqual(ASCII_TO_HID["\n"], (0x00, 0x28))
        self.assertNotIn("中", ASCII_TO_HID)

        mod_mask, keycodes, norm_keys, norm_mods = parse_keys_and_modifiers(["r"], ["win"])
        self.assertEqual(mod_mask, 0x08)
        self.assertEqual(keycodes, [0x15])
        self.assertEqual(norm_keys, ["r"])
        self.assertEqual(norm_mods, ["lwin"])

        # Common aliases (left_gui, equal, minus, spacebar, caps_lock)
        m2, kc2, nk2, nm2 = parse_keys_and_modifiers(["equal", "minus", "spacebar", "caps_lock"], ["left_gui"])
        self.assertEqual(m2, 0x08)
        self.assertEqual(nm2, ["lwin"])
        self.assertEqual(set(nk2), {"=", "-", "space", "capslock"})
        self.assertEqual(len(kc2), 4)

        with self.assertRaises(ValueError):
            parse_keys_and_modifiers(["nonexistent_key"])

    def test_auto_caps_lock_off(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = Settings(data_dir=Path(td), auth_key="k").ensure_initialized()
            hid = MockHIDController(cfg)
            hid.caps_lock = True
            # Digit-only PIN must NOT toggle CapsLock
            r_pin = hid.type_text("1234", interval_ms=0, ensure_caps_lock_off=True)
            self.assertFalse(r_pin["auto_capslock_toggled"])
            self.assertTrue(hid.caps_lock)
            # Alphabetic text automatically turns CapsLock OFF
            r_txt = hid.type_text("powershell", interval_ms=0, ensure_caps_lock_off=True)
            self.assertTrue(r_txt["auto_capslock_toggled"])
            self.assertFalse(hid.caps_lock)

    def test_l2_risk_detection(self) -> None:
        self.assertIsNotNone(detect_l2_risk(["f10"], []))
        self.assertIsNotNone(detect_l2_risk(["delete"], ["lalt", "lctrl"]))
        self.assertIsNotNone(detect_l2_risk(["f4"], ["lalt"]))
        self.assertIsNone(detect_l2_risk(["r"], ["lwin"]))
        self.assertIsNone(detect_l2_risk(["enter"], []))
        self.assertIsNone(detect_l2_risk(["esc"], []))
        self.assertIsNone(detect_l2_risk(["up"], []))

    def test_spam_keys_alternating_and_allowlist(self) -> None:
        self.assertEqual(parse_spam_keys(["F2", "del"]), [("f2", 0x3B), ("delete", 0x4C)])
        for bad in (["f10"], ["enter"], ["ctrl"], ["a"], []):
            with self.assertRaises(ValueError):
                parse_spam_keys(bad)

        with tempfile.TemporaryDirectory() as td:
            cfg = Settings(data_dir=Path(td), auth_key="k").ensure_initialized()
            hid = MockHIDController(cfg)
            res = hid.spam_keys(["f2", "delete"], duration_ms=500, hold_ms=15, interval_ms=20)
            self.assertTrue(res["ok"])
            self.assertEqual(res["stop_reason"], "duration_elapsed")
            self.assertGreaterEqual(res["beats_sent"], 4)
            self.assertEqual(res["ack_ok_count"], res["beats_sent"])

            # Verify strictly single-key alternating down/up frames (never F2+Del chord in same frame)
            kb_down_codes = []
            for f in hid.sent_frames:
                if f[3] == CMD_SEND_KB_GENERAL:
                    payload = f[5:13]
                    pressed = [b for b in payload[2:8] if b != 0]
                    self.assertLessEqual(len(pressed), 1)
                    if pressed:
                        kb_down_codes.append(pressed[0])
            self.assertGreaterEqual(len(kb_down_codes), 4)
            for i, code in enumerate(kb_down_codes):
                self.assertEqual(code, 0x3B if i % 2 == 0 else 0x4C)

    def test_type_text_fast_rollover_and_release_boundaries(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = Settings(data_dir=Path(td), auth_key="k").ensure_initialized()
            hid = MockHIDController(cfg)
            # Mix distinct lowercase, repeated chars ('ll'), Shift transition ('A'), and Enter
            res = hid.type_text("allA", interval_ms=0, press_enter=True, fast_rollover=True)
            self.assertTrue(res["ok"])
            self.assertEqual(res["typed_events"], 5)

            events = []
            for f in hid.sent_frames:
                if f[3] == CMD_SEND_KB_GENERAL:
                    payload = f[5:13]
                    events.append((payload[0], payload[2]))

            # Expect: a down -> l down -> release -> l down -> release -> A(shift) down -> release -> Enter down -> release
            # (a -> l uses rollover; l -> l releases; l -> A releases; A -> Enter releases; final Enter releases)
            self.assertEqual(
                events,
                [
                    (0x00, 0x04),  # a
                    (0x00, 0x0F),  # l (rollover from a)
                    (0x00, 0x00),  # release before repeat l
                    (0x00, 0x0F),  # l
                    (0x00, 0x00),  # release before Shift+A
                    (0x02, 0x04),  # A
                    (0x00, 0x00),  # release before Enter
                    (0x00, 0x28),  # Enter
                    (0x00, 0x00),  # final release
                ],
            )
            self.assertFalse(hid._keys_held)

            # Verify >512 char payloads (up to 2048) work cleanly over pipelined burst path
            long_text = "abc123; " * 80  # 640 chars
            r_long = hid.type_text(long_text, interval_ms=0, press_enter=True, fast_rollover=True)
            self.assertTrue(r_long["ok"])
            self.assertEqual(r_long["chars"], 640)
            self.assertEqual(r_long["typed_events"], 641)
            self.assertFalse(hid._keys_held)

    def test_mouse_drag_watchdog_and_mouse_abs_estop_flag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = Settings(data_dir=Path(td), auth_key="k").ensure_initialized()
            hid = MockHIDController(cfg)
            # Holding mouse button for drag must arm watchdog
            r_hold = hid.mouse_rel(dx=40, dy=0, buttons=["left"])
            self.assertTrue(r_hold["ok"])
            self.assertTrue(hid._keys_held)
            self.assertIsNotNone(hid._watchdog_timer)

            # Releasing buttons disarms watchdog cleanly
            r_rel = hid.mouse_rel(dx=10, dy=0, buttons=[])
            self.assertTrue(r_rel["ok"])
            self.assertFalse(hid._keys_held)
            self.assertIsNone(hid._watchdog_timer)

            # mouse_abs drag arms watchdog and exposes interrupted_by_estop
            r_abs = hid.mouse_abs(0.3, 0.4, buttons=["left"])
            self.assertTrue(r_abs["ok"])
            self.assertFalse(r_abs["interrupted_by_estop"])
            self.assertTrue(hid._keys_held)
            hid.release_all(bypass_estop=True)
            self.assertFalse(hid._keys_held)

    def test_ack_checksum_and_burst_header_resync(self) -> None:
        good_kb = build_ch9329_frame(CMD_SEND_KB_GENERAL | 0x80, b"\x00")
        good_ms = build_ch9329_frame(CMD_SEND_MS_REL | 0x80, b"\x00")
        self.assertTrue(_is_write_ack_ok(good_kb, CMD_SEND_KB_GENERAL))
        # Corrupt checksum byte -> must reject
        bad_chk = good_kb[:-1] + bytes([(good_kb[-1] ^ 0xFF) & 0xFF])
        self.assertFalse(_is_write_ack_ok(bad_chk, CMD_SEND_KB_GENERAL))

        # Clean multi-ACK buffer -> ok=True, desync=False
        ok_clean, desync_clean = _parse_ch9329_acks(good_kb + good_ms, [CMD_SEND_KB_GENERAL, CMD_SEND_MS_REL])
        self.assertTrue(ok_clean)
        self.assertFalse(desync_clean)

        # Leading garbage byte before valid frames -> resyncs to 57 AB cleanly, flags desync=True
        ok_noisy, desync_noisy = _parse_ch9329_acks(b"\x99\x00" + good_kb + good_ms, [CMD_SEND_KB_GENERAL, CMD_SEND_MS_REL])
        self.assertTrue(ok_noisy)
        self.assertTrue(desync_noisy)

        # Missing frame -> ok=False, desync=True
        ok_short, desync_short = _parse_ch9329_acks(good_kb[:4] + good_ms, [CMD_SEND_KB_GENERAL, CMD_SEND_MS_REL])
        self.assertFalse(ok_short)
        self.assertTrue(desync_short)

    def test_audit_log_size_rotation_and_op_lock_serialization(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = Settings(
                data_dir=Path(td),
                auth_key="k",
                hid_audit_max_bytes=1024,
                hid_audit_backups=2,
            ).ensure_initialized()
            hid = MockHIDController(cfg)
            for i in range(40):
                hid._append_audit("test_evt", {"i": i, "pad": "x" * 60})
            self.assertTrue((Path(td) / "hid_audit.jsonl").exists())
            self.assertTrue((Path(td) / "hid_audit.jsonl.1").exists())
            self.assertTrue((Path(td) / "hid_audit.jsonl.2").exists())
            self.assertFalse((Path(td) / "hid_audit.jsonl.3").exists())

            # Concurrent press_keys must not interleave down/up frames across threads
            hid.sent_frames.clear()
            t1 = threading.Thread(target=hid.press_keys, kwargs={"keys": ["a"], "hold_ms": 40})
            t2 = threading.Thread(target=hid.press_keys, kwargs={"keys": ["b"], "hold_ms": 40})
            t1.start()
            t2.start()
            t1.join(timeout=2.0)
            t2.join(timeout=2.0)
            kb_codes = [f[7] for f in hid.sent_frames if f[3] == CMD_SEND_KB_GENERAL]
            # Strictly paired [key1, 0, key2, 0] — never [key1, key2, 0, 0]
            self.assertEqual(len(kb_codes), 4)
            self.assertEqual(kb_codes[1], 0x00)
            self.assertEqual(kb_codes[3], 0x00)
            self.assertEqual({kb_codes[0], kb_codes[2]}, {0x04, 0x05})


if __name__ == "__main__":
    unittest.main()
