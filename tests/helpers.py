"""Shared test helpers."""

from __future__ import annotations

import json


class FakeResponse:
    """A stand-in for the object ``urlopen`` returns."""

    def __init__(self, payload: bytes, headers: dict | None = None, url: str | None = None):
        self._payload = payload
        self.headers = headers if headers is not None else {}
        self.url = url

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            return self._payload
        return self._payload[:size]

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def chat_completion(content: str, model: str = "grok-4.7") -> bytes:
    """Build an API response body that wraps ``content``."""
    return json.dumps(
        {
            "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        }
    ).encode("utf-8")
