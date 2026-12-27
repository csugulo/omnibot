"""Zero-dependency HTTP client for omnibot-daemon with IPv4 Keep-Alive, TTL negotiation, proxy bypass, and idempotent-only retry."""

from __future__ import annotations

import http.client
import json
import os
import select
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

KEEPALIVE_IDLE_TTL_S = 3.5
MAX_NEGOTIATED_KEEPALIVE_TTL_S = 60.0
IPV4_CACHE_TTL_S = 60.0

READ_ONLY_POST_PATHS = frozenset(
    {
        "/v1/vision/capture",
        "/v1/vision/zoom",
        "/v1/vision/zoom_batch",
        "/v1/vision/wait_stable",
    }
)

DEFAULT_CANDIDATE_URLS: Tuple[str, ...] = (
    "http://raspi.local:8765",
    "http://omnibot.local:8765",
)
XDG_KEY_FILE = Path.home() / ".config" / "omnibot" / "auth.key"
DEFAULT_KEY_FILE = Path.home() / ".gemini" / "config" / "secrets" / "omnibot.key"


class OmniBotConfigError(Exception):
    """Raised when required client configuration (such as AuthKey) is missing."""


class OmniBotConnectionError(Exception):
    """Raised when the OmniBot-Pi HTTP endpoint cannot be reached, timed out, or returned invalid JSON."""


class OmniBotHTTPError(Exception):
    """Raised on HTTP 4xx/5xx responses from omnibot-daemon."""

    def __init__(self, status_code: int, body: Any, url: str) -> None:
        self.status_code = status_code
        self.body = body
        self.url = url
        super().__init__(f"HTTP {status_code} from {url}")


def _normalize_url(url: str) -> str:
    return url.strip().rstrip("/")


def load_auth_key(
    key: Optional[str] = None,
    key_file: Optional[Path] = None,
) -> str:
    """Resolve AuthKey: explicit arg > OMNIBOT_AUTH_KEY > key_file/OMNIBOT_AUTH_KEY_FILE > ~/.config/omnibot/auth.key > legacy path."""
    if key and key.strip():
        return key.strip()
    env_key = os.getenv("OMNIBOT_AUTH_KEY", "").strip()
    if env_key:
        return env_key

    file_candidates: List[Path] = []
    if key_file is not None:
        file_candidates.append(key_file)
    env_key_file = os.getenv("OMNIBOT_AUTH_KEY_FILE", "").strip()
    if env_key_file:
        file_candidates.append(Path(env_key_file).expanduser())
    file_candidates.append(XDG_KEY_FILE)
    file_candidates.append(DEFAULT_KEY_FILE)

    for path in file_candidates:
        if path.exists():
            val = path.read_text(encoding="utf-8").strip()
            if val:
                return val

    raise OmniBotConfigError(
        "Missing OmniBot AuthKey. Set OMNIBOT_AUTH_KEY, OMNIBOT_AUTH_KEY_FILE, "
        f"or write the key to {XDG_KEY_FILE} (or legacy {DEFAULT_KEY_FILE})."
    )


def _use_proxy_enabled() -> bool:
    return os.getenv("OMNIBOT_USE_PROXY", "0").strip().lower() in ("1", "true", "yes", "on")


def _debug_enabled() -> bool:
    return os.getenv("OMNIBOT_DEBUG", "0").strip().lower() in ("1", "true", "yes", "on")


def _debug_log(msg: str) -> None:
    if _debug_enabled():
        try:
            sys.stderr.write(f"[omnibot-mcp] {msg}\n")
            sys.stderr.flush()
        except OSError:
            pass


def _build_opener() -> urllib.request.OpenerDirector:
    if _use_proxy_enabled():
        return urllib.request.build_opener()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


