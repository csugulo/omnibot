"""Unit tests for vision geometry, homography rectification, ROI cropping, and calibration persistence."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from omnibot_device.vision import (
    apply_rotation,
    compute_frame_diff,
    crop_roi_normalized,
    delete_calibration,
    detect_screen_corners,
    encode_jpeg,
    load_calibration,
    make_calibration,
    map_display_point_to_sensor_window,
    order_quad_points,
    rectify_frame,
    run_ocr_bgr,
    save_calibration,
    validate_normalized_corners,
)


class TestVision(unittest.TestCase):
    def test_order_quad_points_shuffled(self) -> None:
        pts = np.array([[0.9, 0.8], [0.1, 0.2], [0.15, 0.85], [0.85, 0.15]], dtype=np.float32)
        ordered = order_quad_points(pts)
        np.testing.assert_allclose(ordered[0], [0.1, 0.2])
        np.testing.assert_allclose(ordered[1], [0.85, 0.15])
        np.testing.assert_allclose(ordered[2], [0.9, 0.8])
        np.testing.assert_allclose(ordered[3], [0.15, 0.85])

    def test_detect_and_rectify_trapezoid_screen(self) -> None:
        # Create dark scene with a bright tilted quadrilateral screen
        w, h = 1280, 720
        scene = np.full((h, w, 3), 18, dtype=np.uint8)
        quad = np.array([[220, 120], [1050, 80], [1120, 620], [160, 590]], dtype=np.int32)
        cv2.fillConvexPoly(scene, quad, (235, 240, 245))
        # Draw dark inner marker near center
        cv2.rectangle(scene, (560, 300), (720, 420), (30, 30, 200), -1)

        corners = detect_screen_corners(scene)
        self.assertIsNotNone(corners)
        assert corners is not None

        expected_norm = quad.astype(np.float32) / np.array([[w, h]], dtype=np.float32)
        err = np.max(np.abs(np.asarray(corners) - expected_norm))
        self.assertLess(err, 0.025, f"Detected corner error too large: {err}")

        calib = make_calibration(corners, rotate=0, source="auto", output_width=640, output_height=360)
        warped = rectify_frame(scene, calib)
        self.assertEqual(warped.shape, (360, 640, 3))
        # Outer corners of warped screen should be bright (part of lit display)
        self.assertGreater(float(np.mean(warped[20, 20])), 180.0)
        self.assertGreater(float(np.mean(warped[340, 620])), 180.0)

    def test_rectify_scales_normalized_corners_to_highres(self) -> None:
        calib = make_calibration(
            [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]],
            rotate=180,
            source="manual",
            output_width=800,
            output_height=450,
        )
        big = np.full((2592, 4608, 3), 255, dtype=np.uint8)
        warped = rectify_frame(big, calib)
        self.assertEqual(warped.shape, (450, 800, 3))

    def test_crop_roi_normalized_and_clamp(self) -> None:
        img = np.zeros((1000, 2000, 3), dtype=np.uint8)
        img[200:400, 500:1000] = (0, 255, 0)
        crop, box = crop_roi_normalized(img, 0.25, 0.2, 0.25, 0.2, max_width=400)
        self.assertEqual(box["x0"], 500)
        self.assertEqual(box["x1"], 1000)
        self.assertEqual(crop.shape[1], 400)
        self.assertGreater(float(np.mean(crop[:, :, 1])), 240.0)

        # Out-of-bounds clamp must never raise
        crop2, box2 = crop_roi_normalized(img, 0.95, 0.95, 0.5, 0.5)
        self.assertEqual(box2["x1"], 2000)
        self.assertEqual(box2["y1"], 1000)
        self.assertGreater(crop2.size, 0)

    def test_validate_corners_rejects_degenerate(self) -> None:
        with self.assertRaises(ValueError):
            validate_normalized_corners([[0.1, 0.1], [0.11, 0.1], [0.11, 0.11], [0.1, 0.11]])
        with self.assertRaises(ValueError):
            validate_normalized_corners([[0.1, 0.1], [0.9, 0.1]])

    def test_frame_diff_and_rotation_and_jpeg(self) -> None:
        img = np.zeros((120, 160, 3), dtype=np.uint8)
        self.assertAlmostEqual(compute_frame_diff(img, img), 0.0, places=5)
        bright = np.full((120, 160, 3), 255, dtype=np.uint8)
        self.assertAlmostEqual(compute_frame_diff(img, bright), 1.0, places=5)

        img[0:10, 0:10] = (255, 0, 0)
        rot = apply_rotation(img, 180)
        self.assertEqual(tuple(rot[-1, -1]), (255, 0, 0))

        jpg = encode_jpeg(bright, quality=85, max_width=80)
        self.assertTrue(jpg.startswith(b"\xff\xd8"))

    def test_calibration_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "calibration.json"
            self.assertIsNone(load_calibration(p))
            calib = make_calibration(
                [[0.05, 0.08], [0.92, 0.07], [0.94, 0.91], [0.06, 0.93]],
                rotate=180,
                source="manual",
            )
            save_calibration(p, calib)
            loaded = load_calibration(p)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.corners_norm, calib.corners_norm)
            self.assertEqual(loaded.source, "manual")
            self.assertEqual(loaded.rotate, 180)
            self.assertTrue(delete_calibration(p))
            self.assertFalse(delete_calibration(p))
            self.assertIsNone(load_calibration(p))

    def test_map_display_point_to_sensor_window_all_rotations(self) -> None:
        scaler = (0, 0, 4000, 2000)
        # 0 deg top-left corner clamps inside bounds
        w0 = map_display_point_to_sensor_window(0.0, 0.0, 0, scaler, box_ratio=0.1)
        self.assertEqual(w0, (0, 0, 400, 200))
        # 180 deg with hw_flipped_180=True (libcamera Transform hflip+vflip) keeps display coordinates
        w180_hw = map_display_point_to_sensor_window(0.0, 0.0, 180, scaler, box_ratio=0.1, hw_flipped_180=True)
        self.assertEqual(w180_hw, (0, 0, 400, 200))
        # 180 deg with hw_flipped_180=False (software-only rotation) maps top-left to bottom-right
        w180_sw = map_display_point_to_sensor_window(0.0, 0.0, 180, scaler, box_ratio=0.1, hw_flipped_180=False)
        self.assertEqual(w180_sw, (3600, 1800, 400, 200))
        # Cropped sensor mode (e.g. 720p binned/cropped) maps center relative to active ScalerCrop offset
        cropped = (1536, 864, 1536, 864)
        wc = map_display_point_to_sensor_window(0.5, 0.5, 180, cropped, box_ratio=0.25, hw_flipped_180=True)
        self.assertEqual(wc, (2112, 1188, 384, 216))
        # 90 deg right-top maps cleanly inside scaler
        w90 = map_display_point_to_sensor_window(0.8, 0.2, 90, scaler, box_ratio=0.1)
        self.assertGreaterEqual(w90[0], 0)
        self.assertLessEqual(w90[0] + w90[2], 4000)
        # 270 deg maps cleanly inside scaler
        w270 = map_display_point_to_sensor_window(0.2, 0.8, 270, scaler, box_ratio=0.1)
        self.assertGreaterEqual(w270[1], 0)
        self.assertLessEqual(w270[1] + w270[3], 2000)

    def test_ocr_mode_general_vs_screen_inversion_and_validation(self) -> None:
        from unittest.mock import MagicMock, patch

        dark = np.full((300, 600, 3), 20, dtype=np.uint8)
        cv2.putText(dark, "HELLO", (40, 180), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (240, 240, 240), 3)
        orig_copy = dark.copy()

        mock_proc = MagicMock(returncode=0, stdout=b"HELLO\n", stderr=b"")
        with patch("omnibot_device.vision.subprocess.run", return_value=mock_proc) as m_run:
            r_gen = run_ocr_bgr(dark, mode="general")
            self.assertTrue(r_gen["ok"])
            self.assertEqual(r_gen["mode"], "general")
            self.assertFalse(r_gen["inverted"])
            self.assertFalse(r_gen["auto_screen_rectified"])
            # Decode piped BMP to verify dark background was NOT inverted in general mode
            bmp_gen = m_run.call_args.kwargs["input"]
            self.assertTrue(bmp_gen.startswith(b"BM"))
            arr_gen = cv2.imdecode(np.frombuffer(bmp_gen, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            self.assertLess(float(np.median(arr_gen)), 100.0)

            r_scr = run_ocr_bgr(dark, mode="screen")
            self.assertTrue(r_scr["ok"])
            self.assertEqual(r_scr["mode"], "screen")
            self.assertTrue(r_scr["inverted"])
            bmp_scr = m_run.call_args.kwargs["input"]
            self.assertTrue(bmp_scr.startswith(b"BM"))
            arr_scr = cv2.imdecode(np.frombuffer(bmp_scr, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            self.assertGreater(float(np.median(arr_scr)), 150.0)
            self.assertEqual(m_run.call_args.kwargs["env"]["OMP_THREAD_LIMIT"], "2")

        # Source BGR frame must remain completely untouched
        np.testing.assert_array_equal(dark, orig_copy)

        with self.assertRaises(ValueError):
            run_ocr_bgr(dark, mode="invalid_mode")

    def test_detect_dark_monitor_on_bright_wall(self) -> None:
        w, h = 1280, 720
        wall = np.full((h, w, 3), 210, dtype=np.uint8)
        quad = np.array([[280, 110], [1040, 140], [1010, 560], [260, 540]], dtype=np.int32)
        cv2.fillConvexPoly(wall, quad, (25, 28, 34))
        corners = detect_screen_corners(wall)
        self.assertIsNotNone(corners)
        assert corners is not None
        expected_norm = quad.astype(np.float32) / np.array([[w, h]], dtype=np.float32)
        err = np.max(np.abs(np.asarray(corners) - expected_norm))
        self.assertLess(err, 0.03, f"Dark monitor corner error too large: {err}")

    def test_ocr_screen_mode_inverts_dark_center_despite_bright_border(self) -> None:
        from unittest.mock import MagicMock, patch

        # Bright surrounding border pushes full-frame median high, while central display is dark
        frame = np.full((600, 1000, 3), 235, dtype=np.uint8)
        frame[100:500, 180:820] = (20, 22, 26)
        mock_proc = MagicMock(returncode=0, stdout=b"OK\n", stderr=b"")
        with patch("omnibot_device.vision.subprocess.run", return_value=mock_proc):
            r_gen = run_ocr_bgr(frame, roi=[0.0, 0.0, 1.0, 1.0], mode="general")
            self.assertFalse(r_gen["inverted"])
            r_scr = run_ocr_bgr(frame, roi=[0.0, 0.0, 1.0, 1.0], mode="screen")
            self.assertTrue(r_scr["inverted"])

    def test_detect_prefers_interior_monitor_over_border_desk(self) -> None:
        w, h = 1280, 720
        scene = np.full((h, w, 3), 220, dtype=np.uint8)
        # Large desk block touching bottom border
        cv2.rectangle(scene, (20, 100), (1260, 718), (60, 60, 60), -1)
        # Distinct bright interior monitor panel inside the scene
        cv2.rectangle(scene, (280, 140), (980, 520), (245, 245, 245), -1)
        corners = detect_screen_corners(scene)
        self.assertIsNotNone(corners)
        assert corners is not None
        ys = [p[1] for p in corners]
        self.assertLess(max(ys), 0.85, f"Selected border-touching desk instead of interior monitor: {corners}")

    def test_ocr_auto_rectify_disabled_and_cached_frame_demotion_and_stop(self) -> None:
        from unittest.mock import MagicMock, patch
        from omnibot_device.camera import CachedFrame, MockCameraManager, PiCameraManager
        from omnibot_device.config import Settings

        # Large >=1600px frame with bright quad must NOT auto-rectify when auto_rectify=False
        big = np.full((1080, 1920, 3), 18, dtype=np.uint8)
        cv2.rectangle(big, (300, 160), (1600, 920), (235, 240, 245), -1)
        mock_proc = MagicMock(returncode=0, stdout=b"OK\n", stderr=b"")
        with patch("omnibot_device.vision.subprocess.run", return_value=mock_proc):
            r_no = run_ocr_bgr(big, mode="screen", auto_rectify=False)
            self.assertTrue(r_no["ok"])
            self.assertFalse(r_no["auto_screen_rectified"])

        # CachedFrame JPEG demotion keeps newest >8MB frame raw and compresses older one
        with tempfile.TemporaryDirectory() as td:
            cfg = Settings(data_dir=Path(td), auth_key="k", frame_cache_size=3).ensure_initialized()
            cam = MockCameraManager(cfg)
            f1 = cam._store_frame(np.zeros((1800, 2000, 3), dtype=np.uint8), False, {})
            self.assertFalse(f1.is_compressed)
            f2 = cam._store_frame(np.full((1800, 2000, 3), 120, dtype=np.uint8), False, {})
            self.assertTrue(f1.is_compressed)
            self.assertFalse(f2.is_compressed)
            self.assertEqual(f1.bgr_highres.shape, (1800, 2000, 3))

            # PiCameraManager wait_next_preview_jpeg returns None immediately when stopping
            pi_cam = PiCameraManager(cfg)
            pi_cam._latest_jpeg = b"\xff\xd8fake"
            pi_cam._stop_event.set()
            _, jpg = pi_cam.wait_next_preview_jpeg(0, timeout=1.0)
            self.assertIsNone(jpg)
            self.assertTrue(pi_cam.is_stopping())


if __name__ == "__main__":
    unittest.main()
