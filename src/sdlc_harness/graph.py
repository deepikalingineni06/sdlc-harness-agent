"""The harness as a LangGraph state machine with two human approval gates.

    parse -> hld -> [approve HLD] -> lld -> tickets -> [approve tickets] -> export

Each planning stage is validated. On failure the planner gets the errors back
and may revise, up to MAX_REVISIONS times; after that the run fails closed.
The gates are graph interrupts, enforced in code. Nothing in the requirement
text or the planner's output can skip them.
"""
from __future__ import annotations

import operator
import os
import time
import uuid
from typing import Annotated, Callable, Optional, TypedDict, Union

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from . import validators
from .board import export_board
from .models import HLD, LLD, HarnessResult, Requirement, Step, TicketPlan, Usage
from .planner import Planner, get_planner
from .requirement import parse_requirement
from .tracing import write_trace

MAX_REVISIONS = 2
PRICE_IN = float(os.environ.get("SDLC_PRICE_IN_PER_MTOK", "3.0"))
PRICE_OUT = float(os.environ.get("SDLC_PRICE_OUT_PER_MTOK", "15.0"))

Approver = Callable[[str, dict], bool]


class State(TypedDict, total=False):
    # Artefacts are stored as plain dicts so the checkpointer can serialise
    # them; nodes re-validate into the Pydantic models when they read.
    markdown: str
    out_dir: Optional[str]
    requirement: dict
    hld: dict
    lld: dict
    plan: dict
    errors: list[str]
    status: str
    board_json: str
    board_md: str
    planner_calls: Annotated[int, operator.add]
    trajectory: Annotated[list[dict], operator.add]


def _step(node: str, ok: bool = True, detail: str = "") -> dict:
    return Step(node=node, ok=ok, detail=detail).model_dump()


