# AGENTS.md — `omnibot_mcp` (`v0.6.0`)

> Shared monorepo rules (4-way sync, zero write-retry, L2 confirmation, privacy, Python ≥3.9 stdlib-only) live in root [`../AGENTS.md`](../AGENTS.md). This file specifies MCP server implementation invariants only.

## 1. Module Map

| File | Responsibility |
| :--- | :--- |
| `omnibot_mcp/client.py` | `OmniBotClient` (context manager), mDNS/URL discovery, 60s IPv4 TTL cache + error eviction, negotiated Keep-Alive TTL (`min(srv-5s, 60s)`) + `select.poll()` dead-socket pre-eviction, `X-Request-Id`, `OMNIBOT_DEBUG=1` redacted stderr, proxy bypass (`OMNIBOT_USE_PROXY=1` opt-in), 5-level AuthKey resolution (`~/.config/omnibot/auth.key` default) |
| `omnibot_mcp/tools.py` | 15 Tool JSON schemas (incl. `omni_focus`, flat structured `steps`, mutually exclusive `omni_zoom`, `mouse_rel/abs` OCR parity), strict type helpers (`_as_int`/`_as_float`/`_as_bool` rejecting `bool`-as-`int` and `NaN`/`Inf`), dynamic timeout budgeting, `ImageContent` + L2 `409` / E-STOP `423` formatting |
| `omnibot_mcp/server.py` | UTF-8 stdio JSON-RPC 2.0 loop, batch request handling, `-32600`/`-32602`/`-32603` error codes, clean `BrokenPipeError` & client teardown |
| `tests/test_{client,server}.py` | 7 offline tests (mock `ThreadingHTTPServer` + real stdio subprocess) passing under `-W error` |

## 2. Subproject-Specific Engineering Invariants

1. **`stdout` purity**: Only single-line valid JSON-RPC 2.0 messages (`flush()`) may go to `sys.stdout`. All debug output goes exclusively to `sys.stderr` (redacted).
2. **Proxy bypass by default**: Keep `urllib.request.ProxyHandler({})` enabled unless `OMNIBOT_USE_PROXY=1` so local proxy tools never hijack `raspi.local` or LAN hosts.
3. **Read-only retry whitelist**: Only `GET` and `READ_ONLY_POST_PATHS` (`/v1/vision/{capture,zoom,zoom_batch,wait_stable}`) may retry once on dead Keep-Alive sockets. Never retry `POST`/`DELETE` mutations (nor `POST /v1/vision/focus`, which drives the VCM lens).
4. **Python 3.9 compatibility & zero warnings**: Test with `/usr/bin/python3 -W error` (Python 3.9+); never use `isinstance(x, int | float)`, `match/case`, or leave unclosed sockets/servers.
5. **Keep strategy out of MCP**: Do not embed workflow prompts or task hints into tool descriptions — operational policy belongs in `../omnibot_skill/SKILL.md`.

## 3. Mandatory Verification

```bash
cd omnibot_mcp
PYTHONPATH=. /usr/bin/python3 -W error -m unittest discover -s tests -v
```
