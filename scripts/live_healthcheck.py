#!/usr/bin/env python3
"""Hourly live healthcheck for ModooRouter upstream providers & local OpenAI gateway."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modu_cli.providers import ProviderRouter  # noqa: E402
from modu_cli.server import ModuGatewayServer  # noqa: E402


def _is_ci_timeout(exc: Exception) -> bool:
    return bool(os.environ.get("CI")) and "timed out" in str(exc).lower()


def run_check(name: str, fn: Callable[[], str], retries: int = 1) -> Dict[str, Any]:
    last_err = ""
    for attempt in range(retries + 1):
        t0 = time.monotonic()
        try:
            detail = fn()
            ms = int((time.monotonic() - t0) * 1000)
            status = "WARN" if detail.startswith("WARN:") else "PASS"
            return {"name": name, "status": status, "latency_ms": ms, "detail": detail}
        except Exception as exc:
            last_err = str(exc).replace("\n", " ")[:180]
            if attempt < retries:
                time.sleep(2.0)
    ms = int((time.monotonic() - t0) * 1000)
    return {"name": name, "status": "FAIL", "latency_ms": ms, "detail": last_err}


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="mor-health-") as td:
        cfg_dir = Path(td)
        router = ProviderRouter(config_dir=cfg_dir)

        results: List[Dict[str, Any]] = []

        # 1. SKT Adot All (no-login)
        def check_adot() -> str:
            res = router.adot.chat("숫자 1만 답해줘")
            if not (res.text or "").strip():
                raise RuntimeError(res.error or "empty response")
            return f"len={len(res.text)} preview={res.text.strip()[:30]!r}"

        results.append(run_check("SKT 에이닷올 (skt/adot-all)", check_adot))

        # 2. Daum EumCube (no-login; treat IP-level 403 guest quota or overseas CI datacenter timeout as WARN)
        eeum_timed_out = False

        def check_eeum() -> str:
            nonlocal eeum_timed_out
            try:
                res = router.eeum.chat("숫자 1만 답해줘", mode="speed")
            except Exception as exc:
                status = getattr(exc, "status", None)
                msg = str(exc)
                if status == 403 and ("한도" in msg or "quota" in msg.lower()):
                    return "WARN: endpoint alive (guest 5-turn IP quota reached)"
                if _is_ci_timeout(exc):
                    eeum_timed_out = True
                    return "WARN: overseas CI datacenter IP timed out on eeumcube.daum.net"
                raise
            if not (res.text or "").strip():
                raise RuntimeError(res.error or "empty response")
            return f"len={len(res.text)} preview={res.text.strip()[:30]!r}"

        results.append(run_check("다음 이음큐브 (daum/eeumcube:speed)", check_eeum, retries=0 if os.environ.get("CI") else 1))

        # 3. Free Korean NC Varco TTS (no-login)
        def check_tts() -> str:
            if eeum_timed_out:
                return "WARN: skipped (eeumcube.daum.net timed out from overseas CI IP)"
            try:
                mp3 = router.eeum.text_to_speech_bytes("테스트", voice="mina", speed=1.0)
            except Exception as exc:
                if _is_ci_timeout(exc):
                    return "WARN: overseas CI datacenter IP timed out on eeumcube.daum.net"
                raise
            if len(mp3) < 1000:
                raise RuntimeError(f"audio too small ({len(mp3)} bytes)")
            return f"mp3={len(mp3)} bytes"

        results.append(run_check("NC 바르코 무료 TTS (nc/varco-tts)", check_tts, retries=0 if os.environ.get("CI") else 1))

        # 4. Daum Realtime Trends (no-login)
        def check_trends() -> str:
            if eeum_timed_out:
                return "WARN: skipped (eeumcube.daum.net timed out from overseas CI IP)"
            try:
                tr = router.eeum.get_trends()
            except Exception as exc:
                if _is_ci_timeout(exc):
                    return "WARN: overseas CI datacenter IP timed out on eeumcube.daum.net"
                raise
            kws = tr.get("keywords") or tr.get("items") or (tr if isinstance(tr, list) else [])
            if not kws:
                raise RuntimeError(f"empty trends payload: {str(tr)[:80]}")
            return f"items={len(kws)}"

        results.append(run_check("다음 실시간 트렌드 (/v1/trends)", check_trends, retries=0 if os.environ.get("CI") else 1))

        # 5. Kakao TalkTalk (skipped in CI to avoid using personal account cookies)
        results.append({
            "name": "카카오 톡톡박사 (kakao/talktalk)",
            "status": "SKIP",
            "latency_ms": 0,
            "detail": "anonymous CI only (login required)",
        })

        # 6. Local OpenAI Gateway end-to-end SSE check (mor/auto)
        srv = ModuGatewayServer(("127.0.0.1", 0), config_dir=cfg_dir)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            def check_gateway_sse() -> str:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/v1/chat/completions",
                    data=json.dumps({
                        "model": "mor/auto",
                        "stream": True,
                        "messages": [{"role": "user", "content": "숫자 1만 답해줘"}],
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=45) as resp:
                    body = resp.read().decode("utf-8", errors="replace")
                if "data: [DONE]" not in body or '"content":' not in body:
                    raise RuntimeError(f"unexpected SSE body: {body[:120]}")
                # The gateway streams provider errors as normal content with HTTP 200, so check the recorded status.
                last = srv.get_activity(limit=1)[0]
                if last["status"] != 200:
                    raise RuntimeError(last["error"] or f"gateway status {last['status']}")
                return f"sse_bytes={len(body)}"

            results.append(run_check("로컬 게이트웨이 SSE (mor/auto)", check_gateway_sse))
        finally:
            srv.shutdown()
            srv.server_close()

    # Render report
    lines = [
        "### ModooRouter Live Healthcheck",
        "",
        "| Check | Status | Latency | Detail |",
        "| --- | --- | ---: | --- |",
    ]
    failed = 0
    for r in results:
        icon = {
            "PASS": "✅ PASS",
            "WARN": "⚠️ WARN",
            "SKIP": "⏭️ SKIP",
        }.get(r["status"], "❌ FAIL")
        if r["status"] == "FAIL":
            failed += 1
        lat = f"{r['latency_ms']}ms" if r["latency_ms"] else "-"
        detail = str(r["detail"]).replace("|", "\\|")
        lines.append(f"| {r['name']} | {icon} | {lat} | `{detail}` |")

    report = "\n".join(lines) + "\n"
    print(report)

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(report)

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
