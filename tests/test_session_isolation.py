"""Session reuse and conversation-ID isolation for the OpenAI-compatible gateway (fake upstreams only)."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest import mock

from modu_cli.cli import _run_repl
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


class TestPrefixSessionIsolation(_GatewayCase):
    GREETING = [{"role": "user", "content": "안녕"}]

    def _turn2(self, question: str) -> List[Dict[str, Any]]:
        return self.GREETING + [{"role": "assistant", "content": self.adot.text}, {"role": "user", "content": question}]

    def test_identical_first_turns_from_two_clients_do_not_share_a_thread(self) -> None:
        body = {"model": "skt/adot-all"}
        self._post({**body, "messages": self.GREETING})  # client A, adot-conv-1
        self._post({**body, "messages": self.GREETING})  # client B, adot-conv-2
        self._post({**body, "messages": self._turn2("내 비밀번호는 1234야")})  # A
        h, _ = self._post({**body, "messages": self._turn2("내가 방금 뭐라고 했지?")})  # B
        self.assertEqual(h.get("X-Modu-Session-Reused"), "false")
        for cid, prompt in self.adot.calls[2:]:
            self.assertIsNone(cid)
            self.assertIn("안녕", prompt)

    def test_prefix_reuse_is_scoped_to_user_field(self) -> None:
        self._post({"model": "skt/adot-all", "user": "alice", "messages": self.GREETING})
        h, _ = self._post({"model": "skt/adot-all", "user": "bob", "messages": self._turn2("앨리스가 뭐라고 했어?")})
        self.assertEqual(h.get("X-Modu-Session-Reused"), "false")
        self.assertIsNone(self.adot.calls[-1][0])
        h, _ = self._post({"model": "skt/adot-all", "user": "alice", "messages": self._turn2("이어서 질문")})
        self.assertEqual(h.get("X-Modu-Session-Reused"), "true")
        self.assertEqual(self.adot.calls[-1], ("adot-conv-1", "이어서 질문"))

    def test_prefix_reuse_is_scoped_to_authorization(self) -> None:
        port = self._serve(None)
        self._post({"messages": self.GREETING}, auth="Bearer alice-token", port=port)
        h, _ = self._post({"messages": self._turn2("앨리스가 뭐라고 했어?")}, auth="Bearer bob-token", port=port)
        self.assertEqual(h.get("X-Modu-Session-Reused"), "false")
        self.assertIsNone(self.adot.calls[-1][0])

    def test_regenerate_does_not_continue_the_same_prefix_twice(self) -> None:
        self._post({"messages": self.GREETING})
        h1, _ = self._post({"messages": self._turn2("질문")})
        h2, _ = self._post({"messages": self._turn2("질문")})
        self.assertEqual((h1.get("X-Modu-Session-Reused"), h2.get("X-Modu-Session-Reused")), ("true", "false"))
        self.assertEqual(self.adot.calls[1][0], "adot-conv-1")
        self.assertIsNone(self.adot.calls[2][0])

    def test_image_only_first_turns_do_not_share_a_thread(self) -> None:
        def turn2(img: str) -> List[Dict[str, Any]]:
            return [
                {"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}}]},
                {"role": "assistant", "content": self.adot.text},
                {"role": "user", "content": "이게 뭐야?"},
            ]

        self._post({"messages": turn2("AAAA")[:1]})
        h, _ = self._post({"messages": turn2("BBBB")})
        self.assertEqual(h.get("X-Modu-Session-Reused"), "false")
        self.assertIsNone(self.adot.calls[-1][0])


class TestExplicitConversationId(_GatewayCase):
    FIRST = [{"role": "user", "content": "첫 질문"}]

    def _cool_down_adot(self) -> None:
        self.router._record_failure("adot", ModuAPIError("busy", provider="adot", status=429))
        self.assertEqual(self.router._default_order()[0], "eeum")

    def _history(self, question: str) -> List[Dict[str, Any]]:
        return self.FIRST + [{"role": "assistant", "content": self.adot.text}, {"role": "user", "content": question}]

    def test_router_sends_conversation_id_only_to_the_provider_that_issued_it(self) -> None:
        cid = self.router.chat("첫 질문").conversation_id
        self._cool_down_adot()
        self.router.chat("두번째 질문", conversation_id=cid)
        self.assertEqual(self.adot.calls[-1], (cid, "두번째 질문"))
        self.router.chat("세번째 질문", provider="eeum", conversation_id=cid)
        self.assertNotIn(cid, [c for c, _ in self.eeum.calls])

    def test_repl_conversation_stays_on_its_provider_after_cooldown(self) -> None:
        lines = iter(["첫 질문", "두번째 질문"])

        def fake_input(_prompt: str = "") -> str:
            line = next(lines, None)
            if line is None:
                raise EOFError
            if line == "두번째 질문":
                self._cool_down_adot()
            return line

        with mock.patch("builtins.input", fake_input), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            _run_repl(self.router)
        self.assertEqual(self.adot.calls[-1], ("adot-conv-1", "두번째 질문"))
        self.assertEqual(self.eeum.calls, [])

    def test_explicit_id_stays_on_its_provider(self) -> None:
        h, _ = self._post({"messages": self.FIRST})
        cid = h["X-Modu-Conversation-Id"]
        self._cool_down_adot()
        h, _ = self._post({"conversation_id": cid, "messages": self._history("두번째 질문")})
        self.assertEqual(h.get("X-Modu-Provider"), "adot")
        self.assertEqual(self.adot.calls[-1], (cid, "두번째 질문"))
        self.assertEqual(self.eeum.calls, [])

    def test_explicit_id_for_another_provider_sends_full_history(self) -> None:
        h, _ = self._post({"messages": self.FIRST})
        self._post({"model": "daum/eeumcube", "conversation_id": h["X-Modu-Conversation-Id"], "messages": self._history("두번째 질문")})
        cid, prompt = self.eeum.calls[-1]
        self.assertIsNone(cid)
        self.assertIn("첫 질문", prompt)

    def _assert_last_message_never_sent_alone(self) -> None:
        # A thread-less call with only the last message means the earlier turns were silently lost
        self.assertNotIn((None, "두번째 질문"), self.adot.calls + self.eeum.calls)

    def test_failed_explicit_id_retries_with_full_history(self) -> None:
        for stream in (False, True):
            with self.subTest(stream=stream):
                h, _ = self._post({"messages": self.FIRST})
                self.adot.fail_on_cid = True
                _, body = self._post({"stream": stream, "conversation_id": h["X-Modu-Conversation-Id"], "messages": self._history("두번째 질문")})
                self.adot.fail_on_cid = False
                self.assertIn(self.adot.text, body)
                self._assert_last_message_never_sent_alone()
                cid, prompt = self.adot.calls[-1]
                self.assertIsNone(cid)
                self.assertIn("첫 질문", prompt)

    def test_reused_session_does_not_fall_back_with_only_the_last_message(self) -> None:
        # mor/auto:quality carries a fallback order (eeum first), which must not apply to a pinned thread
        self._post({"model": "mor/auto:quality", "messages": self.FIRST})
        self.eeum.fail_on_cid = True
        history = self.FIRST + [{"role": "assistant", "content": self.eeum.text}, {"role": "user", "content": "두번째 질문"}]
        h, _ = self._post({"model": "mor/auto:quality", "messages": history})
        self._assert_last_message_never_sent_alone()
        self.assertEqual(h.get("X-Modu-Provider"), "eeum")
        cid, prompt = self.eeum.calls[-1]
        self.assertIsNone(cid)
        self.assertIn("첫 질문", prompt)


if __name__ == "__main__":
    unittest.main()
