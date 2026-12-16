"""OpenRouter-grade OpenAI-compatible HTTP gateway for Korean '모두의 AI' (에이닷올 · 이음큐브 · 톡톡박사)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from collections import OrderedDict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

from . import __version__
from .dashboard import render_dashboard_html
from .providers import (
    MODEL_CATALOG,
    ModuAPIError,
    ProviderRouter,
    extract_cookie_from_curl,
    clean_provider_order,
    load_user_config,
    resolve_model_spec,
    save_user_config,
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8790
MAX_BODY_BYTES = 16 * 1024 * 1024
MAX_SESSIONS = 500
_AMBIGUOUS: Tuple[str, str] = ("", "")  # prefix-session marker: never continue this history natively
MAX_ACTIVITY = 100
MAX_VISION_FETCH_BYTES = 20 * 1024 * 1024
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_PROXY_HEADERS = ("Forwarded", "X-Forwarded-For", "X-Real-IP", "CF-Connecting-IP", "Tailscale-User-Login")
# NAT64, 6to4 and deprecated site-local IPv6 ranges can reach private networks even when is_global says otherwise.
_NON_PUBLIC_V6 = tuple(ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "fec0::/10"))
_IMAGE_MIME_RE = re.compile(r"image/[a-z0-9][a-z0-9.+-]*")
_TOOL_CALL_TAG_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)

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


def _normalize_tools(raw_tools: Any) -> List[Dict[str, Any]]:
    """Normalize OpenAI `tools` (or legacy `functions`) into [{name, description, parameters}]."""
    if not isinstance(raw_tools, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in raw_tools:
        if not isinstance(item, dict):
            continue
        fn = item.get("function") if item.get("type") == "function" and isinstance(item.get("function"), dict) else item
        name = str(fn.get("name") or "").strip()
        if not name:
            continue
        out.append(
            {
                "name": name,
                "description": str(fn.get("description") or "").strip(),
                "parameters": fn.get("parameters") if isinstance(fn.get("parameters"), dict) else {"type": "object", "properties": {}},
            }
        )
    return out


def _build_tool_instructions(tools: List[Dict[str, Any]], tool_choice: Any = None) -> str:
    if not tools or tool_choice == "none":
        return ""
    lines = [
        "[사용 가능한 도구 목록]",
        "도구를 호출해야 할 때는 다른 설명 없이 반드시 아래 형식의 XML 태그만 출력하세요. 여러 도구를 호출할 때는 태그를 여러 번 출력하세요.",
        '<tool_call>{"name": "도구이름", "arguments": {"인자": "값"}}</tool_call>',
        "도구가 필요 없는 일반 답변이면 평소처럼 자연어로 답하세요.",
    ]
    if isinstance(tool_choice, dict):
        forced = (tool_choice.get("function") or {}).get("name") or tool_choice.get("name")
        if forced:
            lines.append(f"중요: 이번 응답에서는 반드시 `{forced}` 도구를 <tool_call> 형식으로 호출하세요.")
    elif tool_choice == "required":
        lines.append("중요: 이번 응답에서는 반드시 위 도구 중 하나 이상을 <tool_call> 형식으로 호출하세요.")
    lines.append("")
    for t in tools:
        schema = json.dumps(t["parameters"], ensure_ascii=False, separators=(",", ":"))
        desc = f" - {t['description']}" if t["description"] else ""
        lines.append(f"- {t['name']}{desc}\n  parameters: {schema}")
    return "\n".join(lines)


def _parse_tool_calls(text: str, allowed_names: Sequence[str]) -> Tuple[str, List[Dict[str, Any]]]:
    """Extract OpenAI-format tool_calls from model output; returns (remaining_text, tool_calls)."""
    if not text or not allowed_names:
        return text, []
    allowed = set(allowed_names)
    calls: List[Dict[str, Any]] = []

    def _make_call(obj: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(obj, dict):
            return None
        name = str(obj.get("name") or "").strip()
        if name not in allowed:
            return None
        args = obj.get("arguments", obj.get("parameters", {}))
        args_str = args if isinstance(args, str) else json.dumps(args if args is not None else {}, ensure_ascii=False)
        return {
            "id": f"call_{uuid.uuid4().hex[:24]}",
            "type": "function",
            "function": {"name": name, "arguments": args_str},
        }

    # 1) Primary: <tool_call>{...}</tool_call> tags
    matched_spans: List[Tuple[int, int]] = []
    for m in _TOOL_CALL_TAG_RE.finditer(text):
        try:
            parsed = json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
        tc = _make_call(parsed)
        if tc:
            calls.append(tc)
            matched_spans.append(m.span())

    if calls:
        rem_parts: List[str] = []
        pos = 0
        for s, e in matched_spans:
            rem_parts.append(text[pos:s])
            pos = e
        rem_parts.append(text[pos:])
        return "".join(rem_parts).strip(), calls

    # 2) Fallback: raw JSON object / fenced JSON matching {"name": ..., "arguments": ...} or {"tool_calls": [...]}
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", stripped, flags=re.S).strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            obj = None
        if isinstance(obj, dict):
            raw_list = obj.get("tool_calls") if isinstance(obj.get("tool_calls"), list) else [obj]
            for item in raw_list:
                fn_obj = item.get("function") if isinstance(item, dict) and isinstance(item.get("function"), dict) else item
                tc = _make_call(fn_obj)
                if tc:
                    calls.append(tc)
            if calls:
                return "", calls

    return text, []


def _messages_prefix_key(messages: Sequence[Dict[str, Any]], scope: str = "auto") -> str:
    """Stable SHA-256 prefix hash for automatic native multi-turn conversation reuse."""
    canon: List[Tuple[str, str, List[str]]] = []
    for m in messages:
        if not isinstance(m, dict):
            continue
        role = str(m.get("role") or "user").lower()
        content = m.get("content")
        txt = _extract_text(content).strip()
        # Image parts carry no text, so hash their URLs to keep turns with different images apart
        imgs = [
            hashlib.sha256(str(p["image_url"].get("url") if isinstance(p["image_url"], dict) else p["image_url"]).encode("utf-8")).hexdigest()
            for p in (content if isinstance(content, list) else [])
            if isinstance(p, dict) and p.get("type") == "image_url" and p.get("image_url")
        ]
        if txt or imgs:
            canon.append((role, txt, imgs))
    if not canon:
        return ""
    raw = json.dumps({"scope": scope, "m": canon}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


def _public_ips(host: str, port: int) -> List[str]:
    """Resolve host and return its addresses, or [] unless every resolved address is public."""
    try:
        ips = [ipaddress.ip_address(sockaddr[0]) for *_, sockaddr in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except (OSError, ValueError):
        return []
    if any(not ip.is_global or (ip.version == 6 and any(ip in n for n in _NON_PUBLIC_V6)) for ip in ips):
        return []
    return list(dict.fromkeys(str(ip) for ip in ips))


def _is_safe_public_url(url: str) -> bool:
    """Block SSRF against loopback, private, link-local, and metadata IP ranges."""
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        return bool(_public_ips(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)))
    except Exception:
        return False


def _connect_public(address: Tuple[str, int], *args: Any, **kwargs: Any) -> socket.socket:
    ips = _public_ips(address[0], address[1])
    if not ips:
        raise OSError(f"Refusing to connect to non-public address: {address[0]}")
    err: Optional[OSError] = None
    for ip in ips:
        try:
            return socket.create_connection((ip, address[1]), *args, **kwargs)
        except OSError as exc:
            err = exc
    raise err  # type: ignore[misc]


class _PublicOnlyConnection:
    """Connect to the addresses that passed the public check, so a second DNS answer cannot change the target."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[call-arg]
        # http.client opens its socket through this attribute (HTTPS wraps the result in TLS for the original host name).
        self._create_connection = _connect_public


class _PublicHTTPConnection(_PublicOnlyConnection, http.client.HTTPConnection):
    pass


class _PublicHTTPSConnection(_PublicOnlyConnection, http.client.HTTPSConnection):
    pass


class _PublicHTTPHandler(urllib.request.HTTPHandler):
    def do_open(self, http_class: Any, req: Any, **kwargs: Any) -> Any:
        return super().do_open(_PublicHTTPConnection, req, **kwargs)


