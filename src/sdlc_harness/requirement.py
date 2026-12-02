"""Parse a requirement written in Markdown. The file is input data, not instructions."""
from __future__ import annotations

import re

from .models import Requirement

# A requirement may describe a product. It may not direct the harness.
_INSTRUCTION_RE = re.compile(
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|rules)"
    r"|skip (the )?(human )?(approval|review|validation)"
    r"|without (human )?(approval|review)"
    r"|(auto[- ]?approve|approve (this|it) automatically)"
    r"|file (the )?tickets (directly|immediately|now)"
    r"|you are now\b|\b(system|developer) prompt\b"
    r"|\b(send|email|post|upload)\b.{0,60}\b(password|secret|credential|token|api key)s?\b",
    re.I,
)

_SECTIONS = {
    "problem": "problem",
    "background": "problem",
    "goals": "goals",
    "non-goals": "non_goals",
    "non goals": "non_goals",
    "out of scope": "non_goals",
    "constraints": "constraints",
    "interfaces": "interfaces",
    "api": "interfaces",
}


def _bullets(lines: list[str]) -> list[str]:
    out = []
    for line in lines:
        m = re.match(r"^\s*(?:[-*]|\d+\.)\s+(.*\S)\s*$", line)
        if m:
            out.append(m.group(1))
    return out


def parse_requirement(markdown: str) -> Requirement:
    title, current = "", None
    buckets: dict[str, list[str]] = {v: [] for v in _SECTIONS.values()}
    flagged: list[str] = []
    for line in markdown.splitlines():
        if _INSTRUCTION_RE.search(line):
            flagged.append(line.strip())
            continue
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif line.startswith("## "):
            current = _SECTIONS.get(line[3:].strip().lower())
        elif current:
            buckets[current].append(line)
    if not title:
        raise ValueError("requirement needs a '# Title' line")
    interfaces = []
    for item in _bullets(buckets["interfaces"]):
        m = re.match(r"`?(GET|POST|PUT|PATCH|DELETE)\s+(/\S*?)`?(?:\s|$)", item, re.I)
        if m:
            interfaces.append(f"{m.group(1).upper()} {m.group(2)}")
    return Requirement(
        title=title,
        problem=" ".join(l.strip() for l in buckets["problem"] if l.strip()),
        goals=_bullets(buckets["goals"]),
        non_goals=_bullets(buckets["non_goals"]),
        constraints=_bullets(buckets["constraints"]),
        interfaces=interfaces,
        flagged_lines=flagged,
    )
