"""Setup leftovers: test the agent docs for text that `project-setup` step 6 must remove (D144).

It reads `AGENTS.md`, `CLAUDE.md`, and the Markdown files of `constitution/`. Text in a code block
or a code span is not read. Each finding is a warning.
"""

from __future__ import annotations

import re
from pathlib import Path

from stone.findings import Finding

CHECK = "setup-leftovers"
INSTRUCTION_MAX_LINES = 120  # project-setup: keep AGENTS.md under about this many lines
GUIDE = re.compile(r"<!--\s*Guide:")
TODO = re.compile(r"\bTODO\(")
PLACEHOLDER = re.compile(r"(?<![\w`])<([A-Za-z][^<>\n=\"]*)>")
CODE_SPAN = re.compile(r"`[^`\n]*`")
# A tag or an autolink is not a placeholder. The check reads only the first word of the tag.
HTML_TAGS = {"a", "abbr", "b", "br", "cite", "code", "del", "details", "div", "em", "h1", "h2",
             "h3", "h4", "h5", "h6", "hr", "i", "img", "ins", "kbd", "li", "mark", "ol", "p",
             "picture", "pre", "s", "small", "source", "span", "strong", "sub", "summary", "sup",
             "table", "tbody", "td", "th", "thead", "tr", "u", "ul", "video"}


def files(root: Path) -> list[Path]:
    """Return the files that the check reads, in a fixed order."""
    names = [root / "AGENTS.md", root / "CLAUDE.md"]
    folder = root / "constitution"
    found = names + (sorted(folder.rglob("*.md")) if folder.is_dir() else [])
    return [path for path in found if path.is_file()]


def _is_placeholder(text: str) -> bool:
    first = text.split()[0].lower().rstrip("/")
    return not (re.match(r"[a-z][a-z0-9+.-]*:", text.lower()) and "//" in text) \
        and first not in HTML_TAGS and "@" not in text


def check_text(text: str, label: str, is_agents_file: bool = False) -> list[Finding]:
    """Return the warnings for one file. `is_agents_file` also tests the line count."""
    findings: list[Finding] = []
    lines = text.splitlines()
    in_code = False
    for number, line in enumerate(lines, 1):
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if GUIDE.search(line):
            findings.append(Finding(label, number, CHECK, "A `<!-- Guide:` comment is left. "
                                    "Follow the guide, then remove the comment.", "warning"))
        plain = CODE_SPAN.sub("", line)
        for match in PLACEHOLDER.finditer(plain):
            if _is_placeholder(match.group(1)):
                findings.append(Finding(label, number, CHECK, f"The placeholder <{match.group(1)}> "
                                        "is left. Write the real text, or use a `TODO(owner): "
                                        "question` line.", "warning"))
        if TODO.search(plain):
            findings.append(Finding(label, number, CHECK, "An open TODO. Answer it, or report it "
                                    "in the hand-off.", "warning"))
    if is_agents_file and len(lines) > INSTRUCTION_MAX_LINES:
        findings.append(Finding(label, 1, CHECK, f"AGENTS.md has {len(lines)} lines. Keep it under "
                                f"about {INSTRUCTION_MAX_LINES}. Move detail to the constitution or "
                                "to `docs/`.", "warning"))
    return findings


def run(root: Path) -> list[Finding]:
    """Return the warnings for each file that exists."""
    findings: list[Finding] = []
    for path in files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        label = str(path.relative_to(root))
        findings += check_text(text, label, path.name == "AGENTS.md" and path.parent == root)
    return findings
