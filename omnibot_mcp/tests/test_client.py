"""Offline unit tests for omnibot_mcp.client."""

from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

from omnibot_mcp import client as client_mod
from omnibot_mcp.client import (
    KEEPALIVE_IDLE_TTL_S,
    MAX_NEGOTIATED_KEEPALIVE_TTL_S,
    OmniBotClient,
    OmniBotConfigError,
    OmniBotConnectionError,
    OmniBotHTTPError,
    load_auth_key,
)

MOCK_DAEMON_VERSION = "0.7.2"


class _DaemonThreadingServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _ClientMockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    seen_requests: List[Tuple[str, str, Optional[str], Optional[str]]] = []

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _reply(self, code: int, body: Any, raw_bytes: Optional[bytes] = None) -> None:
        raw = raw_bytes if raw_bytes is not None else json.dumps(body).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self) -> None:
        self.seen_requests.append(
            ("GET", self.path, self.headers.get("Authorization"), self.headers.get("X-Request-Id"))
        )
        if self.path in ("/v1/health", "/prefix/v1/health"):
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
        elif self.path == "/v1/bad_json":
            self._reply(200, None, raw_bytes=b"<html>502 proxy error</html>")
        else:
            self._reply(404, {"detail": "not found"})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length > 0:
            self.rfile.read(length)
        self.seen_requests.append(
            ("POST", self.path, self.headers.get("Authorization"), self.headers.get("X-Request-Id"))
        )
        if self.path == "/v1/hid/type_text":
            time.sleep(0.35)
            self._reply(200, {"ok": True})
            return
        if self.path == "/v1/vision/capture":
            self._reply(200, {"frame_id": "cap-ok", "image_b64": ""})
            return
        if self.path == "/v1/hid/keys":
            self._reply(
                409,
                {
                    "detail": {
                        "error": "l2_confirmation_required",
                        "reason": "L2 high-risk key: F10",
                        "confirm_token": "tok-abc-123",
                        "expires_in_s": 60,
                        "action_summary": "f10",
                    }
                },
            )
        elif self.path == "/v1/hid/mouse_rel":
            self._reply(423, {"detail": {"error": "estop_active", "reason": "manual"}})
        else:
            self._reply(404, {"detail": "not found"})


