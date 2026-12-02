"""Deterministic checks between stages. Each returns a list of error strings.

These are the harness. A planner (pattern-based or LLM) can write anything it
likes; nothing moves to the next stage, or to the board, unless these pass.
"""
from __future__ import annotations

import re

from .models import HLD, LLD, Requirement, TicketPlan


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def covers(needle: str, haystack: str, threshold: float = 0.8) -> bool:
    """True if most of needle's words appear in haystack."""
    n = _tokens(needle)
    return bool(n) and len(n & _tokens(haystack)) / len(n) >= threshold


def validate_hld(req: Requirement, hld: HLD) -> list[str]:
    errors: list[str] = []
    for name, value in [
        ("goals", hld.goals),
        ("non_goals", hld.non_goals),
        ("risks", hld.risks),
        ("open_questions", hld.open_questions),
    ]:
        if not value:
            errors.append(f"HLD section '{name}' is empty")
    if len(hld.data_flow) < 2:
        errors.append("HLD data_flow needs at least two steps")
    if not re.match(r"\s*(flowchart|graph)\s", hld.architecture_mermaid):
        errors.append("HLD architecture is not a Mermaid flowchart")

    names = [c.name for c in hld.components]
    if len(names) < 2:
        errors.append("HLD needs at least two components")
    if len(set(names)) != len(names):
        errors.append("HLD component names are not unique")
    for c in hld.components:
        if c.name not in hld.architecture_mermaid:
            errors.append(f"component '{c.name}' is missing from the architecture diagram")
        for dep in c.depends_on:
            if dep not in names:
                errors.append(f"component '{c.name}' depends on unknown component '{dep}'")

    for goal in req.goals:
        if goal not in hld.goals:
            errors.append(f"requirement goal dropped from HLD: '{goal}'")
    for constraint in req.constraints:
        if not any(covers(constraint, r) for r in hld.risks):
            errors.append(f"constraint not addressed in HLD risks: '{constraint}'")

    if req.interfaces:
        for iface in hld.interfaces:
            if iface not in req.interfaces:
                errors.append(f"HLD invents an external interface not in the requirement: '{iface}'")
        for iface in req.interfaces:
            if iface not in hld.interfaces:
                errors.append(f"requirement interface missing from HLD: '{iface}'")
    if hld.interfaces and not any(c.exposes_api for c in hld.components):
        errors.append("HLD lists interfaces but no component exposes an API")
    return errors


def validate_lld(hld: HLD, lld: LLD) -> list[str]:
    errors: list[str] = []
    hld_by_name = {c.name: c for c in hld.components}
    lld_names = {c.name for c in lld.components}

    for c in lld.components:
        if c.hld_component not in hld_by_name:
            errors.append(f"LLD component '{c.name}' maps to unknown HLD component '{c.hld_component}'")
        if not c.responsibilities:
            errors.append(f"LLD component '{c.name}' has no responsibilities")
    covered = {c.hld_component for c in lld.components}
    for name in hld_by_name:
        if name not in covered:
            errors.append(f"HLD component '{name}' has no LLD component")

    models = {m.name for m in lld.data_models}
    owner = {c.name: c.hld_component for c in lld.components}
    seen: dict[str, int] = {}
    for api in lld.apis:
        sig = api.signature
        seen[sig] = seen.get(sig, 0) + 1
        if sig not in hld.interfaces:
            errors.append(f"LLD invents an API that is not in the HLD: '{sig}'")
        if api.component not in lld_names:
            errors.append(f"API '{sig}' is owned by unknown component '{api.component}'")
        elif not hld_by_name.get(owner[api.component], None) or not hld_by_name[owner[api.component]].exposes_api:
            errors.append(f"API '{sig}' is owned by '{api.component}', which the HLD says exposes no API")
        for ref in filter(None, [api.request_model, api.response_model]):
            if ref not in models:
                errors.append(f"API '{sig}' references undefined data model '{ref}'")
        if not api.errors:
            errors.append(f"API '{sig}' defines no error responses")
    for iface in hld.interfaces:
        if seen.get(iface, 0) != 1:
            errors.append(f"HLD interface '{iface}' must be specified exactly once in the LLD")

    if not lld.error_handling:
        errors.append("LLD error_handling is empty")
    if not lld.testing_plan:
        errors.append("LLD testing_plan is empty")
    return errors


def validate_tickets(req: Requirement, lld: LLD, plan: TicketPlan) -> list[str]:
    errors: list[str] = []
    by_id = {t.id: t for t in plan.tickets}
    if len(by_id) != len(plan.tickets):
        errors.append("ticket ids are not unique")
    if not any(t.type == "epic" for t in plan.tickets):
        errors.append("plan has no epic")
    components = {c.name for c in lld.components}

    for t in plan.tickets:
        if t.type == "epic":
            continue
        if t.component not in components:
            errors.append(f"{t.id} references component '{t.component}' which is not in the LLD")
        if t.parent not in by_id:
            errors.append(f"{t.id} has unknown parent '{t.parent}'")
        if t.estimate is None:
            errors.append(f"{t.id} has no estimate")
        if t.type == "story" and not t.acceptance_criteria:
            errors.append(f"{t.id} has no acceptance criteria")
        for dep in t.depends_on:
            if dep == t.id or dep not in by_id:
                errors.append(f"{t.id} has invalid dependency '{dep}'")

    # Dependency cycles make a board unschedulable.
    state: dict[str, int] = {}

    def visit(tid: str) -> bool:
        if state.get(tid) == 1:
            return True
        if state.get(tid) == 2:
            return False
        state[tid] = 1
        cyclic = any(visit(d) for d in by_id[tid].depends_on if d in by_id)
        state[tid] = 2
        return cyclic

    if any(visit(tid) for tid in by_id):
        errors.append("ticket dependencies contain a cycle")

    storied = {t.component for t in plan.tickets if t.type == "story"}
    for name in components - storied:
        errors.append(f"LLD component '{name}' has no story")
    all_text = " ".join(f"{t.title} {t.description} {' '.join(t.acceptance_criteria)}" for t in plan.tickets)
    for api in lld.apis:
        if api.signature not in all_text:
            errors.append(f"API '{api.signature}' is not covered by any ticket")
    criteria = [c for t in plan.tickets for c in t.acceptance_criteria]
    for goal in req.goals:
        if not any(covers(goal, c) for c in criteria):
            errors.append(f"goal has no acceptance criterion: '{goal}'")
    return errors
