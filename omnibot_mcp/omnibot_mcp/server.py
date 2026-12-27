"""Minimal zero-dependency MCP JSON-RPC 2.0 stdio server for OmniBot-Pi."""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Optional, TextIO, Union

from . import __version__
from .client import OmniBotClient
from .tools import TOOL_DEFINITIONS, dispatch_tool

SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")


def _jsonrpc_result(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdin, sys.stdout):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8")
            except Exception:
                pass


class MCPServer:
    """Handles MCP initialize / ping / tools/list / tools/call over JSON-RPC 2.0 stdio."""

    def __init__(self, client: OmniBotClient) -> None:
        self.client = client

    def handle_message(self, msg: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(msg, dict):
            return _jsonrpc_error(None, -32600, "Invalid Request: expected JSON object")

        has_id = "id" in msg
        req_id = msg.get("id")
        if msg.get("jsonrpc") != "2.0":
            return _jsonrpc_error(req_id if has_id else None, -32600, "Invalid Request: jsonrpc must be '2.0'")

        method = msg.get("method")
        if not isinstance(method, str) or not method:
            return _jsonrpc_error(req_id if has_id else None, -32600, "Invalid Request: missing string 'method'")

        # Notifications carry no id and must never produce a JSON-RPC reply
        if not has_id:
            return None

        raw_params = msg.get("params")
        if raw_params is not None and not isinstance(raw_params, dict):
            return _jsonrpc_error(req_id, -32602, "Invalid params: expected JSON object")
        params: Dict[str, Any] = raw_params or {}

        try:
            if method == "initialize":
                req_ver = params.get("protocolVersion")
                chosen = req_ver if req_ver in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
                return _jsonrpc_result(
                    req_id,
                    {
                        "protocolVersion": chosen,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": "omnibot-mcp", "version": __version__},
                    },
                )

            if method == "ping":
                return _jsonrpc_result(req_id, {})

            if method == "tools/list":
                return _jsonrpc_result(req_id, {"tools": TOOL_DEFINITIONS})

            if method == "tools/call":
                name = params.get("name")
                if not isinstance(name, str) or not name:
                    return _jsonrpc_error(req_id, -32602, "tools/call requires a non-empty string 'name'")
                arguments = params.get("arguments")
                if arguments is not None and not isinstance(arguments, dict):
                    return _jsonrpc_error(req_id, -32602, "tools/call 'arguments' must be a JSON object")
                result = dispatch_tool(self.client, name, arguments or {})
                return _jsonrpc_result(req_id, result)

            return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")
        except Exception as exc:
            return _jsonrpc_error(req_id, -32603, f"Internal error: {exc}")

    def handle_payload(self, payload: Any) -> Optional[Union[Dict[str, Any], List[Dict[str, Any]]]]:
        """Handle either a single JSON-RPC object or a JSON-RPC 2.0 batch array."""
        if isinstance(payload, list):
            if not payload:
                return _jsonrpc_error(None, -32600, "Invalid Request: empty batch array")
            replies: List[Dict[str, Any]] = []
            for item in payload:
                rep = self.handle_message(item)
                if rep is not None:
                    replies.append(rep)
            return replies if replies else None
        return self.handle_message(payload)

    def serve_stdio(self, stdin: Optional[TextIO] = None, stdout: Optional[TextIO] = None) -> None:
        in_stream = stdin if stdin is not None else sys.stdin
        out_stream = stdout if stdout is not None else sys.stdout

        def _write(obj: Any) -> bool:
            try:
                out_stream.write(json.dumps(obj, ensure_ascii=False) + "\n")
                out_stream.flush()
                return True
            except BrokenPipeError:
                return False

        for raw_line in in_stream:
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError as exc:
                if not _write(_jsonrpc_error(None, -32700, f"Parse error: {exc}")):
                    break
                continue

            reply = self.handle_payload(msg)
            if reply is not None:
                if not _write(reply):
                    break


def main() -> None:
    _configure_utf8_stdio()
    client = OmniBotClient()
    server = MCPServer(client)
    try:
        server.serve_stdio()
    finally:
        client.close()


if __name__ == "__main__":
    main()
