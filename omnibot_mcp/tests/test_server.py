"""End-to-end stdio subprocess tests for omnibot_mcp.server against a local mock ThreadingHTTPServer."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

FAKE_JPEG = b"\xff\xd8\xff\xe0MOCKJPEGDATA\xff\xd9"
FAKE_JPEG_B64 = base64.b64encode(FAKE_JPEG).decode("ascii")
REPO_ROOT = str(Path(__file__).resolve().parent.parent)
MOCK_DAEMON_VERSION = "0.8.0"

EXPECTED_TOOLS = {
    "omni_discover",
    "omni_health",
    "omni_capture",
    "omni_zoom",
    "omni_wait_stable",
    "omni_calibrate_screen",
    "omni_focus",
    "omni_press_keys",
    "omni_run_sequence",
    "omni_spam_key",
    "omni_type_text",
    "omni_mouse_rel",
    "omni_mouse_abs",
    "omni_release_all",
    "omni_estop",
}


class _DaemonThreadingServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _DaemonMockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    estop_locked = False

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _reply(self, code: int, body: Dict[str, Any]) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        if self.headers.get("Authorization") != "Bearer unit-secret":
            self._reply(401, {"detail": "unauthorized"})
            return
        if self.path == "/v1/health":
            self._reply(
                200,
                {
                    "service": "omnibot-daemon",
                    "stage": 3,
                    "version": MOCK_DAEMON_VERSION,
                    "api_version": "1.1",
                    "keepalive_timeout_s": 300,
                },
            )
        elif self.path == "/v1/vision/calibration":
            self._reply(200, {"calibrated": False, "calibration": None})
        else:
            self._reply(404, {"detail": "not found"})

    def do_DELETE(self) -> None:
        if self.path == "/v1/vision/calibration":
            self._reply(200, {"ok": True, "deleted": False, "calibrated": False})
        else:
            self._reply(404, {"detail": "not found"})

    def do_POST(self) -> None:
        if self.headers.get("Authorization") != "Bearer unit-secret":
            self._reply(401, {"detail": "unauthorized"})
            return
        body = self._read_json()

        if self.path == "/v1/vision/capture":
            self._reply(
                200,
                {
                    "frame_id": "fid-1234",
                    "orig_width": 4608,
                    "orig_height": 2592,
                    "rectified": False,
                    "echo_ocr_mode": body.get("ocr_mode"),
                    "image_b64": FAKE_JPEG_B64,
                },
            )
        elif self.path == "/v1/vision/zoom":
            self._reply(
                200,
                {
                    "frame_id": body.get("frame_id", "fid-1234"),
                    "crop_width": 800,
                    "crop_height": 400,
                    "image_b64": FAKE_JPEG_B64,
                },
            )
        elif self.path == "/v1/vision/zoom_batch":
            crops = []
            for idx, _ in enumerate(body.get("boxes", [])):
                item: Dict[str, Any] = {"index": idx, "crop_width": 400, "crop_height": 300, "image_b64": FAKE_JPEG_B64}
                if body.get("ocr"):
                    item["ocr"] = {"ok": True, "text": f"crop-{idx}"}
                crops.append(item)
            self._reply(200, {"frame_id": body.get("frame_id", "fid-1234"), "rectified": False, "crops": crops})
        elif self.path == "/v1/hid/batch":
            self._reply(
                200,
                {
                    "ok": True,
                    "steps_executed": len(body.get("steps", [])),
                    "total_steps": len(body.get("steps", [])),
                    "frame_id": "fid-batch",
                    "image_b64": FAKE_JPEG_B64,
                },
            )
        elif self.path == "/v1/hid/keys":
            if "F10" in body.get("keys", []) or "f10" in body.get("keys", []):
                if not body.get("confirm_token"):
                    self._reply(
                        409,
                        {
                            "detail": {
                                "error": "l2_confirmation_required",
                                "reason": "L2 high-risk key: F10",
                                "confirm_token": "tok-f10-once",
                                "expires_in_s": 60,
                                "action_summary": "f10",
                            }
                        },
                    )
                    return
            res_k: Dict[str, Any] = {"ok": True, "ack_ok": True, "keys": body.get("keys")}
            if body.get("capture_after"):
                res_k["frame_id"] = "fid-keycap"
                res_k["image_b64"] = FAKE_JPEG_B64
            self._reply(200, res_k)
        elif self.path == "/v1/hid/spam_key":
            res: Dict[str, Any] = {
                "ok": True,
                "keys": body.get("keys", ["f2", "delete"]),
                "beats_sent": 10,
                "ack_ok_count": 10,
                "ack_fail_count": 0,
                "stop_reason": "duration_elapsed",
            }
            if body.get("capture_after"):
                res["frame_id"] = "fid-spam"
                res["image_b64"] = FAKE_JPEG_B64
            self._reply(200, res)
        elif self.path in ("/v1/hid/mouse_rel", "/v1/hid/mouse_abs"):
            if self.__class__.estop_locked:
                self._reply(423, {"detail": {"error": "estop_active", "reason": "test_lock"}})
            else:
                out_m: Dict[str, Any] = {
                    "ok": True,
                    "ack_ok": True,
                    "echo_ocr": body.get("ocr"),
                    "echo_ocr_mode": body.get("ocr_mode"),
                    "echo_ocr_roi": body.get("ocr_roi"),
                }
                if body.get("capture_after"):
                    out_m["frame_id"] = "fid-mouse"
                    out_m["image_b64"] = FAKE_JPEG_B64
                self._reply(200, out_m)
        elif self.path == "/v1/system/estop":
            self.__class__.estop_locked = True
            self._reply(200, {"ok": True, "estop_active": True})
        elif self.path == "/v1/system/estop/clear":
            self.__class__.estop_locked = False
            self._reply(200, {"ok": True, "estop_active": False})
        elif self.path == "/v1/vision/calibrate":
            self._reply(200, {"ok": True, "calibration": {"source": body.get("mode")}})
        elif self.path == "/v1/vision/focus":
            self._reply(
                200,
                {
                    "ok": True,
                    "action": body.get("action", "auto"),
                    "lens_position": body.get("lens_position", 2.7),
                    "dist_cm": 37.0,
                    "sharpness": 18500.0,
                    "low_texture": False,
                    "roi_fallback": "exact" if ("x" in body and "y" in body) else "full_frame",
                    "af_window_norm": [body["x"], body["y"]] if ("x" in body and "y" in body) else None,
                    "af_elapsed_ms": 220,
                    "method": "manual" if body.get("action") == "manual" else "smart_local_3pt",
                },
            )
        else:
            self._reply(404, {"detail": "not found"})


class TestMCPStdioServer(unittest.TestCase):
    def setUp(self) -> None:
        _DaemonMockHandler.estop_locked = False
        self.httpd = _DaemonThreadingServer(("127.0.0.1", 0), _DaemonMockHandler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

        env = os.environ.copy()
        env["PYTHONPATH"] = REPO_ROOT
        env["OMNIBOT_URL"] = f"http://127.0.0.1:{self.port}"
        env["OMNIBOT_AUTH_KEY"] = "unit-secret"
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "omnibot_mcp.server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )

    def tearDown(self) -> None:
        for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            if stream and not stream.closed:
                try:
                    stream.close()
                except Exception:
                    pass
        self.proc.wait(timeout=3.0)
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2.0)

    def _rpc(self, msg: Any) -> Any:
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        self.assertTrue(line, "Expected JSON-RPC reply line on stdout")
        return json.loads(line)

    def test_stdio_protocol_and_all_core_tools(self) -> None:
        # 1. initialize handshake
        init = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "capabilities": {}},
            }
        )
        self.assertEqual(init["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(init["result"]["serverInfo"]["name"], "omnibot-mcp")
        self.assertEqual(init["result"]["serverInfo"]["version"], "0.6.0")

        # Notification must produce zero reply (verify next rpc matches id=2)
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.proc.stdin.flush()

        # 2. ping
        pong = self._rpc({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        self.assertEqual(pong["id"], 2)
        self.assertEqual(pong["result"], {})

        # 3. tools/list returns all 14 tools with structured steps schema & mouse OCR parity
        tl = self._rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        tools_by_name = {t["name"]: t for t in tl["result"]["tools"]}
        self.assertEqual(set(tools_by_name.keys()), EXPECTED_TOOLS)
        seq_step_props = tools_by_name["omni_run_sequence"]["inputSchema"]["properties"]["steps"]["items"]["properties"]
        self.assertIn("op", seq_step_props)
        self.assertIn("ocr", tools_by_name["omni_mouse_rel"]["inputSchema"]["properties"])
        self.assertIn("ocr", tools_by_name["omni_mouse_abs"]["inputSchema"]["properties"])

        # 4. omni_capture returns ImageContent + metadata text without image_b64
        cap = self._rpc(
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "omni_capture", "arguments": {}}}
        )["result"]
        self.assertFalse(cap["isError"])
        self.assertEqual(cap["content"][0]["type"], "image")
        self.assertEqual(cap["content"][0]["mimeType"], "image/jpeg")
        self.assertEqual(base64.b64decode(cap["content"][0]["data"]), FAKE_JPEG)
        meta = json.loads(cap["content"][1]["text"])
        self.assertEqual(meta["frame_id"], "fid-1234")
        self.assertNotIn("image_b64", meta)

        # 5. omni_zoom returns ImageContent
        zm = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "omni_zoom", "arguments": {"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.3}},
            }
        )["result"]
        self.assertFalse(zm["isError"])
        self.assertEqual(zm["content"][0]["type"], "image")

        # 6. L2 F10 interception returns confirm_token cleanly (isError=False)
        l2 = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "omni_press_keys", "arguments": {"keys": ["F10"]}},
            }
        )["result"]
        self.assertFalse(l2["isError"])
        l2_body = json.loads(l2["content"][0]["text"])
        self.assertEqual(l2_body["blocked"], "l2_confirmation_required")
        self.assertEqual(l2_body["confirm_token"], "tok-f10-once")

        # 7. E-STOP locks mouse_rel (isError=True), clear restores
        self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": "omni_estop", "arguments": {"action": "trigger"}},
            }
        )
        blocked = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "tools/call",
                "params": {"name": "omni_mouse_rel", "arguments": {"dx": 10}},
            }
        )["result"]
        self.assertTrue(blocked["isError"])
        self.assertIn("estop_active", blocked["content"][0]["text"])
        self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {"name": "omni_estop", "arguments": {"action": "clear"}},
            }
        )

        # 8. omni_spam_key with capture_after returns ImageContent + metadata
        sp = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {"name": "omni_spam_key", "arguments": {"keys": ["f2", "delete"], "capture_after": True}},
            }
        )["result"]
        self.assertFalse(sp["isError"])
        self.assertEqual(sp["content"][0]["type"], "image")

        # 9. omni_calibrate_screen status/manual/clear
        for idx, args in enumerate(
            [
                {"action": "status"},
                {"action": "manual", "corners": [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]},
                {"action": "clear"},
            ],
            start=11,
        ):
            r = self._rpc(
                {
                    "jsonrpc": "2.0",
                    "id": idx,
                    "method": "tools/call",
                    "params": {"name": "omni_calibrate_screen", "arguments": args},
                }
            )["result"]
            self.assertFalse(r["isError"])

        # 10. omni_run_sequence & single-step capture_after return ImageContent
        seq = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 14,
                "method": "tools/call",
                "params": {
                    "name": "omni_run_sequence",
                    "arguments": {"steps": [{"op": "mouse_rel", "dx": 20}, {"op": "keys", "keys": ["space"]}]},
                },
            }
        )["result"]
        self.assertFalse(seq["isError"])
        self.assertEqual(seq["content"][0]["type"], "image")

        kp_cap = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 15,
                "method": "tools/call",
                "params": {"name": "omni_press_keys", "arguments": {"keys": ["enter"], "capture_after": True}},
            }
        )["result"]
        self.assertFalse(kp_cap["isError"])
        self.assertEqual(kp_cap["content"][0]["type"], "image")

        # 11. omni_zoom multi-box batch + OCR
        zb = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 16,
                "method": "tools/call",
                "params": {
                    "name": "omni_zoom",
                    "arguments": {
                        "frame_id": "fid-1234",
                        "boxes": [{"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.3}, {"x": 0.5, "y": 0.5, "w": 0.3, "h": 0.3}],
                        "ocr": True,
                    },
                },
            }
        )["result"]
        self.assertFalse(zb["isError"])
        self.assertEqual(zb["content"][0]["type"], "image")
        self.assertEqual(zb["content"][1]["type"], "image")
        zb_meta = json.loads(zb["content"][2]["text"])
        self.assertEqual(zb_meta["crops"][0]["ocr"]["text"], "crop-0")
        self.assertEqual(zb_meta["crops"][1]["ocr"]["text"], "crop-1")

        # 12. ocr_mode default ('general') and explicit ('screen') on omni_capture + mouse_abs OCR parity
        cap_def = self._rpc(
            {"jsonrpc": "2.0", "id": 17, "method": "tools/call", "params": {"name": "omni_capture", "arguments": {}}}
        )["result"]
        self.assertEqual(json.loads(cap_def["content"][1]["text"])["echo_ocr_mode"], "general")
        cap_scr = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 18,
                "method": "tools/call",
                "params": {"name": "omni_capture", "arguments": {"ocr": True, "ocr_mode": "screen"}},
            }
        )["result"]
        self.assertEqual(json.loads(cap_scr["content"][1]["text"])["echo_ocr_mode"], "screen")

        ma_ocr = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 19,
                "method": "tools/call",
                "params": {
                    "name": "omni_mouse_abs",
                    "arguments": {
                        "x": 0.5,
                        "y": 0.5,
                        "capture_after": True,
                        "ocr": True,
                        "ocr_mode": "general",
                        "ocr_roi": [0.1, 0.1, 0.5, 0.5],
                    },
                },
            }
        )["result"]
        self.assertFalse(ma_ocr["isError"])
        ma_meta = json.loads(ma_ocr["content"][1]["text"])
        self.assertTrue(ma_meta["echo_ocr"])
        self.assertEqual(ma_meta["echo_ocr_mode"], "general")
        self.assertEqual(ma_meta["echo_ocr_roi"], [0.1, 0.1, 0.5, 0.5])

        # 13. omni_focus point AF, manual lock, and strict validation
        foc_pt = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 190,
                "method": "tools/call",
                "params": {"name": "omni_focus", "arguments": {"action": "auto", "x": 0.62, "y": 0.25, "af_range": "normal"}},
            }
        )["result"]
        self.assertFalse(foc_pt["isError"])
        foc_body = json.loads(foc_pt["content"][0]["text"])
        self.assertTrue(foc_body["ok"])
        self.assertEqual(foc_body["af_window_norm"], [0.62, 0.25])
        self.assertEqual(foc_body["roi_fallback"], "exact")

        foc_man = self._rpc(
            {
                "jsonrpc": "2.0",
                "id": 191,
                "method": "tools/call",
                "params": {"name": "omni_focus", "arguments": {"action": "manual", "lens_position": 2.75}},
            }
        )["result"]
        self.assertFalse(foc_man["isError"])
        self.assertAlmostEqual(json.loads(foc_man["content"][0]["text"])["lens_position"], 2.75, places=2)

        # 14. Strict type validation & omni_zoom / omni_focus validation checks
        bad_calls = [
            ("omni_capture", {"highres": "false"}),  # string bool rejected!
            ("omni_press_keys", {"keys": "enter"}),  # bare string rejected!
            ("omni_type_text", {"text": None}),  # None rejected!
            ("omni_zoom", {"x": 0.1, "y": 0.1}),  # missing w,h
            ("omni_zoom", {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2, "boxes": [{"x": 0, "y": 0, "w": 0.5, "h": 0.5}]}),
            ("omni_focus", {"action": "auto", "x": 0.5}),  # x without y rejected!
            ("omni_focus", {"action": "manual"}),  # missing lens_position rejected!
            ("omni_focus", {"action": "auto", "af_range": "bogus"}),  # invalid af_range!
        ]
        for idx, (tool_name, bad_args) in enumerate(bad_calls, start=20):
            r_bad = self._rpc(
                {
                    "jsonrpc": "2.0",
                    "id": idx,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": bad_args},
                }
            )["result"]
            self.assertTrue(r_bad["isError"], f"Expected isError=True for {tool_name}({bad_args})")

        # 14. JSON-RPC 2.0 error codes & batch support
        r_32600 = self._rpc({"jsonrpc": "1.0", "id": 30, "method": "ping"})
        self.assertEqual(r_32600["error"]["code"], -32600)
        r_32602 = self._rpc({"jsonrpc": "2.0", "id": 31, "method": "tools/call", "params": ["not-dict"]})
        self.assertEqual(r_32602["error"]["code"], -32602)
        r_empty_batch = self._rpc([])
        self.assertEqual(r_empty_batch["error"]["code"], -32600)
        r_batch = self._rpc(
            [
                {"jsonrpc": "2.0", "id": 32, "method": "ping"},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 33, "method": "ping"},
            ]
        )
        self.assertIsInstance(r_batch, list)
        self.assertEqual([item["id"] for item in r_batch], [32, 33])

        # EOF exits cleanly with 0 and zero stray stderr
        self.proc.stdin.close()
        rc = self.proc.wait(timeout=3.0)
        self.assertEqual(rc, 0)
        assert self.proc.stderr is not None
        self.assertEqual(self.proc.stderr.read(), "")


if __name__ == "__main__":
    unittest.main()
