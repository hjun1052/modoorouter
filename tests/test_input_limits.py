"""입력 상한 초과와 스트림 오류가 정상 응답처럼 보이지 않는지 확인한다."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from modu_cli.providers import ChatResponse, ModuAPIError, ProviderRouter
from modu_cli.server import ModuGatewayServer


class TestInputLimits(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.router = ProviderRouter(config_dir=Path(self._td.name))
        self.router.adot.chat = mock.MagicMock(return_value=ChatResponse(provider="adot", text="에이닷 답변"))
        self.router.eeum.chat = mock.MagicMock(return_value=ChatResponse(provider="eeum", text="이음 답변"))
        self.srv = ModuGatewayServer(("127.0.0.1", 0), api_key="k", router_factory=lambda: self.router)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self._td.cleanup()

    def _post(self, body: dict) -> urllib.request.addinfourl:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": "Bearer k", "Content-Type": "application/json"},
            method="POST",
        )
        return urllib.request.urlopen(req)

    def test_long_prompt_skips_small_providers_without_penalty(self) -> None:
        long_text = "가" * 12000
        res = self.router.chat(long_text, provider="auto", fallback_order=["eeum", "adot"])
        # 이음큐브(1.1만 자)는 호출하지 않고 건너뛰며, 장애로 기록하지 않는다.
        self.router.eeum.chat.assert_not_called()
        self.assertEqual(res.provider, "adot")
        self.assertEqual(self.router._stats["eeum"].get("failures", 0), 0)

    def test_image_auth_failure_does_not_cool_down_chat(self) -> None:
        self.router.adot.generate_image = mock.MagicMock(side_effect=ModuAPIError("login required", provider="adot", status=401))
        with self.assertRaises(ModuAPIError):
            self.router.generate_image("고양이")
        self.assertEqual(self.router.stats()["adot"]["cooldown_remaining_sec"], 0)
        self.assertEqual(self.router.stats()["adot"]["failures"], 1)

    def test_too_long_for_every_provider_is_400(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post({"model": "mor/auto", "messages": [{"role": "user", "content": "가" * 41000}]})
        self.assertEqual(ctx.exception.code, 400)
        body = json.loads(ctx.exception.read())
        self.assertIn("40,000", body["error"]["message"])
        ctx.exception.close()
        self.router.adot.chat.assert_not_called()

    def test_stream_failure_before_output_is_http_error(self) -> None:
        self.router.adot.chat.side_effect = ModuAPIError("adot down", provider="adot", status=500)
        self.router.eeum.chat.side_effect = ModuAPIError("eeum down", provider="eeum", status=500)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post({"model": "mor/auto", "stream": True, "messages": [{"role": "user", "content": "안녕"}]})
        self.assertEqual(ctx.exception.code, 502)
        ctx.exception.close()

    def test_stream_success_still_streams(self) -> None:
        with self._post({"model": "mor/auto", "stream": True, "messages": [{"role": "user", "content": "안녕"}]}) as r:
            self.assertEqual(r.status, 200)
            self.assertIn("text/event-stream", r.headers["Content-Type"])
            raw = r.read().decode("utf-8")
        self.assertIn('"role": "assistant"', raw)
        self.assertIn("[DONE]", raw)


if __name__ == "__main__":
    unittest.main()
