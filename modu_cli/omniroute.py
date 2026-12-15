"""OmniRoute (localhost:20128) auto-detection and custom OpenAI-compatible provider registration."""

from __future__ import annotations

import json
import os
import shutil
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

DEFAULT_OMNIROUTE_URL = "http://127.0.0.1:20128"
DEFAULT_MODOO_BASE_URL = "http://127.0.0.1:8790/v1"
MODOO_ICON_URL = "https://hjun1052.github.io/modoorouter/assets/favicon-192x192.png"
MODOO_PREFIX = "modoorouter"


def _candidate_data_dirs() -> list[Path]:
    dirs: list[Path] = []
    env_dir = os.environ.get("DATA_DIR", "").strip()
    if env_dir:
        dirs.append(Path(env_dir).expanduser())
    home = Path.home()
    dirs.append(home / ".omniroute")
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if xdg:
        dirs.append(Path(xdg).expanduser() / "omniroute")
    if os.name == "nt":
        appdata = os.environ.get("APPDATA", "").strip()
        if appdata:
            dirs.append(Path(appdata) / "omniroute")
    return dirs


def _find_omniroute_data_dir() -> Optional[Path]:
    for d in _candidate_data_dirs():
        if d.is_dir() and ((d / "storage.sqlite").is_file() or (d / "db.json").is_file()):
            return d
    for d in _candidate_data_dirs():
        if d.is_dir():
            return d
    return None


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    token: Optional[str] = None,
    timeout: float = 3.5,
) -> tuple[int, Any]:
    headers = {"Accept": "application/json"}
    data_bytes = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(payload).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                return resp.status, {"raw": raw}
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                body = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                body = {"raw": raw}
            return e.code, body
        finally:
            try:
                e.close()
            except Exception:
                pass


def _is_modoorouter_node(node: Dict[str, Any], modoo_base_url: str) -> bool:
    prefix = str(node.get("prefix") or "").strip().lower()
    base = str(node.get("baseUrl") or "").strip().rstrip("/").lower()
    target = modoo_base_url.strip().rstrip("/").lower()
    node_id = str(node.get("id") or "").strip().lower()
    return (
        prefix == MODOO_PREFIX
        or node_id.endswith(f"-{MODOO_PREFIX}")
        or base == target
        or "127.0.0.1:8790" in base
        or "localhost:8790" in base
    )


def detect_omniroute(
    omniroute_url: Optional[str] = None,
    *,
    modoo_base_url: str = DEFAULT_MODOO_BASE_URL,
    token: Optional[str] = None,
) -> Dict[str, Any]:
    base_url = (omniroute_url or os.environ.get("OMNIROUTE_URL") or DEFAULT_OMNIROUTE_URL).rstrip("/")
    binary = shutil.which("omniroute")
    data_dir = _find_omniroute_data_dir()

    running = False
    registered = False
    node_id: Optional[str] = None
    auth_required = False

    try:
        status, body = _http_json(f"{base_url}/api/health", timeout=1.5)
        if status == 200 and isinstance(body, dict) and body.get("status") == "ok":
            running = True
    except Exception:
        running = False

    if running:
        try:
            st, body = _http_json(f"{base_url}/api/provider-nodes", token=token, timeout=2.5)
            if st in (401, 403):
                auth_required = True
            elif st == 200 and isinstance(body, dict):
                nodes = body.get("nodes") or []
                for n in nodes:
                    if isinstance(n, dict) and _is_modoorouter_node(n, modoo_base_url):
                        registered = True
                        node_id = str(n.get("id") or "")
                        break
        except Exception:
            pass

    installed = bool(binary or data_dir)
    return {
        "detected": bool(running or installed),
        "running": running,
        "installed": installed,
        "base_url": base_url,
        "binary": binary,
        "data_dir": str(data_dir) if data_dir else None,
        "registered": registered,
        "node_id": node_id,
        "auth_required": auth_required,
    }


