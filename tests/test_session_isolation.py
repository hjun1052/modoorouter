"""Session reuse and conversation-ID isolation for the OpenAI-compatible gateway (fake upstreams only)."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from modu_cli.providers import ChatResponse, ModuAPIError, ProviderRouter
from modu_cli.server import ModuGatewayServer


class _Upstream:
    """Fake provider.chat: records (conversation_id, prompt) and opens a new thread per fresh call."""

    def __init__(self, name: str, text: str) -> None:
        self.name = name
        self.text = text
        self.calls: List[Tuple[Optional[str], str]] = []
        self.threads = 0
        self.fail_on_cid = False

    def __call__(self, prompt, conversation_id=None, mode="auto", on_delta=None, on_status=None, attachments=None):
        self.calls.append((conversation_id, prompt))
        if conversation_id and self.fail_on_cid:
            raise ModuAPIError("thread not found", provider=self.name, status=404)
        if not conversation_id:
            self.threads += 1
        if on_delta:
            on_delta(self.text)
        return ChatResponse(
            provider=self.name,
            conversation_id=conversation_id or f"{self.name}-conv-{self.threads}",
            text=self.text,
            latency_ms=5,
        )


class _GatewayCase(unittest.TestCase):
    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.router = ProviderRouter(config_dir=Path(td.name))
        self.adot = _Upstream("adot", "안녕하세요! 무엇을 도와드릴까요?")
        self.eeum = _Upstream("eeum", "이음 답변")
        self.router.adot.chat = self.adot
        self.router.eeum.chat = self.eeum
        self.port = self._serve("k")

    def _serve(self, api_key: Optional[str]) -> int:
        srv = ModuGatewayServer(("127.0.0.1", 0), api_key=api_key, router_factory=lambda: self.router)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv.server_address[1]

    def _post(self, body: Dict[str, Any], auth: str = "Bearer k", port: Optional[int] = None) -> Tuple[Dict[str, str], str]:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port or self.port}/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": auth, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as r:
            return dict(r.headers.items()), r.read().decode("utf-8")


class TestUserFieldSession(_GatewayCase):
    def test_user_field_alone_does_not_merge_unrelated_conversations(self) -> None:
        self._post({"user": "u1", "messages": [{"role": "system", "content": "너는 해적이다"}, {"role": "user", "content": "대화 A 질문"}]})
        h, _ = self._post({"user": "u1", "messages": [{"role": "system", "content": "너는 회계사다"}, {"role": "user", "content": "완전히 새로운 대화 B"}]})
        self.assertEqual(h.get("X-Modu-Session-Reused"), "false")
        cid, prompt = self.adot.calls[-1]
        self.assertIsNone(cid)
        self.assertIn("너는 회계사다", prompt)


if __name__ == "__main__":
    unittest.main()
