"""Tests for the Grok API client (all HTTP is faked)."""

from __future__ import annotations

import io
import json
import unittest
from urllib.error import HTTPError, URLError
from unittest import mock

from grok_brief.grok import (
    API_URL,
    DEFAULT_MODEL,
    GrokError,
    MissingAPIKey,
    build_payload,
    build_user_prompt,
    parse_brief,
    resolve_api_key,
    summarize,
)
from grok_brief.models import Document
from tests.helpers import FakeResponse, chat_completion

DOCUMENT = Document(
    kind="url",
    ref="https://example.com/story",
    title="A Story",
    text="Grok builds things. The report says traffic fell 12% in March.",
)


class ApiKeyTests(unittest.TestCase):
    def test_xai_key_is_preferred(self):
        env = {"XAI_API_KEY": "xai-key", "GROK_API_KEY": "grok-key"}
        self.assertEqual(resolve_api_key(env), "xai-key")

    def test_grok_key_is_a_fallback(self):
        self.assertEqual(resolve_api_key({"GROK_API_KEY": "grok-key"}), "grok-key")

    def test_blank_values_are_ignored(self):
        self.assertIsNone(resolve_api_key({"XAI_API_KEY": "   "}))

    def test_missing_key(self):
        self.assertIsNone(resolve_api_key({}))


class PromptTests(unittest.TestCase):
    def test_payload_shape(self):
        payload = build_payload(DOCUMENT, model="grok-test", points=3)

        self.assertEqual(payload["model"], "grok-test")
        self.assertFalse(payload["stream"])
        self.assertEqual([m["role"] for m in payload["messages"]], ["system", "user"])
        user = payload["messages"][1]["content"]
        self.assertIn("traffic fell 12%", user)
        self.assertIn("A Story", user)
        self.assertIn("at most 3 items", user)

    def test_default_model_is_used(self):
        self.assertEqual(build_payload(DOCUMENT)["model"], DEFAULT_MODEL)

    def test_language_is_named(self):
        self.assertIn("in Korean", build_user_prompt(DOCUMENT, lang="ko"))
        self.assertIn("in Portuguese", build_user_prompt(DOCUMENT, lang="PT"))
        self.assertIn("the language of the document", build_user_prompt(DOCUMENT))

    def test_untitled_document(self):
        document = Document(kind="stdin", ref="<stdin>", title="", text="Body")
        self.assertIn("(untitled)", build_user_prompt(document))

    def test_no_api_key_in_payload(self):
        payload = build_payload(DOCUMENT)
        self.assertNotIn("Authorization", json.dumps(payload))


class ParseBriefTests(unittest.TestCase):
    def test_plain_json(self):
        raw = json.dumps(
            {
                "tldr": "Traffic fell.",
                "key_points": ["Down 12% in March.", "Two words."],
                "tags": ["Business", "#traffic"],
            }
        )
        brief, parsed = parse_brief(raw)

        self.assertTrue(parsed)
        self.assertEqual(brief.tldr, "Traffic fell.")
        self.assertEqual(brief.key_points, ("Down 12% in March.", "Two words."))
        self.assertEqual(brief.tags, ("business", "traffic"))

    def test_fenced_json(self):
        raw = '```json\n{"tldr": "Fine.", "key_points": [], "tags": []}\n```'
        brief, parsed = parse_brief(raw)
        self.assertTrue(parsed)
        self.assertEqual(brief.tldr, "Fine.")

    def test_json_wrapped_in_prose(self):
        raw = 'Sure! Here you go:\n{"tldr": "Wrapped.", "key_points": ["A."], "tags": ["x"]}\nHope it helps.'
        brief, parsed = parse_brief(raw)
        self.assertTrue(parsed)
        self.assertEqual(brief.tldr, "Wrapped.")

    def test_objects_inside_lists(self):
        raw = json.dumps(
            {"tldr": "T", "key_points": [{"point": "From object."}], "tags": [{"tag": "Obj"}]}
        )
        brief, parsed = parse_brief(raw)
        self.assertEqual(brief.key_points, ("From object.",))
        self.assertEqual(brief.tags, ("obj",))

    def test_non_json_answer_becomes_tldr(self):
        brief, parsed = parse_brief("  The article is short and says little.  ")
        self.assertFalse(parsed)
        self.assertEqual(brief.tldr, "The article is short and says little.")
        self.assertEqual(brief.key_points, ())

    def test_missing_fields_are_tolerated(self):
        brief, parsed = parse_brief("{}")
        self.assertTrue(parsed)
        self.assertTrue(brief.tldr)

    def test_first_point_becomes_tldr_when_missing(self):
        brief, _ = parse_brief(json.dumps({"key_points": ["Only point."]}))
        self.assertEqual(brief.tldr, "Only point.")
        self.assertEqual(brief.key_points, ())

    def test_points_are_capped(self):
        raw = json.dumps({"tldr": "T", "key_points": [f"Point {i}" for i in range(20)]})
        brief, _ = parse_brief(raw, max_points=5)
        self.assertEqual(len(brief.key_points), 5)


