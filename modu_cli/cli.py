"""Unified CLI entrypoint for modu-ai-cli (`modu`): 에이닷올 · 이음큐브 · 톡톡박사."""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import traceback
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, List, Optional, Sequence

from . import __version__
from .cdp_auth import detect_chromium_browsers, fetch_cdp_cookies, launch_chromium_cdp, open_cdp_tab
from .mcp_server import ModuMCPServer, install_mcp_clients, mcp_clients_status, uninstall_mcp_clients
from .omniroute import DEFAULT_MODOO_BASE_URL, detect_omniroute, register_omniroute
from .providers import (
    DEFAULT_USER_CONFIG,
    MODEL_CATALOG,
    ModuAPIError,
    ProviderRouter,
    extract_cookie_from_curl,
    load_user_config,
    read_firefox_cookies,
    resolve_model_spec,
    save_user_config,
)
from .providers.eeum import OPTIMIZATION_MODES, TTS_VOICES
from .server import DEFAULT_HOST, DEFAULT_PORT, run_server
from .service import (
    STDERR_LOG,
    STDOUT_LOG,
    install_service,
    service_status,
    start_service,
    stop_service,
    uninstall_service,
)

TALKTALK_NOTICE = (
    "주의: 카카오 서비스 이용약관 제12조 2항 3호는 자동화 프로그램을 통한 기계적 접근을 이용 제한 사유로 정하고 있습니다. "
    "톡톡박사를 이 프로그램으로 호출하면 카카오 계정의 이용이 제한될 수 있습니다.\n"
    "톡톡박사는 기본 설정에서 자동 선택, race, council, compare에 포함되지 않습니다. "
    "포함하려면 `mor config set talktalk_in_auto true`를 실행해 주세요."
)

SUBCOMMANDS = {
    "chat",
    "compare",
    "race",
    "council",
    "models",
    "trend",
    "tts",
    "stt",
    "image",
    "schedules",
    "memories",
    "status",
    "doctor",
    "config",
    "key",
    "setup",
    "dashboard",
    "dash",
    "help",
    "update",
    "auth",
    "serve",
    "service",
    "mcp",
    "omniroute",
}

PROVIDER_LABELS = {
    "auto": "자동 (에이닷올 → 이음큐브 → 톡톡박사 폴백)",
    "adot": "SKT 에이닷올 (all.adot.ai · 무로그인)",
    "eeum": "다음 이음큐브 (eeumcube.daum.net · 무로그인 · 조사모드/TTS)",
    "talktalk": "카카오 톡톡박사 (ai4all.kakao.com · 카카오 쿠키 필요)",
}

_BANNER_LINES = (
    "  █▄ ▄█  ▄▀▀▄  █▀▀▄",
    "  █ ▀ █  █  █  █▄▄▀",
    "  ▀   ▀   ▀▀   ▀  ▀",
)


def _c(text: str, code: str, stream: Any = None) -> str:
    st = stream or sys.stdout
    if os.environ.get("NO_COLOR") or not hasattr(st, "isatty") or not st.isatty():
        return text
    return f"\033[{code}m{text}\033[0m"


def _render_banner(use_color: bool = True) -> List[str]:
    meta = (
        _c(f"   ModooRouter v{__version__}", "1", sys.stdout)
        + _c("  (모두라우터)", "2", sys.stdout),
        _c("   에이닷올 · 이음큐브 · 톡톡박사 통합 AI 라우터", "2", sys.stdout),
        _c("   /model · /models · /race · /compare · /tts · /help", "2", sys.stdout),
    )
    if not use_color:
        return [f"{ln}{m}" for ln, m in zip(_BANNER_LINES, meta)]
    # ModooRouter brand gradient: Sky -> Indigo -> Violet -> Rose -> Gold
    stops = [(56, 189, 248), (99, 102, 241), (168, 85, 247), (251, 113, 133), (250, 204, 21)]
    width = max(len(r) for r in _BANNER_LINES)
    out: List[str] = []
    for line, suffix in zip(_BANNER_LINES, meta):
        parts: List[str] = []
        for x, ch in enumerate(line):
            if ch == " ":
                parts.append(" ")
            else:
                t = (x / max(width - 1, 1)) * (len(stops) - 1)
                idx = min(int(t), len(stops) - 2)
                f = t - idx
                c0, c1 = stops[idx], stops[idx + 1]
                r = int(c0[0] + (c1[0] - c0[0]) * f)
                g = int(c0[1] + (c1[1] - c0[1]) * f)
                b = int(c0[2] + (c1[2] - c0[2]) * f)
                parts.append(f"\033[38;2;{r};{g};{b}m{ch}\033[0m")
        out.append("".join(parts) + suffix)
    return out


def _read_clipboard() -> str:
    if sys.platform == "darwin" and shutil.which("pbpaste"):
        return subprocess.check_output(["pbpaste"], text=True)
    if os.name == "nt":
        return subprocess.check_output(["powershell", "-NoProfile", "-Command", "Get-Clipboard"], text=True)
    for cmd in (["wl-paste"], ["xclip", "-selection", "clipboard", "-o"], ["xsel", "--clipboard", "--output"]):
        if shutil.which(cmd[0]):
            return subprocess.check_output(cmd, text=True)
    raise RuntimeError("클립보드 읽기 도구를 찾지 못했습니다.")


def _play_audio(path: Path) -> None:
    if sys.platform == "darwin" and shutil.which("afplay"):
        subprocess.run(["afplay", str(path)], check=False)
    elif shutil.which("ffplay"):
        subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)], check=False)


NATIVE_BINARY_EXTS = {".jpg", ".jpeg", ".png", ".pdf", ".doc", ".docx", ".hwp", ".hwpx"}


def _split_attachments(file_paths: Sequence[str]) -> tuple:
    text_files: List[str] = []
    binary_atts: List[dict] = []
    for raw in file_paths:
        p = Path(raw).expanduser()
        if not p.is_file():
            raise ModuAPIError(f"첨부 파일을 찾을 수 없습니다: {p}")
        if p.suffix.lower() in NATIVE_BINARY_EXTS:
            binary_atts.append({"path": str(p), "filename": p.name})
        else:
            text_files.append(str(p))
    return text_files, binary_atts


def _attach_files(prompt: str, file_paths: Sequence[str], system_prompt: Optional[str] = None) -> str:
    parts: List[str] = []
    if system_prompt and system_prompt.strip():
        parts.append(f"[시스템 지침]\n{system_prompt.strip()}")
    if prompt.strip():
        parts.append(prompt.strip())
    for raw in file_paths:
        p = Path(raw).expanduser()
        if not p.is_file():
            raise ModuAPIError(f"첨부 파일을 찾을 수 없습니다: {p}")
        data = p.read_bytes()
        if len(data) > 256 * 1024:
            text = data[: 256 * 1024].decode("utf-8", errors="replace") + "\n...(256KB 초과로 일부 생략)"
        else:
            text = data.decode("utf-8", errors="replace")
        parts.append(f"[첨부 파일: {p.name}]\n```\n{text}\n```")
    return "\n\n".join(parts)


