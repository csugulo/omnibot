"""Offline optical simulation tests for SmartFocusEngine (covering T1-T7 scenarios)."""

from __future__ import annotations

import unittest

import cv2
import numpy as np

from omnibot_device.focus import (
    FocusSample,
    compute_patch_sharpness,
    display_point_to_frame_xy,
    fit_parabolic_peak,
    run_smart_focus,
    score_y_plane_multiscale,
)


def _blur_by_defocus(img: np.ndarray, defocus_d: float) -> np.ndarray:
    """Apply physical Gaussian circle-of-confusion blur proportional to dioptre error."""
    sigma = abs(defocus_d) * 2.2
    if sigma < 0.25:
        return img
    return cv2.GaussianBlur(img, (0, 0), sigmaX=sigma, sigmaY=sigma)


def _make_screen_y(dark: bool = False) -> np.ndarray:
    bg = 18 if dark else 235
    fg = 220 if dark else 20
    y = np.full((544, 960), bg, dtype=np.uint8)
    cv2.rectangle(y, (80, 45), (880, 495), bg, -1)
    cv2.rectangle(y, (80, 45), (880, 495), fg, 2)
    for row, txt in enumerate(
        [
            "Time Spy Score: 9 478  FPS: 92.4",
            "GPU: AMD Radeon RX 5700 XT  8GB",
            "CPU: AMD Ryzen 5 7600X 6-Core",
            "Memory: 32GB DDR5-6000 CL30",
            "Disk0: NVMe PCIe 4.0 2TB",
        ]
    ):
        cv2.putText(y, txt, (120, 120 + row * 70), cv2.FONT_HERSHEY_SIMPLEX, 0.9, fg, 2, cv2.LINE_AA)
    return y


