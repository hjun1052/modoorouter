"""Comprehensive unit tests for modu-ai-cli (OpenRouter routing, circuit breaker, race, Responses API, TTS, MCP, CLI)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from modu_cli.cdp_auth import encode_ws_text_frame, filter_cookies_for_domains
from modu_cli.cli import _attach_files
from modu_cli.dashboard import render_dashboard_html
from modu_cli.mcp_server import ModuMCPServer, install_mcp_clients, mcp_clients_status, uninstall_mcp_clients
from modu_cli.providers import (
    ChatResponse,
    ModuAPIError,
    ProviderRouter,
    extract_cookie_from_curl,
    load_user_config,
    resolve_model_spec,
    save_user_config,
)
from modu_cli.server import ModuGatewayServer


class TestRouterAndOpenRouterFeatures(unittest.TestCase):
    def test_openrouter_model_resolution(self) -> None:
        self.assertEqual(resolve_model_spec("mor/auto")[:2], ("auto", "auto"))
        self.assertEqual(resolve_model_spec("modu/auto")[:2], ("auto", "auto"))
        self.assertEqual(resolve_model_spec("skt/adot-all")[:2], ("adot", "auto"))
        self.assertEqual(resolve_model_spec("daum/eeumcube:quality")[:2], ("eeum", "quality"))
        self.assertEqual(resolve_model_spec("kakao/talktalk")[:2], ("talktalk", "auto"))
        self.assertEqual(resolve_model_spec("kakao/toktok")[:2], ("talktalk", "auto"))
        self.assertEqual(resolve_model_spec("mor/auto:race")[:2], ("race", "speed"))
        prov, mode, order, _ = resolve_model_spec("mor/auto:deep")
        self.assertEqual((prov, mode, order), ("auto", "quality", ["eeum", "adot", "talktalk"]))
        # Dynamic suffix
        self.assertEqual(resolve_model_spec("eeum:fast")[:2], ("eeum", "speed"))

    def test_auto_fallback_and_circuit_breaker_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = ProviderRouter(config_dir=Path(td))
            router.adot.chat = mock.MagicMock(side_effect=ModuAPIError("adot 429", provider="adot", status=429))
            router.eeum.chat = mock.MagicMock(
                return_value=ChatResponse(provider="eeum", conversation_id="e-1", text="이음 응답", latency_ms=120)
            )
            res = router.chat("테스트", model="modu/auto")
            self.assertEqual(res.provider, "eeum")
            self.assertTrue(res.fallback_used)
            self.assertTrue(router.is_in_cooldown("adot"))

            # Second call should route directly to eeum first without calling cooled-down adot
            router.adot.chat.reset_mock()
            res2 = router.chat("테스트2", model="modu/auto")
            self.assertEqual(res2.provider, "eeum")
            self.assertFalse(res2.fallback_used)
            router.adot.chat.assert_not_called()

            stats = router.stats()
            self.assertEqual(stats["adot"]["failures"], 1)
            self.assertGreater(stats["adot"]["cooldown_remaining_sec"], 0)
            self.assertEqual(stats["eeum"]["successes"], 2)

    def test_streaming_does_not_splice_on_midstream_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = ProviderRouter(config_dir=Path(td))

            def _partial_fail(prompt, conversation_id=None, mode="auto", on_delta=None, on_status=None):
                if on_delta:
                    on_delta("부분출력")
                raise ModuAPIError("midstream drop", provider="adot", status=502)

            router.adot.chat = mock.MagicMock(side_effect=_partial_fail)
            router.eeum.chat = mock.MagicMock(return_value=ChatResponse(provider="eeum", text="이음답"))
            collected = []
            with self.assertRaises(ModuAPIError):
                router.chat("안녕", provider="auto", on_delta=collected.append)
            self.assertEqual(collected, ["부분출력"])
            router.eeum.chat.assert_not_called()

    def test_parallel_race_returns_fastest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = ProviderRouter(config_dir=Path(td))

            def _slow(*args, **kwargs):
                time.sleep(0.25)
                return ChatResponse(provider="adot", text="느린 답", latency_ms=250)

            def _fast(*args, **kwargs):
                return ChatResponse(provider="eeum", text="빠른 답", latency_ms=10)

            router.adot.chat = mock.MagicMock(side_effect=_slow)
            router.eeum.chat = mock.MagicMock(side_effect=_fast)
            res = router.race("레이스 질문", providers=["adot", "eeum"])
            self.assertEqual(res.provider, "eeum")
            self.assertEqual(res.text, "빠른 답")

    def test_council_synthesizes_multiple_drafts(self) -> None:
        self.assertEqual(resolve_model_spec("mor/auto:council")[0], "council")
        with tempfile.TemporaryDirectory() as td:
            router = ProviderRouter(config_dir=Path(td))
            adot_calls = []

            def fake_adot(prompt, conversation_id=None, mode="auto", on_delta=None, on_status=None):
                adot_calls.append(prompt)
                txt = "최종 합의 답변 [1](https://v.daum.net/1)" if len(adot_calls) > 1 else "에이닷 초안"
                if on_delta:
                    on_delta(txt)
                return ChatResponse(provider="adot", text=txt, latency_ms=20)

            router.adot.chat = fake_adot
            router.eeum.chat = mock.MagicMock(
                return_value=ChatResponse(
                    provider="eeum",
                    text="이음 초안 [1](https://v.daum.net/1)",
                    sources=[{"title": "기사", "url": "https://v.daum.net/1"}],
                    latency_ms=30,
                )
            )
            deltas = []
            res = router.council("핵심 질문", providers=["adot", "eeum"], on_delta=deltas.append)
            self.assertEqual(res.model, "mor/auto:council")
            self.assertIn("최종 합의 답변", res.text)
            self.assertEqual("".join(deltas), res.text)
            self.assertEqual(len(adot_calls), 2)
            self.assertIn("에이닷 초안", adot_calls[1])
            self.assertIn("이음 초안", adot_calls[1])
            self.assertEqual(res.sources[0]["url"], "https://v.daum.net/1")

    def test_parallel_compare(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = ProviderRouter(config_dir=Path(td))
            router.adot.chat = mock.MagicMock(return_value=ChatResponse(provider="adot", text="에이닷 답"))
            router.eeum.chat = mock.MagicMock(return_value=ChatResponse(provider="eeum", text="이음 답"))
            out = router.compare("비교 질문", providers=["adot", "eeum"])
            self.assertEqual([r.provider for r in out], ["adot", "eeum"])
            self.assertEqual(out[0].text, "에이닷 답")
            self.assertEqual(out[1].text, "이음 답")

    def test_user_config_and_file_attach_and_curl(self) -> None:
        raw = "curl 'https://ai4all.kakao.com/api/v1/users/me' -H 'cookie: _kawlt=xyz; _karmt=123'"
        self.assertEqual(extract_cookie_from_curl(raw), "_kawlt=xyz; _karmt=123")
        with tempfile.TemporaryDirectory() as td:
            cfg_dir = Path(td)
            save_user_config({"default_model": "daum/eeumcube:quality", "fallback_order": ["eeum", "adot"]}, cfg_dir)
            loaded = load_user_config(cfg_dir)
            self.assertEqual(loaded["default_model"], "daum/eeumcube:quality")
            self.assertEqual(loaded["fallback_order"], ["eeum", "adot"])

            sample = cfg_dir / "hello.py"
            sample.write_text("print('hi')\n", encoding="utf-8")
            attached = _attach_files("리뷰해줘", [str(sample)], system_prompt="간결하게")
            self.assertIn("[시스템 지침]", attached)
            self.assertIn("[첨부 파일: hello.py]", attached)
            self.assertIn("print('hi')", attached)

    def test_cdp_ws_frame_and_cookie_filter(self) -> None:
        frame = encode_ws_text_frame('{"id":1}')
        self.assertEqual(frame[0], 0x81)
        self.assertTrue(frame[1] & 0x80)  # masked client frame
        filtered = filter_cookies_for_domains(
            [
                {"domain": ".kakao.com", "name": "_kawlt", "value": "abc"},
                {"domain": "ai4all.kakao.com", "name": "sid", "value": "xyz"},
                {"domain": "evil.com", "name": "bad", "value": "1"},
            ],
            ("ai4all.kakao.com", "kakao.com"),
        )
        self.assertIn("_kawlt=abc", filtered)
        self.assertIn("sid=xyz", filtered)
        self.assertNotIn("bad=1", filtered)


class TestUnifiedGatewayAndMCP(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.router = ProviderRouter(config_dir=Path(self._td.name))
        self.router.adot.chat = mock.MagicMock(
            return_value=ChatResponse(provider="adot", conversation_id="ad-1", text="에이닷 답변 STOP 나머지", latency_ms=100)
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

    def _post(self, path: str, body: dict) -> tuple:
        req = urllib.request.Request(
            self._url(path),
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": "Bearer k", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as r:
            return r.status, dict(r.headers.items()), json.loads(r.read())

    def test_models_single_model_stats_and_auth(self) -> None:
        with urllib.request.urlopen(self._url("/health")) as r:
            self.assertEqual(r.status, 200)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self._url("/v1/models"))
        self.assertEqual(ctx.exception.code, 401)
        ctx.exception.close()

        req = urllib.request.Request(self._url("/v1/models"), headers={"Authorization": "Bearer k"})
        with urllib.request.urlopen(req) as r:
            ids = [m["id"] for m in json.loads(r.read())["data"]]
            for expected in ("mor/auto", "skt/adot-all", "daum/eeumcube:quality", "kakao/talktalk", "modu-auto", "tts-1"):
                self.assertIn(expected, ids)

        req_one = urllib.request.Request(self._url("/v1/models/skt%2Fadot-all"), headers={"Authorization": "Bearer k"})
        with urllib.request.urlopen(req_one) as r:
            self.assertEqual(json.loads(r.read())["id"], "skt/adot-all")

        req_st = urllib.request.Request(self._url("/v1/stats"), headers={"Authorization": "Bearer k"})
        with urllib.request.urlopen(req_st) as r:
            d_st = json.loads(r.read())
            self.assertIn("adot", d_st["providers"])
            self.assertEqual(d_st["fallback_order"], self.router._default_order())

        # Embedded local web dashboard
        with urllib.request.urlopen(self._url("/")) as r:
            self.assertEqual(r.status, 200)
            self.assertIn("text/html", r.headers.get("Content-Type") or "")
            self.assertIn("ModooRouter", r.read().decode("utf-8"))

        status_imp, _, d_imp = self._post(
            "/v1/auth/import-curl",
            {"provider": "toktok", "raw": "curl 'https://ai4all.kakao.com/' -H 'cookie: _kawlt=abc'"},
        )
        self.assertEqual(status_imp, 200)
        self.assertTrue(d_imp["ok"])

    def test_openrouter_models_fallback_stop_responses_and_compare(self) -> None:
        # 1. Stop sequence + headers
        status, hdrs, d = self._post(
            "/v1/chat/completions",
            {"model": "skt/adot-all", "messages": [{"role": "user", "content": "안녕"}], "stop": ["STOP"]},
        )
        self.assertEqual(status, 200)
        self.assertEqual(d["choices"][0]["message"]["content"], "에이닷 답변 ")
        self.assertEqual(hdrs.get("X-Modu-Provider"), "adot")

        # 2. OpenRouter models: [...] fallback array
        self.router.toktok.chat = mock.MagicMock(side_effect=ModuAPIError("401", provider="toktok", status=401))
        _, hdrs2, d2 = self._post(
            "/v1/chat/completions",
            {"models": ["kakao/toktok", "daum/eeumcube:quality"], "messages": [{"role": "user", "content": "폴백"}]},
        )
        self.assertEqual(d2["choices"][0]["message"]["content"], "이음 답변")
        self.assertEqual(hdrs2.get("X-Modu-Provider"), "eeum")
        self.assertEqual(hdrs2.get("X-Modu-Fallback-Used"), "true")

        # 3. OpenAI Responses API (/v1/responses)
        _, hdrs3, d3 = self._post(
            "/v1/responses",
            {"model": "daum/eeumcube", "instructions": "한국어로", "input": "테스트"},
        )
        self.assertEqual(d3["object"], "response")
        self.assertEqual(d3["output_text"], "이음 답변")
        self.assertEqual(hdrs3.get("X-Modu-Provider"), "eeum")

        # 4. Parallel compare endpoint (/v1/compare)
        _, _, d4 = self._post("/v1/compare", {"prompt": "비교", "providers": ["adot", "eeum"]})
        self.assertEqual(len(d4["results"]), 2)
        self.assertEqual(d4["results"][1]["text"], "이음 답변")

    def test_tts_trends_and_mcp_tools(self) -> None:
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

        mcp = ModuMCPServer(router=self.router)
        r_models = mcp.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "modu_models", "arguments": {}}})
        assert r_models is not None
        self.assertFalse(r_models["result"]["isError"])
        self.assertIn("skt/adot-all", r_models["result"]["content"][0]["text"])

        r_cmp = mcp.handle_message(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "modu_compare", "arguments": {"prompt": "안녕", "providers": ["adot", "eeum"]}}}
        )
        assert r_cmp is not None
        self.assertFalse(r_cmp["result"]["isError"])
        self.assertIn("이음 답변", r_cmp["result"]["content"][0]["text"])

        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "mcp.json"
            with mock.patch("modu_cli.mcp_server._client_paths", return_value={"cursor": ("Cursor", cfg)}):
                self.assertEqual(install_mcp_clients(["cursor"])[0][1], "installed")
                self.assertTrue(mcp_clients_status()[0][1])
                self.assertEqual(uninstall_mcp_clients(["cursor"])[0][1], "removed")
                self.assertFalse(mcp_clients_status()[0][1])

    def test_tool_calling_prefix_multiturn_fallback_order_and_activity(self) -> None:
        # 1. OpenAI Tool Calling (non-streaming + streaming)
        tool_spec = [
            {
                "type": "function",
                "function": {
                    "name": "get_weather",
                    "description": "Get city weather",
                    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
                },
            }
        ]
        self.router.adot.chat = mock.MagicMock(
            return_value=ChatResponse(
                provider="adot",
                text='<tool_call>{"name": "get_weather", "arguments": {"city": "Seoul"}}</tool_call>',
                conversation_id="conv-tool-1",
                latency_ms=42,
            )
        )
        st, _, d = self._post(
            "/v1/chat/completions",
            {"model": "skt/adot-all", "messages": [{"role": "user", "content": "서울 날씨"}], "tools": tool_spec},
        )
        self.assertEqual(st, 200)
        self.assertEqual(d["choices"][0]["finish_reason"], "tool_calls")
        tcs = d["choices"][0]["message"]["tool_calls"]
        self.assertEqual(len(tcs), 1)
        self.assertEqual(tcs[0]["function"]["name"], "get_weather")
        self.assertEqual(json.loads(tcs[0]["function"]["arguments"]), {"city": "Seoul"})

        # Streaming tool call emits OpenAI tool_calls delta + finish_reason=tool_calls
        req_s = urllib.request.Request(
            self._url("/v1/chat/completions"),
            data=json.dumps(
                {"model": "skt/adot-all", "stream": True, "messages": [{"role": "user", "content": "서울 날씨"}], "tools": tool_spec}
            ).encode("utf-8"),
            headers={"Authorization": "Bearer k", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_s) as r:
            sse_body = r.read().decode("utf-8")
        self.assertIn('"tool_calls"', sse_body)
        self.assertIn('"get_weather"', sse_body)
        self.assertIn('"finish_reason": "tool_calls"', sse_body)

        # 2. Automatic prefix-hash native multi-turn session reuse
        seen_cids = []

        def fake_adot(prompt, conversation_id=None, mode="auto", on_delta=None, on_status=None):
            seen_cids.append((conversation_id, prompt))
            return ChatResponse(provider="adot", text=f"응답:{len(seen_cids)}", conversation_id="cid-native-1", latency_ms=20)

        self.router.adot.chat = fake_adot
        _, h1, _ = self._post("/v1/chat/completions", {"model": "skt/adot-all", "messages": [{"role": "user", "content": "첫 질문"}]})
        self.assertEqual(h1.get("X-Modu-Session-Reused"), "false")
        _, h2, _ = self._post(
            "/v1/chat/completions",
            {
                "model": "skt/adot-all",
                "messages": [
                    {"role": "user", "content": "첫 질문"},
                    {"role": "assistant", "content": "응답:1"},
                    {"role": "user", "content": "두번째 질문"},
                ],
            },
        )
        self.assertEqual(h2.get("X-Modu-Session-Reused"), "true")
        self.assertEqual(seen_cids[1][0], "cid-native-1")
        self.assertEqual(seen_cids[1][1], "두번째 질문")

        # 3. Fallback order persistence API
        st_o, _, d_o = self._post("/v1/config/fallback-order", {"order": ["eeum", "adot", "talktalk"]})
        self.assertEqual(st_o, 200)
        self.assertEqual(d_o["configured_order"], ["eeum", "adot", "talktalk"])
        self.assertEqual(d_o["fallback_order"][0], "eeum")

        # 4. Activity log endpoint
        req_a = urllib.request.Request(self._url("/v1/activity?limit=10"), headers={"Authorization": "Bearer k"})
        with urllib.request.urlopen(req_a) as r:
            act = json.loads(r.read())["items"]
        self.assertGreaterEqual(len(act), 4)
        self.assertTrue(any(it.get("tool_calls", 0) == 1 for it in act))
        self.assertTrue(any(it.get("session_reused") is True for it in act))

        # 5. Citation style API + Aurora parser/citation formatter
        st_c, _, d_c = self._post("/v1/config/citations", {"style": "strip"})
        self.assertEqual(st_c, 200)
        self.assertEqual(d_c["citation_style"], "strip")
        from modu_cli.providers.eeum import _AuroraState, format_citations
        smap = {"1": {"url": "https://v.daum.net/1"}, "4": {"url": "https://v.daum.net/4"}}
        raw_txt = "핵심 요약입니다. [cite-1][cite-4]"
        self.assertEqual(format_citations(raw_txt, smap, "links"), "핵심 요약입니다. [1](https://v.daum.net/1) [4](https://v.daum.net/4)")
        self.assertEqual(format_citations(raw_txt, smap, "strip"), "핵심 요약입니다.")
        self.assertEqual(format_citations(raw_txt, smap, "raw"), raw_txt)
        aur = _AuroraState()
        aur.apply({
            "kind": "patches",
            "patches": [
                {"op": "upsert_component", "component": {"component": "Column", "id": "root", "children": ["p1", "h1", "l1"]}},
                {"op": "upsert_component", "component": {"component": "Text", "id": "p1", "text": "요약[^1]"}},
                {"op": "upsert_component", "component": {"component": "Text", "id": "h1", "text": "세부", "variant": "h3"}},
                {"op": "upsert_component", "component": {"component": "TextList", "id": "l1", "items": [{"text": "항목1[^4]"}]}},
                {"op": "upsert_source", "id": "1", "source": {"title": "기사1", "url": "https://v.daum.net/1"}},
                {"op": "upsert_source", "id": "4", "source": {"title": "기사4", "url": "https://v.daum.net/4"}},
            ],
        })
        md_out = format_citations(aur.render_markdown(), aur.source_map, "links")
        self.assertIn("[1](https://v.daum.net/1)", md_out)
        self.assertIn("### 세부", md_out)
        self.assertIn("- 항목1 [4](https://v.daum.net/4)", md_out)


class TestLiveHealthcheck(unittest.TestCase):
    def _run(self, **gateway_chat: object) -> tuple:
        """Run the healthcheck offline: direct provider checks pass, the gateway uses `gateway_chat`."""
        path = Path(__file__).resolve().parent.parent / "scripts" / "live_healthcheck.py"
        spec = importlib.util.spec_from_file_location("live_healthcheck", path)
        hc = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(hc)  # type: ignore[union-attr]
        direct = mock.Mock()
        direct.adot.chat.return_value = direct.eeum.chat.return_value = ChatResponse(provider="adot", text="1")
        direct.eeum.text_to_speech_bytes.return_value = b"0" * 2000
        direct.eeum.get_trends.return_value = {"keywords": ["a"]}
        env = {k: v for k, v in os.environ.items() if k not in ("MODU_TALKTALK_COOKIE", "GITHUB_STEP_SUMMARY", "MODU_API_KEY")}
        out = io.StringIO()
        with mock.patch.object(hc, "ProviderRouter", return_value=direct), mock.patch.object(
            ProviderRouter, "chat", **gateway_chat
        ), mock.patch.object(hc.time, "sleep"), mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out):
            return hc.main(), out.getvalue()

    def test_gateway_answer_passes(self) -> None:
        def answer(*_a: object, on_delta=None, **_k: object) -> ChatResponse:
            on_delta("1")
            return ChatResponse(provider="adot", text="1")

        code, report = self._run(side_effect=answer)
        self.assertEqual(code, 0, report)

    def test_gateway_error_stream_fails(self) -> None:
        code, report = self._run(side_effect=RuntimeError("all providers down"))
        self.assertEqual(code, 1, report)
        self.assertIn("all providers down", report)


class TestDashboard(unittest.TestCase):
    def test_placeholders_are_filled(self) -> None:
        self.assertNotRegex(render_dashboard_html(), r"__[A-Z_]+__")
        self.assertIn("KEY_REQUIRED = true", render_dashboard_html(api_key_required=True))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_answer_markdown_is_escaped_and_formatted(self) -> None:
        html = render_dashboard_html()
        md_js = re.search(r"// md:start.*?\n(.*?)// md:end", html, re.S).group(1)  # type: ignore[union-attr]
        cases = [
            ("<img src=x onerror=alert(1)>", "<p>&lt;img src=x onerror=alert(1)&gt;</p>"),
            ("[x](javascript:alert(1))", "<p>[x](javascript:alert(1))</p>"),
            ('[x](https://a.b/"onclick="y)', '<p><a href="https://a.b/&quot;onclick=&quot;y" target="_blank" rel="noopener noreferrer">x</a></p>'),
            ("**굵게**와 `a*b*c`", "<p><strong>굵게</strong>와 <code>a*b*c</code></p>"),
            ("3 * 4 * 5", "<p>3 * 4 * 5</p>"),
            ("# 제목\n본문", "<h3>제목</h3><p>본문</p>"),
            ("- a\n  - b\n- c", "<ul><li>a<ul><li>b</li></ul></li><li>c</li></ul>"),
            ("1. a\n\n2. b", '<ol start="1"><li>a</li><li>b</li></ol>'),
            ("|a|b|\n|-|-|\n|<i>|2|", '<div class="tbl"><table><thead><tr><th>a</th><th>b</th></tr></thead><tbody><tr><td>&lt;i&gt;</td><td>2</td></tr></tbody></table></div>'),
            ("```js\n<b>\n", "<pre><code>&lt;b&gt;\n</code></pre>"),
            ("---", "<hr>"),
        ]
        script = md_js + "\nconsole.log(JSON.stringify(" + json.dumps([c[0] for c in cases]) + ".map(md)));"
        out = subprocess.run(["node", "-"], input=script.encode("utf-8"), capture_output=True, check=True, timeout=30).stdout
        for (src, want), got in zip(cases, json.loads(out.decode("utf-8"))):
            self.assertEqual(got, want, src)


if __name__ == "__main__":
    unittest.main()
