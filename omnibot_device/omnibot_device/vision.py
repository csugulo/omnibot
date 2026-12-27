"""Computer-vision utilities: rotation, screen quad detection, homography rectification, ROI zoom, frame diff."""

from __future__ import annotations

import json
import math
import os
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .config import atomic_write_text


@dataclass
class ScreenCalibration:
    """Normalized [TL, TR, BR, BL] corners in [0, 1] relative to the rotated image."""

    corners_norm: list[list[float]]
    output_width: int = 1920
    output_height: int = 1080
    rotate: int = 180
    source: str = "manual"
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ScreenCalibration":
        corners = order_quad_points(np.asarray(data["corners_norm"], dtype=np.float32))
        return cls(
            corners_norm=[[round(float(x), 6), round(float(y), 6)] for x, y in corners],
            output_width=int(data.get("output_width", 1920)),
            output_height=int(data.get("output_height", 1080)),
            rotate=int(data.get("rotate", 180)),
            source=str(data.get("source", "manual")),
            updated_at=float(data.get("updated_at", 0.0)),
        )


def save_calibration(path: Path, calib: ScreenCalibration) -> None:
    atomic_write_text(path, json.dumps(calib.to_dict(), indent=2, ensure_ascii=False) + "\n")


def load_calibration(path: Path) -> ScreenCalibration | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or len(data.get("corners_norm", [])) != 4:
            return None
        return ScreenCalibration.from_dict(data)
    except Exception:
        return None


def delete_calibration(path: Path) -> bool:
    if path.exists():
        path.unlink()
        return True
    return False


