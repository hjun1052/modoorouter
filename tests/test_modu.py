"""Unit tests for modu-ai-cli (router auto-fallback, parallel compare, OpenAI gateway, TTS, MCP)."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from modu_cli.mcp_server import ModuMCPServer, install_mcp_clients, mcp_clients_status, uninstall_mcp_clients
from modu_cli.providers import ChatResponse, ModuAPIError, ProviderRouter, extract_cookie_from_curl
from modu_cli.server import ModuGatewayServer


class TestRouterAndProviders(unittest.TestCase):
    def test_auto_fallback_from_adot_to_eeum(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = ProviderRouter(config_dir=Path(td))
            router.adot.chat = mock.MagicMock(side_effect=ModuAPIError("adot 503", provider="adot", status=503))
            router.eeum.chat = mock.MagicMock(
                return_value=ChatResponse(provider="eeum", conversation_id="e-1", text="이음 응답", latency_ms=120)
            )
            res = router.chat("테스트", provider="auto")
            self.assertEqual(res.provider, "eeum")
            self.assertEqual(res.text, "이음 응답")

    def test_parallel_compare(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = ProviderRouter(config_dir=Path(td))
            router.adot.chat = mock.MagicMock(return_value=ChatResponse(provider="adot", text="에이닷 답"))
            router.eeum.chat = mock.MagicMock(return_value=ChatResponse(provider="eeum", text="이음 답"))
            out = router.compare("비교 질문", providers=["adot", "eeum"])
            self.assertEqual([r.provider for r in out], ["adot", "eeum"])
            self.assertEqual(out[0].text, "에이닷 답")
            self.assertEqual(out[1].text, "이음 답")

    def test_extract_cookie_from_curl(self) -> None:
        raw = "curl 'https://ai4all.kakao.com/api/v1/users/me' -H 'cookie: _kawlt=xyz; _karmt=123'"
        self.assertEqual(extract_cookie_from_curl(raw), "_kawlt=xyz; _karmt=123")


class TestUnifiedGatewayAndMCP(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.router = ProviderRouter(config_dir=Path(self._td.name))
        self.router.adot.chat = mock.MagicMock(
            return_value=ChatResponse(provider="adot", conversation_id="ad-1", text="에이닷 답변", latency_ms=100)
        )
        self.router.eeum.chat = mock.MagicMock(
            return_value=ChatResponse(provider="eeum", conversation_id="ee-1", text="이음 답변", latency_ms=150)
        )
        self.router.eeum.get_trends = mock.MagicMock(
            return_value={"updated_at": "2026-12-15T10:00:00+09:00", "keywords": [{"rank": 1, "keyword": "모두의 AI", "status": "new"}]}
        )
        self.router.eeum.text_to_speech_bytes = mock.MagicMock(return_value=b"ID3\x04MP3")
        self.router.toktok.chat = mock.MagicMock(
            return_value=ChatResponse(provider="toktok", conversation_id="tk-1", text="톡톡 답변", latency_ms=110)
        )

        self.srv = ModuGatewayServer(("127.0.0.1", 0), api_key="k", router_factory=lambda: self.router)
        self.port = self.srv.server_address[1]
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.th.start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self._td.cleanup()

    def _url(self, p: str) -> str:
        return f"http://127.0.0.1:{self.port}{p}"

    def test_models_and_auth(self) -> None:
        with urllib.request.urlopen(self._url("/health")) as r:
            self.assertEqual(r.status, 200)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self._url("/v1/models"))
        self.assertEqual(ctx.exception.code, 401)
        ctx.exception.close()

        req = urllib.request.Request(self._url("/v1/models"), headers={"Authorization": "Bearer k"})
        with urllib.request.urlopen(req) as r:
            ids = [m["id"] for m in json.loads(r.read())["data"]]
            for expected in ("modu-auto", "adot-all", "eeumcube-quality", "toktok", "tts-1"):
                self.assertIn(expected, ids)

    def test_routing_chat_tts_and_trends(self) -> None:
        for model, expected_text, expected_prov in (
            ("adot-all", "에이닷 답변", "adot"),
            ("eeumcube-quality", "이음 답변", "eeum"),
            ("toktok", "톡톡 답변", "toktok"),
        ):
            req = urllib.request.Request(
                self._url("/v1/chat/completions"),
                data=json.dumps({"model": model, "messages": [{"role": "user", "content": "안녕"}]}).encode("utf-8"),
                headers={"Authorization": "Bearer k", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as r:
                d = json.loads(r.read())
                self.assertEqual(d["choices"][0]["message"]["content"], expected_text)
                self.assertEqual(r.headers.get("X-Modu-Provider"), expected_prov)

        req_tts = urllib.request.Request(
            self._url("/v1/audio/speech"),
            data=json.dumps({"model": "tts-1", "input": "안녕", "voice": "mina"}).encode("utf-8"),
            headers={"Authorization": "Bearer k", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_tts) as r:
            self.assertEqual(r.headers.get("Content-Type"), "audio/mpeg")
            self.assertEqual(r.read(), b"ID3\x04MP3")

        req_tr = urllib.request.Request(self._url("/v1/trends"), headers={"Authorization": "Bearer k"})
        with urllib.request.urlopen(req_tr) as r:
            self.assertEqual(json.loads(r.read())["keywords"][0]["keyword"], "모두의 AI")

    def test_mcp_tools_and_install(self) -> None:
        mcp = ModuMCPServer(router=self.router)
        r_cmp = mcp.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "modu_compare", "arguments": {"prompt": "안녕", "providers": ["adot", "eeum"]}}}
        )
        assert r_cmp is not None
        self.assertFalse(r_cmp["result"]["isError"])
        self.assertIn("에이닷 답변", r_cmp["result"]["content"][0]["text"])
        self.assertIn("이음 답변", r_cmp["result"]["content"][0]["text"])

        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "mcp.json"
            with mock.patch("modu_cli.mcp_server._client_paths", return_value={"cursor": ("Cursor", cfg)}):
                self.assertEqual(install_mcp_clients(["cursor"])[0][1], "installed")
                self.assertTrue(mcp_clients_status()[0][1])
                self.assertEqual(uninstall_mcp_clients(["cursor"])[0][1], "removed")
                self.assertFalse(mcp_clients_status()[0][1])


if __name__ == "__main__":
    unittest.main()