class SummarizeTests(unittest.TestCase):
    def test_request_is_sent_to_the_api(self):
        answer = json.dumps({"tldr": "Traffic fell 12%.", "key_points": ["Down."], "tags": ["news"]})
        seen = {}

        def fake_opener(request, timeout=None):
            seen["url"] = request.full_url
            seen["method"] = request.get_method()
            seen["headers"] = {k.lower(): v for k, v in request.headers.items()}
            seen["body"] = json.loads(request.data.decode("utf-8"))
            seen["timeout"] = timeout
            return FakeResponse(chat_completion(answer))

        completion = summarize(DOCUMENT, api_key="secret", timeout=7, opener=fake_opener)

        self.assertEqual(seen["url"], API_URL)
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["headers"]["authorization"], "Bearer secret")
        self.assertEqual(seen["headers"]["content-type"], "application/json")
        self.assertEqual(seen["body"]["model"], DEFAULT_MODEL)
        self.assertEqual(seen["timeout"], 7)
        self.assertEqual(completion.brief.tldr, "Traffic fell 12%.")
        self.assertTrue(completion.parsed)
        self.assertEqual(completion.usage["total_tokens"], 150)

    def test_key_can_come_from_the_environment(self):
        def fake_opener(request, timeout=None):
            return FakeResponse(chat_completion('{"tldr": "ok"}'))

        with mock.patch.dict("os.environ", {"XAI_API_KEY": "from-env"}, clear=False):
            completion = summarize(DOCUMENT, opener=fake_opener)

        self.assertEqual(completion.brief.tldr, "ok")

    def test_missing_key_raises(self):
        with mock.patch.dict("os.environ", {"XAI_API_KEY": "", "GROK_API_KEY": ""}):
            with self.assertRaises(MissingAPIKey):
                summarize(DOCUMENT)

    def test_unauthorized_error_mentions_the_key(self):
        def raising(request, timeout=None):
            raise HTTPError(
                API_URL,
                401,
                "Unauthorized",
                None,
                io.BytesIO(b'{"error": {"message": "Invalid API key"}}'),
            )

        with self.assertRaises(GrokError) as caught:
            summarize(DOCUMENT, api_key="bad", opener=raising)

        message = str(caught.exception)
        self.assertIn("401", message)
        self.assertIn("Invalid API key", message)
        self.assertIn("XAI_API_KEY", message)

    def test_bad_request_hint(self):
        def raising(request, timeout=None):
            raise HTTPError(API_URL, 400, "Bad Request", None, io.BytesIO(b'{"error": {"message": "Incorrect API key provided."}}'))

        with self.assertRaises(GrokError) as caught:
            summarize(DOCUMENT, api_key="bad", opener=raising)
        message = str(caught.exception)
        self.assertIn("Incorrect API key", message)
        self.assertIn("XAI_API_KEY", message)

    def test_rate_limit_hint(self):
        def raising(request, timeout=None):
            raise HTTPError(API_URL, 429, "Too Many Requests", None, io.BytesIO(b""))

        with self.assertRaises(GrokError) as caught:
            summarize(DOCUMENT, api_key="k", opener=raising)
        self.assertIn("rate limited", str(caught.exception))

    def test_network_error(self):
        def raising(request, timeout=None):
            raise URLError("connection refused")

        with self.assertRaises(GrokError) as caught:
            summarize(DOCUMENT, api_key="k", opener=raising)
        self.assertIn("could not reach", str(caught.exception))

    def test_response_without_choices(self):
        with self.assertRaises(GrokError):
            summarize(
                DOCUMENT,
                api_key="k",
                opener=lambda req, timeout=None: FakeResponse(b'{"id": "x"}'),
            )

    def test_empty_message(self):
        with self.assertRaises(GrokError):
            summarize(
                DOCUMENT,
                api_key="k",
                opener=lambda req, timeout=None: FakeResponse(chat_completion("   ")),
            )

    def test_non_json_response(self):
        with self.assertRaises(GrokError):
            summarize(
                DOCUMENT,
                api_key="k",
                opener=lambda req, timeout=None: FakeResponse(b"<html>oops</html>"),
            )


if __name__ == "__main__":
    unittest.main()