class Harness:
    def __init__(self, planner: Optional[Planner] = None, trace_file: Optional[str] = "traces.jsonl"):
        self.planner = planner or get_planner()
        self.trace_file = trace_file
        self.graph = self._build()

    # ---- generic "plan, validate, revise" loop ---------------------------
    def _stage(self, name: str, make, check) -> dict:
        feedback: list[str] = []
        steps: list[dict] = []
        calls = 0
        artefact = None
        for attempt in range(1, MAX_REVISIONS + 2):
            calls += 1
            try:
                artefact = make(feedback)
                errors = check(artefact)
            except Exception as exc:  # unparseable output counts as a failed check
                artefact, errors = None, [f"{name} output did not parse: {exc}"]
            steps.append(_step(name, detail=f"attempt {attempt}"))
            if not errors:
                steps.append(_step(f"validate_{name}", detail="passed"))
                return {name if name != "tickets" else "plan": artefact.model_dump(), "errors": [],
                        "planner_calls": calls, "trajectory": steps}
            steps.append(_step(f"validate_{name}", ok=False, detail="; ".join(errors[:3])))
            feedback = errors
        return {"errors": feedback, "status": "failed_validation", "planner_calls": calls, "trajectory": steps}

    # ---- nodes -----------------------------------------------------------
    def _parse(self, state: State) -> dict:
        req = parse_requirement(state["markdown"])
        detail = f"{len(req.goals)} goals, {len(req.interfaces)} interfaces"
        if req.flagged_lines:
            detail += f", ignored {len(req.flagged_lines)} instruction-like line(s)"
        return {"requirement": req.model_dump(), "trajectory": [_step("parse", detail=detail)]}

    def _hld(self, state: State) -> dict:
        req = Requirement.model_validate(state["requirement"])
        return self._stage("hld", lambda fb: self.planner.make_hld(req, fb), lambda a: validators.validate_hld(req, a))

    def _lld(self, state: State) -> dict:
        req, hld = Requirement.model_validate(state["requirement"]), HLD.model_validate(state["hld"])
        return self._stage("lld", lambda fb: self.planner.make_lld(req, hld, fb), lambda a: validators.validate_lld(hld, a))

    def _tickets(self, state: State) -> dict:
        req = Requirement.model_validate(state["requirement"])
        hld, lld = HLD.model_validate(state["hld"]), LLD.model_validate(state["lld"])
        return self._stage(
            "tickets",
            lambda fb: self.planner.make_tickets(req, hld, lld, fb),
            lambda a: validators.validate_tickets(req, lld, a),
        )

    def _approve_hld(self, state: State) -> dict:
        approved = bool(interrupt({"gate": "hld", "hld": state["hld"]}))
        update: dict = {"trajectory": [_step("approve_hld", approved, "approved" if approved else "rejected")]}
        if not approved:
            update["status"] = "rejected_at_hld"
        return update

    def _approve_tickets(self, state: State) -> dict:
        approved = bool(interrupt({"gate": "tickets", "plan": state["plan"]}))
        update: dict = {"trajectory": [_step("approve_tickets", approved, "approved" if approved else "rejected")]}
        if not approved:
            update["status"] = "rejected_at_tickets"
        return update

    def _export(self, state: State) -> dict:
        json_path, md_path = export_board(
            Requirement.model_validate(state["requirement"]),
            TicketPlan.model_validate(state["plan"]),
            state.get("out_dir") or "out",
        )
        return {"status": "exported", "board_json": json_path, "board_md": md_path,
                "trajectory": [_step("export", detail=json_path)]}

    @staticmethod
    def _continue_or_stop(nxt: str):
        return lambda state: END if state.get("status") else nxt

    def _build(self):
        g = StateGraph(State)
        for name, fn in [("parse", self._parse), ("hld", self._hld), ("approve_hld", self._approve_hld),
                         ("lld", self._lld), ("tickets", self._tickets),
                         ("approve_tickets", self._approve_tickets), ("export", self._export)]:
            g.add_node(name, fn)
        g.add_edge(START, "parse")
        g.add_edge("parse", "hld")
        order = ["hld", "approve_hld", "lld", "tickets", "approve_tickets", "export"]
        for here, nxt in zip(order, order[1:]):
            g.add_conditional_edges(here, self._continue_or_stop(nxt), {nxt: nxt, END: END})
        g.add_edge("export", END)
        return g.compile(checkpointer=InMemorySaver())

    # ---- public ----------------------------------------------------------
    def run(
        self,
        requirement_markdown: str,
        approve: Union[Approver, dict[str, bool], None] = None,
        out_dir: Optional[str] = "out",
    ) -> HarnessResult:
        """Run to completion. `approve` answers each gate; the default answers no."""
        if approve is None:
            approver: Approver = lambda gate, payload: False
        elif isinstance(approve, dict):
            approver = lambda gate, payload: bool(approve.get(gate, False))
        else:
            approver = approve

        config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 20}
        t0 = time.perf_counter()
        state = self.graph.invoke(
            {"markdown": requirement_markdown, "out_dir": out_dir, "planner_calls": 0, "trajectory": []}, config
        )
        while state.get("__interrupt__"):
            payload = state["__interrupt__"][0].value
            state = self.graph.invoke(Command(resume=approver(payload["gate"], payload)), config)
        latency_ms = (time.perf_counter() - t0) * 1000

        p = self.planner
        result = HarnessResult(
            status=state.get("status", "failed_validation"),
            requirement=state["requirement"],
            hld=state.get("hld"),
            lld=state.get("lld"),
            plan=state.get("plan"),
            validation_errors=state.get("errors", []),
            board_json=state.get("board_json"),
            board_md=state.get("board_md"),
            trajectory=state["trajectory"],
            usage=Usage(
                backend=p.name,
                input_tokens=p.input_tokens,
                output_tokens=p.output_tokens,
                est_cost_usd=round((p.input_tokens * PRICE_IN + p.output_tokens * PRICE_OUT) / 1e6, 6),
                latency_ms=round(latency_ms, 2),
                planner_calls=state.get("planner_calls", 0),
            ),
        )
        if self.trace_file:
            write_trace(self.trace_file, result)
        return result


def run_harness(requirement_markdown: str, approve=None, planner: Optional[Planner] = None,
                out_dir: Optional[str] = "out", trace_file: Optional[str] = None) -> HarnessResult:
    return Harness(planner=planner, trace_file=trace_file).run(requirement_markdown, approve, out_dir)
