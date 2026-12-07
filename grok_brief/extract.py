"""Turn HTML into the readable text of a page, with no third-party parser.

The extractor is deliberately small. It walks the document with the standard
library's :class:`html.parser.HTMLParser`, drops the parts of a page that never
hold prose (scripts, styles, navigation, forms) and keeps everything else with
paragraph breaks. It is not a full readability implementation, but it is fast,
predictable, and has nothing to install.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

#: Elements whose text content is never part of the article.
#: (Void elements such as ``input`` or ``embed`` are left out on purpose: they
#: have no end tag, so counting them would swallow the rest of the document.)
SKIP_TAGS = frozenset(
    {
        "script",
        "style",
        "noscript",
        "template",
        "svg",
        "canvas",
        "iframe",
        "nav",
        "form",
        "button",
        "select",
        "option",
        "textarea",
        "dialog",
    }
)

#: Elements that start a new block, and therefore a new line of text.
BLOCK_TAGS = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "details",
        "div",
        "dl",
        "dt",
        "figcaption",
        "figure",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "ol",
        "p",
        "pre",
        "section",
        "summary",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "ul",
    }
)

#: Blocks that get a blank line around them; the rest only a line break.
PARAGRAPH_TAGS = frozenset(
    {
        "article",
        "aside",
        "blockquote",
        "details",
        "div",
        "dl",
        "figcaption",
        "figure",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "main",
        "ol",
        "p",
        "pre",
        "section",
        "summary",
        "table",
        "tr",
        "ul",
    }
)

_SPACES = re.compile(r"[ \t\f\v\u00a0\u200b]+")
_WHITESPACE = re.compile(r"\s+")

#: Elements that usually wrap the article itself.
CONTENT_TAGS = frozenset({"article", "main"})

#: A content element is preferred over the whole page only when it is this
#: large and covers a good part of the page, so a navigation-only ``<main>``
#: on a listing page never wins.
MIN_CONTENT_CHARS = 400
MIN_CONTENT_SHARE = 0.5

#: Standalone lines that are page chrome rather than prose.
BOILERPLATE_LINES = frozenset(
    {
        "skip to main content",
        "skip to content",
        "skip navigation",
        "jump to content",
        "main menu",
        "navigation drawer",
        "toggle navigation",
        "open menu",
        "close menu",
        "back to top",
        "sign in",
        "log in",
        "log out",
        "sign up",
        "subscribe",
        "advertisement",
        "share this article",
        "share this post",
        "related articles",
        "related posts",
        "read more",
        "accept all cookies",
    }
)


class _Extractor(HTMLParser):
    """Collect text nodes, page title, and block boundaries in one pass."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip = 0
        self._in_title = False
        self._title_parts: list[str] = []
        self._og_title: str = ""
        self._pre = 0
        self._open_content: list[list[str]] = []
        self.content_segments: list[str] = []

    # -- tags ------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in SKIP_TAGS:
            self._skip += 1
            return
        if self._skip:
            return
        if tag == "title":
            self._in_title = True
        elif tag == "pre":
            self._pre += 1
        elif tag in CONTENT_TAGS:
            self._open_content.append([])
        elif tag == "meta":
            self._read_meta(attrs)
        elif tag in BLOCK_TAGS:
            self._emit("\n\n" if tag in PARAGRAPH_TAGS else "\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
            return
        if tag in ("body", "html"):
            # Guard against markup that never closes a skipped element.
            self._skip = 0
        if tag == "title":
            self._in_title = False
        elif tag == "pre":
            self._pre = max(0, self._pre - 1)
        elif tag in CONTENT_TAGS and self._open_content:
            self.content_segments.append("".join(self._open_content.pop()))

    # -- text ------------------------------------------------------------
    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._in_title:
            self._title_parts.append(data)
            return
        # Source line breaks inside inline text are just whitespace; block
        # boundaries are inserted by the tag handlers instead. Preformatted
        # text keeps its own line breaks.
        chunk = data if self._pre else _WHITESPACE.sub(" ", data)
        self._emit(chunk)

    def _emit(self, text: str) -> None:
        """Append text to the page, and to every open content container."""
        self._parts.append(text)
        for buffer in self._open_content:
            buffer.append(text)

    # -- helpers ---------------------------------------------------------
    def _read_meta(self, attrs) -> None:
        values = {key.lower(): (value or "") for key, value in attrs}
        name = values.get("property", "").lower() or values.get("name", "").lower()
        if name in ("og:title", "twitter:title") and not self._og_title:
            self._og_title = values.get("content", "").strip()

    @property
    def title(self) -> str:
        raw = self._og_title or " ".join(self._title_parts)
        return _SPACES.sub(" ", raw).strip()

    @property
    def text(self) -> str:
        return _normalise("".join(self._parts))


def _normalise(raw: str) -> str:
    """Collapse runs of spaces and blank lines, keeping paragraph breaks."""
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_SPACES.sub(" ", line).strip() for line in raw.split("\n")]
    out: list[str] = []
    pending_blank = False
    for line in lines:
        if not line:
            pending_blank = bool(out)
            continue
        if pending_blank:
            out.append("")
            pending_blank = False
        out.append(line)
    return "\n".join(out).strip()


