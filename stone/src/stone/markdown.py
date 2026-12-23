"""Small Markdown helpers. No Markdown library: the checks need line numbers."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import yaml

# A link target is plain (no space) or in the CommonMark form <...>, which can hold spaces.
LINK = re.compile(r"\]\((?:<([^<>]+)>|([^)\s]+))\)")
FENCE = re.compile(r"^\s{0,3}(?P<mark>`{3,}|~{3,})")


def split_frontmatter(text: str) -> tuple[dict[str, Any], int]:
    """Return the YAML frontmatter and the number of lines that it uses."""
    if not text.startswith("---\n"):
        return {}, 0
    end = text.find("\n---", 4)
    if end == -1:
        return {}, 0
    data = yaml.safe_load(text[4:end]) or {}
    return data, text[: end + 4].count("\n") + 1


def fence_step(line: str, fence: str) -> str:
    """Return the open code fence after this line: an empty string if no fence is open."""
    match = FENCE.match(line)
    if not match:
        return fence
    mark = match["mark"]
    if not fence:
        return mark
    closes = mark[0] == fence[0] and len(mark) >= len(fence) and not line.strip()[len(mark):]
    return "" if closes else fence


def relative_links(path: Path) -> list[tuple[int, str]]:
    """Return (line, file part of the target) for each relative link outside code blocks."""
    links: list[tuple[int, str]] = []
    fence = ""
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        was, fence = fence, fence_step(line, fence)
        if was or fence:
            continue
        for match in LINK.finditer(line):
            target = match.group(1) or match.group(2)
            if target.startswith(("http://", "https://", "//", "#", "mailto:")) or "<" in target:
                continue
            if name := unquote(target.split("#", 1)[0]):
                links.append((number, name))
    return links
