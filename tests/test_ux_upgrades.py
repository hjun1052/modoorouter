"""Unit tests for UX upgrades:
- Anthropic Messages API (/v1/messages, x-api-key, streaming, tool_use)
- Generic file attachments (type: "file" for PDF/HWP/DOCX)
- TCP PID / UA browser auto-detection & one-click browser login (/v1/auth/browser-detect, /v1/auth/browser-login)
- CLI -c / --continue conversation resolver
- Dashboard UI elements
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from modu_cli.cli import _resolve_continue_conv
from modu_cli.server import ModuGatewayServer


class _FakeProvider:
    def __init__(self, name: str, state_path: Path):
        self.name = name
        self.state_path = state_path
        self.saved_cookie = ""

    def status(self):
        return {"provider": self.name, "authenticated": bool(self.saved_cookie), "anonymous": not self.saved_cookie}

    def set_cookie_header(self, cookie: str):
        self.saved_cookie = cookie


class _FakeRouter:
    def __init__(self, tmpdir: Path, reply_text: str = "안녕하세요! 테스트 응답입니다."):
        self.adot = _FakeProvider("adot", tmpdir / "adot_state.json")
        self.eeum = _FakeProvider("eeum", tmpdir / "eeum_state.json")
        self.talktalk = _FakeProvider("talktalk", tmpdir / "talktalk_state.json")
        self.user_config = {}
        self.reply_text = reply_text
        self.last_ask_kwargs = None

    def get(self, name: str):
        return {"adot": self.adot, "eeum": self.eeum, "talktalk": self.talktalk}[name]

    def chat(self, prompt: str, **kwargs):
        self.last_ask_kwargs = {"prompt": prompt, **kwargs}
        on_delta = kwargs.get("on_delta")
        if on_delta:
            on_delta(self.reply_text[:5])
            on_delta(self.reply_text[5:])
        return SimpleNamespace(
            provider="adot",
            text=self.reply_text,
            conversation_id="conv-ux-1",
            model=kwargs.get("model") or "skt/adot-all",
            latency_ms=120,
            fallback_used=False,
            tried=["adot"],
            citations=[],
            route_attempts=[{"provider": "adot", "ok": True, "latency_ms": 120}],
            fallback_reason="",
            error="",
        )

    def stats(self):
        return {"adot": {"requests": 0}}


class TestUXUpgrades(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmpdir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _start(self, reply_text: str = "안녕하세요! 테스트 응답입니다.", api_key=None):
        fake = _FakeRouter(self.tmpdir, reply_text=reply_text)
        srv = ModuGatewayServer(("127.0.0.1", 0), api_key=api_key, router_factory=lambda: fake)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        return srv, f"http://127.0.0.1:{port}", fake

    def test_anthropic_messages_non_streaming_and_x_api_key(self):
        srv, base, fake = self._start(api_key="sk-secret-123")
        try:
            payload = {
                "model": "claude-sonnet-4-20250514",
                "max_tokens": 1024,
                "system": "항상 간결하게 답하세요.",
                "messages": [{"role": "user", "content": "안녕"}],
            }
            # Missing key -> 401
            bad_req = urllib.request.Request(
                f"{base}/v1/messages",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(bad_req, timeout=5)
            self.assertEqual(ctx.exception.code, 401)

            # Valid x-api-key -> 200
            req = urllib.request.Request(
                f"{base}/v1/messages",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "x-api-key": "sk-secret-123"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(body["type"], "message")
            self.assertEqual(body["role"], "assistant")
            self.assertEqual(body["stop_reason"], "end_turn")
            self.assertEqual(body["content"][0]["type"], "text")
            self.assertEqual(body["content"][0]["text"], "안녕하세요! 테스트 응답입니다.")
            self.assertIn("항상 간결하게 답하세요.", fake.last_ask_kwargs["prompt"])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_anthropic_messages_streaming_sse(self):
        srv, base, _ = self._start()
        try:
            payload = {
                "model": "claude-3-5-sonnet",
                "max_tokens": 256,
                "stream": True,
                "messages": [{"role": "user", "content": "스트림 테스트"}],
            }
            req = urllib.request.Request(
                f"{base}/v1/messages",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                raw = resp.read().decode("utf-8")
            self.assertIn("event: message_start", raw)
            self.assertIn("event: content_block_start", raw)
            self.assertIn("event: content_block_delta", raw)
            self.assertIn("event: message_stop", raw)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_anthropic_messages_tool_use(self):
        tool_reply = '<tool_call>{"name": "get_weather", "arguments": {"city": "Seoul"}}</tool_call>'
        srv, base, _ = self._start(reply_text=tool_reply)
        try:
            payload = {
                "model": "claude-sonnet-4",
                "max_tokens": 512,
                "tools": [
                    {
                        "name": "get_weather",
                        "description": "날씨 조회",
                        "input_schema": {"type": "object", "properties": {"city": {"type": "string"}}},
                    }
                ],
                "messages": [{"role": "user", "content": "서울 날씨?"}],
            }
            req = urllib.request.Request(
                f"{base}/v1/messages",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(body["stop_reason"], "tool_use")
            tool_blocks = [b for b in body["content"] if b.get("type") == "tool_use"]
            self.assertEqual(len(tool_blocks), 1)
            self.assertEqual(tool_blocks[0]["name"], "get_weather")
            self.assertEqual(tool_blocks[0]["input"], {"city": "Seoul"})
        finally:
            srv.shutdown()
            srv.server_close()

    def test_chat_completions_generic_file_attachment(self):
        srv, base, fake = self._start()
        try:
            sample_pdf = b"%PDF-1.4\n%fake-hwp-or-pdf\n"
            payload = {
                "model": "skt/adot-all",
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "이 문서 요약해줘"},
                            {
                                "type": "file",
                                "file": {
                                    "filename": "report.pdf",
                                    "mime_type": "application/pdf",
                                    "data_base64": base64.b64encode(sample_pdf).decode("ascii"),
                                },
                            },
                        ],
                    }
                ],
            }
            req = urllib.request.Request(
                f"{base}/v1/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
            atts = fake.last_ask_kwargs["attachments"]
            self.assertIsNotNone(atts)
            self.assertEqual(len(atts), 1)
            self.assertEqual(atts[0]["filename"], "report.pdf")
            self.assertEqual(atts[0]["data"], sample_pdf)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_browser_detect_and_login_endpoints(self):
        srv, base, fake = self._start()
        try:
            req = urllib.request.Request(
                f"{base}/v1/auth/browser-detect",
                headers={"User-Agent": "Mozilla/5.0 Chrome/130.0.0.0 Safari/537.36"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                info = json.loads(resp.read().decode("utf-8"))
            self.assertIn("browser", info)
            self.assertIn("detected_via", info)
            self.assertIn("cdp_supported", info)

            # Test open action when CDP fails -> returns cdp_unavailable + alternatives for modal
            with mock.patch(
                "modu_cli.cdp_auth.detect_chromium_browsers",
                return_value=[
                    ("Cra", "/Applications/Cra.app/Contents/MacOS/Cra"),
                    ("Google Chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                ],
            ), mock.patch(
                "modu_cli.cdp_auth.launch_chromium_cdp",
                return_value=(None, 9332),
            ), mock.patch(
                "modu_cli.cdp_auth.is_cdp_alive",
                return_value=False,
            ):
                fail_req = urllib.request.Request(
                    f"{base}/v1/auth/browser-login",
                    data=json.dumps({"provider": "adot", "browser": "Cra", "action": "open"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(fail_req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    fail_res = json.loads(resp.read().decode("utf-8"))
                self.assertFalse(fail_res["ok"])
                self.assertEqual(fail_res["reason"], "cdp_unavailable")
                self.assertTrue(any(a["name"] == "Google Chrome" for a in fail_res["alternatives"]))

            # Test open action with mocked launch_chromium_cdp + is_cdp_alive=True
            with mock.patch(
                "modu_cli.cdp_auth.detect_chromium_browsers",
                return_value=[("Cra", "/Applications/Cra.app/Contents/MacOS/Cra")],
            ), mock.patch(
                "modu_cli.cdp_auth.launch_chromium_cdp",
                return_value=(None, 9333),
            ) as mock_launch, mock.patch(
                "modu_cli.cdp_auth.is_cdp_alive",
                return_value=True,
            ):
                open_req = urllib.request.Request(
                    f"{base}/v1/auth/browser-login",
                    data=json.dumps({"provider": "adot", "browser": "Cra", "action": "open"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(open_req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    open_res = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(open_res["ok"])
                self.assertEqual(open_res["browser"], "Cra")
                self.assertEqual(open_res["cdp_port"], 9333)
                self.assertEqual(mock_launch.call_count, 1)

            # Test import action with mocked cdp_auth (reusing srv._cdp_port == 9333)
            with mock.patch(
                "modu_cli.cdp_auth.fetch_cdp_cookies",
                return_value="SESSION=abc123; user=1",
            ) as mock_fetch:
                login_req = urllib.request.Request(
                    f"{base}/v1/auth/browser-login",
                    data=json.dumps({"provider": "adot", "action": "import"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(login_req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    res = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(res["ok"])
                self.assertIn("SESSION=abc123", fake.adot.saved_cookie)
                self.assertEqual(mock_fetch.call_args[0][0], 9333)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_dashboard_contains_new_controls(self):
        srv, base, _ = self._start()
        try:
            with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
                html = resp.read().decode("utf-8")
            self.assertIn('id="chat-file-btn"', html)
            self.assertIn('id="stt-form"', html)
            self.assertIn('id="auth-browser-open"', html)
            self.assertIn('id="browser-modal"', html)
            self.assertIn("ANTHROPIC_BASE_URL", html)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_cli_continue_conv_resolver(self):
        fake = _FakeRouter(self.tmpdir)
        fake.adot.state_path.write_text(json.dumps({"last_conversation_id": "conv-adot-old"}), encoding="utf-8")
        os.utime(fake.adot.state_path, (time.time() - 60, time.time() - 60))
        fake.eeum.state_path.write_text(json.dumps({"last_conversation_id": "conv-eeum-new"}), encoding="utf-8")

        prov, cid = _resolve_continue_conv(fake, "auto")
        self.assertEqual(prov, "eeum")
        self.assertEqual(cid, "conv-eeum-new")

        prov2, cid2 = _resolve_continue_conv(fake, "adot")
        self.assertEqual(prov2, "adot")
        self.assertEqual(cid2, "conv-adot-old")


if __name__ == "__main__":
    unittest.main()
