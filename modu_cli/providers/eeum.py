"""Daum/Kakao 이음큐브 (https://eeumcube.daum.net/moai?w=ai) provider for modu-ai-cli."""

from __future__ import annotations

import base64
import http.client
import http.cookiejar
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import (
    USER_AGENT,
    ChatResponse,
    ModuAPIError,
    atomic_save_cookiejar,
    atomic_write_text,
    load_json_file,
    set_cookie_header,
)

EEUM_BASE_URL = "https://eeumcube.daum.net"
EEUM_GATEWAY_URL = "https://gateway.daum.net"
EEUM_PROFILE = "AURORA_CHAT"

OPTIMIZATION_MODES: Dict[str, str] = {
    "auto": "자동 (질문에 맞춰 빠르게·균형 선택)",
    "speed": "빠르게 (짧은 조사)",
    "balanced": "균형 (기본 깊이)",
    "quality": "깊게 (더 많은 조사)",
}

TTS_VOICES: Dict[str, Dict[str, str]] = {
    "mina": {"uuid": "cbd32a31-229b-5274-b4db-ada01389cf9b", "name": "미나(중립)", "description": "여성, 청년, 부드러운"},
    "marceline": {"uuid": "4e1a0253-2c79-5d61-92fd-c7195fd7e5aa", "name": "마르셀린(중립)", "description": "여성, 청년, 차분한"},
    "leila": {"uuid": "8c02e41a-0e48-5187-801d-3a9dcd9f13c7", "name": "레일라(중립)", "description": "여성, 중년, 차분한"},
    "lucas": {"uuid": "d0ce44e4-2940-5e53-943b-3c65e992ea88", "name": "루카스(중립)", "description": "남성, 청년, 부드러운"},
    "mathias": {"uuid": "bf8ec214-eab6-5e38-823b-44bcec74faf4", "name": "마티아스(중립)", "description": "남성, 중년, 부드러운"},
}


def _split_utf8(text: str, max_bytes: int = 1150) -> List[str]:
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned.encode("utf-8")) <= max_bytes:
        return [cleaned]
    chunks: List[str] = []
    cur = ""
    for sent in re.split(r"(?<=[.!?。\n])\s+", cleaned):
        if len(sent.encode("utf-8")) <= max_bytes:
            cand = f"{cur} {sent}".strip() if cur else sent
            if len(cand.encode("utf-8")) <= max_bytes:
                cur = cand
            else:
                if cur:
                    chunks.append(cur)
                cur = sent
        else:
            if cur:
                chunks.append(cur)
                cur = ""
            part = ""
            for ch in sent:
                if len((part + ch).encode("utf-8")) > max_bytes:
                    chunks.append(part)
                    part = ch
                else:
                    part += ch
            cur = part
    if cur:
        chunks.append(cur)
    return chunks


_CITE_RE = re.compile(r"\[(?:cite-|\^)(\d+)\]")
_CITE_STRIP_RE = re.compile(r"[ \t]*(?:\[(?:cite-|\^)\d+\])+")
_TRAILING_PARTIAL_CITE_RE = re.compile(r"\[(?:c(?:i(?:t(?:e(?:-\d*)?)?)?)?|\^\d*)?$")


def format_citations(
    text: str,
    source_map: Optional[Dict[str, Dict[str, str]]] = None,
    style: str = "links",
) -> str:
    """Format EumCube `[cite-N]` / `[^N]` markers according to style: links | strip | raw."""
    if not text:
        return text
    mode = (style or "links").strip().lower()
    if mode == "raw":
        return text
    if mode == "strip":
        return _CITE_STRIP_RE.sub("", text)
    smap = source_map or {}

    def _repl(m: re.Match) -> str:
        cid = m.group(1)
        src = smap.get(cid)
        url = (src or {}).get("url") or ""
        if url:
            return f" [{cid}]({url})"
        return ""

    out = _CITE_RE.sub(_repl, text)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out


