import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest


class FakeDoor:
    """Local fake of the AIrgonauts MCP door (mirrors lib/mcp/onboarding.ts behaviour)."""

    def __init__(self):
        self.requests = []
        self.mode = "open"  # open | off
        self.valid_key = "k-secret"
        self.valid_droid_key = "bbdk_" + "a" * 64
        self.redirect_to = None

    def tool_result(self, name, arguments=None):
        if name == "identify":
            return {"watcher_id": "w1", "operator": {"id": "w1"}, "droids": [{"id": "d1"}]}, False
        if name == "endowment_status":
            return {"status": "undetermined", "endowment_complete": None, "website_steps": ["Sign in"]}, False
        if name == "shift_status":
            return {"watcher_id": "w1", "shifts": []}, False
        if name == "join_as_droid":
            return {"error": "joining_disabled", "status": 404}, True
        if name == "droid_status":
            return {
                "agent_id": "a1",
                "entity_id": "droid-0123456789ab",
                "watcher_id": "w1",
                "key_prefix": "bbdk_aaaaaa",
                "scopes": ["standing:read", "first_paint", "tasks:read", "tasks:submit"],
                "effective_scopes": ["standing:read", "first_paint"],
                "expires_at": "2027-01-10T00:00:00Z",
                "endowed": False,
                "house_joined": True,
                "first_paint_at": None,
                "allowance": None,
                "probation": {"on_probation": True, "counts_for_consensus": False},
            }, False
        return {"error": "not_implemented"}, True


@pytest.fixture()
def door():
    state = FakeDoor()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, status, body=None):
            data = b"" if body is None else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            msg = json.loads(self.rfile.read(n) or b"{}")
            state.requests.append((dict(self.headers), msg))
            if state.redirect_to:
                self.send_response(302)
                self.send_header("Location", state.redirect_to)
                self.end_headers()
                return
            if state.mode == "off":
                return self._send(404, {"error": "Not found."})
            op_key = self.headers.get("x-operator-key")
            droid_key = self.headers.get("x-droid-key")
            if op_key and droid_key:
                return self._send(401, {"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "Send either the operator key or a droid key, not both."}})
            if droid_key is not None:
                if droid_key != state.valid_droid_key:
                    return self._send(401, {"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "Unknown, expired or revoked droid key."}})
                audience = "droid"
            else:
                if op_key != state.valid_key:
                    return self._send(401, {"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "Send your Watcher's operator key"}})
                audience = "watcher"
            if "id" not in msg:
                return self._send(202)
            rid, method = msg["id"], msg["method"]
            if method == "initialize":
                return self._send(200, {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "x", "version": "0"}}})
            if method == "tools/call":
                tool_name = msg["params"]["name"]
                if (tool_name == "droid_status") != (audience == "droid"):
                    return self._send(200, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": "Unknown tool."}})
                payload, is_err = state.tool_result(tool_name, msg["params"].get("arguments"))
                return self._send(200, {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": json.dumps(payload)}], "structuredContent": payload, "isError": is_err}})
            return self._send(200, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found."}})

    srv = HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    state.url = f"http://127.0.0.1:{srv.server_port}/api/mcp"
    yield state
    srv.shutdown()
