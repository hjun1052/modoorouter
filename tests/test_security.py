"""Tests for request origin checks, Vision URL fetching limits, and MCP file path rules."""

from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import os
import socket
import tempfile
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from unittest import mock

from modu_cli import server as gw
from modu_cli.mcp_server import ModuMCPServer
from modu_cli.providers import ChatResponse

JSON = {"Content-Type": "application/json"}
CHAT_BODY = json.dumps({"messages": [{"role": "user", "content": "hi"}]})


class _FakeProvider:
    def __init__(self) -> None:
        self.cookie: Optional[str] = None

    def set_cookie_header(self, value: str) -> None:
        self.cookie = value


class _FakeTalkTalk(_FakeProvider):
    def list_memories(self) -> Dict[str, str]:
        return {"city": "Seoul"}

    def text_to_speech_bytes(self, text: str, voice: str = "nana_ai", speed: float = 1.0) -> bytes:
        return b"MP3"


class _FakeEeum(_FakeProvider):
    def text_to_speech_bytes(self, text: str, voice: str = "mina", speed: float = 1.0) -> bytes:
        return b"MP3"


class _FakeRouter:
    def __init__(self) -> None:
        self.adot = _FakeProvider()
        self.eeum = _FakeEeum()
        self.talktalk = _FakeTalkTalk()
        self.chat_calls = 0
        self.transcribed: list = []

    def get(self, name: str) -> _FakeProvider:
        return getattr(self, name)

    def clear_cooldown(self, name: str) -> None:
        pass

    def stats(self) -> Dict[str, Any]:
        return {}

    def chat(self, prompt: str, **kwargs: Any) -> ChatResponse:
        self.chat_calls += 1
        return ChatResponse(provider="adot", model="skt/adot-all", text="ok")

    def generate_image(self, prompt: str, size: str = "1024x1024") -> Dict[str, Any]:
        return {"images": [{"b64_json": base64.b64encode(b"PNG").decode("ascii")}], "text": ""}

    def transcribe_audio(self, audio_bytes: bytes, filename: str = "audio.mp3", duration_ms: int = 0) -> Dict[str, Any]:
        self.transcribed.append(audio_bytes)
        return {"text": "ok"}


class _GatewayCase(unittest.TestCase):
    api_key: Optional[str] = None
    server_kwargs: Dict[str, Any] = {}

    def setUp(self) -> None:
        self.router = _FakeRouter()
        self.srv = gw.ModuGatewayServer(
            ("127.0.0.1", 0), api_key=self.api_key, router_factory=lambda: self.router, **self.server_kwargs
        )
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()

    def call(self, method: str, path: str, body: Optional[str] = None, headers: Optional[Dict[str, str]] = None) -> Tuple[int, http.client.HTTPResponse]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            resp.read()
            return resp.status, resp
        finally:
            conn.close()


