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
    set_cookie_header,
)

AOA_BASE_URL = "https://ai4all.kakao.com"
CHATKIT_BASE_URL = "https://chatkit.kakao.com"
# chatkit /run은 이보다 긴 입력을 모델 호출 전에 400(ERR-CHAT-90400)으로 거절한다.
TOKTOK_MAX_PROMPT_CHARS = 1000
# 필수 약관에 동의하지 않은 계정이 받는 aoa 오류 코드.
AOA_TERMS_NOT_AGREED = "ERR-AOA-10422"


def _error_payload(raw: bytes) -> Dict[str, Any]:
    """HTTPError 본문을 JSON 객체로 읽는다. 읽을 수 없으면 빈 dict."""
    try:
        d = json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _chatkit_error(prefix: str, exc: urllib.error.HTTPError) -> ModuAPIError:
    """chatkit의 오류 코드와 문구를 메시지에 담아, 90400(길이)과 90401(인증)을 구분할 수 있게 한다."""
    try:
        payload = _error_payload(exc.read())
    except Exception:
        payload = {}
    detail = " ".join(str(x) for x in (payload.get("code"), payload.get("message")) if x)
    msg = f"{prefix} (HTTP {exc.code}{': ' + detail if detail else ''})."
    return ModuAPIError(msg, provider="talktalk", status=exc.code, payload=payload or None)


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
                raw_err = exc.read()
                txt = raw_err.decode("utf-8", errors="replace")
                payload = _error_payload(raw_err)
                if exc.code == 403 and payload.get("code") == AOA_TERMS_NOT_AGREED:
                    raise ModuAPIError(
                        "필수 약관에 동의하지 않은 계정이라 톡톡박사를 이용할 수 없습니다. "
                        "https://ai4all.kakao.com 에서 약관에 동의한 뒤 다시 시도해 주세요.",
                        provider="talktalk",
                        status=403,
                        payload=payload,
                    ) from exc
                if exc.code == 401:
                    raise ModuAPIError(
                        "톡톡박사는 카카오 로그인 쿠키가 필요합니다. "
                        "`mor setup` 또는 `mor auth talktalk import-curl --clipboard`로 등록해 주세요.",
                        provider="talktalk",
                        status=401,
                    ) from exc
                raise ModuAPIError(f"톡톡박사 HTTP {exc.code}: {txt[:200]}", provider="talktalk", status=exc.code, payload=payload or None) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"톡톡박사 네트워크 오류: {exc}", provider="talktalk") from exc

    def get_access_token(self, refresh: bool = False) -> str:
        if self._token and not refresh:
            return self._token
        me = self._aoa_req("GET", "/api/v1/users/me")
        tok = str((me or {}).get("accessToken") or "")
        if not tok:
            raise ModuAPIError("톡톡박사 accessToken 발급 실패 (카카오 쿠키 확인 필요)", provider="talktalk", status=401)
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

    def create_schedule(self, payload: Dict[str, Any]) -> Any:
        return self._aoa_req("POST", "/api/v1/send-schedules", body=payload)

    def update_schedule(self, schedule_id: str, payload: Dict[str, Any]) -> Any:
        sid = urllib.parse.quote(str(schedule_id).strip(), safe="")
        return self._aoa_req("PATCH", f"/api/v1/send-schedules/{sid}", body=payload)

    def delete_schedule(self, schedule_id: str) -> Any:
        sid = urllib.parse.quote(str(schedule_id).strip(), safe="")
        return self._aoa_req("DELETE", f"/api/v1/send-schedules/{sid}")

    def pause_schedule(self, schedule_id: str) -> Any:
        sid = urllib.parse.quote(str(schedule_id).strip(), safe="")
        return self._aoa_req("POST", f"/api/v1/send-schedules/{sid}/pause")

    def resume_schedule(self, schedule_id: str) -> Any:
        sid = urllib.parse.quote(str(schedule_id).strip(), safe="")
        return self._aoa_req("POST", f"/api/v1/send-schedules/{sid}/resume")

    def run_schedule(self, schedule_id: str) -> Any:
        sid = urllib.parse.quote(str(schedule_id).strip(), safe="")
        return self._aoa_req("POST", f"/api/v1/send-schedules/{sid}/run")

    def list_memories(self) -> Any:
        return self._aoa_req("GET", "/api/v1/memories")

    def save_memory(self, memory_type: str, value: Any) -> Any:
        mt = urllib.parse.quote(str(memory_type).strip(), safe="")
        return self._aoa_req("PUT", f"/api/v1/memories/{mt}", body={"value": value})

    def delete_memory(self, memory_type: str) -> Any:
        mt = urllib.parse.quote(str(memory_type).strip(), safe="")
        return self._aoa_req("DELETE", f"/api/v1/memories/{mt}")

    def text_to_speech_bytes(self, text: str, voice: str = "nana_ai", speed: float = 1.0) -> bytes:
        """Synthesize Korean speech via Kakao Newtone Deep TTS (/v2/ai/newtone-synthesize)."""
        from xml.sax.saxutils import escape as xml_escape

        if not self.has_cookies():
            raise ModuAPIError(
                "카카오 뉴톤 TTS는 톡톡박사 카카오 쿠키가 필요합니다. `mor setup`으로 로그인해 주세요.",
                provider="talktalk",
                status=401,
            )
        clean = xml_escape((text or "").strip())
        if not clean:
            raise ModuAPIError("변환할 텍스트가 비어 있습니다.", provider="talktalk", status=400)
        vname = (voice or "nana_ai").strip()
        if vname in ("kakao", "talktalk", "nana"):
            vname = "nana_ai"
        inner = clean
        if abs(float(speed) - 1.0) > 0.05:
            rate = max(0.5, min(2.0, float(speed)))
            inner = f'<prosody rate="{rate:.2f}">{clean}</prosody>'
        ssml = f'<speak><voice name="{xml_escape(vname)}">{inner}</voice></speak>'.encode("utf-8")
        req = urllib.request.Request(
            "https://gubbi-newtone-prod.i.kakao.com/v2/ai/newtone-synthesize",
            data=ssml,
            headers={
                "User-Agent": USER_AGENT,
                "Origin": self.aoa_url,
                "Referer": f"{self.aoa_url}/",
                "Content-Type": "application/xml",
                "X-TTS-Engine": "grpc-deep",
            },
            method="POST",
        )
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            try:
                raise ModuAPIError(
                    f"카카오 뉴톤 TTS 오류 (HTTP {exc.code})",
                    provider="talktalk",
                    status=exc.code,
                ) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"카카오 뉴톤 TTS 네트워크 오류: {exc}", provider="talktalk") from exc

    def upload_attachment(self, data: bytes, filename: str, mime_type: str = "image/png") -> Dict[str, Any]:
        """Upload a file/image via Kakao TalkTalk presigned URL (/v1/attachments/prepare)."""
        token = self.get_access_token()
        req = urllib.request.Request(
            f"{self.chatkit_url}/api/v1/attachments/prepare",
            data=json.dumps({"filename": filename, "mimeType": mime_type}).encode("utf-8"),
            headers=self._chatkit_headers(token),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                prep = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                raise ModuAPIError(
                    f"톡톡박사 파일 업로드 준비 실패 (HTTP {exc.code})",
                    provider="talktalk",
                    status=exc.code,
                ) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        upload_url = str(prep.get("uploadUrl") or "")
        if not upload_url:
            raise ModuAPIError(f"톡톡박사 uploadUrl 누락: {prep}", provider="talktalk")
        put_req = urllib.request.Request(
            upload_url,
            data=data,
            headers={"Content-Type": mime_type},
            method="PUT",
        )
        try:
            with urllib.request.urlopen(put_req, timeout=self.timeout) as pr:
                pr.read()
        except urllib.error.HTTPError as exc:
            try:
                raise ModuAPIError(
                    f"톡톡박사 파일 업로드 실패 (HTTP {exc.code})",
                    provider="talktalk",
                    status=exc.code,
                ) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"톡톡박사 파일 업로드 네트워크 오류: {exc}", provider="talktalk") from exc
        return {
            "url": str(prep.get("url") or ""),
            "kind": str(prep.get("kind") or ""),
            "expiresAt": prep.get("expiresAt"),
        }

    def _chatkit_headers(self, token: str, accept: str = "application/json") -> Dict[str, str]:
        return {
            "User-Agent": USER_AGENT,
            "Origin": self.aoa_url,
            "Referer": f"{self.aoa_url}/",
            "Authorization": token,  # chatkit은 "Bearer " 접두어가 있으면 401(ERR-CHAT-90401)을 낸다
            "Accept": accept,
            "Content-Type": "application/json",
        }

    def _delete_thread(self, tid: str, token: str) -> None:
        """실패한 요청이 남긴 빈 스레드를 지운다(사용자의 카카오 대화 목록에 고아 스레드가 쌓이지 않게). 실패해도 무시한다."""
        req = urllib.request.Request(
            f"{self.chatkit_url}/api/v1/threads/{urllib.parse.quote(tid, safe='')}",
            headers=self._chatkit_headers(token),
            method="DELETE",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                r.read()
        except Exception:
            pass

    def chat(
        self,
        prompt: str,
        conversation_id: Optional[str] = None,
        mode: str = "auto",
        on_delta: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> ChatResponse:
        t0 = time.monotonic()
        if len(prompt) > TOKTOK_MAX_PROMPT_CHARS:
            # 스레드를 만들기 전에 거절해야 고아 스레드와 무의미한 왕복이 생기지 않는다.
            raise ModuAPIError(
                f"톡톡박사는 한 번에 최대 {TOKTOK_MAX_PROMPT_CHARS:,}자까지만 입력할 수 있습니다. 현재 입력은 {len(prompt):,}자입니다.",
                provider="talktalk",
                status=400,
                payload={"code": "context_length_exceeded"},
            )
        token = self.get_access_token()
        tid = conversation_id
        created = False
        if not tid:
            for attempt in range(2):
                # 웹 앱처럼 본문 없는 POST여야 한다(`{}`를 보내면 400).
                req_t = urllib.request.Request(
                    f"{self.chatkit_url}/api/v1/threads",
                    headers=self._chatkit_headers(token),
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req_t, timeout=20) as r:
                        td = json.loads(r.read().decode("utf-8"))
                    tid = str(td.get("id") or td.get("threadId") or "") if isinstance(td, dict) else ""
                    break
                except urllib.error.HTTPError as exc:
                    try:
                        if exc.code == 401 and attempt == 0:
                            token = self.get_access_token(refresh=True)
                            continue
                        raise _chatkit_error("톡톡박사에서 스레드를 만들지 못했습니다", exc) from exc
                    finally:
                        try:
                            exc.close()
                        except Exception:
                            pass
                except (urllib.error.URLError, TimeoutError, OSError) as exc:
                    raise ModuAPIError(f"톡톡박사 스레드를 만드는 중 네트워크 오류가 발생했습니다: {exc}", provider="talktalk") from exc
                except ValueError as exc:
                    raise ModuAPIError("톡톡박사의 스레드 생성 응답을 해석하지 못했습니다.", provider="talktalk", status=502) from exc
            created = True
        if not tid:
            raise ModuAPIError("톡톡박사 thread_id를 받지 못했습니다.", provider="talktalk", status=502)

        try:
            text, sources = self._run(tid, prompt, token, on_delta)
        except Exception:
            if created:
                self._delete_thread(tid, self._token or token)
            raise
        return ChatResponse(
            provider="talktalk",
            conversation_id=tid,
            text=text,
            sources=sources,
            latency_ms=int((time.monotonic() - t0) * 1000),
        )

    def _run(
        self,
        tid: str,
        prompt: str,
        token: str,
        on_delta: Optional[Callable[[str], None]],
    ) -> "tuple[str, List[Dict[str, str]]]":
        run_url = f"{self.chatkit_url}/api/v1/threads/{urllib.parse.quote(tid, safe='')}/run"
        body = json.dumps(
            {"input": {"prompt": prompt, "metadata": {"inputMode": "TEXT"}}}, ensure_ascii=False
        ).encode("utf-8")
        chunks: List[str] = []
        sources: List[Dict[str, str]] = []
        seen_urls: set = set()
        # (itemId, contentIndex) -> content part type. 첫 파트는 영어 추론("thinking")이라 답변에 섞으면 안 된다.
        part_type: Dict[tuple, str] = {}
        final_text: Optional[str] = None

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
                        err = d.get("error")
                        if isinstance(err, dict):
                            # 안전 정책 차단(ERR-CHAT-30410) 등은 HTTP 200 스트림 안의 오류 이벤트로 온다.
                            code = str(err.get("code") or "")
                            raise ModuAPIError(
                                f"톡톡박사가 요청을 처리하지 못했습니다 ({code or '오류 코드 없음'}). {err.get('message') or ''}".strip(),
                                provider="talktalk",
                                status=400 if code == "ERR-CHAT-30410" else 502,
                                payload=err,
                            )
                        etype = d.get("type")
                        if etype == "thread.item.updated":
                            upd = d.get("update") or {}
                            key = (str(d.get("itemId") or ""), int(upd.get("contentIndex") or 0))
                            utype = upd.get("type")
                            if utype == "assistant_message.content_part.added":
                                part_type[key] = str((upd.get("content") or {}).get("type") or "")
                            elif utype == "assistant_message.content_part.text_delta" and part_type.get(key) == "text":
                                delta = upd.get("delta")
                                if isinstance(delta, str) and delta:
                                    chunks.append(delta)
                                    if on_delta:
                                        on_delta(delta)
                        elif etype == "thread.item.done" and (d.get("item") or {}).get("type") == "assistant_message":
                            contents = d["item"].get("contents") or []
                            final_text = "".join(
                                str(c.get("text") or "") for c in contents if isinstance(c, dict) and c.get("type") == "text"
                            )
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
                    raise _chatkit_error("톡톡박사에서 응답을 받지 못했습니다", exc) from exc
                finally:
                    try:
                        exc.close()
                    except Exception:
                        pass
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise ModuAPIError(f"톡톡박사 응답을 받는 중 네트워크 오류가 발생했습니다: {exc}", provider="talktalk") from exc

        text = final_text if final_text is not None else "".join(chunks)
        if not text.strip():
            raise ModuAPIError("톡톡박사가 내용이 없는 응답을 보냈습니다.", provider="talktalk", status=502)
        if not chunks and on_delta:
            on_delta(text)  # 델타 없이 완성본만 온 경우에도 스트리밍 소비자가 본문을 받게 한다
        return text, sources
