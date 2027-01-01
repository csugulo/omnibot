"""API and auth unit tests for omnibot-daemon using MockCameraManager and stub PowerMonitor."""

from __future__ import annotations

import base64
import logging
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

from omnibot_device import __version__
from omnibot_device.app import COOKIE_NAME, RedactTokenLogFilter, create_app
from omnibot_device.camera import MockCameraManager, _stream_array_to_bgr
from omnibot_device.config import Settings
from omnibot_device.hid import HIDTransportError, MockHIDController
from omnibot_device.power import PowerMonitor


class StubPowerMonitor(PowerMonitor):
    def read_ups_status(self):
        return {
            "online": True,
            "ina219_addr": "0x43",
            "mcu_addr": "0x2d",
            "mcu_online": True,
            "state": "discharging",
            "bus_v": 4.12,
            "shunt_mv": 8.5,
            "current_a": 0.85,
            "power_w": 3.5,
            "ocv_est_v": 4.158,
            "battery_pct": 96.5,
            "low_battery_warn": False,
            "error": None,
        }

    def read_pi_thermals(self):
        return {"soc_temp_c": 42.5, "throttled": "0x0", "undervoltage_now": False}

    def probe_hid_readonly(self):
        return {
            "port": "/dev/ttyUSB0",
            "port_exists": True,
            "online": True,
            "usb_connected": True,
            "chip_version": "0x38",
            "mode": "readonly_probe_stage2",
            "error": None,
        }

    def read_network_info(self):
        return {"hostname": "raspi", "mdns": "raspi.local", "ips": ["192.0.2.10"], "wifi_ssid": "TestWiFi"}


class TestDaemonAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.settings = Settings(
            data_dir=Path(self._td.name),
            auth_key="test-secret-key-12345",
            camera_rotate=180,
            debug_no_auth=False,
        ).ensure_initialized()
        self.cam = MockCameraManager(self.settings)
        self.hid = MockHIDController(self.settings)
        self.app = create_app(
            settings=self.settings,
            camera=self.cam,
            power=StubPowerMonitor(),
            hid=self.hid,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self._td.cleanup()

    def test_auth_header_url_and_cookie(self) -> None:
        # Unauthenticated -> 401
        self.assertEqual(self.client.get("/v1/health").status_code, 401)
        self.assertEqual(self.client.get("/debug/status").status_code, 401)
        self.assertEqual(self.client.get("/v1/health?token=wrong").status_code, 401)

        # Bearer header -> 200
        r_hdr = self.client.get(
            "/v1/health",
            headers={"Authorization": f"Bearer {self.settings.auth_key}"},
        )
        self.assertEqual(r_hdr.status_code, 200)
        body = r_hdr.json()
        self.assertEqual(body["ups"]["battery_pct"], 96.5)
        self.assertTrue(body["hid"]["usb_connected"])

        # URL query token -> 200 (also for /v1/*)
        r_url = self.client.get(f"/v1/health?token={self.settings.auth_key}")
        self.assertEqual(r_url.status_code, 200)

        # Debug login flow sets HttpOnly cookie
        r_page_unauth = self.client.get("/debug")
        self.assertEqual(r_page_unauth.status_code, 200)
        self.assertIn("请输入设备 AuthKey", r_page_unauth.text)

        self.assertEqual(self.client.post("/debug/login", json={"token": "bad"}).status_code, 401)
        r_login = self.client.post("/debug/login", json={"token": self.settings.auth_key})
        self.assertEqual(r_login.status_code, 200)
        self.assertIn(COOKIE_NAME, r_login.cookies)
        set_cookie = r_login.headers.get("set-cookie", "").lower()
        self.assertIn("httponly", set_cookie)

        # Subsequent cookie-auth request works without header or query token
        self.assertEqual(self.client.get("/debug/status").status_code, 200)
        self.assertEqual(self.client.get("/v1/health").status_code, 200)

        # Logout clears cookie
        self.client.post("/debug/logout")
        self.assertEqual(self.client.get("/debug/status").status_code, 401)

    def test_vision_pipeline_end_to_end(self) -> None:
        hdr = {"Authorization": f"Bearer {self.settings.auth_key}"}

        # Manual calibrate
        r_cal = self.client.post(
            "/v1/vision/calibrate",
            headers=hdr,
            json={"mode": "manual", "corners": [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]},
        )
        self.assertEqual(r_cal.status_code, 200)
        self.assertTrue(r_cal.json()["ok"])

        # Auto calibrate detects synthetic bright screen
        r_auto = self.client.post("/v1/vision/calibrate", headers=hdr, json={"mode": "auto"})
        self.assertEqual(r_auto.status_code, 200)
        self.assertEqual(r_auto.json()["calibration"]["source"], "auto")

        # Capture rectified highres frame
        r_cap = self.client.post(
            "/v1/vision/capture",
            headers=hdr,
            json={"rectify": True, "highres": True, "max_width": 960},
        )
        self.assertEqual(r_cap.status_code, 200)
        cap = r_cap.json()
        self.assertTrue(cap["rectified"])
        fid = cap["frame_id"]
        raw_jpg = base64.b64decode(cap["image_b64"])
        self.assertTrue(raw_jpg.startswith(b"\xff\xd8"))

        # ROI zoom from cached frame_id
        r_zoom = self.client.post(
            "/v1/vision/zoom",
            headers=hdr,
            json={"frame_id": fid, "x": 0.2, "y": 0.2, "w": 0.4, "h": 0.3},
        )
        self.assertEqual(r_zoom.status_code, 200)
        self.assertTrue(base64.b64decode(r_zoom.json()["image_b64"]).startswith(b"\xff\xd8"))

        # Unknown frame_id -> 404
        self.assertEqual(
            self.client.post(
                "/v1/vision/zoom",
                headers=hdr,
                json={"frame_id": "nonexistent", "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
            ).status_code,
            404,
        )

        # wait_stable on static mock screen returns stable=True
        r_ws = self.client.post(
            "/v1/vision/wait_stable",
            headers=hdr,
            json={"timeout_ms": 1000, "poll_interval_ms": 50, "stable_frames_required": 2},
        )
        self.assertEqual(r_ws.status_code, 200)
        self.assertTrue(r_ws.json()["stable"])

        # Debug endpoints + dynamic camera parameter tuning
        self.assertEqual(self.client.post("/debug/config", headers=hdr, json={"rotate": 0, "grid": False}).status_code, 200)
        self.assertEqual(self.client.post("/debug/config", headers=hdr, json={"rotate": 45}).status_code, 400)
        r_cfg = self.client.post(
            "/debug/config",
            headers=hdr,
            json={
                "preview_size": [1920, 1080],
                "still_size": [2304, 1296],
                "preview_fps": 15,
                "preview_quality": 75,
                "af_mode": "manual",
                "af_range": "macro",
                "lens_position": 3.2,
            },
        )
        self.assertEqual(r_cfg.status_code, 200)
        cfg_data = r_cfg.json()
        self.assertEqual(cfg_data["preview_size"], [1920, 1080])
        self.assertEqual(cfg_data["still_size"], [2304, 1296])
        self.assertEqual(cfg_data["target_fps"], 15)
        self.assertEqual(cfg_data["preview_quality"], 75)
        self.assertEqual(cfg_data["af_mode"], "manual")
        self.assertEqual(cfg_data["af_range"], "macro")
        self.assertAlmostEqual(cfg_data["manual_lens_position"], 3.2, places=2)
        self.assertEqual(self.client.post("/debug/config", headers=hdr, json={"preview_size": [800, 600]}).status_code, 400)
        self.assertEqual(self.client.post("/debug/config", headers=hdr, json={"preview_fps": 121}).status_code, 422)
        self.assertEqual(self.client.post("/debug/config", headers=hdr, json={"af_mode": "invalid"}).status_code, 400)

        # Full-FOV sensor-mode dynamic FPS caps: 1280x720 -> <=56, 1920x1080 -> <=30
        r_56 = self.client.post("/debug/config", headers=hdr, json={"preview_size": [1280, 720], "preview_fps": 56})
        self.assertEqual(r_56.status_code, 200)
        self.assertEqual(r_56.json()["target_fps"], 56)
        self.assertEqual(r_56.json()["max_fps"], 56)

        # Switching to 1920x1080 without preview_fps clamps 56 -> 30
        r_clamp = self.client.post("/debug/config", headers=hdr, json={"preview_size": [1920, 1080]})
        self.assertEqual(r_clamp.status_code, 200)
        self.assertEqual(r_clamp.json()["target_fps"], 30)
        self.assertEqual(r_clamp.json()["max_fps"], 30)

        # Explicitly asking for 45 fps at 1920x1080 -> 400
        self.assertEqual(
            self.client.post("/debug/config", headers=hdr, json={"preview_size": [1920, 1080], "preview_fps": 45}).status_code,
            400,
        )

        # Tap-to-Focus with {x, y}, then empty body resets full-frame AF
        r_tap = self.client.post("/debug/af", headers=hdr, json={"x": 0.72, "y": 0.35})
        self.assertEqual(r_tap.status_code, 200)
        self.assertEqual(r_tap.json()["af_window_norm"], [0.72, 0.35])
        self.assertEqual(r_tap.json()["af_engine"], "smart_roi")

        r_full = self.client.post("/debug/af", headers=hdr)
        self.assertEqual(r_full.status_code, 200)
        self.assertIsNone(r_full.json()["af_window_norm"])

        # Formal /v1/vision/focus API: point auto, manual lock, continuous, status, validation
        r_f_pt = self.client.post("/v1/vision/focus", headers=hdr, json={"action": "auto", "x": 0.62, "y": 0.25})
        self.assertEqual(r_f_pt.status_code, 200)
        self.assertTrue(r_f_pt.json()["ok"])
        self.assertEqual(r_f_pt.json()["af_window_norm"], [0.62, 0.25])

        r_f_man = self.client.post(
            "/v1/vision/focus", headers=hdr, json={"action": "manual", "lens_position": 2.75, "persist": True}
        )
        self.assertEqual(r_f_man.status_code, 200)
        self.assertAlmostEqual(r_f_man.json()["lens_position"], 2.75, places=2)
        self.assertEqual(r_f_man.json()["af_mode"], "manual")

        self.assertEqual(
            self.client.post("/v1/vision/focus", headers=hdr, json={"action": "manual"}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/v1/vision/focus", headers=hdr, json={"action": "status"}).status_code,
            200,
        )

        # Clear calibration endpoint restores full physical view
        r_del = self.client.delete("/v1/vision/calibration", headers=hdr)
        self.assertEqual(r_del.status_code, 200)
        self.assertFalse(r_del.json()["calibrated"])
        self.assertFalse(self.client.get("/v1/vision/calibration", headers=hdr).json()["calibrated"])

        r_snap = self.client.get(f"/debug/snapshot.jpg?token={self.settings.auth_key}")
        self.assertEqual(r_snap.status_code, 200)
        self.assertTrue(r_snap.content.startswith(b"\xff\xd8"))

    def test_auto_calibrate_does_not_double_rotate(self) -> None:
        hdr = {"Authorization": f"Bearer {self.settings.auth_key}"}
        # Asymmetric bright screen in top-left quadrant of 1280x720 source frame
        asym = np.full((720, 1280, 3), 24, dtype=np.uint8)
        cv2.rectangle(asym, (80, 60), (680, 420), (240, 240, 240), -1)
        self.cam._base_img = asym

        # Default rotate=180 -> single rotation puts rectangle in bottom-right quadrant
        r_180 = self.client.post("/v1/vision/calibrate", headers=hdr, json={"mode": "auto"})
        self.assertEqual(r_180.status_code, 200)
        corners_180 = r_180.json()["calibration"]["corners_norm"]
        cx_180 = sum(p[0] for p in corners_180) / 4.0
        cy_180 = sum(p[1] for p in corners_180) / 4.0
        self.assertGreater(cx_180, 0.6)
        self.assertGreater(cy_180, 0.55)

        # rotate=90 (CW) -> 720x1280 frame: x_new=(720-y)/720 in [0.417, 0.917], y_new=x/1280 in [0.0625, 0.531]
        self.assertEqual(self.client.post("/debug/config", headers=hdr, json={"rotate": 90}).status_code, 200)
        r_90 = self.client.post("/v1/vision/calibrate", headers=hdr, json={"mode": "auto"})
        self.assertEqual(r_90.status_code, 200)
        corners_90 = r_90.json()["calibration"]["corners_norm"]
        cx_90 = sum(p[0] for p in corners_90) / 4.0
        cy_90 = sum(p[1] for p in corners_90) / 4.0
        self.assertGreater(cx_90, 0.55)
        self.assertLess(cy_90, 0.4)

    def test_stream_array_to_bgr_yuv420_and_rgb888(self) -> None:
        # 2D I420 YUV420 without stride padding
        i420 = np.full((720 * 3 // 2, 1280), 128, dtype=np.uint8)
        bgr = _stream_array_to_bgr(i420, is_yuv420=True, target_width=1280)
        self.assertEqual(bgr.shape, (720, 1280, 3))
        self.assertEqual(bgr.dtype, np.uint8)

        # 2D I420 YUV420 with stride padding (1344 > 1280)
        i420_padded = np.full((720 * 3 // 2, 1344), 128, dtype=np.uint8)
        bgr_cropped = _stream_array_to_bgr(i420_padded, is_yuv420=True, target_width=1280)
        self.assertEqual(bgr_cropped.shape, (720, 1280, 3))
        self.assertEqual(bgr_cropped.dtype, np.uint8)

        # 3-channel Picamera2 RGB888 is already BGR-ordered; must not swap R/B
        sample = np.zeros((4, 4, 3), dtype=np.uint8)
        sample[..., 0] = 10
        sample[..., 1] = 20
        sample[..., 2] = 30
        out = _stream_array_to_bgr(sample, is_yuv420=False)
        self.assertEqual(tuple(int(v) for v in out[0, 0]), (10, 20, 30))

    def test_camera_config_persistence_and_env_precedence(self) -> None:
        env_keys = (
            "OMNIBOT_DATA_DIR",
            "OMNIBOT_AUTH_KEY",
            "OMNIBOT_CAMERA_ROTATE",
            "OMNIBOT_PREVIEW_FPS",
        )
        backup = {k: os.environ.get(k) for k in env_keys}
        try:
            with tempfile.TemporaryDirectory() as td:
                os.environ["OMNIBOT_DATA_DIR"] = td
                os.environ["OMNIBOT_AUTH_KEY"] = "persist-test-key"
                os.environ.pop("OMNIBOT_CAMERA_ROTATE", None)
                os.environ.pop("OMNIBOT_PREVIEW_FPS", None)
                hdr = {"Authorization": "Bearer persist-test-key"}

                # 1. Clean start uses neutral defaults (rotate=0, 1920x1080 @ 30fps)
                s1 = Settings.from_env()
                with TestClient(
                    create_app(settings=s1, camera=MockCameraManager(s1), power=StubPowerMonitor(), hid=MockHIDController(s1))
                ) as c1:
                    st1 = c1.get("/debug/status", headers=hdr).json()["camera"]
                    self.assertEqual(st1["rotate"], 0)
                    self.assertEqual(st1["rotate_source"], "default")
                    self.assertFalse(st1["rotate_locked_by_env"])
                    self.assertEqual(st1["preview_size"], [1920, 1080])
                    self.assertEqual(st1["target_fps"], 30)

                    r = c1.post(
                        "/debug/config",
                        headers=hdr,
                        json={
                            "rotate": 180,
                            "preview_size": [1280, 720],
                            "preview_fps": 45,
                            "af_mode": "manual",
                            "lens_position": 3.5,
                        },
                    )
                    self.assertEqual(r.status_code, 200)
                self.assertTrue((Path(td) / "camera_config.json").exists())

                # 2. Restart with empty env restores persisted config
                s2 = Settings.from_env()
                with TestClient(
                    create_app(settings=s2, camera=MockCameraManager(s2), power=StubPowerMonitor(), hid=MockHIDController(s2))
                ) as c2:
                    st2 = c2.get("/debug/status", headers=hdr).json()["camera"]
                    self.assertEqual(st2["rotate"], 180)
                    self.assertEqual(st2["rotate_source"], "persisted")
                    self.assertFalse(st2["rotate_locked_by_env"])
                    self.assertEqual(st2["preview_size"], [1280, 720])
                    self.assertEqual(st2["target_fps"], 45)
                    self.assertEqual(st2["af_mode"], "manual")
                    self.assertAlmostEqual(st2["manual_lens_position"], 3.5, places=2)

                # 2b. Legacy persisted 2304x1296 @ 56fps auto-migrates to full-FOV 1920x1080 @ 30fps
                (Path(td) / "camera_config.json").write_text(
                    '{"rotate": 180, "preview_size": [2304, 1296], "preview_fps": 56}\n',
                    encoding="utf-8",
                )
                s2b = Settings.from_env()
                cam_mig = MockCameraManager(s2b)
                self.assertEqual(cam_mig.preview_size, (1920, 1080))
                self.assertEqual(cam_mig.preview_fps, 30)

                # 3. Explicit non-empty env overrides persisted rotate
                os.environ["OMNIBOT_CAMERA_ROTATE"] = "90"
                s3 = Settings.from_env()
                with TestClient(
                    create_app(settings=s3, camera=MockCameraManager(s3), power=StubPowerMonitor(), hid=MockHIDController(s3))
                ) as c3:
                    st3 = c3.get("/debug/status", headers=hdr).json()["camera"]
                    self.assertEqual(st3["rotate"], 90)
                    self.assertEqual(st3["rotate_source"], "env")
                    self.assertTrue(st3["rotate_locked_by_env"])
        finally:
            for k, v in backup.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_calibration_rotate_mismatch_flag(self) -> None:
        hdr = {"Authorization": f"Bearer {self.settings.auth_key}"}
        # setUp uses camera_rotate=180
        r_cal = self.client.post(
            "/v1/vision/calibrate",
            headers=hdr,
            json={"mode": "manual", "corners": [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]},
        )
        self.assertEqual(r_cal.status_code, 200)
        self.assertFalse(self.client.get("/debug/status", headers=hdr).json()["camera"]["calibration_rotate_mismatch"])

        self.assertEqual(self.client.post("/debug/config", headers=hdr, json={"rotate": 0}).status_code, 200)
        self.assertTrue(self.client.get("/debug/status", headers=hdr).json()["camera"]["calibration_rotate_mismatch"])

        self.assertEqual(self.client.delete("/v1/vision/calibration", headers=hdr).status_code, 200)
        self.assertFalse(self.client.get("/debug/status", headers=hdr).json()["camera"]["calibration_rotate_mismatch"])

    def test_hid_routes_l2_confirm_estop_and_501(self) -> None:
        hdr = {"Authorization": f"Bearer {self.settings.auth_key}"}

        # Health reports Stage 3 + active HID
        h = self.client.get("/v1/health", headers=hdr).json()
        self.assertEqual(h["stage"], 3)
        self.assertTrue(h["hid"]["online"])
        self.assertFalse(h["hid"]["estop_active"])

        # L1 keys, type_text, mouse_rel (chunked), mouse_abs, release_all
        self.hid.sent_frames.clear()
        self.assertEqual(self.client.post("/v1/hid/keys", headers=hdr, json={"keys": ["enter"], "hold_ms": 10}).status_code, 200)
        self.assertEqual(
            self.client.post("/v1/hid/type_text", headers=hdr, json={"text": "Hello 123!", "interval_ms": 5}).status_code,
            200,
        )
        # Non-ASCII rejected with 400
        self.assertEqual(
            self.client.post("/v1/hid/type_text", headers=hdr, json={"text": "你好"}).status_code,
            400,
        )
        r_rel = self.client.post("/v1/hid/mouse_rel", headers=hdr, json={"dx": 200, "dy": -150})
        self.assertEqual(r_rel.status_code, 200)
        self.assertEqual(r_rel.json()["chunks"], 2)
        self.assertEqual(
            self.client.post("/v1/hid/mouse_abs", headers=hdr, json={"x": 0.5, "y": 0.5, "click": "left"}).status_code,
            200,
        )
        self.assertEqual(self.client.post("/v1/hid/release_all", headers=hdr).status_code, 200)

        # L2 interception: F10 without token -> 409, zero frames sent
        self.hid.sent_frames.clear()
        r_l2 = self.client.post("/v1/hid/keys", headers=hdr, json={"keys": ["F10"], "hold_ms": 10})
        self.assertEqual(r_l2.status_code, 409)
        self.assertEqual(len(self.hid.sent_frames), 0)
        tok = r_l2.json()["detail"]["confirm_token"]
        self.assertTrue(tok)

        # Tampered action with F10 token -> 409, zero frames sent
        r_tamper = self.client.post(
            "/v1/hid/keys",
            headers=hdr,
            json={"modifiers": ["alt"], "keys": ["f4"], "hold_ms": 10, "confirm_token": tok},
        )
        self.assertEqual(r_tamper.status_code, 409)
        self.assertEqual(len(self.hid.sent_frames), 0)

        # Valid F10 with token -> 200, frames sent
        r_ok = self.client.post(
            "/v1/hid/keys",
            headers=hdr,
            json={"keys": ["F10"], "hold_ms": 10, "confirm_token": tok},
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(len(self.hid.sent_frames), 2)

        # Replay same token -> 409 (single-use)
        r_replay = self.client.post(
            "/v1/hid/keys",
            headers=hdr,
            json={"keys": ["F10"], "hold_ms": 10, "confirm_token": tok},
        )
        self.assertEqual(r_replay.status_code, 409)

        # E-STOP locks all HID writes with 423, release_all still works
        r_estop = self.client.post("/v1/system/estop", headers=hdr, json={"reason": "unit_test"})
        self.assertEqual(r_estop.status_code, 200)
        self.assertTrue(r_estop.json()["estop_active"])
        self.assertEqual(self.client.post("/v1/hid/mouse_rel", headers=hdr, json={"dx": 10}).status_code, 423)
        self.assertEqual(self.client.post("/v1/hid/keys", headers=hdr, json={"keys": ["enter"]}).status_code, 423)
        self.assertEqual(self.client.post("/v1/hid/type_text", headers=hdr, json={"text": "a"}).status_code, 423)
        self.assertEqual(self.client.post("/v1/hid/release_all", headers=hdr).status_code, 200)

        # Clear E-STOP unlocks writes
        self.assertEqual(self.client.post("/v1/system/estop/clear", headers=hdr).status_code, 200)
        self.assertEqual(self.client.post("/v1/hid/mouse_rel", headers=hdr, json={"dx": 10}).status_code, 200)

        # Phase 2 reserved placeholders return 501
        self.assertEqual(self.client.post("/v1/audio/speak", headers=hdr, json={"text": "hi"}).status_code, 501)
        self.assertEqual(
            self.client.post("/v1/actuators/arm0/exec", headers=hdr, json={"action": "home"}).status_code,
            501,
        )

        # Audit log created
        audit_file = self.settings.data_dir / "hid_audit.jsonl"
        self.assertTrue(audit_file.exists())
        self.assertGreater(len(audit_file.read_text(encoding="utf-8").splitlines()), 5)

    def test_hid_spam_key_estop_and_visual_early_stop(self) -> None:
        hdr = {"Authorization": f"Bearer {self.settings.auth_key}"}

        # Reject forbidden keys (L2 F10, Enter)
        self.assertEqual(self.client.post("/v1/hid/spam_key", headers=hdr, json={"keys": ["f10"]}).status_code, 400)
        self.assertEqual(self.client.post("/v1/hid/spam_key", headers=hdr, json={"keys": ["enter"]}).status_code, 400)

        # Reject while E-STOP is active
        self.client.post("/v1/system/estop", headers=hdr, json={"reason": "spam_guard"})
        self.assertEqual(
            self.client.post("/v1/hid/spam_key", headers=hdr, json={"keys": ["f2", "delete"]}).status_code,
            423,
        )
        self.client.post("/v1/system/estop/clear", headers=hdr)

        # Normal timed alternating spam with capture_after
        r = self.client.post(
            "/v1/hid/spam_key",
            headers=hdr,
            json={
                "keys": ["f2", "delete"],
                "duration_ms": 500,
                "hold_ms": 15,
                "interval_ms": 25,
                "capture_after": True,
            },
        )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["stop_reason"], "duration_elapsed")
        self.assertGreaterEqual(data["beats_sent"], 4)
        self.assertTrue(base64.b64decode(data["image_b64"]).startswith(b"\xff\xd8"))

        # Mid-spam E-STOP interrupts promptly
        holder: dict[str, object] = {}

        def _run_spam() -> None:
            holder["res"] = self.hid.spam_keys(["f2", "delete"], duration_ms=5000, hold_ms=15, interval_ms=30)

        t0 = time.monotonic()
        th = threading.Thread(target=_run_spam)
        th.start()
        time.sleep(0.15)
        self.hid.estop("mid_spam")
        th.join(timeout=2.0)
        self.assertFalse(th.is_alive())
        self.assertLess(time.monotonic() - t0, 1.5)
        res_estop = holder["res"]
        self.assertEqual(res_estop["stop_reason"], "estop")
        self.assertTrue(res_estop["interrupted_by_estop"])
        self.hid.clear_estop()

        # Visual early-stop: simulate transition to static BIOS screen after 150ms
        orig_img = self.cam._base_img.copy()

        def _swap_to_bios() -> None:
            # Wait past first visual check (0.5s) so baseline frame differs from BIOS screen
            time.sleep(0.75)
            bios = np.full((720, 1280, 3), 20, dtype=np.uint8)
            cv2.rectangle(bios, (100, 100), (1180, 620), (30, 80, 180), -1)
            self.cam._base_img = bios

        swapper = threading.Thread(target=_swap_to_bios)
        swapper.start()
        try:
            r_vs = self.client.post(
                "/v1/hid/spam_key",
                headers=hdr,
                json={
                    "keys": ["f2", "delete"],
                    "duration_ms": 8000,
                    "hold_ms": 15,
                    "interval_ms": 30,
                    "stop_on_stable": True,
                    "min_duration_ms": 500,
                    "diff_threshold": 0.015,
                    "stable_checks": 2,
                },
            )
            self.assertEqual(r_vs.status_code, 200)
            vs = r_vs.json()
            self.assertEqual(vs["stop_reason"], "visual_stable")
            self.assertLess(vs["elapsed_ms"], 5000)
        finally:
            swapper.join(timeout=1.0)
            self.cam._base_img = orig_img

    def test_hid_batch_preflight_l2_and_post_capture(self) -> None:
        hdr = {"Authorization": f"Bearer {self.settings.auth_key}"}

        # Pre-flight L2 rejection: harmless step followed by F10 emits ZERO frames
        self.hid.sent_frames.clear()
        r_l2 = self.client.post(
            "/v1/hid/batch",
            headers=hdr,
            json={
                "steps": [
                    {"op": "mouse_rel", "dx": 50, "dy": 0},
                    {"op": "keys", "keys": ["f10"]},
                ]
            },
        )
        self.assertEqual(r_l2.status_code, 409)
        self.assertEqual(len(self.hid.sent_frames), 0)

        # Multi-step batch executes on-device and returns fast JPEG
        r_ok = self.client.post(
            "/v1/hid/batch",
            headers=hdr,
            json={
                "steps": [
                    {"op": "mouse_rel", "dx": 40, "dy": 0},
                    {"op": "sleep", "ms": 20},
                    {"op": "keys", "keys": ["space"], "hold_ms": 10},
                    {"op": "type_text", "text": "1234", "interval_ms": 0, "press_enter": True},
                    {"op": "wait_stable", "timeout_ms": 600, "poll_interval_ms": 50, "stable_frames_required": 2},
                ],
                "capture_after": True,
                "highres": False,
            },
        )
        self.assertEqual(r_ok.status_code, 200)
        b = r_ok.json()
        self.assertTrue(b["ok"])
        self.assertEqual(b["steps_executed"], 5)
        self.assertTrue(base64.b64decode(b["image_b64"]).startswith(b"\xff\xd8"))

        # E-STOP blocks /v1/hid/batch with 423
        self.client.post("/v1/system/estop", headers=hdr, json={"reason": "batch_guard"})
        self.assertEqual(
            self.client.post("/v1/hid/batch", headers=hdr, json={"steps": [{"op": "keys", "keys": ["space"]}]}).status_code,
            423,
        )
        self.client.post("/v1/system/estop/clear", headers=hdr)

        # Single-step keys with wait_after_ms + capture_after returns JPEG
        r_k = self.client.post(
            "/v1/hid/keys",
            headers=hdr,
            json={"keys": ["enter"], "hold_ms": 10, "wait_after_ms": 20, "capture_after": True, "highres": False},
        )
        self.assertEqual(r_k.status_code, 200)
        self.assertTrue(base64.b64decode(r_k.json()["image_b64"]).startswith(b"\xff\xd8"))

    def test_zoom_batch_and_ocr_flag(self) -> None:
        hdr = {"Authorization": f"Bearer {self.settings.auth_key}"}
        r_cap = self.client.post(
            "/v1/vision/capture",
            headers=hdr,
            json={"highres": False, "rectify": False, "ocr": True, "ocr_roi": [0.1, 0.1, 0.8, 0.8]},
        )
        self.assertEqual(r_cap.status_code, 200)
        cap = r_cap.json()
        self.assertIn("ocr", cap)
        self.assertIsInstance(cap["ocr"].get("ok"), bool)
        self.assertIn("text", cap["ocr"])

        r_zb = self.client.post(
            "/v1/vision/zoom_batch",
            headers=hdr,
            json={
                "frame_id": cap["frame_id"],
                "boxes": [
                    {"x": 0.1, "y": 0.1, "w": 0.4, "h": 0.3},
                    {"x": 0.5, "y": 0.4, "w": 0.3, "h": 0.3},
                ],
                "ocr": True,
            },
        )
        self.assertEqual(r_zb.status_code, 200)
        zb = r_zb.json()
        self.assertEqual(len(zb["crops"]), 2)
        for crop in zb["crops"]:
            self.assertTrue(base64.b64decode(crop["image_b64"]).startswith(b"\xff\xd8"))
            self.assertIn("ocr", crop)
            self.assertEqual(crop["ocr"].get("mode"), "general")

        # HID route defaults ocr_mode to 'screen', vision route defaults to 'general'
        r_hid_ocr = self.client.post(
            "/v1/hid/keys",
            headers=hdr,
            json={"keys": ["space"], "hold_ms": 10, "capture_after": True, "ocr": True},
        )
        self.assertEqual(r_hid_ocr.status_code, 200)
        self.assertEqual(r_hid_ocr.json()["ocr"].get("mode"), "screen")

        # Override HID ocr_mode to 'general'
        r_hid_gen = self.client.post(
            "/v1/hid/keys",
            headers=hdr,
            json={"keys": ["space"], "hold_ms": 10, "capture_after": True, "ocr": True, "ocr_mode": "general"},
        )
        self.assertEqual(r_hid_gen.status_code, 200)
        self.assertEqual(r_hid_gen.json()["ocr"].get("mode"), "general")

        # wait_stable exposes saw_change and respects min_wait_ms grace window
        r_ws = self.client.post(
            "/v1/vision/wait_stable",
            headers=hdr,
            json={"timeout_ms": 800, "poll_interval_ms": 50, "stable_frames_required": 2, "min_wait_ms": 200},
        )
        self.assertEqual(r_ws.status_code, 200)
        ws = r_ws.json()
        self.assertTrue(ws["stable"])
        self.assertFalse(ws["saw_change"])
        self.assertGreaterEqual(ws["elapsed_ms"], 200)

    def test_v072_security_debug_no_auth_no_cookie_and_token_strip(self) -> None:
        # P0-1: OMNIBOT_DEBUG_NO_AUTH=1 must NOT mint omnibot_auth cookie or unlock /v1/hid/*
        with tempfile.TemporaryDirectory() as td:
            s = Settings(data_dir=Path(td), auth_key="real-secret", debug_no_auth=True).ensure_initialized()
            app_noauth = create_app(
                settings=s,
                camera=MockCameraManager(s),
                power=StubPowerMonitor(),
                hid=MockHIDController(s),
            )
            with TestClient(app_noauth) as c:
                r_dbg = c.get("/debug")
                self.assertEqual(r_dbg.status_code, 200)
                self.assertNotIn(COOKIE_NAME, r_dbg.cookies)
                self.assertNotIn("set-cookie", {k.lower() for k in r_dbg.headers.keys()})
                self.assertEqual(c.get("/debug/status").status_code, 200)
                # Core API / HID routes remain strictly protected!
                self.assertEqual(c.get("/v1/health").status_code, 401)
                self.assertEqual(c.post("/v1/hid/keys", json={"keys": ["space"]}).status_code, 401)

        # P0-7 + P1-5: /debug?token=... issues 303 redirect stripping query token + SameSite=strict + sec headers
        r_redir = self.client.get(f"/debug?token={self.settings.auth_key}", follow_redirects=False)
        self.assertEqual(r_redir.status_code, 303)
        self.assertEqual(r_redir.headers.get("location"), "/debug")
        sc = r_redir.headers.get("set-cookie", "").lower()
        self.assertIn("httponly", sc)
        self.assertIn("samesite=strict", sc)
        self.assertEqual(r_redir.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(r_redir.headers.get("x-frame-options"), "DENY")
        self.assertEqual(r_redir.headers.get("referrer-policy"), "no-referrer")

        # X-Request-Id passthrough + /v1/health v1.1 capabilities
        hdr = {"Authorization": f"Bearer {self.settings.auth_key}", "X-Request-Id": "req-abc_123"}
        r_h = self.client.get("/v1/health", headers=hdr)
        self.assertEqual(r_h.status_code, 200)
        self.assertEqual(r_h.headers.get("x-request-id"), "req-abc_123")
        body = r_h.json()
        self.assertEqual(body["version"], __version__)
        self.assertEqual(body["api_version"], "1.1")
        self.assertEqual(body["keepalive_timeout_s"], 300)
        self.assertIn("estop_async", body["capabilities"])
        self.assertIn("request_id", body["capabilities"])

        # RedactTokenLogFilter scrubs both msg and uvicorn-style args tuples
        flt = RedactTokenLogFilter()
        rec = logging.LogRecord(
            name="uvicorn.access",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg='%s - "%s %s HTTP/%s" %d',
            args=("127.0.0.1:12345", "GET", "/debug/status?token=super-secret-xyz&foo=1", "1.1", 200),
            exc_info=None,
        )
        self.assertTrue(flt.filter(rec))
        formatted = rec.getMessage()
        self.assertNotIn("super-secret-xyz", formatted)
        self.assertIn("token=REDACTED&foo=1", formatted)

    def test_v072_batch_preflight_validation_and_transport_503(self) -> None:
        hdr = {"Authorization": f"Bearer {self.settings.auth_key}"}
        self.hid.sent_frames.clear()

        bad_batches = [
            [{"op": "mouse_abs", "x": 0.5}],  # missing y -> must be 400, not 500
            [{"op": "mouse_rel", "dx": 100000, "dy": 0}],  # DoS range check
            [{"op": "keys", "keys": "enter"}],  # bare string instead of list
            [{"op": "type_text", "text": None}],  # None must not type "None"
            [{"op": "wait_stable", "timeout_ms": 999999}],  # invalid wait_stable timeout
            [{"op": "sleep", "ms": 10000}] * 4,  # cumulative sleep > 30s
        ]
        for steps in bad_batches:
            r = self.client.post("/v1/hid/batch", headers=hdr, json={"steps": steps})
            self.assertEqual(r.status_code, 400, f"Expected 400 for {steps}, got {r.status_code}: {r.text}")
        self.assertEqual(len(self.hid.sent_frames), 0)

        # Invalid ocr_roi rejected with 422
        self.assertEqual(
            self.client.post("/v1/vision/capture", headers=hdr, json={"ocr": True, "ocr_roi": [0.1, 0.1]}).status_code,
            422,
        )
        self.assertEqual(
            self.client.post("/v1/vision/capture", headers=hdr, json={"ocr": True, "ocr_roi": [0.1, 0.1, 0.0, 0.5]}).status_code,
            422,
        )

        # P1-3: Serial disconnect raises HIDTransportError -> HTTP 503
        with patch.object(self.hid, "_send_frame", side_effect=HIDTransportError("ttyUSB0 unplugged")):
            r_503 = self.client.post("/v1/hid/keys", headers=hdr, json={"keys": ["space"]})
            self.assertEqual(r_503.status_code, 503)
            self.assertEqual(r_503.json()["detail"]["error"], "hid_transport_error")

    def test_v072_no_double_rectify_ocr_and_estop_interrupts_batch_wait_stable(self) -> None:
        hdr = {"Authorization": f"Bearer {self.settings.auth_key}"}
        # Calibrate first so capture returns rectified=True
        self.assertEqual(
            self.client.post(
                "/v1/vision/calibrate",
                headers=hdr,
                json={"mode": "manual", "corners": [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]},
            ).status_code,
            200,
        )
        mock_proc = MagicMock(returncode=0, stdout=b"SCREEN TEXT\n", stderr=b"")
        with patch("omnibot_device.vision.subprocess.run", return_value=mock_proc):
            r_cap = self.client.post(
                "/v1/vision/capture",
                headers=hdr,
                json={"rectify": True, "highres": True, "ocr": True, "ocr_mode": "screen"},
            )
            self.assertEqual(r_cap.status_code, 200)
            cap = r_cap.json()
            self.assertTrue(cap["rectified"])
            self.assertFalse(cap["ocr"]["auto_screen_rectified"])

            r_z = self.client.post(
                "/v1/vision/zoom",
                headers=hdr,
                json={"frame_id": cap["frame_id"], "x": 0.1, "y": 0.1, "w": 0.8, "h": 0.8, "ocr": True, "ocr_mode": "screen"},
            )
            self.assertEqual(r_z.status_code, 200)
            self.assertFalse(r_z.json()["ocr"]["auto_screen_rectified"])

        # P0-6: E-STOP interrupts wait_stable inside run_batch promptly & skips capture_after
        holder: dict[str, object] = {}

        def _run_batch() -> None:
            holder["resp"] = self.client.post(
                "/v1/hid/batch",
                headers=hdr,
                json={
                    "steps": [
                        {"op": "wait_stable", "timeout_ms": 10000, "poll_interval_ms": 200, "min_wait_ms": 5000},
                    ],
                    "capture_after": True,
                },
            )

        t0 = time.monotonic()
        th = threading.Thread(target=_run_batch)
        th.start()
        time.sleep(0.15)
        self.client.post("/v1/system/estop", headers=hdr, json={"reason": "abort_wait_stable"})
        th.join(timeout=2.0)
        elapsed = time.monotonic() - t0
        self.assertFalse(th.is_alive())
        self.assertLess(elapsed, 1.5)
        b = holder["resp"].json()  # type: ignore[union-attr]
        self.assertTrue(b["interrupted_by_estop"])
        self.assertNotIn("image_b64", b)
        self.client.post("/v1/system/estop/clear", headers=hdr)


if __name__ == "__main__":
    unittest.main()
