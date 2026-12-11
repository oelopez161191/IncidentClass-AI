from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass

import MySQLdb
from MySQLdb.connections import Connection

from src.tickets import OPEN, PRIORITIES, Ticket, TicketDraft, TicketEvent


@dataclass(frozen=True)
class MySQLSettings:
    user: str
    password: str
    database: str = "incidentclass_ai"
    port: int = 3306

    def connect(self) -> Connection:
        return MySQLdb.connect(
            host="127.0.0.1",
            port=self.port,
            user=self.user,
            password=self.password,
            database=self.database,
            charset="utf8mb4",
            connect_timeout=4,
            read_timeout=5,
            write_timeout=5,
        )


class MySQLTicketRepository:
    def __init__(self, connect: Callable[[], Connection]):
        self.connect = connect

    @staticmethod
    def _event(cursor, ticket_id, actor_id, event, detail):
        cursor.execute(
            "INSERT INTO ticket_history (ticket_id, actor_id, event, detail) VALUES (%s, %s, %s, %s)",
            (ticket_id, actor_id, event, detail),
        )

    def add(self, incident: TicketDraft, owner_id: int) -> tuple[int, str]:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            expected = None if incident.requires_review else incident.suggested_category
            cursor.execute(
                """
                SELECT id, name FROM ticket_categories
                WHERE active AND (model_category = %s OR system_key = 'review')
                ORDER BY system_key IS NOT NULL LIMIT 1 FOR SHARE
                """,
                (expected,),
            )
            route = cursor.fetchone()
            if route is None:
                raise RuntimeError("El catálogo requiere un área de revisión activa.")
            category_id, area = route
            cursor.execute(
                """
                INSERT INTO tickets
                    (description, priority, suggested_category, probability, requires_review, status,
                     owner_id, assigned_category_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (incident.description, incident.priority, incident.suggested_category,
                 incident.probability, incident.requires_review, OPEN, owner_id, category_id),
            )
            ticket_id = int(cursor.lastrowid)
            detail = f"Área inicial: {area}. Prioridad confirmada: {PRIORITIES[incident.priority].label}."
            if incident.severity:
                label = PRIORITIES[incident.severity.level].label
                detail += f" Gravedad sugerida por IA: {label} ({incident.severity.probability:.1%})."
            self._event(cursor, ticket_id, owner_id, "creado", detail)
            connection.commit()
            return ticket_id, area

    def list_recent(self, status: str | None, owner_id: int | None) -> list[Ticket]:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            query = """
                SELECT t.id, t.description, t.priority, t.suggested_category, t.probability,
                       t.requires_review, t.status, t.created_at, COALESCE(c.name, t.assigned_area),
                       t.assigned_category_id
                FROM tickets t LEFT JOIN ticket_categories c ON c.id = t.assigned_category_id
            """
            order = " ORDER BY t.priority, t.created_at, t.id LIMIT 100"
            filters = []
            parameters = []
            if status is not None:
                filters.append("t.status = %s")
                parameters.append(status)
            if owner_id is not None:
                filters.append("t.owner_id = %s")
                parameters.append(owner_id)
            where = " WHERE " + " AND ".join(filters) if filters else ""
            cursor.execute(query + where + order, parameters)
            return [
                Ticket(ticket_id, TicketDraft(description, priority, category, probability, bool(review)),
                       state, created, area, category_id)
                for ticket_id, description, priority, category, probability, review, state, created, area, category_id
                in cursor.fetchall()
            ]

    def change_status(self, ticket_id: int, previous: str, status: str, support_id: int) -> bool:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            rows = cursor.execute(
                "UPDATE tickets SET status = %s WHERE id = %s AND status = %s",
                (status, ticket_id, previous),
            )
            if rows:
                self._event(cursor, ticket_id, support_id, "estado", f"{previous} → {status}")
            connection.commit()
            return rows == 1

    def reassign(self, ticket: Ticket, category_id: int, support_id: int) -> bool:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            cursor.execute(
                "SELECT name FROM ticket_categories WHERE id = %s AND active FOR SHARE", (category_id,)
            )
            target = cursor.fetchone()
            if target is None:
                raise ValueError("Selecciona una categoría activa.")
            rows = cursor.execute(
                """
                UPDATE tickets SET assigned_category_id = %s, reassigned_by = %s, reassigned_at = UTC_TIMESTAMP()
                WHERE id = %s AND assigned_category_id <=> %s
                """,
                (category_id, support_id, ticket.id, ticket.category_id),
            )
            if rows:
                self._event(cursor, ticket.id, support_id, "reasignado", f"{ticket.area} → {target[0]}")
            connection.commit()
            return rows == 1

    def history(self, ticket_id: int, owner_id: int | None) -> list[TicketEvent]:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            cursor.execute(
                """
                SELECT h.event, h.detail,
                    CASE WHEN a.role = 'soporte' AND %s IS NOT NULL THEN 'Soporte' ELSE a.email END,
                    h.created_at
                FROM ticket_history h JOIN tickets t ON h.ticket_id = t.id
                LEFT JOIN ticket_accounts a ON h.actor_id = a.id
                WHERE t.id = %s AND (%s IS NULL OR t.owner_id = %s)
                ORDER BY h.id DESC
                """,
                (owner_id, ticket_id, owner_id, owner_id),
            )
            return [TicketEvent(*row) for row in cursor.fetchall()]

    def comment(self, ticket_id: int, actor_id: int, owner_id: int | None, text: str) -> bool:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            rows = cursor.execute(
                """
                INSERT INTO ticket_history (ticket_id, actor_id, event, detail)
                SELECT id, %s, 'comentario', %s FROM tickets
                WHERE id = %s AND (%s IS NULL OR owner_id = %s)
                """,
                (actor_id, text, ticket_id, owner_id, owner_id),
            )
            connection.commit()
            return rows == 1