def register_omniroute(
    omniroute_url: Optional[str] = None,
    *,
    modoo_base_url: str = DEFAULT_MODOO_BASE_URL,
    modoo_api_key: Optional[str] = None,
    token: Optional[str] = None,
) -> Dict[str, Any]:
    info = detect_omniroute(omniroute_url, modoo_base_url=modoo_base_url, token=token)
    base_url = info["base_url"]

    if not info["running"]:
        return {
            "ok": False,
            "reason": "not_running",
            "message": (
                f"OmniRoute가 {base_url}에서 실행 중이 아닙니다. "
                "먼저 `omniroute`를 실행한 뒤 `mor omniroute install`을 다시 실행해 주세요."
            ),
            "info": info,
        }

    node_id = info.get("node_id")
    created_node = False

    if not node_id:
        node_payload = {
            "type": "openai-compatible",
            "name": "ModooRouter (모두의 AI)",
            "prefix": MODOO_PREFIX,
            "apiType": "chat",
            "baseUrl": modoo_base_url.rstrip("/"),
            "iconUrl": MODOO_ICON_URL,
            "providerIdSuffix": MODOO_PREFIX,
        }
        st, body = _http_json(
            f"{base_url}/api/provider-nodes",
            method="POST",
            payload=node_payload,
            token=token,
            timeout=5.0,
        )
        if st in (401, 403):
            return {
                "ok": False,
                "reason": "auth_required",
                "message": (
                    "OmniRoute 관리 인증이 활성화되어 있습니다. "
                    "`mor omniroute install --token <OMNIROUTE_KEY>`로 실행하거나 "
                    f"대시보드({base_url}/dashboard/providers)에서 Base URL `{modoo_base_url}`을 직접 추가해 주세요."
                ),
                "info": info,
            }
        if st == 409:
            # Already exists under same id suffix — fetch it
            _, list_body = _http_json(f"{base_url}/api/provider-nodes", token=token, timeout=3.0)
            for n in (list_body.get("nodes") or []) if isinstance(list_body, dict) else []:
                if isinstance(n, dict) and _is_modoorouter_node(n, modoo_base_url):
                    node_id = str(n.get("id") or "")
                    break
        elif st in (200, 201) and isinstance(body, dict):
            node = body.get("node") or {}
            node_id = str(node.get("id") or "")
            created_node = True
        else:
            err_msg = body.get("error") if isinstance(body, dict) else str(body)
            return {
                "ok": False,
                "reason": "node_create_failed",
                "message": f"OmniRoute 프로바이더 노드 생성 실패 (HTTP {st}): {err_msg}",
                "info": info,
            }

    if not node_id:
        return {
            "ok": False,
            "reason": "missing_node_id",
            "message": "OmniRoute에서 ModooRouter 노드 ID를 확인하지 못했습니다.",
            "info": info,
        }

    # Create/upsert connection on that node
    conn_payload = {
        "provider": node_id,
        "name": "ModooRouter Local (무료 3사)",
        "apiKey": (modoo_api_key or "").strip() or "modoorouter-local",
        "defaultModel": "mor/auto",
        "allowOverwrite": True,
    }
    st2, body2 = _http_json(
        f"{base_url}/api/providers",
        method="POST",
        payload=conn_payload,
        token=token,
        timeout=5.0,
    )
    if st2 in (401, 403):
        return {
            "ok": False,
            "reason": "auth_required",
            "message": (
                "노드는 생성되었지만 연결 등록에 OmniRoute 관리 토큰이 필요합니다. "
                "`mor omniroute install --token <OMNIROUTE_KEY>`를 실행해 주세요."
            ),
            "node_id": node_id,
        }
    if st2 not in (200, 201):
        err_msg = body2.get("error") if isinstance(body2, dict) else str(body2)
        return {
            "ok": False,
            "reason": "connection_create_failed",
            "message": f"OmniRoute 프로바이더 연결 등록 실패 (HTTP {st2}): {err_msg}",
            "node_id": node_id,
        }

    return {
        "ok": True,
        "created_node": created_node,
        "node_id": node_id,
        "prefix": MODOO_PREFIX,
        "omniroute_url": base_url,
        "modoo_base_url": modoo_base_url,
        "example_model": f"{MODOO_PREFIX}/mor/auto",
    }
