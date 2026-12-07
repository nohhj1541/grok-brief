"""Small, dependency-free data types used across grok-brief."""

from __future__ import annotations

import re
from dataclasses import dataclass

#: Characters of scripts that are counted per character rather than per word.
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")

WORDS_PER_MINUTE = 220
CJK_CHARS_PER_MINUTE = 500


@dataclass(frozen=True)
class Document:
    """The readable text of one source, ready to be sent to the model."""

    kind: str
    """Where it came from: ``url``, ``file``, ``stdin`` or ``text``."""

    ref: str
    """An identifier for the source: the URL, the path, or ``<stdin>``."""

    title: str
    text: str

    @property
    def char_count(self) -> int:
        return len(self.text)

    @property
    def word_count(self) -> int:
        return len(self.text.split())

    @property
    def reading_minutes(self) -> int:
        """Rough reading time, taking CJK scripts into account."""
        if not self.text.strip():
            return 0
        minutes = max(
            self.word_count / WORDS_PER_MINUTE,
            len(_CJK.findall(self.text)) / CJK_CHARS_PER_MINUTE,
        )
        return max(1, round(minutes))


@dataclass(frozen=True)
class Brief:
    """The model's answer, already parsed into fields."""

    tldr: str
    key_points: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class BriefResult:
    """A complete run: what was read, which model, and what came back."""

    document: Document
    model: str
    brief: Brief
    parsed: bool = True
    usage: dict | None = None
