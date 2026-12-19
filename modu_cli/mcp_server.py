"""Unified stdio MCP server for Korean '모두의 AI' (에이닷올 · 이음큐브 · 톡톡박사)."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .providers import MODEL_CATALOG, ModuAPIError, ProviderRouter, atomic_write_text

MCP_PROTOCOL_VERSION = "2024-11-05"
AUDIO_EXTS = frozenset({".aac", ".flac", ".m4a", ".mp3", ".mp4", ".mpeg", ".mpga", ".oga", ".ogg", ".opus", ".wav", ".webm"})
IMAGE_EXTS = frozenset({".gif", ".jpeg", ".jpg", ".png", ".webp"})
MAX_AUDIO_BYTES = 60 * 1024 * 1024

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
                "output_path": {"type": "string", "description": "New .mp3 file path (existing files are not overwritten)"},
                "voice": {"type": "string", "enum": ["mina", "marceline", "leila", "lucas", "mathias"]},
                "speed": {"type": "number"},
            },
            "required": ["text", "output_path"],
        },
    },
    {
        "name": "modu_generate_image",
        "description": "로그인한 SKT 에이닷올로 무료 AI 이미지를 생성하고 로컬 파일로 저장합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "생성할 이미지 설명"},
                "output_path": {"type": "string", "description": "저장할 새 이미지 파일의 경로입니다(.png, .jpg, .jpeg, .webp, .gif). 이미 있는 파일은 덮어쓰지 않습니다."},
                "size": {"type": "string", "default": "1024x1024"},
            },
            "required": ["prompt", "output_path"],
        },
    },
    {
        "name": "modu_transcribe_audio",
        "description": "로그인한 SKT 에이닷 노트로 오디오 파일을 무료 한국어 음성인식(STT) 전사합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "audio_path": {"type": "string", "description": "전사할 로컬 오디오 파일의 경로입니다. mp3, m4a, wav 같은 오디오 확장자를 가진 60MB 이하의 파일만 받습니다."},
            },
            "required": ["audio_path"],
        },
    },
    {
        "name": "modu_manage_schedule",
        "description": "카카오 톡톡박사 예약 브리핑을 조회/생성/일시정지/재개/즉시실행/삭제합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "create", "pause", "resume", "run", "delete"]},
                "schedule_id": {"type": "string"},
                "payload": {"type": "object"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "modu_manage_memory",
        "description": "카카오 톡톡박사 장기 메모리를 조회/저장/삭제합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "save", "delete"]},
                "memory_type": {"type": "string"},
                "value": {},
            },
            "required": ["action"],
        },
    },
]


def _ok(req_id: Any, result: Any) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _new_output_path(raw: str, exts: frozenset) -> Path:
    """Tools only create new files with an expected extension; they never replace an existing file."""
    dest = Path(raw).expanduser()
    if dest.suffix.lower() not in exts:
        raise ValueError(f"'output_path' must end with one of: {', '.join(sorted(exts))}.")
    if os.path.lexists(dest):
        raise ValueError(f"'output_path' already exists: {dest}")
    return dest


def _write_new_file(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "xb") as fh:
        fh.write(data)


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
            dest = _new_output_path(out_path, frozenset({".mp3"}))
            voice = str(args.get("voice") or "mina")
            speed = float(args.get("speed") or 1.0)
            if voice.lower() in ("nana_ai", "nana", "kakao", "talktalk"):
                mp3 = self.router.talktalk.text_to_speech_bytes(text, voice=voice, speed=speed)
            else:
                mp3 = self.router.eeum.text_to_speech_bytes(text, voice=voice, speed=speed)
            _write_new_file(dest, mp3)
            return json.dumps({"saved_path": str(dest), "bytes": len(mp3), "voice": voice}, ensure_ascii=False, indent=2)
        if name == "modu_generate_image":
            import base64

            prompt = str(args.get("prompt") or "").strip()
            out_path = str(args.get("output_path") or "").strip()
            if not prompt or not out_path:
                raise ValueError("'prompt' and 'output_path' are required.")
            dest = _new_output_path(out_path, IMAGE_EXTS)
            res = self.router.generate_image(prompt, size=str(args.get("size") or "1024x1024"))
            img = (res.get("images") or [None])[0]
            if not img:
                raise ValueError("No image returned.")
            raw = base64.b64decode(img["b64_json"])
            _write_new_file(dest, raw)
            return json.dumps({"saved_path": str(dest), "bytes": len(raw), "provider": "adot", "text": res.get("text", "")}, ensure_ascii=False, indent=2)
        if name == "modu_transcribe_audio":
            # resolve() so the extension check applies to the real file behind a symlink.
            ap = Path(str(args.get("audio_path") or "")).expanduser().resolve()
            if ap.suffix.lower() not in AUDIO_EXTS:
                raise ValueError(f"'audio_path' must be an audio file ({', '.join(sorted(AUDIO_EXTS))}).")
            if not ap.is_file():
                raise ValueError(f"Audio file not found: {ap}")
            if ap.stat().st_size > MAX_AUDIO_BYTES:
                raise ValueError("Audio file is too large (max 60MB).")
            res = self.router.transcribe_audio(ap.read_bytes(), filename=ap.name)
            return json.dumps(res, ensure_ascii=False, indent=2)
        if name == "modu_manage_schedule":
            act = str(args.get("action") or "list").lower()
            sid = str(args.get("schedule_id") or "").strip()
            if act == "list":
                out_obj = self.router.talktalk.list_schedules()
            elif act == "create":
                out_obj = self.router.talktalk.create_schedule(args.get("payload") or {})
            elif act in ("pause", "resume", "run", "delete"):
                if not sid:
                    raise ValueError("'schedule_id' is required.")
                out_obj = getattr(self.router.talktalk, f"{act}_schedule")(sid)
            else:
                raise ValueError(f"Unknown schedule action: {act}")
            return json.dumps(out_obj, ensure_ascii=False, indent=2)
        if name == "modu_manage_memory":
            act = str(args.get("action") or "list").lower()
            mtype = str(args.get("memory_type") or "").strip()
            if act == "list":
                out_obj = self.router.talktalk.list_memories()
            elif act == "save":
                if not mtype:
                    raise ValueError("'memory_type' is required.")
                out_obj = self.router.talktalk.save_memory(mtype, args.get("value"))
            elif act == "delete":
                if not mtype:
                    raise ValueError("'memory_type' is required.")
                out_obj = self.router.talktalk.delete_memory(mtype)
            else:
                raise ValueError(f"Unknown memory action: {act}")
            return json.dumps(out_obj, ensure_ascii=False, indent=2)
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


def _write_client_config(path: Path, data: Dict[str, Any]) -> None:
    """Replace another app's config in one step: a crash mid-write must not leave it truncated."""
    real = Path(os.path.realpath(path))  # keep a symlinked config (dotfiles) a symlink
    mode = real.stat().st_mode & 0o777 if real.exists() else 0o600
    atomic_write_text(real, json.dumps(data, ensure_ascii=False, indent=2) + "\n", mode=mode)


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
            _write_client_config(path, data)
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
                _write_client_config(path, data)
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
