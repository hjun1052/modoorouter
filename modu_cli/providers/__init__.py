"""Unified provider types, shared HTTP/cookie helpers, OpenRouter-style model resolver, and circuit-breaker router."""

from __future__ import annotations

import http.cookiejar
import json
import os
import queue
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MAX_CONVERSATION_OWNERS = 5000

# OpenRouter-style canonical model catalog
MODEL_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "mor/auto",
        "aliases": ["modu/auto", "modu-auto", "auto", "openrouter/auto"],
        "provider": "auto",
        "mode": "auto",
        "owned_by": "modoorouter",
        "name": "ModooRouter Auto (자동 폴백)",
        "description": "에이닷올 → 이음큐브 → 톡톡박사 순 자동 폴백 라우터 (403/429 서킷 브레이커 내장)",
        "capabilities": ["chat", "search", "fallback"],
        "context_length": 40000,
    },
    {
        "id": "mor/auto:fast",
        "aliases": ["modu/auto:fast", "mor-fast", "modu-fast"],
        "provider": "auto",
        "mode": "speed",
        "order": ["adot", "eeum", "talktalk"],
        "owned_by": "modoorouter",
        "name": "ModooRouter Auto Fast (저지연 우선)",
        "description": "빠른 응답 우선 자동 폴백 라우터",
        "capabilities": ["chat", "fast", "fallback"],
        "context_length": 40000,
    },
    {
        "id": "mor/auto:deep",
        "aliases": ["modu/auto:deep", "mor-deep", "modu-deep", "modu-quality"],
        "provider": "auto",
        "mode": "quality",
        "order": ["eeum", "adot", "talktalk"],
        "owned_by": "modoorouter",
        "name": "ModooRouter Auto Deep (깊은 조사 우선)",
        "description": "이음큐브 깊은 조사(quality) 우선, 한도 초과 시 에이닷올 자동 폴백",
        "capabilities": ["chat", "search", "reasoning", "fallback"],
        "context_length": 40000,
    },
    {
        "id": "mor/auto:race",
        "aliases": ["modu/auto:race", "mor-race", "modu-race"],
        "provider": "race",
        "mode": "speed",
        "owned_by": "modoorouter",
        "name": "ModooRouter Race (병렬 최속 응답)",
        "description": "가용 프로바이더에 동시 요청해 가장 먼저 완료된 응답을 즉시 반환",
        "capabilities": ["chat", "fast", "race"],
        "context_length": 40000,
    },
    {
        "id": "mor/auto:council",
        "aliases": ["modu/auto:council", "mor-council", "modu-council", "council"],
        "provider": "council",
        "mode": "balanced",
        "owned_by": "modoorouter",
        "name": "ModooRouter Council (3사 합의 · 교차검증)",
        "description": "에이닷올·이음큐브·톡톡박사에 동시 질문 후 교차검증해 하나의 완성된 답변으로 종합",
        "capabilities": ["chat", "search", "reasoning", "fallback"],
        "context_length": 40000,
    },
    {
        "id": "skt/adot-all",
        "aliases": ["adot-all", "adot", "skt/adot"],
        "provider": "adot",
        "mode": "auto",
        "owned_by": "skt-adot",
        "name": "SKT 에이닷올 (A.ll)",
        "description": "무로그인 즉시 사용 가능한 SKT 에이닷올 (안정적인 기본 폴백 엔진)",
        "capabilities": ["chat", "search"],
        "context_length": 40000,
    },
    {
        "id": "skt/adot-image",
        "aliases": ["adot-image", "mor/image", "dall-e-3", "gpt-image-1"],
        "provider": "adot",
        "mode": "image",
        "owned_by": "skt-adot",
        "name": "SKT 에이닷올 이미지 생성 (로그인 필요)",
        "description": "로그인한 SKT 에이닷올 계정으로 무료 AI 이미지 생성 (/v1/images/generations)",
        "capabilities": ["image"],
        "context_length": 4096,
    },
    {
        "id": "skt/adot-stt",
        "aliases": ["adot-stt", "mor/stt", "whisper-1", "gpt-4o-transcribe"],
        "provider": "adot",
        "mode": "stt",
        "owned_by": "skt-adot",
        "name": "SKT 에이닷 노트 무료 한국어 STT (로그인 필요)",
        "description": "OpenAI Whisper 호환 무료 한국어 음성인식·회의록 전사 (/v1/audio/transcriptions)",
        "capabilities": ["stt"],
        "context_length": 32768,
    },
    {
        "id": "kakao/newtone-tts",
        "aliases": ["newtone-tts", "kakao-tts", "nana_ai"],
        "provider": "talktalk",
        "mode": "tts",
        "owned_by": "kakao-talktalk",
        "name": "카카오 뉴톤 Deep TTS (나나 AI)",
        "description": "카카오 톡톡박사 SSML 기반 무료 한국어 TTS (/v1/audio/speech, voice=nana_ai)",
        "capabilities": ["tts"],
        "context_length": 2000,
    },
    {
        "id": "daum/eeumcube",
        "aliases": ["eeumcube", "eeum", "daum/eeum"],
        "provider": "eeum",
        "mode": "auto",
        "owned_by": "daum-eeumcube",
        "name": "다음 이음큐브 (자동 조사)",
        "description": "질문에 맞춰 속도와 깊이를 자동 조절하는 다음 이음큐브",
        "capabilities": ["chat", "search", "tts", "trends"],
        "context_length": 11500,
    },
    {
        "id": "daum/eeumcube:speed",
        "aliases": ["eeumcube-speed", "eeum:speed"],
        "provider": "eeum",
        "mode": "speed",
        "owned_by": "daum-eeumcube",
        "name": "다음 이음큐브 (빠르게)",
        "description": "짧은 조사로 빠르게 응답하는 이음큐브 speed 모드",
        "capabilities": ["chat", "search", "fast"],
        "context_length": 11500,
    },
    {
        "id": "daum/eeumcube:balanced",
        "aliases": ["eeumcube-balanced", "eeum:balanced"],
        "provider": "eeum",
        "mode": "balanced",
        "owned_by": "daum-eeumcube",
        "name": "다음 이음큐브 (균형)",
        "description": "검색 깊이와 속도의 균형을 맞춘 이음큐브 balanced 모드",
        "capabilities": ["chat", "search"],
        "context_length": 11500,
    },
    {
        "id": "daum/eeumcube:quality",
        "aliases": ["eeumcube-quality", "eeum:quality", "eeumcube-deep"],
        "provider": "eeum",
        "mode": "quality",
        "owned_by": "daum-eeumcube",
        "name": "다음 이음큐브 (깊게 / Deep Research)",
        "description": "더 많은 웹 소스를 교차 조사하는 이음큐브 quality 모드",
        "capabilities": ["chat", "search", "reasoning"],
        "context_length": 11500,
    },
    {
        "id": "kakao/talktalk",
        "aliases": ["talktalk", "toktok", "kakao/toktok", "kakao", "kakao/ai4all"],
        "provider": "talktalk",
        "mode": "auto",
        "owned_by": "kakao-ai4all",
        "name": "카카오 톡톡박사 (ai4all)",
        "description": "카카오 계정 쿠키 기반 개인화 메모리·예약 브리핑 AI",
        "capabilities": ["chat", "memory", "schedules"],
        "context_length": 1000,
    },
    {
        "id": "nc/varco-tts",
        "aliases": ["tts-1", "tts-1-hd", "varco-tts"],
        "provider": "eeum",
        "mode": "tts",
        "owned_by": "nc-varco-eeumcube",
        "name": "NC 바르코 한국어 TTS (무료)",
        "description": "무로그인 무료 한국어 5종 음성 합성 (/v1/audio/speech)",
        "capabilities": ["tts"],
        "context_length": 0,
    },
]

