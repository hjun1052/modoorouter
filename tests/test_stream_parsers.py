"""SSE replay tests for the EumCube and Adot stream parsers against a raw-socket fake upstream (no live calls)."""

from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple
from unittest import mock

from modu_cli.providers import ChatResponse, ModuAPIError, ProviderRouter
from modu_cli.providers.adot import AdotProvider
from modu_cli.providers.eeum import EeumProvider
from modu_cli.server import ModuGatewayServer

Handler = Callable[[socket.socket], None]

SSE_HEAD = (
    b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
    b"Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
)


class FakeUpstream:
    """Raw-socket HTTP server; `route(method, path, nth_hit_of_path)` returns the handler that writes the response."""

    def __init__(self, route: Callable[[str, str, int], Handler]) -> None:
        self.route = route
        self.hits: List[Tuple[str, str]] = []
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        f = conn.makefile("rb")
        try:
            method, path, _ = f.readline().decode().split(" ", 2)
            length = 0
            while True:
                line = f.readline().decode()
                if line in ("\r\n", "\n", ""):
                    break
                key, _, val = line.partition(":")
                if key.strip().lower() == "content-length":
                    length = int(val)
            f.read(length)
            self.hits.append((method, path))
            self.route(method, path, sum(1 for _, p in self.hits if p == path))(conn)
        except (OSError, ValueError):
            pass
        finally:
            f.close()
            conn.close()

    def posts(self, prefix: str) -> int:
        return sum(1 for m, p in self.hits if m == "POST" and p.startswith(prefix))

    def close(self) -> None:
        self.sock.close()


def ok_json(obj: Any) -> Handler:
    raw = json.dumps(obj).encode("utf-8")

    def handler(conn: socket.socket) -> None:
        conn.sendall(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n"
            % len(raw)
            + raw
        )

    return handler


def sse(events: List[Tuple[str, Any]], end: str = "clean", stall: Optional[threading.Event] = None) -> Handler:
    """end: clean (terminating chunk) | incomplete (declared chunk cut short, then FIN) | stall (hold the socket open)."""

    def handler(conn: socket.socket) -> None:
        conn.sendall(SSE_HEAD)
        for ev, data in events:
            raw = ((f"event: {ev}\n" if ev else "") + f"data: {json.dumps(data, ensure_ascii=False)}\n\n").encode("utf-8")
            conn.sendall(b"%x\r\n" % len(raw) + raw + b"\r\n")
        if end == "clean":
            conn.sendall(b"0\r\n\r\n")
        elif end == "incomplete":
            conn.sendall(b"ff\r\npartial")
        elif end == "stall" and stall is not None:
            stall.wait(10)

    return handler


def drop(conn: socket.socket) -> None:
    """Close right after reading the request, before any response bytes."""


def snap(*patches: Any) -> Tuple[str, Any]:
    return ("snapshot", {"thread_id": "T1", "aurora": {"kind": "patches", "patches": list(patches)}})


def text(cid: str, t: str) -> Any:
    return {"op": "upsert_component", "component": {"component": "Text", "id": cid, "text": t}}


def item_done(t: str) -> Tuple[str, Any]:
    return ("thread.item.done", {"item": {"type": "assistant_message", "content": [{"type": "output_text", "text": t}]}})


def block_delta(t: str) -> Tuple[str, Any]:
    return ("block.delta", {"delta": {"content": [{"type": "text", "text": t}]}})


def block_done(t: str) -> Tuple[str, Any]:
    return ("block.done", {"message": {"content": [{"type": "text", "text": t}]}})


ROOT = {"op": "upsert_component", "component": {"component": "Column", "id": "root", "children": ["p1", "p2"]}}
THREAD = ("thread", {"thread_id": "T1"})
EEUM_STREAM = "/ai/moai/stream"


class _ProviderCase(unittest.TestCase):
    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.config_dir = Path(td.name)
        env = mock.patch.dict(os.environ, {"MODU_CITATIONS": "links"})
        env.start()
        self.addCleanup(env.stop)
        self.release = threading.Event()
        self.addCleanup(self.release.set)
        self.streamed = ""

    def upstream(self, route: Callable[[str, str, int], Handler]) -> FakeUpstream:
        up = FakeUpstream(route)
        self.addCleanup(up.close)
        return up

    def _run(self, prov: Any) -> ChatResponse:
        deltas: List[str] = []
        try:
            return prov.chat("질문", on_delta=deltas.append)
        finally:
            self.streamed = "".join(deltas)


