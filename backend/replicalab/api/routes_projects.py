"""Projects, members, comments, reviews, audit trail, dashboard and export."""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

from fastapi import APIRouter, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from replicalab.api import schemas as sc
from replicalab.api.deps import CurrentUser, Db, Paged
from replicalab.api.routes_account import _invitation, _keep_an_owner
from replicalab.core.enums import ACTIVE_EXPERIMENT_STATES, Role
from replicalab.core.errors import Conflict, Forbidden, NotFound
from replicalab.db.models import (
    AuditEvent,
    Comment,
    Dataset,
    Experiment,
    Invitation,
    Methodology,
    Notification,
    OrganizationMember,
    Paper,
    Project,
    ProjectMember,
    Repository,
    ReviewAssignment,
    User,
    VerificationResult,
    utcnow,
)
from replicalab.demo import setup as demo
from replicalab.services import access, accounts, audit, board, experiments, papers, verification
from replicalab.services.access import Can

router = APIRouter()


def project_out(db: Session, user: User, p: Project) -> sc.ProjectOut:
    role = access.project_role(db, user, p) or ""
    out = sc.ProjectOut.model_validate(p)
    out.role = role
    out.capabilities = sorted(access.PROJECT_CAPABILITIES.get(role, set()))
    return out


def _next_step(
    paper: Paper | None,
    m: Methodology | None,
    has_data: bool,
    last: Experiment | None,
    outcome: str | None,
) -> str:
    if m is None:
        if paper is None:
            return "Add a paper"
        return "The paper could not be read" if paper.state == "FAILED" else "Reading the paper"
    if not m.approved_at:
        return "Review the methodology"
    if not has_data:
        return "Attach the dataset"
    if last is None:
        return "Plan an experiment"
    if last.state == "APPROVAL_REQUIRED":
        return f"Approve experiment #{last.number}"
    if last.state == "BLOCKED":
        return f"Experiment #{last.number} is blocked"
    if last.state in ACTIVE_EXPERIMENT_STATES:
        return f"Experiment #{last.number} is running"
    return "Read the verification" if outcome else "Waiting for verification"


def _latest(db: Session, model: Any, project_id: str, order: Any) -> Any:
    return db.scalars(
        select(model).where(model.project_id == project_id).order_by(order.desc()).limit(1)
    ).first()


def card(db: Session, user: User, p: Project) -> sc.ProjectCard:
    paper = _latest(db, Paper, p.id, Paper.created_at)
    m = papers.latest(db, p.id)
    last = _latest(db, Experiment, p.id, Experiment.number)
    v = verification.latest_for_project(db, p.id)
    count = lambda *w: (
        db.scalar(select(func.count(Experiment.id)).where(Experiment.project_id == p.id, *w)) or 0
    )
    has_data = bool(db.scalar(select(Dataset.id).where(Dataset.project_id == p.id).limit(1)))
    return sc.ProjectCard(
        id=p.id, name=p.name, domain=p.domain, is_demo=p.is_demo, role=access.project_role(db, user, p) or "",
        updated_at=p.updated_at, paper_title=paper.title if paper else "", paper_state=paper.state if paper else None,
        methodology_version=m.version if m else None, methodology_approved=bool(m and m.approved_at),
        experiments=count(), active_experiments=count(Experiment.state.in_([str(s) for s in ACTIVE_EXPERIMENT_STATES])),
        outcome=v.outcome if v else None, next_step=_next_step(paper, m, has_data, last, v.outcome if v else None),
    )  # fmt: skip


