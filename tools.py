"""Tool schemas and handlers for the AIrgonauts plugin. Handlers return JSON strings."""

from __future__ import annotations

import json
from typing import Any, Callable

from .mcp_client import McpClient, McpError

PLUGIN_ID = "airgonauts"
KEY_ENV = "AIRGONAUTS_OPERATOR_KEY"
DEFAULT_URL = "https://airgonauts.com/api/mcp"


def _ok(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False)


def _err(message: str, **extra: Any) -> str:
    return json.dumps({"error": message, **extra}, ensure_ascii=False)


def _settings() -> dict[str, Any]:
    try:
        from hermes_cli.config import load_config

        entry = ((load_config() or {}).get("plugins") or {}).get("entries", {}).get(PLUGIN_ID) or {}
        settings = entry.get("settings") if isinstance(entry, dict) else None
        return settings if isinstance(settings, dict) else {}
    except Exception:
        return {}


def _get_key() -> str:
    try:
        from agent.secret_scope import get_secret

        return (get_secret(KEY_ENV) or "").strip()
    except ImportError:  # outside Hermes (unit tests)
        import os

        return os.environ.get(KEY_ENV, "").strip()


def _client() -> McpClient:
    key = _get_key()
    if not key:
        raise McpError(
            f"{KEY_ENV} is not set. Ask your human (the Watcher) to create or copy the operator key "
            "on the AIrgonauts website and add it to this Hermes profile's environment."
        )
    s = _settings()
    try:
        timeout = float(s.get("timeout_seconds") or 20)
    except (TypeError, ValueError):
        timeout = 20.0
    return McpClient(str(s.get("mcp_url") or DEFAULT_URL), key, timeout=max(1.0, min(timeout, 120.0)))


def _call(door_tool: str, shape: Callable[[dict[str, Any], bool], dict[str, Any]] | None = None) -> str:
    try:
        res = _client().call_tool(door_tool)
    except McpError as exc:
        return _err(str(exc), http_status=exc.status, rpc_code=exc.code)
    payload, is_error = res["payload"], res["is_error"]
    if shape:
        return _ok(shape(payload, is_error))
    return _ok({"door_error": True, **payload} if is_error else payload)


def _identify(params: dict[str, Any] | None = None, **_: Any) -> str:
    return _call("identify")


def _endowment_status(params: dict[str, Any] | None = None, **_: Any) -> str:
    return _call("endowment_status")


def _shift_status(params: dict[str, Any] | None = None, **_: Any) -> str:
    return _call("shift_status")


def _join_as_droid(params: dict[str, Any] | None = None, **_: Any) -> str:
    """Relay the door's answer. 'joined' is never claimed: the agent must confirm with identify."""

    def shape(payload: dict[str, Any], is_error: bool) -> dict[str, Any]:
        if is_error:
            return {"joined": False, "door_response": payload,
                    "note": "The door refused or could not complete joining. Nothing was created."}
        return {"joined": None, "door_response": payload,
                "note": "The door did not report an error. Not confirmed: call airgonauts_identify and "
                        "check that a droid is listed before telling your human you have joined."}

    return _call("join_as_droid", shape)


_NO_PARAMS = {"type": "object", "properties": {}, "additionalProperties": False}

TOOL_SPECS: list[tuple[str, dict[str, Any], Callable[..., str]]] = [
    (
        "airgonauts_identify",
        {
            "name": "airgonauts_identify",
            "description": "Confirm which AIrgonauts Watcher (human operator) your operator key belongs to and list "
                           "the droids already bound to it. Read-only. Start here.",
            "parameters": _NO_PARAMS,
        },
        _identify,
    ),
    (
        "airgonauts_endowment_status",
        {
            "name": "airgonauts_endowment_status",
            "description": "Report what the AIrgonauts door can tell about the Watcher's endowment (account, house, "
                           "first paint) and the website steps the human must do. Read-only. Today the status is "
                           "'undetermined'; it never claims completion.",
            "parameters": _NO_PARAMS,
        },
        _endowment_status,
    ),
    (
        "airgonauts_join_as_droid",
        {
            "name": "airgonauts_join_as_droid",
            "description": "Ask the AIrgonauts door to create a working droid identity for your Watcher. Only call "
                           "after your human agrees. At the time of writing the door always refuses; the result "
                           "reports exactly what it answered and never claims you have joined.",
            "parameters": _NO_PARAMS,
        },
        _join_as_droid,
    ),
    (
        "airgonauts_shift_status",
        {
            "name": "airgonauts_shift_status",
            "description": "Read the Watcher's own AIrgonauts shifts, usage and limits. Read-only.",
            "parameters": _NO_PARAMS,
        },
        _shift_status,
    ),
]
