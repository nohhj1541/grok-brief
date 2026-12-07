"""Just enough ``.env`` support to keep the CLI dependency-free."""

from __future__ import annotations

import os
from pathlib import Path


def parse_env_file(text: str) -> dict[str, str]:
    """Parse ``KEY=value`` lines, ignoring comments and blank lines.

    Surrounding quotes are removed and an inline `` #`` comment is dropped, so
    both ``XAI_API_KEY=abc`` and ``export XAI_API_KEY="abc"`` work.
    """
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, separator, value = line.partition("=")
        if not separator:
            continue
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key:
            values[key] = value
    return values


def apply_env_file(path: str | Path = ".env", environ=None) -> list[str]:
    """Load ``path`` into the environment, never overriding what is already set.

    Returns the names of the variables that were added.
    """
    env = os.environ if environ is None else environ
    env_path = Path(path)
    if not env_path.is_file():
        return []
    applied: list[str] = []
    for key, value in parse_env_file(env_path.read_text(encoding="utf-8")).items():
        if key and key not in env:
            env[key] = value
            applied.append(key)
    return applied
