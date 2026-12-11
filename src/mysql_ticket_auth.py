from collections.abc import Callable
from contextlib import closing

from MySQLdb.connections import Connection

from src.ticket_auth import ROLES, Principal, verify_password

FAILURE_LIMIT = 5


class MySQLAuthRepository:
    def __init__(self, connect: Callable[[], Connection]):
        self.connect = connect

    def authenticate(self, email: str, password: str) -> Principal | None:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            cursor.execute(
                """
                SELECT id, role, password_hash, failed_attempts,
                       locked_until > UTC_TIMESTAMP(), locked_until IS NOT NULL,
                       active, can_manage, auth_version, must_change_password
                FROM ticket_accounts WHERE email = %s FOR UPDATE
                """,
                (email,),
            )
            account = cursor.fetchone()
            if account is None:
                connection.rollback()
                verify_password(password, None)
                return None
            user_id, actual_role, password_hash, attempts, locked, had_lock, active, manager, version, change = account
            valid = verify_password(password, password_hash if active and not locked else None)
            if locked or not active:
                connection.rollback()
                return None
            if valid and actual_role in ROLES:
                cursor.execute(
                    "UPDATE ticket_accounts SET failed_attempts = 0, locked_until = NULL WHERE id = %s",
                    (user_id,),
                )
                connection.commit()
                return Principal(user_id, email, actual_role, bool(manager), version, bool(change))
            attempts = 1 if had_lock else attempts + 1
            cursor.execute(
                """
                UPDATE ticket_accounts SET failed_attempts = %s,
                    locked_until = IF(%s >= %s, UTC_TIMESTAMP() + INTERVAL 5 MINUTE, NULL)
                WHERE id = %s
                """,
                (attempts, attempts, FAILURE_LIMIT, user_id),
            )
            connection.commit()
            return None

    def resume(self, actor: Principal) -> Principal | None:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            cursor.execute(
                """
                SELECT id, email, role, can_manage, auth_version, must_change_password FROM ticket_accounts
                WHERE id = %s AND active AND auth_version = %s
                """,
                (actor.id, actor.version),
            )
            account = cursor.fetchone()
            return Principal(*account) if account and account[2] in ROLES else None

    def replace_temporary_password(self, actor: Principal, password_hash: str) -> bool:
        with closing(self.connect()) as connection, closing(connection.cursor()) as cursor:
            count = cursor.execute(
                """
                UPDATE ticket_accounts SET password_hash = %s, must_change_password = FALSE,
                    auth_version = auth_version + 1
                WHERE id = %s AND active AND must_change_password AND auth_version = %s
                """,
                (password_hash, actor.id, actor.version),
            )
            connection.commit()
            return count == 1