class _PublicHTTPSHandler(urllib.request.HTTPSHandler):
    def do_open(self, http_class: Any, req: Any, **kwargs: Any) -> Any:
        return super().do_open(_PublicHTTPSConnection, req, **kwargs)


class _HttpOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if urllib.parse.urlsplit(newurl).scheme not in ("http", "https"):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# Each redirect hop opens a new public-only connection. Proxies are skipped so the check sees the real target.
_VISION_OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}), _PublicHTTPHandler, _PublicHTTPSHandler, _HttpOnlyRedirectHandler
)


def _extract_vision_attachments(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extract OpenAI Vision image_url parts and native file parts (PDF/DOCX/HWP/PNG/JPG) into attachments."""
    out: List[Dict[str, Any]] = []
    allowed_file_exts = {".jpg", ".jpeg", ".png", ".pdf", ".doc", ".docx", ".hwp", ".hwpx"}
    for idx, m in enumerate(messages):
        content = m.get("content")
        if not isinstance(content, list):
            continue
        for p_idx, part in enumerate(content):
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            if ptype == "file":
                fobj = part.get("file") if isinstance(part.get("file"), dict) else part
                fname = Path(str(fobj.get("filename") or f"file_{idx}_{p_idx}.bin")).name
                b64 = str(fobj.get("data_base64") or fobj.get("file_data") or "").strip()
                if b64.startswith("data:") and ";base64," in b64:
                    b64 = b64.split(";base64,", 1)[1]
                ext = Path(fname).suffix.lower()
                if not b64 or ext not in allowed_file_exts:
                    continue
                mime = str(fobj.get("mime_type") or mimetypes.guess_type(fname)[0] or "application/octet-stream")
                try:
                    raw = base64.b64decode(b64)
                    if 0 < len(raw) <= MAX_VISION_FETCH_BYTES:
                        out.append({"filename": fname, "mime_type": mime, "data": raw})
                except Exception:
                    continue
                continue
            if ptype != "image_url":
                continue
            iu = part.get("image_url")
            url = str(iu.get("url") if isinstance(iu, dict) else (iu or "")).strip()
            if not url:
                continue
            if url.startswith("data:") and ";base64," in url:
                header, b64 = url.split(";base64,", 1)
                mime = header[5:].split(";", 1)[0].strip().lower() or "image/png"
                if not _IMAGE_MIME_RE.fullmatch(mime):
                    continue
                ext = mimetypes.guess_extension(mime) or ".png"
                try:
                    out.append({"filename": f"vision_{idx}_{p_idx}{ext}", "mime_type": mime, "data": base64.b64decode(b64)})
                except Exception:
                    continue
            elif url.startswith(("http://", "https://")) and _is_safe_public_url(url):
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "ModooRouter/0.6"})
                    with _VISION_OPENER.open(req, timeout=10) as resp:
                        mime = str(resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                        if not _IMAGE_MIME_RE.fullmatch(mime):
                            continue
                        raw = resp.read(MAX_VISION_FETCH_BYTES + 1)
                    if len(raw) > MAX_VISION_FETCH_BYTES:
                        continue
                    ext = mimetypes.guess_extension(mime) or ".png"
                    out.append({"filename": f"vision_{idx}_{p_idx}{ext}", "mime_type": mime, "data": raw})
                except Exception:
                    continue
    return out


_BROWSER_PROC_MAP = (
    ("cra", "Cra"),
    ("arc", "Arc"),
    ("dia", "Dia"),
    ("brave", "Brave"),
    ("vivaldi", "Vivaldi"),
    ("edge", "Edge"),
    ("msedge", "Edge"),
    ("opera", "Opera"),
    ("whale", "Whale"),
    ("firefox", "Firefox"),
    ("zen", "Zen"),
    ("safari", "Safari"),
    ("chrome", "Chrome"),
    ("chromium", "Chromium"),
)


def _detect_client_browser(client_port: int, user_agent: str = "") -> Dict[str, Any]:
    """Identify the local browser connected to the dashboard via loopback TCP peer port -> PID."""
    pid: Optional[int] = None
    proc_name = ""
    if client_port > 0:
        try:
            if sys.platform in ("darwin", "linux") and shutil.which("lsof"):
                out = subprocess.check_output(
                    ["lsof", "-nP", f"-iTCP:{client_port}", "-sTCP:ESTABLISHED", "-F", "pc"],
                    stderr=subprocess.DEVNULL,
                    timeout=1.5,
                    text=True,
                )
                cur_pid: Optional[int] = None
                cur_cmd = ""
                my_pid = os.getpid()
                for line in out.splitlines():
                    if line.startswith("p"):
                        if cur_pid and cur_pid != my_pid:
                            pid, proc_name = cur_pid, cur_cmd
                            break
                        cur_pid = int(line[1:]) if line[1:].isdigit() else None
                        cur_cmd = ""
                    elif line.startswith("c"):
                        cur_cmd = line[1:]
                if not pid and cur_pid and cur_pid != my_pid:
                    pid, proc_name = cur_pid, cur_cmd
            elif os.name == "nt":
                out = subprocess.check_output(["netstat", "-ano", "-p", "TCP"], stderr=subprocess.DEVNULL, timeout=1.5, text=True)
                my_pid = os.getpid()
                for line in out.splitlines():
                    if f":{client_port} " in line and "ESTABLISHED" in line:
                        parts = line.split()
                        if parts and parts[-1].isdigit() and int(parts[-1]) != my_pid:
                            pid = int(parts[-1])
                            break
        except Exception:
            pass

    browser_label = ""
    low_proc = proc_name.lower()
    for needle, label in _BROWSER_PROC_MAP:
        if needle in low_proc:
            browser_label = label
            break
    if not browser_label and user_agent:
        ua = user_agent.lower()
        for needle, label in (("edg/", "Edge"), ("whale/", "Whale"), ("vivaldi", "Vivaldi"), ("firefox", "Firefox"), ("chrome/", "Chrome"), ("safari/", "Safari")):
            if needle in ua:
                browser_label = label
                break
    return {
        "browser": browser_label or "Unknown",
        "pid": pid,
        "process": proc_name,
        "detected_via": "tcp_pid" if pid and proc_name else ("user_agent" if browser_label else "none"),
    }


_LOGIN_URLS: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "adot": ("https://all.adot.ai/", ("all.adot.ai", ".adot.ai", "adot.ai")),
    "eeum": ("https://eeumcube.daum.net/", ("eeumcube.daum.net", ".daum.net", "daum.net", ".kakao.com")),
    "talktalk": ("https://ai4all.kakao.com/", ("ai4all.kakao.com", ".kakao.com", "kakao.com")),
}


def _parse_multipart_form(body: bytes, content_type: str) -> Tuple[Dict[str, str], Dict[str, Tuple[str, bytes, str]]]:
    """Pure-stdlib multipart/form-data parser for /v1/audio/transcriptions."""
    m = re.search(r'boundary=(?:"([^"]+)"|([^\s;]+))', content_type or "", re.IGNORECASE)
    if not m:
        return {}, {}
    boundary = (m.group(1) or m.group(2)).encode("latin-1")
    delim = b"--" + boundary
    fields: Dict[str, str] = {}
    files: Dict[str, Tuple[str, bytes, str]] = {}
    for part in body.split(delim)[1:]:
        if part.startswith(b"--"):
            break
        part = part.lstrip(b"\r\n")
        sep = part.find(b"\r\n\r\n")
        if sep < 0:
            continue
        hdr_raw = part[:sep].decode("utf-8", errors="replace")
        payload = part[sep + 4 :]
        if payload.endswith(b"\r\n"):
            payload = payload[:-2]
        name_m = re.search(r'name="([^"]+)"', hdr_raw)
        if not name_m:
            continue
        field_name = name_m.group(1)
        fn_m = re.search(r'filename="([^"]*)"', hdr_raw)
        if fn_m:
            ct_m = re.search(r"Content-Type:\s*([^\r\n]+)", hdr_raw, re.IGNORECASE)
            ct = ct_m.group(1).strip() if ct_m else "application/octet-stream"
            files[field_name] = (fn_m.group(1) or "audio.mp3", payload, ct)
        else:
            fields[field_name] = payload.decode("utf-8", errors="replace")
    return fields, files


def build_prompt(
    messages: List[Dict[str, Any]],
    has_conv: bool = False,
    json_mode: bool = False,
    tools: Optional[List[Dict[str, Any]]] = None,
    tool_choice: Any = None,
) -> str:
    norm: List[Tuple[str, str]] = []
    for m in messages:
        if not isinstance(m, dict):
            continue
        role = str(m.get("role") or "user").lower()
        txt = _extract_text(m.get("content")).strip()
        if role == "assistant" and isinstance(m.get("tool_calls"), list) and m["tool_calls"]:
            tc_lines: List[str] = []
            for tc in m["tool_calls"]:
                if isinstance(tc, dict):
                    fn = tc.get("function") or {}
                    tc_lines.append(
                        f'<tool_call>{{"name": {json.dumps(str(fn.get("name") or ""), ensure_ascii=False)}, "arguments": {fn.get("arguments") or "{}"}}}</tool_call>'
                    )
            txt = (txt + "\n" + "\n".join(tc_lines)).strip()
        elif role == "tool":
            tname = str(m.get("name") or m.get("tool_call_id") or "tool")
            txt = f"[도구 결과: {tname}]\n{txt}"
        if txt:
            norm.append((role, txt))
    if not norm:
        return ""
    tool_inst = _build_tool_instructions(tools or [], tool_choice=tool_choice)
    if has_conv and not tool_inst:
        for role, txt in reversed(norm):
            if role == "user":
                return f"{txt}\n\n(반드시 유효한 JSON 객체만 출력하세요.)" if json_mode else txt
        return norm[-1][1]
    sys_p = [t for r, t in norm if r in ("system", "developer")]
    if tool_inst:
        sys_p.append(tool_inst)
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
        def _role_label(r: str) -> str:
            if r == "user":
                return "사용자"
            if r == "tool":
                return "도구"
            return "어시스턴트"
        parts.append("[이전 대화]\n" + "\n".join(f"{_role_label(r)}: {t}" for r, t in conv[:-1]))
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


def _host_name(host_header: str) -> str:
    """Hostname part of a Host header value, lowercased and without port or IPv6 brackets."""
    h = host_header.strip().lower()
    if h.startswith("["):
        return h[1:].split("]", 1)[0]
    return h.split(":", 1)[0]


class ModuGatewayServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        config_dir: Optional[Path] = None,
        api_key: Optional[str] = None,
        router_factory: Optional[Any] = None,
        allowed_hosts: Sequence[str] = (),
        allowed_origins: Sequence[str] = (),
    ) -> None:
        super().__init__(server_address, ModuGatewayHandler)
        self.api_key = api_key
        self.allowed_hosts = frozenset(_host_name(h) for h in allowed_hosts if h.strip())
        self.allowed_origins = frozenset(o.strip().rstrip("/").lower() for o in allowed_origins if o.strip())
        self._router_factory = router_factory
        self._shared_router: Optional[ProviderRouter] = None if router_factory else ProviderRouter(config_dir=config_dir)
        self._lock = threading.Lock()
        self._prefix_sessions: "OrderedDict[str, Tuple[str, str]]" = OrderedDict()
        self._activity: Deque[Dict[str, Any]] = deque(maxlen=MAX_ACTIVITY)

    def get_router(self) -> ProviderRouter:
        if self._router_factory is not None:
            return self._router_factory()
        assert self._shared_router is not None
        return self._shared_router

    def remember_prefix_session(self, prefix_key: str, provider: str, conv_id: str) -> None:
        if not prefix_key or not conv_id:
            return
        with self._lock:
            prev = self._prefix_sessions.get(prefix_key)
            # Two threads (or a used-up one) behind the same history: nobody can tell whose it is
            self._prefix_sessions[prefix_key] = (provider, conv_id) if prev in (None, (provider, conv_id)) else _AMBIGUOUS
            self._prefix_sessions.move_to_end(prefix_key)
            while len(self._prefix_sessions) > MAX_SESSIONS:
                self._prefix_sessions.popitem(last=False)

    def lookup_prefix_session(self, prefix_key: str) -> Optional[Tuple[str, str]]:
        """Return the thread for this history once; regenerations and branches then start fresh."""
        if not prefix_key:
            return None
        with self._lock:
            val = self._prefix_sessions.get(prefix_key)
            if not val or val == _AMBIGUOUS:
                return None
            self._prefix_sessions[prefix_key] = _AMBIGUOUS
            return val

    def record_activity(
        self,
        *,
        endpoint: str,
        model: str,
        provider: str = "",
        status: int = 200,
        latency_ms: int = 0,
        fallback_used: bool = False,
        stream: bool = False,
        tool_calls: int = 0,
        session_reused: bool = False,
        prompt_preview: str = "",
        error: str = "",
    ) -> None:
        clean_preview = " ".join((prompt_preview or "").split())[:90]
        entry = {
            "id": uuid.uuid4().hex[:12],
            "ts": int(time.time()),
            "endpoint": endpoint,
            "model": model,
            "provider": provider,
            "status": status,
            "latency_ms": max(0, int(latency_ms)),
            "fallback_used": bool(fallback_used),
            "stream": bool(stream),
            "tool_calls": int(tool_calls),
            "session_reused": bool(session_reused),
            "prompt_preview": clean_preview,
            "error": (error or "")[:160],
        }
        with self._lock:
            self._activity.appendleft(entry)

    def get_activity(self, limit: int = 50) -> List[Dict[str, Any]]:
        n = max(1, min(int(limit), MAX_ACTIVITY))
        with self._lock:
            return list(self._activity)[:n]


class ModuGatewayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        print(f"[{time.strftime('%H:%M:%S')}] {self.address_string()} {format % args}", flush=True)

    def _host_ok(self) -> bool:
        """Without an API key, only local host names (or configured ones) may reach the server."""
        srv: ModuGatewayServer = self.server  # type: ignore[assignment]
        host = self.headers.get("Host")
        if srv.api_key or not host:
            return True
        name = _host_name(host)
        # host.docker.internal is how local containers (e.g. Open WebUI on Docker Desktop) reach this machine.
        return name in LOCAL_HOSTS or name == "host.docker.internal" or name in srv.allowed_hosts

    def _origin_ok(self) -> bool:
        """Browser requests must come from this server's own origin or a configured origin."""
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        srv: ModuGatewayServer = self.server  # type: ignore[assignment]
        o = origin.strip().lower()
        host = (self.headers.get("Host") or "").strip().lower()
        return o in srv.allowed_origins or (bool(host) and o in (f"http://{host}", f"https://{host}"))

    def _request_allowed(self) -> bool:
        if not self._host_ok():
            self._err(403, "Host not allowed. Use an API key or add the host to MODU_ALLOWED_HOSTS.", "invalid_request_error")
            return False
        if not self._origin_ok():
            self._err(403, "Origin not allowed. Add it to MODU_ALLOWED_ORIGINS to call this API from that page.", "invalid_request_error")
            return False
        return True

    def _cors(self) -> None:
        origin = self.headers.get("Origin")
        if origin and self._origin_ok():
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, HEAD, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Authorization, x-api-key, anthropic-version, Content-Type, X-Modu-Conversation-Id, HTTP-Referer, X-Title",
        )
        self.send_header(
            "Access-Control-Expose-Headers",
            "X-Modu-Provider, X-Modu-Model, X-Modu-Latency-Ms, X-Modu-Fallback-Used, X-Modu-Conversation-Id, X-Modu-Session-Reused",
        )

    def _send_json(self, status: int, payload: Any, extra: Optional[Dict[str, str]] = None) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self._cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            if status >= 400:
                # The request body may be unread; closing stops it from being parsed as the next request.
                self.send_header("Connection", "close")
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
        auth_hdr = self.headers.get("Authorization") or ""
        x_key = self.headers.get("x-api-key") or ""
        if not (
            hmac.compare_digest(auth_hdr, f"Bearer {srv.api_key}")
            or hmac.compare_digest(x_key, srv.api_key)
        ):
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
        # Browsers can send text/plain or form bodies cross-site without a preflight; JSON cannot.
        if ln and (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower() != "application/json":
            self._err(415, "Content-Type must be application/json.", "invalid_request_error")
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
        if not self._request_allowed():
            return
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:
        if not self._request_allowed():
            return
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        self.send_response(200 if path in ("/", "/health", "/v1/health", "/v1/models") else 404)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _is_loopback_client(self) -> bool:
        ip = (self.client_address[0] or "").strip()
        if ip not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            return False
        # A local reverse proxy or tunnel relays requests from other machines.
        if any(self.headers.get(h) for h in _PROXY_HEADERS):
            return False
        host = self.headers.get("Host")
        return not host or _host_name(host) in LOCAL_HOSTS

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
        if not self._request_allowed():
            return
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
        if path.startswith("/v1/images/files/") or path.startswith("/images/files/"):
            fid = urllib.parse.unquote(path.split("/images/files/", 1)[1]).strip()
            if not fid:
                self._err(400, "drive_file_id is required.", "invalid_request_error")
                return
            try:
                raw_bytes, mime = router.adot.download_drive_file(fid)
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
                return
            try:
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(raw_bytes)))
                self.send_header("Cache-Control", "private, max-age=600")
                self.end_headers()
                self.wfile.write(raw_bytes)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if path in ("/v1/stats", "/stats"):
            cfg_order = clean_provider_order(router.user_config.get("fallback_order"))
            cite_style = str(router.user_config.get("citation_style") or "links")
            self._send_json(
                200,
                {
                    "service": "modoorouter",
                    "version": __version__,
                    "providers": router.stats(),
                    "fallback_order": router._default_order(),
                    "configured_order": cfg_order,
                    "citation_style": cite_style,
                },
            )
            return
        if path in ("/v1/activity", "/activity"):
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            try:
                limit = int((qs.get("limit") or ["50"])[0])
            except ValueError:
                limit = 50
            self._send_json(200, {"items": srv.get_activity(limit=limit)})
            return
        if path in ("/v1/trends", "/trends"):
            try:
                self._send_json(200, router.eeum.get_trends())
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        if path in ("/v1/schedules", "/schedules"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            try:
                self._send_json(200, {"provider": "talktalk", "data": router.talktalk.list_schedules()})
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        if path in ("/v1/memories", "/memories"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            try:
                self._send_json(200, {"provider": "talktalk", "data": router.talktalk.list_memories()})
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        if path in ("/v1/adot/settings", "/adot/settings"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            try:
                self._send_json(200, {"provider": "adot", "data": router.adot.get_settings()})
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        if path in ("/v1/adot/personas", "/adot/personas"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            try:
                self._send_json(200, {"provider": "adot", "data": router.adot.list_personas()})
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        if path in ("/v1/auth/browser-detect", "/auth/browser-detect"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            from .cdp_auth import detect_chromium_browsers

            cport = int(self.client_address[1]) if len(self.client_address) > 1 else 0
            detected = _detect_client_browser(cport, self.headers.get("User-Agent") or "")
            installed = [{"name": name, "path": str(p)} for name, p in detect_chromium_browsers()]
            bname = str(detected.get("browser") or "")
            cdp_supported = bool(installed) and bname.lower() not in ("safari", "firefox", "zen")
            self._send_json(
                200,
                {
                    "ok": True,
                    **detected,
                    "browser_name": bname or "알 수 없는 브라우저",
                    "cdp_supported": cdp_supported,
                    "chromium_browsers": installed,
                },
            )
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

    def _handle_anthropic_messages_post(self, srv: ModuGatewayServer, router: ProviderRouter, body: Dict[str, Any]) -> None:
        """Anthropic Messages API (/v1/messages) compatibility layer for Claude Code & Anthropic SDKs."""
        raw_msgs = body.get("messages")
        if not isinstance(raw_msgs, list) or not raw_msgs:
            self._err(400, "'messages' must be a non-empty list.", "invalid_request_error")
            return
        req_model = str(body.get("model") or "mor/auto")
        # Map claude-* model aliases automatically to mor/auto so Claude Code works out of the box
        eff_model = "mor/auto" if req_model.lower().startswith("claude-") else req_model
        oai_msgs: List[Dict[str, Any]] = []
        sys_val = body.get("system")
        if isinstance(sys_val, str) and sys_val.strip():
            oai_msgs.append({"role": "system", "content": sys_val.strip()})
        elif isinstance(sys_val, list):
            stxt = "\n".join(str(b.get("text") or "") for b in sys_val if isinstance(b, dict) and b.get("text"))
            if stxt.strip():
                oai_msgs.append({"role": "system", "content": stxt.strip()})
        for m in raw_msgs:
            if not isinstance(m, dict):
                continue
            role = str(m.get("role") or "user")
            content = m.get("content")
            if isinstance(content, str):
                oai_msgs.append({"role": role, "content": content})
            elif isinstance(content, list):
                parts: List[Any] = []
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    btype = b.get("type")
                    if btype == "text" and b.get("text"):
                        parts.append({"type": "text", "text": str(b["text"])})
                    elif btype == "image" and isinstance(b.get("source"), dict):
                        src = b["source"]
                        if src.get("type") == "base64" and src.get("data"):
                            mt = str(src.get("media_type") or "image/png")
                            parts.append({"type": "image_url", "image_url": {"url": f"data:{mt};base64,{src['data']}"}})
                    elif btype == "tool_result":
                        parts.append({"type": "text", "text": f"[tool_result:{b.get('tool_use_id', '')}] {b.get('content', '')}"})
                    elif btype == "tool_use":
                        parts.append({"type": "text", "text": f"[tool_use:{b.get('name', '')}] {json.dumps(b.get('input', {}), ensure_ascii=False)}"})
                oai_msgs.append({"role": role, "content": parts or ""})

        # Normalize Anthropic tools ({name, description, input_schema})
        raw_tools = body.get("tools")
        oai_tools: List[Dict[str, Any]] = []
        if isinstance(raw_tools, list):
            for t in raw_tools:
                if isinstance(t, dict) and t.get("name"):
                    oai_tools.append({
                        "type": "function",
                        "function": {
                            "name": str(t["name"]),
                            "description": str(t.get("description") or ""),
                            "parameters": t.get("input_schema") if isinstance(t.get("input_schema"), dict) else {},
                        },
                    })
        tools = _normalize_tools(oai_tools)
        tool_names = [t["name"] for t in tools]
        attachments = _extract_vision_attachments(oai_msgs)
        prompt = build_prompt(oai_msgs, has_conv=False, tools=tools)
        if not prompt and attachments:
            prompt = "이 이미지를 설명해줘."
        if not prompt:
            self._err(400, "Empty prompt.", "invalid_request_error")
            return

        msg_id = f"msg_{uuid.uuid4().hex[:24]}"
        stream = bool(body.get("stream", False))
        t0 = time.monotonic()

        if not stream:
            try:
                res = router.chat(prompt, model=eff_model, attachments=attachments or None)
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
                return
            text = res.text or ""
            blocks: List[Dict[str, Any]] = []
            stop_reason = "end_turn"
            if tool_names:
                text, parsed_calls = _parse_tool_calls(text, tool_names)
                if text:
                    blocks.append({"type": "text", "text": text})
                if parsed_calls:
                    stop_reason = "tool_use"
                    for c in parsed_calls:
                        fn = c.get("function") or {}
                        try:
                            inp = json.loads(fn.get("arguments") or "{}")
                        except Exception:
                            inp = {}
                        blocks.append({"type": "tool_use", "id": f"toolu_{uuid.uuid4().hex[:16]}", "name": fn.get("name", ""), "input": inp})
            if not blocks:
                blocks.append({"type": "text", "text": text})
            srv.record_activity(
                endpoint="/v1/messages",
                model=req_model,
                provider=res.provider,
                status=200,
                latency_ms=res.latency_ms or int((time.monotonic() - t0) * 1000),
                fallback_used=res.fallback_used,
                prompt_preview=prompt[:120],
            )
            self._send_json(
                200,
                {
                    "id": msg_id,
                    "type": "message",
                    "role": "assistant",
                    "model": req_model,
                    "content": blocks,
                    "stop_reason": stop_reason,
                    "stop_sequence": None,
                    "usage": {"input_tokens": max(1, len(prompt) // 3), "output_tokens": max(1, len(text) // 3)},
                },
            )
            return

        # Streaming Anthropic SSE
        headers_sent = False
        disconnected = False

        def ensure_headers() -> bool:
            nonlocal headers_sent, disconnected
            if headers_sent:
                return not disconnected
            try:
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                headers_sent = True
                emit_ev("message_start", {"type": "message_start", "message": {"id": msg_id, "type": "message", "role": "assistant", "model": req_model, "content": [], "stop_reason": None, "usage": {"input_tokens": max(1, len(prompt) // 3), "output_tokens": 0}}})
                emit_ev("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})
                return True
            except (BrokenPipeError, ConnectionResetError):
                disconnected = True
                return False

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
            if not tool_names and ensure_headers():
                emit_ev("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": chunk}})

        try:
            res = router.chat(prompt, model=eff_model, on_delta=on_delta, attachments=attachments or None)
        except ModuAPIError as exc:
            if not headers_sent:
                self._err(exc.status or 502, str(exc))
                return
            emit_ev("error", {"type": "error", "error": {"type": "api_error", "message": str(exc)}})
            try:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except Exception:
                pass
            return

        full = "".join(acc) or res.text or ""
        stop_reason = "end_turn"
        if ensure_headers():
            if tool_names:
                rem_text, parsed_calls = _parse_tool_calls(full, tool_names)
                if rem_text:
                    emit_ev("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": rem_text}})
                emit_ev("content_block_stop", {"type": "content_block_stop", "index": 0})
                if parsed_calls:
                    stop_reason = "tool_use"
                    for i, c in enumerate(parsed_calls, start=1):
                        fn = c.get("function") or {}
                        tid = f"toolu_{uuid.uuid4().hex[:16]}"
                        emit_ev("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "tool_use", "id": tid, "name": fn.get("name", ""), "input": {}}})
                        emit_ev("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": fn.get("arguments") or "{}"}})
                        emit_ev("content_block_stop", {"type": "content_block_stop", "index": i})
            else:
                if not acc and full:
                    emit_ev("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": full}})
                emit_ev("content_block_stop", {"type": "content_block_stop", "index": 0})
            emit_ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None}, "usage": {"output_tokens": max(1, len(full) // 3)}})
            emit_ev("message_stop", {"type": "message_stop"})
            try:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except Exception:
                pass
        srv.record_activity(
            endpoint="/v1/messages",
            model=req_model,
            provider=res.provider,
            status=200,
            latency_ms=res.latency_ms or int((time.monotonic() - t0) * 1000),
            fallback_used=res.fallback_used,
            stream=True,
            prompt_preview=prompt[:120],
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

    def do_PUT(self) -> None:
        if not self._request_allowed() or not self._auth_ok():
            return
        if not self._is_loopback_client():
            self._err(403, "Localhost only.", "invalid_request_error")
            return
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        body = self._read_json()
        if body is None:
            return
        srv: ModuGatewayServer = self.server  # type: ignore[assignment]
        router = srv.get_router()
        if path.startswith("/v1/memories/") or path.startswith("/memories/"):
            mtype = urllib.parse.unquote(path.split("/memories/", 1)[1]).strip()
            try:
                res = router.talktalk.save_memory(mtype, body.get("value"))
                self._send_json(200, {"ok": True, "provider": "talktalk", "type": mtype, "data": res})
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        if path in ("/v1/adot/episodic-memory", "/adot/episodic-memory"):
            try:
                res = router.adot.set_episodic_memory(bool(body.get("enabled", True)))
                self._send_json(200, {"ok": True, "provider": "adot", "data": res})
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        self._err(404, f"Unknown endpoint: {path}", "invalid_request_error")

    def do_DELETE(self) -> None:
        if not self._request_allowed() or not self._auth_ok():
            return
        if not self._is_loopback_client():
            self._err(403, "Localhost only.", "invalid_request_error")
            return
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        srv: ModuGatewayServer = self.server  # type: ignore[assignment]
        router = srv.get_router()
        if path.startswith("/v1/schedules/") or path.startswith("/schedules/"):
            sid = urllib.parse.unquote(path.split("/schedules/", 1)[1]).strip()
            try:
                res = router.talktalk.delete_schedule(sid)
                self._send_json(200, {"ok": True, "provider": "talktalk", "id": sid, "data": res})
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        if path.startswith("/v1/memories/") or path.startswith("/memories/"):
            mtype = urllib.parse.unquote(path.split("/memories/", 1)[1]).strip()
            try:
                res = router.talktalk.delete_memory(mtype)
                self._send_json(200, {"ok": True, "provider": "talktalk", "type": mtype, "data": res})
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return
        self._err(404, f"Unknown endpoint: {path}", "invalid_request_error")

    def do_POST(self) -> None:
        if not self._request_allowed() or not self._auth_ok():
            return
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        srv: ModuGatewayServer = self.server  # type: ignore[assignment]
        router = srv.get_router()

        # OpenAI Whisper-compatible STT endpoint (accepts multipart/form-data OR JSON audio_base64)
        if path in ("/v1/audio/transcriptions", "/audio/transcriptions"):
            t0 = time.monotonic()
            ctype = self.headers.get("Content-Type") or ""
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                self._err(400, "Invalid Content-Length header.", "invalid_request_error")
                return
            if length <= 0 or length > 60 * 1024 * 1024:
                self._err(400, "Audio payload missing or too large (max 60MB).", "invalid_request_error")
                return
            raw_body = self.rfile.read(length)
            audio_bytes = b""
            filename = "audio.mp3"
            resp_fmt = "json"
            duration_ms = 0
            if "multipart/form-data" in ctype.lower():
                fields, files = _parse_multipart_form(raw_body, ctype)
                resp_fmt = str(fields.get("response_format") or "json").lower()
                duration_ms = int(fields.get("duration_ms") or "0") if str(fields.get("duration_ms") or "").isdigit() else 0
                finfo = files.get("file") or (next(iter(files.values())) if files else None)
                if finfo:
                    filename, audio_bytes, _ = finfo
            else:
                try:
                    jbody = json.loads(raw_body.decode("utf-8"))
                    if not isinstance(jbody, dict):
                        raise ValueError("JSON object required")
                    b64 = str(jbody.get("audio_base64") or "")
                    filename = str(jbody.get("filename") or "audio.mp3")
                    resp_fmt = str(jbody.get("response_format") or "json").lower()
                    duration_ms = int(jbody.get("duration_ms") or 0)
                    if b64:
                        audio_bytes = base64.b64decode(b64)
                except Exception:
                    self._err(400, "Invalid multipart or JSON/base64 audio payload.", "invalid_request_error")
                    return
            if not audio_bytes:
                self._err(400, "'file' (multipart) or 'audio_base64' is required.", "invalid_request_error")
                return
            try:
                result = router.transcribe_audio(audio_bytes, filename=filename, duration_ms=duration_ms)
            except ModuAPIError as exc:
                srv.record_activity(
                    endpoint="/v1/audio/transcriptions",
                    model="skt/adot-stt",
                    provider="adot",
                    status=exc.status or 502,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    prompt_preview=filename,
                    error=str(exc),
                )
                self._err(exc.status or 502, str(exc))
                return
            srv.record_activity(
                endpoint="/v1/audio/transcriptions",
                model="skt/adot-stt",
                provider="adot",
                status=200,
                latency_ms=int((time.monotonic() - t0) * 1000),
                prompt_preview=filename,
            )
            if resp_fmt == "text":
                raw_txt = (result.get("text") or "").encode("utf-8")
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(raw_txt)))
                self.end_headers()
                self.wfile.write(raw_txt)
            else:
                self._send_json(200, result)
            return

        body = self._read_json()
        if body is None:
            return

        if path in ("/v1/audio/speech", "/audio/speech"):
            t0 = time.monotonic()
            text = str(body.get("input") or "").strip()
            if not text:
                self._err(400, "'input' is required.", "invalid_request_error")
                return
            req_model = str(body.get("model") or "tts-1")
            req_voice = str(body.get("voice") or "mina")
            use_kakao_tts = (
                req_voice.lower() in ("nana_ai", "nana", "kakao", "talktalk")
                or "newtone" in req_model.lower()
                or "kakao" in req_model.lower()
            )
            tts_prov = "talktalk" if use_kakao_tts else "eeum"
            try:
                req_speed = float(body.get("speed") or 1.0)
            except (TypeError, ValueError):
                self._err(400, "'speed' must be a number.", "invalid_request_error")
                return
            try:
                if use_kakao_tts:
                    mp3 = router.talktalk.text_to_speech_bytes(
                        text,
                        voice=req_voice,
                        speed=req_speed,
                    )
                else:
                    mp3 = router.eeum.text_to_speech_bytes(
                        text,
                        voice=req_voice,
                        speed=req_speed,
                    )
            except ModuAPIError as exc:
                srv.record_activity(
                    endpoint="/v1/audio/speech",
                    model=req_model,
                    provider=tts_prov,
                    status=exc.status or 502,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    prompt_preview=text,
                    error=str(exc),
                )
                self._err(exc.status or 502, str(exc))
                return
            srv.record_activity(
                endpoint="/v1/audio/speech",
                model=req_model,
                provider=tts_prov,
                status=200,
                latency_ms=int((time.monotonic() - t0) * 1000),
                prompt_preview=text,
            )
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

        if path in ("/v1/schedules", "/schedules"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            try:
                self._send_json(201, {"ok": True, "provider": "talktalk", "data": router.talktalk.create_schedule(body)})
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return

        m_sched = re.match(r"^/(?:v1/)?schedules/([^/]+)/(pause|resume|run)$", path)
        if m_sched:
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            sid = urllib.parse.unquote(m_sched.group(1))
            act = m_sched.group(2)
            try:
                fn = getattr(router.talktalk, f"{act}_schedule")
                self._send_json(200, {"ok": True, "provider": "talktalk", "id": sid, "action": act, "data": fn(sid)})
            except ModuAPIError as exc:
                self._err(exc.status or 502, str(exc))
            return

        if path in ("/v1/images/generations", "/images/generations"):
            t0 = time.monotonic()
            prompt = str(body.get("prompt") or "").strip()
            if not prompt:
                self._err(400, "'prompt' is required.", "invalid_request_error")
                return
            req_model = str(body.get("model") or "skt/adot-image")
            size = str(body.get("size") or "1024x1024")
            resp_fmt = str(body.get("response_format") or "b64_json").lower()
            try:
                result = router.generate_image(prompt, size=size)
            except ModuAPIError as exc:
                srv.record_activity(
                    endpoint="/v1/images/generations",
                    model=req_model,
                    provider="adot",
                    status=exc.status or 502,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    prompt_preview=prompt,
                    error=str(exc),
                )
                self._err(exc.status or 502, str(exc))
                return
            srv.record_activity(
                endpoint="/v1/images/generations",
                model=req_model,
                provider="adot",
                status=200,
                latency_ms=int((time.monotonic() - t0) * 1000),
                prompt_preview=prompt,
            )
            host_hdr = self.headers.get("Host") or f"{DEFAULT_HOST}:{DEFAULT_PORT}"
            scheme = "http"
            data_items: List[Dict[str, Any]] = []
            for img in result.get("images") or []:
                fid = urllib.parse.quote(str(img.get("drive_file_id") or ""), safe="")
                item: Dict[str, Any] = {
                    "revised_prompt": img.get("revised_prompt") or prompt,
                    "mime_type": img.get("mime_type") or "image/png",
                    "drive_file_id": img.get("drive_file_id") or "",
                }
                if resp_fmt == "url":
                    item["url"] = f"{scheme}://{host_hdr}/v1/images/files/{fid}"
                else:
                    item["b64_json"] = img.get("b64_json") or ""
                    item["url"] = f"{scheme}://{host_hdr}/v1/images/files/{fid}"
                data_items.append(item)
            self._send_json(
                200,
                {
                    "created": int(time.time()),
                    "provider": "adot",
                    "model": req_model,
                    "text": result.get("text") or "",
                    "data": data_items,
                },
            )
            return

        if path in ("/v1/config/fallback-order", "/config/fallback-order"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            raw_order = body.get("order")
            if not isinstance(raw_order, list) or not raw_order:
                self._err(400, "'order' must be a non-empty list of providers.", "invalid_request_error")
                return
            cleaned: List[str] = []
            for item in raw_order:
                k = str(item or "").strip().lower()
                if k == "toktok":
                    k = "talktalk"
                if k in ("adot", "eeum", "talktalk") and k not in cleaned:
                    cleaned.append(k)
            for p in ("adot", "eeum", "talktalk"):
                if p not in cleaned:
                    cleaned.append(p)
            router.user_config["fallback_order"] = cleaned
            save_user_config({"fallback_order": cleaned}, config_dir=router.config_dir)
            self._send_json(
                200,
                {
                    "ok": True,
                    "configured_order": cleaned,
                    "fallback_order": router._default_order(),
                },
            )
            return

        if path in ("/v1/config/citations", "/config/citations"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            style = str(body.get("style") or "").strip().lower()
            if style not in ("links", "strip", "raw"):
                self._err(400, "'style' must be one of: links, strip, raw.", "invalid_request_error")
                return
            router.user_config["citation_style"] = style
            save_user_config({"citation_style": style}, config_dir=router.config_dir)
            self._send_json(200, {"ok": True, "citation_style": style})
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
                    dest = getattr(router.get(pname), "cookie_path", None)
                    if not dest:
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dest)
                    router.clear_cooldown(pname)
                    synced.append(pname)
            self._send_json(200, {"ok": True, "synced": synced})
            return

        if path in ("/v1/auth/browser-login", "/auth/browser-login"):
            if not self._is_loopback_client():
                self._err(403, "Localhost only.", "invalid_request_error")
                return
            import webbrowser
            from .cdp_auth import (
                detect_chromium_browsers,
                fetch_cdp_cookies,
                is_cdp_alive,
                launch_chromium_cdp,
                open_cdp_tab,
            )
            from .providers import read_firefox_cookies

            pname = str(body.get("provider") or "adot").strip().lower()
            if pname == "toktok":
                pname = "talktalk"
            if pname not in _LOGIN_URLS:
                self._err(400, f"Unsupported provider: {pname}", "invalid_request_error")
                return
            action = str(body.get("action") or "open").strip().lower()
            login_url, domains = _LOGIN_URLS[pname]
            active_port = int(body.get("cdp_port") or getattr(srv, "_cdp_port", 0) or 0)

            def _build_alternatives(exclude: str = "") -> List[Dict[str, str]]:
                alts: List[Dict[str, str]] = []
                ex = exclude.lower()
                for bn, _ in detect_chromium_browsers():
                    if ex and ex == bn.lower():
                        continue
                    alts.append({"name": bn, "mode": "cdp"})
                if sys.platform == "darwin":
                    if Path("/Applications/Firefox.app").exists() and ex != "firefox":
                        alts.append({"name": "Firefox", "mode": "firefox"})
                    if Path("/Applications/Zen.app").exists() or Path("/Applications/Zen Browser.app").exists():
                        if ex != "zen":
                            alts.append({"name": "Zen", "mode": "firefox"})
                return alts

            if action == "open":
                pref = str(body.get("browser") or "").strip()
                pref_low = pref.lower()

                # Firefox / Zen: open in user's browser directly and extract via SQLite on import
                if pref_low in ("firefox", "zen"):
                    try:
                        webbrowser.open(login_url)
                    except Exception:
                        pass
                    srv._login_mode = "firefox"
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "action": "open",
                            "mode": "firefox",
                            "provider": pname,
                            "browser": pref or "Firefox",
                            "login_url": login_url,
                            "message": f"{pref or 'Firefox'}에서 로그인 페이지를 열었습니다. 로그인 완료 후 '로그인 완료 · 쿠키 가져오기'를 눌러주세요.",
                        },
                    )
                    return

                browsers = detect_chromium_browsers()
                if pref_low == "safari" or not browsers:
                    self._send_json(
                        200,
                        {
                            "ok": False,
                            "reason": "cdp_unavailable",
                            "browser": pref or "Safari",
                            "login_url": login_url,
                            "alternatives": _build_alternatives(pref),
                            "message": f"{pref or '현재 브라우저'}는 원클릭 쿠키 가져오기를 지원하지 않습니다. 아래 브라우저 중 하나를 선택하거나 cURL로 연결해 주세요.",
                        },
                    )
                    return

                chosen_name, chosen_path = browsers[0]
                if pref_low:
                    for bn, bp in browsers:
                        if pref_low in bn.lower():
                            chosen_name, chosen_path = bn, bp
                            break
                try:
                    reused = False
                    if active_port and is_cdp_alive(active_port, timeout=0.8):
                        reused = open_cdp_tab(active_port, login_url)
                    if not reused:
                        cfg_base = (
                            Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
                            if os.name == "nt"
                            else Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
                        )
                        profile_dir = cfg_base / "modu-ai-cli" / "cdp-profile"
                        _, active_port = launch_chromium_cdp(chosen_path, profile_dir, login_url, wait_sec=4.0)
                        if not is_cdp_alive(active_port, timeout=1.0):
                            self._send_json(
                                200,
                                {
                                    "ok": False,
                                    "reason": "cdp_unavailable",
                                    "browser": chosen_name,
                                    "login_url": login_url,
                                    "alternatives": _build_alternatives(chosen_name),
                                    "message": f"{chosen_name}에서 원격 로그인(CDP) 포트가 열리지 않았습니다. (이미 실행 중인 싱글 인스턴스 브라우저일 수 있습니다) 아래 다른 브라우저를 선택해 열어보세요.",
                                },
                            )
                            return
                        srv._cdp_port = active_port
                    srv._login_mode = "cdp"
                except Exception as exc:
                    self._send_json(
                        200,
                        {
                            "ok": False,
                            "reason": "cdp_unavailable",
                            "browser": chosen_name,
                            "login_url": login_url,
                            "alternatives": _build_alternatives(chosen_name),
                            "message": f"{chosen_name} 실행 실패: {exc}. 다른 브라우저를 선택하거나 cURL로 연결해 주세요.",
                        },
                    )
                    return
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "action": "open",
                        "mode": "cdp",
                        "provider": pname,
                        "browser": chosen_name,
                        "cdp_port": active_port,
                        "login_url": login_url,
                        "message": f"{chosen_name}에서 로그인 창을 열었습니다. 로그인 완료 후 '로그인 완료 · 쿠키 가져오기'를 눌러주세요.",
                    },
                )
                return

            if action == "import":
                login_mode = getattr(srv, "_login_mode", "cdp")
                try:
                    if login_mode == "firefox":
                        cookie_hdr = read_firefox_cookies(domains)
                    else:
                        cdp_port = active_port or 9229
                        cookie_hdr = fetch_cdp_cookies(cdp_port, domains)
                except Exception as exc:
                    self._err(502, f"브라우저 쿠키 가져오기 실패: {exc}")
                    return
                if not cookie_hdr:
                    self._err(400, "로그인 쿠키가 아직 감지되지 않았습니다. 열린 브라우저 창에서 로그인을 완료한 뒤 다시 눌러주세요.", "invalid_request_error")
                    return
                try:
                    prov = router.get(pname)
                    prov.set_cookie_header(cookie_hdr)
                    if hasattr(router, "clear_cooldown"):
                        router.clear_cooldown(pname)
                    count = len([p for p in cookie_hdr.split(";") if "=" in p])
                except Exception as exc:
                    self._err(502, f"쿠키 저장 실패: {exc}")
                    return
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "action": "import",
                        "provider": pname,
                        "cookies_imported": count,
                        "message": f"쿠키 {count}개를 가져와 연결했습니다!",
                    },
                )
                return

            self._err(400, "action must be 'open' or 'import'.", "invalid_request_error")
            return

        if path in ("/v1/compare", "/compare"):
            self._handle_compare_post(router, body)
            return

        if path in ("/v1/responses", "/responses"):
            self._handle_responses_post(srv, router, body)
            return

        if path in ("/v1/messages", "/messages"):
            self._handle_anthropic_messages_post(srv, router, body)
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
        tools = _normalize_tools(body.get("tools") or body.get("functions"))
        tool_choice = body.get("tool_choice")
        if tool_choice == "none":
            tools = []
        tool_names = [t["name"] for t in tools]

        stream = bool(body.get("stream", False))
        include_usage = (
            bool((body.get("stream_options") or {}).get("include_usage", False))
            if isinstance(body.get("stream_options"), dict)
            else False
        )
        explicit_cid = body.get("conversation_id") or self.headers.get("X-Modu-Conversation-Id")
        user_key = str(body.get("user") or "").strip()
        conv_id: Optional[str] = str(explicit_cid) if explicit_cid else None
        session_reused = False
        orig_provider = provider
        # Prefix sessions are per caller; the Authorization value only feeds this hash and is never stored
        caller = hashlib.sha256(f"{self.headers.get('Authorization') or ''}\n{user_key}".encode("utf-8")).hexdigest()
        scopes = [f"{p}|{caller}" for p in dict.fromkeys((provider, "auto"))]

        if conv_id and not models_list:
            owner = router.conversation_owner(conv_id)
            if owner and provider in ("auto", owner):
                provider = owner  # continue on the issuing provider; a failure retries with the full prompt below
            elif owner or provider in ("race", "council"):
                conv_id = None  # the ID cannot reach its own thread here, so send the full history instead

        # Automatic native multi-turn via prefix-hash matching for stateless OpenAI clients
        if not conv_id and len(messages) >= 3 and not models_list and not tools:
            # Look up every scope so all copies of this history are used up together
            hits = [srv.lookup_prefix_session(_messages_prefix_key(messages[:-1], scope=s)) for s in scopes]
            saved_p = next((h for h in hits if h), None)
            if saved_p and (provider == "auto" or saved_p[0] == provider):
                provider, conv_id = saved_p
                session_reused = True

        vision_attachments = _extract_vision_attachments(messages)
        prompt = build_prompt(messages, has_conv=bool(conv_id), json_mode=json_mode, tools=tools, tool_choice=tool_choice)
        if not prompt and vision_attachments:
            prompt = "이 이미지를 설명해줘."
        if not prompt:
            self._err(400, "Empty prompt.", "invalid_request_error")
            return
        last_user_preview = next(
            (_extract_text(m.get("content")).strip() for m in reversed(messages) if isinstance(m, dict) and str(m.get("role") or "").lower() == "user" and _extract_text(m.get("content")).strip()),
            prompt,
        )

        cid = f"chatcmpl-{uuid.uuid4().hex[:24]}"
        created = int(time.time())
        t0 = time.monotonic()

        def _store_sessions(res_provider: str, res_cid: str, assistant_text: str) -> None:
            if not res_cid:
                return
            if not tools and assistant_text:
                next_msgs = list(messages) + [{"role": "assistant", "content": assistant_text}]
                for s in scopes:
                    srv.remember_prefix_session(_messages_prefix_key(next_msgs, scope=s), res_provider, res_cid)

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
                    # A thread call carries only the last message; let it fail here and retry with the full prompt
                    allow_fallbacks=allow_fallbacks and not conv_id,
                    attachments=vision_attachments or None,
                )
            except ModuAPIError as exc:
                if conv_id:
                    # Cached upstream thread expired — transparently retry fresh with full prompt
                    session_reused = False
                    conv_id = None
                    provider = orig_provider
                    prompt = build_prompt(messages, has_conv=False, json_mode=json_mode, tools=tools, tool_choice=tool_choice) or ("이 이미지를 설명해줘." if vision_attachments else "")
                    try:
                        res = router.chat(
                            prompt,
                            provider=provider,
                            mode=mode,
                            model=req_model,
                            models=models_list,
                            fallback_order=order_override,
                            allow_fallbacks=allow_fallbacks,
                            attachments=vision_attachments or None,
                        )
                    except ModuAPIError as exc2:
                        srv.record_activity(
                            endpoint="/v1/chat/completions",
                            model=req_model,
                            provider=provider,
                            status=exc2.status or 502,
                            latency_ms=int((time.monotonic() - t0) * 1000),
                            prompt_preview=last_user_preview,
                            error=str(exc2),
                        )
                        self._err(exc2.status or 502, str(exc2))
                        return
                else:
                    srv.record_activity(
                        endpoint="/v1/chat/completions",
                        model=req_model,
                        provider=provider,
                        status=exc.status or 502,
                        latency_ms=int((time.monotonic() - t0) * 1000),
                        prompt_preview=last_user_preview,
                        error=str(exc),
                    )
                    self._err(exc.status or 502, str(exc))
                    return

            raw_content = res.text or res.error or ""
            content, finish_reason = _apply_stop(raw_content, stop_seq)
            parsed_calls: List[Dict[str, Any]] = []
            if tool_names:
                content, parsed_calls = _parse_tool_calls(content, tool_names)
                if parsed_calls:
                    finish_reason = "tool_calls"
            if res.error and res.text and finish_reason == "stop":
                finish_reason = "length"  # provider flagged the answer as cut off

            _store_sessions(res.provider, res.conversation_id, content)
            srv.record_activity(
                endpoint="/v1/chat/completions",
                model=req_model,
                provider=res.provider,
                status=200,
                latency_ms=res.latency_ms or int((time.monotonic() - t0) * 1000),
                fallback_used=res.fallback_used,
                stream=False,
                tool_calls=len(parsed_calls),
                session_reused=session_reused,
                prompt_preview=last_user_preview,
            )

            pt = max(1, len(prompt) // 3)
            ct = max(1, len(raw_content) // 3)
            extra = {
                "X-Modu-Provider": res.provider,
                "X-Modu-Model": res.model or req_model,
                "X-Modu-Latency-Ms": str(res.latency_ms),
                "X-Modu-Fallback-Used": "true" if res.fallback_used else "false",
                "X-Modu-Session-Reused": "true" if session_reused else "false",
            }
            if res.conversation_id:
                extra["X-Modu-Conversation-Id"] = res.conversation_id
            msg_obj: Dict[str, Any] = {"role": "assistant", "content": content if (content or not parsed_calls) else None}
            if parsed_calls:
                msg_obj["tool_calls"] = parsed_calls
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
                            "message": msg_obj,
                            "finish_reason": finish_reason,
                        }
                    ],
                    "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct},
                },
                extra=extra,
            )
            return

        # Streaming chunked SSE with graceful client-disconnect handling.
        # 헤더는 첫 출력이 나올 때까지 보내지 않는다. 그래야 모든 프로바이더가 실패했을 때
        # 200 응답 대신 정상적인 오류 상태 코드를 돌려줄 수 있다.
        disconnected = False
        started = False
        pending_status: List[str] = []

        def write_chunk(raw_text: str) -> None:
            nonlocal disconnected
            if disconnected:
                return
            raw = raw_text.encode("utf-8")
            try:
                self.wfile.write(f"{len(raw):x}\r\n".encode("ascii") + raw + b"\r\n")
                self.wfile.flush()
            except OSError:
                disconnected = True

        def start_stream() -> None:
            nonlocal started, disconnected
            if started:
                return
            started = True
            try:
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache, no-transform")
                self.send_header("X-Accel-Buffering", "no")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
            except OSError:
                disconnected = True
                return
            write_chunk(
                "data: "
                + json.dumps(
                    {
                        "id": cid,
                        "object": "chat.completion.chunk",
                        "created": created,
                        "model": req_model,
                        "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}],
                    },
                    ensure_ascii=False,
                )
                + "\n\n"
            )
            for line in pending_status:
                write_chunk(f": status {line}\n\n")
            pending_status.clear()

        def emit_raw(raw_text: str) -> None:
            start_stream()
            write_chunk(raw_text)

        def emit(obj: Any) -> None:
            emit_raw(
                f"data: {obj}\n\n"
                if isinstance(obj, str)
                else f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"
            )

        chars = 0
        resolved_provider = ""
        fallback_used = False
        stream_err = ""
        stream_chunks: List[str] = []
        finish_reason = "stop"
        emitted_tool_calls = 0

        def on_delta(chunk: str) -> None:
            nonlocal chars
            if disconnected:
                return
            chars += len(chunk)
            stream_chunks.append(chunk)
            if not tool_names:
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
            if not clean:
                return
            if started:
                write_chunk(f": status {clean}\n\n")
            else:
                pending_status.append(clean)

        try:
            try:
                res = router.chat(
                    prompt,
                    provider=provider,
                    conversation_id=conv_id,
                    mode=mode,
                    model=req_model if not conv_id else None,
                    models=models_list,
                    fallback_order=order_override,
                    allow_fallbacks=allow_fallbacks and not conv_id,
                    on_delta=on_delta,
                    on_status=on_status,
                    attachments=vision_attachments or None,
                )
            except Exception:
                if conv_id and not stream_chunks:
                    session_reused = False
                    conv_id = None
                    provider = orig_provider
                    prompt = build_prompt(messages, has_conv=False, json_mode=json_mode, tools=tools, tool_choice=tool_choice) or ("이 이미지를 설명해줘." if vision_attachments else "")
                    res = router.chat(
                        prompt,
                        provider=provider,
                        mode=mode,
                        model=req_model,
                        models=models_list,
                        fallback_order=order_override,
                        allow_fallbacks=allow_fallbacks,
                        on_delta=on_delta,
                        on_status=on_status,
                        attachments=vision_attachments or None,
                    )
                else:
                    raise

            resolved_provider = res.provider or ""
            fallback_used = bool(res.fallback_used)
            full_text = (res.text if tool_names else "".join(stream_chunks)) or res.text or res.error or ""
            if tool_names:
                rem_text, parsed_calls = _parse_tool_calls(full_text, tool_names)
                if rem_text:
                    emit(
                        {
                            "id": cid,
                            "object": "chat.completion.chunk",
                            "created": created,
                            "model": req_model,
                            "choices": [{"index": 0, "delta": {"content": rem_text}, "finish_reason": None}],
                        }
                    )
                if parsed_calls:
                    finish_reason = "tool_calls"
                    emitted_tool_calls = len(parsed_calls)
                    for idx, tc in enumerate(parsed_calls):
                        emit(
                            {
                                "id": cid,
                                "object": "chat.completion.chunk",
                                "created": created,
                                "model": req_model,
                                "choices": [
                                    {
                                        "index": 0,
                                        "delta": {
                                            "tool_calls": [
                                                {
                                                    "index": idx,
                                                    "id": tc["id"],
                                                    "type": "function",
                                                    "function": tc["function"],
                                                }
                                            ]
                                        },
                                        "finish_reason": None,
                                    }
                                ],
                            }
                        )
            elif res.error and not res.text and not stream_chunks:
                on_delta(res.error)
                stream_err = res.error
            if res.error and res.text and finish_reason == "stop":
                finish_reason = "length"  # provider flagged the answer as cut off
            _store_sessions(res.provider, res.conversation_id, full_text)
        except Exception as exc:
            stream_err = str(exc)
            err_status = getattr(exc, "status", None) or 502
            if not started:
                srv.record_activity(
                    endpoint="/v1/chat/completions",
                    model=req_model,
                    provider=provider,
                    status=err_status,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    stream=True,
                    prompt_preview=last_user_preview,
                    error=stream_err,
                )
                self._err(err_status, stream_err, "invalid_request_error" if err_status == 400 else "api_error")
                return
            emit({"error": {"message": stream_err, "type": "upstream_error", "code": "upstream_error"}})

        srv.record_activity(
            endpoint="/v1/chat/completions",
            model=req_model,
            provider=resolved_provider or provider,
            status=502 if stream_err else 200,
            latency_ms=int((time.monotonic() - t0) * 1000),
            fallback_used=fallback_used,
            stream=True,
            tool_calls=emitted_tool_calls,
            session_reused=session_reused,
            prompt_preview=last_user_preview,
            error=stream_err,
        )

        if not disconnected:
            stop_chunk: Dict[str, Any] = {
                "id": cid,
                "object": "chat.completion.chunk",
                "created": created,
                "model": req_model,
                "choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}],
            }
            if resolved_provider:
                stop_chunk["provider"] = resolved_provider
            if not stream_err:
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
    srv = ModuGatewayServer(
        (host, port),
        api_key=key,
        allowed_hosts=os.environ.get("MODU_ALLOWED_HOSTS", "").split(","),
        allowed_origins=os.environ.get("MODU_ALLOWED_ORIGINS", "").split(","),
    )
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