_MODEL_LOOKUP: Dict[str, Dict[str, Any]] = {}
for _entry in MODEL_CATALOG:
    _MODEL_LOOKUP[_entry["id"].lower()] = _entry
    for _alias in _entry.get("aliases", []):
        _MODEL_LOOKUP[_alias.lower()] = _entry


def resolve_model_spec(model: Optional[str]) -> Tuple[str, str, Optional[List[str]], str]:
    """Resolve an OpenRouter/OpenAI model name into (provider, mode, order_override, canonical_id).

    Supports:
    - Canonical IDs: `modu/auto`, `skt/adot-all`, `daum/eeumcube:quality`, `kakao/toktok`, `modu/auto:race`
    - Legacy aliases: `modu-auto`, `adot-all`, `eeumcube-quality`, `toktok`
    - Suffix modifiers: `:fast`, `:speed`, `:balanced`, `:quality`, `:deep`, `:online`, `:race`
    """
    raw = (model or "mor/auto").strip()
    key = raw.lower()
    if key in _MODEL_LOOKUP:
        e = _MODEL_LOOKUP[key]
        return e["provider"], e["mode"], list(e["order"]) if e.get("order") else None, e["id"]

    # Handle dynamic `:suffix` (e.g. `skt/adot-all:online`, `eeum:fast`, `auto:deep`)
    if ":" in key:
        base, suffix = key.rsplit(":", 1)
        if base in _MODEL_LOOKUP:
            e = _MODEL_LOOKUP[base]
            prov = e["provider"]
            mode = e["mode"]
            order = list(e["order"]) if e.get("order") else None
            if suffix in ("fast", "speed"):
                mode = "speed"
            elif suffix == "balanced":
                mode = "balanced"
            elif suffix in ("quality", "deep", "reasoning"):
                mode = "quality"
                if prov == "auto":
                    order = ["eeum", "adot", "talktalk"]
            elif suffix == "race":
                prov = "race"
                mode = "speed"
            elif suffix in ("council", "consensus", "synth"):
                prov = "council"
                mode = "balanced"
            return prov, mode, order, f"{e['id']}:{suffix}"

    return "auto", "auto", None, "mor/auto"


