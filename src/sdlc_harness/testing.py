"""Deliberately faulty planners, used to prove the validators and the revise loop work."""
from __future__ import annotations

from .models import ApiSpec, Ticket
from .planner import PatternPlanner


class GhostComponentPlanner(PatternPlanner):
    """Always files a ticket against a component that is not in the LLD."""

    name = "ghost-component"

    def make_tickets(self, req, hld, lld, feedback):
        plan = super().make_tickets(req, hld, lld, feedback)
        plan.tickets.append(
            Ticket(id="STORY-99", type="story", title="Implement Billing Engine", component="Billing Engine",
                   parent="EPIC-1", acceptance_criteria=["Charges the customer"], estimate="L")
        )
        return plan


class InventedApiPlanner(PatternPlanner):
    """Adds an endpoint the HLD never approved, and fixes it when told to."""

    name = "invented-api"

    def make_lld(self, req, hld, feedback):
        lld = super().make_lld(req, hld, feedback)
        if not feedback:
            lld.apis.append(
                ApiSpec(method="DELETE", path="/v1/admin/everything", component=lld.components[0].name,
                        response_model=lld.data_models[0].name, errors=["400 invalid request"])
            )
        return lld


class UnsizedPlanner(PatternPlanner):
    """Never estimates its tickets."""

    name = "unsized"

    def make_tickets(self, req, hld, lld, feedback):
        plan = super().make_tickets(req, hld, lld, feedback)
        for t in plan.tickets:
            t.estimate = None
        return plan