def _run_turn(
    router: ProviderRouter,
    prompt: str,
    provider: str = "auto",
    conv_id: Optional[str] = None,
    mode: str = "auto",
    model: Optional[str] = None,
    fallback_order: Optional[Sequence[str]] = None,
    as_json: bool = False,
    show_progress: bool = True,
    attachments: Optional[List[dict]] = None,
) -> tuple:
    streamed = False

    def on_status(msg: str) -> None:
        if show_progress and not as_json and not streamed:
            print(_c(f"⋯ {msg}", "2", sys.stderr), file=sys.stderr, flush=True)

    def on_delta(chunk: str) -> None:
        nonlocal streamed
        if as_json:
            return
        streamed = True
        sys.stdout.write(chunk)
        sys.stdout.flush()

    res = router.chat(
        prompt,
        provider=provider,
        conversation_id=conv_id,
        mode=mode,
        model=model,
        fallback_order=fallback_order,
        on_delta=on_delta,
        on_status=on_status,
        attachments=attachments,
    )

    if as_json:
        print(
            json.dumps(
                {
                    "provider": res.provider,
                    "model": res.model,
                    "fallback_used": res.fallback_used,
                    "conversation_id": res.conversation_id,
                    "text": res.text,
                    "sources": res.sources,
                    "latency_ms": res.latency_ms,
                    "error": res.error,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return (1 if res.error else 0), res

    if not streamed and res.text:
        sys.stdout.write(res.text)
    if streamed or res.text:
        if not (res.text or "").endswith("\n"):
            sys.stdout.write("\n")
        sys.stdout.flush()
    if res.sources:
        print(_c("\n[참고 출처]", "1;36", sys.stdout))
        for i, s in enumerate(res.sources[:5], 1):
            print(f"  {i}. {s['title']} ({s['url']})")
    if show_progress:
        fb = " · fallback" if res.fallback_used else ""
        print(_c(f"[{res.provider}{fb} · {res.latency_ms/1000:.1f}s]", "2", sys.stderr), file=sys.stderr)
    return (1 if res.error else 0), res


def _pick_provider(current: str) -> str:
    keys = ["auto", "adot", "eeum", "talktalk"]
    print(_c(f"프로바이더 선택 (현재: {current})", "1;36", sys.stdout))
    for i, k in enumerate(keys, 1):
        mark = _c(" ◀ 현재", "32", sys.stdout) if k == current else ""
        print(f"  {i}. {k:9s} {PROVIDER_LABELS[k]}{mark}")
    try:
        ch = input(_c("번호/이름 입력 (Enter 취소): ", "2", sys.stdout)).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return current
    alias = {"1": "auto", "2": "adot", "3": "eeum", "4": "talktalk", "toktok": "talktalk", "에이닷": "adot", "이음": "eeum", "톡톡": "talktalk"}
    res = alias.get(ch, ch)
    if res in keys:
        print(_c(f"✓ 프로바이더 변경: {res}", "32", sys.stdout))
        return res
    return current


def _pick_mode(current: str) -> str:
    keys = list(OPTIMIZATION_MODES.keys())
    print(_c(f"이음큐브 조사모드 선택 (현재: {current})", "1;36", sys.stdout))
    for i, k in enumerate(keys, 1):
        mark = _c(" ◀ 현재", "32", sys.stdout) if k == current else ""
        print(f"  {i}. {k:9s} {OPTIMIZATION_MODES[k]}{mark}")
    try:
        ch = input(_c("번호/모드 입력 (Enter 취소): ", "2", sys.stdout)).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return current
    alias = {"1": "auto", "2": "speed", "3": "balanced", "4": "quality", "자동": "auto", "빠르게": "speed", "균형": "balanced", "깊게": "quality"}
    res = alias.get(ch, ch)
    if res in keys:
        print(_c(f"✓ 조사모드 변경: {res}", "32", sys.stdout))
        return res
    return current


def _resolve_continue_conv(router: ProviderRouter, provider: str) -> Tuple[str, Optional[str]]:
    """Find the most recent saved conversation_id for `-c/--continue`."""
    candidates = [provider] if provider != "auto" else ["adot", "eeum", "talktalk"]
    best_prov = provider
    best_cid: Optional[str] = None
    best_mtime = -1.0
    for pname in candidates:
        try:
            prov = router.get(pname)
            sp = getattr(prov, "state_path", None)
            if sp is None or not sp.is_file():
                continue
            data = json.loads(sp.read_text(encoding="utf-8", errors="replace"))
            cid = str(data.get("last_conversation_id") or "").strip()
            if not cid:
                continue
            mtime = sp.stat().st_mtime
            if mtime > best_mtime:
                best_mtime = mtime
                best_prov = pname
                best_cid = cid
        except Exception:
            continue
    return best_prov, best_cid


def _run_repl(
    router: ProviderRouter,
    provider: str = "auto",
    mode: str = "auto",
    model: Optional[str] = None,
    initial_conv_id: Optional[str] = None,
) -> int:
    use_color = not os.environ.get("NO_COLOR") and hasattr(sys.stdout, "isatty") and sys.stdout.isatty()
    print()
    for ln in _render_banner(use_color=use_color):
        print(ln)
    print()

    cur_prov = provider
    cur_mode = mode
    cur_model = model
    cur_sys = ""
    conv_ids: dict = {}
    if initial_conv_id and cur_prov != "auto":
        conv_ids[cur_prov] = initial_conv_id
        print(_c(f"이전 대화 이어서 진행: {cur_prov} ({initial_conv_id[:16]}...)", "36", sys.stdout))

    while True:
        label = cur_model or (f"{cur_prov}:{cur_mode}" if cur_prov == "eeum" and cur_mode != "auto" else cur_prov)
        badge = _c(f"[{label}]", "35", sys.stdout)
        try:
            line = input(f"{_c('mor', '1;34', sys.stdout)}{badge}{_c('> ', '1;34', sys.stdout)}").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        try:
            if not line:
                continue
            if line in ("/exit", "/quit", "/q"):
                return 0
            if line == "/help":
                print("  /model [id]                 오픈라우터식 모델 전환 (예: mor/auto, mor/auto:council, skt/adot-all, daum/eeumcube:quality)")
                print("  /models                     사용 가능한 모델 목록 및 상태 확인")
                print("  /p [auto|adot|eeum|talktalk] 프로바이더 전환 (인자 없으면 메뉴)")
                print("  /mode [auto|speed|balanced|quality]  이음큐브 조사모드 전환")
                print("  /race <질문>                가용 AI 동시 호출 후 가장 빠른 응답 즉시 채택")
                print("  /compare <질문>             여러 AI에 동시에 질문해 나란히 비교")
                print("  /sys [지침]                 시스템 프롬프트 설정 (인자 없으면 해제)")
                print("  /trend                      실시간 트렌드 키워드")
                print("  /tts <문장>                 NC 바르코 무료 한국어 TTS 재생")
                print("  /stats                      프로바이더 요청/지연/쿨다운 통계")
                print("  /new                        현재 대화 초기화")
                print("  /status                     3사 연결/인증 상태 확인")
                print("  /exit                       종료")
                continue
            if line == "/new":
                conv_ids.clear()
                print("새 대화를 시작합니다.")
                continue
            if line == "/models":
                _handle_models(router, [])
                continue
            if line == "/stats":
                print(json.dumps(router.stats(), ensure_ascii=False, indent=2))
                continue
            if line == "/model" or line.startswith("/model "):
                arg = line[6:].strip()
                if arg:
                    _, _, _, canon = resolve_model_spec(arg)
                    cur_model = canon
                    print(_c(f"✓ 모델 변경: {cur_model}", "32", sys.stdout))
                else:
                    _handle_models(router, [])
                continue
            if line == "/sys" or line.startswith("/sys "):
                cur_sys = line[4:].strip()
                print(_c(f"✓ 시스템 프롬프트 {'설정됨' if cur_sys else '해제됨'}", "32", sys.stdout))
                continue
            if line == "/p" or line == "/provider" or line.startswith("/p ") or line.startswith("/provider "):
                arg = line.split(None, 1)[1].strip().lower() if " " in line else ""
                if arg in ("auto", "adot", "eeum", "talktalk", "toktok"):
                    cur_prov = "talktalk" if arg == "toktok" else arg
                    cur_model = None
                    print(_c(f"✓ 프로바이더 변경: {cur_prov}", "32", sys.stdout))
                else:
                    cur_prov = _pick_provider(cur_prov)
                    cur_model = None
                continue
            if line == "/mode" or line.startswith("/mode "):
                arg = line[5:].strip().lower()
                if arg in OPTIMIZATION_MODES:
                    cur_mode = arg
                    print(_c(f"✓ 조사모드 변경: {cur_mode}", "32", sys.stdout))
                else:
                    cur_mode = _pick_mode(cur_mode)
                continue
            if line.startswith("/race "):
                q = line[6:].strip()
                if q:
                    _handle_race(router, [q])
                continue
            if line.startswith("/compare "):
                q = line[9:].strip()
                if q:
                    _handle_compare(router, [q])
                continue
            if line == "/trend":
                _handle_trend(router, [])
                continue
            if line == "/status":
                _handle_status(router, [])
                continue
            if line.startswith("/tts "):
                txt = line[5:].strip()
                if txt:
                    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
                        tmp = Path(tf.name)
                    try:
                        tmp.write_bytes(router.eeum.text_to_speech_bytes(txt))
                        _play_audio(tmp)
                    finally:
                        try:
                            tmp.unlink()
                        except OSError:
                            pass
                continue
            cmd = line.split(None, 1)[0]
            if re.match(r"^/[A-Za-z?]+$", cmd):  # path-like input such as /etc/passwd is still a question
                if cmd in ("/race", "/compare", "/tts"):
                    print(_c(f"{cmd} 명령 뒤에 내용을 입력해 주세요.", "33", sys.stdout))
                else:
                    print(_c(f"알 수 없는 명령입니다: {cmd}. 사용할 수 있는 명령은 /help에서 확인해 주세요.", "33", sys.stdout))
                continue
            full_q = f"[시스템 지침]\n{cur_sys}\n\n{line}" if cur_sys else line
            ckey = cur_model or cur_prov
            _, res = _run_turn(router, full_q, provider=cur_prov, conv_id=conv_ids.get(ckey), mode=cur_mode, model=cur_model)
            if res.conversation_id:
                conv_ids[ckey] = res.conversation_id
        except (ModuAPIError, OSError) as exc:
            print(_c(f"오류: {exc}", "31", sys.stderr), file=sys.stderr)
        except SystemExit:
            # argparse already printed the usage error; keep the REPL alive
            continue
        print()


def _handle_models(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor models", description="사용 가능한 오픈라우터식 모델 ID 목록")
    p.add_argument("--json", dest="as_json", action="store_true")
    ns = p.parse_args(rest)
    stats = router.stats()
    if ns.as_json:
        print(json.dumps({"models": MODEL_CATALOG, "stats": stats}, ensure_ascii=False, indent=2))
        return 0
    print(_c("모두의 AI 모델 카탈로그 (OpenRouter-style IDs)", "1;36", sys.stdout))
    for m in MODEL_CATALOG:
        prov = m["provider"]
        st = stats.get(prov) if prov in stats else None
        if st and st.get("cooldown_remaining_sec", 0) > 0:
            badge = _c(f"쿨다운({st['cooldown_remaining_sec']}s)", "33", sys.stdout)
        elif prov == "talktalk" and not router.talktalk.has_cookies():
            badge = _c("쿠키필요", "33", sys.stdout)
        else:
            badge = _c("준비됨", "32", sys.stdout)
        aliases = ", ".join(m.get("aliases", [])[:2])
        print(f"  {m['id']:24s} [{badge}]  {m['name']}  {_c(f'({aliases})', '2', sys.stdout)}")
    return 0


def _handle_race(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor race", description="가용 프로바이더 병렬 호출 후 가장 빠른 응답 채택")
    p.add_argument("prompt", nargs="+", help="질문")
    p.add_argument("-p", "--providers", help="쉼표로 구분된 프로바이더 목록 (예: adot,eeum)")
    p.add_argument("-m", "--mode", choices=list(OPTIMIZATION_MODES), default="speed")
    p.add_argument("--json", dest="as_json", action="store_true")
    ns = p.parse_args(rest)
    provs = [x.strip() for x in ns.providers.split(",") if x.strip()] if ns.providers else None
    res = router.race(" ".join(ns.prompt), providers=provs, mode=ns.mode)
    if ns.as_json:
        print(
            json.dumps(
                {
                    "winner": res.provider,
                    "latency_ms": res.latency_ms,
                    "text": res.text,
                    "sources": res.sources,
                    "attempts": res.attempts,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    print(res.text)
    print(_c(f"[race winner: {res.provider} · {res.latency_ms/1000:.1f}s]", "2", sys.stderr), file=sys.stderr)
    return 0


def _handle_council(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor council", description="3사 병렬 질문 후 교차검증·종합 (Mixture-of-Agents)")
    p.add_argument("prompt", nargs="+", help="질문")
    p.add_argument("-p", "--providers", help="쉼표로 구분된 프로바이더 목록 (예: adot,eeum,talktalk)")
    p.add_argument("-m", "--mode", choices=list(OPTIMIZATION_MODES), default="balanced")
    p.add_argument("--json", dest="as_json", action="store_true")
    ns = p.parse_args(rest)
    provs = [x.strip() for x in ns.providers.split(",") if x.strip()] if ns.providers else None

    if ns.as_json:
        res = router.council(" ".join(ns.prompt), providers=provs, mode=ns.mode)
        print(
            json.dumps(
                {
                    "model": res.model,
                    "synthesizer": res.provider,
                    "latency_ms": res.latency_ms,
                    "text": res.text,
                    "sources": res.sources,
                    "attempts": res.attempts,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    def on_status(msg: str) -> None:
        print(_c(f"▸ {msg}", "2", sys.stderr), file=sys.stderr, flush=True)

    streamed = False

    def on_delta(chunk: str) -> None:
        nonlocal streamed
        streamed = True
        sys.stdout.write(chunk)
        sys.stdout.flush()

    res = router.council(" ".join(ns.prompt), providers=provs, mode=ns.mode, on_delta=on_delta, on_status=on_status)
    if streamed:
        print()
    else:
        print(res.text)
    print(_c(f"[council synth: {res.provider} · {res.latency_ms/1000:.1f}s]", "2", sys.stderr), file=sys.stderr)
    return 0


def _handle_doctor(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor doctor", description="환경·세션·게이트웨이·MCP 종합 진단")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--json", dest="as_json", action="store_true")
    ns = p.parse_args(rest)

    report: dict = {
        "version": __version__,
        "python": sys.version.split()[0],
        "config_dir": str(router.config_dir),
        "user_config": load_user_config(router.config_dir),
        "providers": {},
        "gateway": {"url": f"http://127.0.0.1:{ns.port}/health", "reachable": False},
        "service": service_status(),
        "mcp": [{"client": lbl, "registered": reg, "path": pth} for lbl, reg, pth in mcp_clients_status()],
    }
    for name in ("adot", "eeum", "talktalk"):
        try:
            report["providers"][name] = router.get(name).status()
        except Exception as exc:
            report["providers"][name] = {"provider": name, "error": str(exc)}
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{ns.port}/health", timeout=2) as r:
            report["gateway"]["reachable"] = r.status == 200
    except Exception:
        pass

    if ns.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print(_c(f"modu-ai-cli v{__version__} 종합 진단 (doctor)", "1;36", sys.stdout))
    print(f"  Python      : {report['python']}")
    print(f"  설정 폴더   : {report['config_dir']}")
    print(f"  기본 모델   : {report['user_config']['default_model']}")
    print(f"  폴백 순서   : {' -> '.join(report['user_config']['fallback_order'])}")
    print(_c("\n[프로바이더 상태]", "1;36", sys.stdout))
    for name, st in report["providers"].items():
        if st.get("error"):
            txt = _c(f"오류 ({st['error']})", "31", sys.stdout)
        elif st.get("authenticated"):
            txt = _c("로그인됨 ✓", "32", sys.stdout)
        elif st.get("anonymous"):
            txt = _c("익명 세션 준비됨 ✓", "36", sys.stdout)
        else:
            txt = _c("미등록 (선택: mor auth talktalk import-curl --clipboard)", "33", sys.stdout)
        print(f"  {name:8s} : {txt}")
    print(_c("\n[게이트웨이 & 데몬 & MCP]", "1;36", sys.stdout))
    gw_ok = _c("실행 중 ✓", "32", sys.stdout) if report["gateway"]["reachable"] else _c("중지됨 (mor serve 또는 mor service install)", "33", sys.stdout)
    svc_ok = _c("실행 중 ✓", "32", sys.stdout) if report["service"]["running"] else _c("중지됨", "2", sys.stdout)
    print(f"  Gateway(:{ns.port}) : {gw_ok}")
    print(f"  Daemon         : {svc_ok} ({report['service']['backend']})")
    reg_clients = [m["client"] for m in report["mcp"] if m["registered"]]
    print(f"  MCP 등록       : {', '.join(reg_clients) if reg_clients else '없음 (mor mcp install)'}")
    return 0


def _handle_key(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor key", description="로컬 OpenAI 게이트웨이 API 키 관리 (선택 사항)")
    sub = p.add_subparsers(dest="key_cmd")
    sub.add_parser("show")
    sub.add_parser("create")
    sub.add_parser("clear")
    ns = p.parse_args(rest or ["show"])
    cmd = ns.key_cmd or "show"
    if cmd == "show":
        k = str(load_user_config(router.config_dir).get("api_key") or "")
        if k:
            print(f"현재 API 키: {k}")
        else:
            print("설정된 API 키가 없습니다. (로컬 127.0.0.1 무인증 모드 — 키 발급: `mor key create`)")
        return 0
    if cmd == "create":
        new_key = f"sk-modu-{secrets.token_urlsafe(24)}"
        save_user_config({"api_key": new_key}, router.config_dir)
        print(_c(f"✓ 새 API 키 생성 및 저장 완료: {new_key}", "32", sys.stdout))
        print("  게이트웨이를 재시작하면(`mor service stop && mor service start`) 적용됩니다.")
        return 0
    if cmd == "clear":
        save_user_config({"api_key": ""}, router.config_dir)
        print("✓ API 키를 제거했습니다. (로컬 127.0.0.1 무인증 모드)")
        return 0
    return 0


def _detect_cookie_browser() -> Optional[tuple]:
    """Detect an installed browser that allows local sqlite cookie import (Firefox or Zen)."""
    if sys.platform == "darwin":
        for label, app_name, app_path in (
            ("Zen", "Zen", Path("/Applications/Zen.app")),
            ("Zen Browser", "Zen Browser", Path("/Applications/Zen Browser.app")),
            ("Firefox", "Firefox", Path("/Applications/Firefox.app")),
        ):
            if app_path.exists():
                return (label, ["open", "-a", app_name])
    elif os.name == "nt":
        for label, exe in (
            ("Firefox", Path(r"C:\Program Files\Mozilla Firefox\firefox.exe")),
            ("Firefox", Path(r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe")),
        ):
            if exe.is_file():
                return (label, [str(exe)])
    else:
        for label, cmd in (("Zen", "zen-browser"), ("Firefox", "firefox")):
            found = shutil.which(cmd)
            if found:
                return (label, [found])
    return None


def _open_url_in_browser(url: str, browser_cmd: Optional[List[str]] = None) -> None:
    if browser_cmd:
        try:
            subprocess.Popen(browser_cmd + [url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except Exception:
            pass
    try:
        webbrowser.open(url)
    except Exception:
        pass


def _handle_setup(router: ProviderRouter, rest: List[str]) -> int:
    print(_c(f"\nModooRouter (모두라우터) v{__version__} 초기 설정 마법사", "1;36", sys.stdout))
    print(_c("※ 비공식 오픈소스 프로젝트입니다. 각 서비스 이용약관 범위 내 개인 개발·연구 용도로 사용해 주세요.\n", "2", sys.stdout))

    # 1. Sync standalone CLI cookies if present
    print(_c("[1/3] 기존 단독 CLI(adot-cli / eeumcube-cli) 쿠키 자동 확인", "1;34", sys.stdout))
    _sync_existing_cli_cookies(router)

    # 2. Detect all auto-import capable browsers (Chromium CDP + Firefox/Zen sqlite)
    chromiums = detect_chromium_browsers()
    ff = _detect_cookie_browser()
    choices: List[tuple] = [("cdp", lbl, exe) for lbl, exe in chromiums]
    if ff:
        choices.append(("firefox", ff[0], ff[1]))

    selected_mode = "manual"
    selected_label = ""
    selected_target: Any = None

    if choices:
        print(_c("\n[2/3] 쿠키 자동 추출 지원 브라우저가 감지되었습니다 ✓", "1;32", sys.stdout))
        for idx, (kind, lbl, _) in enumerate(choices, 1):
            tag = "Chromium CDP 전용창" if kind == "cdp" else "SQLite 직접 읽기"
            print(f"      {idx}. {lbl} ({tag})")
        print("      0. 수동 (Copy as cURL)")
        try:
            pick = input("      사용할 브라우저 번호 (Enter=1번): ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if pick == "0":
            selected_mode = "manual"
        else:
            idx = int(pick) - 1 if pick.isdigit() and 1 <= int(pick) <= len(choices) else 0
            selected_mode, selected_label, selected_target = choices[idx]
    else:
        print(_c("\n[2/3] 서비스별 로그인 쿠키 연동 (지원 브라우저 미감지 → Copy as cURL 방식)", "1;34", sys.stdout))

    cdp_proc = None
    cdp_port = 0
    cdp_profile = router.config_dir / "browser-profile"

    try:
        for pname, label in (
            ("adot", "SKT 에이닷올"),
            ("eeum", "다음 이음큐브 (익명 5회 한도 해제)"),
            ("talktalk", "카카오 톡톡박사"),
        ):
            url, domains, hint = _PROVIDER_LOGIN_INFO[pname]
            # EumCube login goes through Daum/Kakao SSO so include kakao.com cookies too
            eff_domains = domains + (("kakao.com",) if pname == "eeum" else ())
            prompt_msg = (
                f"\n  {label}({pname}) — [{selected_label} 열기=Enter / 건너뛰기=s]: "
                if selected_mode in ("cdp", "firefox")
                else f"\n  {label}({pname}) — [브라우저 열기=o / 건너뛰기=Enter]: "
            )
            try:
                ans = input(prompt_msg).strip().lower()
            except (EOFError, KeyboardInterrupt):
                print()
                break

            if selected_mode == "cdp":
                if ans in ("s", "skip", "n"):
                    continue
                if cdp_proc is None:
                    print(f"  {selected_label} 전용 창을 띄웁니다: {url}")
                    cdp_proc, cdp_port = launch_chromium_cdp(selected_target, cdp_profile, url)
                else:
                    print(f"  {selected_label} 새 탭으로 엽니다: {url}")
                    open_cdp_tab(cdp_port, url)
                try:
                    input(f"  {selected_label}에서 로그인을 완료한 뒤 Enter를 누르면 쿠키를 자동 추출합니다 (건너뛰기: Ctrl+C): ")
                except (EOFError, KeyboardInterrupt):
                    print()
                    continue
                cval = fetch_cdp_cookies(cdp_port, eff_domains)
                if cval:
                    router.get(pname).set_cookie_header(cval)
                    print(_c(f"  ✓ {selected_label} CDP에서 {pname} 쿠키 자동 저장 완료!", "32", sys.stdout))
                else:
                    print(_c(f"  {pname} 쿠키를 아직 찾지 못했습니다. (웹 대시보드 http://127.0.0.1:8790/ 에서도 등록 가능)", "33", sys.stdout))
            elif selected_mode == "firefox":
                if ans in ("s", "skip", "n"):
                    continue
                print(f"  {selected_label}에서 {label} 로그인 페이지를 엽니다: {url}")
                _open_url_in_browser(url, selected_target)
                try:
                    input(f"  {selected_label}에서 로그인을 완료한 뒤 Enter를 누르면 쿠키를 자동 추출합니다 (건너뛰기: Ctrl+C): ")
                except (EOFError, KeyboardInterrupt):
                    print()
                    continue
                cval = read_firefox_cookies(eff_domains)
                if cval:
                    router.get(pname).set_cookie_header(cval)
                    print(_c(f"  ✓ {selected_label}에서 {pname} 쿠키 자동 저장 완료!", "32", sys.stdout))
                else:
                    print(_c(f"  {selected_label} 프로필에서 {pname} 쿠키를 아직 찾지 못했습니다.", "33", sys.stdout))
            else:
                if ans != "o":
                    continue
                print(f"  브라우저를 엽니다: {url}")
                _open_url_in_browser(url, None)
                try:
                    input(f"  로그인 후 개발자도구 Network 탭({hint}) → Copy as cURL 복사 뒤 Enter (취소: Ctrl+C): ")
                    raw = _read_clipboard()
                    cval = extract_cookie_from_curl(raw)
                    if cval:
                        router.get(pname).set_cookie_header(cval)
                        print(_c(f"  ✓ {pname} 쿠키 저장 완료!", "32", sys.stdout))
                    else:
                        print(_c("  클립보드에서 쿠키를 찾지 못했습니다. 웹 대시보드(http://127.0.0.1:8790/)에서 붙여넣을 수 있습니다.", "33", sys.stdout))
                except Exception as exc:
                    print(_c(f"  건너뜀: {exc}", "33", sys.stdout))
    finally:
        if cdp_proc is not None:
            try:
                cdp_proc.terminate()
            except Exception:
                pass

    if router.talktalk.has_cookies():
        print(_c("\n" + TALKTALK_NOTICE, "33", sys.stdout))

    # 3. Quick next steps
    print(_c("\n[3/3] 준비 완료!", "1;32", sys.stdout))
    print("  • 바로 질문하기     : mor \"안녕하세요!\"")
    print("  • 웹 대시보드+API   : mor serve --port 8790  → http://127.0.0.1:8790/")
    print("  • 상시 백그라운드   : mor service install")
    print("  • MCP 원클릭 등록   : mor mcp install")
    return 0


def _handle_update(rest: List[str]) -> int:
    repo_dir = Path(__file__).resolve().parent.parent
    if not (repo_dir / ".git").exists():
        print("Git 설치 경로가 아닙니다. 최신 버전 설치: curl -fsSL https://raw.githubusercontent.com/hjun1052/modoorouter/main/scripts/install.sh | bash", file=sys.stderr)
        return 1
    print(f"ModooRouter 업데이트 확인 중... ({repo_dir})")
    proc = subprocess.run(["git", "-C", str(repo_dir), "pull", "--ff-only"], check=False)
    if proc.returncode != 0:
        print("업데이트 실패: 로컬 변경사항이 있거나 네트워크 오류입니다.", file=sys.stderr)
        return proc.returncode
    try:
        st = service_status()
        if st.get("running"):
            stop_service()
            start_service()
            print(_c("✓ 백그라운드 게이트웨이 데몬을 최신 버전으로 재시작했습니다.", "32", sys.stdout))
    except Exception:
        pass
    print(_c("✓ ModooRouter 업데이트 완료!", "32", sys.stdout))
    return 0


def _handle_dashboard(rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor dash", description="로컬 ModooRouter 웹 대시보드 열기")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    ns = p.parse_args(rest)
    url = f"http://127.0.0.1:{ns.port}/"
    print(f"ModooRouter 웹 대시보드를 엽니다: {url}")
    print("(서버가 꺼져 있다면 먼저 `mor serve` 또는 `mor service install`을 실행하세요.)")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    return 0


def _handle_config(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor config", description="기본 모델·폴백 순서·음성·타임아웃 설정 관리")
    sub = p.add_subparsers(dest="cfg_cmd")
    sub.add_parser("show")
    p_set = sub.add_parser("set")
    p_set.add_argument("key", choices=list(DEFAULT_USER_CONFIG.keys()))
    p_set.add_argument("value")
    sub.add_parser("reset")
    ns = p.parse_args(rest or ["show"])
    cmd = ns.cfg_cmd or "show"
    if cmd == "show":
        print(json.dumps(load_user_config(router.config_dir), ensure_ascii=False, indent=2))
        return 0
    if cmd == "reset":
        cfg = save_user_config(dict(DEFAULT_USER_CONFIG), router.config_dir)
        print("기본 설정으로 초기화했습니다.")
        print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return 0
    if cmd == "set":
        val: Any = ns.value
        if ns.key == "fallback_order":
            names = [x for x in ns.value.split(",") if x.strip()]
            if not names:
                print("fallback_order에는 프로바이더 이름을 하나 이상 쉼표로 구분해 입력해야 합니다.", file=sys.stderr)
                return 2
            try:
                val = list(dict.fromkeys(router.canonical_provider(x) for x in names))
            except ModuAPIError as exc:
                print(f"fallback_order를 저장하지 않았습니다. {exc}", file=sys.stderr)
                return 2
        elif ns.key == "timeout":
            try:
                val = max(10, int(ns.value))
            except ValueError:
                print(f"timeout은 초 단위 정수여야 하는데 '{ns.value}'를 받았습니다.", file=sys.stderr)
                return 2
        elif ns.key == "citation_style":
            val = ns.value.strip().lower()
            if val not in ("links", "strip", "raw"):
                print("citation_style은 links, strip, raw 중 하나여야 합니다.", file=sys.stderr)
                return 2
        elif ns.key == "talktalk_in_auto":
            low = ns.value.strip().lower()
            if low not in ("true", "false", "1", "0", "yes", "no", "on", "off"):
                print("talktalk_in_auto는 true 또는 false로 입력해야 합니다.", file=sys.stderr)
                return 2
            val = low in ("true", "1", "yes", "on")
            if val:
                print(_c(TALKTALK_NOTICE.split("\n")[0], "33", sys.stderr), file=sys.stderr)
        cfg = save_user_config({ns.key: val}, router.config_dir)
        print(f"설정 저장 완료: {ns.key} = {val}")
        print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return 0
    return 0


def _handle_compare(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor compare", description="에이닷올 · 이음큐브 · 톡톡박사 동시 질문 비교")
    p.add_argument("prompt", nargs="+", help="비교할 질문")
    p.add_argument("-p", "--providers", help="쉼표로 구분된 프로바이더 목록 (예: adot,eeum,talktalk)")
    p.add_argument("-m", "--mode", choices=list(OPTIMIZATION_MODES), default="auto")
    p.add_argument("--json", dest="as_json", action="store_true")
    ns = p.parse_args(rest)

    provs = [x.strip() for x in ns.providers.split(",") if x.strip()] if ns.providers else None
    results = router.compare(" ".join(ns.prompt), providers=provs, mode=ns.mode)
    if ns.as_json:
        print(
            json.dumps(
                [{"provider": r.provider, "latency_ms": r.latency_ms, "text": r.text, "error": r.error} for r in results],
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if any(not r.error for r in results) else 1
    for r in results:
        hdr = f"=== {r.provider.upper()} ({r.latency_ms / 1000:.1f}s) ==="
        print(_c(hdr, "1;36", sys.stdout))
        if r.error:
            print(_c(f"오류: {r.error}", "31", sys.stdout))
        else:
            print(r.text or "(빈 응답)")
        print()
    return 0 if any(not r.error for r in results) else 1


def _handle_trend(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor trend", description="실시간 트렌드 키워드 (이음큐브 무로그인)")
    p.add_argument("--json", dest="as_json", action="store_true")
    ns = p.parse_args(rest)
    data = router.eeum.get_trends()
    if ns.as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print(_c("실시간 트렌드 키워드", "1;36", sys.stdout) + (f"  {_c(data.get('updated_at') or '', '2', sys.stdout)}"))
    for it in data.get("keywords") or []:
        st = f" [{it['status']}]" if it.get("status") else ""
        print(f"  {int(it['rank']):2d}. {it['keyword']}{_c(st, '33', sys.stdout)}")
    return 0


def _handle_tts(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor tts", description="NC 바르코 무료 한국어 TTS (이음큐브 무로그인)")
    p.add_argument("text", nargs="*", help="합성할 텍스트 (생략 시 stdin)")
    p.add_argument("-o", "--output", default="modu_tts.mp3")
    p.add_argument("-v", "--voice", default="mina", help=f"화자 ({', '.join(TTS_VOICES)})")
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--play", action="store_true")
    p.add_argument("--list-voices", action="store_true")
    ns = p.parse_args(rest)
    if ns.list_voices:
        for k, v in TTS_VOICES.items():
            print(f"  {k:10s}  {v['name']:10s}  {v['description']}")
        print(f"  {'nana_ai':10s}  {'나나 AI':10s}  카카오 뉴톤 Deep TTS (톡톡박사 로그인 필요)")
        return 0
    text = " ".join(ns.text).strip() or (sys.stdin.read().strip() if not sys.stdin.isatty() else "")
    if not text:
        print("합성할 텍스트를 입력하세요.", file=sys.stderr)
        return 1
    if ns.voice.lower() in ("nana_ai", "nana", "kakao", "talktalk"):
        mp3 = router.talktalk.text_to_speech_bytes(text, voice=ns.voice, speed=ns.speed)
    else:
        mp3 = router.eeum.text_to_speech_bytes(text, voice=ns.voice, speed=ns.speed)
    out = Path(ns.output).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(mp3)
    print(f"TTS 저장 완료: {out} ({len(mp3):,} bytes, voice={ns.voice})")
    if ns.play:
        _play_audio(out)
    return 0


def _handle_status(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor status", description="3사 프로바이더 연결 상태 확인")
    p.add_argument("--json", dest="as_json", action="store_true")
    ns = p.parse_args(rest)
    statuses = []
    for name in ("adot", "eeum", "talktalk"):
        try:
            statuses.append(router.get(name).status())
        except Exception as exc:
            statuses.append({"provider": name, "error": str(exc)})
    if ns.as_json:
        print(json.dumps(statuses, ensure_ascii=False, indent=2))
        return 0
    print(_c("모두의 AI 3사 연결 상태", "1;36", sys.stdout))
    for st in statuses:
        pname = st["provider"]
        if st.get("error"):
            state = _c(f"오류 ({st['error']})", "31", sys.stdout)
        elif st.get("authenticated"):
            state = _c("로그인됨 ✓", "32", sys.stdout)
        elif st.get("anonymous"):
            state = _c("익명 세션 준비됨 ✓ (무로그인)", "36", sys.stdout)
        else:
            state = _c("쿠키 미등록 (mor auth talktalk import-curl --clipboard)", "33", sys.stdout)
        print(f"  {pname:8s} : {state}")
    return 0


_PROVIDER_LOGIN_INFO = {
    "adot": (
        "https://all.adot.ai/",
        ("all.adot.ai", "adot.ai"),
        "/api/me",
    ),
    "eeum": (
        "https://logins.daum.net/accounts/loginform.do?url=https%3A%2F%2Feeumcube.daum.net%2Fmoai%3Fw%3Dai",
        ("eeumcube.daum.net", "daum.net"),
        "eeumcube.daum.net",
    ),
    "talktalk": (
        "https://ai4all.kakao.com/",
        ("ai4all.kakao.com", "kakao.com"),
        "/api/v1/users/me",
    ),
    "toktok": (
        "https://ai4all.kakao.com/",
        ("ai4all.kakao.com", "kakao.com"),
        "/api/v1/users/me",
    ),
}


def _sync_existing_cli_cookies(router: ProviderRouter) -> int:
    """Import already-saved cookies from standalone adot-cli and eeumcube-cli config directories."""
    base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")) if os.name == "nt" else Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    mapping = [
        ("adot", base / "adot-cli" / "cookies.txt"),
        ("eeum", base / "eeumcube-cli" / "cookies.txt"),
    ]
    synced = 0
    kept = 0
    for pname, src in mapping:
        if src.is_file():
            dest = router.get(pname).cookie_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_file():
                if dest.stat().st_mtime >= src.stat().st_mtime:
                    print(f"  [skip]   {pname}: 이미 더 최근 쿠키가 있어 덮어쓰지 않습니다 ({dest})")
                    kept += 1
                    continue
                shutil.copy2(dest, dest.with_name(dest.name + ".bak"))
            shutil.copy2(src, dest)
            try:
                os.chmod(dest, 0o600)
            except OSError:
                pass
            print(f"  [synced] {pname}: {src} -> {dest}")
            synced += 1
        else:
            print(f"  [skip]   {pname}: 기존 쿠키 파일 없음 ({src})")
    if synced == 0 and kept == 0:
        print("동기화할 기존 단독 CLI 쿠키를 찾지 못했습니다.")
    return 0


def _handle_auth(router: ProviderRouter, rest: List[str]) -> int:
    if rest and rest[0] == "sync":
        return _sync_existing_cli_cookies(router)

    p = argparse.ArgumentParser(prog="mor auth", description="프로바이더별 로그인/쿠키 관리 (adot · eeum · talktalk · sync)")
    p.add_argument("provider", choices=["adot", "eeum", "talktalk", "toktok"])
    p.add_argument(
        "action",
        choices=["status", "login", "set-cookie", "import-curl", "import-browser", "logout"],
        default="status",
        nargs="?",
    )
    p.add_argument("value", nargs="?")
    p.add_argument("--clipboard", action="store_true")
    ns = p.parse_args(rest)

    prov = router.get(ns.provider)
    if ns.action == "status":
        print(json.dumps(prov.status(), ensure_ascii=False, indent=2))
        return 0
    if ns.action == "login":
        url, _, hint = _PROVIDER_LOGIN_INFO[ns.provider]
        print(f"브라우저에서 {ns.provider} 로그인 페이지를 엽니다: {url}")
        print(f"로그인 후 개발자 도구(Network 탭 -> {hint} 요청 우클릭 -> Copy as cURL) 복사 뒤:")
        print(f"  mor auth {ns.provider} import-curl --clipboard")
        print(f"(Firefox/Zen 사용 시: mor auth {ns.provider} import-browser firefox)")
        try:
            webbrowser.open(url)
        except Exception:
            pass
        return 0
    if ns.action == "import-browser":
        browser = (ns.value or "firefox").strip().lower()
        if browser not in ("firefox", "zen"):
            print(
                f"'{browser}' 브라우저는 OS 키체인/App-Bound 암호화 때문에 외부 직접 읽기가 제한됩니다.\n"
                f"Copy as cURL 후 `mor auth {ns.provider} import-curl --clipboard`를 사용해 주세요.",
                file=sys.stderr,
            )
            return 1
        _, domains, _ = _PROVIDER_LOGIN_INFO[ns.provider]
        cookie_val = read_firefox_cookies(domains)
        if not cookie_val:
            print(f"Firefox/Zen 프로필에서 {ns.provider} 쿠키를 찾지 못했습니다.", file=sys.stderr)
            return 1
        prov.set_cookie_header(cookie_val)
        print(f"Firefox/Zen에서 {ns.provider} 쿠키를 가져와 저장했습니다.")
        if prov is router.talktalk:
            print(_c(TALKTALK_NOTICE, "33", sys.stdout))
        return 0
    if ns.action == "logout":
        prov.clear_session()
        print(f"{ns.provider} 쿠키를 초기화했습니다.")
        return 0
    raw = _read_clipboard() if ns.clipboard else (ns.value or (sys.stdin.read() if not sys.stdin.isatty() else input("쿠키/cURL 입력: ")))
    cookie_val = extract_cookie_from_curl(raw) if ns.action == "import-curl" else raw.strip()
    if not cookie_val:
        print("쿠키를 찾지 못했습니다.", file=sys.stderr)
        return 1
    prov.set_cookie_header(cookie_val)
    print(f"{ns.provider} 쿠키를 저장했습니다.")
    if prov is router.talktalk:
        print(_c(TALKTALK_NOTICE, "33", sys.stdout))
    return 0


def _handle_service(rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor service", description="백그라운드 상시 실행 관리 (launchd / systemd / schtasks)")
    sub = p.add_subparsers(dest="svc_cmd")
    p_in = sub.add_parser("install")
    p_in.add_argument("--host", default=DEFAULT_HOST)
    p_in.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_in.add_argument("--api-key", default=None)
    sub.add_parser("uninstall")
    sub.add_parser("start")
    sub.add_parser("stop")
    sub.add_parser("status")
    p_l = sub.add_parser("logs")
    p_l.add_argument("-n", "--lines", type=int, default=40)
    ns = p.parse_args(rest or ["status"])
    cmd = ns.svc_cmd or "status"
    modu_bin = Path(__file__).resolve().parent.parent / "bin" / "modu"
    try:
        if cmd == "install":
            cfg = install_service(modu_bin, host=ns.host, port=ns.port, api_key=ns.api_key)
            print(f"백그라운드 서비스 등록 및 시작 완료: {cfg}\n  - 엔드포인트: http://{ns.host}:{ns.port}/v1")
            return 0
        if cmd == "uninstall":
            print("제거 완료" if uninstall_service() else "등록된 서비스가 없습니다.")
            return 0
        if cmd == "start":
            start_service()
            print("서비스를 시작했습니다.")
            return 0
        if cmd == "stop":
            stop_service()
            print("서비스를 중지했습니다.")
            return 0
        if cmd == "status":
            st = service_status()
            print(f"플랫폼      : {st['backend']}\n라벨        : {st['label']}\n등록 여부   : {'등록됨' if st['installed'] else '미등록'}\n실행 상태   : {'실행 중' if st['running'] else '중지됨'}\n설정 경로   : {st['config_path']}")
            return 0
        if cmd == "logs":
            for label, path in [("stdout", STDOUT_LOG), ("stderr", STDERR_LOG)]:
                if path.exists():
                    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                    if lines:
                        print(_c(f"=== {label}: {path} ===", "1;36", sys.stdout))
                        print("\n".join(lines[-ns.lines :]))
            return 0
    except RuntimeError as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 1
    return 1


def _handle_mcp(rest: List[str]) -> int:
    if not rest:
        return ModuMCPServer().serve_stdio()
    p = argparse.ArgumentParser(prog="mor mcp")
    sub = p.add_subparsers(dest="mcp_cmd")
    p_in = sub.add_parser("install")
    p_in.add_argument("targets", nargs="*")
    p_un = sub.add_parser("uninstall")
    p_un.add_argument("targets", nargs="*")
    sub.add_parser("status")
    ns = p.parse_args(rest)
    if ns.mcp_cmd == "install":
        for label, status, detail in install_mcp_clients(ns.targets or None):
            print(f"  [{status}] {label}: {detail}")
        return 0
    if ns.mcp_cmd == "uninstall":
        for label, status, detail in uninstall_mcp_clients(ns.targets or None):
            print(f"  [{status}] {label}: {detail}")
        return 0
    if ns.mcp_cmd == "status":
        for label, reg, path in mcp_clients_status():
            print(f"  {label:16s} : {'등록됨' if reg else '미등록'}  ({path})")
        return 0
    return ModuMCPServer().serve_stdio()


def _handle_stt(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor stt", description="SKT 에이닷 노트 무료 한국어 음성인식(STT)")
    p.add_argument("audio_file", help="전사할 오디오 파일 경로 (mp3, wav, m4a 등)")
    p.add_argument("--json", dest="as_json", action="store_true")
    ns = p.parse_args(rest)
    ap = Path(ns.audio_file).expanduser()
    if not ap.is_file():
        print(f"오류: 오디오 파일을 찾을 수 없습니다: {ap}", file=sys.stderr)
        return 1
    if not ns.as_json:
        print(_c("  [adot] 에이닷 노트 무료 한국어 STT 전사 중...", "2", sys.stderr), file=sys.stderr, flush=True)
    res = router.transcribe_audio(ap.read_bytes(), filename=ap.name)
    if ns.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(res.get("text") or "")
    return 0


def _handle_schedules(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor schedules", description="카카오 톡톡박사 예약 브리핑 관리")
    p.add_argument("action", nargs="?", default="list", choices=["list", "pause", "resume", "run", "delete"])
    p.add_argument("schedule_id", nargs="?", default=None)
    ns = p.parse_args(rest)
    if ns.action == "list":
        print(json.dumps(router.talktalk.list_schedules(), ensure_ascii=False, indent=2))
        return 0
    if not ns.schedule_id:
        print("오류: schedule_id를 지정해 주세요.", file=sys.stderr)
        return 1
    out = getattr(router.talktalk, f"{ns.action}_schedule")(ns.schedule_id)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def _handle_memories(router: ProviderRouter, rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor memories", description="카카오 톡톡박사 장기 메모리 관리")
    p.add_argument("action", nargs="?", default="list", choices=["list", "set", "delete"])
    p.add_argument("memory_type", nargs="?", default=None)
    p.add_argument("value", nargs="?", default=None)
    ns = p.parse_args(rest)
    if ns.action == "list":
        print(json.dumps(router.talktalk.list_memories(), ensure_ascii=False, indent=2))
        return 0
    if not ns.memory_type:
        print("오류: memory_type을 지정해 주세요.", file=sys.stderr)
        return 1
    if ns.action == "set":
        val: Any = ns.value
        try:
            val = json.loads(ns.value) if ns.value is not None else ""
        except Exception:
            pass
        print(json.dumps(router.talktalk.save_memory(ns.memory_type, val), ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(router.talktalk.delete_memory(ns.memory_type), ensure_ascii=False, indent=2))
    return 0


def _handle_image(router: ProviderRouter, rest: List[str]) -> int:
    import base64

    p = argparse.ArgumentParser(prog="mor image")
    p.add_argument("prompt", nargs="+", help="생성할 이미지 설명")
    p.add_argument("-o", "--out", default="adot_image.png", help="저장 경로 (기본: adot_image.png)")
    p.add_argument("--size", default="1024x1024", help="이미지 크기 힌트 (기본: 1024x1024)")
    p.add_argument("--open", dest="open_file", action="store_true", help="생성 후 이미지 자동 열기")
    p.add_argument("--json", dest="as_json", action="store_true")
    ns = p.parse_args(rest)

    prompt = " ".join(ns.prompt).strip()
    if not ns.as_json:
        print(_c("  [adot] 에이닷올 이미지 생성 중...", "2", sys.stderr), file=sys.stderr, flush=True)
    res = router.generate_image(prompt, size=ns.size)
    imgs = res.get("images") or []
    saved: List[str] = []
    out_base = Path(ns.out)
    for idx, img in enumerate(imgs):
        raw = base64.b64decode(img["b64_json"])
        if len(imgs) == 1:
            target = out_base
        else:
            target = out_base.with_name(f"{out_base.stem}_{idx + 1}{out_base.suffix or '.png'}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        saved.append(str(target))
    if not saved:
        print("생성된 이미지가 없어서 저장하지 못했습니다.", file=sys.stderr)
    if ns.as_json:
        print(json.dumps({"provider": "adot", "saved": saved, "count": len(saved), "text": res.get("text", "")}, ensure_ascii=False, indent=2))
    else:
        for s in saved:
            print(f"✓ 이미지 저장 완료: {s}")
        if res.get("text"):
            print(_c(f"  {res['text'].strip()}", "2", sys.stdout))
    if ns.open_file and saved:
        if sys.platform == "darwin" and shutil.which("open"):
            subprocess.Popen(["open", saved[0]])
        elif sys.platform.startswith("linux") and shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", saved[0]])
        elif os.name == "nt":
            os.startfile(saved[0])  # type: ignore[attr-defined]
    return 0 if saved else 1


def _handle_omniroute(rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="mor omniroute")
    p.add_argument("action", nargs="?", default="status", choices=["status", "install"])
    p.add_argument("--url", default=None, help="OmniRoute 주소 (기본: http://127.0.0.1:20128)")
    p.add_argument("--modoo-url", default=DEFAULT_MODOO_BASE_URL, help="ModooRouter OpenAI Base URL")
    p.add_argument("--token", default=None, help="OmniRoute 관리 API 키/토큰 (인증 활성 시)")
    p.add_argument("--check-unregistered", action="store_true", help="OmniRoute 감지 및 미등록 시에만 0 반환")
    p.add_argument("--json", dest="as_json", action="store_true")
    ns = p.parse_args(rest)

    if ns.action == "status":
        info = detect_omniroute(ns.url, modoo_base_url=ns.modoo_url, token=ns.token)
        if ns.check_unregistered:
            return 0 if (info["detected"] and not info["registered"]) else 1
        if ns.as_json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 0
        if not info["detected"]:
            print("OmniRoute가 감지되지 않았습니다. (실행 중이 아니고 ~/.omniroute 도 없음)")
            return 0
        state = "실행 중" if info["running"] else "설치됨 (중지 상태)"
        reg = f"등록됨 ({info['node_id']})" if info["registered"] else "미등록"
        print(f"OmniRoute 상태 : {state} ({info['base_url']})")
        if info["data_dir"]:
            print(f"데이터 경로    : {info['data_dir']}")
        print(f"ModooRouter    : {reg}")
        if not info["registered"]:
            print("\n등록하려면: mor omniroute install")
        return 0

    cfg = load_user_config()
    local_key = str(cfg.get("api_key") or "").strip() or None
    res = register_omniroute(
        ns.url,
        modoo_base_url=ns.modoo_url,
        modoo_api_key=local_key,
        token=ns.token,
    )
    if ns.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    if not res.get("ok"):
        print(f"오류: {res.get('message')}", file=sys.stderr)
        return 1
    print(f"✓ OmniRoute({res['omniroute_url']})에 ModooRouter 등록 완료!")
    print(f"  - 노드 ID   : {res['node_id']}")
    print(f"  - 모델 예시 : {res['example_model']} (또는 modoorouter/mor/auto:council, modoorouter/adot-all)")
    print(f"  - 대시보드  : {res['omniroute_url']}/dashboard/providers")
    return 0


def _print_help() -> None:
    B = lambda s: _c(s, "1", sys.stdout)
    C = lambda s: _c(s, "36", sys.stdout)
    D = lambda s: _c(s, "2", sys.stdout)

    def _row(cmd: str, desc: str) -> str:
        return f"  {C(f'{cmd:<22}')} {desc}"

    lines = [
        f"{B(f'ModooRouter (mor) v{__version__}')} — 한국 무료 AI 3사 통합 라우터 {D('(에이닷올 · 이음큐브 · 톡톡박사)')}",
        "",
        B("사용법:"),
        "  " + C('mor "질문"') + "                  자동 폴백으로 바로 질문",
        "  " + C('mor [옵션] "질문"') + "           모델 · 파일 · 이어서 대화 지정",
        "  " + C("mor <명령어> [인자]") + "         서브커맨드 실행 " + D("(상세: mor <명령어> -h)"),
        "",
        B("대화 & 비교:"),
        _row("chat", "대화형 터미널 REPL 시작 (인자 없이 `mor`만 쳐도 실행)"),
        _row("compare", "3사(에이닷올·이음큐브·톡톡박사) 동시 병렬 비교"),
        _row("race", "가장 먼저 응답한 프로바이더 답변 채택"),
        _row("council", "3사 답변을 종합해 단일 결론 생성 (mor/auto:council)"),
        _row("trend", "다음 실시간 트렌드 키워드 조회"),
        "",
        B("음성 & 이미지:"),
        _row("tts", "무료 한국어 음성 합성 MP3 (NC 바르코 5종 · 카카오 뉴톤)"),
        _row("stt", "무료 한국어 음성→텍스트 전사 · 화자 분리 (에이닷올)"),
        _row("image", "무료 AI 이미지 생성 PNG (에이닷올)"),
        "",
        B("게이트웨이 & 연동:"),
        _row("serve", "OpenAI 호환 API 게이트웨이 + 웹 대시보드 실행 (:8790)"),
        _row("dash, dashboard", "웹 대시보드 브라우저로 열기"),
        _row("service", "백그라운드 상시 실행 관리 (install/start/stop/logs)"),
        _row("mcp", "Claude · Cursor · Antigravity MCP 서버 실행/자동 등록"),
        _row("omniroute", "OmniRoute 감지 및 자동 등록 (status/install)"),
        "",
        B("계정 & 관리:"),
        _row("setup", "브라우저 원클릭 로그인 마법사"),
        _row("auth", "프로바이더별 쿠키·로그인 관리 (adot/eeum/talktalk/sync)"),
        _row("models / status", "사용 가능한 모델 목록 / 3사 연결 상태 확인"),
        _row("doctor / config", "환경·세션 종합 진단 / 기본 모델·폴백 순서 설정"),
        _row("schedules / memories", "에이닷올 예약 작업 / 장기 메모리 관리"),
        _row("key / update", "로컬 API 키 관리 / 최신 버전 업데이트"),
        "",
        B("주요 옵션:"),
        _row("-M, --model ID", "모델 지정 (mor/auto, skt/adot-all, daum/eeumcube:quality)"),
        _row("-p, --provider NAME", "프로바이더 지정 (auto, adot, eeum, talktalk)"),
        _row("-m, --mode MODE", "이음큐브 조사모드 (auto, speed, balanced, quality)"),
        _row("-f, --file PATH", "로컬 파일 첨부 — 코드·PDF·HWP·HWPX·이미지 (반복 가능)"),
        _row("-c, --continue", "직전 대화를 이어서 진행"),
        _row("-s, --system TEXT", "시스템 프롬프트 지정"),
        _row("--fallback LIST", "커스텀 폴백 순서 (예: eeum,adot,talktalk)"),
        _row("--conv ID", "특정 대화/스레드 ID 지정"),
        _row("--json / --no-progress", "JSON 형식 출력 / 진행 스피너 숨김"),
        _row("-h, --help / -v", "도움말 / 버전 출력"),
        "",
        B("예시:"),
        f"  {D('$')} mor \"오늘 서울 날씨 어때?\"",
        f"  {D('$')} mor -c \"방금 내용 표로 정리해줘\"",
        f"  {D('$')} mor -f report.hwp \"핵심만 3줄 요약해줘\"",
        f"  {D('$')} mor tts \"안녕하세요\" -o hi.mp3 --play",
        f"  {D('$')} mor stt meeting.mp3",
        f"  {D('$')} mor dash",
    ]
    print("\n".join(lines))


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help", "help"):
        _print_help()
        return 0
    try:
        router = ProviderRouter()
        if args and args[0] in SUBCOMMANDS:
            sub, rest = args[0], args[1:]
            if sub == "compare":
                return _handle_compare(router, rest)
            if sub == "race":
                return _handle_race(router, rest)
            if sub == "council":
                return _handle_council(router, rest)
            if sub == "models":
                return _handle_models(router, rest)
            if sub == "trend":
                return _handle_trend(router, rest)
            if sub == "tts":
                return _handle_tts(router, rest)
            if sub == "stt":
                return _handle_stt(router, rest)
            if sub == "image":
                return _handle_image(router, rest)
            if sub == "schedules":
                return _handle_schedules(router, rest)
            if sub == "memories":
                return _handle_memories(router, rest)
            if sub == "status":
                return _handle_status(router, rest)
            if sub == "doctor":
                return _handle_doctor(router, rest)
            if sub == "config":
                return _handle_config(router, rest)
            if sub == "key":
                return _handle_key(router, rest)
            if sub == "setup":
                return _handle_setup(router, rest)
            if sub in ("dashboard", "dash"):
                return _handle_dashboard(rest)
            if sub == "update":
                return _handle_update(rest)
            if sub == "auth":
                return _handle_auth(router, rest)
            if sub == "serve":
                p = argparse.ArgumentParser(prog="mor serve")
                p.add_argument("--host", default=DEFAULT_HOST)
                p.add_argument("--port", type=int, default=DEFAULT_PORT)
                p.add_argument("--api-key", default=None)
                ns = p.parse_args(rest)
                return run_server(host=ns.host, port=ns.port, api_key=ns.api_key)
            if sub == "service":
                return _handle_service(rest)
            if sub == "mcp":
                return _handle_mcp(rest)
            if sub == "omniroute":
                return _handle_omniroute(rest)
            if sub == "chat":
                p = argparse.ArgumentParser(prog="mor chat")
                p.add_argument("-p", "--provider", choices=["auto", "adot", "eeum", "talktalk", "toktok"], default="auto")
                p.add_argument("-m", "--mode", choices=list(OPTIMIZATION_MODES), default="auto")
                p.add_argument("-M", "--model", default=None, help="오픈라우터식 모델 ID (예: skt/adot-all, daum/eeumcube:quality)")
                ns = p.parse_args(rest)
                return _run_repl(router, provider=ns.provider, mode=ns.mode, model=ns.model)

        parser = argparse.ArgumentParser(prog="mor", add_help=False)
        parser.add_argument("-h", "--help", action="store_true")
        parser.add_argument("-v", "--version", action="version", version=f"ModooRouter (mor) {__version__}")
        parser.add_argument("-M", "--model", default=None)
        parser.add_argument("-p", "--provider", choices=["auto", "adot", "eeum", "talktalk", "toktok"], default="auto")
        parser.add_argument("-m", "--mode", choices=list(OPTIMIZATION_MODES), default="auto")
        parser.add_argument("-f", "--file", dest="files", action="append", default=[])
        parser.add_argument("-s", "--system", default=None)
        parser.add_argument("--fallback", default=None)
        parser.add_argument("-c", "--continue", dest="continue_last", action="store_true")
        parser.add_argument("--conv", dest="conv_id")
        parser.add_argument("--no-progress", action="store_true")
        parser.add_argument("--json", dest="as_json", action="store_true")
        parser.add_argument("prompt", nargs="*")
        ns = parser.parse_args(args)
        if ns.help:
            _print_help()
            return 0

        stdin_txt = sys.stdin.read().strip() if not sys.stdin.isatty() else ""
        prompt_arg = " ".join(ns.prompt).strip()
        raw_prompt = f"{prompt_arg}\n\n{stdin_txt}".strip() if (prompt_arg and stdin_txt) else (prompt_arg or stdin_txt)

        if ns.continue_last and not ns.conv_id:
            res_prov, res_cid = _resolve_continue_conv(router, ns.provider)
            if res_cid:
                ns.conv_id = res_cid
                if ns.provider == "auto" and not ns.model:
                    ns.provider = res_prov

        if not raw_prompt and not ns.files:
            eff_model = ns.model or (router.user_config.get("default_model") if ns.provider == "auto" else None)
            return _run_repl(router, provider=ns.provider, mode=ns.mode, model=eff_model, initial_conv_id=ns.conv_id)

        text_files, binary_atts = _split_attachments(ns.files)
        full_prompt = _attach_files(raw_prompt, text_files, system_prompt=ns.system)
        fb_order = [x.strip() for x in ns.fallback.split(",") if x.strip()] if ns.fallback else None
        eff_model = ns.model or (router.user_config.get("default_model") if ns.provider == "auto" else None)

        code, _ = _run_turn(
            router,
            full_prompt,
            provider=ns.provider,
            conv_id=ns.conv_id,
            mode=ns.mode,
            model=eff_model,
            fallback_order=fb_order,
            as_json=ns.as_json,
            show_progress=not ns.no_progress,
            attachments=binary_atts or None,
        )
        return code
    except KeyboardInterrupt:
        return 130
    except (ModuAPIError, OSError, ValueError, EOFError) as exc:
        print(f"오류: {exc}", file=sys.stderr)
        if os.environ.get("MODU_DEBUG"):
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
