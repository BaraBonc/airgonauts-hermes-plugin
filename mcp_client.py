"""Minimal MCP Streamable-HTTP client (JSON responses only) for the AIrgonauts onboarding door.

Standard library only. The operator key is sent solely in the ``x-operator-key`` header to the
configured endpoint; redirects are never followed (so the header cannot be forwarded elsewhere).
"""

from __future__ import annotations

import ipaddress
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

KEY_HEADER = "x-operator-key"
DROID_KEY_HEADER = "x-droid-key"
PROTOCOL_VERSION = "2025-06-18"
MAX_RESPONSE_BYTES = 256 * 1024
CLIENT_INFO = {"name": "airgonauts-hermes-plugin", "version": "0.1.0"}


class McpError(Exception):
    """Transport, protocol or JSON-RPC failure. Messages never contain the operator key."""

    def __init__(self, message: str, *, status: int | None = None, code: int | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any):  # noqa: D401
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _is_local(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url or "")
    if parts.scheme == "https" and parts.hostname:
        return url
    if parts.scheme == "http" and parts.hostname and _is_local(parts.hostname):
        return url
    raise McpError("mcp_url must be https (http is allowed only for localhost).")


def _redact(text: str, key: str) -> str:
    return text.replace(key, "[redacted]") if key else text


class McpClient:
    def __init__(self, url: str, key: str, timeout: float = 20.0, *, key_header: str = KEY_HEADER):
        self.url = validate_url(url)
        self._key = key
        self._key_header = key_header
        self.timeout = timeout
        self._next_id = 0
        self._initialised = False

    # -- transport ---------------------------------------------------------------
    def _post(self, body: dict[str, Any]) -> tuple[int, dict[str, Any] | None]:
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            self.url,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                self._key_header: self._key,
                "MCP-Protocol-Version": PROTOCOL_VERSION,
                "User-Agent": "airgonauts-hermes-plugin/0.1.0",
            },
        )
        try:
            with _OPENER.open(req, timeout=self.timeout) as resp:
                status = resp.status
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            status = exc.code
            raw = exc.read(MAX_RESPONSE_BYTES + 1)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise McpError(_redact(f"Could not reach the AIrgonauts MCP door: {exc}", self._key)) from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise McpError("Response too large.", status=status)
        if not raw.strip():
            return status, None
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            parsed = None
        return status, parsed if isinstance(parsed, dict) else None

    def _rpc(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self._next_id += 1
        body: dict[str, Any] = {"jsonrpc": "2.0", "id": self._next_id, "method": method}
        if params is not None:
            body["params"] = params
        status, parsed = self._post(body)
        if status == 404:
            raise McpError(
                "The AIrgonauts MCP onboarding door is not enabled at this URL (404). "
                "It is default-off; it may not be live yet.",
                status=404,
            )
        if parsed is None:
            raise McpError(f"Unexpected non-JSON response from the door (HTTP {status}).", status=status)
        err = parsed.get("error")
        if isinstance(err, dict):
            raise McpError(str(err.get("message") or "MCP error"), status=status, code=err.get("code"))
        if status >= 400 or "result" not in parsed:
            raise McpError(f"Unexpected response from the door (HTTP {status}).", status=status)
        return parsed["result"]

    # -- MCP ---------------------------------------------------------------------
    def initialise(self) -> dict[str, Any]:
        result = self._rpc(
            "initialize",
            {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": CLIENT_INFO},
        )
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._initialised = True
        return result if isinstance(result, dict) else {}

    def list_tools(self) -> list[dict[str, Any]]:
        if not self._initialised:
            self.initialise()
        result = self._rpc("tools/list", {})
        tools = result.get("tools") if isinstance(result, dict) else None
        return [t for t in (tools or []) if isinstance(t, dict)]

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call a door tool with optional arguments. Returns ``{"is_error": bool, "payload": dict}``."""
        if not self._initialised:
            self.initialise()
        result = self._rpc("tools/call", {"name": name, "arguments": {} if arguments is None else arguments})
        if not isinstance(result, dict):
            raise McpError("Malformed tools/call result.")
        payload = result.get("structuredContent")
        if not isinstance(payload, dict):
            try:
                payload = json.loads(result["content"][0]["text"])
            except (KeyError, IndexError, TypeError, ValueError):
                payload = {}
        return {"is_error": bool(result.get("isError")), "payload": payload if isinstance(payload, dict) else {}}
