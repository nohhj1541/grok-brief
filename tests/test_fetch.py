"""Tests for URL and file fetching (no network access)."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError

from grok_brief.fetch import FetchError, fetch_url, read_path
from tests.helpers import FakeResponse


class FetchUrlTests(unittest.TestCase):
    def test_returns_decoded_body_and_content_type(self):
        html = "<html><body><p>Hello</p></body></html>".encode("utf-8")
        seen = {}

        def fake_opener(request, timeout=None):
            seen["url"] = request.full_url
            seen["method"] = request.get_method()
            seen["headers"] = {k.lower(): v for k, v in request.headers.items()}
            seen["timeout"] = timeout
            return FakeResponse(html, {"Content-Type": "text/html; charset=utf-8"})

        page = fetch_url("https://example.com/a", timeout=5, opener=fake_opener)

        self.assertEqual(seen["url"], "https://example.com/a")
        self.assertEqual(seen["method"], "GET")
        self.assertIn("grok-brief", seen["headers"]["user-agent"])
        self.assertEqual(seen["timeout"], 5)
        self.assertIn("Hello", page.body)
        self.assertEqual(page.content_type, "text/html; charset=utf-8")
        self.assertFalse(page.truncated)
        self.assertEqual(page.url, "https://example.com/a")

    def test_charset_from_meta_tag(self):
        body = '<html><head><meta charset="iso-8859-1"></head><body>caf\xe9</body></html>'
        raw = body.encode("iso-8859-1")

        page = fetch_url(
            "https://example.com/latin", opener=lambda req, timeout=None: FakeResponse(raw)
        )

        self.assertIn("café", page.body)

    def test_undecodable_bytes_are_replaced_not_raised(self):
        page = fetch_url(
            "https://example.com/bin",
            opener=lambda req, timeout=None: FakeResponse(b"\xff\xfe\x00bad"),
        )
        self.assertIsInstance(page.body, str)

    def test_large_body_is_truncated(self):
        raw = b"x" * 5000
        page = fetch_url(
            "https://example.com/big",
            max_bytes=1000,
            opener=lambda req, timeout=None: FakeResponse(raw),
        )
        self.assertTrue(page.truncated)
        self.assertLessEqual(len(page.body), 1000)

    def test_rejects_non_http_schemes(self):
        with self.assertRaises(FetchError):
            fetch_url("ftp://example.com/file")

    def test_http_error_is_wrapped_with_detail(self):
        def raising(request, timeout=None):
            raise HTTPError(
                "https://example.com/missing",
                404,
                "Not Found",
                None,
                io.BytesIO(b"<html>nope</html>"),
            )

        with self.assertRaises(FetchError) as caught:
            fetch_url("https://example.com/missing", opener=raising)
        self.assertIn("404", str(caught.exception))
        self.assertIn("nope", str(caught.exception))

    def test_network_error_is_wrapped(self):
        def raising(request, timeout=None):
            raise URLError("name resolution failed")

        with self.assertRaises(FetchError) as caught:
            fetch_url("https://example.com", opener=raising)
        self.assertIn("could not reach", str(caught.exception))


class ReadPathTests(unittest.TestCase):
    def test_reads_html_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.html"
            path.write_text("<title>T</title><p>Body</p>", encoding="utf-8")

            page = read_path(path)

            self.assertEqual(page.content_type, "text/html")
            self.assertIn("Body", page.body)
            self.assertEqual(page.url, str(path))

    def test_reads_plain_text_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.md"
            path.write_text("# Title\n\nHello.", encoding="utf-8")

            page = read_path(path)

            self.assertEqual(page.content_type, "text/plain")
            self.assertIn("Hello.", page.body)

    def test_missing_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FetchError):
                read_path(Path(tmp) / "absent.txt")


if __name__ == "__main__":
    unittest.main()