def map_display_point_to_sensor_window(
    nx: float,
    ny: float,
    rotate: int,
    scaler_crop_max: tuple[int, int, int, int],
    box_ratio: float = 0.16,
    hw_flipped_180: bool = True,
) -> tuple[int, int, int, int]:
    """Map a normalized point in the rotated display image back to libcamera AfWindows sensor coordinates.

    When rotate=180 and libcamera hardware Transform(hflip=1, vflip=1) is active (hw_flipped_180=True),
    AfWindows already matches the hardware-flipped display orientation so no second inversion is applied.
    """
    x = max(0.0, min(1.0, float(nx)))
    y = max(0.0, min(1.0, float(ny)))
    if rotate == 180:
        sx, sy = (x, y) if hw_flipped_180 else (1.0 - x, 1.0 - y)
    elif rotate == 90:
        sx, sy = y, 1.0 - x
    elif rotate == 270:
        sx, sy = 1.0 - y, x
    else:
        sx, sy = x, y

    ox, oy, sw, sh = (int(v) for v in scaler_crop_max)
    bw = max(64, int(round(sw * box_ratio)))
    bh = max(64, int(round(sh * box_ratio)))
    cx = ox + int(round(sx * sw))
    cy = oy + int(round(sy * sh))
    wx = max(ox, min(ox + sw - bw, cx - bw // 2))
    wy = max(oy, min(oy + sh - bh, cy - bh // 2))
    return (wx, wy, bw, bh)


def apply_rotation(bgr: np.ndarray, rotate: int) -> np.ndarray:
    if rotate == 90:
        return cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    if rotate == 180:
        return cv2.rotate(bgr, cv2.ROTATE_180)
    if rotate == 270:
        return cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return bgr


def order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 points consistently as [top-left, top-right, bottom-right, bottom-left]."""
    arr = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    s = arr.sum(axis=1)
    diff = np.diff(arr, axis=1).reshape(4)
    tl = arr[int(np.argmin(s))]
    br = arr[int(np.argmax(s))]
    tr = arr[int(np.argmin(diff))]
    bl = arr[int(np.argmax(diff))]
    return np.stack([tl, tr, br, bl], axis=0)


def validate_normalized_corners(corners: list[list[float]]) -> list[list[float]]:
    """Validate and order 4 normalized points within [0, 1] ensuring non-degenerate quad area."""
    if len(corners) != 4:
        raise ValueError("corners must contain exactly 4 [x, y] points")
    pts = np.asarray(corners, dtype=np.float32)
    if pts.shape != (4, 2):
        raise ValueError("corners must have shape (4, 2)")
    if not np.all(np.isfinite(pts)):
        raise ValueError("corners must be finite numbers")
    pts = np.clip(pts, 0.0, 1.0)
    ordered = order_quad_points(pts)
    area = abs(cv2.contourArea(ordered))
    if area < 0.02:
        raise ValueError(f"selected screen quad area is too small ({area:.4f})")
    return [[round(float(x), 6), round(float(y), 6)] for x, y in ordered]


def detect_screen_corners(bgr: np.ndarray, min_area_ratio: float = 0.10) -> list[list[float]] | None:
    """Detect the largest rectangular display panel (bright or dark bezel) in a BGR image."""
    h, w = bgr.shape[:2]
    work_w = min(960, w)
    scale = work_w / float(w)
    work_h = max(1, int(round(h * scale)))
    small = cv2.resize(bgr, (work_w, work_h), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)

    # Combine bright-region Otsu, dark-region Otsu (open + close for dark monitor on bright wall), and Canny edges
    _, thresh_bright = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    _, thresh_dark = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    edges = cv2.Canny(blur, 45, 135)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
    k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
    candidates_masks = [
        cv2.morphologyEx(thresh_bright, cv2.MORPH_CLOSE, kernel, iterations=2),
        cv2.morphologyEx(thresh_dark, cv2.MORPH_OPEN, k_open, iterations=1),
        cv2.morphologyEx(thresh_dark, cv2.MORPH_CLOSE, kernel, iterations=2),
        cv2.dilate(edges, kernel, iterations=1),
    ]

    min_area = float(work_w * work_h) * min_area_ratio
    max_area = float(work_w * work_h) * 0.88
    best_quad: np.ndarray | None = None
    best_score = 0.0

    for mask in candidates_masks:
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:12]:
            area = cv2.contourArea(cnt)
            if area < min_area or area > max_area:
                continue
            peri = cv2.arcLength(cnt, True)
            for eps in (0.02, 0.03, 0.045, 0.06):
                approx = cv2.approxPolyDP(cnt, eps * peri, True)
                if len(approx) == 4 and cv2.isContourConvex(approx):
                    quad = order_quad_points(approx.reshape(4, 2))
                    # Reject degenerate slivers, full-frame walls, and strongly non-rectangular shapes
                    q_area = float(abs(cv2.contourArea(quad)))
                    if q_area < min_area or q_area > max_area:
                        continue
                    xs, ys = quad[:, 0], quad[:, 1]
                    bw = float(xs.max() - xs.min())
                    bh = float(ys.max() - ys.min())
                    if bh <= 1.0 or bw <= 1.0:
                        continue
                    aspect = bw / bh
                    if not (0.45 <= aspect <= 3.2):
                        continue
                    rectangularity = q_area / max(1.0, bw * bh)
                    if rectangularity < 0.65:
                        continue
                    touches = int(xs.min() < 0.02 * work_w) + int(xs.max() > 0.98 * work_w) + int(ys.min() < 0.02 * work_h) + int(ys.max() > 0.98 * work_h)
                    if touches >= 3:
                        continue
                    if touches >= 1 and q_area > float(work_w * work_h) * 0.65:
                        continue
                    border_weight = 1.4 if touches == 0 else (0.5 if touches == 1 else 0.3)
                    score = q_area * rectangularity * border_weight
                    if score > best_score:
                        best_score = score
                        best_quad = quad
                    break

    if best_quad is None:
        return None
    norm = np.empty_like(best_quad, dtype=np.float32)
    norm[:, 0] = np.clip(best_quad[:, 0] / float(work_w), 0.0, 1.0)
    norm[:, 1] = np.clip(best_quad[:, 1] / float(work_h), 0.0, 1.0)
    return [[round(float(x), 6), round(float(y), 6)] for x, y in norm]


def rectify_frame(
    bgr: np.ndarray,
    calib: ScreenCalibration,
    target_size: tuple[int, int] | None = None,
) -> np.ndarray:
    """Apply homography perspective warp using normalized corners scaled to bgr's actual dimensions."""
    h, w = bgr.shape[:2]
    src = np.asarray(calib.corners_norm, dtype=np.float32)
    src = order_quad_points(src)
    src_px = np.empty_like(src, dtype=np.float32)
    src_px[:, 0] = src[:, 0] * float(w)
    src_px[:, 1] = src[:, 1] * float(h)

    if target_size is not None:
        out_w, out_h = int(target_size[0]), int(target_size[1])
    else:
        out_w, out_h = int(calib.output_width), int(calib.output_height)
    dst_px = np.array(
        [[0.0, 0.0], [out_w - 1.0, 0.0], [out_w - 1.0, out_h - 1.0], [0.0, out_h - 1.0]],
        dtype=np.float32,
    )
    matrix = cv2.getPerspectiveTransform(src_px, dst_px)
    return cv2.warpPerspective(bgr, matrix, (out_w, out_h), flags=cv2.INTER_CUBIC)


def crop_roi_normalized(
    bgr: np.ndarray,
    x: float,
    y: float,
    w: float,
    h: float,
    max_width: int = 1600,
) -> tuple[np.ndarray, dict[str, int]]:
    """Crop a normalized ROI [x, y, w, h] clamped safely inside bgr."""
    img_h, img_w = bgr.shape[:2]
    x0 = max(0.0, min(1.0, float(x)))
    y0 = max(0.0, min(1.0, float(y)))
    rw = max(0.001, min(1.0 - x0, float(w)))
    rh = max(0.001, min(1.0 - y0, float(h)))

    px0 = int(round(x0 * img_w))
    py0 = int(round(y0 * img_h))
    px1 = max(px0 + 1, min(img_w, int(round((x0 + rw) * img_w))))
    py1 = max(py0 + 1, min(img_h, int(round((y0 + rh) * img_h))))

    crop = bgr[py0:py1, px0:px1]
    if max_width and crop.shape[1] > max_width:
        scale = max_width / float(crop.shape[1])
        new_h = max(1, int(round(crop.shape[0] * scale)))
        crop = cv2.resize(crop, (int(max_width), new_h), interpolation=cv2.INTER_AREA)

    return crop, {"x0": px0, "y0": py0, "x1": px1, "y1": py1, "orig_w": img_w, "orig_h": img_h}


def validate_ocr_roi(roi: list[float] | None) -> list[float] | None:
    """Validate normalized [x, y, w, h] OCR ROI."""
    if roi is None:
        return None
    if not isinstance(roi, (list, tuple)) or len(roi) != 4:
        raise ValueError("ocr_roi must be a 4-element list [x, y, w, h]")
    vals: list[float] = []
    for v in roi:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("ocr_roi elements must be finite numbers")
        fv = float(v)
        if not math.isfinite(fv):
            raise ValueError("ocr_roi elements must be finite numbers")
        vals.append(fv)
    x, y, w, h = vals
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and 0.0 < w <= 1.0 and 0.0 < h <= 1.0):
        raise ValueError("ocr_roi must satisfy 0<=x,y<=1 and 0<w,h<=1")
    return vals


def downsample_gray_320(bgr: np.ndarray) -> np.ndarray:
    """Downsample BGR frame to 320x180 float32 grayscale for fast frame-diff polling."""
    return cv2.cvtColor(
        cv2.resize(bgr, (320, 180), interpolation=cv2.INTER_AREA),
        cv2.COLOR_BGR2GRAY,
    ).astype(np.float32)


def compute_frame_diff_gray(prev_gray: np.ndarray, curr_gray: np.ndarray) -> float:
    return float(np.mean(np.abs(prev_gray - curr_gray)) / 255.0)


def compute_frame_diff(prev_bgr: np.ndarray, curr_bgr: np.ndarray) -> float:
    """Compute normalized mean absolute grayscale difference in [0.0, 1.0]."""
    return compute_frame_diff_gray(downsample_gray_320(prev_bgr), downsample_gray_320(curr_bgr))


def encode_jpeg(bgr: np.ndarray, quality: int = 85, max_width: int | None = None) -> bytes:
    """Encode BGR frame to JPEG bytes, optionally downscaling if wider than max_width."""
    img = bgr
    if max_width and img.shape[1] > max_width:
        scale = max_width / float(img.shape[1])
        new_h = max(1, int(round(img.shape[0] * scale)))
        img = cv2.resize(img, (int(max_width), new_h), interpolation=cv2.INTER_AREA)
    q = max(30, min(100, int(quality)))
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), q])
    if not ok:
        raise RuntimeError("cv2.imencode('.jpg') failed")
    return buf.tobytes()