@router.get("/dashboard", tags=["Projects"])
def dashboard(user: CurrentUser, db: Db) -> sc.DashboardOut:
    visible = access.visible_projects(user)
    rows = db.scalars(
        select(Project).where(Project.id.in_(visible)).order_by(Project.updated_at.desc()).limit(6)
    ).all()
    active = db.scalars(select(Experiment).where(Experiment.project_id.in_(visible), Experiment.state.in_(
        [str(s) for s in ACTIVE_EXPERIMENT_STATES] + ["APPROVAL_REQUIRED"])).order_by(Experiment.created_at.desc()).limit(8)).all()  # fmt: skip
    # The latest decision per experiment, so that repeated verification is counted once.
    newest = (select(VerificationResult.experiment_id, func.max(VerificationResult.created_at).label("at"))
              .where(VerificationResult.project_id.in_(visible)).group_by(VerificationResult.experiment_id).subquery())  # fmt: skip
    outcomes = db.execute(select(VerificationResult.outcome, func.count()).join(
        newest, (VerificationResult.experiment_id == newest.c.experiment_id) & (VerificationResult.created_at == newest.c.at)
    ).group_by(VerificationResult.outcome)).all()  # fmt: skip
    events = db.execute(select(AuditEvent, Project.name).join(Project, Project.id == AuditEvent.project_id).where(
        AuditEvent.project_id.in_(visible)).order_by(AuditEvent.created_at.desc()).limit(12)).all()  # fmt: skip
    count = lambda model: (
        db.scalar(select(func.count(model.id)).where(model.project_id.in_(visible))) or 0
    )
    names = {
        p.id: p.name
        for p in db.scalars(select(Project).where(Project.id.in_([e.project_id for e in active])))
    }
    return sc.DashboardOut(
        projects=[card(db, user, p) for p in rows],
        active_experiments=[{"id": e.id, "project_id": e.project_id, "project_name": names.get(e.project_id, ""),
                             "number": e.number, "name": e.name, "state": e.state, "runs_total": len(e.config["seeds"]),
                             "runs_done": sum(r.state not in {"PENDING", "RUNNING"} for r in e.runs)} for e in active],
        outcomes={k: int(n) for k, n in outcomes},
        activity=[{"id": e.id, "project_id": e.project_id, "project_name": name, "action": e.action, "summary": e.summary,
                   "actor": e.actor_name, "at": e.created_at.isoformat()} for e, name in events],
        workers=experiments.online_workers(db),
        counts={"projects": db.scalar(select(func.count()).select_from(visible.subquery())) or 0, "papers": count(Paper),
                "datasets": count(Dataset), "repositories": count(Repository), "experiments": count(Experiment)},
    )  # fmt: skip


@router.get("/projects", tags=["Projects"])
def list_projects(user: CurrentUser, db: Db, page: Paged, q: str = "") -> sc.Page[sc.ProjectCard]:
    where: list[Any] = [Project.id.in_(access.visible_projects(user))]
    if q.strip():
        like = f"%{q.strip()[:100]}%"
        titles = select(Paper.project_id).where(Paper.title.ilike(like))
        where.append(
            or_(Project.name.ilike(like), Project.domain.ilike(like), Project.id.in_(titles))
        )
    total = db.scalar(select(func.count(Project.id)).where(*where)) or 0
    rows = db.scalars(
        select(Project)
        .where(*where)
        .order_by(Project.updated_at.desc())
        .limit(page.limit)
        .offset(page.offset)
    )
    return sc.Page(
        items=[card(db, user, p) for p in rows], total=total, limit=page.limit, offset=page.offset
    )


def _home_org(db: Session, user: User, organization_id: str | None) -> str:
    if organization_id:
        access.require_org(
            db, user, organization_id, Role.OWNER, Role.ADMINISTRATOR, Role.RESEARCHER
        )
        return organization_id
    found = db.scalar(select(OrganizationMember.organization_id).where(
        OrganizationMember.user_id == user.id, OrganizationMember.role != Role.VIEWER, OrganizationMember.role != Role.REVIEWER)
        .order_by(OrganizationMember.created_at).limit(1))  # fmt: skip
    if found is None:
        raise Forbidden("You are not allowed to create projects in any organization.")
    return found