class TestEeumStreamParser(_ProviderCase):
    def chat(self, stream_handlers: List[Handler], timeout: int = 5) -> ChatResponse:
        def route(method: str, path: str, n: int) -> Handler:
            if path.startswith("/moai"):
                return ok_json({})
            return stream_handlers[min(n, len(stream_handlers)) - 1]

        self.up = self.upstream(route)
        return self._run(EeumProvider(base_url=self.up.url, config_dir=self.config_dir / "eeum", timeout=timeout))

    # EA-04
    def test_late_source_keeps_streaming_and_appends_links(self) -> None:
        res = self.chat([sse([
            THREAD,
            snap(ROOT, text("p1", "첫 문단[cite-1] 그리고 이어지는 문장")),
            snap({"op": "upsert_source", "id": "1", "source": {"title": "s", "url": "https://v.daum.net/1"}}),
            snap(text("p2", "둘째 문단 계속됩니다.")),
            item_done("첫 문단[cite-1] 그리고 이어지는 문장\n\n둘째 문단 계속됩니다."),
        ])])
        self.assertEqual(
            self.streamed,
            "첫 문단 그리고 이어지는 문장\n\n둘째 문단 계속됩니다.\n\n출처: [1](https://v.daum.net/1)",
        )
        self.assertEqual(res.text, "첫 문단 [1](https://v.daum.net/1) 그리고 이어지는 문장\n\n둘째 문단 계속됩니다.")
        self.assertIsNone(res.error)

    def test_space_before_citation_does_not_stall_strip_stream(self) -> None:
        os.environ["MODU_CITATIONS"] = "strip"
        res = self.chat([sse([
            THREAD,
            snap(ROOT, text("p1", "근거가 있습니다 ")),
            snap(text("p1", "근거가 있습니다 [cite-1]. 다음 문장")),
            item_done("근거가 있습니다 [cite-1]. 다음 문장"),
        ])])
        self.assertEqual(self.streamed, "근거가 있습니다. 다음 문장")
        self.assertIsNone(res.error)

    def test_rewritten_prefix_reports_stalled_stream(self) -> None:
        res = self.chat([sse([
            THREAD,
            snap(ROOT, text("p1", "초안 문장")),
            snap(text("p1", "수정된 문장"), text("p2", "후속 문단")),
            item_done("수정된 문장\n\n후속 문단"),
        ])])
        self.assertEqual(self.streamed, "초안 문장")
        self.assertEqual(res.text, "수정된 문장\n\n후속 문단")
        self.assertTrue(res.error)

    # EA-05
    def test_midstream_timeout_raises_without_second_post(self) -> None:
        handlers = [
            sse([THREAD, snap(ROOT, text("p1", "첫 시도 부분"))], end="stall", stall=self.release),
            sse([THREAD, snap(ROOT, text("p1", "두번째 답")), item_done("두번째 답")]),
        ]
        with mock.patch("modu_cli.providers.eeum.time.sleep"), self.assertRaises(ModuAPIError) as ctx:
            self.chat(handlers, timeout=1)
        self.assertEqual(ctx.exception.status, 502)
        self.assertEqual(self.up.posts(EEUM_STREAM), 1)
        self.assertEqual(self.streamed, "첫 시도 부분")

    def test_cut_chunk_raises_modu_error_without_second_post(self) -> None:
        handlers = [
            sse([THREAD, snap(ROOT, text("p1", "부분 답변"))], end="incomplete"),
            sse([THREAD, snap(ROOT, text("p1", "두번째 답")), item_done("두번째 답")]),
        ]
        with mock.patch("modu_cli.providers.eeum.time.sleep"), self.assertRaises(ModuAPIError) as ctx:
            self.chat(handlers)
        self.assertEqual(ctx.exception.status, 502)
        self.assertEqual(self.up.posts(EEUM_STREAM), 1)

    def test_connection_drop_before_response_still_retries(self) -> None:
        with mock.patch("modu_cli.providers.eeum.time.sleep"):
            res = self.chat([drop, sse([THREAD, snap(ROOT, text("p1", "재시도 답")), item_done("재시도 답")])])
        self.assertEqual(res.text, "재시도 답")
        self.assertEqual(self.up.posts(EEUM_STREAM), 2)

    # EA-06
    def test_missing_terminal_event_marks_partial_answer(self) -> None:
        res = self.chat([sse([THREAD, snap(ROOT, text("p1", "절반만 도착한 답"))])])
        self.assertEqual(res.text, "절반만 도착한 답")
        self.assertTrue(res.error)

    def test_missing_terminal_event_without_text_raises(self) -> None:
        with self.assertRaises(ModuAPIError) as ctx:
            self.chat([sse([THREAD])])
        self.assertEqual(ctx.exception.status, 502)

    # EA-07
    def test_error_event_raises_with_reason(self) -> None:
        with self.assertRaises(ModuAPIError) as ctx:
            self.chat([sse([THREAD, ("error", {"code": "internal", "message": "잠시 문제가 발생했어요"})])])
        self.assertIn("잠시 문제가 발생했어요", str(ctx.exception))
        self.assertEqual(ctx.exception.status, 502)


