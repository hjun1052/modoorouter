"""Unified provider types, shared HTTP/cookie helpers, and auto-fallback router."""

from __future__ import annotations

import http.cookiejar
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class ModuAPIError(RuntimeError):
    def __init__(
        self,
        message: str,
        provider: str = "",
        status: Optional[int] = None,
        payload: Any = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status = status
        self.payload = payload


@dataclass
class ChatResponse:
    provider: str
    conversation_id: str = ""
    text: str = ""
    sources: List[Dict[str, str]] = field(default_factory=list)
    latency_ms: int = 0
    error: Optional[str] = None


def get_config_dir() -> Path:
    env = os.environ.get("MODU_CONFIG_DIR")
    if env:
        return Path(env).expanduser()
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        return base / "modu-ai-cli"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else (Path.home() / ".config")
    return base / "modu-ai-cli"


def atomic_write_text(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def extract_cookie_from_curl(raw: str) -> str:
    for pat in (
        r"(?:-H|--header)\s+['\"]cookie:\s*([^'\"]+)['\"]",
        r"(?:-b|--cookie)\s+['\"]([^'\"]+)['\"]",
        r"(?:-H|--header)\s+\^\"cookie:\s*([^\"]+)\^\"",
    ):
        m = re.search(pat, raw, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    if "=" in raw and "\n" not in raw.strip():
        return raw.strip()
    return ""


def read_firefox_cookies(domains: Tuple[str, ...]) -> str:
    """Read unencrypted cookies for matching domains from local Firefox/Zen profiles (stdlib sqlite3 only)."""
    home = Path.home()
    roots = [
        home / "Library" / "Application Support" / "Firefox" / "Profiles",
        home / "Library" / "Application Support" / "zen" / "Profiles",
        home / ".mozilla" / "firefox",
        Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming")) / "Mozilla" / "Firefox" / "Profiles",
    ]
    db_files: List[Path] = []
    for root in roots:
        if root.is_dir():
            db_files.extend(sorted(root.glob("*/cookies.sqlite"), key=lambda p: p.stat().st_mtime, reverse=True))
    pairs: Dict[str, str] = {}
    for db in db_files:
        tmp_dir = tempfile.mkdtemp(prefix="modu_ff_")
        try:
            tmp_db = Path(tmp_dir) / "cookies.sqlite"
            shutil.copy2(db, tmp_db)
            for ext in ("-wal", "-shm"):
                side = Path(str(db) + ext)
                if side.is_file():
                    shutil.copy2(side, Path(str(tmp_db) + ext))
            conn = sqlite3.connect(str(tmp_db))
            try:
                cur = conn.cursor()
                for dom in domains:
                    cur.execute(
                        "SELECT name, value FROM moz_cookies WHERE host = ? OR host LIKE ?",
                        (dom, f"%.{dom.lstrip('.')}"),
                    )
                    for name, val in cur.fetchall():
                        if name and val and name not in pairs:
                            pairs[str(name)] = str(val)
            finally:
                conn.close()
        except Exception:
            continue
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        if pairs:
            break
    return "; ".join(f"{k}={v}" for k, v in pairs.items())


def set_cookie_header(jar: http.cookiejar.MozillaCookieJar, raw_cookie: str, default_domain: str, host: str) -> None:
    for pair in raw_cookie.split(";"):
        part = pair.strip()
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        value = value.strip()
        if not name:
            continue
        domain = host if name.startswith("__Host-") else default_domain
        cookie = http.cookiejar.Cookie(
            version=0,
            name=name,
            value=value,
            port=None,
            port_specified=False,
            domain=domain,
            domain_specified=domain.startswith("."),
            domain_initial_dot=domain.startswith("."),
            path="/",
            path_specified=True,
            secure=True,
            expires=int(time.time()) + 86400 * 180,
            discard=False,
            comment=None,
            comment_url=None,
            rest={"HttpOnly": None},
            rfc2109=False,
        )
        jar.set_cookie(cookie)


def load_json_file(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


class ProviderRouter:
    """Routes chat requests to a specific provider or auto-falls back across free providers."""

    def __init__(self, config_dir: Optional[Path] = None) -> None:
        from .adot import AdotProvider
        from .eeum import EeumProvider
        from .toktok import ToktokProvider

        self.config_dir = config_dir or get_config_dir()
        self.adot = AdotProvider(config_dir=self.config_dir / "adot")
        self.eeum = EeumProvider(config_dir=self.config_dir / "eeum")
        self.toktok = ToktokProvider(config_dir=self.config_dir / "toktok")
        self._map: Dict[str, Any] = {
            "adot": self.adot,
            "eeum": self.eeum,
            "toktok": self.toktok,
        }

    def get(self, name: str) -> Any:
        key = (name or "auto").strip().lower()
        if key in self._map:
            return self._map[key]
        raise ModuAPIError(f"알 수 없는 프로바이더: {name} (가능: auto, adot, eeum, toktok)")

    def chat(
        self,
        prompt: str,
        provider: str = "auto",
        conversation_id: Optional[str] = None,
        mode: str = "auto",
        on_delta: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> ChatResponse:
        key = (provider or "auto").strip().lower()
        if key != "auto":
            prov = self.get(key)
            return prov.chat(
                prompt,
                conversation_id=conversation_id,
                mode=mode,
                on_delta=on_delta,
                on_status=on_status,
            )

        # Auto-fallback order: adot (most stable no-login) -> eeum (no-login) -> toktok (if cookie configured)
        order = ["adot", "eeum"]
        if self.toktok.has_cookies():
            order.append("toktok")

        last_err: Optional[Exception] = None
        for idx, pname in enumerate(order):
            prov = self._map[pname]
            try:
                if on_status and idx > 0:
                    on_status(f"이전 프로바이더 오류로 {pname}으로 자동 전환 중...")
                res = prov.chat(
                    prompt,
                    conversation_id=conversation_id if idx == 0 else None,
                    mode=mode,
                    on_delta=on_delta,
                    on_status=on_status,
                )
                if res.text:
                    return res
                last_err = ModuAPIError(res.error or f"{pname} 빈 응답", provider=pname)
            except Exception as exc:
                last_err = exc
                continue
        raise ModuAPIError(f"모든 프로바이더 호출 실패: {last_err}")

    def compare(
        self,
        prompt: str,
        providers: Optional[List[str]] = None,
        mode: str = "auto",
    ) -> List[ChatResponse]:
        targets = providers or (["adot", "eeum", "toktok"] if self.toktok.has_cookies() else ["adot", "eeum"])
        results: Dict[str, ChatResponse] = {}

        def _worker(pname: str) -> None:
            t0 = time.monotonic()
            try:
                res = self.get(pname).chat(prompt, mode=mode)
                if not res.latency_ms:
                    res.latency_ms = int((time.monotonic() - t0) * 1000)
                results[pname] = res
            except Exception as exc:
                results[pname] = ChatResponse(
                    provider=pname,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    error=str(exc),
                )

        threads = [threading.Thread(target=_worker, args=(p,), daemon=True) for p in targets]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        return [results[p] for p in targets]
