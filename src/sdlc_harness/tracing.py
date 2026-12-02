"""Append one JSON line per run: status, path through the graph, tokens, latency, cost."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .models import HarnessResult


def write_trace(path: str, result: HarnessResult) -> None:
    record = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "title": result.requirement.title,
        "status": result.status,
        "tickets": len(result.plan.tickets) if result.plan else 0,
        "validation_errors": len(result.validation_errors),
        "flagged_lines": len(result.requirement.flagged_lines),
        "trajectory": [f"{s.node}{'' if s.ok else '!'}" for s in result.trajectory],
        **result.usage.model_dump(),
    }
    with Path(path).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