def draw_debug_overlay(
    bgr: np.ndarray,
    calib: ScreenCalibration | None = None,
    show_grid: bool = True,
) -> np.ndarray:
    """Draw alignment guides and optional saved calibration quad on preview frame."""
    out = bgr.copy()
    h, w = out.shape[:2]
    if show_grid:
        for i in (1, 2):
            gx = int(w * i / 3)
            gy = int(h * i / 3)
            cv2.line(out, (gx, 0), (gx, h), (180, 220, 255), 1, cv2.LINE_AA)
            cv2.line(out, (0, gy), (w, gy), (180, 220, 255), 1, cv2.LINE_AA)
        mx, my = int(w * 0.05), int(h * 0.05)
        # OpenCV uses BGR ordering: sky-blue box and yellow center crosshair
        cv2.rectangle(out, (mx, my), (w - mx, h - my), (248, 189, 56), 2, cv2.LINE_AA)
        bl = 28
        for cx, cy, sx, sy in (
            (mx, my, 1, 1),
            (w - mx, my, -1, 1),
            (mx, h - my, 1, -1),
            (w - mx, h - my, -1, -1),
        ):
            cv2.line(out, (cx, cy), (cx + sx * bl, cy), (74, 222, 128), 3, cv2.LINE_AA)
            cv2.line(out, (cx, cy), (cx, cy + sy * bl), (74, 222, 128), 3, cv2.LINE_AA)
        cx, cy = w // 2, h // 2
        cv2.line(out, (cx - 18, cy), (cx + 18, cy), (21, 204, 250), 2, cv2.LINE_AA)
        cv2.line(out, (cx, cy - 18), (cx, cy + 18), (21, 204, 250), 2, cv2.LINE_AA)

    if calib is not None and len(calib.corners_norm) == 4:
        pts = np.array([[int(x * w), int(y * h)] for x, y in calib.corners_norm], dtype=np.int32)
        cv2.polylines(out, [pts], True, (34, 197, 94), 2, cv2.LINE_AA)
        for idx, (px, py) in enumerate(pts):
            cv2.circle(out, (int(px), int(py)), 6, (34, 197, 94), -1, cv2.LINE_AA)
            cv2.putText(
                out,
                str(idx + 1),
                (int(px) + 8, int(py) - 6),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (34, 197, 94),
                2,
                cv2.LINE_AA,
            )
    return out


