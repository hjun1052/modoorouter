"""Unit tests for OmniRoute auto-detection and custom provider registration."""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from modu_cli.omniroute import detect_omniroute, register_omniroute


class _FakeOmniRouteHandler(BaseHTTPRequestHandler):
    nodes = []
    providers = []
    require_token = None

    def log_message(self, fmt, *args):
        return

    def _send(self, code: int, body: dict):
        raw = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _check_auth(self) -> bool:
        if not self.require_token:
            return True
        return self.headers.get("Authorization") == f"Bearer {self.require_token}"

    def do_GET(self):
        if self.path == "/api/health":
            self._send(200, {"status": "ok", "timestamp": "2026-12-15T00:00:00Z"})
            return
        if self.path == "/api/provider-nodes":
            if not self._check_auth():
                self._send(401, {"error": "Unauthorized"})
                return
            self._send(200, {"nodes": self.nodes, "total": len(self.nodes)})
            return
        self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or "0")
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        if not self._check_auth():
            self._send(401, {"error": "Unauthorized"})
            return
        if self.path == "/api/provider-nodes":
            node = {
                "id": f"openai-compatible-chat-{body.get('providerIdSuffix', 'x')}",
                "type": body.get("type"),
                "name": body.get("name"),
                "prefix": body.get("prefix"),
                "baseUrl": body.get("baseUrl"),
            }
            self.nodes.append(node)
            self._send(201, {"node": node})
            return
        if self.path == "/api/providers":
            self.providers.append(body)
            self._send(201, {"connection": body})
            return
        self._send(404, {"error": "not found"})


class TestOmniRouteIntegration(unittest.TestCase):
    def setUp(self):
        _FakeOmniRouteHandler.nodes = []
        _FakeOmniRouteHandler.providers = []
        _FakeOmniRouteHandler.require_token = None
        self.srv = HTTPServer(("127.0.0.1", 0), _FakeOmniRouteHandler)
        self.port = self.srv.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.th.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_detect_and_register_idempotent(self):
        info1 = detect_omniroute(self.base)
        self.assertTrue(info1["detected"])
        self.assertTrue(info1["running"])
        self.assertFalse(info1["registered"])

        res1 = register_omniroute(self.base)
        self.assertTrue(res1["ok"])
        self.assertTrue(res1["created_node"])
        self.assertEqual(res1["node_id"], "openai-compatible-chat-modoorouter")
        self.assertEqual(res1["example_model"], "modoorouter/mor/auto")
        self.assertEqual(len(_FakeOmniRouteHandler.nodes), 1)
        self.assertEqual(len(_FakeOmniRouteHandler.providers), 1)

        # Second detect sees it as already registered; re-register reuses existing node
        info2 = detect_omniroute(self.base)
        self.assertTrue(info2["registered"])
        res2 = register_omniroute(self.base)
        self.assertTrue(res2["ok"])
        self.assertFalse(res2["created_node"])
        self.assertEqual(len(_FakeOmniRouteHandler.nodes), 1)

    def test_auth_required_handled_cleanly(self):
        _FakeOmniRouteHandler.require_token = "secret-key"
        res_fail = register_omniroute(self.base)
        self.assertFalse(res_fail["ok"])
        self.assertEqual(res_fail["reason"], "auth_required")

        res_ok = register_omniroute(self.base, token="secret-key")
        self.assertTrue(res_ok["ok"])


if __name__ == "__main__":
    unittest.main()
