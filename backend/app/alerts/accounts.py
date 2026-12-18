"""Operator accounts kept in a database, with passwords hashed by bcrypt.

A new account asks for a role and stays `pending` until an admin validates it (`active`),
refuses it (`rejected`) or later turns it off (`disabled`). Only `active` accounts log in.

The table lives in its own database, `ACCOUNTS_DATABASE_URL` (default: a SQLite file in the
data directory, ignored by git), so the accounts survive a restart of the API with the
in-memory alert service too. On an empty table the two demonstration accounts of
docs/demo.md are created (hashed), unless `EMBERWATCH_DEMO_ACCOUNTS=0`.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Literal

import bcrypt
from sqlalchemy import DateTime, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.config import get_settings

Role = Literal["operator", "admin"]
Status = Literal["pending", "active", "rejected", "disabled"]

PASSWORD_MIN_LENGTH = 10
PASSWORD_MAX_BYTES = 72  # bcrypt ignores (and bcrypt 5 refuses) longer passwords
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Demonstration accounts (docs/demo.md), created only on an empty table.
DEMO_ACCOUNTS = (
    ("operateur", "Opérateur de démo", "operator", "emberwatch-operateur"),
    ("admin", "Administratrice de démo", "admin", "emberwatch-admin"),
)


class AccountBase(DeclarativeBase):
    pass


class AccountRow(AccountBase):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(254), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(16))
    requested_role: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), index=True)
    password_hash: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[str | None] = mapped_column(String(254), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


@dataclass(frozen=True)
class Account:
    username: str
    email: str | None
    name: str
    role: Role
    requested_role: Role
    status: Status
    created_at: datetime
    reviewed_by: str | None
    reviewed_at: datetime | None


class AccountError(Exception):
    """Refusal with a French message for the operator and an HTTP status."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def password_problems(password: str) -> list[str]:
    """Rules shown on the sign-up form; an empty list means the password is accepted."""
    problems = []
    if len(password) < PASSWORD_MIN_LENGTH:
        problems.append(f"au moins {PASSWORD_MIN_LENGTH} caractères")
    if not re.search(r"[A-Za-zÀ-ÿ]", password):
        problems.append("au moins une lettre")
    if not re.search(r"\d", password):
        problems.append("au moins un chiffre")
    if len(password.encode("utf-8")) > PASSWORD_MAX_BYTES:
        problems.append(f"au plus {PASSWORD_MAX_BYTES} octets")
    return problems


def hash_password(password: str) -> str:
    # 12 rounds by default; tests lower it with EMBERWATCH_BCRYPT_ROUNDS to stay fast.
    rounds = int(os.getenv("EMBERWATCH_BCRYPT_ROUNDS", "12"))
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds)).decode("ascii")


def check_password(password: str, password_hash: str) -> bool:
    encoded = password.encode("utf-8")
    if len(encoded) > PASSWORD_MAX_BYTES:
        return False
    return bcrypt.checkpw(encoded, password_hash.encode("ascii"))


def _account(row: AccountRow) -> Account:
    return Account(
        username=row.username,
        email=row.email,
        name=row.name,
        role=row.role,  # type: ignore[arg-type]
        requested_role=row.requested_role,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
        reviewed_by=row.reviewed_by,
        reviewed_at=row.reviewed_at,
    )


LOGIN_REFUSALS = {
    "pending": "compte en attente de validation par un administrateur",
    "rejected": "demande de compte refusée par un administrateur",
    "disabled": "compte désactivé par un administrateur",
}