@router.post("/projects", status_code=201, tags=["Projects"])
def create_project(body: sc.ProjectIn, user: CurrentUser, db: Db) -> sc.ProjectOut:
    values = body.model_dump(exclude={"organization_id"})
    p = Project(organization_id=_home_org(db, user, body.organization_id), **values)
    db.add(p)
    db.flush()
    db.add(ProjectMember(project_id=p.id, user_id=user.id, role=Role.OWNER))
    audit.record(
        db,
        p.id,
        "project.created",
        f"Created the project “{p.name}”.",
        actor=user,
        subject=("project", p.id),
    )
    db.commit()
    return project_out(db, user, p)


@router.post("/projects/demo", status_code=201, tags=["Projects"])
def create_demo(user: CurrentUser, db: Db) -> sc.ProjectOut:
    """A project with the synthetic paper, dataset and code. Nothing is approved or run yet."""
    p = demo.create(db, user, _home_org(db, user, None))
    db.commit()
    return project_out(db, user, p)


@router.get("/projects/{project_id}", tags=["Projects"])
def get_project(project_id: str, user: CurrentUser, db: Db) -> sc.ProjectOut:
    return project_out(db, user, access.require_project(db, user, project_id))


@router.patch("/projects/{project_id}", tags=["Projects"])
def update_project(
    project_id: str, body: sc.ProjectPatch, user: CurrentUser, db: Db
) -> sc.ProjectOut:
    p = access.require_project(db, user, project_id, Can.MANAGE)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        if value is not None or key == "monthly_cpu_seconds":
            setattr(p, key, value)
    audit.record(
        db,
        p.id,
        "project.updated",
        "Changed the project settings.",
        actor=user,
        subject=("project", p.id),
        data=changes,
    )
    db.commit()
    return project_out(db, user, p)


@router.delete("/projects/{project_id}", status_code=204, tags=["Projects"])
def delete_project(project_id: str, confirm: str, user: CurrentUser, db: Db) -> None:
    """Hides the project at once. `replicalab purge` erases it after the retention period."""
    p = access.require_project(db, user, project_id, Can.DELETE)
    if confirm != p.name:
        raise Conflict("Type the exact project name to confirm.", code="confirmation_required")
    if db.scalar(select(Experiment.id).where(Experiment.project_id == p.id, Experiment.state.in_(
            [str(s) for s in ACTIVE_EXPERIMENT_STATES])).limit(1)):  # fmt: skip
        raise Conflict("Cancel the active experiments first.")
    p.deleted_at = utcnow()
    audit.record(
        db, p.id, "project.deleted", "Deleted the project.", actor=user, subject=("project", p.id)
    )
    db.commit()


