import getpass
import secrets
import string
import sys
from contextlib import closing

import MySQLdb

from src.mysql_tickets import MySQLSettings
from src.settings import ROOT

DATABASE = "incidentclass_ai"
APP_USER = "incidentclass_tickets"
APP_HOST = "localhost"
CONFIG = ROOT / ".streamlit" / "secrets.toml"
CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS tickets (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    description VARCHAR(3000) NOT NULL,
    priority TINYINT UNSIGNED NOT NULL CHECK (priority BETWEEN 1 AND 4),
    suggested_category VARCHAR(24) NOT NULL,
    probability DOUBLE NOT NULL CHECK (probability BETWEEN 0 AND 1),
    requires_review BOOLEAN NOT NULL,
    status VARCHAR(16) NOT NULL CHECK (status IN ('Abierto', 'En curso', 'Resuelto')),
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    INDEX queue_order (priority, created_at, id),
    INDEX status_queue_order (status, priority, created_at, id)
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4
"""


def generate_app_password() -> str:
    groups = (string.ascii_lowercase, string.ascii_uppercase, string.digits, "_-")
    alphabet = "".join(groups)
    generator = secrets.SystemRandom()
    characters = [generator.choice(group) for group in groups]
    characters.extend(generator.choice(alphabet) for _ in range(36))
    generator.shuffle(characters)
    return "".join(characters)


def configure(root_password: str) -> None:
    if CONFIG.exists():
        raise FileExistsError("Ya existe .streamlit/secrets.toml. Se conserva su configuración.")
    app_password = generate_app_password()
    with (
        closing(MySQLdb.connect(host="127.0.0.1", user="root", password=root_password, connect_timeout=5)) as admin,
        closing(admin.cursor()) as cursor,
    ):
        cursor.execute("CREATE DATABASE IF NOT EXISTS incidentclass_ai CHARACTER SET utf8mb4")
        cursor.execute("USE incidentclass_ai")
        cursor.execute(CREATE_TABLE)
        cursor.execute("CREATE USER %s@%s IDENTIFIED BY %s", (APP_USER, APP_HOST, app_password))
        cursor.execute(
            """
            GRANT SELECT, INSERT, UPDATE (status)
            ON incidentclass_ai.tickets TO %s@%s
            """,
            (APP_USER, APP_HOST),
        )
        with closing(MySQLSettings(APP_USER, app_password).connect()) as app_connection:
            with closing(app_connection.cursor()) as app_cursor:
                app_cursor.execute("SELECT id FROM tickets LIMIT 1")
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        with CONFIG.open("x", encoding="utf-8") as file:
            file.write(
                f'[tickets_mysql]\nuser = "{APP_USER}"\npassword = "{app_password}"\n'
                f'database = "{DATABASE}"\nport = 3306\n'
            )


def main() -> int:
    try:
        configure(getpass.getpass("Contraseña local de MySQL root: "))
    except MySQLdb.Error as error:
        print(f"No se pudo configurar MySQL (código {error.args[0]}).", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"No se pudo guardar la configuración: {error}", file=sys.stderr)
        return 1
    print("MySQL listo. Base incidentclass_ai y permisos de aplicación verificados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