class AccountStore:
    def __init__(self, url: str, seed_demo: bool = True) -> None:
        kwargs: dict = {}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if ":memory:" in url or url in ("sqlite://", "sqlite:///"):
                kwargs["poolclass"] = StaticPool
            else:
                path = url.split(":///", 1)[-1]
                os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.engine = create_engine(url, **kwargs)
        AccountBase.metadata.create_all(self.engine)
        self._session = sessionmaker(bind=self.engine, expire_on_commit=False)
        if seed_demo:
            self._seed_demo()

    def _seed_demo(self) -> None:
        with self._session() as session:
            if session.scalar(select(AccountRow.id).limit(1)) is not None:
                return
            now = datetime.now(UTC)
            for username, name, role, password in DEMO_ACCOUNTS:
                session.add(
                    AccountRow(
                        username=username,
                        email=None,
                        name=name,
                        role=role,
                        requested_role=role,
                        status="active",
                        password_hash=hash_password(password),
                        created_at=now,
                    )
                )
            session.commit()

    def _row(self, session: Session, username: str) -> AccountRow | None:
        return session.scalar(select(AccountRow).where(AccountRow.username == username))

    def get(self, username: str) -> Account | None:
        with self._session() as session:
            row = self._row(session, username)
            return _account(row) if row else None

    def list(self) -> list[Account]:
        with self._session() as session:
            rows = session.scalars(
                select(AccountRow).order_by(AccountRow.created_at, AccountRow.id)
            )
            return [_account(row) for row in rows]

    def register(self, name: str, email: str, password: str, requested_role: Role) -> Account:
        email = email.strip().lower()
        name = name.strip()
        if not name:
            raise AccountError(422, "le nom est obligatoire")
        if not EMAIL_PATTERN.match(email):
            raise AccountError(422, "adresse e-mail invalide")
        problems = password_problems(password)
        if problems:
            raise AccountError(422, "mot de passe trop faible : " + ", ".join(problems))
        with self._session() as session:
            taken = session.scalar(
                select(AccountRow.id).where(
                    (AccountRow.username == email) | (AccountRow.email == email)
                )
            )
            if taken is not None:
                raise AccountError(409, "un compte existe déjà avec cette adresse e-mail")
            row = AccountRow(
                username=email,
                email=email,
                name=name,
                role="operator",
                requested_role=requested_role,
                status="pending",
                password_hash=hash_password(password),
                created_at=datetime.now(UTC),
            )
            session.add(row)
            session.commit()
            return _account(row)

    def authenticate(self, identifier: str, password: str) -> Account:
        identifier = identifier.strip()
        with self._session() as session:
            row = self._row(session, identifier) or self._row(session, identifier.lower())
            if row is None or not check_password(password, row.password_hash):
                raise AccountError(401, "identifiant ou mot de passe incorrect")
            if row.status != "active":
                raise AccountError(403, LOGIN_REFUSALS[row.status])
            return _account(row)

    def review(
        self,
        username: str,
        reviewer: str,
        status: Status | None = None,
        role: Role | None = None,
    ) -> Account:
        """Admin decision on an account: validate, refuse, disable, reactivate, change role."""
        with self._session() as session:
            row = self._row(session, username)
            if row is None:
                raise AccountError(404, "compte introuvable")
            if username == reviewer and (
                (status is not None and status != "active")
                or (role is not None and role != "admin")
            ):
                raise AccountError(
                    400, "un administrateur ne peut pas se retirer ses propres droits"
                )
            if status == "pending":
                raise AccountError(422, "un compte ne repasse pas en attente")
            if status is not None:
                row.status = status
            if role is not None:
                row.role = role
            row.reviewed_by = reviewer
            row.reviewed_at = datetime.now(UTC)
            session.commit()
            return _account(row)


def accounts_url() -> str:
    default = f"sqlite:///{(get_settings().data_dir / 'accounts.sqlite3').as_posix()}"
    return os.getenv("ACCOUNTS_DATABASE_URL", default)


@lru_cache
def get_account_store() -> AccountStore:
    """One store per process (the FastAPI dependency); tests clear the cache."""
    return AccountStore(accounts_url(), seed_demo=os.getenv("EMBERWATCH_DEMO_ACCOUNTS", "1") != "0")
