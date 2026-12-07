"""Tests for markdown and JSON rendering."""

from __future__ import annotations

import json
import unittest

from grok_brief.models import Brief, BriefResult, Document
from grok_brief.render import to_json, to_markdown

DOCUMENT = Document(
    kind="url",
    ref="https://example.com/story",
    title="A Story",
    text="word " * 100,
)
RESULT = BriefResult(
    document=DOCUMENT,
    model="grok-4.7",
    brief=Brief(
        tldr="Traffic fell 12% in March.",
        key_points=("Down 12%.", "Hiring paused."),
        tags=("news", "business"),
    ),
    usage={"total_tokens": 150},
)


class MarkdownTests(unittest.TestCase):
    def test_contains_every_part(self):
        output = to_markdown(RESULT)

        self.assertTrue(output.startswith("# A Story\n"))
        self.assertIn("> **TL;DR**: Traffic fell 12% in March.", output)
        self.assertIn("## Key points", output)
        self.assertIn("1. Down 12%.", output)
        self.assertIn("2. Hiring paused.", output)
        self.assertIn("`news` `business`", output)
        self.assertIn("model `grok-4.7`", output)
        self.assertTrue(output.endswith("\n"))

    def test_falls_back_to_the_reference_for_a_title(self):
        result = BriefResult(
            document=Document(kind="stdin", ref="<stdin>", title="", text="text"),
            model="m",
            brief=Brief(tldr="T"),
        )
        self.assertIn("# <stdin>", to_markdown(result))

    def test_unparsed_answer_is_flagged(self):
        result = BriefResult(
            document=DOCUMENT, model="m", brief=Brief(tldr="plain"), parsed=False
        )
        self.assertIn("did not return JSON", to_markdown(result))

    def test_no_empty_sections(self):
        result = BriefResult(
            document=DOCUMENT, model="m", brief=Brief(tldr="Only a tldr.")
        )
        output = to_markdown(result)
        self.assertNotIn("## Key points", output)
        self.assertNotIn("## Tags", output)


class JsonTests(unittest.TestCase):
    def test_round_trip(self):
        payload = json.loads(to_json(RESULT))

        self.assertEqual(payload["source"]["kind"], "url")
        self.assertEqual(payload["source"]["ref"], "https://example.com/story")
        self.assertEqual(payload["source"]["chars"], 500)
        self.assertEqual(payload["model"], "grok-4.7")
        self.assertEqual(payload["brief"]["tldr"], "Traffic fell 12% in March.")
        self.assertEqual(payload["brief"]["key_points"], ["Down 12%.", "Hiring paused."])
        self.assertEqual(payload["brief"]["tags"], ["news", "business"])
        self.assertTrue(payload["parsed"])
        self.assertEqual(payload["usage"]["total_tokens"], 150)

    def test_usage_is_optional(self):
        result = BriefResult(document=DOCUMENT, model="m", brief=Brief(tldr="T"))
        payload = json.loads(to_json(result))
        self.assertNotIn("usage", payload)

    def test_unicode_is_not_escaped(self):
        result = BriefResult(
            document=DOCUMENT, model="m", brief=Brief(tldr="매출이 12% 줄었습니다.")
        )
        self.assertIn("매출이 12%", to_json(result))


if __name__ == "__main__":
    unittest.main()
