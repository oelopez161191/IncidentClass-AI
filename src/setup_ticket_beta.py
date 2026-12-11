import getpass
import sys
from contextlib import closing

import MySQLdb

from src.settings import CATEGORIES
from src.setup_ticket_access import migrate
from src.setup_tickets import APP_HOST, APP_USER, DATABASE

CATALOG = """
CREATE TABLE IF NOT EXISTS ticket_categories (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(60) NOT NULL UNIQUE,
    model_category VARCHAR(24) NULL UNIQUE,
    system_key VARCHAR(24) NULL UNIQUE,
    active BOOLEAN NOT NULL DEFAULT TRUE
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4
"""
HISTORY = """
CREATE TABLE IF NOT EXISTS ticket_history (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    ticket_id BIGINT UNSIGNED NOT NULL,
    actor_id BIGINT UNSIGNED NULL,
    event ENUM('importado', 'creado', 'estado', 'reasignado', 'comentario') NOT NULL,
    detail VARCHAR(1500) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    FOREIGN KEY (ticket_id) REFERENCES tickets(id),
    FOREIGN KEY (actor_id) REFERENCES ticket_accounts(id),
    INDEX timeline (ticket_id, id)
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4
"""


def migrate_beta(cursor):
    migrate(cursor)
    for table, columns in (
        ("ticket_accounts", {
            "active": "BOOLEAN NOT NULL DEFAULT TRUE",
            "can_manage": "BOOLEAN NOT NULL DEFAULT FALSE",
            "auth_version": "INT UNSIGNED NOT NULL DEFAULT 0",
            "must_change_password": "BOOLEAN NOT NULL DEFAULT FALSE",
        }),
        ("tickets", {"assigned_category_id": "BIGINT UNSIGNED NULL"}),
    ):
        cursor.execute(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
            (DATABASE, table),
        )
        existing = {row[0] for row in cursor.fetchall()}
        for name, definition in columns.items():
            if name not in existing:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

    cursor.execute(CATALOG)
    cursor.execute(HISTORY)
    cursor.execute("SHOW CREATE TABLE tickets")
    if "fk_tickets_category" not in cursor.fetchone()[1]:
        cursor.execute("""
            ALTER TABLE tickets ADD CONSTRAINT fk_tickets_category
                FOREIGN KEY (assigned_category_id) REFERENCES ticket_categories(id)
        """)
    cursor.execute("SELECT id FROM ticket_accounts WHERE can_manage = TRUE LIMIT 1")
    if cursor.fetchone() is None:
        cursor.execute("SELECT id FROM ticket_accounts WHERE role = 'soporte' AND active ORDER BY id LIMIT 1")
        first_support = cursor.fetchone()
        if first_support:
            cursor.execute("UPDATE ticket_accounts SET can_manage = TRUE WHERE id = %s", first_support)
    for category in CATEGORIES:
        cursor.execute(
            "INSERT IGNORE INTO ticket_categories (name, model_category) VALUES (%s, %s)", (category, category)
        )
    cursor.execute(
        "INSERT IGNORE INTO ticket_categories (name, system_key) VALUES ('Mesa de revisión', 'review')"
    )
    cursor.execute("""
        UPDATE tickets t
        JOIN ticket_categories r ON r.system_key = 'review'
        LEFT JOIN ticket_categories a ON a.name = t.assigned_area
        LEFT JOIN ticket_categories m ON m.model_category = t.suggested_category
        SET t.assigned_category_id = COALESCE(a.id, IF(t.requires_review, r.id, m.id), r.id)
        WHERE t.assigned_category_id IS NULL
    """)
    cursor.execute("""
        INSERT INTO ticket_history (ticket_id, actor_id, event, detail)
        SELECT t.id, NULL, 'importado', CONCAT('Estado al incorporar el historial: ', t.status, '. Área: ', c.name, '.')
        FROM tickets t JOIN ticket_categories c ON c.id = t.assigned_category_id
        WHERE NOT EXISTS (SELECT 1 FROM ticket_history h WHERE h.ticket_id = t.id)
    """)
    for grant, table in (
        ("SELECT, INSERT, UPDATE (name, active)", "ticket_categories"),
        ("SELECT, INSERT", "ticket_history"),
        ("UPDATE (assigned_category_id)", "tickets"),
        ("INSERT (email, role, password_hash, must_change_password), "
         "UPDATE (active, password_hash, auth_version, must_change_password)", "ticket_accounts"),
    ):
        cursor.execute(f"GRANT {grant} ON incidentclass_ai.{table} TO %s@%s", (APP_USER, APP_HOST))


def main() -> int:
    try:
        password = getpass.getpass("Contraseña local de MySQL root: ")
        with (
            closing(MySQLdb.connect(host="127.0.0.1", user="root", password=password,
                                    database=DATABASE, charset="utf8mb4", connect_timeout=5)) as connection,
            closing(connection.cursor()) as cursor,
        ):
            migrate_beta(cursor)
            connection.commit()
    except MySQLdb.Error as error:
        print(f"No se pudo completar la migración (código {error.args[0]}).", file=sys.stderr)
        return 1
    print("Catálogo, historial y administración de cuentas preparados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
