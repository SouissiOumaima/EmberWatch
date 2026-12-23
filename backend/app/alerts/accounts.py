"""Accounts of Saher (the platform of EmberWatch) kept in a database, passwords hashed by bcrypt.

A new account asks for a role and stays `pending` until an admin validates it (`active`),
refuses it (`rejected`) or later turns it off (`disabled`). Only `active` accounts log in.

The table lives in its own database, `ACCOUNTS_DATABASE_URL` (default: a SQLite file in the
data directory, ignored by git), so the accounts survive a restart of the API with the
in-memory alert service too. On an empty table the two demonstration accounts of
docs/demo.md are created (hashed), unless `EMBERWATCH_DEMO_ACCOUNTS=0`. The first real admin is
created on the server with `python -m backend.app.alerts.create_admin` (password typed, never
stored in the code), so a database without the demonstration accounts is usable.

The same database keeps what the platform must not forget: one-time password reset tokens
(only their SHA-256 is stored, 30 minutes of validity), the audit log (who did what, when) and
the field missions (a hashed token gives a mobile page without a full login). Columns added
after the first version are added to an existing table at start-up (`_migrate`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Literal

import bcrypt
from sqlalchemy import DateTime, Integer, String, Text, create_engine, inspect, select, text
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
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    organization: Mapped[str | None] = mapped_column(String(120), nullable=True)
    photo: Mapped[str | None] = mapped_column(String(80), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResetTokenRow(AccountBase):
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(254), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditRow(AccountBase):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    actor: Mapped[str] = mapped_column(String(254))
    category: Mapped[str] = mapped_column(String(24), index=True)
    action: Mapped[str] = mapped_column(String(120))
    target: Mapped[str | None] = mapped_column(String(254), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)


class MissionRow(AccountBase):
    __tablename__ = "missions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    alert_id: Mapped[str] = mapped_column(String(36), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16))
    created_by: Mapped[str] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    history: Mapped[str] = mapped_column(Text, default="[]")
    revision: Mapped[int] = mapped_column(Integer, default=0)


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
    phone: str | None = None
    organization: str | None = None
    has_photo: bool = False
    last_login_at: datetime | None = None


@dataclass(frozen=True)
class AuditEntry:
    at: datetime
    actor: str
    category: str
    action: str
    target: str | None
    detail: str | None


@dataclass(frozen=True)
class Mission:
    id: int
    alert_id: str
    status: str
    created_by: str
    created_at: datetime
    expires_at: datetime
    updated_at: datetime
    history: list[dict] = field(default_factory=list)


RESET_VALIDITY = timedelta(minutes=30)
MISSION_VALIDITY = timedelta(hours=12)
MISSION_STATUSES = ("created", "en_route", "on_site", "contained")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _aware(moment: datetime) -> datetime:
    """SQLite gives naive datetimes back: they were stored in UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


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
        phone=row.phone,
        organization=row.organization,
        has_photo=bool(row.photo),
        last_login_at=row.last_login_at,
    )