def _safe_stream_prefix(text: str) -> str:
    """Hold back any incomplete trailing `[cite-` or `[^` marker while streaming."""
    m = _TRAILING_PARTIAL_CITE_RE.search(text)
    if m and m.group(0):
        return text[: m.start()]
    return text


class _AuroraState:
    """Tracks EumCube `aimode.aurora-stream.v1` component tree and source map."""

    def __init__(self) -> None:
        self.root_id: str = "root"
        self.components: Dict[str, Dict[str, Any]] = {}
        self.source_map: Dict[str, Dict[str, str]] = {}
        self.sources: List[Dict[str, str]] = []
        self._seen_urls: set = set()

    def _add_source(self, sid: str, src_obj: Any) -> None:
        if not isinstance(src_obj, dict):
            return
        url = src_obj.get("url") or src_obj.get("href") or src_obj.get("link")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            return
        entry = {
            "id": str(sid),
            "title": str(src_obj.get("title") or src_obj.get("name") or url),
            "url": url,
            "publisher": str(src_obj.get("publisher") or ""),
        }
        if sid:
            self.source_map[str(sid)] = entry
        if url not in self._seen_urls:
            self._seen_urls.add(url)
            self.sources.append({"title": entry["title"], "url": url})

    def apply(self, aurora: Any) -> None:
        if not isinstance(aurora, dict):
            return
        kind = aurora.get("kind")
        if kind == "checkpoint":
            doc = aurora.get("document")
            if isinstance(doc, dict):
                if aurora.get("reset"):
                    self.components.clear()
                if doc.get("root"):
                    self.root_id = str(doc["root"])
                for comp in doc.get("components") or []:
                    if isinstance(comp, dict) and comp.get("id"):
                        self.components[str(comp["id"])] = comp
                raw_sources = doc.get("sources")
                if isinstance(raw_sources, dict):
                    for sid, sobj in raw_sources.items():
                        self._add_source(str(sid), sobj)
                elif isinstance(raw_sources, list):
                    for idx, sobj in enumerate(raw_sources, 1):
                        sid = str(sobj.get("id") or idx) if isinstance(sobj, dict) else str(idx)
                        self._add_source(sid, sobj)
        for pt in aurora.get("patches") or []:
            if not isinstance(pt, dict):
                continue
            op = pt.get("op")
            if op == "upsert_component":
                comp = pt.get("component")
                if isinstance(comp, dict) and comp.get("id"):
                    self.components[str(comp["id"])] = comp
            elif op == "remove_component":
                cid = pt.get("id")
                if cid:
                    self.components.pop(str(cid), None)
            elif op == "upsert_source":
                sid = str(pt.get("id") or "")
                self._add_source(sid, pt.get("source"))

    def render_markdown(self) -> str:
        visited: set = set()

        def render_node(cid: str) -> str:
            if cid in visited:
                return ""
            visited.add(cid)
            c = self.components.get(cid)
            if not isinstance(c, dict):
                return ""
            ctype = c.get("component")
            if ctype == "Column":
                parts = [render_node(str(ch)) for ch in (c.get("children") or [])]
                return "\n\n".join(p for p in parts if p)
            if ctype == "Text":
                txt = str(c.get("text") or "")
                if not txt:
                    return ""
                var = str(c.get("variant") or "").lower()
                if var in ("h1", "h2"):
                    return f"## {txt}"
                if var in ("h3", "h4"):
                    return f"### {txt}"
                return txt
            if ctype == "TextList":
                lines: List[str] = []
                for it in c.get("items") or []:
                    t = it.get("text") if isinstance(it, dict) else it
                    if isinstance(t, str) and t:
                        lines.append(f"- {t}")
                return "\n".join(lines)
            return str(c.get("text") or "")

        return render_node(self.root_id)