def make_calibration(
    corners_norm: list[list[float]],
    rotate: int,
    source: str,
    output_width: int = 1920,
    output_height: int = 1080,
) -> ScreenCalibration:
    ordered = validate_normalized_corners(corners_norm)
    return ScreenCalibration(
        corners_norm=ordered,
        output_width=int(output_width),
        output_height=int(output_height),
        rotate=int(rotate),
        source=source,
        updated_at=time.time(),
    )


def run_ocr_bgr(
    bgr: np.ndarray,
    roi: list[float] | None = None,
    lang: str = "eng",
    max_dim: int = 1800,
    mode: str = "general",
    omp_threads: int | None = None,
    auto_rectify: bool = True,
) -> dict[str, Any]:
    """Run local Tesseract OCR on an internal copy of bgr without mutating the source image.

    mode="general": Natural/real-world text (no screen-quad warp, no dark-theme auto-inversion).
    mode="screen":  Computer display text (optional auto screen-quad rectification when roi is
                    None, auto_rectify=True, and frame is large + dark-theme auto-inversion).
    """
    t0 = time.monotonic()
    norm_mode = str(mode or "general").strip().lower()
    if norm_mode not in ("general", "screen"):
        raise ValueError(f"Unsupported ocr_mode: {mode!r} (expected 'general' or 'screen')")
    valid_roi = validate_ocr_roi(roi)

    auto_rectified = False
    screen_box: list[float] | None = None
    inverted = False
    try:
        img = bgr
        if valid_roi is not None:
            rx, ry, rw, rh = valid_roi
            img, _ = crop_roi_normalized(img, rx, ry, rw, rh, max_width=max_dim)
        elif norm_mode == "screen" and auto_rectify and max(img.shape[:2]) >= 1600:
            corners = detect_screen_corners(img)
            if corners is not None:
                xs = [pt[0] for pt in corners]
                ys = [pt[1] for pt in corners]
                bx0, bx1 = max(0.0, min(xs)), min(1.0, max(xs))
                by0, by1 = max(0.0, min(ys)), min(1.0, max(ys))
                bw, bh = bx1 - bx0, by1 - by0
                area_ratio = bw * bh
                if 0.12 <= area_ratio <= 0.88:
                    target_w = min(1600, max_dim)
                    target_h = max(480, int(round(target_w * 9.0 / 16.0)))
                    calib = ScreenCalibration(
                        corners_norm=corners,
                        output_width=target_w,
                        output_height=target_h,
                        rotate=0,
                        source="auto_ocr",
                    )
                    img = rectify_frame(img, calib, target_size=(target_w, target_h))
                    auto_rectified = True
                    screen_box = [round(bx0, 4), round(by0, 4), round(bw, 4), round(bh, 4)]

        h, w = img.shape[:2]
        if w < 1100 and w > 0:
            scale = min(2.0, 1600.0 / float(w), float(max_dim) / float(max(h, w)))
            if scale > 1.05:
                img = cv2.resize(
                    img,
                    (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                    interpolation=cv2.INTER_CUBIC,
                )
        h, w = img.shape[:2]
        if max(h, w) > max_dim:
            scale = max_dim / float(max(h, w))
            img = cv2.resize(
                img,
                (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                interpolation=cv2.INTER_AREA,
            )

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img.copy()
        if norm_mode == "screen":
            gh, gw = gray.shape[:2]
            ch0, ch1 = gh // 6, max(gh // 6 + 1, (5 * gh) // 6)
            cw0, cw1 = gw // 6, max(gw // 6 + 1, (5 * gw) // 6)
            center_median = float(np.median(gray[ch0:ch1, cw0:cw1]))
            if center_median < 125.0:
                gray = 255 - gray
                inverted = True

        clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
        blurred = cv2.GaussianBlur(enhanced, (0, 0), 1.0)
        sharpened = cv2.addWeighted(enhanced, 1.35, blurred, -0.35, 0)
        # Uncompressed BMP eliminates 80-150ms PNG zlib encode overhead on Pi 4B
        ok, img_buf = cv2.imencode(".bmp", sharpened)
        if not ok:
            return {
                "ok": False,
                "text": "",
                "mode": norm_mode,
                "inverted": inverted,
                "auto_screen_rectified": auto_rectified,
                "error": "cv2.imencode('.bmp') failed",
            }

        threads = str(int(omp_threads)) if omp_threads is not None else os.getenv("OMNIBOT_OCR_THREADS", "2")
        env = dict(os.environ)
        env["OMP_THREAD_LIMIT"] = threads

        proc = subprocess.run(
            ["tesseract", "stdin", "stdout", "--oem", "1", "--psm", "6", "-l", lang],
            input=img_buf.tobytes(),
            capture_output=True,
            timeout=8.0,
            env=env,
        )
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()[:300]
            return {
                "ok": False,
                "text": "",
                "mode": norm_mode,
                "inverted": inverted,
                "auto_screen_rectified": auto_rectified,
                "error": f"tesseract_rc_{proc.returncode}: {err}",
            }

        raw_text = proc.stdout.decode("utf-8", errors="replace")
        lines = [ln.rstrip() for ln in raw_text.splitlines()]
        cleaned_lines: list[str] = []
        blank_run = 0
        for ln in lines:
            if not ln.strip():
                blank_run += 1
                if blank_run <= 1:
                    cleaned_lines.append("")
            else:
                blank_run = 0
                cleaned_lines.append(ln)
        cleaned = "\n".join(cleaned_lines).strip()
        truncated = False
        if len(cleaned) > 4000:
            cleaned = cleaned[:4000]
            truncated = True
        out: dict[str, Any] = {
            "ok": True,
            "text": cleaned,
            "chars": len(cleaned),
            "truncated": truncated,
            "lang": lang,
            "mode": norm_mode,
            "inverted": inverted,
            "auto_screen_rectified": auto_rectified,
            "elapsed_ms": int((time.monotonic() - t0) * 1000),
        }
        if screen_box is not None:
            out["screen_box"] = screen_box
        return out
    except Exception as exc:
        return {
            "ok": False,
            "text": "",
            "mode": norm_mode,
            "inverted": inverted,
            "auto_screen_rectified": auto_rectified,
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_ms": int((time.monotonic() - t0) * 1000),
        }