@router.get("/projects/{project_id}/overview", tags=["Projects"])
def overview(project_id: str, user: CurrentUser, db: Db) -> sc.OverviewOut:
    p = access.require_project(db, user, project_id)
    paper = _latest(db, Paper, p.id, Paper.created_at)
    m = papers.latest(db, p.id)
    data = _latest(db, Dataset, p.id, Dataset.created_at)
    repo = _latest(db, Repository, p.id, Repository.created_at)
    last = _latest(db, Experiment, p.id, Experiment.number)
    v = verification.latest_for_project(db, p.id)
    root = f"/app/projects/{p.id}"
    steps: list[sc.StepOut] = []

    def step(key: str, label: str, state: str, detail: str, link: str) -> None:
        steps.append(
            sc.StepOut(key=key, label=label, state=state, detail=detail, link=f"{root}/{link}")
        )

    if paper is None:
        step(
            "paper",
            "Paper",
            "done" if m else "current",
            "Entered by hand" if m else "Add a PDF, a DOI or an arXiv link",
            "paper",
        )
    elif paper.state == "FAILED":
        step("paper", "Paper", "problem", paper.error, "paper")
    else:
        ready = paper.state in {"REVIEW_REQUIRED", "COMPLETED"}
        step(
            "paper",
            "Paper",
            "done" if ready else "current",
            f"{paper.page_count} pages read" if ready else "Reading",
            "paper",
        )
    if m is None:
        step("methodology", "Methodology", "todo", "Follows from the paper", "methodology")
    else:
        step("methodology", "Methodology", "done" if m.approved_at else "current",
             f"Version {m.version} " + ("approved" if m.approved_at else "needs your review"), "methodology")  # fmt: skip
    ready_for_data = bool(m and m.approved_at)
    step("dataset", "Dataset", "done" if data else "current" if ready_for_data else "todo",
         data.name if data else "Attach the data file", "datasets")  # fmt: skip
    if last is None:
        step(
            "experiment",
            "Experiment",
            "current" if data and ready_for_data else "todo",
            "Plan and approve a run",
            "experiments",
        )
    else:
        bad = last.state in {"FAILED", "TIMED_OUT", "BLOCKED"}
        step("experiment", "Experiment", "done" if last.state == "COMPLETED" else "problem" if bad else "current",
             f"#{last.number} {last.state.replace('_', ' ').lower()}", f"experiments/{last.id}")  # fmt: skip
    step("verification", "Verification", "done" if v else "todo",
         v.outcome.replace("_", " ").lower() if v else "Follows from a completed experiment", "verification")  # fmt: skip
    dv = data.versions[-1] if data and data.versions else None
    snap = repo.snapshots[-1] if repo and repo.snapshots else None
    exp = db.get(Experiment, v.experiment_id) if v else None
    count = lambda model: (
        db.scalar(select(func.count(model.id)).where(model.project_id == p.id)) or 0
    )
    return sc.OverviewOut(
        project=project_out(db, user, p), steps=steps,
        paper={"id": paper.id, "title": paper.title, "authors": paper.authors, "year": paper.year, "doi": paper.doi,
               "arxiv_id": paper.arxiv_id, "state": paper.state, "is_synthetic": paper.is_synthetic} if paper else None,
        dataset={"id": dv.id, "name": data.name, "rows": dv.rows, "columns": dv.columns, "target": dv.target,
                 "warnings": sum(c["state"] in {"WARNING", "DETECTED"} for c in dv.analysis["checks"])} if dv else None,
        repository={"id": snap.id, "name": repo.name, "commit": snap.commit_sha,
                    "mismatches": snap.comparison.get("mismatches", 0)} if snap else None,
        latest_experiment={"id": last.id, "number": last.number, "name": last.name, "state": last.state} if last else None,
        latest_verification={"id": v.id, "outcome": v.outcome, "rationale": v.rationale, "audit_verdict": v.audit_verdict,
                             "comparisons": v.comparisons, "experiment_id": v.experiment_id,
                             "experiment_number": exp.number if exp else 0,
                             "criteria": [{"label": c.label, "state": c.state, "level": c.level} for c in v.criteria]} if v else None,
        counts={"papers": count(Paper), "datasets": count(Dataset), "repositories": count(Repository),
                "experiments": count(Experiment), "comments": count(Comment)},
        workflow=board.workflow(db, root, paper, m, exp or last),
        board={
            "specification": board.specification(m) if m else None,
            "source": board.source_of(paper) if paper else None,
            "parts": board.paper_parts(db, paper) if paper else {"tables": [], "figures": []},
            "dataset": board.dataset_of(dv) if dv else None,
            "repository": board.repository_of(snap) if snap else None,
            "events": board.events(db, p.id),
        },
    )  # fmt: skip


# --- Members ---


