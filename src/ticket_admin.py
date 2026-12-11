import secrets
from dataclasses import dataclass
from typing import Protocol

from src.ticket_auth import ROLES, SUPPORT, Principal, corporate_email, hash_password


@dataclass(frozen=True)
class Account:
    id: int
    email: str
    role: str
    active: bool
    manager: bool


@dataclass(frozen=True)
class Category:
    id: int
    name: str
    model_category: str | None
    fallback: bool
    active: bool


class AdminRepository(Protocol):
    def accounts(self) -> list[Account]: ...
    def add_account(self, email: str, role: str, password_hash: str) -> None: ...
    def set_active(self, account: Account, active: bool) -> bool: ...
    def reset(self, account: Account, password_hash: str) -> bool: ...
    def categories(self) -> list[Category]: ...
    def add_category(self, name: str) -> None: ...
    def update_category(self, category: Category, name: str, active: bool) -> bool: ...


class TicketAdministration:
    def __init__(self, repository: AdminRepository):
        self.repository = repository

    def accounts(self, actor: Principal) -> list[Account]:
        actor.require_manager()
        return self.repository.accounts()

    def create_account(self, actor: Principal, email: str, role: str) -> str:
        actor.require_manager()
        if role not in ROLES:
            raise ValueError("Selecciona un perfil válido.")
        email = corporate_email(email)
        password = secrets.token_urlsafe(18)
        self.repository.add_account(email, role, hash_password(password))
        return password

    def update_account(self, actor: Principal, account: Account, active: bool) -> bool:
        actor.require_manager()
        return self.repository.set_active(account, active)

    def reset_password(self, actor: Principal, account: Account) -> str | None:
        actor.require_manager()
        password = secrets.token_urlsafe(18)
        return password if self.repository.reset(account, hash_password(password)) else None

    def categories(self, actor: Principal) -> list[Category]:
        actor.require(SUPPORT)
        return self.repository.categories()

    def create_category(self, actor: Principal, name: str) -> None:
        actor.require_manager()
        self.repository.add_category(self._name(name))

    def update_category(self, actor: Principal, category: Category, name: str, active: bool) -> bool:
        actor.require_manager()
        if category.fallback and not active:
            raise ValueError("El área de revisión debe permanecer activa.")
        return self.repository.update_category(category, self._name(name), active)

    @staticmethod
    def _name(name: str) -> str:
        name = " ".join(name.split())
        if not 2 <= len(name) <= 60 or not any(character.isalnum() for character in name):
            raise ValueError("El nombre debe tener entre 2 y 60 caracteres.")
        return name
