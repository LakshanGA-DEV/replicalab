"""Report versions. A report is generated once from stored evidence and then never changes."""

from __future__ import annotations

from sqlalchemy.orm import Session

from replicalab.core.storage import Storage
from replicalab.db.models import GeneratedReport, User, VerificationResult
from replicalab.reporting import content, render
from replicalab.services import audit


def generate(db: Session, v: VerificationResult, user: User) -> GeneratedReport:
    version = audit.next_number(
        db, GeneratedReport.version, GeneratedReport.project_id == v.project_id
    )
    data = content.build(db, v, version)
    storage = Storage()
    html_digest, _ = storage.put_bytes(render.html(data))
    pdf_digest, _ = storage.put_bytes(render.pdf(data))
    report = GeneratedReport(
        project_id=v.project_id, verification_id=v.id, version=version, html_digest=html_digest,
        pdf_digest=pdf_digest, lineage=data["lineage"], lineage_complete=data["lineage_complete"],
        created_by=user.id,
    )  # fmt: skip
    db.add(report)
    db.flush()
    audit.record(db, v.project_id, "report.generated", f"Generated report version {version}.",
                 actor=user, subject=("report", report.id),
                 data={"html_sha256": html_digest, "pdf_sha256": pdf_digest,
                       "lineage_complete": report.lineage_complete})  # fmt: skip
    return report
