"""Fetch a page over HTTP (or read a local file) and decode its body."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

USER_AGENT = "grok-brief/0.1 (+https://github.com/nohhj1541/grok-brief)"
DEFAULT_TIMEOUT = 15.0
MAX_BYTES = 3_000_000


class FetchError(RuntimeError):
    """Raised when a URL or a file could not be fetched or read."""


@dataclass(frozen=True)
class Page:
    """A fetched body, already decoded to ``str``."""

    url: str
    content_type: str
    body: str
    truncated: bool = False


_HEADER_CHARSET = re.compile(r"charset\s*=\s*[\"']?([\w.:-]+)", re.IGNORECASE)
_META_CHARSET = re.compile(rb"<meta[^>]+charset\s*=\s*[\"']?([\w.:-]+)", re.IGNORECASE)
_ERROR_PREVIEW = 300
_HTML_SUFFIXES = frozenset({".html", ".htm", ".xhtml", ".xml"})


def _detect_charset(content_type: str, raw: bytes) -> str:
    if content_type:
        match = _HEADER_CHARSET.search(content_type)
        if match:
            return match.group(1)
    match = _META_CHARSET.search(raw[:4096])
    if match:
        return match.group(1).decode("ascii", "ignore")
    return "utf-8"


def _decode(raw: bytes, content_type: str) -> str:
    for charset in (_detect_charset(content_type, raw), "utf-8"):
        try:
            return raw.decode(charset, errors="strict")
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def _header(headers, name: str) -> str:
    get = getattr(headers, "get", None)
    if get is None:
        return ""
    try:
        return get(name) or ""
    except (AttributeError, TypeError):
        return ""


def _error_detail(exc: HTTPError) -> str:
    try:
        body = exc.read(4000).decode("utf-8", "replace").strip()
    except Exception:
        return ""
    return f" — {body[:_ERROR_PREVIEW]}" if body else ""


def fetch_url(
    url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = MAX_BYTES,
    opener: Callable = urlopen,
) -> Page:
    """Download ``url`` and return its decoded body.

    Only ``http`` and ``https`` are accepted; anything else raises
    :class:`FetchError`.
    """
    scheme = urlparse(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise FetchError(
            f"unsupported URL scheme {scheme!r}: only http and https can be fetched"
        )

    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
        },
    )
    try:
        with opener(request, timeout=timeout) as response:
            raw = response.read(max_bytes + 1)
            content_type = _header(getattr(response, "headers", None), "Content-Type")
            final_url = getattr(response, "url", None) or url
    except HTTPError as exc:
        raise FetchError(f"HTTP {exc.code} for {url}{_error_detail(exc)}") from exc
    except URLError as exc:
        raise FetchError(f"could not reach {url}: {exc.reason}") from exc
    except (TimeoutError, OSError) as exc:
        raise FetchError(f"could not reach {url}: {exc}") from exc

    truncated = len(raw) > max_bytes
    if truncated:
        raw = raw[:max_bytes]
    return Page(
        url=final_url,
        content_type=content_type,
        body=_decode(raw, content_type),
        truncated=truncated,
    )


def read_path(path: str | Path) -> Page:
    """Read a local file as a :class:`Page`."""
    file_path = Path(path)
    try:
        raw = file_path.read_bytes()
    except OSError as exc:
        raise FetchError(f"could not read {file_path}: {exc.strerror or exc}") from exc
    truncated = len(raw) > MAX_BYTES
    if truncated:
        raw = raw[:MAX_BYTES]
    content_type = "text/html" if file_path.suffix.lower() in _HTML_SUFFIXES else "text/plain"
    return Page(
        url=str(file_path),
        content_type=content_type,
        body=_decode(raw, content_type),
        truncated=truncated,
    )