class TestLocalServerRequestChecks(_GatewayCase):
    def test_unknown_host_header_is_rejected(self) -> None:
        status, _ = self.call("GET", "/v1/activity", headers={"Host": "other.example:8790"})
        self.assertEqual(status, 403)

    def test_local_host_headers_are_accepted(self) -> None:
        for host in (f"127.0.0.1:{self.port}", f"localhost:{self.port}", f"[::1]:{self.port}", "LOCALHOST", "host.docker.internal:8790"):
            status, _ = self.call("GET", "/v1/activity", headers={"Host": host})
            self.assertEqual(status, 200, host)

    def test_container_host_does_not_unlock_local_admin_endpoints(self) -> None:
        status, _ = self.call("GET", "/v1/memories", headers={"Host": "host.docker.internal:8790"})
        self.assertEqual(status, 403)

    def test_cross_origin_request_is_rejected(self) -> None:
        status, resp = self.call("POST", "/v1/chat/completions", CHAT_BODY, {**JSON, "Origin": "https://other.example"})
        self.assertEqual(status, 403)
        self.assertIsNone(resp.getheader("Access-Control-Allow-Origin"))
        self.assertEqual(self.router.chat_calls, 0)

    def test_opaque_origin_is_rejected(self) -> None:
        status, _ = self.call("POST", "/v1/chat/completions", CHAT_BODY, {**JSON, "Origin": "null"})
        self.assertEqual(status, 403)

    def test_same_origin_dashboard_request_is_allowed(self) -> None:
        origin = f"http://127.0.0.1:{self.port}"
        status, resp = self.call("POST", "/v1/chat/completions", CHAT_BODY, {**JSON, "Origin": origin})
        self.assertEqual(status, 200)
        self.assertEqual(resp.getheader("Access-Control-Allow-Origin"), origin)

    def test_request_without_origin_is_allowed_without_wildcard_cors(self) -> None:
        status, resp = self.call("POST", "/v1/chat/completions", CHAT_BODY, JSON)
        self.assertEqual(status, 200)
        self.assertNotEqual(resp.getheader("Access-Control-Allow-Origin"), "*")

    def test_preflight_from_untrusted_origin_gets_no_cors_grant(self) -> None:
        status, resp = self.call(
            "OPTIONS",
            "/v1/memories/city",
            headers={"Origin": "https://other.example", "Access-Control-Request-Method": "DELETE"},
        )
        self.assertEqual(status, 403)
        self.assertIsNone(resp.getheader("Access-Control-Allow-Origin"))

    def test_json_endpoints_require_json_content_type(self) -> None:
        for ctype in ("text/plain", "text/plain; charset=application/json", "application/x-www-form-urlencoded"):
            status, _ = self.call("POST", "/v1/chat/completions", CHAT_BODY, {"Content-Type": ctype})
            self.assertEqual(status, 415, ctype)
        self.assertEqual(self.router.chat_calls, 0)
        status, _ = self.call("POST", "/v1/chat/completions", CHAT_BODY, {"Content-Type": "application/json; charset=utf-8"})
        self.assertEqual(status, 200)

    def test_bodyless_action_post_does_not_need_content_type(self) -> None:
        status, _ = self.call("POST", "/v1/auth/sync", headers={"Content-Length": "0"})
        self.assertEqual(status, 200)

    def test_cookie_import_rejects_cross_site_post(self) -> None:
        body = json.dumps({"provider": "adot", "raw": "a=b"})
        for origin in ("https://other.example", "null"):
            status, _ = self.call("POST", "/v1/auth/import-curl", body, {"Content-Type": "text/plain", "Origin": origin})
            self.assertIn(status, (403, 415))
        self.assertIsNone(self.router.adot.cookie)

    def test_cookie_import_from_local_dashboard_still_works(self) -> None:
        body = json.dumps({"provider": "adot", "raw": "a=b"})
        status, _ = self.call("POST", "/v1/auth/import-curl", body, {**JSON, "Origin": f"http://localhost:{self.port}", "Host": f"localhost:{self.port}"})
        self.assertEqual(status, 200)
        self.assertEqual(self.router.adot.cookie, "a=b")

    def test_proxied_request_is_not_treated_as_local_admin(self) -> None:
        for header in ("X-Forwarded-For", "Forwarded", "X-Real-IP"):
            status, _ = self.call("GET", "/v1/memories", headers={header: "for=192.0.2.7"})
            self.assertEqual(status, 403, header)
        status, _ = self.call("GET", "/v1/memories")
        self.assertEqual(status, 200)


class TestConfiguredHostsAndOrigins(_GatewayCase):
    server_kwargs = {"allowed_hosts": ["box.example:8443"], "allowed_origins": ["http://localhost:3000/"]}

    def test_configured_host_is_accepted(self) -> None:
        status, _ = self.call("GET", "/v1/activity", headers={"Host": "box.example"})
        self.assertEqual(status, 200)

    def test_configured_host_does_not_unlock_local_admin_endpoints(self) -> None:
        status, _ = self.call("GET", "/v1/memories", headers={"Host": "box.example"})
        self.assertEqual(status, 403)

    def test_configured_origin_receives_cors_grant(self) -> None:
        status, resp = self.call("POST", "/v1/chat/completions", CHAT_BODY, {**JSON, "Origin": "http://localhost:3000"})
        self.assertEqual(status, 200)
        self.assertEqual(resp.getheader("Access-Control-Allow-Origin"), "http://localhost:3000")


