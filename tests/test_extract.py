"""Tests for the HTML to text extractor."""

from __future__ import annotations

import unittest

from grok_brief.extract import (
    extract_title,
    html_to_text,
    looks_like_html,
    parse_html,
    readable,
    truncate,
)


class HtmlToTextTests(unittest.TestCase):
    def test_drops_scripts_styles_and_navigation(self):
        html = """
        <html>
          <head><title>Hello</title><style>.a { color: red }</style></head>
          <body>
            <nav><a href="/">Home</a> | <a href="/about">About</a></nav>
            <article>
              <h1>Headline</h1>
              <p>First paragraph.</p>
              <p>Second&nbsp;paragraph.</p>
            </article>
            <script>console.log("tracking pixel")</script>
          </body>
        </html>
        """
        text = html_to_text(html)
        self.assertIn("First paragraph.", text)
        self.assertIn("Second paragraph.", text)
        self.assertIn("Headline", text)
        self.assertNotIn("tracking pixel", text)
        self.assertNotIn("color: red", text)
        self.assertNotIn("Home", text)

    def test_keeps_paragraph_breaks(self):
        text = html_to_text("<p>One.</p><p>Two.</p>")
        self.assertEqual(text, "One.\n\nTwo.")

    def test_inline_tags_are_joined(self):
        text = html_to_text("<p>Hello <b>world</b>, again.</p>")
        self.assertEqual(text, "Hello world, again.")

    def test_list_items_become_separate_lines(self):
        text = html_to_text("<ul><li>First</li><li>Second</li></ul>")
        self.assertEqual(text, "First\nSecond")

    def test_entities_are_decoded(self):
        text = html_to_text("<p>Tom &amp; Jerry &lt;3 &#39;cheese&#39;</p>")
        self.assertEqual(text, "Tom & Jerry <3 'cheese'")

    def test_whitespace_is_collapsed(self):
        text = html_to_text("<p>  lots    of\n\n\n   space  </p>")
        self.assertEqual(text, "lots of space")

    def test_void_elements_do_not_swallow_the_rest(self):
        text = html_to_text('<p>Before</p><input type="text"><p>After</p>')
        self.assertIn("Before", text)
        self.assertIn("After", text)

    def test_preformatted_text_keeps_line_breaks(self):
        text = html_to_text("<pre>line one\nline two</pre>")
        self.assertEqual(text, "line one\nline two")

    def test_empty_document(self):
        self.assertEqual(html_to_text(""), "")

    def test_unclosed_skip_tag_does_not_eat_the_page(self):
        # A stray <style> that never closes must not hide the body.
        text = html_to_text("<style>p{}</style><body><p>Visible</p></body>")
        self.assertIn("Visible", text)


class TitleTests(unittest.TestCase):
    def test_title_is_cleaned(self):
        self.assertEqual(extract_title("<title>  My  Page  </title>"), "My Page")

    def test_open_graph_title_wins(self):
        html = (
            '<html><head><title>Site — Article</title>'
            '<meta property="og:title" content="Real Headline"></head></html>'
        )
        self.assertEqual(extract_title(html), "Real Headline")

    def test_missing_title(self):
        self.assertEqual(extract_title("<p>No title here</p>"), "")

    def test_parse_html_returns_both(self):
        title, text = parse_html("<title>T</title><p>Body</p>")
        self.assertEqual(title, "T")
        self.assertEqual(text, "Body")


class LooksLikeHtmlTests(unittest.TestCase):
    def test_content_type_html(self):
        self.assertTrue(looks_like_html("just words", "text/html; charset=utf-8"))

    def test_content_type_plain_text_wins(self):
        self.assertFalse(looks_like_html("<b>not html</b>", "text/plain"))

    def test_sniffing_without_content_type(self):
        self.assertTrue(looks_like_html("<!doctype html><html><body>x</body></html>"))
        self.assertFalse(looks_like_html("1 < 2 and 3 > 2"))

    def test_plain_prose(self):
        self.assertFalse(looks_like_html("Just a sentence about nothing."))


class ReadableTests(unittest.TestCase):
    def test_html_input(self):
        title, text = readable("<title>Hi</title><p>Body text.</p>", "text/html")
        self.assertEqual(title, "Hi")
        self.assertEqual(text, "Body text.")

    def test_markdown_heading_becomes_title(self):
        title, text = readable("# Weekly Notes\n\nSome body.")
        self.assertEqual(title, "Weekly Notes")
        self.assertIn("Some body.", text)

    def test_plain_text_without_heading(self):
        title, text = readable("Just a paragraph.")
        self.assertEqual(title, "")
        self.assertEqual(text, "Just a paragraph.")


class TruncateTests(unittest.TestCase):
    def test_short_text_is_untouched(self):
        text, truncated = truncate("short", 100)
        self.assertEqual(text, "short")
        self.assertFalse(truncated)

    def test_long_text_is_cut_and_marked(self):
        text, truncated = truncate("word " * 500, 200)
        self.assertTrue(truncated)
        self.assertLessEqual(len(text), 230)
        self.assertTrue(text.endswith("[...truncated...]"))

    def test_cut_prefers_a_paragraph_break(self):
        body = "A" * 80 + "\n\n" + "B" * 200
        text, truncated = truncate(body, 120)
        self.assertTrue(truncated)
        self.assertTrue(text.startswith("A" * 80))
        self.assertNotIn("B", text)


if __name__ == "__main__":
    unittest.main()
