"""Command line interface for grok-brief."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from . import __version__
from .config import apply_env_file
from .extract import readable, truncate
from .fetch import FetchError, fetch_url, read_path
from .grok import (
    API_URL,
    DEFAULT_MODEL,
    DEFAULT_TIMEOUT,
    GrokError,
    build_payload,
    resolve_api_key,
    summarize,
)
from .models import BriefResult, Document
from .render import to_json, to_markdown

DEFAULT_MAX_CHARS = 20000
PREVIEW_CHARS = 600

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2


class UsageError(ValueError):
    """Raised when the input cannot be interpreted."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grok-brief",
        description=(
            "Turn a link, a file or piped text into a brief from Grok: a TL;DR, "
            "key points and tags."
        ),
        epilog=(
            "examples:\n"
            "  grok-brief https://example.com/story\n"
            "  cat notes.md | grok-brief -\n"
            "  grok-brief ./article.html --format json\n"
            "  grok-brief --text \"a paragraph\" --dry-run\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "source",
        nargs="?",
        default=None,
        help="URL, file path, '-' for stdin, or literal text (default: stdin)",
    )
    parser.add_argument("--text", metavar="TEXT", help="summarise this text instead of a source")
    parser.add_argument(
        "-f",
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="output format (default: markdown)",
    )
    parser.add_argument(
        "-m",
        "--model",
        default=DEFAULT_MODEL,
        help=f"Grok model name (default: {DEFAULT_MODEL})",
    )
    parser.add_argument(
        "-n",
        "--points",
        type=int,
        default=4,
        help="maximum number of key points (default: 4)",
    )
    parser.add_argument(
        "--lang",
        metavar="LANG",
        help="output language such as en, ko or ja (default: the document's language)",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=DEFAULT_MAX_CHARS,
        help=f"truncate the document to this many characters (default: {DEFAULT_MAX_CHARS})",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"API timeout in seconds (default: {DEFAULT_TIMEOUT:g})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="extract the text and preview the request without calling the API",
    )
    parser.add_argument(
        "-o", "--out", metavar="PATH", help="write the brief to a file instead of stdout"
    )
    parser.add_argument("--version", action="version", version=f"grok-brief {__version__}")
    return parser


def _load_document(args: argparse.Namespace) -> Document:
    """Turn the CLI arguments into a :class:`Document`."""
    if args.text is not None:
        title, text = readable(args.text)
        return Document(kind="text", ref="<text>", title=title, text=text)

    source = args.source
    if source is None or source == "-":
        if source is None and sys.stdin.isatty():
            raise UsageError(
                "no input: pass a URL, a file path, or '-' to read text from stdin"
            )
        body = sys.stdin.read()
        if not body.strip():
            raise UsageError("stdin was empty")
        title, text = readable(body)
        return Document(kind="stdin", ref="<stdin>", title=title, text=text)

    if source.startswith(("http://", "https://")):
        page = fetch_url(source)
        title, text = readable(page.body, page.content_type)
        return Document(kind="url", ref=page.url, title=title, text=text)

    path = Path(source)
    if path.is_file():
        page = read_path(path)
        title, text = readable(page.body, page.content_type)
        return Document(kind="file", ref=str(path), title=title, text=text)

    title, text = readable(source)
    return Document(kind="text", ref="<text>", title=title, text=text)


def _dry_run_preview(document: Document, args: argparse.Namespace, truncated: bool) -> str:
    payload = build_payload(document, model=args.model, points=args.points, lang=args.lang)
    user_message = payload["messages"][1]["content"]
    lines = [
        "DRY RUN — nothing was sent to the API.",
        "",
        f"source : {document.ref}",
        f"title  : {document.title or '(none)'}",
        (
            f"size   : {document.char_count:,} chars · {document.word_count:,} words "
            f"· ~{document.reading_minutes} min read"
        ),
        f"model  : {args.model}",
        f"request: POST {API_URL}",
        "",
        "--- extracted text ---",
        document.text,
    ]
    if truncated:
        lines += ["", f"[note] the text above was cut at {args.max_chars:,} characters"]
    lines += [
        "",
        "--- system message ---",
        payload["messages"][0]["content"],
        "",
        f"--- user message ({len(user_message):,} chars, first {PREVIEW_CHARS} shown) ---",
        user_message[:PREVIEW_CHARS] + ("..." if len(user_message) > PREVIEW_CHARS else ""),
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    apply_env_file()

    if args.max_chars < 1:
        print("grok-brief: --max-chars must be at least 1", file=sys.stderr)
        return EXIT_USAGE
    if args.points < 1:
        print("grok-brief: --points must be at least 1", file=sys.stderr)
        return EXIT_USAGE

    try:
        document = _load_document(args)
    except UsageError as exc:
        print(f"grok-brief: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except FetchError as exc:
        print(f"grok-brief: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    text, truncated = truncate(document.text, args.max_chars)
    document = replace(document, text=text)
    if not document.text.strip():
        print("grok-brief: the source contained no readable text", file=sys.stderr)
        return EXIT_FAILURE

    if args.dry_run:
        output = _dry_run_preview(document, args, truncated)
    else:
        api_key = resolve_api_key()
        if not api_key:
            print(
                "grok-brief: no API key. Set XAI_API_KEY (or GROK_API_KEY), for example "
                "`export XAI_API_KEY=...` or in a .env file.",
                file=sys.stderr,
            )
            return EXIT_USAGE
        try:
            completion = summarize(
                document,
                api_key=api_key,
                model=args.model,
                points=args.points,
                lang=args.lang,
                timeout=args.timeout,
            )
        except GrokError as exc:
            print(f"grok-brief: {exc}", file=sys.stderr)
            return EXIT_FAILURE
        result = BriefResult(
            document=document,
            model=completion.model,
            brief=completion.brief,
            parsed=completion.parsed,
            usage=completion.usage,
        )
        output = to_json(result) if args.format == "json" else to_markdown(result)

    if args.out:
        try:
            Path(args.out).write_text(output, encoding="utf-8")
        except OSError as exc:
            print(f"grok-brief: could not write {args.out}: {exc}", file=sys.stderr)
            return EXIT_FAILURE
        print(f"grok-brief: wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(output)
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