def _mission(row: MissionRow) -> Mission:
    return Mission(
        id=row.id,
        alert_id=row.alert_id,
        status=row.status,
        created_by=row.created_by,
        created_at=_aware(row.created_at),
        expires_at=_aware(row.expires_at),
        updated_at=_aware(row.updated_at),
        history=json.loads(row.history or "[]"),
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
        self._migrate()
        self._session = sessionmaker(bind=self.engine, expire_on_commit=False)
        if seed_demo:
            self._seed_demo()

    def _migrate(self) -> None:
        """Add the columns of later versions to an existing `accounts` table."""
        present = {c["name"] for c in inspect(self.engine).get_columns("accounts")}
        wanted = {
            "phone": "VARCHAR(40)",
            "organization": "VARCHAR(120)",
            "photo": "VARCHAR(80)",
            "last_login_at": "TIMESTAMP",
        }
        with self.engine.begin() as connection:
            for name, kind in wanted.items():
                if name not in present:
                    connection.execute(text(f"ALTER TABLE accounts ADD COLUMN {name} {kind}"))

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

    def create_admin(self, name: str, email: str, password: str) -> Account:
        """Active admin account, created on the server (command line), not through sign-up."""
        email = email.strip().lower()
        name = name.strip()
        if not name:
            raise AccountError(422, "le nom est obligatoire")
        if not EMAIL_PATTERN.match(email):
            raise AccountError(422, "adresse e-mail invalide")
        problems = password_problems(password)
        if problems:
            raise AccountError(422, "mot de passe trop faible : " + ", ".join(problems))
        now = datetime.now(UTC)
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
                role="admin",
                requested_role="admin",
                status="active",
                password_hash=hash_password(password),
                created_at=now,
                reviewed_by="ligne de commande",
                reviewed_at=now,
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
            row.last_login_at = datetime.now(UTC)
            session.commit()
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

    # ---------- profile, password, reset tokens ----------

    @staticmethod
    def _checked_email(session, username: str, value: str) -> str | None:
        """E-mail of a profile: empty clears it; otherwise valid and not used by another account."""
        email = value.strip().lower()
        if not email:
            return None
        if not EMAIL_PATTERN.match(email):
            raise AccountError(422, "adresse e-mail invalide")
        taken = session.scalar(
            select(AccountRow.id).where(
                (AccountRow.email == email) & (AccountRow.username != username)
            )
        )
        if taken is not None:
            raise AccountError(409, "un compte existe déjà avec cette adresse e-mail")
        return email

    def update_profile(self, username: str, **fields) -> Account:
        with self._session() as session:
            row = self._row(session, username)
            if row is None:
                raise AccountError(404, "compte introuvable")
            if "name" in fields and fields["name"] is not None:
                name = fields["name"].strip()
                if not name:
                    raise AccountError(422, "le nom est obligatoire")
                row.name = name[:120]
            if "email" in fields and fields["email"] is not None:
                row.email = self._checked_email(session, username, fields["email"])
            for key, limit in (("phone", 40), ("organization", 120)):
                if key in fields and fields[key] is not None:
                    setattr(row, key, fields[key].strip()[:limit] or None)
            if "photo" in fields:
                row.photo = fields["photo"]
            session.commit()
            return _account(row)

    def photo_name(self, username: str) -> str | None:
        with self._session() as session:
            row = self._row(session, username)
            return row.photo if row else None

    def change_password(self, username: str, old: str, new: str) -> None:
        with self._session() as session:
            row = self._row(session, username)
            if row is None or not check_password(old, row.password_hash):
                raise AccountError(403, "ancien mot de passe incorrect")
            problems = password_problems(new)
            if problems:
                raise AccountError(422, "mot de passe trop faible : " + ", ".join(problems))
            row.password_hash = hash_password(new)
            session.commit()

    def create_reset_token(self, username: str) -> str:
        """New one-time token for `username` (30 min); only its SHA-256 is stored."""
        token = secrets.token_urlsafe(32)
        with self._session() as session:
            session.add(
                ResetTokenRow(
                    token_hash=token_hash(token),
                    username=username,
                    expires_at=datetime.now(UTC) + RESET_VALIDITY,
                )
            )
            session.commit()
        return token

    def find_by_email(self, email: str) -> Account | None:
        email = email.strip().lower()
        with self._session() as session:
            row = session.scalar(
                select(AccountRow).where(
                    (AccountRow.email == email) | (AccountRow.username == email)
                )
            )
            return _account(row) if row else None

    def reset_password(self, token: str, new: str) -> Account:
        with self._session() as session:
            entry = session.scalar(
                select(ResetTokenRow).where(ResetTokenRow.token_hash == token_hash(token))
            )
            now = datetime.now(UTC)
            if entry is None or entry.used_at is not None or _aware(entry.expires_at) < now:
                raise AccountError(400, "lien invalide ou expiré : demandez-en un nouveau")
            problems = password_problems(new)
            if problems:
                raise AccountError(422, "mot de passe trop faible : " + ", ".join(problems))
            row = self._row(session, entry.username)
            if row is None:
                raise AccountError(400, "lien invalide ou expiré : demandez-en un nouveau")
            row.password_hash = hash_password(new)
            entry.used_at = now
            session.commit()
            return _account(row)

    # ---------- audit log ----------

    def audit(
        self,
        actor: str,
        category: str,
        action: str,
        target: str | None = None,
        detail: str | None = None,
    ) -> None:
        with self._session() as session:
            session.add(
                AuditRow(
                    at=datetime.now(UTC),
                    actor=actor or "inconnu",
                    category=category,
                    action=action[:120],
                    target=target,
                    detail=detail,
                )
            )
            session.commit()

    def audit_log(self, limit: int = 1000) -> list[AuditEntry]:
        with self._session() as session:
            rows = session.scalars(select(AuditRow).order_by(AuditRow.id.desc()).limit(limit))
            return [
                AuditEntry(_aware(r.at), r.actor, r.category, r.action, r.target, r.detail)
                for r in rows
            ]

    # ---------- field missions ----------

    def create_mission(self, alert_id: str, created_by: str) -> tuple[str, Mission]:
        token = secrets.token_urlsafe(24)
        now = datetime.now(UTC)
        with self._session() as session:
            row = MissionRow(
                alert_id=alert_id,
                token_hash=token_hash(token),
                status="created",
                created_by=created_by,
                created_at=now,
                expires_at=now + MISSION_VALIDITY,
                updated_at=now,
                history=json.dumps(
                    [{"status": "created", "at": now.isoformat(), "by": created_by}]
                ),
            )
            session.add(row)
            session.commit()
            return token, _mission(row)

    def mission_by_token(self, token: str) -> Mission | None:
        with self._session() as session:
            row = session.scalar(
                select(MissionRow).where(MissionRow.token_hash == token_hash(token))
            )
            if row is None or _aware(row.expires_at) < datetime.now(UTC):
                return None
            return _mission(row)

    def update_mission(self, token: str, status: str, by: str) -> Mission:
        if status not in MISSION_STATUSES[1:]:
            raise AccountError(422, "statut de mission inconnu")
        with self._session() as session:
            row = session.scalar(
                select(MissionRow).where(MissionRow.token_hash == token_hash(token))
            )
            now = datetime.now(UTC)
            if row is None or _aware(row.expires_at) < now:
                raise AccountError(404, "mission introuvable ou lien expiré")
            # A mission only moves forward: created -> en route -> on site -> contained.
            if MISSION_STATUSES.index(status) <= MISSION_STATUSES.index(row.status):
                raise AccountError(
                    409, "étape déjà franchie : la mission ne revient pas en arrière"
                )
            history = json.loads(row.history or "[]")
            history.append({"status": status, "at": now.isoformat(), "by": by})
            row.history = json.dumps(history)
            row.status = status
            row.updated_at = now
            row.revision = (row.revision or 0) + 1
            session.commit()
            return _mission(row)

    def missions(self, alert_id: str | None = None) -> list[Mission]:
        with self._session() as session:
            query = select(MissionRow).order_by(MissionRow.id.desc())
            if alert_id:
                query = query.where(MissionRow.alert_id == alert_id)
            return [_mission(r) for r in session.scalars(query)]


def accounts_url() -> str:
    default = f"sqlite:///{(get_settings().data_dir / 'accounts.sqlite3').as_posix()}"
    return os.getenv("ACCOUNTS_DATABASE_URL", default)


@lru_cache
def get_account_store() -> AccountStore:
    """One store per process (the FastAPI dependency); tests clear the cache."""
    return AccountStore(accounts_url(), seed_demo=os.getenv("EMBERWATCH_DEMO_ACCOUNTS", "1") != "0")
