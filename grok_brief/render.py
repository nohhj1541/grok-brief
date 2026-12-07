"""Render a :class:`~grok_brief.models.BriefResult` as markdown or JSON."""

from __future__ import annotations

import json

from .models import BriefResult


def to_markdown(result: BriefResult) -> str:
    """Render the brief for a terminal or a markdown file."""
    document = result.document
    heading = document.title or document.ref
    lines = [f"# {heading}", "", f"> **TL;DR**: {result.brief.tldr}"]

    if result.brief.key_points:
        lines += ["", "## Key points"]
        for index, point in enumerate(result.brief.key_points, start=1):
            lines.append(f"{index}. {point}")

    if result.brief.tags:
        lines += ["", "## Tags", " ".join(f"`{tag}`" for tag in result.brief.tags)]

    if not result.parsed:
        lines += [
            "",
            "_Note: the model did not return JSON, so its plain answer is shown "
            "as the TL;DR._",
        ]

    footer = (
        f"*Source: {document.ref} · {document.word_count:,} words · "
        f"~{document.reading_minutes} min read · model `{result.model}`*"
    )
    lines += ["", "---", footer]
    return "\n".join(lines).rstrip() + "\n"


def to_json(result: BriefResult) -> str:
    """Render the brief as stable, machine-readable JSON."""
    document = result.document
    payload: dict = {
        "source": {
            "kind": document.kind,
            "ref": document.ref,
            "title": document.title,
            "chars": document.char_count,
            "words": document.word_count,
            "reading_minutes": document.reading_minutes,
        },
        "model": result.model,
        "brief": {
            "tldr": result.brief.tldr,
            "key_points": list(result.brief.key_points),
            "tags": list(result.brief.tags),
        },
        "parsed": result.parsed,
    }
    if result.usage:
        payload["usage"] = result.usage
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