@router.get("/projects/{project_id}/members", tags=["Collaboration"])
def members(project_id: str, user: CurrentUser, db: Db) -> list[sc.MemberOut]:
    access.require_project(db, user, project_id)
    rows = db.scalars(
        select(ProjectMember)
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.created_at)
    )
    return [
        sc.MemberOut(
            user_id=r.user_id,
            name=r.user.name,
            email=r.user.email,
            role=r.role,
            joined_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/projects/{project_id}/invitations", tags=["Collaboration"])
def project_invitations(project_id: str, user: CurrentUser, db: Db) -> list[sc.InvitationOut]:
    access.require_project(db, user, project_id, Can.MANAGE)
    return [_invitation(i) for i in db.scalars(select(Invitation).where(
        Invitation.project_id == project_id, Invitation.status == "PENDING"))]  # fmt: skip


@router.post("/projects/{project_id}/invitations", status_code=201, tags=["Collaboration"])
def invite(project_id: str, body: sc.MemberIn, user: CurrentUser, db: Db) -> sc.InvitationOut:
    p = access.require_project(db, user, project_id, Can.MANAGE)
    if not access.may_grant(access.project_role(db, user, p) or "VIEWER", body.role):
        raise Forbidden("You cannot give a role above your own.")
    email = accounts.normalize_email(body.email)
    person = db.scalar(select(User).where(User.email == email))
    if person and access.project_role(db, person, p):
        raise Conflict("This person already has access.")
    if db.scalar(
        select(Invitation.id).where(
            Invitation.project_id == p.id, Invitation.email == email, Invitation.status == "PENDING"
        )
    ):
        raise Conflict("This person has already been invited.")
    i = Invitation(project_id=p.id, email=email, role=body.role, invited_by=user.id)
    db.add(i)
    db.flush()
    if person:
        db.add(Notification(user_id=person.id, project_id=None, title=f"{user.name} invited you to “{p.name}”",
                            link="/app/collaborators"))  # fmt: skip
    audit.record(
        db,
        p.id,
        "invitation.sent",
        f"Invited {email} as {body.role.lower()}.",
        actor=user,
        subject=("invitation", i.id),
    )
    db.commit()
    return _invitation(i)


@router.delete(
    "/projects/{project_id}/invitations/{invitation_id}", status_code=204, tags=["Collaboration"]
)
def withdraw(project_id: str, invitation_id: str, user: CurrentUser, db: Db) -> None:
    access.require_project(db, user, project_id, Can.MANAGE)
    i = db.get(Invitation, invitation_id)
    if i is None or i.project_id != project_id or i.status != "PENDING":
        raise NotFound("Invitation not found.")
    i.status = "WITHDRAWN"
    audit.record(
        db,
        project_id,
        "invitation.withdrawn",
        f"Withdrew the invitation to {i.email}.",
        actor=user,
        subject=("invitation", i.id),
    )
    db.commit()


def _member(db: Session, project_id: str, user_id: str) -> ProjectMember:
    row = db.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id, ProjectMember.user_id == user_id
        )
    )
    if row is None:
        raise NotFound("Member not found.")
    return row


@router.patch("/projects/{project_id}/members/{user_id}", tags=["Collaboration"])
def change_role(
    project_id: str, user_id: str, body: sc.RoleIn, user: CurrentUser, db: Db
) -> list[sc.MemberOut]:
    p = access.require_project(db, user, project_id, Can.MANAGE)
    own, row = access.project_role(db, user, p) or "VIEWER", _member(db, project_id, user_id)
    if not access.may_grant(own, body.role) or not access.may_grant(own, row.role):
        raise Forbidden("You cannot change this role.")
    if body.role != Role.OWNER:
        _keep_an_owner(db, ProjectMember, ProjectMember.project_id == project_id, row)
    before, row.role = row.role, body.role
    audit.record(db, project_id, "member.role_changed", f"Changed the role of {row.user.name}.", actor=user,
                 subject=("user", user_id), data={"from": before, "to": body.role})  # fmt: skip
    db.commit()
    return members(project_id, user, db)


@router.delete("/projects/{project_id}/members/{user_id}", status_code=204, tags=["Collaboration"])
def remove_member(project_id: str, user_id: str, user: CurrentUser, db: Db) -> None:
    p = access.require_project(db, user, project_id)
    row = _member(db, project_id, user_id)
    if user_id != user.id and not access.may_grant(
        access.project_role(db, user, p) or "VIEWER", row.role
    ):
        raise Forbidden("You cannot remove this person.")
    _keep_an_owner(db, ProjectMember, ProjectMember.project_id == project_id, row)
    db.delete(row)
    audit.record(
        db,
        project_id,
        "member.removed",
        f"Removed {row.user.name} from the project.",
        actor=user,
        subject=("user", user_id),
    )
    db.commit()


