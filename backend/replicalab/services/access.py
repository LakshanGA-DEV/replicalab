"""Authorization. Every protected operation resolves its project and capability here."""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from replicalab.core.enums import Role
from replicalab.core.errors import Forbidden, NotFound
from replicalab.db.models import OrganizationMember, Project, ProjectMember, User


class Can(StrEnum):
    VIEW = "view"
    COMMENT = "comment"
    REVIEW = "review"
    EDIT = "edit"
    EXECUTE = "execute"
    MANAGE = "manage"
    DELETE = "delete"


PROJECT_CAPABILITIES: dict[str, set[Can]] = {
    Role.VIEWER: {Can.VIEW},
    Role.REVIEWER: {Can.VIEW, Can.COMMENT, Can.REVIEW},
    Role.RESEARCHER: {Can.VIEW, Can.COMMENT, Can.EDIT, Can.EXECUTE},
    Role.ADMINISTRATOR: {Can.VIEW, Can.COMMENT, Can.REVIEW, Can.EDIT, Can.EXECUTE, Can.MANAGE},
    Role.OWNER: set(Can),
}

# Roles a member of a project may hand out, by their own role. Nobody can grant a role
# above their own, which closes the obvious privilege-escalation path.
RANK = [Role.VIEWER, Role.REVIEWER, Role.RESEARCHER, Role.ADMINISTRATOR, Role.OWNER]


def may_grant(own: str, target: str) -> bool:
    return RANK.index(Role(own)) >= RANK.index(Role(target)) and Role(own) in {
        Role.ADMINISTRATOR,
        Role.OWNER,
    }


def org_role(db: Session, user: User, organization_id: str) -> str | None:
    return db.scalar(
        select(OrganizationMember.role).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user.id,
        )
    )


def project_role(db: Session, user: User, project: Project) -> str | None:
    """Explicit membership wins. Organization owners and administrators inherit access."""
    direct = db.scalar(
        select(ProjectMember.role).where(
            ProjectMember.project_id == project.id, ProjectMember.user_id == user.id
        )
    )
    inherited = org_role(db, user, project.organization_id)
    if inherited in {Role.OWNER, Role.ADMINISTRATOR}:
        candidates = [r for r in (direct, Role.ADMINISTRATOR) if r]
        return max(candidates, key=lambda r: RANK.index(Role(r)))
    return direct


def require_project(db: Session, user: User, project_id: str, can: Can = Can.VIEW) -> Project:
    project = db.get(Project, project_id)
    role = project_role(db, user, project) if project and not project.deleted_at else None
    if project is None or role is None:
        # Same answer for "missing" and "not yours", so identifiers cannot be probed.
        raise NotFound("Project not found.")
    if can not in PROJECT_CAPABILITIES[role]:
        raise Forbidden(f"Your role in this project ({role.lower()}) does not allow this.")
    return project


def require_org(db: Session, user: User, organization_id: str, *roles: Role) -> str:
    role = org_role(db, user, organization_id)
    if role is None:
        raise NotFound("Organization not found.")
    if roles and role not in roles:
        raise Forbidden(f"Your organization role ({role.lower()}) does not allow this.")
    return role


def visible_projects(user: User):  # type: ignore[no-untyped-def]
    """Selectable of the project ids the user may see."""
    direct = select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)
    orgs = select(OrganizationMember.organization_id).where(
        OrganizationMember.user_id == user.id,
        OrganizationMember.role.in_([Role.OWNER, Role.ADMINISTRATOR]),
    )
    return select(Project.id).where(
        Project.deleted_at.is_(None), or_(Project.id.in_(direct), Project.organization_id.in_(orgs))
    )
