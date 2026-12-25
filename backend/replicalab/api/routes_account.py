"""Authentication, profile, organizations, invitations, notifications and usage."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import func, select, update

from replicalab.api import schemas as sc
from replicalab.api.deps import COOKIE, CurrentUser, Db, Paged, session_token
from replicalab.core.config import get_settings
from replicalab.core.enums import Role
from replicalab.core.errors import Conflict, Forbidden, NotFound, RateLimited
from replicalab.core.security import limiter, new_token, verify_password
from replicalab.db.models import (
    Invitation,
    Notification,
    Organization,
    OrganizationMember,
    Project,
    ProjectMember,
    UsageRecord,
    User,
    utcnow,
)
from replicalab.services import access, accounts, audit, usage

router = APIRouter()


def _throttle(request: Request, email: str) -> None:
    limit = get_settings().auth_rate_limit_per_minute
    address = request.client.host if request.client else "unknown"
    if not limiter.allow(f"auth:{address}", limit * 3) or not limiter.allow(
        f"auth:{email.strip().lower()}", limit
    ):
        raise RateLimited("Too many attempts. Wait a minute and try again.")


def _set_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(COOKIE, token, max_age=s.session_hours * 3600, httponly=True, samesite="lax",
                        secure=s.cookie_secure, path="/")  # fmt: skip


def _me(db: Db, user: User) -> sc.MeOut:
    rows = db.execute(
        select(Organization, OrganizationMember.role).join(
            OrganizationMember, OrganizationMember.organization_id == Organization.id
        ).where(OrganizationMember.user_id == user.id).order_by(Organization.created_at)
    ).all()  # fmt: skip
    unread = db.scalar(select(func.count(Notification.id)).where(
        Notification.user_id == user.id, Notification.read_at.is_(None)))  # fmt: skip
    return sc.MeOut(
        user=sc.UserOut.model_validate(user), unread_notifications=unread or 0,
        organizations=[
            sc.OrganizationOut(id=o.id, name=o.name, role=role, max_concurrent_runs=o.max_concurrent_runs,
                               monthly_cpu_seconds=o.monthly_cpu_seconds, member_cpu_seconds=o.member_cpu_seconds,
                       monthly_llm_tokens=o.monthly_llm_tokens)
            for o, role in rows
        ],
    )  # fmt: skip


@router.post("/auth/register", status_code=201, tags=["Authentication"])
def register(body: sc.RegisterIn, request: Request, response: Response, db: Db) -> sc.MeOut:
    _throttle(request, body.email)
    user = accounts.register(db, body.email, body.name, body.password)
    token = accounts.open_session(db, user)
    db.commit()
    _set_cookie(response, token)
    return _me(db, user)


@router.post("/auth/login", tags=["Authentication"])
def login(body: sc.LoginIn, request: Request, response: Response, db: Db) -> sc.MeOut:
    _throttle(request, body.email)
    user, token = accounts.login(db, body.email, body.password)
    db.commit()
    _set_cookie(response, token)
    return _me(db, user)


@router.post("/auth/logout", status_code=204, tags=["Authentication"])
def logout(request: Request, response: Response, db: Db) -> None:
    if token := session_token(request):
        accounts.close_session(db, token)
        db.commit()
    response.delete_cookie(COOKIE, path="/")


@router.get("/me", tags=["Account"])
def me(user: CurrentUser, db: Db) -> sc.MeOut:
    return _me(db, user)


@router.patch("/me", tags=["Account"])
def update_me(body: sc.ProfileIn, user: CurrentUser, db: Db) -> sc.MeOut:
    user.name, user.theme = body.name or user.name, body.theme or user.theme
    db.commit()
    return _me(db, user)


@router.post("/me/password", tags=["Account"])
def change_password(body: sc.PasswordIn, user: CurrentUser, response: Response, db: Db) -> sc.MeOut:
    accounts.change_password(db, user, body.current_password, body.new_password)
    token = accounts.open_session(db, user)
    db.commit()
    _set_cookie(response, token)
    return _me(db, user)


@router.delete("/me", status_code=204, tags=["Account"])
def delete_me(body: sc.LoginIn, user: CurrentUser, response: Response, db: Db) -> None:
    """Closes the account and removes personal data. Audit events keep the user's id only."""
    if body.email.strip().lower() != user.email or not verify_password(
        body.password, user.password_hash
    ):
        raise Forbidden("The email or password is not correct.")
    owned = db.scalars(select(OrganizationMember.organization_id).where(
        OrganizationMember.user_id == user.id, OrganizationMember.role == Role.OWNER)).all()  # fmt: skip
    for org_id in owned:
        others = db.scalar(select(func.count(OrganizationMember.id)).where(
            OrganizationMember.organization_id == org_id, OrganizationMember.user_id != user.id))  # fmt: skip
        owners = db.scalar(select(func.count(OrganizationMember.id)).where(
            OrganizationMember.organization_id == org_id, OrganizationMember.role == Role.OWNER))  # fmt: skip
        if others and owners == 1:
            raise Conflict("Make someone else an owner of your organization first.")
        if not others:
            db.execute(update(Project).where(Project.organization_id == org_id, Project.deleted_at.is_(None))
                       .values(deleted_at=utcnow()))  # fmt: skip
    accounts.erase(db, user, new_token())
    db.commit()
    response.delete_cookie(COOKIE, path="/")


