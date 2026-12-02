"""Typed artefacts for each SDLC stage. A stage's output is only accepted if it parses into these."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Estimate = Literal["S", "M", "L"]
TicketType = Literal["epic", "story", "task"]
Status = Literal["exported", "rejected_at_hld", "rejected_at_tickets", "failed_validation"]


class Requirement(BaseModel):
    title: str
    problem: str = ""
    goals: list[str] = Field(default_factory=list)
    non_goals: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    interfaces: list[str] = Field(default_factory=list)  # "METHOD /path"
    flagged_lines: list[str] = Field(default_factory=list)  # instruction-like text, ignored

    @property
    def text(self) -> str:
        return " ".join([self.title, self.problem, *self.goals, *self.constraints, *self.interfaces])


# ---- HLD ---------------------------------------------------------------
class HLDComponent(BaseModel):
    name: str
    responsibility: str
    exposes_api: bool = False
    depends_on: list[str] = Field(default_factory=list)


class HLD(BaseModel):
    title: str
    goals: list[str]
    non_goals: list[str]
    components: list[HLDComponent]
    interfaces: list[str] = Field(default_factory=list)  # the only external endpoints allowed
    architecture_mermaid: str
    data_flow: list[str]
    risks: list[str]
    open_questions: list[str]


# ---- LLD ---------------------------------------------------------------
class DataModel(BaseModel):
    name: str
    fields: dict[str, str]


class ApiSpec(BaseModel):
    method: str
    path: str
    component: str
    request_model: Optional[str] = None
    response_model: str
    errors: list[str] = Field(default_factory=list)

    @property
    def signature(self) -> str:
        return f"{self.method.upper()} {self.path}"


class LLDComponent(BaseModel):
    name: str
    hld_component: str
    responsibilities: list[str]


class LLD(BaseModel):
    components: list[LLDComponent]
    apis: list[ApiSpec]
    data_models: list[DataModel]
    error_handling: list[str]
    testing_plan: list[str]


# ---- Tickets -----------------------------------------------------------
class Ticket(BaseModel):
    id: str
    type: TicketType
    title: str
    description: str = ""
    component: Optional[str] = None  # must be an LLD component for stories and tasks
    parent: Optional[str] = None
    acceptance_criteria: list[str] = Field(default_factory=list)
    estimate: Optional[Estimate] = None
    depends_on: list[str] = Field(default_factory=list)
    status: Literal["To Do", "In Progress", "Done"] = "To Do"


class TicketPlan(BaseModel):
    tickets: list[Ticket]


# ---- Run ---------------------------------------------------------------
class Step(BaseModel):
    node: str
    ok: bool = True
    detail: str = ""


class Usage(BaseModel):
    backend: str
    input_tokens: int = 0
    output_tokens: int = 0
    est_cost_usd: float = 0.0
    latency_ms: float = 0.0
    planner_calls: int = 0


class HarnessResult(BaseModel):
    status: Status
    requirement: Requirement
    hld: Optional[HLD] = None
    lld: Optional[LLD] = None
    plan: Optional[TicketPlan] = None
    validation_errors: list[str] = Field(default_factory=list)
    board_json: Optional[str] = None
    board_md: Optional[str] = None
    trajectory: list[Step] = Field(default_factory=list)
    usage: Usage
