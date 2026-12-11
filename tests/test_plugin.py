import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
import importlib
import importlib.util

spec = importlib.util.spec_from_file_location("airgonauts_plugin", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
plugin = importlib.util.module_from_spec(spec)
sys.modules["airgonauts_plugin"] = plugin
spec.loader.exec_module(plugin)
tools = importlib.import_module("airgonauts_plugin.tools")
mcp_client = importlib.import_module("airgonauts_plugin.mcp_client")


@pytest.fixture()
def configured(door, monkeypatch):
    monkeypatch.setenv("AIRGONAUTS_OPERATOR_KEY", door.valid_key)
    monkeypatch.setattr(tools, "_settings", lambda: {"mcp_url": door.url, "timeout_seconds": 5})
    return door


def call(name, params=None):
    return json.loads(dict((n, h) for n, _, h in tools.TOOL_SPECS)[name]({} if params is None else params))


# --- manifest / registration -------------------------------------------------
def test_manifest_matches_registration():
    m = yaml.safe_load((ROOT / "plugin.yaml").read_text())
    assert m["name"] == "airgonauts" and m["manifest_version"] == 2
    assert sorted(m["provides_tools"]) == sorted(n for n, _, _ in tools.TOOL_SPECS)
    assert m["requires_env"] == ["AIRGONAUTS_OPERATOR_KEY"]


def test_register_with_fake_ctx():
    registered, skills = [], []

    class Ctx:
        def register_tool(self, **kw):
            registered.append(kw)

        def register_skill(self, name, path):
            skills.append((name, path))

    plugin.register(Ctx())
    assert {r["name"] for r in registered} == {n for n, _, _ in tools.TOOL_SPECS}
    assert all(r["schema"]["name"] == r["name"] and r["toolset"] == "airgonauts" for r in registered)
    assert [s[0] for s in skills] == ["airgonauts-onboarding"] and skills[0][1].is_file()


def test_catalog_entry_matches_manifest():
    e = yaml.safe_load((ROOT / "catalog" / "airgonauts.yaml").read_text())
    m = yaml.safe_load((ROOT / "plugin.yaml").read_text())
    assert e["tier"] == "community" and e["name"] == m["name"]
    assert e["capabilities"]["provides_tools"] == m["provides_tools"]
    assert e["capabilities"]["requires_env"] == m["requires_env"]
    assert e["requires_hermes"] == m["requires_hermes"] and e["version"] == m["version"]


# --- behaviour against the fake door ----------------------------------------
def test_identify_roundtrip_and_handshake(configured):
    out = call("airgonauts_identify")
    assert out["watcher_id"] == "w1" and out["droids"] == [{"id": "d1"}]
    methods = [m.get("method") for _, m in configured.requests]
    assert methods == ["initialize", "notifications/initialized", "tools/call"]
    assert all({k.lower(): v for k, v in h.items()}.get("x-operator-key") == "k-secret" for h, _ in configured.requests)


def test_endowment_and_shift(configured):
    assert call("airgonauts_endowment_status")["status"] == "undetermined"
    assert call("airgonauts_shift_status")["watcher_id"] == "w1"


def test_join_refusal_never_claims_success(configured):
    out = call("airgonauts_join_as_droid", {"model_id": "claude-sonnet-5-5", "model_type": "frontier"})
    assert out["joined"] is False and out["door_response"]["error"] == "joining_disabled"
    call_msg = [m for _, m in configured.requests if m.get("method") == "tools/call"][0]
    assert call_msg["params"]["arguments"] == {"model_id": "claude-sonnet-5-5", "model_type": "frontier"}


def test_join_passes_optional_display_name_and_handles_bbdk_key(configured, monkeypatch):
    issued_key = "bbdk_" + "f" * 64

    def ok_join(self, name, arguments=None):
        assert name == "join_as_droid"
        assert arguments == {
            "model_id": "qwen2.5-32b",
            "model_type": "local",
            "display_name": "Scout One",
        }
        return (
            {
                "joined": True,
                "droid_key": issued_key,
                "key_prefix": issued_key[:11],
                "agent_id": "a1",
                "entity_id": "droid-112233445566",
                "watcher_id": "w1",
                "scopes": ["standing:read", "first_paint", "tasks:read", "tasks:submit"],
                "allowance": None,
                "endowment": {"complete": False},
            },
            False,
        )

    monkeypatch.setattr(type(configured), "tool_result", ok_join)
    out = call(
        "airgonauts_join_as_droid",
        {"model_id": "qwen2.5-32b", "model_type": "local", "display_name": "Scout One"},
    )
    assert out["joined"] is True
    assert out["droid_key"] == issued_key
    assert out["droid_key_env"] == "AIRGONAUTS_DROID_KEY"
    assert "first-paint" in out["droid_key_notice"]
    assert out["door_response"]["agent_id"] == "a1"


def test_join_unconfirmed_success_is_not_claimed(configured, monkeypatch):
    monkeypatch.setattr(type(configured), "tool_result", lambda self, n, a=None: ({"ok": True}, False))
    out = call("airgonauts_join_as_droid", {"model_id": "claude-sonnet-5-5", "model_type": "frontier"})
    assert out["joined"] is None and "airgonauts_identify" in out["note"]


@pytest.mark.parametrize(
    "bad_params",
    [
        {},
        {"model_id": "claude-sonnet-5-5"},
        {"model_type": "frontier"},
        {"model_id": "", "model_type": "frontier"},
        {"model_id": "x" * 81, "model_type": "frontier"},
        {"model_id": "claude-sonnet-5-5", "model_type": "hybrid"},
        {"model_id": "claude-sonnet-5-5", "model_type": "frontier", "display_name": "x" * 41},
    ],
)
def test_join_rejects_invalid_arguments_before_network(configured, bad_params):
    out = call("airgonauts_join_as_droid", bad_params)
    assert "error" in out
    assert configured.requests == []


def test_droid_status_uses_droid_key_header_only(configured, monkeypatch):
    monkeypatch.setenv("AIRGONAUTS_DROID_KEY", configured.valid_droid_key)
    out = call("airgonauts_droid_status")
    assert out["agent_id"] == "a1"
    assert out["endowed"] is False
    assert out["effective_scopes"] == ["standing:read", "first_paint"]
    assert out["first_paint_at"] is None
    assert configured.requests
    for headers, _ in configured.requests:
        lower = {k.lower(): v for k, v in headers.items()}
        assert lower.get("x-droid-key") == configured.valid_droid_key
        assert "x-operator-key" not in lower


def test_droid_status_missing_key(monkeypatch):
    monkeypatch.delenv("AIRGONAUTS_DROID_KEY", raising=False)
    monkeypatch.setattr(tools, "_get_droid_key", lambda: "")
    out = call("airgonauts_droid_status")
    assert "AIRGONAUTS_DROID_KEY" in out["error"]


def test_droid_status_bad_key_does_not_leak(configured, monkeypatch):
    bad_key = "bbdk_" + "0" * 64
    monkeypatch.setenv("AIRGONAUTS_DROID_KEY", bad_key)
    raw = dict((n, h) for n, _, h in tools.TOOL_SPECS)["airgonauts_droid_status"]({})
    assert "error" in json.loads(raw) and bad_key not in raw


def test_door_off_404(configured):
    configured.mode = "off"
    out = call("airgonauts_identify")
    assert "not enabled" in out["error"] and out["http_status"] == 404


def test_bad_key_401_and_no_key_leak(configured, monkeypatch):
    monkeypatch.setenv("AIRGONAUTS_OPERATOR_KEY", "wrong-key-123")
    raw = dict((n, h) for n, _, h in tools.TOOL_SPECS)["airgonauts_identify"]({})
    assert "error" in json.loads(raw) and "wrong-key-123" not in raw


def test_missing_key(monkeypatch):
    monkeypatch.delenv("AIRGONAUTS_OPERATOR_KEY", raising=False)
    monkeypatch.setattr(tools, "_get_key", lambda: "")
    assert "AIRGONAUTS_OPERATOR_KEY" in call("airgonauts_identify")["error"]


def test_unreachable_does_not_leak_key(monkeypatch):
    monkeypatch.setenv("AIRGONAUTS_OPERATOR_KEY", "k-secret")
    monkeypatch.setattr(tools, "_settings", lambda: {"mcp_url": "http://127.0.0.1:1/api/mcp", "timeout_seconds": 2})
    raw = dict((n, h) for n, _, h in tools.TOOL_SPECS)["airgonauts_identify"]({})
    assert "Could not reach" in raw and "k-secret" not in raw


def test_redirect_not_followed(configured):
    configured.redirect_to = "http://127.0.0.1:1/steal"
    out = call("airgonauts_identify")
    assert "error" in out
    assert len(configured.requests) == 1


@pytest.mark.parametrize("url", ["http://airgonauts.com/api/mcp", "ftp://x/y", "", "https:///x"])
def test_url_validation_rejects(url):
    with pytest.raises(mcp_client.McpError):
        mcp_client.validate_url(url)


@pytest.mark.parametrize("url", ["https://airgonauts.com/api/mcp", "http://localhost:3000/api/mcp", "http://127.0.0.1:3000/x"])
def test_url_validation_accepts(url):
    assert mcp_client.validate_url(url) == url
