"""Zero-dependency Chromium CDP (Chrome DevTools Protocol) auto-login and cookie extractor.

Supports all Chromium-based browsers across macOS, Windows, and Linux:
Chrome, Edge, Brave, Arc, Vivaldi, Naver Whale, Opera, Dia, Cra, Chromium.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_WS_MAGIC = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def detect_chromium_browsers() -> List[Tuple[str, str]]:
    """Return installed Chromium-based browsers as [(display_name, executable_path), ...]."""
    found: List[Tuple[str, str]] = []
    seen: set = set()

    def _add(label: str, path: str) -> None:
        if path and path not in seen and Path(path).is_file():
            seen.add(path)
            found.append((label, path))

    if sys.platform == "darwin":
        candidates = [
            ("Google Chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            ("Brave", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
            ("Microsoft Edge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            ("Arc", "/Applications/Arc.app/Contents/MacOS/Arc"),
            ("Cra", "/Applications/Cra.app/Contents/MacOS/Cra"),
            ("Vivaldi", "/Applications/Vivaldi.app/Contents/MacOS/Vivaldi"),
            ("Naver Whale", "/Applications/Whale.app/Contents/MacOS/Whale"),
            ("Dia", "/Applications/Dia.app/Contents/MacOS/Dia"),
            ("Opera", "/Applications/Opera.app/Contents/MacOS/Opera"),
            ("Chromium", "/Applications/Chromium.app/Contents/MacOS/Chromium"),
        ]
        for label, p in candidates:
            _add(label, p)
    elif os.name == "nt":
        roots = [
            Path(os.environ.get("PROGRAMFILES") or r"C:\Program Files"),
            Path(os.environ.get("PROGRAMFILES(X86)") or r"C:\Program Files (x86)"),
            Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")),
        ]
        rels = [
            ("Google Chrome", r"Google\Chrome\Application\chrome.exe"),
            ("Microsoft Edge", r"Microsoft\Edge\Application\msedge.exe"),
            ("Brave", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            ("Naver Whale", r"Naver\Naver Whale\Application\whale.exe"),
            ("Vivaldi", r"Vivaldi\Application\vivaldi.exe"),
            ("Opera", r"Programs\Opera\opera.exe"),
            ("Chromium", r"Chromium\Application\chrome.exe"),
        ]
        for label, rel in rels:
            for root in roots:
                _add(label, str(root / rel))
    else:
        cmds = [
            ("Google Chrome", "google-chrome"),
            ("Google Chrome", "google-chrome-stable"),
            ("Chromium", "chromium"),
            ("Chromium", "chromium-browser"),
            ("Brave", "brave-browser"),
            ("Microsoft Edge", "microsoft-edge"),
            ("Vivaldi", "vivaldi"),
            ("Naver Whale", "naver-whale-stable"),
        ]
        for label, cmd in cmds:
            exe = shutil.which(cmd)
            if exe:
                _add(label, exe)
    return found


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("WebSocket closed unexpectedly")
        buf.extend(chunk)
    return bytes(buf)


def encode_ws_text_frame(payload: str) -> bytes:
    """Encode a masked client-to-server RFC 6455 text frame."""
    data = payload.encode("utf-8")
    mask = os.urandom(4)
    length = len(data)
    header = bytearray([0x81])  # FIN=1, opcode=1 (text)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    return bytes(header) + masked


def _read_ws_frame(sock: socket.socket) -> Tuple[int, bytes]:
    b1, b2 = _recv_exact(sock, 2)
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    length = b2 & 0x7F
    if length == 126:
        length = struct.unpack("!H", _recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
    mask = _recv_exact(sock, 4) if masked else b""
    payload = _recv_exact(sock, length)
    if masked:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return opcode, payload


def cdp_ws_call(ws_url: str, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = 10.0) -> Dict[str, Any]:
    """Perform a single JSON-RPC call over a local Chromium CDP WebSocket (stdlib only)."""
    u = urllib.parse.urlparse(ws_url)
    host = u.hostname or "127.0.0.1"
    port = u.port or 80
    path = u.path + (f"?{u.query}" if u.query else "")
    key = base64.b64encode(os.urandom(16)).decode("ascii")

    sock = socket.create_connection((host, port), timeout=timeout)
    try:
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(req.encode("ascii"))
        resp_hdr = b""
        while b"\r\n\r\n" not in resp_hdr:
            chunk = sock.recv(4096)
            if not chunk:
                raise RuntimeError("CDP WebSocket handshake failed")
            resp_hdr += chunk
        if b"101" not in resp_hdr.split(b"\r\n", 1)[0]:
            raise RuntimeError(f"CDP WebSocket handshake rejected: {resp_hdr[:120]!r}")

        msg = json.dumps({"id": 1, "method": method, "params": params or {}})
        sock.sendall(encode_ws_text_frame(msg))

        fragments: List[bytes] = []
        while True:
            opcode, data = _read_ws_frame(sock)
            if opcode == 0x8:  # close
                break
            if opcode == 0x9:  # ping -> pong
                continue
            if opcode in (0x1, 0x0):
                fragments.append(data)
                try:
                    obj = json.loads(b"".join(fragments).decode("utf-8"))
                    fragments.clear()
                    if isinstance(obj, dict) and obj.get("id") == 1:
                        return obj
                except json.JSONDecodeError:
                    continue
        return {}
    finally:
        try:
            sock.close()
        except Exception:
            pass


def filter_cookies_for_domains(cookies: Sequence[Dict[str, Any]], domains: Tuple[str, ...]) -> str:
    """Filter CDP cookie dicts matching target domains and return a `Cookie:` header value."""
    norm_domains = tuple(d.lstrip(".").lower() for d in domains)
    pairs: Dict[str, str] = {}
    for c in cookies:
        if not isinstance(c, dict):
            continue
        dom = str(c.get("domain") or "").lstrip(".").lower()
        name = str(c.get("name") or "").strip()
        val = str(c.get("value") or "")
        if not name or not dom:
            continue
        if any(dom == d or dom.endswith("." + d) for d in norm_domains):
            pairs[name] = val
    return "; ".join(f"{k}={v}" for k, v in pairs.items())


def fetch_cdp_cookies(port: int, domains: Tuple[str, ...]) -> str:
    """Extract cookies for matching domains from a running CDP-enabled Chromium instance."""
    cookies: List[Dict[str, Any]] = []
    # 1. Try browser-level Storage.getCookies
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3) as r:
            ver = json.loads(r.read().decode("utf-8"))
        ws_url = ver.get("webSocketDebuggerUrl")
        if ws_url:
            res = cdp_ws_call(ws_url, "Storage.getCookies")
            got = (res.get("result") or {}).get("cookies")
            if isinstance(got, list):
                cookies.extend(got)
    except Exception:
        pass

    # 2. Fallback to page-level Network.getAllCookies
    if not cookies:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3) as r:
                targets = json.loads(r.read().decode("utf-8"))
            for t in targets if isinstance(targets, list) else []:
                if isinstance(t, dict) and t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                    res = cdp_ws_call(t["webSocketDebuggerUrl"], "Network.getAllCookies")
                    got = (res.get("result") or {}).get("cookies")
                    if isinstance(got, list):
                        cookies.extend(got)
                        break
        except Exception:
            pass

    return filter_cookies_for_domains(cookies, domains)


def open_cdp_tab(port: int, url: str) -> bool:
    """Open a new tab in an already-running CDP Chromium instance."""
    encoded = urllib.parse.quote(url, safe=":/?&=%")
    for method in ("PUT", "GET"):
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?{encoded}", method=method)
            with urllib.request.urlopen(req, timeout=3) as r:
                r.read()
            return True
        except Exception:
            continue
    return False


def is_cdp_alive(port: int, timeout: float = 1.0) -> bool:
    """Return True if a Chromium CDP endpoint responds on 127.0.0.1:<port>."""
    if not port:
        return False
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def launch_chromium_cdp(
    exe_path: str,
    profile_dir: Path,
    url: str,
    wait_sec: float = 10.0,
    port: Optional[int] = None,
) -> Tuple[subprocess.Popen, int]:
    """Launch a Chromium browser with a dedicated profile and remote debugging port."""
    actual_port = int(port) if port else _pick_free_port()
    profile_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        exe_path,
        f"--remote-debugging-port={actual_port}",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        url,
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + wait_sec
    while time.monotonic() < deadline:
        if is_cdp_alive(actual_port, timeout=1.0):
            return proc, actual_port
        time.sleep(0.25)
    return proc, actual_port
