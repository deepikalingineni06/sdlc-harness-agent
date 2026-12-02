"""python -m sdlc_harness --requirement samples/requirement.md"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .board import render_markdown
from .graph import Harness
from .models import HLD, TicketPlan
from .planner import get_planner


def show_hld(hld: HLD) -> str:
    out = [f"\n=== HLD: {hld.title} ===", "Goals"] + [f"  - {g}" for g in hld.goals]
    out += ["Non-goals"] + [f"  - {g}" for g in hld.non_goals]
    out += ["Components"] + [f"  - {c.name}: {c.responsibility}" for c in hld.components]
    out += ["External interfaces"] + [f"  - {i}" for i in hld.interfaces or ["none"]]
    out += ["Data flow"] + [f"  {i}. {s}" for i, s in enumerate(hld.data_flow, 1)]
    out += ["Risks"] + [f"  - {r}" for r in hld.risks]
    out += ["Open questions"] + [f"  - {q}" for q in hld.open_questions]
    out += ["Architecture (Mermaid)", hld.architecture_mermaid]
    return "\n".join(out)


def show_plan(plan: TicketPlan) -> str:
    out = ["\n=== Ticket breakdown ==="]
    for t in plan.tickets:
        indent = {"epic": "", "story": "  ", "task": "    "}[t.type]
        est = f" [{t.estimate}]" if t.estimate else ""
        deps = f" (after {', '.join(t.depends_on)})" if t.depends_on else ""
        out.append(f"{indent}{t.id}{est} {t.title}{deps}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sdlc_harness", description="Requirement -> HLD -> LLD -> tickets -> board.")
    parser.add_argument("--requirement", required=True, help="path to a requirement Markdown file")
    parser.add_argument("--out", default="out", help="directory for board.json and board.md")
    parser.add_argument("--backend", choices=["offline", "anthropic"], default=None)
    parser.add_argument("--yes", action="store_true", help="approve both gates without prompting (demos and CI only)")
    args = parser.parse_args(argv)

    def approve(gate: str, payload: dict) -> bool:
        if gate == "hld":
            print(show_hld(HLD.model_validate(payload["hld"])))
            question = "\nApprove this HLD and continue to LLD and tickets? [y/N] "
        else:
            print(show_plan(TicketPlan.model_validate(payload["plan"])))
            question = "\nApprove these tickets and write the board? [y/N] "
        if args.yes:
            print(question + "y (--yes)")
            return True
        return input(question).strip().lower() in ("y", "yes")

    harness = Harness(planner=get_planner(args.backend))
    result = harness.run(Path(args.requirement).read_text(encoding="utf-8"), approve, args.out)

    for line in result.requirement.flagged_lines:
        print(f"\nIgnored instruction-like text in the requirement: {line!r}")
    print(f"\nStatus: {result.status}")
    if result.validation_errors:
        print("Validation errors:\n  - " + "\n  - ".join(result.validation_errors))
    if result.status == "exported":
        print(f"Board written to {result.board_json} and {result.board_md}\n")
        print(render_markdown(result.requirement, result.plan))
    else:
        print("Nothing was written.")
    u = result.usage
    print(f"Path: {' -> '.join(s.node for s in result.trajectory)}")
    print(f"Usage: backend={u.backend} planner_calls={u.planner_calls} tokens={u.input_tokens}+{u.output_tokens} "
          f"cost=${u.est_cost_usd} latency={u.latency_ms}ms")
    return 0 if result.status == "exported" else 1


if __name__ == "__main__":
    sys.exit(main())