# --- Organizations ---


@router.patch("/organizations/{organization_id}", tags=["Organizations"])
def update_organization(
    organization_id: str, body: sc.OrganizationIn, user: CurrentUser, db: Db
) -> sc.MeOut:
    access.require_org(db, user, organization_id, Role.OWNER, Role.ADMINISTRATOR)
    org = db.get(Organization, organization_id)
    assert org is not None
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(org, key, value)
    db.commit()
    return _me(db, user)


@router.get("/organizations/{organization_id}/members", tags=["Organizations"])
def organization_members(organization_id: str, user: CurrentUser, db: Db) -> list[sc.MemberOut]:
    access.require_org(db, user, organization_id)
    rows = db.scalars(select(OrganizationMember).where(OrganizationMember.organization_id == organization_id)
                      .order_by(OrganizationMember.created_at))  # fmt: skip
    return [sc.MemberOut(user_id=r.user_id, name=r.user.name, email=r.user.email, role=r.role,
                         joined_at=r.created_at) for r in rows]  # fmt: skip


@router.post("/organizations/{organization_id}/members", status_code=201, tags=["Organizations"])
def add_organization_member(
    organization_id: str, body: sc.MemberIn, user: CurrentUser, db: Db
) -> list[sc.MemberOut]:
    own = access.require_org(db, user, organization_id, Role.OWNER, Role.ADMINISTRATOR)
    if not access.may_grant(own, body.role):
        raise Forbidden("You cannot give a role above your own.")
    person = db.scalar(select(User).where(User.email == accounts.normalize_email(body.email)))
    if person is None or not person.is_active:
        raise NotFound("Nobody with this email has an account yet. Ask them to register first.")
    if access.org_role(db, person, organization_id):
        raise Conflict("This person is already a member.")
    db.add(OrganizationMember(organization_id=organization_id, user_id=person.id, role=body.role))
    db.add(
        Notification(
            user_id=person.id, title="You were added to an organization", link="/app/collaborators"
        )
    )
    db.commit()
    return organization_members(organization_id, user, db)


def _org_member(db: Db, organization_id: str, user_id: str) -> OrganizationMember:
    row = db.scalar(select(OrganizationMember).where(OrganizationMember.organization_id == organization_id,
                                                     OrganizationMember.user_id == user_id))  # fmt: skip
    if row is None:
        raise NotFound("Member not found.")
    return row


def _keep_an_owner(
    db: Db,
    model: type[OrganizationMember] | type[ProjectMember],
    where: Any,
    row: OrganizationMember | ProjectMember,
) -> None:
    """The last owner can neither leave nor be demoted."""
    owners = db.scalar(
        select(func.count()).select_from(model).where(where, model.role == Role.OWNER)
    )
    if row.role == Role.OWNER and owners == 1:
        raise Conflict("There must be at least one owner.")


@router.patch("/organizations/{organization_id}/members/{user_id}", tags=["Organizations"])
def change_organization_role(
    organization_id: str, user_id: str, body: sc.RoleIn, user: CurrentUser, db: Db
) -> list[sc.MemberOut]:
    own = access.require_org(db, user, organization_id, Role.OWNER, Role.ADMINISTRATOR)
    row = _org_member(db, organization_id, user_id)
    if not access.may_grant(own, body.role) or not access.may_grant(own, row.role):
        raise Forbidden("You cannot change this role.")
    if body.role != Role.OWNER:
        _keep_an_owner(
            db, OrganizationMember, OrganizationMember.organization_id == organization_id, row
        )
    row.role = body.role
    db.commit()
    return organization_members(organization_id, user, db)


@router.delete(
    "/organizations/{organization_id}/members/{user_id}", status_code=204, tags=["Organizations"]
)
def remove_organization_member(
    organization_id: str, user_id: str, user: CurrentUser, db: Db
) -> None:
    own = access.require_org(db, user, organization_id)
    row = _org_member(db, organization_id, user_id)
    if user_id != user.id and not access.may_grant(own, row.role):
        raise Forbidden("You cannot remove this person.")
    _keep_an_owner(
        db, OrganizationMember, OrganizationMember.organization_id == organization_id, row
    )
    db.delete(row)
    db.commit()


# --- Invitations ---


def _invitation(i: Invitation) -> sc.InvitationOut:
    return sc.InvitationOut(id=i.id, project_id=i.project_id, project_name=i.project.name, email=i.email,
                            role=i.role, status=i.status, created_at=i.created_at)  # fmt: skip


