"""A minimal client for the Grok (xAI) Chat Completions API.

Only the standard library is used: one JSON POST, one JSON answer. The client
also parses the model's answer into a :class:`~grok_brief.models.Brief`, and
falls back to using the raw answer as a TL;DR when the model ignores the
requested JSON shape.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .models import Brief, Document

API_URL = "https://api.x.ai/v1/chat/completions"
DEFAULT_MODEL = "grok-4.7"
DEFAULT_TIMEOUT = 90.0
API_KEY_VARS = ("XAI_API_KEY", "GROK_API_KEY")
USER_AGENT = "grok-brief/0.1"
_ERROR_PREVIEW = 300

SYSTEM_PROMPT = (
    "You are a precise editorial assistant. You read one document and return a "
    "compact brief that lets someone decide whether the document is worth their "
    "time and know what it says. You summarise only what the document states, "
    "never background knowledge, and you never pad a thin document with "
    "invented detail."
)

_JSON_SHAPE = """{
  "tldr": "<one or two sentences>",
  "key_points": ["<one concrete sentence>", "..."],
  "tags": ["<tag>", "..."]
}"""

_LANGUAGE_NAMES = {
    "en": "English",
    "ko": "Korean",
    "ja": "Japanese",
    "zh": "Chinese",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "pt": "Portuguese",
}

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


class GrokError(RuntimeError):
    """Raised when the Grok API cannot produce a brief."""


class MissingAPIKey(GrokError):
    """Raised when no API key is configured."""


@dataclass(frozen=True)
class Completion:
    """One parsed answer from the API."""

    brief: Brief
    parsed: bool
    model: str
    raw: str
    usage: dict | None = None


def resolve_api_key(environ=None) -> str | None:
    """Return the first non-empty API key found in the environment."""
    env = os.environ if environ is None else environ
    for name in API_KEY_VARS:
        value = (env.get(name) or "").strip()
        if value:
            return value
    return None


def _language_name(lang: str | None) -> str:
    if not lang or not lang.strip():
        return "the language of the document"
    code = lang.strip()
    return _LANGUAGE_NAMES.get(code.lower(), code)


def build_user_prompt(
    document: Document,
    *,
    points: int = 4,
    lang: str | None = None,
) -> str:
    """Build the user message that carries the document to the model."""
    return (
        "Summarise the document below for someone who has not read it.\n\n"
        "Reply with JSON only: no prose before or after it, no code fences, in "
        f"this shape:\n{_JSON_SHAPE}\n\n"
        "Rules:\n"
        f"- Write every field in {_language_name(lang)}.\n"
        "- tldr: at most two sentences. Start with the substance; never open "
        'with "This article ..." or "The text ...".\n'
        f"- key_points: at most {points} items (fewer if the document cannot "
        "support them), each one concrete sentence carrying a fact, number, "
        "claim or decision from the document.\n"
        "- tags: three to six short lowercase topic tags, without '#'.\n"
        "- Use only what the document says. Do not add outside knowledge.\n\n"
        f"Title: {document.title or '(untitled)'}\n"
        "Document:\n"
        "<<<\n"
        f"{document.text}\n"
        ">>>"
    )


def build_payload(
    document: Document,
    *,
    model: str = DEFAULT_MODEL,
    points: int = 4,
    lang: str | None = None,
    temperature: float = 0.2,
) -> dict:
    """Build the request body for ``POST /v1/chat/completions``."""
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_user_prompt(document, points=points, lang=lang)},
        ],
        "temperature": temperature,
        "stream": False,
    }


def _strip_fences(raw: str) -> str:
    match = _FENCE.search(raw)
    return match.group(1) if match else raw


def _json_object(raw: str) -> dict | None:
    """Find the first JSON object in the model's answer, fences or not."""
    candidate = _strip_fences(raw).strip()
    attempts = [candidate]
    start, end = candidate.find("{"), candidate.rfind("}")
    if 0 <= start < end:
        attempts.append(candidate[start : end + 1])
    for attempt in attempts:
        if not attempt:
            continue
        try:
            value = json.loads(attempt)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _as_lines(value) -> tuple[str, ...]:
    """Coerce a string or a list of strings/objects into clean lines."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return ()
    lines: list[str] = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("point") or item.get("text") or item.get("tag") or ""
        text = " ".join(str(item).split()).strip(" \t-•*")
        if text:
            lines.append(text)
    return tuple(lines)


def parse_brief(raw: str, *, max_points: int = 8) -> tuple[Brief, bool]:
    """Parse the model's answer.

    Returns the brief and whether the answer was valid JSON. A non-JSON answer
    is kept whole as the TL;DR rather than thrown away.
    """
    data = _json_object(raw)
    if data is None:
        text = " ".join(_strip_fences(raw).split())
        return Brief(tldr=text[:600]), False

    tldr = " ".join(str(data.get("tldr") or "").split())
    points = _as_lines(data.get("key_points"))[:max_points]
    tags = tuple(tag.lstrip("#").lower() for tag in _as_lines(data.get("tags"))[:8])
    if not tldr and points:
        tldr, points = points[0], points[1:]
    return (
        Brief(tldr=tldr or "(the model returned an empty brief)", key_points=points, tags=tags),
        True,
    )


def _describe_http_error(exc: HTTPError) -> str:
    try:
        text = exc.read(4000).decode("utf-8", "replace")
    except Exception:
        text = ""
    message = ""
    try:
        payload = json.loads(text)
        error = payload.get("error")
        message = str(error.get("message") if isinstance(error, dict) else error or "")
    except (ValueError, AttributeError):
        message = text[:_ERROR_PREVIEW].strip()

    hints = {
        400: "the request was rejected — check the model name and that XAI_API_KEY is valid",
        401: "check that XAI_API_KEY is valid",
        403: "this key may not be allowed to use the model",
        404: "unknown model — pass --model with a name from https://api.x.ai/v1/models",
        413: "the document is too large — lower --max-chars",
        429: "rate limited or out of credits",
    }
    hint = hints.get(exc.code, "see https://docs.x.ai")
    suffix = f": {message}" if message else ""
    return f"Grok API returned HTTP {exc.code}{suffix} ({hint})"


def summarize(
    document: Document,
    *,
    api_key: str | None = None,
    model: str = DEFAULT_MODEL,
    points: int = 4,
    lang: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    opener: Callable = urlopen,
) -> Completion:
    """Send ``document`` to Grok and return the parsed brief."""
    key = (api_key or resolve_api_key() or "").strip()
    if not key:
        raise MissingAPIKey(
            "no API key found: set XAI_API_KEY (or GROK_API_KEY) in the environment "
            "or in a .env file"
        )

    payload = build_payload(document, model=model, points=points, lang=lang)
    request = Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {key}",
            "User-Agent": USER_AGENT,
        },
    )

    try:
        with opener(request, timeout=timeout) as response:
            body = response.read()
    except HTTPError as exc:
        raise GrokError(_describe_http_error(exc)) from exc
    except URLError as exc:
        raise GrokError(f"could not reach the Grok API: {exc.reason}") from exc
    except (TimeoutError, OSError) as exc:
        raise GrokError(f"the Grok API request failed: {exc}") from exc

    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError as exc:
        raise GrokError("the Grok API returned a body that is not JSON") from exc

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise GrokError("the Grok API response has no message content") from exc
    if not isinstance(content, str) or not content.strip():
        raise GrokError("the Grok API returned an empty message")

    brief, parsed = parse_brief(content)
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
    return Completion(
        brief=brief,
        parsed=parsed,
        model=str(data.get("model") or model),
        raw=content,
        usage=usage,
    )