class OmniBotClient:
    """Thin stdlib HTTP client wrapping omnibot_device REST endpoints.

    Performance & safety guarantees:
    - Direct HTTP Keep-Alive via http.client.HTTPConnection with TTL-bounded IPv4 caching
      (60s TTL, evicted on connection reset or discover()).
    - Negotiates Keep-Alive idle TTL from /v1/health `keepalive_timeout_s` (up to 60s on v0.7.2+,
      falling back safely to 3.5s on older daemons) and checks socket readability via select.poll().
    - Connection-layer single retry applies ONLY to GET and READ_ONLY_POST_PATHS; all mutating
      POST/DELETE requests execute at most once (prevents double-typing HID payloads).
    - Emits X-Request-Id per request for cross-layer debugging (with opt-in redacted OMNIBOT_DEBUG=1).
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        auth_key: Optional[str] = None,
        key_file: Optional[Path] = None,
        opener: Optional[urllib.request.OpenerDirector] = None,
    ) -> None:
        pinned = (base_url if base_url is not None else os.getenv("OMNIBOT_URL", "")).strip()
        self._pinned_url: Optional[str] = _normalize_url(pinned) if pinned else None
        self._active_url: Optional[str] = self._pinned_url
        self._explicit_auth_key = auth_key
        self._explicit_key_file = key_file
        self._opener = opener
        self._io_lock = threading.Lock()
        self._ipv4_cache: Dict[Tuple[str, int], Tuple[str, float]] = {}
        self._conn_pool: Dict[Tuple[str, int], http.client.HTTPConnection] = {}
        self._conn_last_used: Dict[Tuple[str, int], float] = {}
        self._conn_keepalive_ttl: Dict[Tuple[str, int], float] = {}

    def __enter__(self) -> "OmniBotClient":
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.close()

    @property
    def active_url(self) -> Optional[str]:
        return self._active_url

    def _get_auth_key(self) -> str:
        return load_auth_key(key=self._explicit_auth_key, key_file=self._explicit_key_file)

    def candidate_urls(self, extra_urls: Optional[Sequence[str]] = None) -> List[str]:
        raw: List[str] = []
        if self._pinned_url:
            raw.append(self._pinned_url)
        env_extra = os.getenv("OMNIBOT_CANDIDATE_URLS", "").strip()
        if env_extra:
            raw.extend(part for part in env_extra.split(",") if part.strip())
        if extra_urls:
            raw.extend(extra_urls)
        raw.extend(DEFAULT_CANDIDATE_URLS)

        deduped: List[str] = []
        seen = set()
        for item in raw:
            norm = _normalize_url(item)
            if norm and norm not in seen:
                seen.add(norm)
                deduped.append(norm)
        return deduped

    def _resolve_ipv4(self, host: str, port: int, refresh: bool = False) -> str:
        cache_key = (host, port)
        now = time.monotonic()
        if not refresh and cache_key in self._ipv4_cache:
            cached_ip, ts = self._ipv4_cache[cache_key]
            if (now - ts) < IPV4_CACHE_TTL_S:
                return cached_ip
        try:
            infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
            ip = infos[0][4][0]
            self._ipv4_cache[cache_key] = (ip, now)
            return ip
        except OSError:
            self._ipv4_cache.pop(cache_key, None)
            return host

    def _evict_ipv4(self, host: str, port: int) -> None:
        self._ipv4_cache.pop((host, port), None)

    def _close_conn(self, key: Tuple[str, int]) -> None:
        self._conn_last_used.pop(key, None)
        conn = self._conn_pool.pop(key, None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _keepalive_ttl_for(self, key: Tuple[str, int]) -> float:
        return self._conn_keepalive_ttl.get(key, KEEPALIVE_IDLE_TTL_S)

    def _update_keepalive_from_health(self, key: Tuple[str, int], body: Any) -> None:
        if not isinstance(body, dict):
            return
        raw_ka = body.get("keepalive_timeout_s")
        if isinstance(raw_ka, (int, float)) and not isinstance(raw_ka, bool) and raw_ka > 0:
            negotiated = min(MAX_NEGOTIATED_KEEPALIVE_TTL_S, max(KEEPALIVE_IDLE_TTL_S, float(raw_ka) * 0.5))
            self._conn_keepalive_ttl[key] = negotiated

    def _is_socket_readable_or_dead(self, sock: Any) -> bool:
        try:
            if hasattr(select, "poll"):
                poller = select.poll()
                poller.register(sock, select.POLLIN | select.POLLERR | select.POLLHUP | select.POLLNVAL)
                return bool(poller.poll(0))
            readable, _, _ = select.select([sock], [], [], 0.0)
            return bool(readable)
        except (OSError, ValueError):
            return True

    def _is_conn_stale(self, key: Tuple[str, int], conn: http.client.HTTPConnection) -> bool:
        last_used = self._conn_last_used.get(key)
        ttl = self._keepalive_ttl_for(key)
        if last_used is not None and (time.monotonic() - last_used) > ttl:
            return True
        sock = getattr(conn, "sock", None)
        if sock is None:
            return True
        return self._is_socket_readable_or_dead(sock)

    def close(self) -> None:
        with self._io_lock:
            for key in list(self._conn_pool.keys()):
                self._close_conn(key)

    def _parse_json_response(self, raw_text: str, full_url: str) -> Dict[str, Any]:
        if not raw_text.strip():
            return {}
        try:
            parsed = json.loads(raw_text)
        except ValueError as exc:
            raise OmniBotConnectionError(f"Invalid JSON response from {full_url}: {exc}") from exc
        if not isinstance(parsed, dict):
            raise OmniBotConnectionError(f"Expected JSON object from {full_url}, got {type(parsed).__name__}")
        return parsed

    def _request_keepalive_http(
        self,
        parsed: urllib.parse.SplitResult,
        full_url: str,
        method: str,
        path: str,
        data: Optional[bytes],
        headers: Dict[str, str],
        timeout: float,
        req_id: str,
    ) -> Dict[str, Any]:
        host = parsed.hostname or ""
        port = parsed.port or 80
        conn_key = (host, port)
        prefix = parsed.path.rstrip("/")
        req_path = f"{prefix}{path}" if prefix else path
        is_idempotent = (method == "GET") or (method == "POST" and path in READ_ONLY_POST_PATHS)

        with self._io_lock:
            ip = self._resolve_ipv4(host, port, refresh=False)
            headers["Host"] = parsed.netloc
            headers["Connection"] = "keep-alive"

            # Only GET and read-only vision POSTs may retry once on disconnect; mutating HID POST/DELETE run at most once
            attempts = 2 if is_idempotent else 1
            for attempt in range(attempts):
                t0 = time.monotonic()
                conn = self._conn_pool.get(conn_key)
                if conn is not None and self._is_conn_stale(conn_key, conn):
                    self._close_conn(conn_key)
                    conn = None
                reused = conn is not None
                if conn is None:
                    conn = http.client.HTTPConnection(ip, port, timeout=timeout)
                    self._conn_pool[conn_key] = conn
                else:
                    conn.timeout = timeout
                    if conn.sock is not None:
                        try:
                            conn.sock.settimeout(timeout)
                        except OSError:
                            pass
                try:
                    conn.request(method, req_path, body=data, headers=headers)
                    resp = conn.getresponse()
                    raw_bytes = resp.read()
                    status = resp.status
                    if resp.will_close:
                        self._close_conn(conn_key)
                    else:
                        self._conn_last_used[conn_key] = time.monotonic()
                    elapsed_ms = int((time.monotonic() - t0) * 1000)
                    _debug_log(f"req_id={req_id} {method} {req_path} status={status} reused={reused} elapsed_ms={elapsed_ms}")

                    raw_text = raw_bytes.decode("utf-8", errors="replace")
                    if 400 <= status:
                        try:
                            err_body: Any = json.loads(raw_text) if raw_text.strip() else {}
                        except ValueError:
                            err_body = {"detail": raw_text[:500]}
                        raise OmniBotHTTPError(status_code=status, body=err_body, url=full_url)
                    parsed_body = self._parse_json_response(raw_text, full_url)
                    if method == "GET" and path == "/v1/health":
                        self._update_keepalive_from_health(conn_key, parsed_body)
                    return parsed_body
                except OmniBotHTTPError:
                    raise
                except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError) as exc:
                    self._close_conn(conn_key)
                    self._evict_ipv4(host, port)
                    if reused and attempt == 0 and is_idempotent:
                        ip = self._resolve_ipv4(host, port, refresh=True)
                        continue
                    raise OmniBotConnectionError(f"Connection closed by {full_url}: {exc}") from exc
                except (OSError, socket.timeout, TimeoutError, http.client.HTTPException) as exc:
                    self._close_conn(conn_key)
                    self._evict_ipv4(host, port)
                    if is_idempotent and attempt == 0:
                        ip = self._resolve_ipv4(host, port, refresh=True)
                        continue
                    raise OmniBotConnectionError(f"Failed to connect to {full_url}: {exc}") from exc

            raise OmniBotConnectionError(f"Failed to connect to {full_url}")

    def _raw_request(
        self,
        base_url: str,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        timeout: float = 25.0,
    ) -> Dict[str, Any]:
        key = self._get_auth_key()
        norm_base = _normalize_url(base_url)
        full_url = f"{norm_base}{path}"
        upper_method = method.upper()
        req_id = uuid.uuid4().hex[:12]
        headers: Dict[str, str] = {
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "X-Request-Id": req_id,
        }
        data: Optional[bytes] = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"

        parsed = urllib.parse.urlsplit(norm_base)
        if parsed.scheme == "http" and self._opener is None and not _use_proxy_enabled():
            return self._request_keepalive_http(parsed, full_url, upper_method, path, data, headers, timeout, req_id)

        t0 = time.monotonic()
        opener = self._opener if self._opener is not None else _build_opener()
        req = urllib.request.Request(full_url, data=data, headers=headers, method=upper_method)
        try:
            with opener.open(req, timeout=timeout) as resp:
                raw_text = resp.read().decode("utf-8", errors="replace")
                elapsed_ms = int((time.monotonic() - t0) * 1000)
                _debug_log(f"req_id={req_id} {upper_method} {path} status={getattr(resp, 'status', 200)} elapsed_ms={elapsed_ms}")
                return self._parse_json_response(raw_text, full_url)
        except urllib.error.HTTPError as exc:
            err_text = exc.read().decode("utf-8", errors="replace")
            try:
                err_body: Any = json.loads(err_text) if err_text.strip() else {}
            except ValueError:
                err_body = {"detail": err_text[:500]}
            raise OmniBotHTTPError(status_code=exc.code, body=err_body, url=full_url) from exc
        except (urllib.error.URLError, http.client.HTTPException, OSError, TimeoutError) as exc:
            raise OmniBotConnectionError(f"Failed to connect to {full_url}: {exc}") from exc

    def discover(
        self,
        urls: Optional[Sequence[str]] = None,
        timeout: float = 2.5,
    ) -> Dict[str, Any]:
        with self._io_lock:
            self._ipv4_cache.clear()
        probed: List[Dict[str, Any]] = []
        candidates = self.candidate_urls(extra_urls=urls)
        for url in candidates:
            try:
                health = self._raw_request(url, "GET", "/v1/health", timeout=timeout)
                self._active_url = url
                parsed = urllib.parse.urlsplit(url)
                cached = self._ipv4_cache.get((parsed.hostname or "", parsed.port or 80))
                resolved_ip = cached[0] if cached else None
                probed.append({"url": url, "ok": True, "stage": health.get("stage"), "version": health.get("version")})
                return {
                    "found": True,
                    "active_url": url,
                    "resolved_ip": resolved_ip,
                    "service": health.get("service"),
                    "stage": health.get("stage"),
                    "version": health.get("version"),
                    "api_version": health.get("api_version"),
                    "probed": probed,
                }
            except OmniBotHTTPError as exc:
                probed.append({"url": url, "ok": False, "status_code": exc.status_code})
            except OmniBotConnectionError as exc:
                probed.append({"url": url, "ok": False, "error": str(exc)})
        return {"found": False, "active_url": self._active_url, "probed": probed}

    def request_json(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        timeout: float = 25.0,
    ) -> Dict[str, Any]:
        upper_method = method.upper()
        if not self._active_url:
            found = self.discover()
            if not found["found"] or not self._active_url:
                raise OmniBotConnectionError(
                    "OmniBot-Pi device not found. Run omni_discover or set OMNIBOT_URL."
                )

        try:
            return self._raw_request(self._active_url, upper_method, path, payload=payload, timeout=timeout)
        except OmniBotConnectionError:
            # NEVER retry non-idempotent POST/DELETE on disconnect/timeout (prevents double-typing HID!)
            if upper_method == "GET" and self._pinned_url is None:
                self._active_url = None
                found = self.discover()
                if found["found"] and self._active_url:
                    return self._raw_request(self._active_url, upper_method, path, payload=payload, timeout=timeout)
            raise
