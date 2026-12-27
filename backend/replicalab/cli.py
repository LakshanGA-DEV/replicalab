"""Command line: serve, worker, migrate, demo, evaluate, backup, restore, verify, purge."""

from __future__ import annotations

import argparse
import json
import secrets
import sys
import time
from pathlib import Path
from typing import Any

from replicalab import __version__
from replicalab.core.config import ROOT, get_settings
from replicalab.core.observability import configure_logging


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")


def _serve(a: argparse.Namespace) -> None:
    import uvicorn

    migrate()
    uvicorn.run("replicalab.api.app:create_app", factory=True, host=a.host, port=a.port, workers=a.processes,
                log_config=None, server_header=False, proxy_headers=bool(a.trust_proxy),
                forwarded_allow_ips=a.trust_proxy or None)  # fmt: skip


def _worker(a: argparse.Namespace) -> None:
    from replicalab.execution.worker import WorkerProcess

    configure_logging()
    WorkerProcess(a.name, a.queues.split(",") if a.queues else None).run_forever()


def _finish(worker: Any, project_id: str, timeout: float = 900) -> None:
    """Works on the queue until the project has no open job, also when other workers help."""
    from sqlalchemy import select

    from replicalab.core.enums import JobState
    from replicalab.db.models import Job
    from replicalab.db.session import session_scope

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        worker.run_until_idle()
        with session_scope() as db:
            open_job = select(Job.id).where(
                Job.project_id == project_id, Job.state.in_([JobState.QUEUED, JobState.LEASED])
            )
            if db.scalar(open_job.limit(1)) is None:
                return
        time.sleep(0.5)
    raise SystemExit("The demonstration did not finish in time.")


def run_demo(email: str, password: str) -> dict[str, Any]:
    """The whole workflow, from paper to report, with real runs in the configured sandbox."""
    from sqlalchemy import select

    from replicalab.db.models import OrganizationMember, Project, User, VerificationResult
    from replicalab.db.session import session_scope
    from replicalab.demo import setup
    from replicalab.execution.worker import WorkerProcess
    from replicalab.services import accounts, artifacts, experiments, papers, reports

    worker = WorkerProcess("demo")
    with session_scope() as db:
        user = db.scalar(select(User).where(User.email == email)) or accounts.register(
            db, email, "Demo Researcher", password
        )
        db.flush()
        org = db.scalar(
            select(OrganizationMember.organization_id).where(OrganizationMember.user_id == user.id)
        )
        assert org is not None
        project_id = setup.create(db, user, org).id
    _finish(worker, project_id)
    with session_scope() as db:
        user, project = (
            db.scalars(select(User).where(User.email == email)).one(),
            db.get(Project, project_id),
        )
        assert project is not None
        m = papers.latest(db, project_id)
        if m is None:
            raise SystemExit("The demonstration paper could not be read.")
        papers.approve(db, m, user)
        suggestion = experiments.suggest_protocol(db, project)
        for target in suggestion["metrics"]:
            target["required"] = True
        protocol = experiments.create_protocol(
            db, project, user,
            {"metrics": suggestion["metrics"], "required_runs": 5,
             "conditions": ["dataset_identity", "split_match", "preprocessing_match", "model_match", "hyperparameters_match"]},
            note="Two percentage points on every metric of the main model.",
        )  # fmt: skip
        experiments.lock_protocol(db, protocol, user)
        from replicalab.db.models import Dataset, Repository

        data = (
            db.scalars(select(Dataset).where(Dataset.project_id == project_id)).one().versions[-1]
        )
        d = experiments.draft(db, project, data.id)
        first = experiments.create(db, project, user, name="Reconstruction from the paper", config=d.config, limits={},
                                   dataset_version_id=data.id)  # fmt: skip
        experiments.approve(db, project, first, user, protocol_id=protocol.id)
        if get_settings().sandbox == "docker":
            snapshot = (
                db.scalars(select(Repository).where(Repository.project_id == project_id))
                .one()
                .snapshots[-1]
            )
            artifacts.compare_snapshot(db, snapshot.id)
            config = d.config | {"framework": "repository", "entrypoint": "train.py",
                                 "arguments": ["--data", "{data}", "--output", "{output}", "--seed", "{seed}"]}  # fmt: skip
            second = experiments.create(db, project, user, name="The study's own code", config=config, limits={},
                                        dataset_version_id=data.id, snapshot_id=snapshot.id, parent_id=first.id,
                                        change_note="Runs train.py unchanged. It splits 75/25 instead of 80/20.")  # fmt: skip
            experiments.approve(
                db, project, second, user, protocol_id=protocol.id, accept_cost=True
            )
    _finish(worker, project_id)
    out: dict[str, Any] = {"project_id": project_id, "results": []}
    with session_scope() as db:
        user = db.scalars(select(User).where(User.email == email)).one()
        for v in db.scalars(select(VerificationResult).where(VerificationResult.project_id == project_id)
                            .order_by(VerificationResult.created_at)):  # fmt: skip
            r = reports.generate(db, v, user)
            out["results"].append({"outcome": v.outcome, "audit": v.audit_verdict, "report": r.version,
                                   "metrics": {c["metric"]: c.get("reproduced") for c in v.comparisons}})  # fmt: skip
    return out


