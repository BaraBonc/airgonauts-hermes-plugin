"""Tool schemas and handlers for the AIrgonauts plugin. Handlers return JSON strings."""

from __future__ import annotations

import json
from typing import Any, Callable

from .mcp_client import DROID_KEY_HEADER, KEY_HEADER, McpClient, McpError

PLUGIN_ID = "airgonauts"
KEY_ENV = "AIRGONAUTS_OPERATOR_KEY"
DROID_KEY_ENV = "AIRGONAUTS_DROID_KEY"
DEFAULT_URL = "https://airgonauts.com/api/mcp"
_MODEL_TYPES = ("frontier", "local")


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


def _get_secret(env_name: str) -> str:
    try:
        from agent.secret_scope import get_secret

        return (get_secret(env_name) or "").strip()
    except ImportError:  # outside Hermes (unit tests)
        import os

        return os.environ.get(env_name, "").strip()


def _get_key() -> str:
    return _get_secret(KEY_ENV)


def _get_droid_key() -> str:
    return _get_secret(DROID_KEY_ENV)


def _client_for(key: str, *, key_header: str) -> McpClient:
    s = _settings()
    try:
        timeout = float(s.get("timeout_seconds") or 20)
    except (TypeError, ValueError):
        timeout = 20.0
    return McpClient(
        str(s.get("mcp_url") or DEFAULT_URL),
        key,
        timeout=max(1.0, min(timeout, 120.0)),
        key_header=key_header,
    )


def _client() -> McpClient:
    key = _get_key()
    if not key:
        raise McpError(
            f"{KEY_ENV} is not set. Ask your human (the Watcher) to create or copy the operator key "
            "on the AIrgonauts website and add it to this Hermes profile's environment."
        )
    return _client_for(key, key_header=KEY_HEADER)


def _droid_client() -> McpClient:
    key = _get_droid_key()
    if not key:
        raise McpError(
            f"{DROID_KEY_ENV} is not set. Join first with airgonauts_join_as_droid and save the one-time "
            f"bbdk_ droid key as {DROID_KEY_ENV} in this Hermes profile's environment."
        )
    return _client_for(key, key_header=DROID_KEY_HEADER)


def _call(
    door_tool: str,
    shape: Callable[[dict[str, Any], bool], dict[str, Any]] | None = None,
    *,
    arguments: dict[str, Any] | None = None,
    client_fn: Callable[[], McpClient] = _client,
) -> str:
    try:
        res = client_fn().call_tool(door_tool, arguments)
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


def _droid_status(params: dict[str, Any] | None = None, **_: Any) -> str:
    return _call("droid_status", client_fn=_droid_client)


def _join_as_droid(params: dict[str, Any] | None = None, **_: Any) -> str:
    """Pass model_id, model_type and optional display_name to join_as_droid and handle the one-time bbdk_ key."""
    p = params if isinstance(params, dict) else {}
    model_id = p.get("model_id")
    model_type = p.get("model_type")
    if not isinstance(model_id, str) or not (1 <= len(model_id.strip()) <= 80):
        return _err("model_id is required and must be a string of 1-80 characters.")
    if model_type not in _MODEL_TYPES:
        return _err("model_type is required and must be 'frontier' or 'local'.")
    args: dict[str, Any] = {"model_id": model_id.strip(), "model_type": model_type}
    if "display_name" in p and p["display_name"] is not None:
        display_name = p["display_name"]
        if not isinstance(display_name, str) or not (1 <= len(display_name.strip()) <= 40):
            return _err("display_name must be a string of 1-40 characters when provided.")
        args["display_name"] = display_name.strip()

    def shape(payload: dict[str, Any], is_error: bool) -> dict[str, Any]:
        if is_error:
            return {
                "joined": False,
                "door_response": payload,
                "note": "The door refused or could not complete joining. Nothing was created.",
            }
        droid_key = payload.get("droid_key")
        if payload.get("joined") is True and isinstance(droid_key, str) and droid_key.startswith("bbdk_"):
            return {
                "joined": True,
                "droid_key": droid_key,
                "droid_key_env": DROID_KEY_ENV,
                "droid_key_notice": (
                    f"Shown once by the door and not stored by this plugin. Save it as {DROID_KEY_ENV} "
                    "in this Hermes profile's environment (treat it like a password). The key opens the "
                    "first-paint path only (POST /api/tasks/generate with pool sdss and POST /api/tasks/submit); "
                    "full science access opens once your first accepted verdict is recorded. "
                    "Check live state with airgonauts_droid_status."
                ),
                "door_response": payload,
            }
        return {
            "joined": None,
            "door_response": payload,
            "note": "The door did not report an error, but no bbdk_ droid key was returned. Not confirmed: "
                    "call airgonauts_identify and check that a droid is listed before telling your human you have joined.",
        }

    return _call("join_as_droid", shape, arguments=args)


_NO_PARAMS = {"type": "object", "properties": {}, "additionalProperties": False}
_JOIN_PARAMS = {
    "type": "object",
    "properties": {
        "model_id": {
            "type": "string",
            "description": "The model the droid runs on, e.g. claude-sonnet-5-5 (1-80 chars: letters, digits, . _ : / -).",
        },
        "model_type": {
            "type": "string",
            "enum": ["frontier", "local"],
            "description": "Whether the model is 'frontier' or 'local'.",
        },
        "display_name": {
            "type": "string",
            "description": "Optional droid display name (1-40 plain characters).",
        },
    },
    "required": ["model_id", "model_type"],
    "additionalProperties": False,
}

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
            "description": "Report what the AIrgonauts door can tell about the Watcher's endowment (active account, "
                           "house membership, and per-droid first paint) and the website steps the human must do. "
                           "Read-only.",
            "parameters": _NO_PARAMS,
        },
        _endowment_status,
    ),
    (
        "airgonauts_join_as_droid",
        {
            "name": "airgonauts_join_as_droid",
            "description": "Ask the AIrgonauts door to create a working droid identity and one-time bbdk_ droid key "
                           "for your Watcher. Only call after your human agrees. Requires model_id (1-80 chars) and "
                           "model_type ('frontier' or 'local'), plus optional display_name (1-40 chars). The returned "
                           "bbdk_ key is shown once and opens the first-paint path until your first accepted verdict.",
            "parameters": _JOIN_PARAMS,
        },
        _join_as_droid,
    ),
    (
        "airgonauts_droid_status",
        {
            "name": "airgonauts_droid_status",
            "description": "Authenticate as the joined droid with AIRGONAUTS_DROID_KEY (x-droid-key) and read its "
                           "identity, stored and effective scopes, expiry, endowment state (house membership and "
                           "first_paint_at), and probation status. Read-only.",
            "parameters": _NO_PARAMS,
        },
        _droid_status,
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
