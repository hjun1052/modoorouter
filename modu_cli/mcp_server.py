"""Unified stdio MCP server for Korean '모두의 AI' (에이닷올 · 이음큐브 · 톡톡박사)."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .providers import MODEL_CATALOG, ModuAPIError, ProviderRouter

MCP_PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "modu_chat",
        "description": "Chat/search in Korean via unified '모두의 AI' providers with OpenRouter-style model routing (modu/auto, modu/auto:fast, modu/auto:deep, modu/auto:race, skt/adot-all, daum/eeumcube:quality, kakao/toktok).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Question or research query"},
                "model": {"type": "string", "description": "OpenRouter-style model ID (e.g. modu/auto, skt/adot-all, daum/eeumcube:quality, modu/auto:race)"},
                "models": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional ordered fallback list of model IDs",
                },
                "provider": {"type": "string", "enum": ["auto", "adot", "eeum", "talktalk", "toktok"], "description": "Legacy provider selector (default: auto)"},
                "mode": {"type": "string", "enum": ["auto", "speed", "balanced", "quality"], "description": "EumCube depth mode (default: auto)"},
                "conversation_id": {"type": "string", "description": "Optional conversation/thread ID"},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "modu_models",
        "description": "List all available OpenRouter-style Korean AI model IDs, capabilities, and live provider health/cooldown stats.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "modu_compare",
        "description": "Query multiple Korean '모두의 AI' providers in parallel and compare their answers and latency.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Question to ask all providers"},
                "providers": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["adot", "eeum", "talktalk", "toktok"]},
                    "description": "Optional subset of providers",
                },
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "modu_trend",
        "description": "Fetch live Korean realtime trending search keywords via Daum EumCube (no login required).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "modu_tts",
        "description": "Synthesize free Korean MP3 speech via NC Varco TTS (voices: mina, marceline, leila, lucas, mathias).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Korean text"},
                "output_path": {"type": "string", "description": "Destination .mp3 path"},
                "voice": {"type": "string", "enum": ["mina", "marceline", "leila", "lucas", "mathias"]},
                "speed": {"type": "number"},
            },
            "required": ["text", "output_path"],
        },
    },
]


def _ok(req_id: Any, result: Any) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


class ModuMCPServer:
    def __init__(self, router: Optional[ProviderRouter] = None) -> None:
        self.router = router or ProviderRouter()

    def handle_message(self, msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        req_id = msg.get("id")
        method = str(msg.get("method") or "")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if req_id is None and method.startswith("notifications/"):
            return None
        if method == "initialize":
            return _ok(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "modu-ai-cli", "version": __version__},
                },
            )
        if method == "ping":
            return _ok(req_id, {})
        if method == "tools/list":
            return _ok(req_id, {"tools": MCP_TOOLS})
        if method == "tools/call":
            name = str(params.get("name") or "")
            args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            try:
                out = self._dispatch(name, args)
                return _ok(req_id, {"content": [{"type": "text", "text": out}], "isError": False})
            except (ModuAPIError, ValueError) as exc:
                return _ok(req_id, {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True})
            except Exception as exc:
                return _ok(req_id, {"content": [{"type": "text", "text": f"Internal error: {exc}"}], "isError": True})
        if req_id is None:
            return None
        return _err(req_id, -32601, f"Method not found: {method}")

    def _dispatch(self, name: str, args: Dict[str, Any]) -> str:
        if name == "modu_chat":
            prompt = str(args.get("prompt") or "").strip()
            if not prompt:
                raise ValueError("'prompt' is required.")
            model_arg = str(args.get("model") or "").strip() or None
            models_arg = args.get("models") if isinstance(args.get("models"), list) else None
            res = self.router.chat(
                prompt,
                provider=str(args.get("provider") or "auto"),
                conversation_id=str(args.get("conversation_id") or "").strip() or None,
                mode=str(args.get("mode") or "auto"),
                model=model_arg,
                models=[str(m) for m in models_arg if isinstance(m, str)] if models_arg else None,
            )
            return json.dumps(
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
        if name == "modu_models":
            return json.dumps(
                {"models": MODEL_CATALOG, "stats": self.router.stats()},
                ensure_ascii=False,
                indent=2,
            )
        if name == "modu_compare":
            prompt = str(args.get("prompt") or "").strip()
            if not prompt:
                raise ValueError("'prompt' is required.")
            provs = args.get("providers") if isinstance(args.get("providers"), list) else None
            results = self.router.compare(prompt, providers=provs)
            return json.dumps(
                [
                    {"provider": r.provider, "latency_ms": r.latency_ms, "text": r.text, "error": r.error}
                    for r in results
                ],
                ensure_ascii=False,
                indent=2,
            )
        if name == "modu_trend":
            return json.dumps(self.router.eeum.get_trends(), ensure_ascii=False, indent=2)
        if name == "modu_tts":
            text = str(args.get("text") or "").strip()
            out_path = str(args.get("output_path") or "").strip()
            if not text or not out_path:
                raise ValueError("'text' and 'output_path' are required.")
            voice = str(args.get("voice") or "mina")
            speed = float(args.get("speed") or 1.0)
            mp3 = self.router.eeum.text_to_speech_bytes(text, voice=voice, speed=speed)
            dest = Path(out_path).expanduser()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(mp3)
            return json.dumps({"saved_path": str(dest), "bytes": len(mp3), "voice": voice}, ensure_ascii=False, indent=2)
        raise ValueError(f"Unknown tool: {name}")

    def serve_stdio(self, in_stream: Any = None, out_stream: Any = None) -> int:
        reader = in_stream or sys.stdin
        writer = out_stream or sys.stdout
        if in_stream is None and hasattr(sys.stdin, "isatty") and sys.stdin.isatty():
            print("modu-ai-cli 통합 MCP 서버 (stdio)가 JSON-RPC 입력을 대기 중입니다. (종료: Ctrl+C)", file=sys.stderr, flush=True)
        try:
            for raw in reader:
                line = raw.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError as exc:
                    writer.write(json.dumps(_err(None, -32700, f"Parse error: {exc}")) + "\n")
                    writer.flush()
                    continue
                if isinstance(msg, dict):
                    resp = self.handle_message(msg)
                    if resp is not None:
                        writer.write(json.dumps(resp, ensure_ascii=False) + "\n")
                        writer.flush()
        except KeyboardInterrupt:
            pass
        return 0


def _client_paths() -> Dict[str, Tuple[str, Path]]:
    home = Path.home()
    if sys.platform == "darwin":
        claude_cfg = home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    elif os.name == "nt":
        claude_cfg = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming")) / "Claude" / "claude_desktop_config.json"
    else:
        claude_cfg = home / ".config" / "Claude" / "claude_desktop_config.json"
    return {
        "claude-desktop": ("Claude Desktop", claude_cfg),
        "cursor": ("Cursor", home / ".cursor" / "mcp.json"),
        "claude-code": ("Claude Code", home / ".claude.json"),
        "antigravity": ("Antigravity", home / ".gemini" / "antigravity" / "mcp_config.json"),
    }


def _resolve_cmd() -> Tuple[str, List[str]]:
    found = shutil.which("mor") or shutil.which("modu")
    return (found, ["mcp"]) if found else (sys.executable, ["-m", "modu_cli", "mcp"])


def install_mcp_clients(targets: Optional[List[str]] = None) -> List[Tuple[str, str, str]]:
    clients = _client_paths()
    cmd, args = _resolve_cmd()
    selected = targets or [k for k, (_, p) in clients.items() if p.exists() or p.parent.exists()]
    out: List[Tuple[str, str, str]] = []
    for k in selected:
        if k not in clients:
            out.append((k, "skipped", "지원하지 않는 클라이언트"))
            continue
        label, path = clients[k]
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            if not isinstance(data, dict):
                data = {}
            servers = data.setdefault("mcpServers", {})
            if not isinstance(servers, dict):
                servers = {}
                data["mcpServers"] = servers
            servers["modu-ai"] = {"command": cmd, "args": args}
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            out.append((label, "installed", str(path)))
        except Exception as exc:
            out.append((label, "error", str(exc)))
    return out


def uninstall_mcp_clients(targets: Optional[List[str]] = None) -> List[Tuple[str, str, str]]:
    clients = _client_paths()
    out: List[Tuple[str, str, str]] = []
    for k in (targets or list(clients.keys())):
        if k not in clients:
            continue
        label, path = clients[k]
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("mcpServers"), dict) and "modu-ai" in data["mcpServers"]:
                del data["mcpServers"]["modu-ai"]
                path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                out.append((label, "removed", str(path)))
        except Exception as exc:
            out.append((label, "error", str(exc)))
    return out


def mcp_clients_status() -> List[Tuple[str, bool, str]]:
    out: List[Tuple[str, bool, str]] = []
    for _, (label, path) in _client_paths().items():
        reg = False
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                reg = isinstance(data, dict) and isinstance(data.get("mcpServers"), dict) and "modu-ai" in data["mcpServers"]
            except Exception:
                pass
        out.append((label, reg, str(path)))
    return out
