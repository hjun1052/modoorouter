"""Regression tests: atomic MCP client config writes, API key kept out of service argv, single failure count."""

from __future__ import annotations

import json
import os
import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modu_cli import service
from modu_cli.mcp_server import install_mcp_clients, uninstall_mcp_clients
from modu_cli.providers import ChatResponse, ModuAPIError, ProviderRouter


class ReviewFixesTest(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "POSIX modes and symlinks")
    def test_mcp_install_replaces_config_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            real = Path(td) / "dotfiles" / "claude.json"
            real.parent.mkdir()
            real.write_text(json.dumps({"keep": 1, "mcpServers": {"other": {"command": "x"}}}), encoding="utf-8")
            os.chmod(real, 0o640)
            link = Path(td) / "claude.json"
            link.symlink_to(real)
            with mock.patch("modu_cli.mcp_server._client_paths", return_value={"claude-code": ("Claude Code", link)}):
                self.assertEqual(install_mcp_clients(["claude-code"])[0][1], "installed")
                data = json.loads(real.read_text(encoding="utf-8"))
                self.assertEqual(data["keep"], 1)
                self.assertEqual(set(data["mcpServers"]), {"other", "modu-ai"})
                self.assertTrue(link.is_symlink())
                self.assertEqual(real.stat().st_mode & 0o777, 0o640)
                self.assertEqual(uninstall_mcp_clients(["claude-code"])[0][1], "removed")
            self.assertEqual(sorted(p.name for p in real.parent.iterdir()), ["claude.json"])  # no temp files left

    def test_service_install_keeps_api_key_out_of_argv(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            plist = Path(td) / "svc.plist"
            ok = mock.Mock(returncode=0, stdout="", stderr="")
            with mock.patch.object(service.sys, "platform", "darwin"), mock.patch.object(
                service, "LOG_DIR", Path(td) / "logs"
            ), mock.patch.object(service, "_launchd_plist", return_value=plist), mock.patch.object(
                service.subprocess, "run", return_value=ok
            ), mock.patch.object(service.os, "getuid", create=True, return_value=501), mock.patch.object(
                service, "save_user_config"
            ) as save:
                service.install_service(Path(td) / "missing-bin", api_key="sk-modu-secret")
            save.assert_called_once_with({"api_key": "sk-modu-secret"})
            self.assertNotIn(b"sk-modu-secret", plist.read_bytes())
            self.assertNotIn("--api-key", plistlib.loads(plist.read_bytes())["ProgramArguments"])

    def test_empty_reply_after_stream_counts_one_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = ProviderRouter(config_dir=Path(td))

            def _partial_then_empty(prompt, conversation_id=None, mode="auto", on_delta=None, on_status=None):
                if on_delta:
                    on_delta("부분출력")
                return ChatResponse(provider="adot", text="")

            router.adot.chat = mock.MagicMock(side_effect=_partial_then_empty)
            router.eeum.chat = mock.MagicMock(return_value=ChatResponse(provider="eeum", text="이음답"))
            with self.assertRaises(ModuAPIError):
                router.chat("안녕", provider="auto", on_delta=lambda _c: None)
            router.eeum.chat.assert_not_called()
            st = router.stats()["adot"]
            self.assertEqual((st["requests"], st["failures"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
