"""SKT 에이닷올 (https://all.adot.ai) provider for modu-ai-cli."""

from __future__ import annotations

import base64
import http.cookiejar
import json
import mimetypes
import os
import secrets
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


def _encode_multipart(
    fields: Dict[str, str],
    files: List[Tuple[str, str, bytes, str]],
) -> Tuple[bytes, str]:
    """Pure-stdlib multipart/form-data encoder."""
    boundary = f"----ModooRouter{secrets.token_hex(12)}"
    buf = bytearray()
    for name, val in fields.items():
        buf.extend(f"--{boundary}\r\n".encode("ascii"))
        buf.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        buf.extend(str(val).encode("utf-8"))
        buf.extend(b"\r\n")
    for field_name, filename, data, content_type in files:
        safe_name = filename.replace('"', "_")
        buf.extend(f"--{boundary}\r\n".encode("ascii"))
        buf.extend(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{safe_name}"\r\n'.encode("utf-8")
        )
        buf.extend(f"Content-Type: {content_type}\r\n\r\n".encode("ascii"))
        buf.extend(data)
        buf.extend(b"\r\n")
    buf.extend(f"--{boundary}--\r\n".encode("ascii"))
    return bytes(buf), f"multipart/form-data; boundary={boundary}"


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
        attachments: Optional[List[Dict[str, Any]]] = None,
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

        content_parts: List[Dict[str, Any]] = []
        if prompt:
            content_parts.append({"type": "text", "text": prompt})
        if attachments:
            uploaded_meta: List[Dict[str, Any]] = []
            file_ids: List[str] = []
            for att in attachments:
                raw_bytes = att.get("data")
                fname = str(att.get("filename") or "file.bin")
                mime = str(att.get("mime_type") or mimetypes.guess_type(fname)[0] or "application/octet-stream")
                if raw_bytes is None and att.get("path"):
                    p = Path(str(att["path"]))
                    raw_bytes = p.read_bytes()
                    fname = p.name
                    mime = mimetypes.guess_type(fname)[0] or mime
                if not isinstance(raw_bytes, (bytes, bytearray)):
                    continue
                up = self.upload_drive_file(bytes(raw_bytes), filename=fname, mime_type=mime, agent_id=agent_id)
                first_res = (up.get("results") or [up])[0] if isinstance(up, dict) else {}
                if not isinstance(first_res, dict):
                    first_res = {}
                fid = str(
                    first_res.get("drive_file_id")
                    or first_res.get("fileId")
                    or first_res.get("id")
                    or up.get("drive_file_id")
                    or up.get("fileId")
                    or up.get("id")
                    or ""
                )
                if fid:
                    file_ids.append(fid)
                    uploaded_meta.append({
                        "drive_file_id": fid,
                        "file_name": str(first_res.get("filename") or fname),
                        "mime_type": str(first_res.get("mimeType") or mime),
                        "size": len(raw_bytes),
                    })
            if file_ids:
                comp = self.complete_uploads(cid, file_ids, query=prompt)
                search_map = {
                    str(r.get("fileId") or ""): str(r.get("searchFileId") or "")
                    for r in (comp.get("results") or [])
                    if isinstance(r, dict) and r.get("searchFileId")
                }
                for m in uploaded_meta:
                    sfid = search_map.get(m["drive_file_id"])
                    if sfid:
                        m["search_file_id"] = sfid
                content_parts.append({
                    "type": "json",
                    "template_id": "user_attachment",
                    "json": {"action": "attachment.v1", "payload": {"files": uploaded_meta}},
                })

        dialog_id = _generate_uuidv7()
        payload = {
            "dialog_id": dialog_id,
            "metadata": {"conversation_id": cid, "agent_id": agent_id},
            "context": {"client": {"channel": "web"}, "member": {"is_guest": is_guest}},
            "message": {"role": "user", "content": content_parts or [{"type": "text", "text": prompt}]},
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
        done = False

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
                    nonlocal done
                    if not raw_data:
                        return
                    try:
                        d = json.loads(raw_data)
                    except json.JSONDecodeError:
                        return
                    if not isinstance(d, dict):
                        return
                    etype = ev_name or str(d.get("type") or "")
                    if etype in ("block.done", "done"):
                        done = True
                    elif etype == "block.delta":
                        done = False  # an earlier finished block (e.g. progress) does not end the answer

                    def _extract_content_text(items: Any) -> str:
                        if not isinstance(items, list):
                            return ""
                        return "".join(
                            str(c.get("text") or "")
                            for c in items
                            if isinstance(c, dict) and c.get("type") == "text"
                        )

                    if etype == "error":
                        e = d["error"] if isinstance(d.get("error"), dict) else d
                        msg = e.get("message")
                        if isinstance(msg, dict):
                            msg = _extract_content_text(msg.get("content"))
                        code = str(e.get("code") or e.get("status") or "")
                        raise ModuAPIError(
                            "에이닷올이 답변을 만드는 도중에 오류를 보냈습니다. "
                            f"서버가 보낸 내용은 '{msg or json.dumps(e, ensure_ascii=False)[:200]}'입니다.",
                            provider="adot",
                            status=int(code) if code.isdigit() and 400 <= int(code) < 600 else 502,
                            payload=e,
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

        if not done and not chunks and not images:
            raise ModuAPIError(
                "에이닷올 응답 스트림이 완료 신호 없이 끝났고, 받은 답변도 없습니다.",
                provider="adot",
                status=502,
            )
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
            error=None if done else "에이닷올 응답 스트림이 완료 신호 없이 끝나서 답변이 중간에 잘렸을 수 있습니다.",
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

    # --- Native Drive Upload (Vision JPG/PNG + PDF/DOCX/HWP/HWPX) ---

    def upload_drive_file(
        self,
        data: bytes,
        filename: str,
        mime_type: str = "application/octet-stream",
        agent_id: str = ADOT_DEFAULT_AGENT,
    ) -> Dict[str, Any]:
        self.ensure_session()
        body_bytes, ctype = _encode_multipart(
            {"agentId": agent_id},
            [("files", filename, data, mime_type)],
        )
        headers = self._headers("application/json")
        headers["Content-Type"] = ctype
        req = urllib.request.Request(
            f"{self.base_url}/api/v1/drive/files",
            data=body_bytes,
            headers=headers,
            method="POST",
        )
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                raw = json.loads(resp.read().decode("utf-8", errors="replace"))
                item = raw.get("data") if isinstance(raw, dict) else raw
                if isinstance(item, list) and item:
                    item = item[0]
                if not isinstance(item, dict):
                    raise ModuAPIError(f"에이닷올 파일 업로드 응답 오류: {raw}", provider="adot")
                return item
        except urllib.error.HTTPError as exc:
            try:
                raise ModuAPIError(
                    f"에이닷올 파일 업로드 실패 (HTTP {exc.code})",
                    provider="adot",
                    status=exc.code,
                ) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModuAPIError(f"에이닷올 파일 업로드 네트워크 오류: {exc}", provider="adot") from exc

    def complete_uploads(
        self,
        conversation_id: str,
        file_ids: List[str],
        query: str = "",
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"conversationId": conversation_id, "fileIds": file_ids}
        if query:
            payload["query"] = query
        raw = self._req_json("POST", "/api/v1/drive/api/uploads/complete", body=payload)
        data = raw.get("data") if isinstance(raw, dict) else None
        return data if isinstance(data, dict) else (raw if isinstance(raw, dict) else {})

    def cancel_event(self, dialog_id: str, agent_id: str = ADOT_DEFAULT_AGENT) -> bool:
        qs = urllib.parse.urlencode({"agent_id": agent_id})
        try:
            self._req_json("POST", f"/api/v1/events/{urllib.parse.quote(dialog_id, safe='')}/cancel?{qs}")
            return True
        except Exception:
            return False

    # --- Episodic Memory & Persona Controls ---

    def get_settings(self) -> Dict[str, Any]:
        me = self.ensure_session()
        if not me.get("authenticated"):
            raise ModuAPIError("에이닷올 설정 조회는 로그인이 필요합니다.", provider="adot", status=401)
        raw = self._req_json("GET", "/api/apollo-api/userProfile/settings")
        return raw.get("data") if isinstance(raw, dict) and isinstance(raw.get("data"), dict) else raw

    def set_episodic_memory(self, enabled: bool) -> Dict[str, Any]:
        me = self.ensure_session()
        if not me.get("authenticated"):
            raise ModuAPIError("에이닷올 장기 기억 설정은 로그인이 필요합니다.", provider="adot", status=401)
        return self._req_json(
            "PUT",
            "/api/apollo-api/userProfile/setting/episodic-memory",
            body={"episodicMemory": bool(enabled)},
        )

    def list_personas(self) -> Any:
        me = self.ensure_session()
        if not me.get("authenticated"):
            raise ModuAPIError("에이닷올 페르소나 조회는 로그인이 필요합니다.", provider="adot", status=401)
        try:
            return self._req_json("GET", "/api/user-profile/v1/personas/mdn-persona/list")
        except ModuAPIError:
            return self._req_json("GET", "/api/user-profile/v1/personas/mdn-persona")

    # --- Free Korean Audio STT via Adot Note (/api/note) ---

    def get_note_quota(self) -> Dict[str, Any]:
        me = self.ensure_session()
        if not me.get("authenticated"):
            raise ModuAPIError("에이닷 노트 할당량 조회는 로그인이 필요합니다.", provider="adot", status=401)
        raw = self._req_json("GET", "/api/note/v1/user/quota")
        return raw.get("data") if isinstance(raw, dict) and isinstance(raw.get("data"), dict) else raw

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        filename: str = "audio.m4a",
        duration_ms: int = 0,
        report_type: str = "AI_SUMMARY",
    ) -> Dict[str, Any]:
        """Transcribe Korean audio via SKT Adot Note free STT pipeline (auto-converts non-m4a via ffmpeg)."""
        import shutil
        import subprocess
        import tempfile

        me = self.ensure_session()
        if not me.get("authenticated"):
            raise ModuAPIError(
                "에이닷올 무료 음성인식(STT)은 로그인이 필요합니다. `mor setup` 또는 `mor auth adot`으로 로그인해 주세요.",
                provider="adot",
                status=401,
            )
        t0 = time.monotonic()

        # Adot Note accepts M4A/MP4 audio; auto-convert mp3/wav/ogg/etc. via ffmpeg when available
        up_bytes = audio_bytes
        up_name = filename or "audio.m4a"
        ext = Path(up_name).suffix.lower()
        if ext not in (".m4a", ".mp4"):
            ffmpeg_bin = shutil.which("ffmpeg")
            if ffmpeg_bin:
                with tempfile.TemporaryDirectory(prefix="modu_stt_") as td:
                    src_p = Path(td) / (Path(up_name).name or "in.bin")
                    dst_p = Path(td) / (Path(up_name).stem + ".m4a")
                    src_p.write_bytes(audio_bytes)
                    proc = subprocess.run(
                        [ffmpeg_bin, "-y", "-i", str(src_p), "-vn", "-c:a", "aac", "-b:a", "96k", str(dst_p)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=60,
                    )
                    if proc.returncode == 0 and dst_p.is_file():
                        up_bytes = dst_p.read_bytes()
                        up_name = dst_p.name

        # 1. Create file-upload note via v2 endpoint
        note_resp = self._req_json(
            "POST",
            "/api/note/v2/notes",
            body={"title": Path(up_name).stem or "음성 전사", "uploadType": "file"},
        )
        note_data = note_resp.get("data") if isinstance(note_resp, dict) else note_resp
        note_id = str((note_data or {}).get("noteId") or (note_data or {}).get("id") or "")
        if not note_id:
            raise ModuAPIError(f"에이닷 노트 생성 실패: {note_resp}", provider="adot")

        # 2. Transition note status to FILE_UPLOADING
        self._req_json("PUT", f"/api/note/v1/notes/{note_id}/status", body={"status": "FILE_UPLOADING"})

        # 3. Request signed upload URL & POST multipart audio file
        up_resp = self._req_json(
            "POST",
            "/api/note/v1/files/upload/signed-url",
            body={"noteId": note_id, "fileType": "audio"},
        )
        up_data = up_resp.get("data") if isinstance(up_resp, dict) else up_resp
        signed_url = str((up_data or {}).get("signedUrl") or "")
        file_id = str((up_data or {}).get("fileId") or (up_data or {}).get("id") or "")
        if not signed_url:
            raise ModuAPIError(f"에이닷 노트 업로드 URL 발급 실패: {up_resp}", provider="adot")

        mime = "audio/mp4" if Path(up_name).suffix.lower() in (".m4a", ".mp4") else (mimetypes.guess_type(up_name)[0] or "audio/mp4")
        full_signed_url = urllib.parse.urljoin(self.base_url + "/", signed_url)
        mp_body, mp_ctype = _encode_multipart({}, [("file", up_name, up_bytes, mime)])
        put_headers = self._headers("application/json")
        put_headers["Content-Type"] = mp_ctype
        put_req = urllib.request.Request(
            full_signed_url,
            data=mp_body,
            headers=put_headers,
            method="POST",
        )
        detected_duration = int(duration_ms or 0)
        try:
            with self._opener.open(put_req, timeout=self.timeout) as put_resp:
                up_res_raw = put_resp.read().decode("utf-8", errors="replace")
                try:
                    up_res_json = json.loads(up_res_raw) if up_res_raw else {}
                    if isinstance(up_res_json, dict):
                        ud = up_res_json.get("data") if isinstance(up_res_json.get("data"), dict) else up_res_json
                        if ud.get("fileId") or ud.get("id"):
                            file_id = str(ud.get("fileId") or ud.get("id"))
                        if ud.get("durationMs"):
                            detected_duration = int(ud["durationMs"])
                except json.JSONDecodeError:
                    pass
        except urllib.error.HTTPError as exc:
            try:
                err_txt = exc.read().decode("utf-8", errors="replace")
                raise ModuAPIError(
                    f"에이닷 노트 오디오 업로드 실패 (HTTP {exc.code}): {err_txt[:200]}",
                    provider="adot",
                    status=exc.code,
                ) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
        except Exception as exc:
            raise ModuAPIError(f"에이닷 노트 오디오 업로드 실패: {exc}", provider="adot") from exc

        # 4. Run STT + AI Summary SSE stream
        eff_report = report_type if report_type and report_type != "SUMMARY" else "AI_SUMMARY"
        stt_payload = json.dumps({
            "fileId": file_id,
            "noteId": note_id,
            "durationMs": detected_duration,
            "reportType": eff_report,
        }).encode("utf-8")
        stt_req = urllib.request.Request(
            f"{self.base_url}/api/note/v1/files/stt/stream",
            data=stt_payload,
            headers=self._headers("text/event-stream", json_body=True),
            method="POST",
        )
        summary_chunks: List[str] = []
        try:
            with self._opener.open(stt_req, timeout=max(self.timeout, 120.0)) as resp:
                for raw in resp:
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str in ('"[DONE]"', '"[QUIET_DONE]"', "[DONE]"):
                        break
                    if not data_str.startswith("{"):
                        continue
                    try:
                        obj = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    if obj.get("state") not in (None, 200):
                        continue
                    choices = (obj.get("res") or {}).get("choices") or obj.get("choices") or []
                    if choices and isinstance(choices[0], dict):
                        delta = choices[0].get("delta")
                        if isinstance(delta, str):
                            summary_chunks.append(delta)
                        elif isinstance(delta, dict) and delta.get("content"):
                            summary_chunks.append(str(delta["content"]))
        except urllib.error.HTTPError as exc:
            try:
                raise ModuAPIError(
                    f"에이닷 노트 STT 스트림 오류 (HTTP {exc.code})",
                    provider="adot",
                    status=exc.code,
                ) from exc
            finally:
                try:
                    exc.close()
                except Exception:
                    pass

        # 5. Fetch verbatim transcript utterances with speaker diarization
        segments: List[Dict[str, Any]] = []
        transcript_parts: List[str] = []
        try:
            tr_resp = self._req_json("GET", f"/api/note/v1/notes/{note_id}/transcripts/all")
            for seg in (tr_resp.get("data") or []) if isinstance(tr_resp, dict) else []:
                if not isinstance(seg, dict):
                    continue
                txt = str(seg.get("content") or "").strip()
                if txt:
                    transcript_parts.append(txt)
                    segments.append({
                        "speaker": seg.get("displaySpeaker") or seg.get("speaker") or f"화자 {seg.get('spk', 0)}",
                        "start_ms": seg.get("startAt", 0),
                        "duration_ms": seg.get("duration", 0),
                        "text": txt,
                    })
        except Exception:
            pass

        summary_text = "".join(summary_chunks).strip()
        full_text = " ".join(transcript_parts).strip() or summary_text
        return {
            "provider": "adot",
            "model": "skt/adot-stt",
            "note_id": note_id,
            "duration_ms": detected_duration,
            "text": full_text,
            "summary": summary_text,
            "segments": segments,
            "latency_ms": int((time.monotonic() - t0) * 1000),
        }
