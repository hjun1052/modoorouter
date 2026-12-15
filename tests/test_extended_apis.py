"""Unit tests for OpenAI STT, Vision attachments, Kakao Newtone TTS, Schedule/Memory CRUD, and Adot controls."""

from __future__ import annotations

import base64
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from modu_cli.mcp_server import ModuMCPServer
from modu_cli.providers import ChatResponse
from modu_cli.providers.adot import _encode_multipart
from modu_cli.server import ModuGatewayServer


class _FakeAdot:
    def __init__(self):
        self.episodic = True
        self.last_attachments = None

    def get_settings(self):
        return {"episodicMemory": self.episodic}

    def set_episodic_memory(self, enabled: bool):
        self.episodic = enabled
        return {"episodicMemory": enabled}

    def list_personas(self):
        return [{"id": "default", "name": "기본"}]

    def generate_image(self, prompt: str, size: str = "1024x1024", on_status=None):
        return {
            "provider": "adot",
            "model": "skt/adot-image",
            "text": "ok",
            "images": [{"drive_file_id": "f1", "b64_json": base64.b64encode(b"PNG").decode("ascii"), "mime_type": "image/png"}],
        }

    def transcribe_audio(self, audio_bytes: bytes, filename: str = "a.mp3", duration_ms: int = 0, report_type: str = "SUMMARY"):
        return {
            "provider": "adot",
            "model": "skt/adot-stt",
            "note_id": "n-1",
            "text": f"전사완료:{filename}:{len(audio_bytes)}",
            "latency_ms": 120,
        }


class _FakeEeum:
    def text_to_speech_bytes(self, text: str, voice: str = "mina", speed: float = 1.0) -> bytes:
        return f"VARCO:{voice}:{text}".encode("utf-8")


class _FakeTalkTalk:
    def __init__(self):
        self.schedules = {"s1": {"id": "s1", "title": "아침 브리핑", "paused": False}}
        self.memories = {"responseStyle": "short"}

    def list_schedules(self):
        return list(self.schedules.values())

    def create_schedule(self, payload):
        self.schedules["s2"] = {"id": "s2", **payload}
        return self.schedules["s2"]

    def pause_schedule(self, sid):
        self.schedules[sid]["paused"] = True
        return self.schedules[sid]

    def resume_schedule(self, sid):
        self.schedules[sid]["paused"] = False
        return self.schedules[sid]

    def run_schedule(self, sid):
        return {"id": sid, "triggered": True}

    def delete_schedule(self, sid):
        return self.schedules.pop(sid, {})

    def list_memories(self):
        return dict(self.memories)

    def save_memory(self, mtype, val):
        self.memories[mtype] = val
        return {mtype: val}

    def delete_memory(self, mtype):
        return {"deleted": self.memories.pop(mtype, None)}

    def text_to_speech_bytes(self, text: str, voice: str = "nana_ai", speed: float = 1.0) -> bytes:
        return f"NEWTONE:{voice}:{text}".encode("utf-8")


class _FakeRouter:
    def __init__(self):
        self.adot = _FakeAdot()
        self.eeum = _FakeEeum()
        self.talktalk = _FakeTalkTalk()
        self.user_config = {}
        self.last_chat_attachments = None

    def stats(self):
        return {"adot": {"requests": 0}, "eeum": {"requests": 0}, "talktalk": {"requests": 0}}

    def _default_order(self, override=None):
        return ["adot", "eeum", "talktalk"]

    def chat(self, prompt, **kwargs):
        self.last_chat_attachments = kwargs.get("attachments")
        txt = f"ATT={len(self.last_chat_attachments or [])}"
        if kwargs.get("on_delta"):
            kwargs["on_delta"](txt)
        return ChatResponse(provider="adot", model="skt/adot-all", text=txt)

    def generate_image(self, prompt, size="1024x1024", on_status=None):
        return self.adot.generate_image(prompt, size=size)

    def transcribe_audio(self, audio_bytes, filename="audio.mp3", duration_ms=0, report_type="SUMMARY"):
        return self.adot.transcribe_audio(audio_bytes, filename=filename, duration_ms=duration_ms, report_type=report_type)


