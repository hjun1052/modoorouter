"""CLI stability regressions: provider aliases, race exit, REPL resilience, config validation, cookie sync, exit codes."""

from __future__ import annotations

import builtins
import contextlib
import io
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from modu_cli import cli
from modu_cli.providers import (
    ChatResponse,
    ModuAPIError,
    ProviderRouter,
    load_user_config,
    save_user_config,
)
from modu_cli.providers.adot import AdotProvider
from modu_cli.providers.eeum import EeumProvider
from modu_cli.providers.toktok import ToktokProvider
from modu_cli.server import ModuGatewayServer

ROOT = Path(__file__).resolve().parent.parent


def _ok(provider: str, text: str = "응답") -> ChatResponse:
    return ChatResponse(provider=provider, conversation_id="c-1", text=text, latency_ms=5)


class CliCase(unittest.TestCase):
    """Runs cli.main against a temporary MODU_CONFIG_DIR and fake providers. No live service is contacted."""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.cfg_dir = Path(self._td.name)
        patcher = mock.patch.dict(os.environ, {"MODU_CONFIG_DIR": self._td.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("MODU_DEBUG", None)
        stdin = mock.patch("sys.stdin", io.StringIO(""))
        stdin.start()
        self.addCleanup(stdin.stop)

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def fake_all(self, **chat_by_provider):
        """Patch provider classes' chat so main()'s own ProviderRouter() uses fakes."""
        stack = contextlib.ExitStack()
        mocks = {}
        for name, cls in (("adot", AdotProvider), ("eeum", EeumProvider), ("talktalk", ToktokProvider)):
            m = mock.MagicMock(side_effect=chat_by_provider.get(name) or (lambda *a, _n=name, **k: _ok(_n)))
            stack.enter_context(mock.patch.object(cls, "chat", m))
            mocks[name] = m
        self.addCleanup(stack.close)
        return mocks


class TestProviderAliases(CliCase):
    """CD-01: the `toktok` alias and unknown provider names must not crash with KeyError."""

    def test_chat_with_toktok_alias(self) -> None:
        mocks = self.fake_all()
        code, out, _ = self.run_main(["-p", "toktok", "--no-progress", "질문"])
        self.assertEqual(code, 0)
        self.assertIn("응답", out)
        self.assertEqual(mocks["talktalk"].call_count, 1)

    def test_race_with_toktok_alias(self) -> None:
        self.fake_all()
        code, out, _ = self.run_main(["race", "-p", "toktok", "질문"])
        self.assertEqual(code, 0)
        self.assertIn("응답", out)

    def test_compare_with_toktok_alias(self) -> None:
        self.fake_all()
        code, out, _ = self.run_main(["compare", "-p", "toktok,adot", "질문"])
        self.assertEqual(code, 0)
        self.assertIn("=== TALKTALK", out)
        self.assertIn("=== ADOT", out)

    def test_compare_unknown_provider_fails_before_calling_anyone(self) -> None:
        mocks = self.fake_all()
        code, out, err = self.run_main(["compare", "-p", "adot,foo", "질문"])
        self.assertEqual(code, 1)
        self.assertIn("foo", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(mocks["adot"].call_count, 0)

    def test_race_unknown_provider_is_a_one_line_error(self) -> None:
        mocks = self.fake_all()
        code, _, err = self.run_main(["race", "-p", "foo", "질문"])
        self.assertEqual(code, 1)
        self.assertIn("foo", err)
        self.assertEqual(sum(m.call_count for m in mocks.values()), 0)

    def test_record_helpers_accept_alias_and_reject_unknown(self) -> None:
        router = ProviderRouter(config_dir=self.cfg_dir)
        router._record_success("toktok", 10)
        self.assertEqual(router.stats()["talktalk"]["successes"], 1)
        with self.assertRaises(ModuAPIError):
            router._record_failure("foo", RuntimeError("x"))


class TestRaceThreads(CliCase):
    """CD-05: a losing race branch must not keep the interpreter alive."""

    def test_race_leaves_no_non_daemon_threads(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)

        def slow(*a, **k):
            release.wait(10)
            return _ok("eeum", "느림")

        router = ProviderRouter(config_dir=self.cfg_dir)
        with mock.patch.object(AdotProvider, "chat", return_value=_ok("adot", "빠름")), mock.patch.object(
            EeumProvider, "chat", side_effect=slow
        ):
            res = router.race("q", providers=["adot", "eeum"])
        self.assertEqual(res.provider, "adot")
        stray = [t for t in threading.enumerate() if t is not threading.main_thread() and not t.daemon and t.is_alive()]
        self.assertEqual(stray, [])

    def test_race_all_failed_raises(self) -> None:
        router = ProviderRouter(config_dir=self.cfg_dir)
        with mock.patch.object(AdotProvider, "chat", side_effect=ModuAPIError("a")), mock.patch.object(
            EeumProvider, "chat", return_value=ChatResponse(provider="eeum", text="", error="빈")
        ):
            with self.assertRaises(ModuAPIError):
                router.race("q", providers=["adot", "eeum"])
        self.assertEqual(router.stats()["adot"]["failures"], 1)
        self.assertEqual(router.stats()["eeum"]["failures"], 1)


class TestRepl(CliCase):
    """CD-06: one bad command must not end the whole REPL."""

    def run_repl(self, lines):
        router = ProviderRouter(config_dir=self.cfg_dir)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(builtins, "input", side_effect=list(lines)), contextlib.redirect_stdout(
            out
        ), contextlib.redirect_stderr(err):
            code = cli._run_repl(router)
        return router, code, out.getvalue(), err.getvalue()

    def test_argparse_error_does_not_end_repl(self) -> None:
        _, code, out, err = self.run_repl(["/race -x", "/help", "/exit"])
        self.assertEqual(code, 0)
        self.assertIn("/compare <질문>", out)  # /help ran after the failed /race
        self.assertIn("usage", err)

    def test_api_error_does_not_end_repl(self) -> None:
        with mock.patch.object(ProviderRouter, "race", side_effect=ModuAPIError("전부 실패")):
            _, code, out, err = self.run_repl(["/race 안녕", "/help", "/exit"])
        self.assertEqual(code, 0)
        self.assertIn("전부 실패", err)
        self.assertIn("/compare <질문>", out)

    def test_unknown_slash_command_is_not_sent_to_ai(self) -> None:
        mocks = self.fake_all()
        _, _, out, _ = self.run_repl(["/foo", "/race", "/exit"])
        self.assertIn("알 수 없는 명령입니다: /foo", out)
        self.assertIn("/race 명령 뒤에 내용을 입력해 주세요", out)
        self.assertEqual(sum(m.call_count for m in mocks.values()), 0)
    def test_path_like_input_is_still_sent_as_a_question(self) -> None:
        mocks = self.fake_all()
        _, _, out, _ = self.run_repl(["/etc/passwd 뭐야", "/exit"])
        self.assertNotIn("알 수 없는 명령입니다", out)
        self.assertEqual(sum(m.call_count for m in mocks.values()), 1)


class TestConfigValidation(CliCase):
    """CD-08, CD-09 and the talktalk_in_auto default."""

    def test_config_set_rejects_non_integer_timeout(self) -> None:
        code, _, err = self.run_main(["config", "set", "timeout", "abc"])
        self.assertEqual(code, 2)
        self.assertIn("abc", err)
        self.assertEqual(load_user_config(self.cfg_dir)["timeout"], 90)

    def test_config_set_validates_and_normalizes_fallback_order(self) -> None:
        code, _, err = self.run_main(["config", "set", "fallback_order", "toktok,foo"])
        self.assertEqual(code, 2)
        self.assertIn("foo", err)
        self.assertEqual(load_user_config(self.cfg_dir)["fallback_order"], ["adot", "eeum", "talktalk"])
        code, _, _ = self.run_main(["config", "set", "fallback_order", "Toktok,adot,talktalk"])
        self.assertEqual(code, 0)
        self.assertEqual(load_user_config(self.cfg_dir)["fallback_order"], ["talktalk", "adot"])

    def test_router_survives_garbage_timeout_in_config(self) -> None:
        (self.cfg_dir / "config.json").write_text(json.dumps({"timeout": "abc"}), encoding="utf-8")
        code, out, _ = self.run_main(["models", "--json"])
        self.assertEqual(code, 0)
        self.assertIn("models", out)

    def test_stats_configured_order_is_cleaned(self) -> None:
        (self.cfg_dir / "config.json").write_text(
            json.dumps({"fallback_order": ["toktok", "foo", "adot", "adot"]}), encoding="utf-8"
        )
        router = ProviderRouter(config_dir=self.cfg_dir)
        srv = ModuGatewayServer(("127.0.0.1", 0), api_key="k", router_factory=lambda: router)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.server_address[1]}/v1/stats", headers={"Authorization": "Bearer k"}
        )
        with urllib.request.urlopen(req) as r:
            data = json.loads(r.read())
        self.assertEqual(data["configured_order"], ["talktalk", "adot"])

    def test_citation_style_survives_reload_and_later_saves(self) -> None:
        save_user_config({"citation_style": "strip"}, self.cfg_dir)
        self.assertEqual(load_user_config(self.cfg_dir)["citation_style"], "strip")
        save_user_config({"fallback_order": ["eeum", "adot"]}, self.cfg_dir)
        self.assertEqual(load_user_config(self.cfg_dir)["citation_style"], "strip")
        self.assertEqual(load_user_config(Path(tempfile.mkdtemp()))["citation_style"], "links")

    def test_talktalk_stays_out_of_auto_until_opted_in(self) -> None:
        self.assertIs(load_user_config(self.cfg_dir)["talktalk_in_auto"], False)
        with mock.patch.object(ToktokProvider, "has_cookies", return_value=True):
            router = ProviderRouter(config_dir=self.cfg_dir)
            self.assertNotIn("talktalk", router._default_order())
            self.assertNotIn("talktalk", router._default_order(["talktalk", "adot"]))
            mocks = self.fake_all()
            router.compare("q")
            self.assertEqual(mocks["talktalk"].call_count, 0)
            # An explicit provider choice is not affected by the default.
            self.assertEqual(router.chat("q", provider="talktalk").provider, "talktalk")

            code, _, _ = self.run_main(["config", "set", "talktalk_in_auto", "true"])
            self.assertEqual(code, 0)
            self.assertIs(load_user_config(self.cfg_dir)["talktalk_in_auto"], True)
            router = ProviderRouter(config_dir=self.cfg_dir)
            self.assertEqual(router._default_order(), ["adot", "eeum", "talktalk"])
            router.compare("q")
            self.assertEqual(mocks["talktalk"].call_count, 2)

    def test_talktalk_in_auto_rejects_non_boolean(self) -> None:
        code, _, err = self.run_main(["config", "set", "talktalk_in_auto", "maybe"])
        self.assertEqual(code, 2)
        self.assertIn("true 또는 false", err)

class TestCookieSync(CliCase):
    """CD-10: `mor setup` must not overwrite a newer cookie file with an older one."""

    def setUp(self) -> None:
        super().setUp()
        xdg = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(xdg, ignore_errors=True))
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(xdg), "APPDATA": str(xdg)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.src = xdg / "adot-cli" / "cookies.txt"
        self.src.parent.mkdir(parents=True)
        self.src.write_text("old-src", encoding="utf-8")
        os.utime(self.src, (1_000_000, 1_000_000))
        self.router = ProviderRouter(config_dir=self.cfg_dir)
        self.dest = self.router.adot.cookie_path

    def sync(self) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli._sync_existing_cli_cookies(self.router)
        return out.getvalue()

    def test_copies_when_destination_is_missing(self) -> None:
        self.sync()
        self.assertEqual(self.dest.read_text(encoding="utf-8"), "old-src")

    def test_keeps_newer_destination(self) -> None:
        self.dest.parent.mkdir(parents=True, exist_ok=True)
        self.dest.write_text("fresh-login", encoding="utf-8")
        self.sync()
        self.assertEqual(self.dest.read_text(encoding="utf-8"), "fresh-login")
        self.assertFalse(self.dest.with_name(self.dest.name + ".bak").exists())

    def test_replaces_older_destination_and_keeps_backup(self) -> None:
        self.dest.parent.mkdir(parents=True, exist_ok=True)
        self.dest.write_text("stale", encoding="utf-8")
        os.utime(self.dest, (500_000, 500_000))
        self.sync()
        self.assertEqual(self.dest.read_text(encoding="utf-8"), "old-src")
        self.assertEqual(self.dest.with_name(self.dest.name + ".bak").read_text(encoding="utf-8"), "stale")