class TestAdotStreamParser(_ProviderCase):
    def chat(self, stream_handler: Handler) -> ChatResponse:
        def route(method: str, path: str, n: int) -> Handler:
            if path.startswith("/api/me"):
                return ok_json({"anonymous": True})
            if path.startswith("/api/v1/conversations"):
                return ok_json({"id": "C1"})
            return stream_handler

        up = self.upstream(route)
        return self._run(AdotProvider(base_url=up.url, config_dir=self.config_dir / "adot", timeout=5))

    # EA-06
    def test_complete_stream_has_no_error(self) -> None:
        res = self.chat(sse([block_delta("답변"), block_done("답변"), ("done", {})]))
        self.assertEqual(res.text, "답변")
        self.assertIsNone(res.error)

    def test_missing_terminal_event_marks_partial_answer(self) -> None:
        res = self.chat(sse([block_delta("앞부분만")]))
        self.assertEqual(res.text, "앞부분만")
        self.assertTrue(res.error)

    def test_finished_earlier_block_does_not_hide_cut_answer(self) -> None:
        res = self.chat(sse([block_done("검색 중입니다"), block_delta(" 답변 앞부분")]))
        self.assertTrue(res.error)

    def test_missing_terminal_event_without_text_raises(self) -> None:
        with self.assertRaises(ModuAPIError) as ctx:
            self.chat(sse([]))
        self.assertEqual(ctx.exception.status, 502)

    # EA-07
    def test_error_event_after_partial_answer_raises(self) -> None:
        with self.assertRaises(ModuAPIError) as ctx:
            self.chat(sse([block_delta("부분"), ("error", {"code": 502, "message": "잠시 문제가 발생했어요"})]))
        self.assertIn("잠시 문제가 발생했어요", str(ctx.exception))
        self.assertEqual(ctx.exception.status, 502)
        self.assertEqual(self.streamed, "부분")

    def test_error_event_alone_carries_reason(self) -> None:
        with self.assertRaises(ModuAPIError) as ctx:
            self.chat(sse([("error", {"message": {"content": [{"type": "text", "text": "요청을 처리할 수 없어요"}]}})]))
        self.assertIn("요청을 처리할 수 없어요", str(ctx.exception))


TOOLS = [{
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Get city weather",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
    },
}]
FULL_TOOL_CALL = '<tool_call>{"name": "get_weather", "arguments": {"city": "Seoul"}}</tool_call>'


class TestGatewayUsesProviderOutcome(unittest.TestCase):
    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.router = ProviderRouter(config_dir=Path(td.name))
        self.srv = ModuGatewayServer(("127.0.0.1", 0), api_key="k", router_factory=lambda: self.router)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def _fake_adot(self, streamed: str, res: ChatResponse) -> None:
        def chat(prompt, conversation_id=None, mode="auto", on_delta=None, on_status=None, attachments=None):
            if on_delta:
                on_delta(streamed)
            return res

        self.router.adot.chat = chat

    def _post(self, body: dict) -> str:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.srv.server_address[1]}/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": "Bearer k", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as r:
            return r.read().decode("utf-8")

    # EA-04: tool mode must parse the provider's full text, not the (possibly stalled) stream
    def test_streaming_tool_mode_parses_full_text(self) -> None:
        self._fake_adot('<tool_call>{"name": "get_weather"', ChatResponse(provider="adot", text=FULL_TOOL_CALL))
        body = self._post({
            "model": "skt/adot-all",
            "stream": True,
            "messages": [{"role": "user", "content": "서울 날씨"}],
            "tools": TOOLS,
        })
        self.assertIn('"finish_reason": "tool_calls"', body)

    # EA-06: a partial answer flagged by the provider is reported as cut off
    def test_partial_answer_reports_length_finish_reason(self) -> None:
        self._fake_adot("잘린 답", ChatResponse(provider="adot", text="잘린 답", error="잘림"))
        msgs = [{"role": "user", "content": "질문"}]
        d = json.loads(self._post({"model": "skt/adot-all", "messages": msgs}))
        self.assertEqual(d["choices"][0]["finish_reason"], "length")
        body = self._post({"model": "skt/adot-all", "stream": True, "messages": msgs})
        self.assertIn('"finish_reason": "length"', body)


if __name__ == "__main__":
    unittest.main()