class TestExtendedAPIs(unittest.TestCase):
    def setUp(self):
        self.router = _FakeRouter()
        self.srv = ModuGatewayServer(("127.0.0.1", 0), router_factory=lambda: self.router)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.th.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_whisper_stt_multipart_and_text(self):
        body, ctype = _encode_multipart(
            {"model": "whisper-1", "response_format": "json"},
            [("file", "meeting.mp3", b"FAKEAUDIO123", "audio/mpeg")],
        )
        req = urllib.request.Request(
            f"{self.base}/v1/audio/transcriptions",
            data=body,
            headers={"Content-Type": ctype},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data["text"], "전사완료:meeting.mp3:12")

    def test_dual_tts_varco_and_kakao_newtone(self):
        req1 = urllib.request.Request(
            f"{self.base}/v1/audio/speech",
            data=json.dumps({"input": "안녕", "voice": "mina"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req1, timeout=5) as r1:
            self.assertEqual(r1.read(), "VARCO:mina:안녕".encode("utf-8"))

        req2 = urllib.request.Request(
            f"{self.base}/v1/audio/speech",
            data=json.dumps({"input": "안녕", "voice": "nana_ai"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req2, timeout=5) as r2:
            self.assertEqual(r2.read(), "NEWTONE:nana_ai:안녕".encode("utf-8"))

    def test_vision_image_url_forwarded_as_native_attachment(self):
        b64 = base64.b64encode(b"\x89PNGFAKE").decode("ascii")
        payload = {
            "model": "mor/auto",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "이 사진 설명해줘"},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                }
            ],
        }
        req = urllib.request.Request(
            f"{self.base}/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(out["choices"][0]["message"]["content"], "ATT=1")
        self.assertEqual(len(self.router.last_chat_attachments), 1)
        self.assertEqual(self.router.last_chat_attachments[0]["data"], b"\x89PNGFAKE")

    def test_schedule_memory_and_adot_controls(self):
        # Create + pause + run + delete schedule
        req = urllib.request.Request(
            f"{self.base}/v1/schedules",
            data=json.dumps({"title": "저녁 뉴스"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertEqual(r.status, 201)
        with urllib.request.urlopen(urllib.request.Request(f"{self.base}/v1/schedules/s2/run", data=b"{}", headers={"Content-Type": "application/json"}, method="POST"), timeout=5) as r:
            self.assertTrue(json.loads(r.read())["data"]["triggered"])
        with urllib.request.urlopen(urllib.request.Request(f"{self.base}/v1/schedules/s2", method="DELETE"), timeout=5) as r:
            self.assertTrue(json.loads(r.read())["ok"])

        # Memory save + delete
        with urllib.request.urlopen(urllib.request.Request(f"{self.base}/v1/memories/hobby", data=json.dumps({"value": "코딩"}).encode("utf-8"), headers={"Content-Type": "application/json"}, method="PUT"), timeout=5) as r:
            self.assertEqual(self.router.talktalk.memories["hobby"], "코딩")
        with urllib.request.urlopen(urllib.request.Request(f"{self.base}/v1/memories/hobby", method="DELETE"), timeout=5) as r:
            self.assertNotIn("hobby", self.router.talktalk.memories)

        # Adot episodic memory + personas
        with urllib.request.urlopen(urllib.request.Request(f"{self.base}/v1/adot/episodic-memory", data=json.dumps({"enabled": False}).encode("utf-8"), headers={"Content-Type": "application/json"}, method="PUT"), timeout=5) as r:
            self.assertFalse(self.router.adot.episodic)
        with urllib.request.urlopen(f"{self.base}/v1/adot/personas", timeout=5) as r:
            self.assertEqual(len(json.loads(r.read())["data"]), 1)

    def test_new_mcp_tools(self):
        mcp = ModuMCPServer(router=self.router)
        with tempfile.TemporaryDirectory() as td:
            img_out = Path(td) / "out.png"
            r1 = mcp.handle_message({"id": 1, "method": "tools/call", "params": {"name": "modu_generate_image", "arguments": {"prompt": "고양이", "output_path": str(img_out)}}})
            self.assertFalse(r1["result"]["isError"])
            self.assertEqual(img_out.read_bytes(), b"PNG")

            aud = Path(td) / "a.mp3"
            aud.write_bytes(b"12345")
            r2 = mcp.handle_message({"id": 2, "method": "tools/call", "params": {"name": "modu_transcribe_audio", "arguments": {"audio_path": str(aud)}}})
            self.assertIn("전사완료:a.mp3:5", r2["result"]["content"][0]["text"])

            r3 = mcp.handle_message({"id": 3, "method": "tools/call", "params": {"name": "modu_manage_memory", "arguments": {"action": "save", "memory_type": "city", "value": "Seoul"}}})
            self.assertFalse(r3["result"]["isError"])
            self.assertEqual(self.router.talktalk.memories["city"], "Seoul")

    def test_ssrf_guard_streaming_vision_and_cors(self):
        from modu_cli.server import _is_safe_public_url

        self.assertFalse(_is_safe_public_url("http://127.0.0.1:8790/health"))
        self.assertFalse(_is_safe_public_url("http://169.254.169.254/latest/meta-data"))
        self.assertFalse(_is_safe_public_url("file:///etc/passwd"))

        # Streaming Vision with image-only content (no text)
        b64 = base64.b64encode(b"\x89PNGSTREAM").decode("ascii")
        payload = {
            "model": "mor/auto",
            "stream": True,
            "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}]}],
        }
        req = urllib.request.Request(
            f"{self.base}/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
        self.assertIn("ATT=1", raw)
        self.assertEqual(self.router.last_chat_attachments[0]["data"], b"\x89PNGSTREAM")

        # CORS preflight allows PUT & DELETE
        opt = urllib.request.Request(f"{self.base}/v1/memories/hobby", method="OPTIONS")
        with urllib.request.urlopen(opt, timeout=5) as resp:
            methods = resp.headers.get("Access-Control-Allow-Methods") or ""
        self.assertIn("PUT", methods)
        self.assertIn("DELETE", methods)


if __name__ == "__main__":
    unittest.main()
