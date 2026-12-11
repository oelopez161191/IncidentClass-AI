from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol

from src.classifier import ProbabilisticModel, classify_incident, validate_description
from src.severity import SeverityPrediction, classify_severity
from src.ticket_auth import Principal, REQUESTER, SUPPORT


@dataclass(frozen=True)
class Priority:
    label: str
    definition: str
    queue: str


PRIORITIES = {
    1: Priority("Crítica", "Servicio esencial caído o incidente activo con impacto grave.", "Atención inmediata"),
    2: Priority("Alta", "Varias personas afectadas o una tarea urgente bloqueada.", "Atención prioritaria"),
    3: Priority("Media", "Impacto acotado con una alternativa temporal.", "Atención regular"),
    4: Priority("Baja", "Incidente menor que puede programarse.", "Atención programada"),
}
OPEN = "Abierto"
REVIEW_AREA = "Mesa de revisión"
TRANSITIONS = {
    OPEN: ("En curso",),
    "En curso": ("Resuelto",),
    "Resuelto": (OPEN,),
}


@dataclass(frozen=True)
class TicketDraft:
    description: str
    priority: int
    suggested_category: str
    probability: float
    requires_review: bool
    routed_area: str | None = None
    severity: SeverityPrediction | None = None

    @property
    def initial_area(self) -> str:
        return REVIEW_AREA if self.requires_review else self.suggested_category

    @property
    def assignment(self) -> str:
        return f"{PRIORITIES[self.priority].queue} · {self.routed_area or self.initial_area}"


@dataclass(frozen=True)
class Ticket:
    id: int
    incident: TicketDraft
    status: str
    created_at: datetime
    assigned_area: str | None
    category_id: int | None = None

    @property
    def area(self) -> str:
        return self.assigned_area or self.incident.initial_area

    @property
    def assignment(self) -> str:
        return f"{PRIORITIES[self.incident.priority].queue} · {self.area}"


class TicketRepository(Protocol):
    def add(self, incident: TicketDraft, owner_id: int) -> tuple[int, str]: ...

    def list_recent(self, status: str | None, owner_id: int | None) -> list[Ticket]: ...

    def change_status(self, ticket_id: int, previous: str, status: str, support_id: int) -> bool: ...

    def reassign(self, ticket: Ticket, category_id: int, support_id: int) -> bool: ...

    def history(self, ticket_id: int, owner_id: int | None) -> list: ...

    def comment(self, ticket_id: int, actor_id: int, owner_id: int | None, text: str) -> bool: ...


@dataclass(frozen=True)
class TicketEvent:
    event: str
    detail: str
    actor: str | None
    created_at: datetime


@dataclass(frozen=True)
class TicketAnalysis:
    description: str
    category: str
    probability: float
    requires_review: bool
    severity: SeverityPrediction | None


class TicketService:
    def __init__(self, repository: TicketRepository):
        self.repository = repository

    def create(
        self, actor: Principal, model: ProbabilisticModel, description: str, priority: int
    ) -> tuple[int, TicketDraft]:
        actor.require(REQUESTER)
        self._validate_priority(priority)
        return self.create_from_analysis(actor, self.analyze(actor, model, description), priority)

    @staticmethod
    def _validate_priority(priority: int) -> None:
        if type(priority) is not int or priority not in PRIORITIES:
            raise ValueError("Selecciona una prioridad válida.")

    def analyze(
        self, actor: Principal, model: ProbabilisticModel, description: str, severity_model=None
    ) -> TicketAnalysis:
        actor.require(REQUESTER)
        description = validate_description(description)
        prediction = classify_incident(model, description)
        category = prediction["category"]
        severity = None
        if severity_model is not None:
            severity = classify_severity(severity_model, description, category)
        return TicketAnalysis(description, category, prediction["confidence"], prediction["requires_review"], severity)

    def create_from_analysis(
        self, actor: Principal, analysis: TicketAnalysis, priority: int
    ) -> tuple[int, TicketDraft]:
        actor.require(REQUESTER)
        self._validate_priority(priority)
        incident = TicketDraft(
            analysis.description,
            priority,
            analysis.category,
            analysis.probability,
            analysis.requires_review,
            severity=analysis.severity,
        )
        ticket_id, assigned = self.repository.add(incident, actor.id)
        return ticket_id, replace(incident, routed_area=assigned)

    @staticmethod
    def _owner_scope(actor: Principal) -> int | None:
        if actor.role == SUPPORT:
            actor.require(SUPPORT)
            return None
        actor.require(REQUESTER)
        return actor.id

    def list_recent(self, actor: Principal, status: str | None = None) -> list[Ticket]:
        return self.repository.list_recent(status, owner_id=self._owner_scope(actor))

    def change_status(self, actor: Principal, ticket_id: int, previous: str, status: str) -> bool:
        actor.require(SUPPORT)
        if status not in TRANSITIONS.get(previous, ()):
            raise ValueError("El cambio de estado no está permitido.")
        return self.repository.change_status(ticket_id, previous, status, actor.id)

    def reassign(self, actor: Principal, ticket: Ticket, category_id: int) -> bool:
        actor.require(SUPPORT)
        if type(category_id) is not int or category_id <= 0 or category_id == ticket.category_id:
            raise ValueError("Selecciona un área diferente.")
        return self.repository.reassign(ticket, category_id, actor.id)

    def history(self, actor: Principal, ticket_id: int) -> list[TicketEvent]:
        return self.repository.history(ticket_id, self._owner_scope(actor))

    def comment(self, actor: Principal, ticket_id: int, text: str) -> bool:
        owner_id = self._owner_scope(actor)
        text = text.strip()
        if not 1 <= len(text) <= 1500:
            raise ValueError("Escribe un comentario de entre 1 y 1500 caracteres.")
        return self.repository.comment(ticket_id, actor.id, owner_id, text)
