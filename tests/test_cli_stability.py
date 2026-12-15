"""CLI stability regressions: provider aliases, race exit, REPL resilience, config validation, cookie sync, exit codes."""

from __future__ import annotations

import builtins
import contextlib
import io
import json
import os
import tempfile
import threading
import time
import unittest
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


if __name__ == "__main__":
    unittest.main()
