"""Kakao 모두의 AI 톡톡박사 (https://ai4all.kakao.com / https://chatkit.kakao.com) provider."""

from __future__ import annotations

import http.cookiejar
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import (
    USER_AGENT,
    ChatResponse,
    ModuAPIError,
    atomic_save_cookiejar,
    atomic_write_text,
    load_json_file,
    set_cookie_header,
)

AOA_BASE_URL = "https://ai4all.kakao.com"
CHATKIT_BASE_URL = "https://chatkit.kakao.com"


class ToktokProvider:
    name = "talktalk"
    display_name = "카카오 톡톡박사"

    def __init__(
        self,
        aoa_url: str = AOA_BASE_URL,
        chatkit_url: str = CHATKIT_BASE_URL,
        config_dir: Optional[Path] = None,
        timeout: int = 90,
    ) -> None:
        self.aoa_url = aoa_url.rstrip("/")
        self.chatkit_url = chatkit_url.rstrip("/")
        self.config_dir = config_dir or (Path.home() / ".config" / "modu-ai-cli" / "toktok")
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
        self._token: Optional[str] = None
        self._io_lock = threading.RLock()

    def save_cookies(self) -> None:
        with self._io_lock:
            atomic_save_cookiejar(self.jar, self.cookie_path)

    def has_cookies(self) -> bool:
        return len(self.jar) > 0

    def set_cookie_header(self, raw_cookie: str) -> None:
        host = urllib.parse.urlparse(self.aoa_url).hostname or "ai4all.kakao.com"
        set_cookie_header(self.jar, raw_cookie, ".kakao.com", host)
        self.save_cookies()
        self._token = None

    def clear_session(self) -> None:
        self.jar.clear()
        self._token = None
        if self.cookie_path.exists():
            try:
                self.cookie_path.unlink()
            except OSError:
                pass

    def _aoa_req(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Any:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {
            "User-Agent": USER_AGENT,
            "Origin": self.aoa_url,
            "Referer": f"{self.aoa_url}/",
            "Accept": "application/json",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.aoa_url}{path}", data=data, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=self.timeout) as r:
                raw = r.read().decode("utf-8", errors="replace").strip()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            try:
                txt = exc.read().decode("utf-8", errors="replace")
                if exc.code == 401:
                    raise ModuAPIError(
                        "톡톡박사는 카카오 로그인 쿠키가 필요합니다. "
                        "`mor setup` 또는 `mor auth talktalk import-curl --clipboard`로 등록해 주세요.",
                        provider="talktalk",
                        status=401,
                    ) from exc
                raise ModuAPIError(f"톡톡박사 HTTP {exc.code}: {txt[:200]}", provider="toktok", status=exc.code) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"톡톡박사 네트워크 오류: {exc}", provider="toktok") from exc

    def get_access_token(self, refresh: bool = False) -> str:
        if self._token and not refresh:
            return self._token
        me = self._aoa_req("GET", "/api/v1/users/me")
        tok = str((me or {}).get("accessToken") or "")
        if not tok:
            raise ModuAPIError("톡톡박사 accessToken 발급 실패 (카카오 쿠키 확인 필요)", provider="toktok", status=401)
        self._token = tok
        return tok

    def status(self) -> Dict[str, Any]:
        if not self.has_cookies():
            return {"provider": "talktalk", "authenticated": False, "anonymous": False, "cookie_path": str(self.cookie_path)}
        try:
            self.get_access_token(refresh=True)
            auth = True
        except ModuAPIError:
            auth = False
        return {"provider": "talktalk", "authenticated": auth, "anonymous": False, "cookie_path": str(self.cookie_path)}

    def list_schedules(self) -> Any:
        return self._aoa_req("GET", "/api/v1/send-schedules")

    def list_memories(self) -> Any:
        return self._aoa_req("GET", "/api/v1/memories")

    def _chatkit_headers(self, token: str, accept: str = "application/json") -> Dict[str, str]:
        return {
            "User-Agent": USER_AGENT,
            "Origin": self.aoa_url,
            "Referer": f"{self.aoa_url}/",
            "Authorization": f"Bearer {token}",
            "Accept": accept,
            "Content-Type": "application/json",
        }

    def chat(
        self,
        prompt: str,
        conversation_id: Optional[str] = None,
        mode: str = "auto",
        on_delta: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> ChatResponse:
        t0 = time.monotonic()
        token = self.get_access_token()
        tid = conversation_id
        if not tid:
            for attempt in range(2):
                req_t = urllib.request.Request(
                    f"{self.chatkit_url}/api/v1/threads",
                    data=b"{}",
                    headers=self._chatkit_headers(token),
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req_t, timeout=20) as r:
                        td = json.loads(r.read().decode("utf-8"))
                    tid = str(td.get("id") or td.get("threadId") or "")
                    break
                except urllib.error.HTTPError as exc:
                    try:
                        if exc.code == 401 and attempt == 0:
                            token = self.get_access_token(refresh=True)
                            continue
                        raise ModuAPIError(f"톡톡박사 스레드 생성 실패 (HTTP {exc.code})", provider="toktok", status=exc.code) from exc
                    finally:
                        try:
                            exc.close()
                        except Exception:
                            pass
                except (urllib.error.URLError, TimeoutError, OSError) as exc:
                    raise ModuAPIError(f"톡톡박사 스레드 네트워크 오류: {exc}", provider="toktok") from exc
        if not tid:
            raise ModuAPIError("톡톡박사 thread_id를 받지 못했습니다.", provider="toktok")

        run_url = f"{self.chatkit_url}/api/v1/threads/{urllib.parse.quote(tid, safe='')}/run"
        body = json.dumps({"input": {"prompt": prompt}}, ensure_ascii=False).encode("utf-8")
        chunks: List[str] = []
        sources: List[Dict[str, str]] = []
        seen_urls: set = set()

        for attempt in range(2):
            req_run = urllib.request.Request(
                run_url,
                data=body,
                headers=self._chatkit_headers(token, accept="text/event-stream"),
                method="POST",
            )
            try:
                with urllib.request.urlopen(req_run, timeout=self.timeout) as resp:
                    for raw in resp:
                        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                        if not line.startswith("data:"):
                            continue
                        ds = line[5:].strip()
                        if not ds or ds == "[DONE]":
                            continue
                        try:
                            d = json.loads(ds)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(d, dict):
                            continue
                        delta = d.get("delta") or d.get("text") or d.get("content")
                        if isinstance(delta, dict):
                            delta = delta.get("text") or delta.get("content") or ""
                        if isinstance(delta, str) and delta:
                            chunks.append(delta)
                            if on_delta:
                                on_delta(delta)
                        for src in d.get("sources") or d.get("citations") or []:
                            if isinstance(src, dict) and src.get("url") and src["url"] not in seen_urls:
                                seen_urls.add(src["url"])
                                sources.append({"title": str(src.get("title") or src["url"]), "url": str(src["url"])})
                break
            except urllib.error.HTTPError as exc:
                try:
                    if exc.code == 401 and attempt == 0 and not chunks:
                        token = self.get_access_token(refresh=True)
                        continue
                    raise ModuAPIError(f"톡톡박사 스트림 오류 (HTTP {exc.code})", provider="toktok", status=exc.code) from exc
                finally:
                    try:
                        exc.close()
                    except Exception:
                        pass
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise ModuAPIError(f"톡톡박사 스트림 네트워크 오류: {exc}", provider="toktok") from exc

        # Fallback: fetch messages if SSE used non-delta completion format
        if not chunks:
            msg_url = f"{self.chatkit_url}/api/v1/threads/{urllib.parse.quote(tid, safe='')}/messages"
            req_m = urllib.request.Request(msg_url, headers=self._chatkit_headers(token), method="GET")
            try:
                with urllib.request.urlopen(req_m, timeout=20) as r:
                    md = json.loads(r.read().decode("utf-8"))
                items = md.get("data") or md.get("items") or (md if isinstance(md, list) else [])
                for m in reversed(items):
                    if isinstance(m, dict) and str(m.get("role") or "").lower() == "assistant":
                        txt = m.get("content") or m.get("text") or ""
                        if isinstance(txt, list):
                            txt = "".join(str(x.get("text") or "") for x in txt if isinstance(x, dict))
                        if isinstance(txt, str) and txt:
                            chunks.append(txt)
                            if on_delta:
                                on_delta(txt)
                            break
            except Exception:
                pass

        with self._io_lock:
            st = load_json_file(self.state_path)
            st["last_conversation_id"] = tid
            atomic_write_text(self.state_path, json.dumps(st, ensure_ascii=False, indent=2))
        return ChatResponse(
            provider="talktalk",
            conversation_id=tid,
            text="".join(chunks),
            sources=sources,
            latency_ms=int((time.monotonic() - t0) * 1000),
        )
