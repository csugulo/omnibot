"""Non-destructive device-side micro-benchmark runner for omnibot_device (stdlib only, read-only by default)."""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import socket
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

XDG_KEY_FILE = Path.home() / ".config" / "omnibot" / "auth.key"
DEFAULT_KEY_FILE = Path.home() / ".gemini" / "config" / "secrets" / "omnibot.key"
DEFAULT_SUITE_PATH = Path(__file__).resolve().parent.parent / "tasks" / "micro_suite.json"


def resolve_auth_key(auth_key: Optional[str] = None, key_file: Optional[Path] = None) -> str:
    """Resolve AuthKey following omnibot_mcp precedence."""
    if auth_key and auth_key.strip():
        return auth_key.strip()
    env_key = os.getenv("OMNIBOT_AUTH_KEY", "").strip()
    if env_key:
        return env_key

    candidates: List[Path] = []
    if key_file is not None:
        candidates.append(key_file)
    env_file = os.getenv("OMNIBOT_AUTH_KEY_FILE", "").strip()
    if env_file:
        candidates.append(Path(env_file).expanduser())
    candidates.append(XDG_KEY_FILE)
    candidates.append(DEFAULT_KEY_FILE)

    for p in candidates:
        if p.exists():
            val = p.read_text(encoding="utf-8").strip()
            if val:
                return val
    raise RuntimeError(
        f"Missing OmniBot AuthKey. Pass --auth-key, set OMNIBOT_AUTH_KEY, or place key at {XDG_KEY_FILE}."
    )


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    idx = (len(ordered) - 1) * (pct / 100.0)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return round(ordered[lo], 2)
    frac = idx - lo
    return round(ordered[lo] * (1.0 - frac) + ordered[hi] * frac, 2)


class _DirectDeviceHTTP:
    """Minimal proxy-bypassing HTTP/1.1 Keep-Alive client with cached IPv4 resolution."""

    def __init__(self, base_url: str, auth_key: str) -> None:
        norm = base_url.strip().rstrip("/")
        parsed = urllib.parse.urlsplit(norm)
        if parsed.scheme != "http" or not parsed.hostname:
            raise ValueError(f"Expected http://<host>:<port> URL, got {base_url!r}")
        self.base_url = norm
        self.host = parsed.hostname
        self.port = parsed.port or 80
        self.netloc = parsed.netloc
        self.prefix = parsed.path.rstrip("/")
        self.auth_key = auth_key
        self._ip = self._resolve_ipv4()
        self._conn: Optional[http.client.HTTPConnection] = None

    def _resolve_ipv4(self) -> str:
        try:
            infos = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)
            return infos[0][4][0]
        except OSError:
            return self.host

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def __enter__(self) -> "_DirectDeviceHTTP":
        return self

    def __exit__(self, _et: Any, _ev: Any, _tb: Any) -> None:
        self.close()

    def request_json(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        timeout: float = 20.0,
    ) -> tuple[Dict[str, Any], float]:
        req_path = f"{self.prefix}{path}" if self.prefix else path
        headers = {
            "Host": self.netloc,
            "Authorization": f"Bearer {self.auth_key}",
            "Accept": "application/json",
            "Connection": "keep-alive",
        }
        body_bytes: Optional[bytes] = None
        if payload is not None:
            body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"

        t0 = time.monotonic()
        if self._conn is None:
            self._conn = http.client.HTTPConnection(self._ip, self.port, timeout=timeout)
        else:
            self._conn.timeout = timeout
            if self._conn.sock is not None:
                self._conn.sock.settimeout(timeout)

        try:
            self._conn.request(method.upper(), req_path, body=body_bytes, headers=headers)
            resp = self._conn.getresponse()
            raw = resp.read()
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            status = resp.status
            if resp.will_close:
                self.close()
        except Exception:
            self.close()
            raise

        text = raw.decode("utf-8", errors="replace")
        if status >= 400:
            raise RuntimeError(f"HTTP {status} {method} {path}: {text[:300]}")
        data = json.loads(text) if text.strip() else {}
        return data, round(elapsed_ms, 2)

    def sample_mjpeg_stream(self, duration_s: float = 2.0, timeout: float = 5.0) -> Dict[str, Any]:
        """Open a dedicated socket to /debug/stream.mjpg; start FPS timer on first frame to exclude cold startup."""
        req_path = f"{self.prefix}/debug/stream.mjpg" if self.prefix else "/debug/stream.mjpg"
        conn = http.client.HTTPConnection(self._ip, self.port, timeout=timeout)
        frames = 0
        total_bytes = 0
        buf = b""
        t_connect = time.monotonic()
        t_first_frame: Optional[float] = None
        hard_deadline = t_connect + max(3.5, float(duration_s) + 3.0)
        sample_deadline = hard_deadline
        try:
            conn.request(
                "GET",
                req_path,
                headers={"Host": self.netloc, "Authorization": f"Bearer {self.auth_key}"},
            )
            resp = conn.getresponse()
            if resp.status >= 400:
                raise RuntimeError(f"HTTP {resp.status} GET {req_path}")
            while time.monotonic() < min(hard_deadline, sample_deadline):
                chunk = resp.read(16384)
                if not chunk:
                    break
                total_bytes += len(chunk)
                buf += chunk
                count = buf.count(b"--frame")
                if count > 0:
                    if t_first_frame is None:
                        t_first_frame = time.monotonic()
                        sample_deadline = t_first_frame + max(0.5, float(duration_s))
                    frames += count
                    buf = buf[-16:]
        except (socket.timeout, TimeoutError):
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass
        now = time.monotonic()
        startup_ms = round((t_first_frame - t_connect) * 1000.0, 1) if t_first_frame is not None else None
        elapsed_s = max(0.001, (now - t_first_frame) if t_first_frame is not None else (now - t_connect))
        return {
            "frames_received": frames,
            "bytes_received": total_bytes,
            "first_frame_ms": startup_ms,
            "sample_elapsed_s": round(elapsed_s, 3),
            "measured_fps": round(frames / elapsed_s, 1),
        }


