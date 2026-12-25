"""Users, sessions and organizations."""

from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from replicalab.core.config import get_settings
from replicalab.core.enums import Role
from replicalab.core.errors import Conflict, Forbidden, Invalid, Unauthorized
from replicalab.core.security import hash_password, new_token, token_digest, verify_password
from replicalab.db.models import (
    Invitation,
    Organization,
    OrganizationMember,
    User,
    UserSession,
    utcnow,
)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    email = email.strip().lower()
    if not _EMAIL.match(email) or len(email) > 254:
        raise Invalid("Enter a valid email address.", details={"field": "email"})
    return email


def create_organization(db: Session, owner: User, name: str) -> Organization:
    s = get_settings()
    org = Organization(
        name=name,
        max_concurrent_runs=s.default_max_concurrent_runs,
        monthly_cpu_seconds=s.default_monthly_cpu_seconds,
        monthly_llm_tokens=s.default_monthly_llm_tokens,
    )
    db.add(org)
    db.flush()
    db.add(OrganizationMember(organization_id=org.id, user_id=owner.id, role=Role.OWNER))
    return org


def register(db: Session, email: str, name: str, password: str) -> User:
    email = normalize_email(email)
    invited = select(Invitation.id).where(Invitation.email == email, Invitation.status == "PENDING")
    if not get_settings().registration_open and not db.scalar(invited.limit(1)):
        raise Forbidden("Registration is closed. Ask for an invitation to a project first.")
    if len(password) < 10:
        raise Invalid("Use at least 10 characters.", details={"field": "password"})
    if db.scalar(select(User.id).where(User.email == email)):
        raise Conflict("An account with this email already exists.", details={"field": "email"})
    user = User(email=email, name=name.strip(), password_hash=hash_password(password))
    db.add(user)
    db.flush()
    create_organization(db, user, f"{user.name.split()[0]}'s lab")
    return user


def login(db: Session, email: str, password: str) -> tuple[User, str]:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    valid = verify_password(password, user.password_hash if user else None)
    if not user or not valid or not user.is_active:
        raise Unauthorized("The email or password is not correct.")
    return user, open_session(db, user)


def open_session(db: Session, user: User) -> str:
    token = new_token()
    db.execute(delete(UserSession).where(UserSession.expires_at < utcnow()))
    db.add(
        UserSession(
            user_id=user.id,
            token_digest=token_digest(token),
            expires_at=utcnow() + timedelta(hours=get_settings().session_hours),
        )
    )
    return token


def resolve_session(db: Session, token: str) -> User | None:
    row = db.scalar(select(UserSession).where(UserSession.token_digest == token_digest(token)))
    if row is None or row.expires_at <= utcnow() or not row.user.is_active:
        return None
    return row.user


def close_session(db: Session, token: str) -> None:
    db.execute(delete(UserSession).where(UserSession.token_digest == token_digest(token)))


def change_password(db: Session, user: User, current: str, new: str) -> None:
    if not verify_password(current, user.password_hash):
        raise Forbidden("The current password is not correct.")
    if len(new) < 10:
        raise Invalid("Use at least 10 characters.", details={"field": "new_password"})
    user.password_hash = hash_password(new)
    # Every other device has to sign in again.
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))


def erase(db: Session, user: User, random_part: str) -> None:
    """Replace personal data. The row stays because historical records point to it."""
    user.email = f"deleted-{user.id}@invalid.example"
    user.name, user.is_active = "Deleted user", False
    user.password_hash = hash_password(random_part)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
