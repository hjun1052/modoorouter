"""Cross-platform background daemon management for `mor serve` (launchd / systemd / schtasks)."""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from .providers import get_config_dir, save_user_config

SERVICE_LABEL = "com.modu-ai-cli.serve"
SYSTEMD_UNIT = "modu-ai-serve.service"
WIN_TASK_NAME = "ModuAiCliServe"

LOG_DIR = get_config_dir() / "logs"
STDOUT_LOG = LOG_DIR / "serve.log"
STDERR_LOG = LOG_DIR / "serve.stderr.log"


def _launchd_plist() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{SERVICE_LABEL}.plist"


def _systemd_unit() -> Path:
    return Path.home() / ".config" / "systemd" / "user" / SYSTEMD_UNIT


def _build_cmd(modu_bin: Path, host: str, port: int) -> list:
    # No API key here: the unit file is world-readable and argv shows up in `ps`. `serve` reads it from config.json (0600).
    return (
        [sys.executable, str(modu_bin), "serve", "--host", host, "--port", str(port)]
        if modu_bin.is_file()
        else [sys.executable, "-m", "modu_cli", "serve", "--host", host, "--port", str(port)]
    )


def install_service(modu_bin: Path, host: str = "127.0.0.1", port: int = 8790, api_key: Optional[str] = None) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if api_key:
        save_user_config({"api_key": api_key})
    cmd = _build_cmd(modu_bin, host, port)
    if sys.platform == "darwin":
        p = _launchd_plist()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("wb") as fh:
            plistlib.dump(
                {
                    "Label": SERVICE_LABEL,
                    "ProgramArguments": cmd,
                    "RunAtLoad": True,
                    "KeepAlive": True,
                    "StandardOutPath": str(STDOUT_LOG),
                    "StandardErrorPath": str(STDERR_LOG),
                    "EnvironmentVariables": {"PATH": os.environ.get("PATH", "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"), "PYTHONUNBUFFERED": "1"},
                },
                fh,
            )
        domain = f"gui/{os.getuid()}"
        subprocess.run(["launchctl", "bootout", domain, str(p)], check=False, capture_output=True)
        res = subprocess.run(["launchctl", "bootstrap", domain, str(p)], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"launchctl bootstrap 실패: {res.stderr.strip() or res.stdout.strip()}")
        return p
    if sys.platform.startswith("linux"):
        p = _systemd_unit()
        p.parent.mkdir(parents=True, exist_ok=True)
        exec_line = " ".join(f'"{x}"' if " " in x else x for x in cmd)
        p.write_text(
            f"[Unit]\nDescription=modu-ai-cli Unified OpenAI Gateway\nAfter=network-online.target\n\n"
            f"[Service]\nType=simple\nExecStart={exec_line}\nRestart=on-failure\nRestartSec=3\n"
            f"StandardOutput=append:{STDOUT_LOG}\nStandardError=append:{STDERR_LOG}\n\n"
            f"[Install]\nWantedBy=default.target\n",
            encoding="utf-8",
        )
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
        res = subprocess.run(["systemctl", "--user", "enable", "--now", SYSTEMD_UNIT], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"systemctl enable 실패: {res.stderr.strip()}")
        return p
    if os.name == "nt":
        exec_str = " ".join(f'"{x}"' for x in cmd)
        res = subprocess.run(["schtasks", "/Create", "/F", "/SC", "ONLOGON", "/TN", WIN_TASK_NAME, "/TR", exec_str], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"schtasks 등록 실패: {res.stderr.strip() or res.stdout.strip()}")
        subprocess.run(["schtasks", "/Run", "/TN", WIN_TASK_NAME], check=False)
        return Path(WIN_TASK_NAME)
    raise RuntimeError(f"지원하지 않는 플랫폼: {sys.platform}")


def start_service() -> None:
    if sys.platform == "darwin":
        p = _launchd_plist()
        if not p.is_file():
            raise RuntimeError("서비스가 미등록 상태입니다 (`mor service install` 먼저 실행).")
        domain = f"gui/{os.getuid()}"
        res = subprocess.run(["launchctl", "kickstart", "-k", f"{domain}/{SERVICE_LABEL}"], capture_output=True, text=True)
        if res.returncode != 0:
            res2 = subprocess.run(["launchctl", "bootstrap", domain, str(p)], capture_output=True, text=True)
            if res2.returncode != 0:
                raise RuntimeError(f"서비스 시작 실패: {res2.stderr.strip()}")
        return
    if sys.platform.startswith("linux"):
        res = subprocess.run(["systemctl", "--user", "restart", SYSTEMD_UNIT], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip())
        return
    if os.name == "nt":
        res = subprocess.run(["schtasks", "/Run", "/TN", WIN_TASK_NAME], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or res.stdout.strip())


def stop_service() -> None:
    if sys.platform == "darwin":
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(_launchd_plist())], check=False, capture_output=True)
    elif sys.platform.startswith("linux"):
        subprocess.run(["systemctl", "--user", "stop", SYSTEMD_UNIT], check=False)
    elif os.name == "nt":
        subprocess.run(["schtasks", "/End", "/TN", WIN_TASK_NAME], check=False)


def uninstall_service() -> bool:
    stop_service()
    if sys.platform == "darwin":
        p = _launchd_plist()
        if p.exists():
            p.unlink()
            return True
        return False
    if sys.platform.startswith("linux"):
        subprocess.run(["systemctl", "--user", "disable", SYSTEMD_UNIT], check=False)
        p = _systemd_unit()
        if p.exists():
            p.unlink()
            subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
            return True
        return False
    if os.name == "nt":
        return subprocess.run(["schtasks", "/Delete", "/F", "/TN", WIN_TASK_NAME], capture_output=True).returncode == 0
    return False


def service_status() -> Dict[str, Any]:
    if sys.platform == "darwin":
        p = _launchd_plist()
        installed = p.is_file()
        running = False
        pid: Optional[int] = None
        if installed:
            res = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{SERVICE_LABEL}"], capture_output=True, text=True)
            if res.returncode == 0:
                for ln in res.stdout.splitlines():
                    if ln.strip().startswith("pid = "):
                        try:
                            pid = int(ln.split("=", 1)[1].strip())
                            running = pid > 0
                        except ValueError:
                            pass
        return {"backend": "macOS launchd", "label": SERVICE_LABEL, "installed": installed, "running": running, "pid": pid, "config_path": str(p), "stdout_log": str(STDOUT_LOG)}
    if sys.platform.startswith("linux"):
        p = _systemd_unit()
        installed = p.is_file()
        running = installed and bool(shutil.which("systemctl")) and subprocess.run(["systemctl", "--user", "is-active", SYSTEMD_UNIT], capture_output=True, text=True).stdout.strip() == "active"
        return {"backend": "Linux systemd --user", "label": SYSTEMD_UNIT, "installed": installed, "running": running, "pid": None, "config_path": str(p), "stdout_log": str(STDOUT_LOG)}
    if os.name == "nt":
        res = subprocess.run(["schtasks", "/Query", "/TN", WIN_TASK_NAME, "/FO", "LIST"], capture_output=True, text=True)
        installed = res.returncode == 0
        running = installed and ("Running" in res.stdout or "실행 중" in res.stdout)
        return {"backend": "Windows Task Scheduler", "label": WIN_TASK_NAME, "installed": installed, "running": running, "pid": None, "config_path": WIN_TASK_NAME, "stdout_log": str(STDOUT_LOG)}
    return {"backend": sys.platform, "label": WIN_TASK_NAME, "installed": False, "running": False, "pid": None, "config_path": "", "stdout_log": str(STDOUT_LOG)}
