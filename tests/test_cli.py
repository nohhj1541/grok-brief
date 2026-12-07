"""Tests for the command line interface."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from grok_brief import cli
from grok_brief.fetch import FetchError, Page
from grok_brief.grok import Completion, GrokError
from grok_brief.models import Brief

COMPLETION = Completion(
    brief=Brief(tldr="Traffic fell 12%.", key_points=("Down 12%.",), tags=("news",)),
    parsed=True,
    model="grok-4.7",
    raw="{}",
    usage={"total_tokens": 10},
)


def run_main(argv, stdin_text: str = ""):
    """Run ``main`` with captured output and a fake stdin."""
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(cli, "apply_env_file", return_value=[]), mock.patch.object(
        sys, "stdin", io.StringIO(stdin_text)
    ):
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class DryRunTests(unittest.TestCase):
    def test_stdin_dry_run_needs_no_api_key(self):
        code, out, _ = run_main(["-", "--dry-run"], "# Notes\n\nBody text here.")

        self.assertEqual(code, 0)
        self.assertIn("DRY RUN", out)
        self.assertIn("Body text here.", out)
        self.assertIn("POST https://api.x.ai/v1/chat/completions", out)
        self.assertIn("# Notes", out)

    def test_dry_run_does_not_call_the_api(self):
        with mock.patch.object(cli, "summarize") as summarize_mock:
            code, _, _ = run_main(["--text", "Some words.", "--dry-run"])
        self.assertEqual(code, 0)
        summarize_mock.assert_not_called()

    def test_dry_run_reports_truncation(self):
        code, out, _ = run_main(["--text", "a" * 500, "--dry-run", "--max-chars", "100"])
        self.assertEqual(code, 0)
        self.assertIn("cut at 100 characters", out)


class SummarizeTests(unittest.TestCase):
    def test_markdown_output(self):
        page = Page(url="https://example.com/a", content_type="text/html", body="<p>Story.</p>")
        with mock.patch.object(cli, "fetch_url", return_value=page), mock.patch.object(
            cli, "resolve_api_key", return_value="test-key"
        ), mock.patch.object(cli, "summarize", return_value=COMPLETION) as summarize_mock:
            code, out, _ = run_main(["https://example.com/a"])

        self.assertEqual(code, 0)
        self.assertIn("Traffic fell 12%.", out)
        self.assertIn("1. Down 12%.", out)
        self.assertIn("model `grok-4.7`", out)
        self.assertEqual(summarize_mock.call_args.kwargs["api_key"], "test-key")

    def test_json_output(self):
        with mock.patch.object(
            cli, "resolve_api_key", return_value="k"
        ), mock.patch.object(cli, "summarize", return_value=COMPLETION):
            code, out, _ = run_main(["--text", "Story.", "--format", "json"])

        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["brief"]["tldr"], "Traffic fell 12%.")
        self.assertEqual(payload["source"]["kind"], "text")

    def test_file_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.html"
            path.write_text("<title>From disk</title><p>Disk body.</p>", encoding="utf-8")
            with mock.patch.object(
                cli, "resolve_api_key", return_value="k"
            ), mock.patch.object(cli, "summarize", return_value=COMPLETION) as summarize_mock:
                code, out, _ = run_main([str(path)])

        self.assertEqual(code, 0)
        document = summarize_mock.call_args.args[0]
        self.assertEqual(document.kind, "file")
        self.assertEqual(document.title, "From disk")
        self.assertIn("# From disk", out)

    def test_out_option_writes_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "brief.md"
            with mock.patch.object(
                cli, "resolve_api_key", return_value="k"
            ), mock.patch.object(cli, "summarize", return_value=COMPLETION):
                code, out, err = run_main(["--text", "Story.", "-o", str(target)])

            self.assertEqual(code, 0)
            self.assertEqual(out, "")
            self.assertIn(str(target), err)
            self.assertIn("Traffic fell 12%.", target.read_text(encoding="utf-8"))

    def test_literal_text_source(self):
        with mock.patch.object(
            cli, "resolve_api_key", return_value="k"
        ), mock.patch.object(cli, "summarize", return_value=COMPLETION) as summarize_mock:
            code, _, _ = run_main(["A sentence passed on the command line."])

        self.assertEqual(code, 0)
        document = summarize_mock.call_args.args[0]
        self.assertEqual(document.kind, "text")
        self.assertIn("A sentence passed", document.text)


class ErrorTests(unittest.TestCase):
    def test_missing_api_key_exits_2(self):
        with mock.patch.object(cli, "resolve_api_key", return_value=None):
            code, out, err = run_main(["--text", "Story."])

        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("XAI_API_KEY", err)

    def test_empty_stdin_exits_2(self):
        code, _, err = run_main(["-"], "   \n")
        self.assertEqual(code, 2)
        self.assertIn("stdin was empty", err)

    def test_no_argument_on_a_terminal_exits_2(self):
        class Terminal:
            def isatty(self):
                return True

            def read(self):
                raise AssertionError("should not read stdin")

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "apply_env_file", return_value=[]), mock.patch.object(
            sys, "stdin", Terminal()
        ):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main([])

        self.assertEqual(code, 2)
        self.assertIn("no input", err.getvalue())

    def test_fetch_failure_exits_1(self):
        with mock.patch.object(cli, "fetch_url", side_effect=FetchError("HTTP 404")):
            code, _, err = run_main(["https://example.com/missing"])

        self.assertEqual(code, 1)
        self.assertIn("HTTP 404", err)

    def test_api_failure_exits_1(self):
        with mock.patch.object(
            cli, "resolve_api_key", return_value="k"
        ), mock.patch.object(cli, "summarize", side_effect=GrokError("boom")):
            code, _, err = run_main(["--text", "Story."])

        self.assertEqual(code, 1)
        self.assertIn("boom", err)

    def test_bad_numeric_options_exit_2(self):
        code, _, err = run_main(["--text", "Story.", "--points", "0"])
        self.assertEqual(code, 2)
        self.assertIn("--points", err)

        code, _, err = run_main(["--text", "Story.", "--max-chars", "0"])
        self.assertEqual(code, 2)
        self.assertIn("--max-chars", err)

    def test_empty_source_text_exits_1(self):
        code, _, err = run_main(["--text", "   "])
        self.assertEqual(code, 1)
        self.assertIn("no readable text", err)


if __name__ == "__main__":
    unittest.main()
