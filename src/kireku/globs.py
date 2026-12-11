"""Path globs for .kireku.json: `**` crosses folders, `*` and `?` stay inside one.

Paths and patterns use `/` and are relative to the project root. Like .gitignore, a pattern
that matches a folder also matches everything inside it, so `infra` and `infra/` both mean
`infra/**`.
"""

import re
from collections.abc import Iterable
from functools import cache


def matches(pattern: str, path: str) -> bool:
    regex = _compile(pattern.rstrip("/"))
    parts = path.strip("/").split("/")
    return any(regex.fullmatch("/".join(parts[:end])) for end in range(len(parts), 0, -1))


def matches_any(patterns: Iterable[str], path: str) -> bool:
    return any(matches(pattern, path) for pattern in patterns)


def inside(path: str, folder: str) -> bool:
    """Whether path is the folder itself or anything under it."""
    folder = folder.rstrip("/")
    return path == folder or path.startswith(f"{folder}/")


@cache
def _compile(pattern: str) -> re.Pattern[str]:
    regex: list[str] = []
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            regex.append("(?:.*/)?")
            index += 3
        elif pattern.startswith("**", index):
            regex.append(".*")
            index += 2
        elif pattern[index] == "*":
            regex.append("[^/]*")
            index += 1
        elif pattern[index] == "?":
            regex.append("[^/]")
            index += 1
        else:
            regex.append(re.escape(pattern[index]))
            index += 1
    return re.compile("".join(regex), re.DOTALL)