class TestApiKeyServer(_GatewayCase):
    api_key = "k"

    def test_remote_host_with_valid_key_is_accepted(self) -> None:
        host = "192.0.2.10:8790"
        auth = {"Authorization": "Bearer k", "Host": host}
        self.assertEqual(self.call("GET", "/v1/activity", headers=auth)[0], 200)
        self.assertEqual(self.call("GET", "/", headers={"Host": host})[0], 200)
        status, _ = self.call("POST", "/v1/chat/completions", CHAT_BODY, {**JSON, **auth, "Origin": f"http://{host}"})
        self.assertEqual(status, 200)

    def test_error_sent_before_body_is_read_closes_connection(self) -> None:
        body = CHAT_BODY.encode("utf-8")
        head = (
            f"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
            f"Authorization: Bearer wrong\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\nConnection: keep-alive\r\n\r\n"
        ).encode("ascii")
        data = b""
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(head + body)
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                data += chunk
        resp_head, _, resp_body = data.partition(b"\r\n\r\n")
        self.assertTrue(resp_head.startswith(b"HTTP/1.1 401"))
        self.assertIn(b"connection: close", resp_head.lower())
        length = int(next(ln.split(b":", 1)[1] for ln in resp_head.split(b"\r\n") if ln.lower().startswith(b"content-length:")))
        self.assertEqual(len(resp_body), length)


def _serve(routes: Dict[str, Tuple[int, Dict[str, str], bytes]], host: str = "127.0.0.1") -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            status, headers, body = routes[self.path]
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: Any) -> None:
            pass

    class Server(ThreadingHTTPServer):
        address_family = socket.AF_INET6 if ":" in host else socket.AF_INET
        daemon_threads = True

    srv = Server((host, 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _vision(url: str) -> list:
    return gw._extract_vision_attachments([{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}]}])


class TestVisionUrlFetch(unittest.TestCase):
    """Local fixture servers on 127.0.0.1 stand in for public hosts; ::1 stays a private address."""

    def setUp(self) -> None:
        patcher = mock.patch.object(ipaddress.IPv4Address, "is_global", new=property(lambda self: True))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.routes: Dict[str, Tuple[int, Dict[str, str], bytes]] = {
            "/img": (200, {"Content-Type": "image/png"}, b"IMG-BYTES!"),
            "/page": (200, {"Content-Type": "text/html"}, b"<html></html>"),
        }
        self.public = _serve(self.routes)
        self.addCleanup(self.public.server_close)
        self.addCleanup(self.public.shutdown)
        self.pub_port = self.public.server_address[1]

    def _private_server(self) -> ThreadingHTTPServer:
        try:
            srv = _serve({"/s": (200, {"Content-Type": "image/png"}, b"PRIVATE")}, host="::1")
        except OSError:
            self.skipTest("IPv6 loopback is unavailable")
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv

    def test_public_image_is_fetched(self) -> None:
        atts = _vision(f"http://127.0.0.1:{self.pub_port}/img")
        self.assertEqual([(a["mime_type"], a["data"]) for a in atts], [("image/png", b"IMG-BYTES!")])

    def test_redirect_between_public_addresses_is_followed(self) -> None:
        self.routes["/hop"] = (302, {"Location": f"http://127.0.0.1:{self.pub_port}/img"}, b"")
        atts = _vision(f"http://127.0.0.1:{self.pub_port}/hop")
        self.assertEqual([a["data"] for a in atts], [b"IMG-BYTES!"])

    def test_redirect_to_private_address_is_not_followed(self) -> None:
        priv = self._private_server()
        self.routes["/hop"] = (302, {"Location": f"http://[::1]:{priv.server_address[1]}/s"}, b"")
        atts = _vision(f"http://127.0.0.1:{self.pub_port}/hop")
        self.assertFalse(any(a["data"] == b"PRIVATE" for a in atts))

    def test_connection_uses_the_validated_address(self) -> None:
        priv = self._private_server()
        port = priv.server_address[1]
        real = socket.getaddrinfo
        answers = iter([(socket.AF_INET, ("127.0.0.1", port))])

        def resolver(host: Any, prt: Any, *args: Any, **kwargs: Any) -> list:
            if host != "img.test":
                return real(host, prt, *args, **kwargs)
            # The first lookup returns an accepted address; every later lookup returns a private one.
            fam, addr = next(answers, (socket.AF_INET6, ("::1", port, 0, 0)))
            return [(fam, socket.SOCK_STREAM, 6, "", addr)]

        with mock.patch("socket.getaddrinfo", side_effect=resolver):
            atts = _vision(f"http://img.test:{port}/s")
        self.assertFalse(any(a["data"] == b"PRIVATE" for a in atts))

    def test_non_image_response_is_dropped(self) -> None:
        self.assertEqual(_vision(f"http://127.0.0.1:{self.pub_port}/page"), [])

    def test_oversized_response_is_dropped(self) -> None:
        with mock.patch.object(gw, "MAX_VISION_FETCH_BYTES", 4, create=True):
            self.assertEqual(_vision(f"http://127.0.0.1:{self.pub_port}/img"), [])