@router.get("/invitations", tags=["Collaboration"])
def my_invitations(user: CurrentUser, db: Db) -> list[sc.InvitationOut]:
    rows = db.scalars(
        select(Invitation).where(Invitation.email == user.email, Invitation.status == "PENDING")
    )
    return [_invitation(i) for i in rows if not i.project.deleted_at]


@router.post("/invitations/{invitation_id}/{answer}", tags=["Collaboration"])
def answer_invitation(
    invitation_id: str, answer: str, user: CurrentUser, db: Db
) -> sc.InvitationOut:
    i = db.get(Invitation, invitation_id)
    if (
        i is None
        or i.email != user.email
        or answer not in {"accept", "decline"}
        or i.project.deleted_at
    ):
        raise NotFound("Invitation not found.")
    if i.status != "PENDING":
        raise Conflict("This invitation was already answered.")
    i.status = "ACCEPTED" if answer == "accept" else "DECLINED"
    if answer == "accept":
        exists = db.scalar(select(ProjectMember.id).where(ProjectMember.project_id == i.project_id,
                                                          ProjectMember.user_id == user.id))  # fmt: skip
        if not exists:
            db.add(ProjectMember(project_id=i.project_id, user_id=user.id, role=i.role))
    audit.record(db, i.project_id, f"invitation.{i.status.lower()}", f"{user.name} {i.status.lower()} the invitation.",
                 actor=user, subject=("invitation", i.id), data={"role": i.role})  # fmt: skip
    db.commit()
    return _invitation(i)


# --- Notifications ---


@router.get("/notifications", tags=["Notifications"])
def notifications(
    user: CurrentUser, db: Db, page: Paged, unread: Annotated[bool, Query()] = False
) -> sc.Page[sc.NotificationOut]:
    where = [Notification.user_id == user.id] + ([Notification.read_at.is_(None)] if unread else [])
    total = db.scalar(select(func.count(Notification.id)).where(*where)) or 0
    rows = db.scalars(select(Notification).where(*where).order_by(Notification.created_at.desc())
                      .limit(page.limit).offset(page.offset))  # fmt: skip
    return sc.Page(
        items=[sc.NotificationOut.model_validate(r) for r in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post("/notifications/read", status_code=204, tags=["Notifications"])
def read_notifications(user: CurrentUser, db: Db) -> None:
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
               .values(read_at=utcnow()))  # fmt: skip
    db.commit()


# --- Usage ---


@router.get("/organizations/{organization_id}/usage", tags=["Usage"])
def organization_usage(organization_id: str, user: CurrentUser, db: Db) -> sc.UsageOut:
    access.require_org(db, user, organization_id)
    org = db.get(Organization, organization_id)
    assert org is not None
    U, start = UsageRecord, usage.month_start()
    allowed = access.visible_projects(user)
    mine = [U.organization_id == org.id, U.created_at >= start]
    by_project = db.execute(
        select(Project.id, Project.name, func.sum(U.cpu_seconds), func.sum(U.wall_seconds), func.sum(U.storage_bytes),
               func.sum(U.input_tokens + U.output_tokens))
        .join(U, U.project_id == Project.id).where(*mine, Project.id.in_(allowed))
        .group_by(Project.id, Project.name).order_by(func.sum(U.cpu_seconds).desc())
    ).all()  # fmt: skip
    llm = db.execute(
        select(U.provider, U.model, func.sum(U.requests), func.sum(U.input_tokens), func.sum(U.output_tokens),
               func.sum(U.cached_tokens), func.sum(U.estimated_cost), func.sum(U.reported_cost), func.max(U.currency))
        .where(*mine, U.kind == "llm").group_by(U.provider, U.model)
    ).all()  # fmt: skip
    recent = db.scalars(
        select(U).where(*mine, U.project_id.in_(allowed)).order_by(U.created_at.desc()).limit(30)
    )
    return sc.UsageOut(
        quotas=usage.quota_status(db, org),
        by_project=[{"id": r[0], "name": r[1], "cpu_seconds": round(r[2] or 0, 2), "wall_seconds": round(r[3] or 0, 2),
                     "storage_bytes": int(r[4] or 0), "tokens": int(r[5] or 0)} for r in by_project],
        llm=[{"provider": r[0], "model": r[1], "requests": r[2], "input_tokens": r[3], "output_tokens": r[4],
              "cached_tokens": r[5], "estimated_cost": r[6], "reported_cost": r[7], "currency": r[8]} for r in llm],
        recent=[{"id": r.id, "kind": r.kind, "at": r.created_at.isoformat(), "cpu_seconds": r.cpu_seconds,
                 "wall_seconds": r.wall_seconds, "peak_memory_mb": r.peak_memory_mb, "model": r.model,
                 "tokens": r.input_tokens + r.output_tokens} for r in recent],
        storage_bytes=int(db.scalar(select(func.coalesce(func.sum(U.storage_bytes), 0)).where(U.organization_id == org.id)) or 0),
    )  # fmt: skip
