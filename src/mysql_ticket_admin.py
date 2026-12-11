from collections.abc import Callable
from contextlib import closing

from MySQLdb.connections import Connection

from src.ticket_admin import Account, Category


class MySQLTicketAdmin:
    def __init__(self, connect: Callable[[], Connection]):
        self.connect = connect

    def accounts(self) -> list[Account]:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            cursor.execute("SELECT id, email, role, active, can_manage FROM ticket_accounts ORDER BY email")
            return [Account(*row) for row in cursor.fetchall()]

    def add_account(self, email: str, role: str, password_hash: str) -> None:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            cursor.execute(
                """
                INSERT INTO ticket_accounts (email, role, password_hash, must_change_password)
                VALUES (%s, %s, %s, TRUE)
                """,
                (email, role, password_hash),
            )
            connection.commit()

    def set_active(self, account: Account, active: bool) -> bool:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            rows = cursor.execute(
                """
                UPDATE ticket_accounts SET active = %s, auth_version = auth_version + 1,
                    failed_attempts = 0, locked_until = NULL
                WHERE id = %s AND NOT can_manage AND active = %s
                """,
                (active, account.id, account.active),
            )
            connection.commit()
            return rows == 1

    def reset(self, account: Account, password_hash: str) -> bool:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            rows = cursor.execute(
                """
                UPDATE ticket_accounts SET password_hash = %s, must_change_password = TRUE,
                    auth_version = auth_version + 1, failed_attempts = 0, locked_until = NULL
                WHERE id = %s AND active AND NOT can_manage
                """,
                (password_hash, account.id),
            )
            connection.commit()
            return rows == 1

    def categories(self) -> list[Category]:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            cursor.execute("""
                SELECT id, name, model_category, system_key = 'review' AND system_key IS NOT NULL, active
                FROM ticket_categories ORDER BY name
            """)
            return [Category(*row) for row in cursor.fetchall()]

    def add_category(self, name: str) -> None:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            cursor.execute("INSERT INTO ticket_categories (name) VALUES (%s)", (name,))
            connection.commit()

    def update_category(self, category: Category, name: str, active: bool) -> bool:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            rows = cursor.execute(
                """
                UPDATE ticket_categories SET name = %s, active = %s
                WHERE id = %s AND name = %s AND active = %s AND (%s OR system_key IS NULL)
                """,
                (name, active, category.id, category.name, category.active, active),
            )
            connection.commit()
            return rows == 1