class TestLaunchers(unittest.TestCase):
    """CD-16: the Windows shim must start the launcher script, not the package file."""

    def test_modu_cmd_runs_the_launcher_script(self) -> None:
        text = (ROOT / "bin" / "modu.cmd").read_text(encoding="utf-8")
        self.assertIn('"%~dp0mor"', text)
        self.assertNotIn("__main__.py", text)

class TestExitCodes(CliCase):
    """CD-20: failures must be visible in the exit code, and expected errors must not print tracebacks."""

    def test_compare_fails_when_every_provider_fails(self) -> None:
        self.fake_all(
            adot=ModuAPIError("a"), eeum=ModuAPIError("e"), talktalk=ModuAPIError("t")
        )
        code, _, _ = self.run_main(["compare", "-p", "adot,eeum", "질문"])
        self.assertEqual(code, 1)

    def test_compare_succeeds_when_one_provider_answers(self) -> None:
        self.fake_all(adot=ModuAPIError("a"))
        code, _, _ = self.run_main(["compare", "-p", "adot,eeum", "질문"])
        self.assertEqual(code, 0)

    def test_image_with_zero_images_fails(self) -> None:
        with mock.patch.object(ProviderRouter, "generate_image", return_value={"images": []}):
            code, _, err = self.run_main(["image", "그림", "-o", str(self.cfg_dir / "x.png")])
        self.assertEqual(code, 1)
        self.assertIn("이미지가 없어서", err)

    def test_os_error_is_one_line_unless_debug(self) -> None:
        with mock.patch.object(ProviderRouter, "chat", side_effect=OSError("disk full")):
            code, _, err = self.run_main(["질문"])
            self.assertEqual(code, 1)
            self.assertIn("오류: disk full", err)
            self.assertNotIn("Traceback", err)
            with mock.patch.dict(os.environ, {"MODU_DEBUG": "1"}):
                code, _, err = self.run_main(["질문"])
            self.assertIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