# 프로바이더별로 실측한 한 번의 입력 상한(글자 수). 넘으면 호출하지 않고 체인에서 건너뛴다.
# 에이닷올은 4만 자까지 통과하고 8만 자부터 502, 이음큐브는 1.2만 자에서 400, 톡톡박사는 1,000자에서 400이다.
PROVIDER_MAX_CHARS = {"adot": 40000, "eeum": 11500, "talktalk": 1000}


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
    model: str = ""
    fallback_used: bool = False
    attempts: List[Dict[str, Any]] = field(default_factory=list)
    images: List[Dict[str, Any]] = field(default_factory=list)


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


def atomic_save_cookiejar(jar: http.cookiejar.MozillaCookieJar, path: Path) -> None:
    """Save a MozillaCookieJar atomically so concurrent threads never corrupt cookies.txt."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        jar.save(str(tmp), ignore_discard=True, ignore_expires=True)
        try:
            os.chmod(tmp, 0o600)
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


DEFAULT_USER_CONFIG: Dict[str, Any] = {
    "default_model": "mor/auto",
    "fallback_order": ["adot", "eeum", "talktalk"],
    "default_voice": "mina",
    "timeout": 90,
    "api_key": "",
    "citation_style": "links",
    # Kakao's terms restrict automated access, so Dr.TalkTalk joins auto/race/council/compare only after opt-in.
    "talktalk_in_auto": False,
}


def clean_provider_order(raw: Any) -> List[str]:
    """Normalize a configured provider order: `toktok` -> `talktalk`, unknown and duplicate names dropped."""
    out: List[str] = []
    for item in raw if isinstance(raw, list) else []:
        k = str(item or "").strip().lower()
        k = "talktalk" if k == "toktok" else k
        if k in ("adot", "eeum", "talktalk") and k not in out:
            out.append(k)
    return out or ["adot", "eeum", "talktalk"]


def load_user_config(config_dir: Optional[Path] = None) -> Dict[str, Any]:
    cfg_path = (config_dir or get_config_dir()) / "config.json"
    saved = load_json_file(cfg_path)
    out = dict(DEFAULT_USER_CONFIG)
    for k, v in saved.items():
        if k in DEFAULT_USER_CONFIG and v is not None:
            out[k] = v
    return out


def save_user_config(updates: Dict[str, Any], config_dir: Optional[Path] = None) -> Dict[str, Any]:
    cfg_dir = config_dir or get_config_dir()
    cfg_path = cfg_dir / "config.json"
    cur = load_user_config(cfg_dir)
    cur.update(updates)
    atomic_write_text(cfg_path, json.dumps(cur, ensure_ascii=False, indent=2) + "\n")
    return cur


class ProviderRouter:
    """OpenRouter-grade router with model resolution, circuit-breaker cooldowns, fallbacks, and parallel race."""

    def __init__(self, config_dir: Optional[Path] = None) -> None:
        from .adot import AdotProvider
        from .eeum import EeumProvider
        from .toktok import ToktokProvider

        self.config_dir = config_dir or get_config_dir()
        self.user_config = load_user_config(self.config_dir)
        try:
            timeout = int(self.user_config.get("timeout") or 90)
        except (TypeError, ValueError):
            timeout = 90
        self.adot = AdotProvider(config_dir=self.config_dir / "adot", timeout=timeout)
        self.eeum = EeumProvider(config_dir=self.config_dir / "eeum", timeout=timeout)
        # Preserve legacy toktok cookie dir if talktalk dir does not exist yet
        tt_dir = self.config_dir / "talktalk"
        legacy_tt = self.config_dir / "toktok"
        if not tt_dir.exists() and legacy_tt.exists():
            tt_dir = legacy_tt
        self.talktalk = ToktokProvider(config_dir=tt_dir, timeout=timeout)
        self.toktok = self.talktalk  # backward-compatible attribute alias
        self._map: Dict[str, Any] = {
            "adot": self.adot,
            "eeum": self.eeum,
            "talktalk": self.talktalk,
        }
        self._health_lock = threading.Lock()
        self._cooldown_until: Dict[str, float] = {}
        self._cooldown_reason: Dict[str, str] = {}
        self._stats: Dict[str, Dict[str, Any]] = {
            name: {"requests": 0, "successes": 0, "failures": 0, "total_latency_ms": 0, "last_error": None}
            for name in self._map
        }
        # conversation_id -> provider that issued it, so an ID is never sent to another service
        self._conv_owner: Dict[str, str] = {}

    def canonical_provider(self, name: str) -> str:
        """Normalize a provider name (`toktok` -> `talktalk`); unknown names raise ModuAPIError."""
        key = (name or "auto").strip().lower()
        if key == "toktok":
            key = "talktalk"
        if key in self._map:
            return key
        raise ModuAPIError(f"알 수 없는 프로바이더: {name} (가능: auto, adot, eeum, talktalk)")

    def get(self, name: str) -> Any:
        return self._map[self.canonical_provider(name)]

    def _talktalk_in_auto(self) -> bool:
        return self.user_config.get("talktalk_in_auto") is True and self.talktalk.has_cookies()

    def is_in_cooldown(self, pname: str) -> bool:
        with self._health_lock:
            until = self._cooldown_until.get(pname, 0.0)
            if until > time.monotonic():
                return True
            if pname in self._cooldown_until:
                self._cooldown_until.pop(pname, None)
                self._cooldown_reason.pop(pname, None)
            return False

    def clear_cooldown(self, pname: Optional[str] = None) -> None:
        with self._health_lock:
            if pname:
                self._cooldown_until.pop(pname, None)
                self._cooldown_reason.pop(pname, None)
            else:
                self._cooldown_until.clear()
                self._cooldown_reason.clear()

    def _record_success(self, pname: str, latency_ms: int) -> None:
        with self._health_lock:
            pname = self.canonical_provider(pname)
            st = self._stats[pname]
            st["requests"] += 1
            st["successes"] += 1
            st["total_latency_ms"] += max(0, latency_ms)
            st["last_error"] = None
            self._cooldown_until.pop(pname, None)
            self._cooldown_reason.pop(pname, None)

    def _record_failure(self, pname: str, exc: Exception, cooldown: bool = True) -> None:
        status = getattr(exc, "status", None)
        pname = self.canonical_provider(pname)
        cooldown_sec = 0.0
        if status == 403 and ("한도" in str(exc) or "quota" in str(exc).lower()):
            cooldown_sec = 600.0
        elif status == 429:
            cooldown_sec = 60.0
        elif status in (500, 502, 503, 504):
            cooldown_sec = 30.0
        elif status == 401 or (
            status == 403 and isinstance(getattr(exc, "payload", None), dict) and exc.payload.get("code") == "ERR-AOA-10422"
        ):
            cooldown_sec = 300.0
        if not cooldown:
            cooldown_sec = 0.0
        with self._health_lock:
            st = self._stats[pname]
            st["requests"] += 1
            st["failures"] += 1
            st["last_error"] = str(exc)[:200]
            if cooldown_sec > 0:
                self._cooldown_until[pname] = time.monotonic() + cooldown_sec
                self._cooldown_reason[pname] = f"HTTP {status}"

    def stats(self) -> Dict[str, Any]:
        now = time.monotonic()
        out: Dict[str, Any] = {}
        with self._health_lock:
            for pname, st in self._stats.items():
                succ = st["successes"]
                rem = max(0, int(self._cooldown_until.get(pname, 0.0) - now))
                out[pname] = {
                    "requests": st["requests"],
                    "successes": succ,
                    "failures": st["failures"],
                    "avg_latency_ms": int(st["total_latency_ms"] / succ) if succ else 0,
                    "cooldown_remaining_sec": rem,
                    "cooldown_reason": self._cooldown_reason.get(pname) if rem > 0 else None,
                    "last_error": st["last_error"],
                }
        return out

    def _default_order(self, override: Optional[Sequence[str]] = None) -> List[str]:
        raw = list(override) if override else list(self.user_config.get("fallback_order") or ["adot", "eeum", "talktalk"])
        order: List[str] = []
        for p in raw:
            k = p.strip().lower()
            if k == "toktok":
                k = "talktalk"
            if k in self._map and k not in order:
                if k == "talktalk" and not self._talktalk_in_auto():
                    continue
                order.append(k)
        if not order:
            order = ["adot", "eeum"]
        # Move providers currently in cooldown to the end (still tried as last resort if all cooled down)
        healthy = [p for p in order if not self.is_in_cooldown(p)]
        cooled = [p for p in order if self.is_in_cooldown(p)]
        return healthy + cooled

    def race(
        self,
        prompt: str,
        providers: Optional[List[str]] = None,
        mode: str = "speed",
    ) -> ChatResponse:
        """Query available providers in parallel and return the first successful non-empty response."""
        targets = [self.canonical_provider(p) for p in providers] if providers else self._default_order()
        if not targets:
            raise ModuAPIError("호출 가능한 프로바이더가 없습니다.")

        # Daemon threads: a losing branch must not delay interpreter exit (ThreadPoolExecutor joins its workers at exit).
        done: "queue.Queue" = queue.Queue()

        def _worker(pname: str) -> None:
            try:
                done.put((pname, self.get(pname).chat(prompt, None, mode), None))
            except Exception as exc:
                done.put((pname, None, exc))

        for pname in targets:
            threading.Thread(target=_worker, args=(pname,), daemon=True).start()

        attempts: List[Dict[str, Any]] = []
        last_err: Optional[Exception] = None
        for _ in targets:
            pname, res, exc = done.get()
            if exc is None:
                if res.text:
                    self._record_success(pname, res.latency_ms)
                    res.model = "mor/auto:race"
                    res.attempts = attempts + [{"provider": pname, "ok": True, "latency_ms": res.latency_ms}]
                    return res
                exc = ModuAPIError(res.error or f"{pname} 빈 응답", provider=pname)
            self._record_failure(pname, exc)
            attempts.append({"provider": pname, "ok": False, "error": str(exc)})
            last_err = exc

        raise ModuAPIError(f"병렬 레이스 모든 프로바이더 실패: {last_err}")

    def council(
        self,
        prompt: str,
        providers: Optional[List[str]] = None,
        mode: str = "balanced",
        on_delta: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> ChatResponse:
        """2-stage Mixture-of-Agents: query providers in parallel, then cross-verify & synthesize into one answer."""
        t0 = time.monotonic()
        targets = providers or self._default_order()
        if not targets:
            raise ModuAPIError("합의 모드: 호출 가능한 프로바이더가 없습니다.")

        if on_status:
            on_status(f"{len(targets)}개 AI에 동시 질문 중 ({', '.join(targets)})...")
        drafts = self.compare(prompt, providers=targets, mode=mode)
        ok_drafts = [r for r in drafts if (r.text or "").strip()]
        attempts = [
            {
                "provider": r.provider,
                "ok": bool((r.text or "").strip()),
                "latency_ms": r.latency_ms,
                "error": r.error,
            }
            for r in drafts
        ]
        if not ok_drafts:
            errs = "; ".join(f"{r.provider}: {r.error or '빈 응답'}" for r in drafts)
            raise ModuAPIError(f"합의 모드 모든 프로바이더 실패: {errs}")

        # Single survivor: return directly without wasting a 2nd round-trip
        if len(ok_drafts) == 1:
            only = ok_drafts[0]
            only.model = "mor/auto:council"
            only.attempts = attempts
            only.latency_ms = int((time.monotonic() - t0) * 1000)
            if on_delta and only.text:
                on_delta(only.text)
            return only

        # Stage 2: Cross-verify & synthesize drafts into a single cohesive answer
        if on_status:
            names = ", ".join(r.provider for r in ok_drafts)
            on_status(f"{len(ok_drafts)}개 답변({names}) 교차검증 및 종합 중...")

        labels = {"adot": "SKT 에이닷올", "eeum": "다음 이음큐브", "talktalk": "카카오 톡톡박사"}
        draft_blocks: List[str] = []
        merged_sources: List[Dict[str, str]] = []
        seen_urls: set = set()
        for r in ok_drafts:
            title = labels.get(r.provider, r.provider)
            draft_blocks.append(f"### [{title}]\n{r.text.strip()[:3500]}")
            for src in r.sources or []:
                u = src.get("url")
                if u and u not in seen_urls:
                    seen_urls.add(u)
                    merged_sources.append(src)

        synth_prompt = (
            "아래는 같은 질문에 대해 여러 한국 AI가 작성한 초안입니다.\n"
            "초안들을 교차검증해 가장 정확하고 완성도 높은 **단 하나의 최종 답변**으로 종합하세요.\n"
            "- 공통으로 일치하는 핵심 사실과 유용한 세부 정보를 자연스럽게 통합하세요.\n"
            "- 초안 사이에 중요한 사실 충돌이나 불확실한 부분이 있으면 짧게 짚어주세요.\n"
            "- 초안에 포함된 `[번호](URL)` 형식의 유효한 출처 링크는 가급적 보존하세요.\n"
            "- '초안을 종합했습니다' 같은 메타 설명 없이 바로 본론으로 답하세요.\n\n"
            f"[원래 질문]\n{prompt}\n\n"
            + "\n\n".join(draft_blocks)
        )

        # Prefer Adot All as synthesizer (fast, no guest turn cap), falling back to remaining healthy providers
        synth_order = [p for p in ("adot", "eeum") if p in self._default_order()]  # talktalk: 입력 1,000자 제한
        if not synth_order:
            synth_order = [ok_drafts[0].provider]
        synth_chain = [(p, "speed" if p == "eeum" else "auto", "mor/auto:council") for p in synth_order]

        res = self._execute_chain(
            synth_prompt,
            synth_chain,
            on_delta=on_delta,
            on_status=on_status,
        )
        for src in res.sources or []:
            u = src.get("url")
            if u and u not in seen_urls:
                seen_urls.add(u)
                merged_sources.append(src)
        res.sources = merged_sources
        res.model = "mor/auto:council"
        res.latency_ms = int((time.monotonic() - t0) * 1000)
        res.attempts = attempts + res.attempts
        return res

    def chat(
        self,
        prompt: str,
        provider: str = "auto",
        conversation_id: Optional[str] = None,
        mode: str = "auto",
        model: Optional[str] = None,
        models: Optional[Sequence[str]] = None,
        fallback_order: Optional[Sequence[str]] = None,
        allow_fallbacks: bool = True,
        on_delta: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
        attachments: Optional[List[Dict[str, Any]]] = None,
    ) -> ChatResponse:
        # 1) OpenRouter `models: [...]` explicit fallback list
        if models:
            chain: List[Tuple[str, str, str]] = []
            for m in models:
                mp, mm, morder, cid_label = resolve_model_spec(m)
                if mp == "auto":
                    for p in self._default_order(morder or fallback_order):
                        chain.append((p, mm if mm != "auto" else mode, cid_label))
                elif mp == "race":
                    res = self.race(prompt, providers=self._default_order(fallback_order), mode=mm)
                    if on_delta and res.text:
                        on_delta(res.text)
                    return res
                elif mp == "council":
                    return self.council(
                        prompt,
                        providers=self._default_order(fallback_order),
                        mode=mm if mm != "auto" else "balanced",
                        on_delta=on_delta,
                        on_status=on_status,
                    )
                else:
                    chain.append((mp, mm if mm != "auto" else mode, cid_label))
            return self._execute_chain(
                prompt,
                chain,
                conversation_id=conversation_id,
                on_delta=on_delta,
                on_status=on_status,
            )

        # 2) Resolve OpenRouter-style `model` if supplied
        order_override = list(fallback_order) if fallback_order else None
        canonical_model = model or ""
        key = (provider or "auto").strip().lower()
        eff_mode = mode
        if model:
            mp, mm, morder, canonical_model = resolve_model_spec(model)
            key = mp
            if eff_mode == "auto" and mm != "auto":
                eff_mode = mm
            if morder and not order_override:
                order_override = morder

        if key not in ("auto", "race", "council"):
            key = self.canonical_provider(key)

        # 3) Parallel race & council modes
        if key == "race":
            res = self.race(prompt, providers=self._default_order(order_override), mode=eff_mode)
            if on_delta and res.text:
                on_delta(res.text)
            return res
        if key == "council":
            return self.council(
                prompt,
                providers=self._default_order(order_override),
                mode=eff_mode if eff_mode != "auto" else "balanced",
                on_delta=on_delta,
                on_status=on_status,
            )

        # 4) Direct single provider (or single provider + optional fallback when requested)
        if key != "auto":
            chain = [(key, eff_mode, canonical_model or key)]
            if allow_fallbacks and order_override:
                for p in self._default_order(order_override):
                    if p != key:
                        chain.append((p, eff_mode, canonical_model or p))
            return self._execute_chain(
                prompt,
                chain,
                conversation_id=conversation_id,
                on_delta=on_delta,
                on_status=on_status,
                attachments=attachments,
            )

        # 5) Auto-fallback chain
        order = self._default_order(order_override)
        if attachments and "adot" in order:
            order = ["adot"] + [p for p in order if p != "adot"]
        chain = [(p, eff_mode, canonical_model or "mor/auto") for p in order]
        return self._execute_chain(
            prompt,
            chain,
            conversation_id=conversation_id,
            on_delta=on_delta,
            on_status=on_status,
            attachments=attachments,
        )

    def conversation_owner(self, conversation_id: Optional[str]) -> Optional[str]:
        """Provider that issued this conversation ID in this process, or None if unknown."""
        with self._health_lock:
            return self._conv_owner.get(conversation_id or "")

    def _execute_chain(
        self,
        prompt: str,
        chain: Sequence[Tuple[str, str, str]],
        conversation_id: Optional[str] = None,
        on_delta: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
        attachments: Optional[List[Dict[str, Any]]] = None,
    ) -> ChatResponse:
        attempts: List[Dict[str, Any]] = []
        last_err: Optional[Exception] = None
        seen_pairs: set = set()
        deduped: List[Tuple[str, str, str]] = []
        for item in chain:
            pk = (item[0], item[1])
            if pk not in seen_pairs:
                seen_pairs.add(pk)
                deduped.append(item)
        owner = self.conversation_owner(conversation_id)
        if owner:
            # Continue the thread where it lives; other providers get no ID (a foreign one would be misused)
            deduped.sort(key=lambda item: item[0] != owner)

        for idx, (pname, pmode, mlabel) in enumerate(deduped):
            limit = PROVIDER_MAX_CHARS.get(pname)
            if limit and len(prompt) > limit:
                # 입력 길이 문제는 프로바이더 장애가 아니므로 실패 통계나 쿨다운에 넣지 않는다.
                attempts.append({"provider": pname, "ok": False, "skipped": "too_long", "limit": limit})
                last_err = ModuAPIError(
                    f"{pname}은(는) 한 번에 최대 {limit:,}자까지만 받습니다. 현재 입력은 {len(prompt):,}자입니다.",
                    provider=pname,
                    status=400,
                )
                continue
            prov = self.get(pname)
            cid_arg = conversation_id if (pname == owner if owner else idx == 0) else None
            emitted = False

            def _guarded_delta(chunk: str) -> None:
                nonlocal emitted
                emitted = True
                if on_delta:
                    on_delta(chunk)

            try:
                if on_status and idx > 0:
                    on_status(f"이전 프로바이더 실패로 {pname}으로 자동 폴백 중...")
                if pname == "adot" and attachments:
                    res = prov.chat(
                        prompt,
                        conversation_id=cid_arg,
                        mode=pmode,
                        on_delta=_guarded_delta if on_delta else None,
                        on_status=on_status,
                        attachments=attachments,
                    )
                else:
                    res = prov.chat(
                        prompt,
                        conversation_id=cid_arg,
                        mode=pmode,
                        on_delta=_guarded_delta if on_delta else None,
                        on_status=on_status,
                    )
                if res.text:
                    self._record_success(pname, res.latency_ms)
                    if res.conversation_id:
                        with self._health_lock:
                            self._conv_owner.pop(res.conversation_id, None)
                            self._conv_owner[res.conversation_id] = pname
                            if len(self._conv_owner) > MAX_CONVERSATION_OWNERS:
                                self._conv_owner.pop(next(iter(self._conv_owner)))
                    res.model = mlabel
                    res.fallback_used = idx > 0
                    res.attempts = attempts + [{"provider": pname, "ok": True, "latency_ms": res.latency_ms}]
                    return res
                err = ModuAPIError(res.error or f"{pname} 빈 응답", provider=pname)
                if emitted:
                    # Do not splice a second provider's text after partial stream output (recorded once, below)
                    raise err
                self._record_failure(pname, err)
                attempts.append({"provider": pname, "ok": False, "error": str(err)})
                last_err = err
            except Exception as exc:
                self._record_failure(pname, exc)
                attempts.append({"provider": pname, "ok": False, "error": str(exc)})
                last_err = exc
                if emitted:
                    raise ModuAPIError(f"{pname} 스트리밍 중 오류: {exc}", provider=pname) from exc
                continue
        if attempts and all(a.get("skipped") == "too_long" for a in attempts):
            limits = ", ".join(f"{a['provider']} {a['limit']:,}자" for a in attempts)
            raise ModuAPIError(
                f"입력이 {len(prompt):,}자라서 사용할 수 있는 프로바이더의 상한({limits})을 넘었습니다.",
                status=400,
            )
        raise ModuAPIError(f"모든 프로바이더 호출 실패: {last_err}")

    def compare(
        self,
        prompt: str,
        providers: Optional[List[str]] = None,
        mode: str = "auto",
    ) -> List[ChatResponse]:
        targets = (
            [self.canonical_provider(p) for p in providers]
            if providers
            else (["adot", "eeum", "talktalk"] if self._talktalk_in_auto() else ["adot", "eeum"])
        )
        results: Dict[str, ChatResponse] = {}

        def _worker(pname: str) -> None:
            t0 = time.monotonic()
            try:
                res = self.get(pname).chat(prompt, mode=mode)
                if not res.latency_ms:
                    res.latency_ms = int((time.monotonic() - t0) * 1000)
                self._record_success(pname, res.latency_ms)
                results[pname] = res
            except Exception as exc:
                self._record_failure(pname, exc)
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

    def generate_image(
        self,
        prompt: str,
        size: str = "1024x1024",
        on_status: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        t0 = time.monotonic()
        try:
            res = self.adot.generate_image(prompt, size=size, on_status=on_status)
            self._record_success("adot", int((time.monotonic() - t0) * 1000))
            return res
        except Exception as exc:
            # 로그인하지 않은 상태의 이미지·STT 실패가 채팅 순서까지 바꾸지 않도록 쿨다운은 걸지 않는다.
            self._record_failure("adot", exc, cooldown=False)
            raise

    def transcribe_audio(
        self,
        audio_bytes: bytes,
        filename: str = "audio.mp3",
        duration_ms: int = 0,
        report_type: str = "SUMMARY",
    ) -> Dict[str, Any]:
        t0 = time.monotonic()
        try:
            res = self.adot.transcribe_audio(
                audio_bytes,
                filename=filename,
                duration_ms=duration_ms,
                report_type=report_type,
            )
            self._record_success("adot", int((time.monotonic() - t0) * 1000))
            return res
        except Exception as exc:
            # 로그인하지 않은 상태의 이미지·STT 실패가 채팅 순서까지 바꾸지 않도록 쿨다운은 걸지 않는다.
            self._record_failure("adot", exc, cooldown=False)
            raise