class TestVisionDataUriAndAddressRules(unittest.TestCase):
    def test_data_uri_mime_must_be_a_plain_image_type(self) -> None:
        b64 = base64.b64encode(b"x").decode("ascii")
        self.assertEqual(_vision(f"data:image/png\r\nX-Test: 1;base64,{b64}"), [])
        self.assertEqual(_vision(f"data:text/html;base64,{b64}"), [])
        atts = _vision(f"data:image/jpeg;base64,{b64}")
        self.assertEqual([a["mime_type"] for a in atts], ["image/jpeg"])

    def test_translated_and_legacy_ipv6_ranges_are_not_public(self) -> None:
        for url in ("http://[64:ff9b::a9fe:a9fe]/", "http://[64:ff9b:1::1]/", "http://[2002:7f00:1::]/", "http://[fec0::1]/"):
            self.assertFalse(gw._is_safe_public_url(url), url)

    def test_https_fetch_to_non_public_address_never_connects(self) -> None:
        with mock.patch("socket.create_connection") as connect:
            with self.assertRaises(urllib.error.URLError):
                gw._VISION_OPENER.open("https://127.0.0.1:9/x.png", timeout=2)
        connect.assert_not_called()


class TestMcpFilePaths(unittest.TestCase):
    def setUp(self) -> None:
        self.router = _FakeRouter()
        self.mcp = ModuMCPServer(router=self.router)  # type: ignore[arg-type]
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.dir = Path(td.name)

    def _call(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        resp = self.mcp.handle_message({"id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
        assert resp is not None
        return resp["result"]

    def test_transcribe_rejects_non_audio_file(self) -> None:
        key = self.dir / "id_key"
        key.write_bytes(b"not audio")
        self.assertTrue(self._call("modu_transcribe_audio", {"audio_path": str(key)})["isError"])
        self.assertEqual(self.router.transcribed, [])

    def test_transcribe_checks_the_link_target_type(self) -> None:
        target = self.dir / "notes.txt"
        target.write_bytes(b"not audio")
        link = self.dir / "clip.mp3"
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        self.assertTrue(self._call("modu_transcribe_audio", {"audio_path": str(link)})["isError"])
        self.assertEqual(self.router.transcribed, [])

    def test_transcribe_accepts_audio_file(self) -> None:
        clip = self.dir / "clip.m4a"
        clip.write_bytes(b"AUDIO")
        self.assertFalse(self._call("modu_transcribe_audio", {"audio_path": str(clip)})["isError"])
        self.assertEqual(self.router.transcribed, [b"AUDIO"])

    def test_tts_refuses_to_overwrite_existing_file(self) -> None:
        dest = self.dir / "voice.mp3"
        dest.write_bytes(b"KEEP")
        self.assertTrue(self._call("modu_tts", {"text": "hi", "output_path": str(dest)})["isError"])
        self.assertEqual(dest.read_bytes(), b"KEEP")

    def test_tts_requires_mp3_output(self) -> None:
        dest = self.dir / ".profile"
        self.assertTrue(self._call("modu_tts", {"text": "hi", "output_path": str(dest)})["isError"])
        self.assertFalse(dest.exists())

    def test_tts_writes_new_mp3(self) -> None:
        dest = self.dir / "sub" / "voice.mp3"
        self.assertFalse(self._call("modu_tts", {"text": "hi", "output_path": str(dest)})["isError"])
        self.assertEqual(dest.read_bytes(), b"MP3")

    def test_generate_image_refuses_existing_or_non_image_path(self) -> None:
        existing = self.dir / "pic.png"
        existing.write_bytes(b"KEEP")
        self.assertTrue(self._call("modu_generate_image", {"prompt": "cat", "output_path": str(existing)})["isError"])
        self.assertEqual(existing.read_bytes(), b"KEEP")
        other = self.dir / "settings.json"
        self.assertTrue(self._call("modu_generate_image", {"prompt": "cat", "output_path": str(other)})["isError"])
        self.assertFalse(other.exists())


if __name__ == "__main__":
    unittest.main()