class TestOmniBotClient(unittest.TestCase):
    def setUp(self) -> None:
        _ClientMockHandler.seen_requests = []
        self.httpd = _DaemonThreadingServer(("127.0.0.1", 0), _ClientMockHandler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2.0)

    def _new_client(self, **kwargs: Any) -> OmniBotClient:
        c = OmniBotClient(**kwargs)
        self.addCleanup(c.close)
        return c

    def test_auth_key_precedence_including_xdg(self) -> None:
        backup_env = os.environ.get("OMNIBOT_AUTH_KEY")
        backup_file = os.environ.get("OMNIBOT_AUTH_KEY_FILE")
        orig_xdg = client_mod.XDG_KEY_FILE
        orig_default = client_mod.DEFAULT_KEY_FILE
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                xdg_kf = td_p / "xdg.key"
                legacy_kf = td_p / "legacy.key"
                explicit_kf = td_p / "explicit.key"
                legacy_kf.write_text("legacy-key-777\n", encoding="utf-8")
                explicit_kf.write_text("file-key-999\n", encoding="utf-8")

                client_mod.XDG_KEY_FILE = xdg_kf
                client_mod.DEFAULT_KEY_FILE = legacy_kf
                os.environ.pop("OMNIBOT_AUTH_KEY", None)
                os.environ.pop("OMNIBOT_AUTH_KEY_FILE", None)

                # Legacy fallback works when XDG absent
                self.assertEqual(load_auth_key(), "legacy-key-777")

                # XDG ~/.config/omnibot/auth.key wins over legacy
                xdg_kf.write_text("xdg-key-888\n", encoding="utf-8")
                self.assertEqual(load_auth_key(), "xdg-key-888")

                # OMNIBOT_AUTH_KEY_FILE wins over XDG
                os.environ["OMNIBOT_AUTH_KEY_FILE"] = str(explicit_kf)
                self.assertEqual(load_auth_key(), "file-key-999")

                # OMNIBOT_AUTH_KEY wins over everything
                os.environ["OMNIBOT_AUTH_KEY"] = "env-key-111"
                self.assertEqual(load_auth_key(), "env-key-111")

                # Missing everywhere raises OmniBotConfigError
                os.environ.pop("OMNIBOT_AUTH_KEY", None)
                os.environ.pop("OMNIBOT_AUTH_KEY_FILE", None)
                missing = td_p / "does_not_exist.key"
                client_mod.XDG_KEY_FILE = missing
                client_mod.DEFAULT_KEY_FILE = missing
                with self.assertRaises(OmniBotConfigError):
                    load_auth_key(key=None, key_file=missing)
        finally:
            client_mod.XDG_KEY_FILE = orig_xdg
            client_mod.DEFAULT_KEY_FILE = orig_default
            if backup_env is None:
                os.environ.pop("OMNIBOT_AUTH_KEY", None)
            else:
                os.environ["OMNIBOT_AUTH_KEY"] = backup_env
            if backup_file is None:
                os.environ.pop("OMNIBOT_AUTH_KEY_FILE", None)
            else:
                os.environ["OMNIBOT_AUTH_KEY_FILE"] = backup_file

    def test_discover_dedup_and_keepalive_negotiation(self) -> None:
        client = self._new_client(auth_key="test-key")
        cands = client.candidate_urls(
            extra_urls=[
                f"http://127.0.0.1:{self.port}/",
                f"http://127.0.0.1:{self.port}",
            ]
        )
        self.assertEqual(cands[0], f"http://127.0.0.1:{self.port}")
        self.assertEqual(len(cands), len(set(cands)))

        res = client.discover(urls=[f"http://127.0.0.1:{self.port}"], timeout=2.0)
        self.assertTrue(res["found"])
        self.assertEqual(res["active_url"], f"http://127.0.0.1:{self.port}")
        self.assertEqual(res["stage"], 3)
        self.assertEqual(res["version"], MOCK_DAEMON_VERSION)
        self.assertEqual(res["api_version"], "1.1")

        last = _ClientMockHandler.seen_requests[-1]
        self.assertEqual(last[:3], ("GET", "/v1/health", "Bearer test-key"))
        self.assertTrue(last[3] and len(last[3]) == 12)  # X-Request-Id sent

        # Negotiated Keep-Alive TTL upgraded from 3.5s -> 60.0s based on server keepalive_timeout_s=300
        self.assertEqual(client._keepalive_ttl_for(("127.0.0.1", self.port)), MAX_NEGOTIATED_KEEPALIVE_TTL_S)
        # Unprobed host keeps conservative 3.5s default
        self.assertEqual(client._keepalive_ttl_for(("127.0.0.2", 8765)), KEEPALIVE_IDLE_TTL_S)

    def test_http_409_423_bad_json_and_base_path_prefix(self) -> None:
        with OmniBotClient(base_url=f"http://127.0.0.1:{self.port}", auth_key="test-key") as client:
            with self.assertRaises(OmniBotHTTPError) as ctx_409:
                client.request_json("POST", "/v1/hid/keys", payload={"keys": ["f10"]})
            self.assertEqual(ctx_409.exception.status_code, 409)
            self.assertEqual(ctx_409.exception.body["detail"]["confirm_token"], "tok-abc-123")

            with self.assertRaises(OmniBotHTTPError) as ctx_423:
                client.request_json("POST", "/v1/hid/mouse_rel", payload={"dx": 10})
            self.assertEqual(ctx_423.exception.status_code, 423)
            self.assertEqual(ctx_423.exception.body["detail"]["error"], "estop_active")

            # Corrupt non-JSON 200 response raises OmniBotConnectionError cleanly
            with self.assertRaises(OmniBotConnectionError):
                client.request_json("GET", "/v1/bad_json", timeout=2.0)

        # Base URL with path prefix preserves /prefix
        prefixed = self._new_client(base_url=f"http://127.0.0.1:{self.port}/prefix", auth_key="test-key")
        h = prefixed.request_json("GET", "/v1/health", timeout=2.0)
        self.assertEqual(h["version"], MOCK_DAEMON_VERSION)
        self.assertEqual(_ClientMockHandler.seen_requests[-1][1], "/prefix/v1/health")

    def test_proxy_bypass_enabled_by_default_and_debug_redaction(self) -> None:
        backup_proxy = os.environ.get("HTTP_PROXY")
        backup_flag = os.environ.get("OMNIBOT_USE_PROXY")
        backup_dbg = os.environ.get("OMNIBOT_DEBUG")
        try:
            os.environ["HTTP_PROXY"] = "http://127.0.0.1:1"
            os.environ.pop("OMNIBOT_USE_PROXY", None)
            os.environ["OMNIBOT_DEBUG"] = "1"
            buf = io.StringIO()
            client = self._new_client(base_url=f"http://127.0.0.1:{self.port}", auth_key="super-secret-ak-999")
            with patch("omnibot_mcp.client.sys.stderr", buf):
                health = client.request_json("GET", "/v1/health", timeout=2.0)
            self.assertEqual(health["version"], MOCK_DAEMON_VERSION)
            dbg_out = buf.getvalue()
            self.assertIn("req_id=", dbg_out)
            self.assertIn("/v1/health", dbg_out)
            self.assertNotIn("super-secret-ak-999", dbg_out)
        finally:
            for k, v in (
                ("HTTP_PROXY", backup_proxy),
                ("OMNIBOT_USE_PROXY", backup_flag),
                ("OMNIBOT_DEBUG", backup_dbg),
            ):
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_post_timeout_never_retries_twice_and_evicts_ipv4(self) -> None:
        client = self._new_client(auth_key="test-key")
        disc = client.discover(urls=[f"http://127.0.0.1:{self.port}"], timeout=2.0)
        self.assertTrue(disc["found"])
        key = ("127.0.0.1", self.port)
        self.assertIn(key, client._ipv4_cache)

        _ClientMockHandler.seen_requests = []
        with self.assertRaises(OmniBotConnectionError):
            client.request_json("POST", "/v1/hid/type_text", payload={"text": "abc"}, timeout=0.12)
        posts = [r for r in _ClientMockHandler.seen_requests if r[0] == "POST" and r[1] == "/v1/hid/type_text"]
        self.assertEqual(len(posts), 1, f"Non-idempotent POST must never auto-retry, saw {posts}")
        # Failed connection evicts IPv4 cache entry
        self.assertNotIn(key, client._ipv4_cache)

    def test_keepalive_idle_ttl_sock_none_and_poll_eviction(self) -> None:
        client = self._new_client(base_url=f"http://127.0.0.1:{self.port}", auth_key="test-key")
        client.request_json("GET", "/v1/health", timeout=2.0)
        key = ("127.0.0.1", self.port)
        self.assertIn(key, client._conn_pool)
        old_conn = client._conn_pool[key]

        # Simulate expired negotiated idle TTL -> discards old connection before sending mutating POST
        client._conn_last_used[key] = time.monotonic() - (MAX_NEGOTIATED_KEEPALIVE_TTL_S + 5.0)
        with self.assertRaises(OmniBotHTTPError) as ctx:
            client.request_json("POST", "/v1/hid/keys", payload={"keys": ["f10"]}, timeout=2.0)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIsNot(client._conn_pool.get(key), old_conn)

        # Simulate peer-closed socket via _is_socket_readable_or_dead -> evicts before POST
        curr_conn = client._conn_pool[key]
        with patch.object(client, "_is_socket_readable_or_dead", return_value=True):
            res = client.request_json("POST", "/v1/vision/capture", payload={}, timeout=2.0)
        self.assertEqual(res["frame_id"], "cap-ok")
        self.assertIsNot(client._conn_pool.get(key), curr_conn)

        # Unconnected HTTPConnection (sock is None) must be classified as stale
        conn_now = client._conn_pool[key]
        conn_now.close()
        self.assertIsNone(conn_now.sock)
        self.assertTrue(client._is_conn_stale(key, conn_now))


if __name__ == "__main__":
    unittest.main()
