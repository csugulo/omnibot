"""SmartFocusEngine: ROI-weighted Tenengrad autofocus with early-stop sweep and parabolic refinement.

Replaces IMX708's monitor-aliased PDAF closed loop with a deterministic optical-sharpness
servo driven directly over libcamera's manual VCM LensPosition control.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Literal

import cv2
import numpy as np

AfRangeName = Literal["normal", "macro", "full"]
RoiFallbackName = Literal["exact", "expanded_36pct", "full_frame", "low_texture"]

# Dioptre bounds and physical equal-DOF coarse grids (every hop <= 1.6 D < AfSpeed.Fast maxSlew 2.0 D)
RANGE_BOUNDS: dict[str, tuple[float, float]] = {
    "normal": (0.0, 8.5),
    "macro": (2.5, 10.0),
    "full": (0.0, 10.0),
}

RANGE_GRIDS: dict[str, tuple[float, ...]] = {
    "normal": (0.2, 1.4, 2.7, 4.1, 5.6, 7.2, 8.5),
    "macro": (2.8, 4.0, 5.3, 6.7, 8.2, 9.6),
    "full": (0.2, 1.4, 2.7, 4.1, 5.6, 7.2, 8.6, 10.0),
}

# Noise floor in 3x3 Sobel gradient units (24.0^2 = 576 suppresses high-ISO sensor noise on flat walls)
DEFAULT_NOISE_THRESH = 24.0
DEFAULT_NOISE_THRESH_SQ = DEFAULT_NOISE_THRESH * DEFAULT_NOISE_THRESH

# Minimum sharpness & peak-to-trough ratio required to accept a scale as textured (not a blank wall)
TIGHT_TEXTURE_MIN = 180.0
WIDE_TEXTURE_MIN = 90.0
WEAK_GLARE_MAX = 850.0
WEAK_GLARE_WIDE_RATIO = 0.15
TIGHT_PEAK_RATIO = 1.18
WIDE_PEAK_RATIO = 1.14
STRONG_EARLY_STOP_SCORE = 450.0

_GAUSS_CACHE: dict[tuple[int, int], np.ndarray] = {}


@dataclass
class FocusSample:
    """Single optical measurement at a settled or swept VCM LensPosition (dioptres)."""

    lp: float
    tight: float
    mid: float
    wide: float
    edge_density: float = 0.0
    fom: int = 0
    settled: bool = True

    def score_for(self, scale: str) -> float:
        if scale == "tight":
            return self.tight
        if scale == "mid":
            return self.mid
        return self.wide


@dataclass
class SmartFocusResult:
    """Structured output of a SmartFocusEngine run."""

    ok: bool
    lens_position: float
    dist_cm: float | None
    sharpness: float
    focus_fom: int
    low_texture: bool
    roi_fallback: RoiFallbackName
    method: str
    samples: list[list[float]] = field(default_factory=list)


def display_point_to_frame_xy(
    nx: float,
    ny: float,
    rotate: int,
    hw_flipped_180: bool = True,
) -> tuple[float, float]:
    """Map normalized display coordinates [0..1] into raw lores/frame coordinates."""
    x = max(0.0, min(1.0, float(nx)))
    y = max(0.0, min(1.0, float(ny)))
    if rotate == 180:
        return (x, y) if hw_flipped_180 else (1.0 - x, 1.0 - y)
    if rotate == 90:
        return (y, 1.0 - x)
    if rotate == 270:
        return (1.0 - y, x)
    return (x, y)


def _gaussian_weights_2d(h: int, w: int) -> np.ndarray:
    """Return a cached 2D separable Gaussian weight map normalized to sum to 1.0."""
    key = (h, w)
    cached = _GAUSS_CACHE.get(key)
    if cached is not None:
        return cached
    yy = np.linspace(-1.0, 1.0, h, dtype=np.float32)
    xx = np.linspace(-1.0, 1.0, w, dtype=np.float32)
    # sigma = 0.58 in [-1, 1] gives center weight ~4.4x corner weight for strong foreground isolation
    inv_2sig2 = 1.0 / (2.0 * 0.58 * 0.58)
    wy = np.exp(-(yy * yy) * inv_2sig2)
    wx = np.exp(-(xx * xx) * inv_2sig2)
    w2d = np.outer(wy, wx).astype(np.float32)
    total = float(w2d.sum())
    if total > 0.0:
        w2d /= total
    if len(_GAUSS_CACHE) > 64:
        _GAUSS_CACHE.clear()
    _GAUSS_CACHE[key] = w2d
    return w2d


def _crop_centered_box(gray: np.ndarray, fx: float, fy: float, ratio: float) -> np.ndarray:
    h, w = gray.shape[:2]
    bw = max(24, min(w, int(round(w * ratio))))
    bh = max(24, min(h, int(round(h * ratio))))
    cx = int(round(max(0.0, min(1.0, fx)) * w))
    cy = int(round(max(0.0, min(1.0, fy)) * h))
    x0 = max(0, min(w - bw, cx - bw // 2))
    y0 = max(0, min(h - bh, cy - bh // 2))
    return gray[y0 : y0 + bh, x0 : x0 + bw]


def compute_patch_sharpness(
    patch: np.ndarray,
    *,
    center_weighted: bool = True,
    noise_thresh_sq: float = DEFAULT_NOISE_THRESH_SQ,
) -> tuple[float, float]:
    """Compute noise-floored Tenengrad (Sobel) sharpness and edge density on a 2D grayscale patch."""
    if patch.size == 0 or patch.shape[0] < 5 or patch.shape[1] < 5:
        return 0.0, 0.0
    if patch.ndim == 3:
        patch = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    pf = patch.astype(np.float32, copy=False)
    gx = cv2.Sobel(pf, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(pf, cv2.CV_32F, 0, 1, ksize=3)
    # Trim 1-pixel border artifact from Sobel kernel
    gx = gx[1:-1, 1:-1]
    gy = gy[1:-1, 1:-1]
    mag2 = gx * gx + gy * gy
    mask = mag2 > noise_thresh_sq
    edge_density = float(np.mean(mask))
    excess = np.where(mask, mag2 - noise_thresh_sq, 0.0)
    if center_weighted:
        weights = _gaussian_weights_2d(excess.shape[0], excess.shape[1])
        raw_energy = float(np.sum(excess * weights))
    else:
        raw_energy = float(np.mean(excess))
    # Gentle luminance normalization prevents small AE shifts from tilting the curve without amplifying dark noise
    mean_luma = max(float(np.mean(pf)), 48.0)
    score = raw_energy / (mean_luma / 128.0)
    return round(score, 2), round(edge_density, 4)


def score_y_plane_multiscale(
    y_plane: np.ndarray,
    fx: float = 0.5,
    fy: float = 0.5,
    box_ratio: float = 0.16,
) -> tuple[float, float, float, float]:
    """Compute (tight, mid, wide, tight_edge_density) simultaneously in <1 ms on a lores Y plane."""
    if y_plane.ndim == 3:
        y_plane = cv2.cvtColor(y_plane, cv2.COLOR_BGR2GRAY)
    h, w = y_plane.shape[:2]
    r_tight = max(0.08, min(0.60, float(box_ratio)))
    r_mid = max(r_tight * 2.0, min(0.55, 0.36))

    tight_patch = _crop_centered_box(y_plane, fx, fy, r_tight)
    mid_patch = _crop_centered_box(y_plane, fx, fy, r_mid)

    s_tight, tight_density = compute_patch_sharpness(tight_patch, center_weighted=True)
    s_mid, _ = compute_patch_sharpness(mid_patch, center_weighted=True)

    # Wide fallback covers 76% of frame; downsample 2x if >480px wide to keep compute sub-millisecond
    wide_patch = _crop_centered_box(y_plane, 0.5, 0.5, 0.76)
    if wide_patch.shape[1] > 480:
        wide_small = cv2.resize(
            wide_patch,
            (wide_patch.shape[1] // 2, max(16, wide_patch.shape[0] // 2)),
            interpolation=cv2.INTER_AREA,
        )
    else:
        wide_small = wide_patch
    s_wide, wide_density = compute_patch_sharpness(wide_small, center_weighted=False)
    return s_tight, s_mid, s_wide, max(tight_density, wide_density)


def fit_parabolic_peak(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
) -> float:
    """Exact 3-point Lagrange quadratic vertex clamped within [x0, x2] (handles non-uniform spacing)."""
    pts = sorted((p0, p1, p2), key=lambda p: p[0])
    (x0, y0), (x1, y1), (x2, y2) = pts
    if (x1 - x0) < 1e-4 or (x2 - x1) < 1e-4:
        return max(pts, key=lambda p: p[1])[0]
    denom = (x0 - x1) * (x0 - x2) * (x1 - x2)
    if abs(denom) < 1e-9:
        return max(pts, key=lambda p: p[1])[0]
    a = (x2 * (y1 - y0) + x1 * (y0 - y2) + x0 * (y2 - y1)) / denom
    b = (x2 * x2 * (y0 - y1) + x1 * x1 * (y2 - y0) + x0 * x0 * (y1 - y2)) / denom
    if not math.isfinite(a) or not math.isfinite(b) or a >= -1e-9:
        return max(pts, key=lambda p: p[1])[0]
    vx = -b / (2.0 * a)
    if not math.isfinite(vx):
        return max(pts, key=lambda p: p[1])[0]
    return max(x0, min(x2, vx))


def _select_winning_scale(
    samples: list[FocusSample],
    is_point_af: bool,
) -> tuple[str | None, RoiFallbackName]:
    """Select the tightest optical scale that exhibits a genuine sharpness peak.

    Rejects weak monitor-glare / blank-area ripples when a wider scale sees strong real texture.
    """
    if not samples:
        return None, "low_texture"

    wide_max = max(s.wide for s in samples)

    def _is_valid(scale: str, min_peak: float, min_ratio: float, reject_glare: bool = False) -> bool:
        vals = [s.score_for(scale) for s in samples]
        mx = max(vals)
        mn = min(vals)
        if mx < min_peak:
            return False
        if len(vals) >= 2 and (mx / max(mn, 1.0)) < min_ratio:
            return False
        if reject_glare and mx < WEAK_GLARE_MAX and wide_max > 0.0 and mx < wide_max * WEAK_GLARE_WIDE_RATIO:
            return False
        return True

    if is_point_af:
        if _is_valid("tight", TIGHT_TEXTURE_MIN, TIGHT_PEAK_RATIO, reject_glare=True):
            return "tight", "exact"
        if _is_valid("mid", TIGHT_TEXTURE_MIN, TIGHT_PEAK_RATIO, reject_glare=True):
            return "mid", "expanded_36pct"
        if _is_valid("wide", WIDE_TEXTURE_MIN, WIDE_PEAK_RATIO, reject_glare=False):
            return "wide", "full_frame"
        return None, "low_texture"

    # Full-frame AF prioritizes wide scene sharpness first, then center mid box
    if _is_valid("wide", WIDE_TEXTURE_MIN, WIDE_PEAK_RATIO, reject_glare=False):
        return "wide", "full_frame"
    if _is_valid("mid", TIGHT_TEXTURE_MIN, TIGHT_PEAK_RATIO, reject_glare=False):
        return "mid", "expanded_36pct"
    return None, "low_texture"


def _dist_cm_from_lp(lp: float) -> float | None:
    return round(100.0 / lp, 1) if lp > 0.05 else None


def run_smart_focus(
    sample_fn: Callable[[float, bool], FocusSample],
    *,
    af_range: str = "normal",
    current_lp: float | None = None,
    is_point_af: bool = True,
    force_full_scan: bool = False,
    sweep_fn: Callable[
        [list[float], Callable[[list[FocusSample]], bool] | None],
        list[FocusSample],
    ]
    | None = None,
) -> SmartFocusResult:
    """Execute fast hybrid optical-sharpness AF with pipelined VCM sweep and parabolic lock.

    When `sweep_fn` is supplied (PiCameraManager), multi-point batches (local flanks, coarse
    grid, fine flanks) are pipelined through the VCM without paying per-point queue flush
    latency, cutting total autofocus time by ~3-4x while keeping every sample lag-compensated.
    """
    rng = af_range if af_range in RANGE_BOUNDS else "normal"
    rmin, rmax = RANGE_BOUNDS[rng]
    grid = list(RANGE_GRIDS[rng])
    samples: list[FocusSample] = []
    primary_scale = "tight" if is_point_af else "wide"

    def _clamp(v: float) -> float:
        return round(max(rmin, min(rmax, float(v))), 3)

    def _take(target_lp: float, settle: bool) -> FocusSample:
        lp = _clamp(target_lp)
        s = sample_fn(lp, settle)
        samples.append(s)
        return s

    def _sweep(
        targets: list[float],
        early_stop_cb: Callable[[list[FocusSample]], bool] | None = None,
    ) -> list[FocusSample]:
        clamped = [_clamp(t) for t in targets]
        if not clamped:
            return []
        if sweep_fn is not None and len(clamped) >= 2:
            got = sweep_fn(clamped, early_stop_cb)
            samples.extend(got)
            return got
        got_seq: list[FocusSample] = []
        for t in clamped:
            s = _take(t, True)
            got_seq.append(s)
            if early_stop_cb is not None and early_stop_cb(got_seq):
                break
        return got_seq

    def _has_near(lp: float, tol: float = 0.35, require_settled: bool = False) -> bool:
        for s in samples:
            if abs(s.lp - lp) <= tol and (not require_settled or s.settled):
                return True
        return False

    method = "smart_full_scan"
    fallback_lp = _clamp(current_lp) if (current_lp is not None and rmin <= current_lp <= rmax) else _clamp(1.5)
    preferred_dir = 0  # +1 uphill towards macro, -1 uphill towards infinity

    # Stage A: Hot local 3-point probe when starting from a valid focal position
    if (
        not force_full_scan
        and current_lp is not None
        and rmin <= current_lp <= rmax
    ):
        d0 = _clamp(current_lp)
        s0 = _take(d0, True)
        step_local = 0.45
        d_lo = _clamp(d0 - step_local)
        d_hi = _clamp(d0 + step_local)
        flank_targets: list[float] = []
        if abs(d_lo - d0) >= 0.15:
            flank_targets.append(d_lo)
        if abs(d_hi - d0) >= 0.15:
            flank_targets.append(d_hi)
        flanks = _sweep(flank_targets)
        s_lo = flanks[0] if (len(flank_targets) >= 1 and abs(d_lo - d0) >= 0.15 and flanks) else s0
        s_hi = (
            flanks[-1]
            if (abs(d_hi - d0) >= 0.15 and len(flanks) >= len(flank_targets) and flanks)
            else s0
        )

        v0 = s0.score_for(primary_scale)
        v_lo = s_lo.score_for(primary_scale)
        v_hi = s_hi.score_for(primary_scale)
        min_hot_tex = TIGHT_TEXTURE_MIN * 1.5 if is_point_af else WIDE_TEXTURE_MIN * 1.5

        def _finish_local_lock(p_a: FocusSample, p_b: FocusSample, p_c: FocusSample) -> SmartFocusResult:
            d_opt = _clamp(
                fit_parabolic_peak(
                    (p_a.lp, p_a.score_for(primary_scale)),
                    (p_b.lp, p_b.score_for(primary_scale)),
                    (p_c.lp, p_c.score_for(primary_scale)),
                )
            )
            if abs(d_opt - samples[-1].lp) <= 0.04 and samples[-1].settled:
                s_fin = samples[-1]
            else:
                s_fin = _take(d_opt, True)
            best_s = max((p_a, p_b, p_c, s_fin), key=lambda s: s.score_for(primary_scale))
            if best_s is not s_fin and best_s.score_for(primary_scale) > s_fin.score_for(primary_scale) * 1.04:
                s_fin = _take(best_s.lp, True)
            return SmartFocusResult(
                ok=True,
                lens_position=round(s_fin.lp, 3),
                dist_cm=_dist_cm_from_lp(s_fin.lp),
                sharpness=s_fin.score_for(primary_scale),
                focus_fom=s_fin.fom,
                low_texture=False,
                roi_fallback="exact" if is_point_af else "full_frame",
                method="smart_local_3pt",
                samples=[[round(s.lp, 3), round(s.score_for(primary_scale), 1)] for s in samples],
            )

        if (
            s_lo is not s0
            and s_hi is not s0
            and v0 >= min_hot_tex
            and v0 >= v_lo
            and v0 >= v_hi
            and v0 >= min(v_lo, v_hi) * 1.04
        ):
            return _finish_local_lock(s_lo, s0, s_hi)

        # Near-peak 1-step confirm: when peak sits just slightly beyond d_lo or d_hi on a strong curve,
        # probe one extra step (+0.50 D) to bracket it immediately instead of jumping to 0.2 D!
        if s_lo is not s0 and s_hi is not s0 and max(v0, v_lo, v_hi) >= min_hot_tex:
            if v_hi >= v0 and v0 >= v_lo * 1.05:
                d_ext = _clamp(s_hi.lp + 0.50)
                if abs(d_ext - s_hi.lp) >= 0.15:
                    s_ext = _take(d_ext, True)
                    if s_ext.score_for(primary_scale) <= v_hi * 0.99:
                        return _finish_local_lock(s0, s_hi, s_ext)
                    preferred_dir = 1
                else:
                    return _finish_local_lock(s_lo, s0, s_hi)
            elif v_lo >= v0 and v0 >= v_hi * 1.05:
                d_ext = _clamp(s_lo.lp - 0.50)
                if abs(d_ext - s_lo.lp) >= 0.15:
                    s_ext = _take(d_ext, True)
                    if s_ext.score_for(primary_scale) <= v_lo * 0.99:
                        return _finish_local_lock(s_ext, s_lo, s0)
                    preferred_dir = -1
                else:
                    return _finish_local_lock(s_lo, s0, s_hi)

        if preferred_dir == 0 and max(v_lo, v_hi) >= min_hot_tex * 0.5:
            if v_hi > v_lo * 1.08 and v_hi >= v0:
                preferred_dir = 1
            elif v_lo > v_hi * 1.08 and v_lo >= v0:
                preferred_dir = -1

    # Stage B: Directional uphill pipelined sweep or full-range pipelined sweep with early-stop
    def _can_early_stop(seq: list[FocusSample], scale: str) -> bool:
        if len(seq) < 3:
            return False
        ordered = sorted(seq, key=lambda s: s.lp)
        scores = [s.score_for(scale) for s in seq]
        mx = max(scores)
        mn = min(scores)
        best_i = scores.index(mx)
        if best_i >= len(scores) - 1:
            return False
        if mx < STRONG_EARLY_STOP_SCORE or mx < max(mn, 1.0) * 1.35:
            return False
        # Stop promptly once we've strictly bracketed the peak on both sides and descended >= 18%
        ord_scores = [s.score_for(scale) for s in ordered]
        ord_best = ord_scores.index(max(ord_scores))
        if 0 < ord_best < len(ordered) - 1:
            left_drop = ord_scores[ord_best - 1] < mx * 0.88
            right_drop = ord_scores[ord_best + 1] < mx * 0.88
            if left_drop and right_drop and scores[-1] < mx * 0.82:
                return True
        return scores[-1] < mx * 0.68

    walk_found_strong_peak = False
    if preferred_dir != 0 and samples:
        method = "smart_directional"
        base_seq = list(samples)
        if preferred_dir > 0:
            anchor = max(s.lp for s in base_seq)
            ahead = [g for g in grid if g > anchor + 0.30 and not _has_near(g, tol=0.30)]
        else:
            anchor = min(s.lp for s in base_seq)
            ahead = [g for g in reversed(grid) if g < anchor - 0.30 and not _has_near(g, tol=0.30)]

        if ahead:
            got_walk = _sweep(
                ahead,
                early_stop_cb=lambda got: _can_early_stop(base_seq + got, primary_scale),
            )
            walk_seq = base_seq + got_walk
        else:
            walk_seq = base_seq

        sc = [s.score_for(primary_scale) for s in walk_seq]
        if max(sc) >= STRONG_EARLY_STOP_SCORE and max(sc) >= max(min(sc), 1.0) * 1.45:
            best_idx = sc.index(max(sc))
            if (0 < best_idx < len(sc) - 1) or (best_idx == len(sc) - 1 and sc[-1] >= sc[0] * 1.35):
                walk_found_strong_peak = True

    if not walk_found_strong_peak:
        method = "smart_full_scan"
        cur = samples[-1].lp if samples else fallback_lp
        ordered_grid = list(grid) if abs(cur - grid[0]) <= abs(cur - grid[-1]) else list(reversed(grid))
        remaining = [gp for gp in ordered_grid if not _has_near(gp, tol=0.32)]
        pre_existing = [s for s in samples]
        if remaining:
            _sweep(
                remaining,
                early_stop_cb=lambda got: _can_early_stop(got if len(got) >= 3 else pre_existing + got, primary_scale),
            )

    # Stage C: Select best textured optical scale (exact -> expanded 36% -> full frame -> low_texture)
    win_scale, roi_fallback = _select_winning_scale(samples, is_point_af=is_point_af)
    if win_scale is None:
        s_park = _take(fallback_lp, True)
        return SmartFocusResult(
            ok=False,
            lens_position=round(s_park.lp, 3),
            dist_cm=_dist_cm_from_lp(s_park.lp),
            sharpness=s_park.score_for("wide"),
            focus_fom=s_park.fom,
            low_texture=True,
            roi_fallback="low_texture",
            method=method,
            samples=[[round(s.lp, 3), round(s.score_for("wide"), 1)] for s in samples],
        )

    # Stage D: Fine pipelined parabolic refinement around coarse peak (+/-0.40 D)
    coarse_best = max(samples, key=lambda s: s.score_for(win_scale))
    p_best = coarse_best.lp
    fine_step = 0.40
    left_lp = _clamp(p_best - fine_step)
    right_lp = _clamp(p_best + fine_step)

    def _find_settled_near(target: float) -> FocusSample | None:
        best_match: FocusSample | None = None
        for s in samples:
            if s.settled and abs(s.lp - target) <= 0.18:
                if best_match is None or abs(s.lp - target) < abs(best_match.lp - target):
                    best_match = s
        return best_match

    missing_fine: list[float] = []
    s_left = _find_settled_near(left_lp) if abs(left_lp - p_best) >= 0.12 else None
    s_mid = coarse_best if coarse_best.settled else _find_settled_near(p_best)
    s_right = _find_settled_near(right_lp) if abs(right_lp - p_best) >= 0.12 else None

    if abs(left_lp - p_best) >= 0.12 and s_left is None:
        missing_fine.append(left_lp)
    if s_mid is None:
        missing_fine.append(p_best)
    if abs(right_lp - p_best) >= 0.12 and s_right is None:
        missing_fine.append(right_lp)

    if missing_fine:
        _sweep(missing_fine)

    s_mid = _find_settled_near(p_best) or coarse_best
    s_left = (_find_settled_near(left_lp) if abs(left_lp - s_mid.lp) >= 0.12 else None) or s_mid
    s_right = (_find_settled_near(right_lp) if abs(right_lp - s_mid.lp) >= 0.12 else None) or s_mid

    # If the best fine point landed on an outer flank and is still climbing strongly, step 1 hop further
    if s_right is not s_mid and s_right.score_for(win_scale) > s_mid.score_for(win_scale) * 1.04:
        ext_r = _clamp(s_right.lp + fine_step)
        if abs(ext_r - s_right.lp) >= 0.12 and _find_settled_near(ext_r) is None:
            s_ext_r = _take(ext_r, True)
            s_left, s_mid, s_right = s_mid, s_right, s_ext_r
    elif s_left is not s_mid and s_left.score_for(win_scale) > s_mid.score_for(win_scale) * 1.04:
        ext_l = _clamp(s_left.lp - fine_step)
        if abs(ext_l - s_left.lp) >= 0.12 and _find_settled_near(ext_l) is None:
            s_ext_l = _take(ext_l, True)
            s_left, s_mid, s_right = s_ext_l, s_left, s_mid

    fine_candidates = [s_left, s_mid, s_right]
    uniq: dict[float, FocusSample] = {}
    for s in fine_candidates:
        key = round(s.lp, 2)
        if key not in uniq or s.score_for(win_scale) > uniq[key].score_for(win_scale):
            uniq[key] = s
    ordered_fine = sorted(uniq.values(), key=lambda s: s.lp)

    if len(ordered_fine) == 3:
        d_opt = _clamp(
            fit_parabolic_peak(
                (ordered_fine[0].lp, ordered_fine[0].score_for(win_scale)),
                (ordered_fine[1].lp, ordered_fine[1].score_for(win_scale)),
                (ordered_fine[2].lp, ordered_fine[2].score_for(win_scale)),
            )
        )
    else:
        d_opt = max(ordered_fine, key=lambda s: s.score_for(win_scale)).lp

    if abs(d_opt - samples[-1].lp) <= 0.04 and samples[-1].settled:
        s_final = samples[-1]
    else:
        s_final = _take(d_opt, True)

    best_settled = max(
        (s for s in samples if s.settled),
        key=lambda s: s.score_for(win_scale),
        default=s_final,
    )
    if best_settled.score_for(win_scale) > s_final.score_for(win_scale) * 1.04:
        s_final = _take(best_settled.lp, True)

    return SmartFocusResult(
        ok=True,
        lens_position=round(s_final.lp, 3),
        dist_cm=_dist_cm_from_lp(s_final.lp),
        sharpness=s_final.score_for(win_scale),
        focus_fom=s_final.fom,
        low_texture=False,
        roi_fallback=roi_fallback,
        method=method,
        samples=[[round(s.lp, 3), round(s.score_for(win_scale), 1)] for s in samples],
    )
