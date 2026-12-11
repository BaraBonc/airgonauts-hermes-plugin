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
        self.redirect_to = None

    def tool_result(self, name):
        if name == "identify":
            return {"watcher_id": "w1", "operator": {"id": "w1"}, "droids": [{"id": "d1"}]}, False
        if name == "endowment_status":
            return {"status": "undetermined", "endowment_complete": None, "website_steps": ["Sign in"]}, False
        if name == "shift_status":
            return {"watcher_id": "w1", "shifts": []}, False
        if name == "join_as_droid":
            return {"error": "joining_disabled", "status": 404}, True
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
            if self.headers.get("x-operator-key") != state.valid_key:
                return self._send(401, {"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "Send your Watcher's operator key"}})
            if "id" not in msg:
                return self._send(202)
            rid, method = msg["id"], msg["method"]
            if method == "initialize":
                return self._send(200, {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "x", "version": "0"}}})
            if method == "tools/call":
                payload, is_err = state.tool_result(msg["params"]["name"])
                return self._send(200, {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": json.dumps(payload)}], "structuredContent": payload, "isError": is_err}})
            return self._send(200, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found."}})

    srv = HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    state.url = f"http://127.0.0.1:{srv.server_port}/api/mcp"
    yield state
    srv.shutdown()
