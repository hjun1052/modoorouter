"""톡톡박사 provider를 실제 chatkit 규칙을 흉내 낸 가짜 서버로 검증한다 (2026-12 실측 기준).

기존 테스트는 ToktokProvider.chat을 통째로 모킹해서 HTTP 요청 형식과 SSE 파싱을 전혀 실행하지 않았다.
이 가짜 서버는 실서비스처럼 다음을 강제한다.
  - Authorization 헤더는 토큰만 받는다("Bearer " 접두어는 401, ERR-CHAT-90401)
  - POST /threads는 본문이 없어야 한다(본문이 있으면 400, ERR-CHAT-90400)
  - /run 입력은 1,000자까지다(초과 시 400, ERR-CHAT-90400)
관찰하지 못한 부분(text 파트의 text_delta 모양)은 thinking 파트의 이벤트 구조를 따라 가정했다.
"""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from modu_cli.providers import ModuAPIError
from modu_cli.providers.toktok import ToktokProvider

TOKEN = "tok.en.value"


def _sse(events):
    return "".join("data: " + json.dumps(e, ensure_ascii=False) + "\n\n" for e in events).encode("utf-8")


def _answer_events(thinking, answer):
    item = "item-1"
    return [
        {"type": "turn.started"},
        {"type": "thread.item.added", "item": {"id": item, "type": "assistant_message", "contents": []}},
        {"type": "thread.item.updated", "itemId": item,
         "update": {"type": "assistant_message.content_part.added", "contentIndex": 0,
                    "content": {"type": "thinking", "text": ""}}},
        {"type": "thread.item.updated", "itemId": item,
         "update": {"type": "assistant_message.content_part.text_delta", "contentIndex": 0, "delta": thinking}},
        {"type": "thread.item.updated", "itemId": item,
         "update": {"type": "assistant_message.content_part.added", "contentIndex": 1,
                    "content": {"type": "text", "text": ""}}},
        {"type": "thread.item.updated", "itemId": item,
         "update": {"type": "assistant_message.content_part.text_delta", "contentIndex": 1, "delta": answer[:2]}},
        {"type": "thread.item.updated", "itemId": item,
         "update": {"type": "assistant_message.content_part.text_delta", "contentIndex": 1, "delta": answer[2:]}},
        {"type": "thread.item.done",
         "item": {"id": item, "type": "assistant_message", "contents": [{"type": "text", "text": answer}]}},
    ]


class _FakeChatkit(BaseHTTPRequestHandler):
    # 서버 인스턴스에 심은 값: run_events(list), agreed(bool), log(list)
    def log_message(self, *args):  # 테스트 출력 소음 방지
        pass

    def _send(self, code, body, ctype="application/json"):
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _auth_ok(self):
        if self.headers.get("Authorization") == TOKEN:
            return True
        self._send(401, {"message": "인증 정보가 유효하지 않습니다.", "code": "ERR-CHAT-90401"})
        return False

    def do_GET(self):
        self.server.log.append(("GET", self.path))
        if self.path == "/api/v1/users/me":
            if not self.server.agreed:
                return self._send(403, {"code": "ERR-AOA-10422", "message": "필수 약관에 동의해야 서비스를 이용할 수 있습니다."})
            return self._send(200, {"userId": 1, "accessToken": TOKEN})
        self._send(404, {})

    def do_DELETE(self):
        self.server.log.append(("DELETE", self.path))
        if self._auth_ok():
            self._send(200, {})

    def do_POST(self):
        body = self._body()
        self.server.log.append(("POST", self.path))
        if not self._auth_ok():
            return
        if self.path == "/api/v1/threads":
            if body:
                return self._send(400, {"message": "요청 정보가 올바르지 않습니다.", "code": "ERR-CHAT-90400"})
            return self._send(200, {"id": "thread-1"})
        if self.path.endswith("/run"):
            req = json.loads(body)
            self.server.last_run = req
            prompt = req["input"]["prompt"]
            if len(prompt) > 1000:
                return self._send(400, {"message": "최대 1000자까지 입력할 수 있습니다.", "code": "ERR-CHAT-90400"})
            self._send(200, _sse(self.server.run_events), "text/event-stream")
            return
        self._send(404, {})


class TalktalkChatkitTest(unittest.TestCase):
    def setUp(self):
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), _FakeChatkit)
        self.srv.log, self.srv.agreed, self.srv.last_run = [], True, None
        self.srv.run_events = _answer_events("We need to answer.", "안녕하세요")
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.tmp = tempfile.TemporaryDirectory()
        self.prov = ToktokProvider(aoa_url=base, chatkit_url=base, config_dir=Path(self.tmp.name), timeout=10)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def test_answer_excludes_thinking_and_streams_text_only(self):
        got = []
        res = self.prov.chat("안녕", on_delta=got.append)
        self.assertEqual(res.text, "안녕하세요")
        self.assertEqual("".join(got), "안녕하세요")
        self.assertEqual(res.conversation_id, "thread-1")
        self.assertEqual(self.srv.last_run["input"]["metadata"], {"inputMode": "TEXT"})
        self.assertNotIn(("DELETE", "/api/v1/threads/thread-1"), self.srv.log)  # 성공한 스레드는 보존

    def test_safety_error_event_raises_and_deletes_new_thread(self):
        self.srv.run_events = [
            {"type": "turn.started"},
            {"error": {"code": "ERR-CHAT-30410", "message": "사용자 입력이 안전 정책에 위배되어 요청을 처리할 수 없습니다."}},
        ]
        with self.assertRaises(ModuAPIError) as cm:
            self.prov.chat("x")
        self.assertEqual(cm.exception.status, 400)
        self.assertIn("ERR-CHAT-30410", str(cm.exception))
        self.assertIn(("DELETE", "/api/v1/threads/thread-1"), self.srv.log)

    def test_empty_answer_is_a_failure_not_a_success(self):
        self.srv.run_events = [{"type": "turn.started"}]
        with self.assertRaises(ModuAPIError) as cm:
            self.prov.chat("x")
        self.assertEqual(cm.exception.status, 502)

    def test_prompt_over_1000_chars_is_rejected_before_any_request(self):
        with self.assertRaises(ModuAPIError) as cm:
            self.prov.chat("가" * 1001)
        self.assertEqual(cm.exception.status, 400)
        self.assertEqual(cm.exception.payload, {"code": "context_length_exceeded"})
        self.assertEqual(self.srv.log, [])  # 토큰 발급과 스레드 생성조차 하지 않는다

    def test_exactly_1000_chars_is_accepted(self):
        self.assertEqual(self.prov.chat("가" * 1000).text, "안녕하세요")

    def test_existing_thread_is_not_deleted_on_failure(self):
        self.srv.run_events = [{"error": {"code": "ERR-CHAT-30410", "message": "차단"}}]
        with self.assertRaises(ModuAPIError):
            self.prov.chat("x", conversation_id="thread-9")
        self.assertFalse([e for e in self.srv.log if e[0] == "DELETE"])

    def test_terms_not_agreed_gets_actionable_error(self):
        self.srv.agreed = False
        with self.assertRaises(ModuAPIError) as cm:
            self.prov.chat("x")
        self.assertEqual(cm.exception.status, 403)
        self.assertIn("약관", str(cm.exception))
        self.assertEqual(cm.exception.payload["code"], "ERR-AOA-10422")


if __name__ == "__main__":
    unittest.main()
