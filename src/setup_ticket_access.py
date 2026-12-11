import argparse
import getpass
import secrets
import sys
from contextlib import closing
from pathlib import Path

import MySQLdb

from src.setup_tickets import APP_HOST, APP_USER, DATABASE
from src.ticket_auth import COMPANY_DOMAIN, REQUESTER, ROLES, SUPPORT, corporate_email, hash_password

CREATE_ACCOUNTS = """
CREATE TABLE IF NOT EXISTS ticket_accounts (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    email VARCHAR(254) CHARACTER SET ascii COLLATE ascii_general_ci NOT NULL UNIQUE,
    role ENUM('soporte', 'usuario') NOT NULL,
    password_hash VARCHAR(192) CHARACTER SET ascii NOT NULL,
    failed_attempts TINYINT UNSIGNED NOT NULL DEFAULT 0,
    locked_until DATETIME NULL
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4
"""
TICKET_COLUMNS = {
    "owner_id": "BIGINT UNSIGNED NULL",
    "assigned_area": "VARCHAR(24) NULL",
    "reassigned_by": "BIGINT UNSIGNED NULL",
    "reassigned_at": "DATETIME NULL",
}


def migrate(cursor) -> None:
    cursor.execute(CREATE_ACCOUNTS)
    cursor.execute(
        "SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'tickets'",
        (DATABASE,),
    )
    existing = {row[0] for row in cursor.fetchall()}
    for name, definition in TICKET_COLUMNS.items():
        if name not in existing:
            cursor.execute(f"ALTER TABLE tickets ADD COLUMN {name} {definition}")
    cursor.execute("SHOW INDEX FROM tickets WHERE Key_name = 'owner_queue_order'")
    if not cursor.fetchone():
        cursor.execute("CREATE INDEX owner_queue_order ON tickets (owner_id, priority, created_at, id)")
    cursor.execute(
        """
        SELECT CONSTRAINT_NAME FROM information_schema.TABLE_CONSTRAINTS
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'tickets' AND CONSTRAINT_TYPE = 'FOREIGN KEY'
        """,
        (DATABASE,),
    )
    foreign_keys = {row[0] for row in cursor.fetchall()}
    for name, column in (("fk_tickets_owner", "owner_id"), ("fk_tickets_reassigned", "reassigned_by")):
        if name not in foreign_keys:
            cursor.execute(
                f"ALTER TABLE tickets ADD CONSTRAINT {name} FOREIGN KEY ({column}) REFERENCES ticket_accounts(id)"
            )
    cursor.execute(
        "GRANT UPDATE (assigned_area, reassigned_by, reassigned_at) ON incidentclass_ai.tickets TO %s@%s",
        (APP_USER, APP_HOST),
    )
    cursor.execute("GRANT SELECT ON incidentclass_ai.ticket_accounts TO %s@%s", (APP_USER, APP_HOST))
    cursor.execute(
        "GRANT UPDATE (failed_attempts, locked_until) ON incidentclass_ai.ticket_accounts TO %s@%s",
        (APP_USER, APP_HOST),
    )


def create_account(cursor, email: str, role: str, password: str) -> str:
    email = corporate_email(email)
    cursor.execute(
        "INSERT INTO ticket_accounts (email, role, password_hash) VALUES (%s, %s, %s)",
        (email, role, hash_password(password)),
    )
    return email


def create_demo(connection, cursor, output: Path) -> None:
    demos = [
        (f"soporte@{COMPANY_DOMAIN}", SUPPORT, secrets.token_urlsafe(18)),
        (f"usuario@{COMPANY_DOMAIN}", REQUESTER, secrets.token_urlsafe(18)),
    ]
    if output.exists():
        raise FileExistsError("El archivo de accesos ya existe.")
    for email, role, password in demos:
        create_account(cursor, email, role, password)
    with output.open("x", encoding="utf-8") as file:
        file.write("Accesos locales de demostración para IncidentClass AI\n\n")
        for email, role, password in demos:
            file.write(f"Perfil: {role}\nCorreo: {email}\nContraseña: {password}\n\n")
        file.flush()
        connection.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description="Actualiza MySQL y administra cuentas locales de tickets.")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--role", choices=ROLES, help="Crea una cuenta y solicita el correo y la contraseña.")
    options.add_argument("--demo-output", type=Path, help="Crea dos accesos de ejemplo y los entrega en un archivo local.")
    args = parser.parse_args()
    try:
        root_password = getpass.getpass("Contraseña local de MySQL root: ")
        with (
            closing(MySQLdb.connect(host="127.0.0.1", user="root", password=root_password,
                                    database=DATABASE, charset="utf8mb4", connect_timeout=5)) as connection,
            closing(connection.cursor()) as cursor,
        ):
            migrate(cursor)
            if args.role:
                email = input("Correo corporativo: ")
                password = getpass.getpass("Contraseña nueva: ")
                if password != getpass.getpass("Confirma la contraseña: "):
                    raise ValueError("Las contraseñas no coinciden.")
                create_account(cursor, email, args.role, password)
                connection.commit()
            elif args.demo_output:
                create_demo(connection, cursor, args.demo_output)
    except MySQLdb.Error as error:
        print(f"No se pudo completar la operación en MySQL (código {error.args[0]}).", file=sys.stderr)
        return 1
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print("Configuración de acceso completada.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
