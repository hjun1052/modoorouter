"""OpenRouter-grade OpenAI-compatible HTTP gateway for Korean '모두의 AI' (에이닷올 · 이음큐브 · 톡톡박사)."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import shutil
import threading
import time
import urllib.parse
import uuid
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .dashboard import render_dashboard_html
from .providers import (
    MODEL_CATALOG,
    ModuAPIError,
    ProviderRouter,
    extract_cookie_from_curl,
    load_user_config,
    resolve_model_spec,
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8790
MAX_BODY_BYTES = 16 * 1024 * 1024
MAX_SESSIONS = 500

# Keep legacy model IDs listed alongside OpenRouter-style canonical IDs for full client compatibility
LEGACY_MODEL_IDS: List[Tuple[str, str]] = [
    ("modu-auto", "modu-ai-cli"),
    ("adot-all", "skt-adot"),
    ("eeumcube", "daum-eeumcube"),
    ("eeumcube-speed", "daum-eeumcube"),
    ("eeumcube-balanced", "daum-eeumcube"),
    ("eeumcube-quality", "daum-eeumcube"),
    ("talktalk", "kakao-ai4all"),
    ("toktok", "kakao-ai4all"),
    ("tts-1", "nc-varco-eeumcube"),
]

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
        parts: List[str] = []
        for x in content:
            if isinstance(x, dict):
                txt = x.get("text") or x.get("input_text") or ""
                if txt:
                    parts.append(str(txt))
            elif x:
                parts.append(str(x))
        return "\n".join(parts)
    return "" if content is None else str(content)


def _apply_stop(text: str, stop: Any) -> Tuple[str, str]:
    """Trim text at the earliest stop sequence and return (trimmed_text, finish_reason)."""
    if not stop or not text:
        return text, "stop"
    stops = [stop] if isinstance(stop, str) else [str(s) for s in stop if isinstance(s, str) and s]
    cut = len(text)
    for s in stops:
        idx = text.find(s)
        if idx != -1 and idx < cut:
            cut = idx
    return text[:cut], "stop"


def build_prompt(
    messages: List[Dict[str, Any]],
    has_conv: bool = False,
    json_mode: bool = False,
) -> str:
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
                return f"{txt}\n\n(반드시 유효한 JSON 객체만 출력하세요.)" if json_mode else txt
        return norm[-1][1]
    sys_p = [t for r, t in norm if r in ("system", "developer")]
    if json_mode:
        sys_p.append("반드시 마크다운 코드펜스나 부가 설명 없이 유효한 JSON 객체만 응답하세요.")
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


def build_models_payload(router: ProviderRouter) -> List[Dict[str, Any]]:
    now = int(time.time())
    stats = router.stats()
    data: List[Dict[str, Any]] = []
    seen: set = set()
    for entry in MODEL_CATALOG:
        mid = entry["id"]
        seen.add(mid)
        prov = entry["provider"]
        st = stats.get(prov) if prov in stats else None
        status = "cooldown" if (st and st.get("cooldown_remaining_sec", 0) > 0) else "ready"
        if prov == "talktalk" and not router.talktalk.has_cookies():
            status = "auth_required"
        data.append(
            {
                "id": mid,
                "object": "model",
                "created": now,
                "owned_by": entry["owned_by"],
                "name": entry["name"],
                "description": entry["description"],
                "context_length": entry["context_length"],
                "capabilities": entry["capabilities"],
                "aliases": entry.get("aliases", []),
                "pricing": {"prompt": "0", "completion": "0"},
                "status": status,
            }
        )
    for lid, owner in LEGACY_MODEL_IDS:
        if lid not in seen:
            data.append(
                {
                    "id": lid,
                    "object": "model",
                    "created": now,
                    "owned_by": owner,
                    "pricing": {"prompt": "0", "completion": "0"},
                }
            )
    return data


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
        self._sessions: "OrderedDict[str, Tuple[str, str]]" = OrderedDict()

    def get_router(self) -> ProviderRouter:
        if self._router_factory is not None:
            return self._router_factory()
        assert self._shared_router is not None
        return self._shared_router

    def remember_session(self, user_key: str, provider: str, conv_id: str) -> None:
        if not user_key or not conv_id:
            return
        with self._lock:
            self._sessions[user_key] = (provider, conv_id)
            self._sessions.move_to_end(user_key)
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)

    def lookup_session(self, user_key: str) -> Optional[Tuple[str, str]]:
        if not user_key:
            return None
        with self._lock:
            val = self._sessions.get(user_key)
            if val:
                self._sessions.move_to_end(user_key)
            return val


class ModuGatewayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        print(f"[{time.strftime('%H:%M:%S')}] {self.address_string()} {format % args}", flush=True)

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, HEAD, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Authorization, Content-Type, X-Modu-Conversation-Id, HTTP-Referer, X-Title",
        )
        self.send_header(
            "Access-Control-Expose-Headers",
            "X-Modu-Provider, X-Modu-Model, X-Modu-Latency-Ms, X-Modu-Fallback-Used, X-Modu-Conversation-Id",
        )

    def _send_json(self, status: int, payload: Any, extra: Optional[Dict[str, str]] = None) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self._cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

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
        self.send_response(200 if path in ("/", "/health", "/v1/health", "/v1/models") else 404)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _is_loopback_client(self) -> bool:
        ip = (self.client_address[0] or "").strip()
        return ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def _send_html(self, status: int, html: str) -> None:
        raw = html.encode("utf-8")
        try:
            self.send_response(status)
            self._cors()
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        srv: ModuGatewayServer = self.server  # type: ignore[assignment]
        if path == "/dashboard" or (path == "/" and "application/json" not in (self.headers.get("Accept") or "").lower()):
            self._send_html(200, render_dashboard_html(api_key_required=bool(srv.api_key)))
            return
        if path in ("/", "/health", "/v1/health"):
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": "modoorouter",
                    "version": __version__,
                    "providers": srv.get_router().stats(),
                },
            )
            return
        if not self._auth_ok():
            return
        router = srv.get_router()
        if path in ("/v1/models", "/models"):
            self._send_json(200, {"object": "list", "data": build_models_payload(router)})
            return
        if path.startswith("/v1/models/") or path.startswith("/models/"):
            raw_id = urllib.parse.unquote(path.split("/models/", 1)[1]).strip()
            for item in build_models_payload(router):
                if item["id"].lower() == raw_id.lower() or raw_id.lower() in [a.lower() for a in item.get("aliases", [])]:
                    self._send_json(200, item)
                    return
            self._err(404, f"Model not found: {raw_id}", "invalid_request_error")
            return
        if path in ("/v1/stats", "/stats"):
            self._send_json(
                200,
                {
                    "service": "modu-ai-cli",
                    "version": __version__,
                    "providers": router.stats(),
                    "fallback_order": router._default_order(),
                },
            )
            return
        if path in ("/v1/trends", "/trends"):
            try:
                self._send_json(200, router.eeum.get_trends())
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        self._err(404, f"Unknown endpoint: {path}", "invalid_request_error")

    def _parse_routing_options(self, body: Dict[str, Any]) -> Tuple[str, str, Optional[List[str]], Optional[List[str]], bool]:
        req_model = str(body.get("model") or "mor/auto")
        req_models = body.get("models") if isinstance(body.get("models"), list) else None
        models_list = [str(m) for m in req_models if isinstance(m, str) and m.strip()] if req_models else None

        provider, mode, order_override, _ = resolve_model_spec(req_model)
        effort = str(body.get("reasoning_effort") or "").strip().lower()
        if mode == "auto" and effort in EFFORT_TO_MODE:
            mode = EFFORT_TO_MODE[effort]

        allow_fallbacks = True
        prov_cfg = body.get("provider")
        if isinstance(prov_cfg, dict):
            if isinstance(prov_cfg.get("order"), list):
                order_override = [str(x) for x in prov_cfg["order"] if isinstance(x, str) and x.strip()]
            if "allow_fallbacks" in prov_cfg:
                allow_fallbacks = bool(prov_cfg["allow_fallbacks"])
        return provider, mode, models_list, order_override, allow_fallbacks

    def _handle_compare_post(self, router: ProviderRouter, body: Dict[str, Any]) -> None:
        prompt = str(body.get("prompt") or "").strip()
        if not prompt and isinstance(body.get("messages"), list):
            prompt = build_prompt(body["messages"])
        if not prompt:
            self._err(400, "'prompt' or 'messages' is required.", "invalid_request_error")
            return
        provs = body.get("providers") if isinstance(body.get("providers"), list) else None
        mode = str(body.get("mode") or "auto")
        results = router.compare(prompt, providers=[str(p) for p in provs] if provs else None, mode=mode)
        self._send_json(
            200,
            {
                "object": "modu.compare",
                "created": int(time.time()),
                "results": [
                    {
                        "provider": r.provider,
                        "latency_ms": r.latency_ms,
                        "text": r.text,
                        "sources": r.sources,
                        "error": r.error,
                    }
                    for r in results
                ],
            },
        )

    def _handle_responses_post(self, srv: ModuGatewayServer, router: ProviderRouter, body: Dict[str, Any]) -> None:
        """OpenAI Responses API (`POST /v1/responses`) compatibility endpoint."""
        raw_input = body.get("input")
        instructions = str(body.get("instructions") or "").strip()
        messages: List[Dict[str, Any]] = []
        if instructions:
            messages.append({"role": "system", "content": instructions})
        if isinstance(raw_input, str):
            messages.append({"role": "user", "content": raw_input})
        elif isinstance(raw_input, list):
            for item in raw_input:
                if isinstance(item, dict):
                    messages.append({"role": str(item.get("role") or "user"), "content": item.get("content") or ""})
                elif isinstance(item, str):
                    messages.append({"role": "user", "content": item})
        prompt = build_prompt(messages)
        if not prompt:
            self._err(400, "'input' is required.", "invalid_request_error")
            return

        req_model = str(body.get("model") or "mor/auto")
        provider, mode, models_list, order_override, allow_fallbacks = self._parse_routing_options(body)
        stream = bool(body.get("stream", False))
        resp_id = f"resp_{uuid.uuid4().hex[:24]}"
        msg_id = f"msg_{uuid.uuid4().hex[:24]}"
        created = int(time.time())

        if stream:
            try:
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
            except (BrokenPipeError, ConnectionResetError):
                return
            disconnected = False

            def emit_ev(ev: str, payload: Dict[str, Any]) -> None:
                nonlocal disconnected
                if disconnected:
                    return
                raw = f"event: {ev}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
                try:
                    self.wfile.write(f"{len(raw):x}\r\n".encode("ascii") + raw + b"\r\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    disconnected = True

            acc: List[str] = []

            def on_delta(chunk: str) -> None:
                acc.append(chunk)
                emit_ev("response.output_text.delta", {"type": "response.output_text.delta", "delta": chunk})

            try:
                router.chat(
                    prompt,
                    provider=provider,
                    mode=mode,
                    model=req_model,
                    models=models_list,
                    fallback_order=order_override,
                    allow_fallbacks=allow_fallbacks,
                    on_delta=on_delta,
                )
            except Exception as exc:
                on_delta(f"[오류] {exc}")

            full_text = "".join(acc)
            emit_ev(
                "response.completed",
                {
                    "type": "response.completed",
                    "response": {
                        "id": resp_id,
                        "object": "response",
                        "created_at": created,
                        "status": "completed",
                        "model": req_model,
                        "output_text": full_text,
                        "output": [
                            {
                                "id": msg_id,
                                "type": "message",
                                "status": "completed",
                                "role": "assistant",
                                "content": [{"type": "output_text", "text": full_text, "annotations": []}],
                            }
                        ],
                    },
                },
            )
            if not disconnected:
                try:
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
            return

        try:
            res = router.chat(
                prompt,
                provider=provider,
                mode=mode,
                model=req_model,
                models=models_list,
                fallback_order=order_override,
                allow_fallbacks=allow_fallbacks,
            )
        except ModuAPIError as exc:
            self._err(exc.status or 502, str(exc))
            return

        content = res.text or res.error or ""
        pt = max(1, len(prompt) // 3)
        ct = max(1, len(content) // 3)
        extra = {
            "X-Modu-Provider": res.provider,
            "X-Modu-Model": res.model or req_model,
            "X-Modu-Latency-Ms": str(res.latency_ms),
            "X-Modu-Fallback-Used": "true" if res.fallback_used else "false",
        }
        self._send_json(
            200,
            {
                "id": resp_id,
                "object": "response",
                "created_at": created,
                "status": "completed",
                "model": req_model,
                "output_text": content,
                "output": [
                    {
                        "id": msg_id,
                        "type": "message",
                        "status": "completed",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": content, "annotations": []}],
                    }
                ],
                "usage": {"input_tokens": pt, "output_tokens": ct, "total_tokens": pt + ct},
            },
            extra=extra,
        )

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
            try:
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Content-Length", str(len(mp3)))
                self.end_headers()
                self.wfile.write(mp3)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return

        if path in ("/v1/auth/import-curl", "/auth/import-curl"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            pname = str(body.get("provider") or "").strip().lower()
            raw_val = str(body.get("raw") or "").strip()
            if pname == "toktok":
                pname = "talktalk"
            if pname not in ("adot", "eeum", "talktalk") or not raw_val:
                self._err(400, "'provider' (adot|eeum|talktalk) and 'raw' are required.", "invalid_request_error")
                return
            cookie_val = extract_cookie_from_curl(raw_val) or raw_val
            router.get(pname).set_cookie_header(cookie_val)
            router.clear_cooldown(pname)
            self._send_json(200, {"ok": True, "provider": pname})
            return

        if path in ("/v1/auth/sync", "/auth/sync"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            base = (
                Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
                if os.name == "nt"
                else Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
            )
            synced: List[str] = []
            for pname, src in (("adot", base / "adot-cli" / "cookies.txt"), ("eeum", base / "eeumcube-cli" / "cookies.txt")):
                if src.is_file():
                    dest = router.get(pname).cookie_path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dest)
                    router.clear_cooldown(pname)
                    synced.append(pname)
            self._send_json(200, {"ok": True, "synced": synced})
            return

        if path in ("/v1/compare", "/compare"):
            self._handle_compare_post(router, body)
            return

        if path in ("/v1/responses", "/responses"):
            self._handle_responses_post(srv, router, body)
            return

        if path not in ("/v1/chat/completions", "/chat/completions"):
            self._err(404, f"Unknown endpoint: {path}", "invalid_request_error")
            return

        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            self._err(400, "'messages' must be a non-empty list.", "invalid_request_error")
            return

        req_model = str(body.get("model") or "mor/auto")
        provider, mode, models_list, order_override, allow_fallbacks = self._parse_routing_options(body)
        resp_fmt = body.get("response_format")
        json_mode = isinstance(resp_fmt, dict) and str(resp_fmt.get("type") or "").lower() in ("json_object", "json_schema")
        stop_seq = body.get("stop")

        stream = bool(body.get("stream", False))
        include_usage = (
            bool((body.get("stream_options") or {}).get("include_usage", False))
            if isinstance(body.get("stream_options"), dict)
            else False
        )
        explicit_cid = body.get("conversation_id") or self.headers.get("X-Modu-Conversation-Id")
        user_key = str(body.get("user") or "").strip()
        conv_id: Optional[str] = str(explicit_cid) if explicit_cid else None
        if not conv_id and user_key and len(messages) > 1 and not models_list:
            saved = srv.lookup_session(user_key)
            if saved and (provider == "auto" or saved[0] == provider):
                provider, conv_id = saved

        prompt = build_prompt(messages, has_conv=bool(conv_id), json_mode=json_mode)
        if not prompt:
            self._err(400, "Empty prompt.", "invalid_request_error")
            return

        cid = f"chatcmpl-{uuid.uuid4().hex[:24]}"
        created = int(time.time())

        if not stream:
            try:
                res = router.chat(
                    prompt,
                    provider=provider,
                    conversation_id=conv_id,
                    mode=mode,
                    model=req_model if not conv_id else None,
                    models=models_list,
                    fallback_order=order_override,
                    allow_fallbacks=allow_fallbacks,
                )
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
                return
            srv.remember_session(user_key, res.provider, res.conversation_id)
            content, finish_reason = _apply_stop(res.text or res.error or "", stop_seq)
            pt = max(1, len(prompt) // 3)
            ct = max(1, len(content) // 3)
            extra = {
                "X-Modu-Provider": res.provider,
                "X-Modu-Model": res.model or req_model,
                "X-Modu-Latency-Ms": str(res.latency_ms),
                "X-Modu-Fallback-Used": "true" if res.fallback_used else "false",
            }
            if res.conversation_id:
                extra["X-Modu-Conversation-Id"] = res.conversation_id
            self._send_json(
                200,
                {
                    "id": cid,
                    "object": "chat.completion",
                    "created": created,
                    "model": req_model,
                    "provider": res.provider,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": content},
                            "finish_reason": finish_reason,
                        }
                    ],
                    "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct},
                },
                extra=extra,
            )
            return

        # Streaming chunked SSE with graceful client-disconnect handling
        try:
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            return

        disconnected = False

        def emit_raw(raw_text: str) -> None:
            nonlocal disconnected
            if disconnected:
                return
            raw = raw_text.encode("utf-8")
            try:
                self.wfile.write(f"{len(raw):x}\r\n".encode("ascii") + raw + b"\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                disconnected = True

        def emit(obj: Any) -> None:
            emit_raw(
                f"data: {obj}\n\n"
                if isinstance(obj, str)
                else f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"
            )

        emit(
            {
                "id": cid,
                "object": "chat.completion.chunk",
                "created": created,
                "model": req_model,
                "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}],
            }
        )
        chars = 0
        resolved_provider = ""

        def on_delta(chunk: str) -> None:
            nonlocal chars
            if disconnected:
                return
            chars += len(chunk)
            emit(
                {
                    "id": cid,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": req_model,
                    "choices": [{"index": 0, "delta": {"content": chunk}, "finish_reason": None}],
                }
            )

        def on_status(status_msg: str) -> None:
            if disconnected or not status_msg:
                return
            clean = status_msg.replace("\r", " ").replace("\n", " ").strip()
            if clean:
                emit_raw(f": status {clean}\n\n")

        try:
            res = router.chat(
                prompt,
                provider=provider,
                conversation_id=conv_id,
                mode=mode,
                model=req_model if not conv_id else None,
                models=models_list,
                fallback_order=order_override,
                allow_fallbacks=allow_fallbacks,
                on_delta=on_delta,
                on_status=on_status,
            )
            resolved_provider = res.provider or ""
            srv.remember_session(user_key, res.provider, res.conversation_id)
            if res.error and not res.text:
                on_delta(res.error)
        except Exception as exc:
            on_delta(f"[오류] {exc}")

        if not disconnected:
            stop_chunk: Dict[str, Any] = {
                "id": cid,
                "object": "chat.completion.chunk",
                "created": created,
                "model": req_model,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            }
            if resolved_provider:
                stop_chunk["provider"] = resolved_provider
            emit(stop_chunk)
            if include_usage:
                pt = max(1, len(prompt) // 3)
                ct = max(1, chars // 3)
                emit(
                    {
                        "id": cid,
                        "object": "chat.completion.chunk",
                        "created": created,
                        "model": req_model,
                        "choices": [],
                        "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct},
                    }
                )
            emit("[DONE]")
            try:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass


def run_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, api_key: Optional[str] = None) -> int:
    cfg = load_user_config()
    key = api_key if api_key is not None else (os.environ.get("MODU_API_KEY") or cfg.get("api_key") or None)
    auto_gen = False
    if host not in ("127.0.0.1", "localhost", "::1") and not key:
        key = f"sk-modu-{secrets.token_urlsafe(24)}"
        auto_gen = True
    srv = ModuGatewayServer((host, port), api_key=key)
    print(f"ModooRouter (모두라우터) v{__version__} 실행 중:", flush=True)
    print(f"  - Dashboard : http://{host}:{port}/", flush=True)
    print(f"  - OpenAI API: http://{host}:{port}/v1", flush=True)
    if auto_gen:
        print(f"  - Security  : 외부 바인딩 감지 → 임시 API 키 자동 생성됨: {key}", flush=True)
    print("  - Models    : mor/auto, mor/auto:fast, mor/auto:deep, mor/auto:race, skt/adot-all, daum/eeumcube(:quality), kakao/talktalk", flush=True)
    print(f"  - TTS       : POST http://{host}:{port}/v1/audio/speech (NC 바르코 무료 한국어 TTS)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n서버를 종료합니다.", flush=True)
    finally:
        srv.server_close()
    return 0
