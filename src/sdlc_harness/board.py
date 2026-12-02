"""Write the approved tickets to a local sprint board: board.json and board.md."""
from __future__ import annotations

import json
from pathlib import Path

from .models import Requirement, TicketPlan

COLUMNS = ["To Do", "In Progress", "Done"]


def render_markdown(req: Requirement, plan: TicketPlan) -> str:
    lines = [f"# Sprint board: {req.title}", ""]
    for column in COLUMNS:
        items = [t for t in plan.tickets if t.status == column and t.type != "epic"]
        lines += [f"## {column} ({len(items)})", ""]
        if not items:
            lines += ["_empty_", ""]
            continue
        lines += ["| ID | Type | Title | Component | Est | Depends on |", "|---|---|---|---|---|---|"]
        for t in items:
            deps = ", ".join(t.depends_on) or "-"
            lines.append(f"| {t.id} | {t.type} | {t.title} | {t.component} | {t.estimate} | {deps} |")
        lines.append("")
    return "\n".join(lines)


def export_board(req: Requirement, plan: TicketPlan, out_dir: str) -> tuple[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    board = {
        "title": req.title,
        "columns": {c: [t.model_dump() for t in plan.tickets if t.status == c] for c in COLUMNS},
    }
    json_path, md_path = out / "board.json", out / "board.md"
    json_path.write_text(json.dumps(board, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(req, plan) + "\n", encoding="utf-8")
    return str(json_path), str(md_path)