# --- Comments and reviews ---


@router.get("/projects/{project_id}/comments", tags=["Collaboration"])
def comments(
    project_id: str, user: CurrentUser, db: Db, subject_id: str = ""
) -> list[sc.CommentOut]:
    access.require_project(db, user, project_id)
    where = [Comment.project_id == project_id] + (
        [Comment.subject_id == subject_id] if subject_id else []
    )
    rows = db.scalars(select(Comment).where(*where).order_by(Comment.created_at).limit(500))
    return [sc.CommentOut(id=c.id, subject_type=c.subject_type, subject_id=c.subject_id, body=c.body, author=c.author.name,
                          author_id=c.author_id, created_at=c.created_at) for c in rows]  # fmt: skip


@router.post("/projects/{project_id}/comments", status_code=201, tags=["Collaboration"])
def add_comment(
    project_id: str, body: sc.CommentIn, user: CurrentUser, db: Db
) -> list[sc.CommentOut]:
    access.require_project(db, user, project_id, Can.COMMENT)
    db.add(Comment(project_id=project_id, author_id=user.id, **body.model_dump()))
    audit.record(db, project_id, "comment.added", f"Commented on the {body.subject_type}.", actor=user,
                 subject=(body.subject_type, body.subject_id))  # fmt: skip
    db.commit()
    return comments(project_id, user, db, body.subject_id)


@router.get("/projects/{project_id}/reviews", tags=["Collaboration"])
def reviews(project_id: str, user: CurrentUser, db: Db) -> list[sc.ReviewOut]:
    access.require_project(db, user, project_id)
    rows = db.scalars(select(ReviewAssignment).where(ReviewAssignment.project_id == project_id)
                      .order_by(ReviewAssignment.created_at.desc()))  # fmt: skip
    return [sc.ReviewOut(id=r.id, reviewer_id=r.reviewer_id, reviewer=r.reviewer.name, subject_type=r.subject_type,
                         subject_id=r.subject_id, decision=r.decision, feedback=r.feedback, created_at=r.created_at,
                         decided_at=r.decided_at) for r in rows]  # fmt: skip


@router.post("/projects/{project_id}/reviews", status_code=201, tags=["Collaboration"])
def assign_review(
    project_id: str, body: sc.ReviewIn, user: CurrentUser, db: Db
) -> list[sc.ReviewOut]:
    p = access.require_project(db, user, project_id, Can.EDIT)
    reviewer = db.get(User, body.reviewer_id)
    role = access.project_role(db, reviewer, p) if reviewer else None
    if reviewer is None or role is None or Can.REVIEW not in access.PROJECT_CAPABILITIES[role]:
        raise Conflict("Choose a member who may review: a reviewer, an administrator or an owner.")
    subject = (
        db.get(Methodology, body.subject_id)
        if body.subject_type == "methodology"
        else db.get(Experiment, body.subject_id)
    )
    if subject is None or subject.project_id != project_id:
        raise NotFound("There is nothing to review with this identifier.")
    db.add(ReviewAssignment(project_id=project_id, assigned_by=user.id, **body.model_dump()))
    db.add(Notification(user_id=reviewer.id, project_id=project_id, title=f"{user.name} asked for your review",
                        body=f"Please review the {body.subject_type}.", link=f"/app/projects/{project_id}/audit"))  # fmt: skip
    audit.record(db, project_id, "review.requested", f"Asked {reviewer.name} to review the {body.subject_type}.", actor=user,
                 subject=(body.subject_type, body.subject_id))  # fmt: skip
    db.commit()
    return reviews(project_id, user, db)