class TestSmartFocusEngine(unittest.TestCase):
    def test_parabolic_peak_non_uniform(self) -> None:
        # True parabola y = 1000 - 120 * (x - 2.73)^2
        def f(x: float) -> float:
            return 1000.0 - 120.0 * (x - 2.73) ** 2

        vx = fit_parabolic_peak((2.1, f(2.1)), (2.7, f(2.7)), (3.4, f(3.4)))
        self.assertAlmostEqual(vx, 2.73, places=3)

    def test_display_point_mapping_all_rotations(self) -> None:
        self.assertEqual(display_point_to_frame_xy(0.6, 0.25, 180, hw_flipped_180=True), (0.6, 0.25))
        fx, fy = display_point_to_frame_xy(0.6, 0.25, 180, hw_flipped_180=False)
        self.assertAlmostEqual(fx, 0.4, places=6)
        self.assertAlmostEqual(fy, 0.75, places=6)
        fx, fy = display_point_to_frame_xy(0.2, 0.7, 90)
        self.assertAlmostEqual(fx, 0.7, places=6)
        self.assertAlmostEqual(fy, 0.8, places=6)
        fx, fy = display_point_to_frame_xy(0.2, 0.7, 270)
        self.assertAlmostEqual(fx, 0.3, places=6)
        self.assertAlmostEqual(fy, 0.2, places=6)

    def test_t1_screen_cold_start_and_hot_local_trim(self) -> None:
        true_lp = 2.72
        base_y = _make_screen_y(dark=False)
        calls = 0

        def sample_fn(lp: float, settle: bool) -> FocusSample:
            nonlocal calls
            calls += 1
            blurred = _blur_by_defocus(base_y, lp - true_lp)
            st, sm, sw, ed = score_y_plane_multiscale(blurred, 0.5, 0.45, 0.16)
            return FocusSample(
                lp=lp, tight=st, mid=sm, wide=sw, edge_density=ed, fom=int(sw), settled=(settle or calls == 1)
            )

        # Cold start from severely out-of-focus 7.6 D (like IMX708 PDAF failure)
        res_cold = run_smart_focus(sample_fn, af_range="normal", current_lp=7.6, is_point_af=True)
        self.assertTrue(res_cold.ok)
        self.assertFalse(res_cold.low_texture)
        self.assertEqual(res_cold.roi_fallback, "exact")
        self.assertAlmostEqual(res_cold.lens_position, true_lp, delta=0.12)

        # Hot local trim when already near screen focus -> fast 3-point shortcut!
        calls = 0
        res_hot = run_smart_focus(sample_fn, af_range="normal", current_lp=2.65, is_point_af=True)
        self.assertTrue(res_hot.ok)
        self.assertEqual(res_hot.method, "smart_local_3pt")
        self.assertAlmostEqual(res_hot.lens_position, true_lp, delta=0.12)
        self.assertLessEqual(calls, 5)

    def test_t3_dark_terminal_high_iso_noise(self) -> None:
        true_lp = 2.85
        base_y = _make_screen_y(dark=True)
        rng = np.random.default_rng(42)

        def sample_fn(lp: float, settle: bool) -> FocusSample:
            blurred = _blur_by_defocus(base_y, lp - true_lp).astype(np.int16)
            noise = rng.normal(0, 2.5, size=blurred.shape).astype(np.int16)
            noisy = np.clip(blurred + noise, 0, 255).astype(np.uint8)
            st, sm, sw, ed = score_y_plane_multiscale(noisy, 0.45, 0.42, 0.16)
            return FocusSample(lp=lp, tight=st, mid=sm, wide=sw, edge_density=ed, fom=int(sw), settled=settle)

        res = run_smart_focus(sample_fn, af_range="normal", current_lp=1.0, is_point_af=True)
        self.assertTrue(res.ok)
        self.assertFalse(res.low_texture)
        self.assertAlmostEqual(res.lens_position, true_lp, delta=0.15)

    def test_t4_blank_spot_auto_expands_and_white_wall_parks_cleanly(self) -> None:
        # T4a: Click blank white corner of monitor -> tight is flat, auto-expands to lock on monitor text
        true_lp = 2.65
        y = np.full((544, 960), 238, dtype=np.uint8)
        # Put text only in right half; left corner (0.20, 0.25) is pure blank white
        for row in range(4):
            cv2.putText(y, "MONITOR TEXT 12345", (430, 140 + row * 80), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 20, 3)

        def sample_blank_spot(lp: float, settle: bool) -> FocusSample:
            blurred = _blur_by_defocus(y, lp - true_lp)
            st, sm, sw, ed = score_y_plane_multiscale(blurred, 0.18, 0.22, 0.16)
            return FocusSample(lp=lp, tight=st, mid=sm, wide=sw, edge_density=ed, fom=int(sw), settled=settle)

        res_spot = run_smart_focus(sample_blank_spot, af_range="normal", current_lp=5.0, is_point_af=True)
        self.assertTrue(res_spot.ok)
        self.assertIn(res_spot.roi_fallback, ("expanded_36pct", "full_frame"))
        self.assertAlmostEqual(res_spot.lens_position, true_lp, delta=0.15)

        # T4b: Pure white wall with mild sensor noise -> low_texture=True, parks smoothly at previous lp
        rng = np.random.default_rng(7)

        def sample_white_wall(lp: float, settle: bool) -> FocusSample:
            wall = np.clip(215 + rng.normal(0, 2.0, size=(544, 960)), 0, 255).astype(np.uint8)
            st, sm, sw, ed = score_y_plane_multiscale(wall, 0.5, 0.5, 0.16)
            return FocusSample(lp=lp, tight=st, mid=sm, wide=sw, edge_density=ed, fom=int(sw), settled=settle)

        res_wall = run_smart_focus(sample_white_wall, af_range="normal", current_lp=2.7, is_point_af=True)
        self.assertFalse(res_wall.ok)
        self.assertTrue(res_wall.low_texture)
        self.assertEqual(res_wall.roi_fallback, "low_texture")
        self.assertAlmostEqual(res_wall.lens_position, 2.7, delta=0.05)

    def test_t5_foreground_vs_background_dual_plane_switch(self) -> None:
        # Background screen at 2.7 D, foreground box covering [x=0.62..0.88, y=0.35..0.75] at 5.8 D
        bg_lp = 2.70
        fg_lp = 5.80
        bg_img = _make_screen_y(dark=False)
        fg_img = np.full((544, 960), 210, dtype=np.uint8)
        cv2.rectangle(fg_img, (590, 190), (850, 410), 40, -1)
        cv2.putText(fg_img, "CUP 17cm", (615, 290), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 240, 3)
        cv2.putText(fg_img, "FRONT", (630, 355), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 240, 3)
        fg_mask = np.zeros((544, 960), dtype=bool)
        fg_mask[190:410, 590:850] = True

        def render(lp: float) -> np.ndarray:
            b = _blur_by_defocus(bg_img, lp - bg_lp)
            f = _blur_by_defocus(fg_img, lp - fg_lp)
            out = b.copy()
            out[fg_mask] = f[fg_mask]
            return out

        # Tap foreground object at (0.75, 0.55) starting from background 2.7 D
        def sample_fg(lp: float, settle: bool) -> FocusSample:
            st, sm, sw, ed = score_y_plane_multiscale(render(lp), 0.75, 0.55, 0.16)
            return FocusSample(lp=lp, tight=st, mid=sm, wide=sw, edge_density=ed, fom=int(sw), settled=settle)

        r_fg = run_smart_focus(sample_fg, af_range="normal", current_lp=2.7, is_point_af=True)
        self.assertTrue(r_fg.ok)
        self.assertEqual(r_fg.roi_fallback, "exact")
        self.assertAlmostEqual(r_fg.lens_position, fg_lp, delta=0.20)

        # Tap background screen at (0.30, 0.45) starting from foreground 5.8 D
        def sample_bg(lp: float, settle: bool) -> FocusSample:
            st, sm, sw, ed = score_y_plane_multiscale(render(lp), 0.30, 0.45, 0.16)
            return FocusSample(lp=lp, tight=st, mid=sm, wide=sw, edge_density=ed, fom=int(sw), settled=settle)

        r_bg = run_smart_focus(sample_bg, af_range="normal", current_lp=r_fg.lens_position, is_point_af=True)
        self.assertTrue(r_bg.ok)
        self.assertEqual(r_bg.roi_fallback, "exact")
        self.assertAlmostEqual(r_bg.lens_position, bg_lp, delta=0.20)

    def test_t6_macro_and_t7_infinity(self) -> None:
        base_y = _make_screen_y(dark=False)

        # T6: Macro object at 8.7 D (~11.5 cm)
        def sample_macro(lp: float, settle: bool) -> FocusSample:
            blurred = _blur_by_defocus(base_y, lp - 8.70)
            st, sm, sw, ed = score_y_plane_multiscale(blurred, 0.5, 0.5, 0.16)
            return FocusSample(lp=lp, tight=st, mid=sm, wide=sw, edge_density=ed, fom=int(sw), settled=settle)

        r_mac = run_smart_focus(sample_macro, af_range="macro", current_lp=3.0, is_point_af=True)
        self.assertTrue(r_mac.ok)
        self.assertAlmostEqual(r_mac.lens_position, 8.70, delta=0.18)

        # T7: Far bookshelf at 0.35 D (~2.85 m)
        def sample_far(lp: float, settle: bool) -> FocusSample:
            blurred = _blur_by_defocus(base_y, lp - 0.35)
            st, sm, sw, ed = score_y_plane_multiscale(blurred, 0.5, 0.5, 0.16)
            return FocusSample(lp=lp, tight=st, mid=sm, wide=sw, edge_density=ed, fom=int(sw), settled=settle)

        r_far = run_smart_focus(sample_far, af_range="normal", current_lp=2.7, is_point_af=True)
        self.assertTrue(r_far.ok)
        self.assertAlmostEqual(r_far.lens_position, 0.35, delta=0.15)

    def test_compute_patch_sharpness_flat_is_zero(self) -> None:
        flat = np.full((100, 100), 180, dtype=np.uint8)
        score, ed = compute_patch_sharpness(flat)
        self.assertEqual(score, 0.0)
        self.assertEqual(ed, 0.0)

    def test_pipelined_sweep_fn_and_asymmetric_hot_shortcut(self) -> None:
        true_lp = 2.40
        base_y = _make_screen_y(dark=False)
        sweep_batches: list[list[float]] = []

        def sample_fn(lp: float, settle: bool) -> FocusSample:
            blurred = _blur_by_defocus(base_y, lp - true_lp)
            st, sm, sw, ed = score_y_plane_multiscale(blurred, 0.5, 0.45, 0.16)
            return FocusSample(lp=lp, tight=st, mid=sm, wide=sw, edge_density=ed, fom=int(sw), settled=True)

        def sweep_fn(targets: list[float], early_stop_cb):
            sweep_batches.append(list(targets))
            out: list[FocusSample] = []
            for t in targets:
                out.append(sample_fn(t, True))
                if early_stop_cb is not None and early_stop_cb(out):
                    break
            return out

        res_cold = run_smart_focus(sample_fn, af_range="normal", current_lp=7.6, is_point_af=True, sweep_fn=sweep_fn)
        self.assertTrue(res_cold.ok)
        self.assertAlmostEqual(res_cold.lens_position, true_lp, delta=0.12)
        self.assertGreaterEqual(len(sweep_batches), 2)

        # Hot start at 2.35 when true peak is 2.40 -> asymmetric flanks still take smart_local_3pt!
        sweep_batches.clear()
        res_hot = run_smart_focus(sample_fn, af_range="normal", current_lp=2.35, is_point_af=True, sweep_fn=sweep_fn)
        self.assertTrue(res_hot.ok)
        self.assertEqual(res_hot.method, "smart_local_3pt")
        self.assertEqual(len(sweep_batches), 1)
        self.assertAlmostEqual(res_hot.lens_position, true_lp, delta=0.12)

        # Near-peak offset (2.05 when true peak is 2.55) -> 1-step confirm locks locally without full scan!
        sweep_batches.clear()
        res_near = run_smart_focus(
            lambda lp, settle: FocusSample(
                lp=lp,
                tight=max(100.0, 20000.0 - 6000.0 * (lp - 2.55) ** 2),
                mid=max(100.0, 20000.0 - 6000.0 * (lp - 2.55) ** 2),
                wide=max(100.0, 20000.0 - 6000.0 * (lp - 2.55) ** 2),
                edge_density=0.1,
                fom=15000,
                settled=True,
            ),
            af_range="normal",
            current_lp=2.05,
            is_point_af=True,
            sweep_fn=sweep_fn,
        )
        self.assertTrue(res_near.ok)
        self.assertEqual(res_near.method, "smart_local_3pt")
        self.assertAlmostEqual(res_near.lens_position, 2.55, delta=0.10)

    def test_weak_glare_in_blank_roi_promotes_to_full_frame(self) -> None:
        # Simulates clicking blank screen half with faint 150-score glare while full frame has 5000-score text at 2.6 D
        def sample_fn(lp: float, settle: bool) -> FocusSample:
            glare = 40.0 + 130.0 * np.exp(-((lp - 1.5) ** 2) / 1.5)
            wide = 600.0 + 5000.0 * np.exp(-((lp - 2.65) ** 2) / 1.2)
            return FocusSample(lp=lp, tight=10.0, mid=float(glare), wide=float(wide), edge_density=0.05, fom=int(wide), settled=True)

        res = run_smart_focus(sample_fn, af_range="normal", current_lp=7.6, is_point_af=True)
        self.assertTrue(res.ok)
        self.assertEqual(res.roi_fallback, "full_frame")
        self.assertAlmostEqual(res.lens_position, 2.65, delta=0.15)


if __name__ == "__main__":
    unittest.main()