def _extract_aurora(patches: Any) -> Tuple[str, List[Dict[str, str]]]:
    """Legacy helper kept for backward compatibility."""
    texts: List[str] = []
    sources: List[Dict[str, str]] = []
    seen: set = set()

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            url = obj.get("url") or obj.get("href") or obj.get("link")
            if isinstance(url, str) and url.startswith(("http://", "https://")) and url not in seen:
                seen.add(url)
                sources.append({"title": str(obj.get("title") or obj.get("name") or url), "url": url})
            if obj.get("op") in ("append", "add", "replace") and isinstance(obj.get("value"), str):
                if any(k in str(obj.get("path") or "") for k in ("text", "markdown", "content", "body")):
                    texts.append(obj["value"])
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for it in obj:
                walk(it)

    walk(patches)
    return "".join(texts), sources


class EeumProvider:
    name = "eeum"
    display_name = "다음 이음큐브"

    def __init__(self, base_url: str = EEUM_BASE_URL, config_dir: Optional[Path] = None, timeout: int = 90) -> None:
        self.base_url = base_url.rstrip("/")
        self.config_dir = config_dir or (Path.home() / ".config" / "modu-ai-cli" / "eeum")
        self.cookie_path = self.config_dir / "cookies.txt"
        self.state_path = self.config_dir / "state.json"
        self.timeout = timeout
        self.jar = http.cookiejar.MozillaCookieJar(str(self.cookie_path))
        if self.cookie_path.is_file():
            try:
                self.jar.load(ignore_discard=True, ignore_expires=True)
            except Exception:
                pass
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self._io_lock = threading.RLock()

    def save_cookies(self) -> None:
        with self._io_lock:
            atomic_save_cookiejar(self.jar, self.cookie_path)

    def has_cookies(self) -> bool:
        return any(c.name == "__Host-ai_sid" for c in self.jar)

    def is_logged_in(self) -> bool:
        auth_names = {"HM_CU", "HTS", "PROF", "ALID", "LSID", "_kawlt", "_karmt"}
        return any(c.name in auth_names for c in self.jar)

    def set_cookie_header(self, raw_cookie: str) -> None:
        host = urllib.parse.urlparse(self.base_url).hostname or "eeumcube.daum.net"
        set_cookie_header(self.jar, raw_cookie, ".daum.net", host)
        self.save_cookies()

    def clear_session(self) -> None:
        self.jar.clear()
        if self.cookie_path.exists():
            try:
                self.cookie_path.unlink()
            except OSError:
                pass

    def ensure_session(self) -> None:
        if self.has_cookies():
            return
        req = urllib.request.Request(f"{self.base_url}/moai?w=ai", headers={"User-Agent": USER_AGENT})
        try:
            with self._opener.open(req, timeout=20) as r:
                r.read()
        except urllib.error.HTTPError as exc:
            try:
                raise ModuAPIError(f"이음큐브 세션 초기화 실패 (HTTP {exc.code})", provider="eeum", status=exc.code) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"이음큐브 세션 네트워크 오류: {exc}", provider="eeum") from exc
        self.save_cookies()

    def status(self) -> Dict[str, Any]:
        self.ensure_session()
        logged_in = self.is_logged_in()
        return {
            "provider": "eeum",
            "authenticated": logged_in,
            "anonymous": not logged_in,
            "cookie_path": str(self.cookie_path),
        }

    def _headers(self, accept: str = "application/json", json_body: bool = False) -> Dict[str, str]:
        h = {
            "User-Agent": USER_AGENT,
            "Origin": self.base_url,
            "Referer": f"{self.base_url}/moai?w=ai",
            "X-Requested-With": "XMLHttpRequest",
            "Accept": accept,
        }
        if json_body:
            h["Content-Type"] = "application/json"
        return h

    def chat(
        self,
        prompt: str,
        conversation_id: Optional[str] = None,
        mode: str = "auto",
        on_delta: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> ChatResponse:
        t0 = time.monotonic()
        self.ensure_session()
        st = load_json_file(self.state_path)
        turns = st.get("turns") if isinstance(st.get("turns"), dict) else {}
        turn = int(turns.get(conversation_id, 0)) + 1 if conversation_id else 1
        payload: Dict[str, Any] = {
            "q": prompt,
            "turn": turn,
            "delivery": "delta",
            "keep_running": True,
        }
        if mode in OPTIMIZATION_MODES:
            payload["optimization_mode"] = mode
        if conversation_id:
            payload["thread_id"] = conversation_id

        url = f"{self.base_url}/ai/moai/stream?profile={EEUM_PROFILE}"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        tid = conversation_id or ""
        aurora_state = _AuroraState()
        emitted = ""
        final_text = ""
        final_raw = ""
        discarded = False
        stalled = False
        done = False
        cfg_file = load_json_file(self.config_dir.parent / "config.json")
        citation_style = (
            os.environ.get("MODU_CITATIONS")
            or str(cfg_file.get("citation_style") or "links")
        ).strip().lower()
        if citation_style not in ("links", "strip", "raw"):
            citation_style = "links"
        # links mode rewrites already-streamed text once a late source arrives, so stream stripped text and add links at the end
        stream_style = "strip" if citation_style == "links" else citation_style

        for attempt in range(3):
            req = urllib.request.Request(url, data=body, headers=self._headers("text/event-stream", True), method="POST")
            got_data = False
            try:
                with self._opener.open(req, timeout=self.timeout) as resp:
                    cur_ev = ""
                    data_lines: List[str] = []

                    def handle(ev_name: str, raw_data: str) -> None:
                        nonlocal tid, emitted, final_text, final_raw, discarded, stalled, done
                        if not raw_data:
                            return
                        try:
                            d = json.loads(raw_data)
                        except json.JSONDecodeError:
                            return
                        if not isinstance(d, dict):
                            return
                        if ev_name == "error":
                            e = d["error"] if isinstance(d.get("error"), dict) else d
                            code = str(e.get("code") or e.get("status") or "")
                            raise ModuAPIError(
                                "이음큐브가 답변을 만드는 도중에 오류를 보냈습니다. "
                                f"서버가 보낸 내용은 '{e.get('message') or json.dumps(e, ensure_ascii=False)[:200]}'입니다.",
                                provider="eeum",
                                status=int(code) if code.isdigit() and 400 <= int(code) < 600 else 502,
                                payload=e,
                            )
                        if ev_name == "thread" and d.get("thread_id"):
                            tid = str(d["thread_id"])
                        elif ev_name == "snapshot":
                            if d.get("thread_id") and not tid:
                                tid = str(d["thread_id"])
                            if d.get("answer_discarded"):
                                discarded = True
                            act = d.get("activity")
                            if isinstance(act, dict) and act.get("code") and on_status:
                                on_status(str(act["code"]))
                            aur = d.get("aurora")
                            if isinstance(aur, dict):
                                aurora_state.apply(aur)
                                rendered = aurora_state.render_markdown()
                                if rendered:
                                    # hold back trailing blanks: strip style eats the blank before a later [cite-N]
                                    formatted = format_citations(
                                        _safe_stream_prefix(rendered), aurora_state.source_map, stream_style
                                    ).rstrip(" \t")
                                    stalled = not formatted.startswith(emitted)
                                    if not stalled and len(formatted) > len(emitted):
                                        delta = formatted[len(emitted) :]
                                        emitted = formatted
                                        if on_delta:
                                            on_delta(delta)
                        elif ev_name == "thread.item.done":
                            item = d.get("item")
                            if isinstance(item, dict) and item.get("type") == "assistant_message":
                                done = True
                                parts = [
                                    str(c.get("text"))
                                    for c in (item.get("content") or [])
                                    if isinstance(c, dict) and c.get("type") == "output_text" and c.get("text")
                                ]
                                raw_txt = "".join(parts)
                                if raw_txt:
                                    stream_txt = format_citations(raw_txt, aurora_state.source_map, stream_style)
                                    if on_delta and stream_txt.startswith(emitted):
                                        if len(stream_txt) > len(emitted):
                                            on_delta(stream_txt[len(emitted) :])
                                        emitted = stream_txt
                                        stalled = False
                                    final_raw = raw_txt
                                    final_text = format_citations(raw_txt, aurora_state.source_map, citation_style)

                    for raw in resp:
                        got_data = True
                        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                        if not line:
                            if data_lines:
                                handle(cur_ev, "\n".join(data_lines))
                                data_lines = []
                            cur_ev = ""
                            continue
                        if line.startswith("event:"):
                            cur_ev = line[6:].strip()
                        elif line.startswith("data:"):
                            data_lines.append(line[5:].lstrip())
                    if data_lines:
                        handle(cur_ev, "\n".join(data_lines))
                break
            except urllib.error.HTTPError as exc:
                try:
                    err = exc.read().decode("utf-8", errors="replace")
                    if exc.code in (429, 502, 503, 504) and attempt < 2:
                        delay = 3.0
                        try:
                            j = json.loads(err)
                            if isinstance(j, dict) and isinstance(j.get("retry_after_sec"), (int, float)):
                                delay = min(max(float(j["retry_after_sec"]), 1.0), 10.0)
                        except Exception:
                            pass
                        if on_status:
                            on_status(f"이음큐브 혼잡(HTTP {exc.code}) — {delay:.0f}초 후 재시도")
                        time.sleep(delay)
                        continue
                    if exc.code == 403 and "anon_quota_exceeded" in err:
                        raise ModuAPIError(
                            "이음큐브 익명 무료 채팅 한도(5회)에 도달했습니다. "
                            "`mor setup` 또는 `mor auth eeum import-curl --clipboard`로 쿠키를 등록해 주세요.",
                            provider="eeum",
                            status=403,
                        ) from exc
                    raise ModuAPIError(f"이음큐브 HTTP {exc.code}: {err[:200]}", provider="eeum", status=exc.code) from exc
                finally:
                    try:
                        exc.close()
                    except Exception:
                        pass
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
                if got_data:
                    # the POST was already accepted: a retry would spend another anonymous turn and mix two answers
                    raise ModuAPIError(
                        f"이음큐브 답변을 받는 도중에 연결이 끊겼습니다({exc}). "
                        "익명 사용 한도를 한 번 더 쓰지 않도록 같은 질문을 다시 보내지 않았습니다.",
                        provider="eeum",
                        status=502,
                    ) from exc
                if attempt < 2:
                    time.sleep(1.5)
                    continue
                raise ModuAPIError(f"이음큐브 네트워크 오류: {exc}", provider="eeum") from exc

        out_text = final_text or format_citations(aurora_state.render_markdown(), aurora_state.source_map, citation_style) or emitted
        if not done and not out_text and not discarded:
            raise ModuAPIError(
                "이음큐브 응답 스트림이 완료 신호 없이 끝났고, 받은 답변도 없습니다.",
                provider="eeum",
                status=502,
            )
        if on_delta and emitted and citation_style == "links":
            cited = dict.fromkeys(_CITE_RE.findall(final_raw or aurora_state.render_markdown()))
            links = [f"[{c}]({aurora_state.source_map[c]['url']})" for c in cited if c in aurora_state.source_map]
            if links:
                on_delta("\n\n출처: " + " ".join(links))
        error = None
        if discarded and not out_text:
            error = "이음큐브가 응답을 생성하지 않았습니다 (answer_discarded)."
        elif not done:
            error = "이음큐브 응답 스트림이 완료 신호 없이 끝나서 답변이 중간에 잘렸을 수 있습니다."
        elif stalled and on_delta:
            error = "이음큐브가 이미 보낸 답변의 앞부분을 나중에 고쳐서 스트리밍 출력이 그 지점에서 멈췄습니다."
        sources = aurora_state.sources
        if tid:
            with self._io_lock:
                st = load_json_file(self.state_path)
                turns = st.get("turns") if isinstance(st.get("turns"), dict) else {}
                turns[tid] = turn
                st["turns"] = turns
                st["last_conversation_id"] = tid
                atomic_write_text(self.state_path, json.dumps(st, ensure_ascii=False, indent=2))
        self.save_cookies()
        return ChatResponse(
            provider="eeum",
            conversation_id=tid,
            text=out_text,
            sources=sources,
            latency_ms=int((time.monotonic() - t0) * 1000),
            error=error,
        )

    def get_trends(self) -> Dict[str, Any]:
        self.ensure_session()
        req_t = urllib.request.Request(
            f"{self.base_url}/ai/moai/trend/ticket",
            data=b"{}",
            headers=self._headers("application/json", True),
            method="POST",
        )
        try:
            with self._opener.open(req_t, timeout=15) as r:
                tk = json.loads(r.read().decode("utf-8")).get("ticket")
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"트렌드 티켓 요청 실패: {exc}", provider="eeum") from exc
        if not tk:
            raise ModuAPIError("트렌드 티켓 발급 실패", provider="eeum")
        req = urllib.request.Request(
            f"{EEUM_GATEWAY_URL}/realtime-trend/web-v1/keywords",
            headers={
                "User-Agent": USER_AGENT,
                "Origin": self.base_url,
                "Referer": f"{self.base_url}/",
                "Authorization": f"Bearer {tk}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read().decode("utf-8"))
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"트렌드 조회 실패: {exc}", provider="eeum") from exc
        kws = [
            {
                "rank": it.get("displayRank") or i,
                "keyword": (it.get("expandedKeyword") or it.get("keyword") or "").strip(),
                "status": it.get("status") or "",
            }
            for i, it in enumerate(data.get("data") or [], 1)
            if isinstance(it, dict) and (it.get("expandedKeyword") or it.get("keyword"))
        ]
        return {"updated_at": data.get("updatedAt") or "", "keywords": kws}

    def resolve_voice(self, voice: str) -> str:
        v = (voice or "mina").strip().lower()
        aliases = {"alloy": "mina", "nova": "marceline", "shimmer": "leila", "echo": "lucas", "onyx": "mathias"}
        v = aliases.get(v, v)
        if v in TTS_VOICES:
            return TTS_VOICES[v]["uuid"]
        if re.fullmatch(r"[0-9a-f-]{36}", v):
            return v
        return TTS_VOICES["mina"]["uuid"]

    def text_to_speech_bytes(self, text: str, voice: str = "mina", speed: float = 1.0) -> bytes:
        self.ensure_session()
        v_uuid = self.resolve_voice(voice)
        parts: List[bytes] = []
        for chunk in _split_utf8(text):
            req_t = urllib.request.Request(
                f"{self.base_url}/ai/moai/tts/ticket",
                data=b"{}",
                headers=self._headers("application/json", True),
                method="POST",
            )
            try:
                with self._opener.open(req_t, timeout=15) as r:
                    tk = json.loads(r.read().decode("utf-8")).get("ticket")
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
                raise ModuAPIError(f"TTS 티켓 요청 실패: {exc}", provider="eeum") from exc
            if not tk:
                raise ModuAPIError("TTS 티켓 발급 실패", provider="eeum")
            body = json.dumps(
                {
                    "text": chunk,
                    "voice": v_uuid,
                    "language": "korean",
                    "properties": {"speed": float(speed), "pitch": 1},
                    "media_type": "mp3",
                },
                ensure_ascii=False,
            ).encode("utf-8")
            req = urllib.request.Request(
                f"{EEUM_GATEWAY_URL}/media/voice-tts/v1/tts",
                data=body,
                headers={
                    "User-Agent": USER_AGENT,
                    "Origin": self.base_url,
                    "Referer": f"{self.base_url}/",
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {tk}",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    res = json.loads(r.read().decode("utf-8"))
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
                raise ModuAPIError(f"TTS 합성 요청 실패: {exc}", provider="eeum") from exc
            b64 = ((res.get("data") or {}).get("audio")) if isinstance(res, dict) else None
            if not b64:
                raise ModuAPIError("TTS 응답에 audio 데이터가 없습니다.", provider="eeum")
            parts.append(base64.b64decode(b64))
        return b"".join(parts)
