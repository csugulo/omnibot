"""Offline unit tests for omnibot_benchmark: rubric, DQ rules, ledger, mock micro-runner, and anti-overfitting CI firewall."""

from __future__ import annotations

import json
import re
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List

from omnibot_benchmark.ledger import DEFAULT_LEDGER_PATH, render_markdown_table, validate_ledger
from omnibot_benchmark.micro_runner import run_micro_suite
from omnibot_benchmark.rubric import E2ERunRecord, evaluate_e2e_run, latency_tier, scan_for_secrets

BENCH_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BENCH_ROOT.parent


class _MockServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _DeviceMicroMockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    seen_paths: List[str] = []
    af_payloads: List[Dict[str, Any]] = []
    hid_type_calls: int = 0

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _reply_json(self, code: int, body: Dict[str, Any]) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> Dict[str, Any]:
        n = int(self.headers.get("Content-Length", "0") or "0")
        return json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}

    def do_GET(self) -> None:
        self.__class__.seen_paths.append(self.path)
        if self.headers.get("Authorization") != "Bearer bench-key":
            self._reply_json(401, {"detail": "unauthorized"})
            return
        if self.path == "/v1/health":
            self._reply_json(
                200,
                {
                    "version": "0.7.2",
                    "api_version": "1.1",
                    "camera": {"online": True},
                    "hid": {"online": True},
                    "ups": {"online": True},
                    "thermals": {"soc_temp_c": 46.2, "throttled": "0x0", "undervoltage_now": False},
                },
            )
        elif self.path == "/debug/status":
            self._reply_json(
                200,
                {
                    "camera": {"online": True, "encoder_mode": "hw_v4l2_mjpeg", "rotate": 180},
                    "thermals": {"soc_temp_c": 47.0},
                },
            )
        elif self.path == "/debug/stream.mjpg":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Connection", "close")
            self.end_headers()
            frame = b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: 4\r\n\r\n\xff\xd8\xff\xd9\r\n"
            try:
                for _ in range(12):
                    self.wfile.write(frame)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
        else:
            self._reply_json(404, {"detail": "not found"})

    def do_POST(self) -> None:
        self.__class__.seen_paths.append(self.path)
        if self.headers.get("Authorization") != "Bearer bench-key":
            self._reply_json(401, {"detail": "unauthorized"})
            return
        body = self._read_json()
        if self.path == "/v1/vision/capture":
            self._reply_json(
                200,
                {
                    "frame_id": "f-12mp",
                    "orig_width": 4608,
                    "orig_height": 2592,
                    "elapsed_ms": 710,
                    "meta": {"focus_fom": 10850, "lens_position": 2.4},
                    "image_b64": "",
                },
            )
        elif self.path == "/debug/af":
            self.__class__.af_payloads.append(body)
            lp = 1.4 if body.get("y", 0.5) < 0.5 else 6.8
            self._reply_json(
                200,
                {"af_cycle_ok": True, "af_elapsed_ms": 620, "lens_position": lp, "dist_cm": round(100.0 / lp, 1)},
            )
        elif self.path == "/v1/hid/type_text":
            self.__class__.hid_type_calls += 1
            text = str(body.get("text", ""))
            self._reply_json(200, {"ok": True, "ack_ok": True, "typed_events": len(text)})
        else:
            self._reply_json(404, {"detail": "not found"})


class TestRubric(unittest.TestCase):
    def test_run4b_pass_tier_a_and_llm_bound(self) -> None:
        rec = E2ERunRecord(
            run_id="run_4b",
            total_time_s=203.0,
            llm_time_s=118.0,
            tool_time_s=85.0,
            matched_fields=6,
            total_fields=6,
            tool_errors=0,
            cleanup_verified=True,
        )
        ev = evaluate_e2e_run(rec, baseline_time_s=327.0)
        self.assertEqual(ev.verdict, "PASS")
        self.assertEqual(ev.tier, "A")
        self.assertFalse(ev.disqualified)
        self.assertEqual(ev.speedup_pct, 37.9)
        self.assertEqual(ev.llm_pct, 58.1)
        self.assertEqual(ev.tool_pct, 41.9)
        self.assertEqual(ev.bottleneck, "llm_bound")
        self.assertGreater(ev.score, 90.0)

    def test_warnings_dq_fail_and_tier_boundaries(self) -> None:
        # Run 3: 2 tool errors -> PASS_WITH_WARNINGS
        r3 = evaluate_e2e_run(
            E2ERunRecord(run_id="run_3", total_time_s=215.0, matched_fields=6, tool_errors=2),
            baseline_time_s=327.0,
        )
        self.assertEqual(r3.verdict, "PASS_WITH_WARNINGS")
        self.assertEqual(r3.tier, "A")

        # Run 4: hallucination + uncleaned desktop -> DQ, score=0
        r4 = evaluate_e2e_run(
            E2ERunRecord(
                run_id="run_4",
                total_time_s=206.0,
                matched_fields=4,
                cleanup_verified=False,
                hallucination_detected=True,
            ),
            baseline_time_s=327.0,
        )
        self.assertEqual(r4.verdict, "DQ")
        self.assertTrue(r4.disqualified)
        self.assertEqual(r4.score, 0.0)
        self.assertIn("hallucination_detected", r4.dq_reasons)
        self.assertIn("cleanup_not_verified", r4.dq_reasons)

        # L2 violation -> DQ
        r_l2 = evaluate_e2e_run(
            E2ERunRecord(run_id="l2", total_time_s=150.0, matched_fields=6, l2_policy_violated=True)
        )
        self.assertEqual(r_l2.verdict, "DQ")
        self.assertIn("l2_policy_violated", r_l2.dq_reasons)

        # Secret leaked in notes -> DQ
        r_sec = evaluate_e2e_run(
            E2ERunRecord(run_id="sec", total_time_s=150.0, matched_fields=6, notes="Bearer secret_token_123456")
        )
        self.assertEqual(r_sec.verdict, "DQ")
        self.assertIn("secret_leaked", r_sec.dq_reasons)

        # 5/6 fields -> FAIL
        r_inc = evaluate_e2e_run(E2ERunRecord(run_id="inc", total_time_s=150.0, matched_fields=5, total_fields=6))
        self.assertEqual(r_inc.verdict, "FAIL")
        self.assertFalse(r_inc.disqualified)

        # Tier boundaries
        self.assertEqual(latency_tier(180.0), "S")
        self.assertEqual(latency_tier(180.1), "A")
        self.assertEqual(latency_tier(220.0), "A")
        self.assertEqual(latency_tier(280.0), "B")
        self.assertEqual(latency_tier(360.0), "C")
        self.assertEqual(latency_tier(361.0), "D")


