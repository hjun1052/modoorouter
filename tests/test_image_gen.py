"""Unit tests for SKT Adot All image generation (/v1/images/generations & /v1/images/files/<id>)."""

from __future__ import annotations

import base64
import json
import threading
import unittest
import urllib.error
import urllib.request

from modu_cli.providers import ModuAPIError
from modu_cli.server import ModuGatewayServer


class _FakeAdotImageProvider:
    def __init__(self, authenticated: bool = True):
        self.authenticated = authenticated
        self.png_bytes = b"\x89PNG\r\n\x1a\nFAKEPNGDATA"

    def status(self):
        return {"provider": "adot", "authenticated": self.authenticated, "anonymous": not self.authenticated}

    def download_drive_file(self, drive_file_id: str):
        if drive_file_id != "drv_123":
            raise ModuAPIError("not found", provider="adot", status=404)
        return self.png_bytes, "image/png"

    def generate_image(self, prompt: str, size: str = "1024x1024", on_status=None):
        if not self.authenticated:
            raise ModuAPIError("로그인이 필요합니다.", provider="adot", status=401)
        return {
            "provider": "adot",
            "model": "skt/adot-image",
            "conversation_id": "conv-1",
            "text": "이미지를 생성했습니다.",
            "latency_ms": 1200,
            "images": [
                {
                    "drive_file_id": "drv_123",
                    "b64_json": base64.b64encode(self.png_bytes).decode("ascii"),
                    "mime_type": "image/png",
                    "revised_prompt": prompt,
                }
            ],
        }


class _FakeRouter:
    def __init__(self, authenticated: bool = True):
        self.adot = _FakeAdotImageProvider(authenticated=authenticated)
        self.user_config = {}

    def generate_image(self, prompt: str, size: str = "1024x1024", on_status=None):
        return self.adot.generate_image(prompt, size=size, on_status=on_status)

    def stats(self):
        return {"adot": {"requests": 0}}


class TestAdotImageGeneration(unittest.TestCase):
    def _start(self, authenticated: bool = True):
        fake = _FakeRouter(authenticated=authenticated)
        srv = ModuGatewayServer(("127.0.0.1", 0), router_factory=lambda: fake)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        return srv, f"http://127.0.0.1:{port}"

    def test_images_generations_and_file_proxy(self):
        srv, base = self._start(authenticated=True)
        try:
            req = urllib.request.Request(
                f"{base}/v1/images/generations",
                data=json.dumps({"prompt": "귀여운 고양이", "model": "skt/adot-image"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(body["provider"], "adot")
            self.assertEqual(len(body["data"]), 1)
            item = body["data"][0]
            self.assertEqual(base64.b64decode(item["b64_json"]), b"\x89PNG\r\n\x1a\nFAKEPNGDATA")
            self.assertTrue(item["url"].endswith("/v1/images/files/drv_123"))

            # Proxy download route
            with urllib.request.urlopen(item["url"], timeout=5) as img_resp:
                self.assertEqual(img_resp.status, 200)
                self.assertEqual(img_resp.headers.get("Content-Type"), "image/png")
                self.assertEqual(img_resp.read(), b"\x89PNG\r\n\x1a\nFAKEPNGDATA")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_images_generations_requires_login(self):
        srv, base = self._start(authenticated=False)
        try:
            req = urllib.request.Request(
                f"{base}/v1/images/generations",
                data=json.dumps({"prompt": "고양이"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 401)
            ctx.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