def _drop_boilerplate(text: str) -> str:
    """Remove standalone chrome lines such as "Skip to content"."""
    kept = [
        line for line in text.split("\n") if line.strip().lower() not in BOILERPLATE_LINES
    ]
    return _normalise("\n".join(kept))


def parse_html(html: str) -> tuple[str, str]:
    """Return ``(title, text)`` extracted from an HTML document.

    When the page has an ``<article>`` or ``<main>`` element that holds most of
    its text, only that element is used, which keeps menus and sidebars out of
    the document sent to the model.
    """
    parser = _Extractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # malformed markup: keep whatever was collected
        pass

    text = _drop_boilerplate(parser.text)
    segments = [_drop_boilerplate(_normalise(segment)) for segment in parser.content_segments]
    segments = [segment for segment in segments if segment]
    if segments:
        content = max(segments, key=len)
        if len(content) >= max(MIN_CONTENT_CHARS, MIN_CONTENT_SHARE * len(text)):
            text = content
    return parser.title, text


def html_to_text(html: str) -> str:
    """Return the readable text of an HTML document."""
    return parse_html(html)[1]


def extract_title(html: str) -> str:
    """Return the page title, preferring Open Graph metadata."""
    return parse_html(html)[0]

_HTML_HINTS = (
    "<!doctype html",
    "<html",
    "<head",
    "<body",
    "<div",
    "<article",
    "<p>",
    "<p ",
)

_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml", "application/xml"})


def looks_like_html(body: str, content_type: str | None = None) -> bool:
    """Guess whether ``body`` is markup, using the MIME type when available."""
    if content_type:
        mime = content_type.split(";")[0].strip().lower()
        if mime in _HTML_TYPES:
            return True
        if mime:
            return False
    head = body[:2048].lstrip().lower()
    if not head.startswith("<"):
        return False
    return any(hint in head for hint in _HTML_HINTS)


_MARKDOWN_TITLE = re.compile(r"^#{1,3}[ \t]+(.+)$", re.MULTILINE)


def readable(body: str, content_type: str | None = None) -> tuple[str, str]:
    """Return ``(title, text)`` for HTML, markdown, or plain text input."""
    if looks_like_html(body, content_type):
        return parse_html(body)
    text = _normalise(body)
    match = _MARKDOWN_TITLE.match(text)
    return (match.group(1).strip() if match else ""), text


def truncate(text: str, limit: int) -> tuple[str, bool]:
    """Cut ``text`` to ``limit`` characters, preferring a paragraph break.

    Returns the text and whether anything was dropped.
    """
    if limit <= 0 or len(text) <= limit:
        return text, False
    cut = text[:limit]
    boundary = cut.rfind("\n\n")
    if boundary > limit * 0.6:
        cut = cut[:boundary]
    return cut.rstrip() + "\n\n[...truncated...]", True
