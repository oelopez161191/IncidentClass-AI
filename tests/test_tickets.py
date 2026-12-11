from datetime import datetime

import pytest

from src.settings import CATEGORIES
from src.ticket_auth import AuthService, Principal, REQUESTER, SUPPORT, hash_password, normalize_email, verify_password
from src.ticket_admin import Category, TicketAdministration
from src.tickets import Ticket, TicketDraft, TicketService

USER = Principal(12, "usuario@empresa.com", REQUESTER)
AGENT = Principal(33, "soporte@empresa.com", SUPPORT)


class Model:
    classes_ = CATEGORIES

    def __init__(self, probabilities):
        self.probabilities = probabilities

    def predict_proba(self, _):
        return [self.probabilities]


class Repository:
    incident = None

    def add(self, incident, owner_id):
        assert owner_id == USER.id
        self.incident = incident
        return 44, incident.initial_area

    def change_status(self, ticket_id, previous, status, support_id):
        assert (ticket_id, previous, status, support_id) == (44, "Abierto", "En curso", AGENT.id)
        return False

    def list_recent(self, status, owner_id):
        return [(status, owner_id)]

    def reassign(self, ticket, category_id, support_id):
        assert (ticket.id, ticket.category_id, category_id, support_id) == (44, 1, 2, AGENT.id)
        return True

    def history(self, ticket_id, owner_id):
        return [(ticket_id, owner_id)]

    def comment(self, ticket_id, actor_id, owner_id, text):
        assert (ticket_id, actor_id, owner_id, text) == (44, USER.id, USER.id, "Actualización")
        return True


@pytest.mark.parametrize(
    ("priority", "scores", "assignment"),
    [
        (1, [0.8, 0.05, 0.05, 0.05, 0.05], "Atención inmediata · Redes"),
        (4, [0.4, 0.2, 0.2, 0.1, 0.1], "Atención programada · Mesa de revisión"),
    ],
)
def test_create_assigns_queue_by_priority(priority, scores, assignment):
    repository = Repository()
    ticket_id, incident = TicketService(repository).create(
        USER, Model(scores), "  Fallo en el enlace de la sede  ", priority
    )
    assert ticket_id == 44
    assert incident.assignment == assignment
    assert repository.incident.description == "Fallo en el enlace de la sede"


def test_invalid_priority_rejected_before_insert():
    repository = Repository()
    with pytest.raises(ValueError, match="prioridad"):
        TicketService(repository).create(USER, None, "Fallo en el enlace de la sede", True)
    assert repository.incident is None


def test_status_change_checks_transitions_and_concurrent_updates():
    service = TicketService(Repository())
    with pytest.raises(ValueError, match="estado"):
        service.change_status(AGENT, 44, "Abierto", "Resuelto")
    assert not service.change_status(AGENT, 44, "Abierto", "En curso")


def test_role_checks_run_before_database_actions():
    service = TicketService(Repository())
    assert service.list_recent(USER) == [(None, USER.id)]
    assert service.list_recent(AGENT, "Abierto") == [("Abierto", None)]
    with pytest.raises(PermissionError):
        service.change_status(USER, 44, "Abierto", "En curso")
    with pytest.raises(PermissionError):
        service.create(AGENT, None, "Fallo en el enlace de la sede", 1)
    with pytest.raises(PermissionError):
        service.reassign(USER, None, 2)


def test_support_can_reassign_but_cannot_select_the_current_area():
    service = TicketService(Repository())
    incident = TicketDraft("Fallo en el enlace de la sede", 1, "Redes", 0.8, False)
    ticket = Ticket(44, incident, "Abierto", datetime.now(), "Redes", 1)
    assert service.reassign(AGENT, ticket, 2)
    with pytest.raises(ValueError, match="área diferente"):
        service.reassign(AGENT, ticket, 1)
    assert ticket.incident.priority == 1
    assert ticket.incident.suggested_category == "Redes"


def test_corporate_email_normalization_and_hash_verification():
    assert normalize_email(" Usuario@Empresa.Com ") == USER.email
    password = "clave-apta-para-prueba"
    first = hash_password(password)
    second = hash_password(password)
    assert first != second
    assert password not in first
    assert verify_password(password, first)
    assert not verify_password(password + "x", first)


def test_login_uses_the_role_returned_by_the_repository():
    class Accounts:
        def authenticate(self, email, password):
            assert (email, password) == (AGENT.email, "clave-de-prueba")
            return AGENT

    service = AuthService(Accounts())
    assert service.login(" Soporte@Empresa.Com ", "clave-de-prueba") == AGENT
    assert service.login("soporte@externa.com", "clave-de-prueba") is None


def test_history_and_comment_are_scoped_to_ticket_owner():
    service = TicketService(Repository())
    assert service.history(USER, 44) == [(44, USER.id)]
    assert service.history(AGENT, 44) == [(44, None)]
    assert service.comment(USER, 44, " Actualización ")
    with pytest.raises(ValueError):
        service.comment(USER, 44, " ")


def test_administration_requires_manager_and_keeps_review_active():
    admin = TicketAdministration(None)
    manager = Principal(1, "admin@empresa.com", SUPPORT, manager=True)
    fallback = Category(21, "Mesa de revisión", None, True, True)
    with pytest.raises(PermissionError):
        admin.create_category(AGENT, "Servicios")
    with pytest.raises(PermissionError):
        admin.create_account(USER, "otra@empresa.com", REQUESTER)
    with pytest.raises(ValueError, match="empresa.com"):
        admin.create_account(manager, "otra@externa.com", REQUESTER)
    with pytest.raises(ValueError, match="permanecer activa"):
        admin.update_category(manager, fallback, "Mesa de revisión", False)