def run_micro_suite(
    base_url: str,
    auth_key: str,
    allow_hid: bool = False,
    suite_path: Path = DEFAULT_SUITE_PATH,
    only: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Execute enabled micro-benchmarks and return a structured report (zero secrets)."""
    suite = json.loads(suite_path.read_text(encoding="utf-8"))
    by_id = {b["id"]: b for b in suite.get("benchmarks", [])}
    selected = set(only) if only else None

    results: Dict[str, Any] = {}
    all_passed = True

    def _want(bid: str) -> bool:
        return selected is None or bid in selected

    with _DirectDeviceHTTP(base_url, auth_key) as http_cli:
        # M1: Health RTT & telemetry (1 warmup call to separate cold TCP/cache miss from steady Keep-Alive RTT)
        if _want("M1_health_rtt") and "M1_health_rtt" in by_id:
            spec = by_id["M1_health_rtt"]
            iters = int(spec.get("iterations", 10))
            last_health, cold_ms = http_cli.request_json("GET", "/v1/health", timeout=10.0)
            rtts: List[float] = []
            for _ in range(iters):
                last_health, dt = http_cli.request_json("GET", "/v1/health", timeout=10.0)
                rtts.append(dt)
            p50 = _percentile(rtts, 50)
            p95 = _percentile(rtts, 95)
            thermals = last_health.get("thermals") or {}
            uv = bool(thermals.get("undervoltage_now", False))
            passed = (p95 <= float(spec["pass_criteria"]["p95_ms_max"])) and (not uv)
            all_passed = all_passed and passed
            results["M1_health_rtt"] = {
                "passed": passed,
                "iterations": iters,
                "cold_first_ms": cold_ms,
                "p50_ms": p50,
                "p95_ms": p95,
                "version": last_health.get("version"),
                "api_version": last_health.get("api_version"),
                "camera_online": bool((last_health.get("camera") or {}).get("online")),
                "hid_online": bool((last_health.get("hid") or {}).get("online")),
                "ups_online": bool((last_health.get("ups") or {}).get("online")),
                "throttled": thermals.get("throttled"),
                "undervoltage_now": uv,
            }

        # M2: HW MJPEG stream throughput
        if _want("M2_hw_mjpeg_stream") and "M2_hw_mjpeg_stream" in by_id:
            spec = by_id["M2_hw_mjpeg_stream"]
            dur_s = float(spec.get("sample_duration_s", 2.0))
            stream_stats = http_cli.sample_mjpeg_stream(duration_s=dur_s)
            status_after, _ = http_cli.request_json("GET", "/debug/status", timeout=10.0)
            cam = status_after.get("camera") or {}
            thermals = status_after.get("thermals") or {}
            enc_mode = cam.get("encoder_mode")
            rot = cam.get("rotate", 0)
            min_frames = int(spec["pass_criteria"].get("min_frames_received", 5))
            passed = stream_stats["frames_received"] >= min_frames
            if rot in (0, 180) and enc_mode not in ("hw_v4l2_mjpeg", "mock", "idle"):
                passed = False
            all_passed = all_passed and passed
            results["M2_hw_mjpeg_stream"] = {
                "passed": passed,
                "encoder_mode": enc_mode,
                "rotate": rot,
                "soc_temp_c": thermals.get("soc_temp_c"),
                **stream_stats,
            }

        # M3: 12MP High-Res Still Capture
        if _want("M3_still_12mp") and "M3_still_12mp" in by_id:
            spec = by_id["M3_still_12mp"]
            iters = int(spec.get("iterations", 3))
            body = dict(spec.get("request_body") or {"highres": True, "rectify": False, "autofocus": True})
            server_ms: List[float] = []
            client_ms: List[float] = []
            foms: List[int] = []
            lps: List[float] = []
            orig_res = [0, 0]
            for _ in range(iters):
                cap, dt = http_cli.request_json("POST", "/v1/vision/capture", payload=body, timeout=30.0)
                server_ms.append(float(cap.get("elapsed_ms", dt)))
                client_ms.append(dt)
                orig_res = [int(cap.get("orig_width", 0)), int(cap.get("orig_height", 0))]
                meta = cap.get("meta") or {}
                if meta.get("focus_fom") is not None:
                    foms.append(int(meta["focus_fom"]))
                if meta.get("lens_position") is not None:
                    lps.append(float(meta["lens_position"]))
            p50_srv = _percentile(server_ms, 50)
            passed = p50_srv <= float(spec["pass_criteria"]["server_elapsed_ms_max"])
            all_passed = all_passed and passed
            results["M3_still_12mp"] = {
                "passed": passed,
                "iterations": iters,
                "server_elapsed_ms_p50": p50_srv,
                "client_rtt_ms_p50": _percentile(client_ms, 50),
                "orig_resolution": orig_res,
                "focus_fom_avg": round(sum(foms) / len(foms), 1) if foms else None,
                "lens_position_avg": round(sum(lps) / len(lps), 3) if lps else None,
            }

        # M4: Tap-to-Focus Window AF (ALWAYS resets full-frame AF in finally!)
        if _want("M4_tap_to_focus") and "M4_tap_to_focus" in by_id:
            spec = by_id["M4_tap_to_focus"]
            pts = list(spec.get("points") or [{"label": "center", "x": 0.5, "y": 0.5}])
            runs: List[Dict[str, Any]] = []
            reset_ok = False
            try:
                for pt in pts:
                    af_res, dt = http_cli.request_json(
                        "POST", "/debug/af", payload={"x": pt["x"], "y": pt["y"]}, timeout=15.0
                    )
                    runs.append(
                        {
                            "label": pt.get("label", "pt"),
                            "af_cycle_ok": bool(af_res.get("af_cycle_ok", True)),
                            "af_elapsed_ms": int(af_res.get("af_elapsed_ms", dt)),
                            "lens_position": af_res.get("lens_position"),
                            "dist_cm": af_res.get("dist_cm"),
                        }
                    )
            finally:
                try:
                    http_cli.request_json("POST", "/debug/af", payload={}, timeout=15.0)
                    reset_ok = True
                except Exception:
                    reset_ok = False
            max_ms = max((r["af_elapsed_ms"] for r in runs), default=0)
            all_ok = all(r["af_cycle_ok"] for r in runs) and reset_ok
            passed = all_ok and max_ms <= float(spec["pass_criteria"]["af_elapsed_ms_max"])
            all_passed = all_passed and passed
            results["M4_tap_to_focus"] = {
                "passed": passed,
                "all_cycles_ok": all_ok,
                "reset_full_frame_af_ok": reset_ok,
                "af_elapsed_ms_max": max_ms,
                "points": runs,
            }

        # M5: CH9329 HID Typing Burst (DISABLED BY DEFAULT; requires explicit --allow-hid)
        if _want("M5_hid_burst") and "M5_hid_burst" in by_id:
            spec = by_id["M5_hid_burst"]
            if not allow_hid:
                results["M5_hid_burst"] = {
                    "skipped": True,
                    "reason": "Safety gate: pass --allow-hid to run mutating CH9329 typing benchmark",
                }
            else:
                text = str(spec["safe_test_payload"])
                if "\n" in text or "\r" in text:
                    raise ValueError("M5 safe_test_payload must never contain newline/CR characters")
                req_body = dict(spec.get("request_body") or {})
                req_body["text"] = text
                req_body["press_enter"] = False
                res, dt_ms = http_cli.request_json("POST", "/v1/hid/type_text", payload=req_body, timeout=30.0)
                typed = int(res.get("typed_events", 0))
                ms_per_char = round(dt_ms / max(1, len(text)), 2)
                ack_ok = bool(res.get("ack_ok", False))
                passed = (
                    ack_ok
                    and typed == len(text)
                    and ms_per_char <= float(spec["pass_criteria"]["ms_per_char_max"])
                )
                all_passed = all_passed and passed
                results["M5_hid_burst"] = {
                    "passed": passed,
                    "ack_ok": ack_ok,
                    "chars": len(text),
                    "typed_events": typed,
                    "elapsed_ms": dt_ms,
                    "ms_per_char": ms_per_char,
                }

    return {
        "suite_id": suite.get("suite_id", "omnibot_micro_suite_v1"),
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "target_url": base_url.strip().rstrip("/"),
        "allow_hid": allow_hid,
        "all_passed": all_passed,
        "results": results,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="OmniBot-Pi device-side micro-benchmark runner (read-only by default)")
    parser.add_argument("--url", default=os.getenv("OMNIBOT_URL", "http://raspi.local:8765"), help="Device base URL")
    parser.add_argument("--auth-key", default=None, help="Explicit AuthKey (prefer env/keyfile)")
    parser.add_argument("--key-file", type=Path, default=None, help="Path to AuthKey file")
    parser.add_argument("--allow-hid", action="store_true", help="Explicitly allow M5 CH9329 typing benchmark")
    parser.add_argument("--only", nargs="+", default=None, help="Run only specified benchmark IDs")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON output file path")
    args = parser.parse_args(argv)

    key = resolve_auth_key(auth_key=args.auth_key, key_file=args.key_file)
    report = run_micro_suite(
        base_url=args.url,
        auth_key=key,
        allow_hid=bool(args.allow_hid),
        only=args.only,
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