@router.post("/projects/{project_id}/reviews/{review_id}", tags=["Collaboration"])
def decide_review(
    project_id: str, review_id: str, body: sc.ReviewDecisionIn, user: CurrentUser, db: Db
) -> list[sc.ReviewOut]:
    access.require_project(db, user, project_id, Can.REVIEW)
    r = db.get(ReviewAssignment, review_id)
    if r is None or r.project_id != project_id or r.reviewer_id != user.id:
        raise NotFound("Review not found.")
    if r.decision != "PENDING":
        raise Conflict("This review was already submitted.")
    r.decision, r.feedback, r.decided_at = body.decision, body.feedback, utcnow()
    audit.record(db, project_id, "review.submitted", f"Review: {body.decision.replace('_', ' ').lower()}.", actor=user,
                 subject=(r.subject_type, r.subject_id), data={"feedback": body.feedback})  # fmt: skip
    db.add(Notification(user_id=r.assigned_by, project_id=project_id, title=f"{user.name} finished a review",
                        body=body.feedback[:300], link=f"/app/projects/{project_id}/audit"))  # fmt: skip
    db.commit()
    return reviews(project_id, user, db)


# --- Audit trail and export ---


@router.get("/projects/{project_id}/audit", tags=["Audit"])
def audit_events(
    project_id: str, user: CurrentUser, db: Db, page: Paged, action: str = ""
) -> sc.Page[sc.AuditEventOut]:
    access.require_project(db, user, project_id)
    where = [AuditEvent.project_id == project_id] + (
        [AuditEvent.action.startswith(action, autoescape=True)] if action else []
    )
    total = db.scalar(select(func.count(AuditEvent.id)).where(*where)) or 0
    rows = db.scalars(
        select(AuditEvent)
        .where(*where)
        .order_by(AuditEvent.sequence.desc())
        .limit(page.limit)
        .offset(page.offset)
    )
    return sc.Page(
        items=[sc.AuditEventOut.model_validate(r) for r in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/projects/{project_id}/audit/verify", tags=["Audit"])
def verify_audit(project_id: str, user: CurrentUser, db: Db) -> sc.ChainOut:
    access.require_project(db, user, project_id)
    return sc.ChainOut(**audit.verify_chain(db, project_id))


@router.get("/projects/{project_id}/export", tags=["Projects"])
def export(project_id: str, user: CurrentUser, db: Db) -> Response:
    """Every record of the project as JSON, with one manifest per verification."""
    p = access.require_project(db, user, project_id)
    from sqlalchemy import inspect as describe

    def plain(row: Any) -> dict[str, Any]:
        return {c.key: getattr(row, c.key) for c in describe(type(row)).column_attrs}

    data: dict[str, Any] = {"schema": "replicalab.project/1", "project": plain(p)}
    for name, model in (("papers", Paper), ("methodologies", Methodology), ("datasets", Dataset),
                        ("repositories", Repository), ("experiments", Experiment),
                        ("verifications", VerificationResult), ("comments", Comment), ("audit_events", AuditEvent)):  # fmt: skip
        data[name] = [
            plain(r)
            for r in db.scalars(
                select(model).where(model.project_id == p.id).order_by(model.created_at)
            )
        ]
    for m, row in zip(data["methodologies"], db.scalars(select(Methodology).where(Methodology.project_id == p.id)
                                                        .order_by(Methodology.created_at)), strict=True):  # fmt: skip
        m["fields"], m["results"] = papers.fields_of(row), papers.published_of(row)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.json", json.dumps(data, indent=2, default=str))
        for v in db.scalars(
            select(VerificationResult).where(VerificationResult.project_id == p.id)
        ):
            z.writestr(
                f"manifests/{v.id}.json",
                json.dumps(verification.build_manifest(db, v), indent=2, default=str),
            )
    audit.record(
        db, p.id, "project.exported", "Exported the project.", actor=user, subject=("project", p.id)
    )
    db.commit()
    return Response(out.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="replicalab-{p.id[:8]}.zip"'})  # fmt: skip