def _demo(a: argparse.Namespace) -> None:
    migrate()
    password = a.password or secrets.token_urlsafe(12)
    result = run_demo(a.email, password)
    print(json.dumps(result, indent=2))
    if not a.password:
        print(f"\nIf this account is new, sign in as {a.email} with the password {password}")
    if not result["results"]:
        raise SystemExit("No experiment finished. Check that the sandbox image is built.")


def _evaluate(a: argparse.Namespace) -> None:
    from replicalab.evaluation import benchmark

    migrate()
    if a.split in {"papers", "repositories"}:
        from replicalab.core.errors import AppError
        from replicalab.evaluation import real_papers, real_repositories

        measure = real_papers.run_all if a.split == "papers" else real_repositories.run_all
        folder = Path(a.folder) if a.folder else None
        if folder:
            folder.mkdir(parents=True, exist_ok=True)
        try:
            print(json.dumps(measure(folder, save=not a.dry_run), indent=2))
        except AppError as exc:
            sys.exit(f"The published {a.split} could not be read: {exc.message}")
        return
    print(json.dumps(benchmark.run_all(a.split, save=not a.dry_run), indent=2))


def _operations(a: argparse.Namespace) -> None:
    from replicalab.services import operations

    if a.command == "backup":
        print(operations.backup(Path(a.folder), a.keep))
        return
    result = {
        "restore": lambda: operations.restore(Path(a.folder)),
        "verify": operations.verify_installation,
        "purge": lambda: operations.purge(a.days),
    }[a.command]()
    print(json.dumps(result, indent=2))
    if result.get("ok") is False:
        sys.exit(1)


def _openapi(a: argparse.Namespace) -> None:
    from replicalab.api.app import create_app

    Path(a.file).write_text(json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="replicalab", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve", help="Run migrations and start the API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--processes", type=int, default=1)
    s.add_argument(
        "--trust-proxy",
        default="",
        help="Address of the reverse proxy allowed to set X-Forwarded-For",
    )
    s.set_defaults(run=_serve)
    w = sub.add_parser("worker", help="Process background jobs and experiments")
    w.add_argument("--name", default="")
    w.add_argument("--queues", default="", help="processing,execution (default: both)")
    w.set_defaults(run=_worker)
    sub.add_parser("migrate", help="Apply database migrations").set_defaults(
        run=lambda _: migrate()
    )
    d = sub.add_parser("demo", help="Run the synthetic demonstration end to end")
    d.add_argument("--email", default="demo@replicalab.example")
    d.add_argument("--password", default="")
    d.set_defaults(run=_demo)
    e = sub.add_parser("evaluate", help="Measure extraction and decision quality")
    e.add_argument(
        "--split",
        choices=["development", "held-out", "papers", "repositories"],
        default="development",
        help="papers and repositories are downloaded from their publishers",
    )
    e.add_argument("--folder", default="", help="Keep the downloaded papers here")
    e.add_argument("--dry-run", action="store_true", help="Do not store the results")
    e.set_defaults(run=_evaluate)
    b = sub.add_parser("backup", help="Back up the database and all files")
    b.add_argument("folder")
    b.add_argument("--keep", type=int, default=14)
    r = sub.add_parser("restore", help="Restore a backup into an empty installation")
    r.add_argument("folder")
    v = sub.add_parser("verify", help="Check files and audit chains")
    g = sub.add_parser("purge", help="Erase deleted projects after the retention period")
    g.add_argument("--days", type=int, default=30)
    for x in (b, r, v, g):
        x.set_defaults(run=_operations)
    o = sub.add_parser("openapi", help="Write the API description to a file")
    o.add_argument("file")
    o.set_defaults(run=_openapi)
    a = p.parse_args(argv)
    a.run(a)


if __name__ == "__main__":
    main()
