"""In-app notifications for project members."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from replicalab.db.models import Notification, ProjectMember


def notify_project(
    db: Session,
    project_id: str,
    title: str,
    *,
    body: str = "",
    link: str = "",
    level: str = "info",
    exclude: str = "",
) -> None:
    members = db.scalars(
        select(ProjectMember.user_id).where(ProjectMember.project_id == project_id)
    )
    for user_id in members:
        if user_id != exclude:
            db.add(
                Notification(
                    user_id=user_id,
                    project_id=project_id,
                    title=title,
                    body=body,
                    link=link,
                    level=level,
                )
            )
