"""SKT 에이닷올 (https://all.adot.ai) provider for modu-ai-cli."""

from __future__ import annotations

import base64
import http.cookiejar
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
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

ADOT_BASE_URL = "https://all.adot.ai"
ADOT_DEFAULT_AGENT = "b2c_core_agent"


def _generate_uuidv7() -> str:
    ms = int(time.time() * 1000)
    rand = bytearray(os.urandom(10))
    ts = ms.to_bytes(6, "big")
    rand[0] = (rand[0] & 0x0F) | 0x70
    rand[2] = (rand[2] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(ts) + bytes(rand)))


class AdotProvider:
    name = "adot"
    display_name = "SKT 에이닷올"

    def __init__(self, base_url: str = ADOT_BASE_URL, config_dir: Optional[Path] = None, timeout: int = 90) -> None:
        self.base_url = base_url.rstrip("/")
        self.config_dir = config_dir or (Path.home() / ".config" / "modu-ai-cli" / "adot")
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
        return len(self.jar) > 0

    def set_cookie_header(self, raw_cookie: str) -> None:
        host = urllib.parse.urlparse(self.base_url).hostname or "all.adot.ai"
        set_cookie_header(self.jar, raw_cookie, host, host)
        self.save_cookies()

    def clear_session(self) -> None:
        self.jar.clear()
        if self.cookie_path.exists():
            try:
                self.cookie_path.unlink()
            except OSError:
                pass

    def _headers(self, accept: str = "application/json", json_body: bool = False) -> Dict[str, str]:
        h = {
            "User-Agent": USER_AGENT,
            "Origin": self.base_url,
            "Referer": f"{self.base_url}/",
            "Accept": accept,
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
        }
        if json_body:
            h["Content-Type"] = "application/json"
        return h

    def _req_json(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Any:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers=self._headers("application/json", json_body=(data is not None)),
            method=method,
        )
        try:
            with self._opener.open(req, timeout=self.timeout) as r:
                raw = r.read().decode("utf-8", errors="replace").strip()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            try:
                txt = exc.read().decode("utf-8", errors="replace")
                raise ModuAPIError(f"에이닷올 HTTP {exc.code}: {txt[:200]}", provider="adot", status=exc.code) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"에이닷올 네트워크 오류: {exc}", provider="adot") from exc

    def ensure_session(self) -> Dict[str, Any]:
        me = self._req_json("GET", "/api/me")
        if isinstance(me, dict) and (me.get("authenticated") or me.get("anonymous")):
            self.save_cookies()
            return me
        req = urllib.request.Request(
            f"{self.base_url}/login?type=anonymous&redirect_uri=%2Fapi%2Fme",
            headers=self._headers("application/json"),
            method="GET",
        )
        try:
            with self._opener.open(req, timeout=20) as r:
                r.read()
        except urllib.error.HTTPError as exc:
            try:
                raise ModuAPIError(f"에이닷올 익명 세션 발급 실패 (HTTP {exc.code})", provider="adot", status=exc.code) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"에이닷올 익명 세션 네트워크 오류: {exc}", provider="adot") from exc
        self.save_cookies()
        return self._req_json("GET", "/api/me")

    def status(self) -> Dict[str, Any]:
        me = self.ensure_session()
        return {
            "provider": "adot",
            "authenticated": bool(me.get("authenticated")),
            "anonymous": bool(me.get("anonymous")),
            "cookie_path": str(self.cookie_path),
        }

    def chat(
        self,
        prompt: str,
        conversation_id: Optional[str] = None,
        mode: str = "auto",
        agent_id: str = ADOT_DEFAULT_AGENT,
        on_delta: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> ChatResponse:
        t0 = time.monotonic()
        me = self.ensure_session()
        is_guest = not bool(me.get("authenticated"))
        cid = conversation_id
        if not cid:
            conv = self._req_json("POST", "/api/v1/conversations", body={"agent_id": agent_id})
            cid = str(conv.get("id") or "")
            if not cid:
                raise ModuAPIError(f"에이닷올 대화 생성 실패: {conv}", provider="adot")

        dialog_id = _generate_uuidv7()
        payload = {
            "dialog_id": dialog_id,
            "metadata": {"conversation_id": cid, "agent_id": agent_id},
            "context": {"client": {"channel": "web"}, "member": {"is_guest": is_guest}},
            "message": {"role": "user", "content": [{"type": "text", "text": prompt}]},
        }
        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        stream_url = f"{self.base_url}/api/v1/events?{urllib.parse.urlencode({'agent_id': agent_id})}"
        req = urllib.request.Request(
            stream_url,
            data=body_bytes,
            headers=self._headers("text/event-stream", json_body=True),
            method="POST",
        )
        chunks: List[str] = []
        sources: List[Dict[str, str]] = []
        images: List[Dict[str, Any]] = []
        seen_urls: set = set()
        seen_image_ids: set = set()

        def _collect_json_items(items: Any) -> None:
            for c in items if isinstance(items, list) else []:
                if not isinstance(c, dict) or c.get("type") != "json":
                    continue
                json_obj = c.get("json") or {}
                if not isinstance(json_obj, dict):
                    continue
                payload_obj = json_obj.get("payload") or {}
                if not isinstance(payload_obj, dict):
                    continue
                for item in payload_obj.get("sources") or payload_obj.get("items") or []:
                    if isinstance(item, dict) and item.get("url") and item["url"] not in seen_urls:
                        seen_urls.add(item["url"])
                        sources.append({"title": str(item.get("title") or item["url"]), "url": str(item["url"])})
                template_id = str(c.get("template_id") or json_obj.get("template_id") or "")
                raw_imgs = payload_obj.get("images")
                if template_id == "generated_image" or isinstance(raw_imgs, list):
                    for img in raw_imgs or []:
                        if not isinstance(img, dict):
                            continue
                        fid = str(img.get("drive_file_id") or "").strip()
                        if fid and fid not in seen_image_ids:
                            seen_image_ids.add(fid)
                            quoted = urllib.parse.quote(fid, safe="")
                            images.append({
                                "drive_file_id": fid,
                                "url": f"{self.base_url}/api/v1/drive/files/{quoted}",
                                "thumbnail_url": f"{self.base_url}/api/v1/drive/files/{quoted}/resize?preset=thumb",
                                "mime_type": str(img.get("mime_type") or "image/png"),
                            })

        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                cur_ev = ""
                data_lines: List[str] = []

                def handle(ev_name: str, raw_data: str) -> None:
                    if not raw_data:
                        return
                    try:
                        d = json.loads(raw_data)
                    except json.JSONDecodeError:
                        return
                    if not isinstance(d, dict):
                        return
                    etype = ev_name or str(d.get("type") or "")

                    def _extract_content_text(items: Any) -> str:
                        if not isinstance(items, list):
                            return ""
                        return "".join(
                            str(c.get("text") or "")
                            for c in items
                            if isinstance(c, dict) and c.get("type") == "text"
                        )

                    if etype == "block.delta":
                        content = (d.get("delta") or {}).get("content") or (d.get("message") or {}).get("content") or []
                        delta = _extract_content_text(content)
                        if delta:
                            chunks.append(delta)
                            if on_delta:
                                on_delta(delta)
                        _collect_json_items(content)
                    elif etype in ("block.message", "block.done"):
                        content = (d.get("message") or {}).get("content") or (d.get("delta") or {}).get("content") or []
                        if not chunks:
                            txt = _extract_content_text(content)
                            if txt:
                                chunks.append(txt)
                                if on_delta:
                                    on_delta(txt)
                        _collect_json_items(content)
                    elif etype in ("progress", "status", "tool.progress") and on_status:
                        msg = d.get("message") or d.get("text") or d.get("status")
                        if isinstance(msg, str) and msg.strip():
                            on_status(msg.strip())

                for raw in resp:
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
        except urllib.error.HTTPError as exc:
            try:
                raise ModuAPIError(f"에이닷올 스트림 오류 (HTTP {exc.code})", provider="adot", status=exc.code) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"에이닷올 스트림 네트워크 오류: {exc}", provider="adot") from exc

        with self._io_lock:
            st = load_json_file(self.state_path)
            st["last_conversation_id"] = cid
            atomic_write_text(self.state_path, json.dumps(st, ensure_ascii=False, indent=2))
        self.save_cookies()
        return ChatResponse(
            provider="adot",
            conversation_id=cid,
            text="".join(chunks),
            sources=sources,
            images=images,
            latency_ms=int((time.monotonic() - t0) * 1000),
        )

    def download_drive_file(self, drive_file_id: str) -> Tuple[bytes, str]:
        fid = str(drive_file_id or "").strip()
        if not fid:
            raise ModuAPIError("drive_file_id가 비어 있습니다.", provider="adot", status=400)
        quoted = urllib.parse.quote(fid, safe="")
        url = f"{self.base_url}/api/v1/drive/files/{quoted}"
        req = urllib.request.Request(url, headers=self._headers("*/*"), method="GET")
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                data = resp.read()
                ctype = str(resp.headers.get("Content-Type") or "image/png").split(";")[0].strip()
                return data, ctype
        except urllib.error.HTTPError as exc:
            try:
                raise ModuAPIError(
                    f"에이닷올 이미지 다운로드 실패 (HTTP {exc.code})",
                    provider="adot",
                    status=exc.code,
                ) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"에이닷올 이미지 다운로드 네트워크 오류: {exc}", provider="adot") from exc

    def generate_image(
        self,
        prompt: str,
        size: str = "1024x1024",
        on_status: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        me = self.ensure_session()
        if not me.get("authenticated"):
            raise ModuAPIError(
                "에이닷올 이미지 생성은 로그인이 필요합니다. `mor setup` 또는 `mor auth adot`으로 로그인해 주세요.",
                provider="adot",
                status=401,
            )
        clean_prompt = (prompt or "").strip()
        if not clean_prompt:
            raise ModuAPIError("이미지 생성 프롬프트가 비어 있습니다.", provider="adot", status=400)

        size_hint = f" (비율/크기 참고: {size})" if size and size != "1024x1024" else ""
        full_prompt = f"다음 설명대로 이미지를 생성해줘.{size_hint}\n{clean_prompt}"
        resp = self.chat(full_prompt, on_status=on_status)
        if not resp.images:
            raise ModuAPIError(
                resp.text.strip() or "에이닷올이 이미지를 생성하지 않았습니다.",
                provider="adot",
                status=502,
            )

        out_images: List[Dict[str, Any]] = []
        for img in resp.images:
            fid = img["drive_file_id"]
            raw_bytes, mime = self.download_drive_file(fid)
            out_images.append({
                "drive_file_id": fid,
                "b64_json": base64.b64encode(raw_bytes).decode("ascii"),
                "mime_type": mime,
                "revised_prompt": clean_prompt,
            })

        return {
            "provider": "adot",
            "model": "skt/adot-image",
            "conversation_id": resp.conversation_id,
            "text": resp.text,
            "latency_ms": resp.latency_ms,
            "images": out_images,
        }
