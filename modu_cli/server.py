"""Unified OpenAI-compatible HTTP gateway for Korean '모두의 AI' (에이닷올 · 이음큐브 · 톡톡박사)."""

from __future__ import annotations

import hmac
import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .providers import ModuAPIError, ProviderRouter

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8790
MAX_BODY_BYTES = 16 * 1024 * 1024

AVAILABLE_MODELS: List[Dict[str, Any]] = [
    {"id": "modu-auto", "object": "model", "owned_by": "modu-ai-cli"},
    {"id": "adot-all", "object": "model", "owned_by": "skt-adot"},
    {"id": "eeumcube", "object": "model", "owned_by": "daum-eeumcube"},
    {"id": "eeumcube-speed", "object": "model", "owned_by": "daum-eeumcube"},
    {"id": "eeumcube-balanced", "object": "model", "owned_by": "daum-eeumcube"},
    {"id": "eeumcube-quality", "object": "model", "owned_by": "daum-eeumcube"},
    {"id": "toktok", "object": "model", "owned_by": "kakao-ai4all"},
    {"id": "tts-1", "object": "model", "owned_by": "nc-varco-eeumcube"},
]

MODEL_ROUTING: Dict[str, Tuple[str, str]] = {
    "modu-auto": ("auto", "auto"),
    "auto": ("auto", "auto"),
    "adot": ("adot", "auto"),
    "adot-all": ("adot", "auto"),
    "eeum": ("eeum", "auto"),
    "eeumcube": ("eeum", "auto"),
    "eeumcube-speed": ("eeum", "speed"),
    "eeumcube-balanced": ("eeum", "balanced"),
    "eeumcube-quality": ("eeum", "quality"),
    "toktok": ("toktok", "auto"),
    "kakao": ("toktok", "auto"),
}

EFFORT_TO_MODE: Dict[str, str] = {
    "minimal": "speed",
    "low": "speed",
    "medium": "balanced",
    "high": "quality",
    "xhigh": "quality",
}


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(x.get("text") or "") if isinstance(x, dict) else str(x)
            for x in content
            if x
        )
    return "" if content is None else str(content)


def build_prompt(messages: List[Dict[str, Any]], has_conv: bool = False) -> str:
    norm = [
        (str(m.get("role") or "user").lower(), _extract_text(m.get("content")).strip())
        for m in messages
        if isinstance(m, dict) and _extract_text(m.get("content")).strip()
    ]
    if not norm:
        return ""
    if has_conv:
        for role, txt in reversed(norm):
            if role == "user":
                return txt
        return norm[-1][1]
    sys_p = [t for r, t in norm if r in ("system", "developer")]
    conv = [(r, t) for r, t in norm if r not in ("system", "developer")]
    if not sys_p and len(conv) == 1:
        return conv[0][1]
    parts: List[str] = []
    if sys_p:
        parts.append("[시스템 지침]\n" + "\n\n".join(sys_p))
    if len(conv) == 1:
        parts.append(conv[0][1])
    elif conv:
        parts.append("[이전 대화]\n" + "\n".join(f"{'사용자' if r == 'user' else '어시스턴트'}: {t}" for r, t in conv[:-1]))
        parts.append("[현재 질문]\n" + conv[-1][1])
    return "\n\n".join(parts)


class ModuGatewayServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        config_dir: Optional[Path] = None,
        api_key: Optional[str] = None,
        router_factory: Optional[Any] = None,
    ) -> None:
        super().__init__(server_address, ModuGatewayHandler)
        self.api_key = api_key
        self._router_factory = router_factory
        self._shared_router: Optional[ProviderRouter] = None if router_factory else ProviderRouter(config_dir=config_dir)
        self._lock = threading.Lock()
        self._sessions: Dict[str, Tuple[str, str]] = {}

    def get_router(self) -> ProviderRouter:
        if self._router_factory is not None:
            return self._router_factory()
        assert self._shared_router is not None
        return self._shared_router


class ModuGatewayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        print(f"[{time.strftime('%H:%M:%S')}] {self.address_string()} {format % args}", flush=True)

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, X-Modu-Conversation-Id")
        self.send_header("Access-Control-Expose-Headers", "X-Modu-Provider, X-Modu-Conversation-Id")

    def _send_json(self, status: int, payload: Any, extra: Optional[Dict[str, str]] = None) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _err(self, status: int, msg: str, typ: str = "api_error") -> None:
        self._send_json(status, {"error": {"message": msg, "type": typ}})

    def _auth_ok(self) -> bool:
        srv: ModuGatewayServer = self.server  # type: ignore[assignment]
        if not srv.api_key:
            return True
        if not hmac.compare_digest(self.headers.get("Authorization") or "", f"Bearer {srv.api_key}"):
            self._err(401, "Invalid API key.", "invalid_request_error")
            return False
        return True

    def _read_json(self) -> Optional[Dict[str, Any]]:
        try:
            ln = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._err(400, "Invalid Content-Length.", "invalid_request_error")
            return None
        if ln < 0 or ln > MAX_BODY_BYTES:
            self._err(413, "Body too large.", "invalid_request_error")
            return None
        try:
            obj = json.loads((self.rfile.read(ln) if ln else b"{}").decode("utf-8"))
        except Exception as exc:
            self._err(400, f"Invalid JSON: {exc}", "invalid_request_error")
            return None
        if not isinstance(obj, dict):
            self._err(400, "JSON object required.", "invalid_request_error")
            return None
        return obj

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        self.send_response(200 if path in ("/health", "/v1/models") else 404)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if path in ("/", "/health"):
            self._send_json(200, {"status": "ok", "service": "modu-ai-cli", "version": __version__})
            return
        if not self._auth_ok():
            return
        if path in ("/v1/models", "/models"):
            now = int(time.time())
            self._send_json(200, {"object": "list", "data": [{**m, "created": now} for m in AVAILABLE_MODELS]})
            return
        if path in ("/v1/trends", "/trends"):
            srv: ModuGatewayServer = self.server  # type: ignore[assignment]
            try:
                self._send_json(200, srv.get_router().eeum.get_trends())
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        self._err(404, f"Unknown endpoint: {path}", "invalid_request_error")

    def do_POST(self) -> None:
        if not self._auth_ok():
            return
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        body = self._read_json()
        if body is None:
            return
        srv: ModuGatewayServer = self.server  # type: ignore[assignment]
        router = srv.get_router()

        if path in ("/v1/audio/speech", "/audio/speech"):
            text = str(body.get("input") or "").strip()
            if not text:
                self._err(400, "'input' is required.", "invalid_request_error")
                return
            try:
                mp3 = router.eeum.text_to_speech_bytes(
                    text,
                    voice=str(body.get("voice") or "mina"),
                    speed=float(body.get("speed") or 1.0),
                )
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
                return
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(mp3)))
            self.end_headers()
            self.wfile.write(mp3)
            return

        if path not in ("/v1/chat/completions", "/chat/completions"):
            self._err(404, f"Unknown endpoint: {path}", "invalid_request_error")
            return

        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            self._err(400, "'messages' must be a non-empty list.", "invalid_request_error")
            return

        req_model = str(body.get("model") or "modu-auto")
        provider, mode = MODEL_ROUTING.get(req_model.strip().lower(), ("auto", "auto"))
        effort = str(body.get("reasoning_effort") or "").strip().lower()
        if mode == "auto" and effort in EFFORT_TO_MODE:
            mode = EFFORT_TO_MODE[effort]

        stream = bool(body.get("stream", False))
        include_usage = bool((body.get("stream_options") or {}).get("include_usage", False)) if isinstance(body.get("stream_options"), dict) else False
        explicit_cid = body.get("conversation_id") or self.headers.get("X-Modu-Conversation-Id")
        user_key = str(body.get("user") or "").strip()
        conv_id: Optional[str] = str(explicit_cid) if explicit_cid else None
        if not conv_id and user_key and len(messages) > 1:
            with srv._lock:
                saved = srv._sessions.get(user_key)
                if saved and (provider == "auto" or saved[0] == provider):
                    provider, conv_id = saved

        prompt = build_prompt(messages, has_conv=bool(conv_id))
        if not prompt:
            self._err(400, "Empty prompt.", "invalid_request_error")
            return

        cid = f"chatcmpl-{uuid.uuid4().hex[:24]}"
        created = int(time.time())

        if not stream:
            try:
                res = router.chat(prompt, provider=provider, conversation_id=conv_id, mode=mode)
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
                return
            if user_key and res.conversation_id:
                with srv._lock:
                    srv._sessions[user_key] = (res.provider, res.conversation_id)
            content = res.text or res.error or ""
            pt = max(1, len(prompt) // 3)
            ct = max(1, len(content) // 3)
            extra = {"X-Modu-Provider": res.provider}
            if res.conversation_id:
                extra["X-Modu-Conversation-Id"] = res.conversation_id
            self._send_json(
                200,
                {
                    "id": cid,
                    "object": "chat.completion",
                    "created": created,
                    "model": req_model,
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct},
                },
                extra=extra,
            )
            return

        # Streaming chunked SSE
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def emit(obj: Any) -> None:
            raw = (f"data: {obj}\n\n" if isinstance(obj, str) else f"data: {json.dumps(obj, ensure_ascii=False)}\n\n").encode("utf-8")
            self.wfile.write(f"{len(raw):x}\r\n".encode("ascii") + raw + b"\r\n")
            self.wfile.flush()

        emit({"id": cid, "object": "chat.completion.chunk", "created": created, "model": req_model, "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}]})
        chars = 0

        def on_delta(chunk: str) -> None:
            nonlocal chars
            chars += len(chunk)
            emit({"id": cid, "object": "chat.completion.chunk", "created": created, "model": req_model, "choices": [{"index": 0, "delta": {"content": chunk}, "finish_reason": None}]})

        try:
            res = router.chat(prompt, provider=provider, conversation_id=conv_id, mode=mode, on_delta=on_delta)
            if user_key and res.conversation_id:
                with srv._lock:
                    srv._sessions[user_key] = (res.provider, res.conversation_id)
            if res.error and not res.text:
                on_delta(res.error)
        except Exception as exc:
            on_delta(f"[오류] {exc}")

        emit({"id": cid, "object": "chat.completion.chunk", "created": created, "model": req_model, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
        if include_usage:
            pt = max(1, len(prompt) // 3)
            ct = max(1, chars // 3)
            emit({"id": cid, "object": "chat.completion.chunk", "created": created, "model": req_model, "choices": [], "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct}})
        emit("[DONE]")
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()


def run_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, api_key: Optional[str] = None) -> int:
    key = api_key if api_key is not None else (os.environ.get("MODU_API_KEY") or None)
    srv = ModuGatewayServer((host, port), api_key=key)
    print(f"modu-ai-cli 통합 OpenAI 게이트웨이 실행 중: http://{host}:{port}/v1", flush=True)
    print("  - Models : modu-auto (자동 폴백), adot-all, eeumcube(-speed|-balanced|-quality), toktok", flush=True)
    print(f"  - TTS    : POST http://{host}:{port}/v1/audio/speech (NC 바르코 무료 한국어 TTS)", flush=True)
    print(f"  - Trends : GET  http://{host}:{port}/v1/trends", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n서버를 종료합니다.", flush=True)
    finally:
        srv.server_close()
    return 0