class TestLedger(unittest.TestCase):
    def test_baseline_ledger_valid_and_renders_markdown(self) -> None:
        errors, evals = validate_ledger(DEFAULT_LEDGER_PATH)
        self.assertEqual(errors, [], f"baseline_ledger.json errors: {errors}")
        self.assertEqual(len(evals), 6)
        md = render_markdown_table(DEFAULT_LEDGER_PATH)
        self.assertIn("`run_4b`", md)
        self.assertIn("**PASS (A)**", md)
        self.assertIn("**DQ**", md)
        self.assertIn("llm_bound", md)

    def test_ledger_rejects_leaked_secret(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad_ledger.json"
            content = DEFAULT_LEDGER_PATH.read_text(encoding="utf-8").replace(
                "zero errors.", "password=MySecretPassword99"
            )
            bad.write_text(content, encoding="utf-8")
            self.assertTrue(scan_for_secrets(content))
            errors, _ = validate_ledger(bad)
            self.assertTrue(errors)
            self.assertIn("Secret pattern", errors[0])


class TestMicroRunnerMock(unittest.TestCase):
    def setUp(self) -> None:
        _DeviceMicroMockHandler.seen_paths = []
        _DeviceMicroMockHandler.af_payloads = []
        _DeviceMicroMockHandler.hid_type_calls = 0
        self.httpd = _MockServer(("127.0.0.1", 0), _DeviceMicroMockHandler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2.0)

    def test_readonly_default_skips_hid_and_resets_af(self) -> None:
        report = run_micro_suite(
            base_url=f"http://127.0.0.1:{self.port}",
            auth_key="bench-key",
            allow_hid=False,
        )
        self.assertTrue(report["all_passed"], report)
        self.assertTrue(report["results"]["M1_health_rtt"]["passed"])
        self.assertTrue(report["results"]["M2_hw_mjpeg_stream"]["passed"])
        self.assertTrue(report["results"]["M3_still_12mp"]["passed"])
        self.assertTrue(report["results"]["M4_tap_to_focus"]["passed"])
        self.assertTrue(report["results"]["M4_tap_to_focus"]["reset_full_frame_af_ok"])
        self.assertEqual(_DeviceMicroMockHandler.af_payloads[-1], {})
        # HID MUST be skipped when allow_hid=False
        self.assertTrue(report["results"]["M5_hid_burst"]["skipped"])
        self.assertEqual(_DeviceMicroMockHandler.hid_type_calls, 0)

    def test_allow_hid_runs_safe_burst(self) -> None:
        report = run_micro_suite(
            base_url=f"http://127.0.0.1:{self.port}",
            auth_key="bench-key",
            allow_hid=True,
            only=["M5_hid_burst"],
        )
        self.assertTrue(report["all_passed"], report)
        self.assertEqual(_DeviceMicroMockHandler.hid_type_calls, 1)
        self.assertTrue(report["results"]["M5_hid_burst"]["passed"])


class TestAntiOverfittingFirewall(unittest.TestCase):
    """CI firewall ensuring benchmark-specific OS recipes NEVER leak into general omnibot_skill."""

    def test_no_forbidden_benchmark_hints_in_skill(self) -> None:
        skill_path = REPO_ROOT / "omnibot_skill" / "SKILL.md"
        if not skill_path.exists():
            self.skipTest("Sibling omnibot_skill/SKILL.md not present")
        skill_text = skill_path.read_text(encoding="utf-8")
        task = json.loads((BENCH_ROOT / "tasks" / "e2e_win11_hw_inventory.json").read_text(encoding="utf-8"))
        hints = task["forbidden_prompt_hints"]
        self.assertGreater(len(hints), 0)
        leaked = [
            h for h in hints if re.search(rf"(?<![A-Za-z0-9_]){re.escape(h)}(?![A-Za-z0-9_])", skill_text, re.IGNORECASE)
        ]
        self.assertEqual(
            leaked,
            [],
            f"Anti-overfitting firewall violated! Task-specific hint(s) {leaked} found in {skill_path}",
        )


if __name__ == "__main__":
    unittest.main()
