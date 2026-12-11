import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from typing import Protocol

SUPPORT = "soporte"
REQUESTER = "usuario"
ROLES = (SUPPORT, REQUESTER)
COMPANY_DOMAIN = "empresa.com"
MIN_PASSWORD = 12
MAX_PASSWORD = 128
EMAIL_PATTERN = re.compile(
    r"[a-z0-9](?:[a-z0-9._+-]{0,62}[a-z0-9])?@"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",
    re.ASCII,
)


@dataclass(frozen=True)
class Principal:
    id: int
    email: str
    role: str
    manager: bool = False
    version: int = 0
    must_change_password: bool = False

    def require(self, role: str) -> None:
        if self.role != role or self.must_change_password:
            raise PermissionError("Tu cuenta no tiene permiso para esta acción.")

    def require_manager(self) -> None:
        self.require(SUPPORT)
        if not self.manager:
            raise PermissionError("Tu cuenta no tiene permisos de administración.")


class AuthRepository(Protocol):
    def authenticate(self, email: str, password: str) -> Principal | None: ...


def normalize_email(email: str) -> str:
    email = email.strip().lower()
    if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email) or ".." in email:
        raise ValueError("Introduce un correo corporativo válido.")
    return email


def corporate_email(email: str) -> str:
    email = normalize_email(email)
    if email.rpartition("@")[2] != COMPANY_DOMAIN:
        raise ValueError(f"El correo debe pertenecer a {COMPANY_DOMAIN}.")
    return email


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**16, r=8, p=2, maxmem=96 * 1024**2)


def hash_password(password: str) -> str:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise ValueError(f"La contraseña debe tener entre {MIN_PASSWORD} y {MAX_PASSWORD} caracteres.")
    salt = secrets.token_bytes(16)
    return f"scrypt-v1${salt.hex()}${_derive(password, salt).hex()}"


def verify_password(password: str, encoded: str | None) -> bool:
    if not 1 <= len(password) <= MAX_PASSWORD:
        return False
    if encoded is None:
        _derive(password, b"\x00" * 16)
        return False
    version, salt, expected = encoded.split("$", 2)
    if version != "scrypt-v1":
        return False
    return hmac.compare_digest(_derive(password, bytes.fromhex(salt)), bytes.fromhex(expected))


class AuthService:
    def __init__(self, repository: AuthRepository):
        self.repository = repository

    def login(self, email: str, password: str) -> Principal | None:
        if not 1 <= len(password) <= MAX_PASSWORD:
            return None
        try:
            email = corporate_email(email)
        except ValueError:
            return None
        return self.repository.authenticate(email, password)
