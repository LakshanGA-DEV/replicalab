"""Runs one approved experiment from queue to stored results."""

from __future__ import annotations

import json
import logging
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from replicalab import __version__
from replicalab.artifacts import datasets as ds
from replicalab.artifacts import repository as rp
from replicalab.core.config import get_settings
from replicalab.core.enums import ExperimentState as E
from replicalab.core.enums import RunState as R
from replicalab.core.errors import Conflict
from replicalab.core.storage import Storage
from replicalab.db.models import (
    Artifact,
    DatasetVersion,
    EvaluationResult,
    ExecutionEnvironment,
    Experiment,
    ExperimentRun,
    Project,
    RepositorySnapshot,
    TrainingMetric,
    utcnow,
)
from replicalab.db.session import session_scope
from replicalab.execution import outputs
from replicalab.execution.sandbox import RunResult, RunSpec, Sandbox
from replicalab.planning.config import Limits
from replicalab.services import audit, notify, usage

log = logging.getLogger("replicalab.executor")
ACTIVE = {E.PROVISIONING, E.PREPARING, E.RUNNING, E.COLLECTING, E.EVALUATING}


class LiveRun:
    """Writes partial logs about once a second and answers "should this run stop?"."""

    def __init__(self, run_id: str, experiment_id: str, still_ours: Callable[[], bool]) -> None:
        self.run_id, self.experiment_id = run_id, experiment_id
        self.still_ours = still_ours
        self.lines: dict[str, list[str]] = {"stdout": [], "stderr": []}
        self.phase: dict[str, Any] = {}
        self._size = 0
        self._next = 0.0
        self._stop = False

    def line(self, stream: str, text: str) -> None:
        if stream == "stdout" and text.startswith("@@progress "):
            try:
                data = json.loads(text.removeprefix("@@progress "))
                self.phase = {outputs.words(k, 20): outputs.small(v)
                              for k, v in list(data.items())[:8]}  # fmt: skip
            except (ValueError, AttributeError, RecursionError):
                pass
            return
        if self._size < 200_000:
            self.lines[stream].append(text)
            self._size += len(text)

    def stop(self) -> bool:
        now = time.monotonic()
        if now < self._next or self._stop:
            return self._stop
        self._next = now + 1.0
        with session_scope() as db:
            exp, run = db.get(Experiment, self.experiment_id), db.get(ExperimentRun, self.run_id)
            assert exp is not None and run is not None
            run.stdout = "\n".join(self.lines["stdout"])
            run.stderr = "\n".join(self.lines["stderr"])
            run.details = {**run.details, "progress": self.phase}
            self._stop = exp.cancel_requested or not self.still_ours()
        return self._stop


def write_inputs(db: Session, exp: Experiment, target: Path) -> None:
    storage = Storage()
    version = db.get(DatasetVersion, exp.dataset_version_id)
    assert version is not None
    if not storage.verify(version.digest):
        raise Conflict("The dataset file is missing or changed.", code="artifact_missing")
    target.mkdir(parents=True)
    if version.filename.lower().endswith(".gz"):
        frame = ds.load(storage.path(version.digest), version.filename)
        frame.to_csv(target / "data.csv", index=False, sep=exp.config["separator"])
    else:
        shutil.copyfile(storage.path(version.digest), target / "data.csv")
    (target / "config.json").write_text(json.dumps(exp.config, sort_keys=True))
    if exp.config["framework"] == "repository":
        snapshot = db.get(RepositorySnapshot, exp.snapshot_id)
        assert snapshot is not None
        rp.extract_to(storage.path(snapshot.archive_digest), target / "source")
    for path in [target, *target.rglob("*")]:
        path.chmod(0o755 if path.is_dir() else 0o644)


def execute(
    experiment_id: str, sandbox: Sandbox, worker: str, still_ours: Callable[[], bool]
) -> None:
    """Every stage commits. A crash therefore loses at most the run that was in progress."""
    root = get_settings().runtime_dir.resolve() / experiment_id
    with session_scope() as db:
        exp = db.get(Experiment, experiment_id)
        assert exp is not None
        if exp.state in ACTIVE:
            audit.transition(db, exp, E.QUEUED, actor=worker,
                             reason="The previous worker stopped. Finished runs are kept.")  # fmt: skip
            for r in exp.runs:
                if r.state == R.RUNNING:
                    r.state = R.PENDING
        if exp.state != E.QUEUED:
            return
        if not exp.approved_at or not exp.protocol_id:
            raise Conflict("The experiment has not been approved.", code="not_approved")
        if audit.digest_of(exp.config) != exp.config_digest:
            audit.transition(db, exp, E.FAILED, reason="The configuration changed after approval.")
            return
        audit.transition(db, exp, E.PROVISIONING, reason="Checking the sandbox", actor=worker)
        exp.started_at = exp.started_at or utcnow()
        image = exp.plan["image"]
        limits = Limits.model_validate(exp.limits)
        trusted = exp.config["framework"] != "repository"
    ready, problem = sandbox.probe(image)
    if not ready:
        _end(experiment_id, E.FAILED, f"Unavailable: {problem}")
        return
    described = sandbox.describe(image)
    with session_scope() as db:
        exp = db.get(Experiment, experiment_id)
        assert exp is not None
        if exp.environment_id is None:
            env = ExecutionEnvironment(
                isolation=described["isolation"], image=described["image"],
                image_digest=described["image_digest"],
                restrictions={**exp.limits, "engine": described["engine"]},
            )  # fmt: skip
            db.add(env)
            db.flush()
            exp.environment_id = env.id
        audit.transition(db, exp, E.PREPARING, reason="Writing the inputs", actor=worker)
        sandbox.remove_tree(root, image) if root.exists() else None
        root.mkdir(parents=True, mode=0o700)
        write_inputs(db, exp, root / "input")
        audit.transition(db, exp, E.RUNNING, reason="Running", actor=worker)
        pending = [(r.id, r.seed) for r in exp.runs if r.state == R.PENDING]
    try:
        for run_id, seed in pending:
            if not still_ours():
                return
            with session_scope() as db:
                exp, run = db.get(Experiment, experiment_id), db.get(ExperimentRun, run_id)
                assert exp is not None and run is not None
                if exp.cancel_requested:
                    break
                run.state, run.started_at = R.RUNNING, utcnow()
                run.attempt += 1
                attempt = run.attempt
            folder = root / f"seed-{seed}-{attempt}"
            (folder / "output").mkdir(parents=True)
            live = LiveRun(run_id, experiment_id, still_ours)
            result = sandbox.run(
                RunSpec(f"replicalab-{experiment_id[:12]}-{seed}", seed, image, root / "input",
                        folder / "output", limits, trusted),
                live.line, live.stop,
            )  # fmt: skip
            if not still_ours():
                return
            _store_run(run_id, result, folder / "output", limits)
            sandbox.remove_tree(folder, image)
            if result.reason in {"cancelled", "unavailable"}:
                break
        _finish(experiment_id, worker)
    finally:
        sandbox.remove_tree(root, image)


def _store_run(run_id: str, result: RunResult, output: Path, limits: Limits) -> None:
    states = {"ok": R.COMPLETED, "timeout": R.TIMED_OUT, "cancelled": R.CANCELLED}
    storage = Storage()
    with session_scope() as db:
        run = db.get(ExperimentRun, run_id)
        assert run is not None
        exp = db.get(Experiment, run.experiment_id)
        assert exp is not None
        stored, problems = outputs.collect(output, storage, limits.artifact_mb * 1024 * 1024)
        names = {s["name"]: s for s in stored}
        state, message = states.get(result.reason, R.FAILED), result.message
        reported: dict[str, Any] = {}
        details: dict[str, Any] = {"reason": result.reason, "collection": problems}
        if state == R.COMPLETED:
            if "metrics.json" in names:
                try:
                    data = outputs.read_json(storage.read(names["metrics.json"]["digest"]))
                    reported = data if isinstance(data, dict) else {}
                except ValueError as exc:
                    problems.append(f"metrics.json is not valid: {exc}")
            if "predictions.csv" not in names and not outputs.mapping(reported.get("metrics")):
                state, message = R.FAILED, "The run ended without predictions or metrics."
        run.exit_code, run.failure = result.exit_code, "" if state == R.COMPLETED else message
        run.stdout, run.stderr = result.stdout, result.stderr
        run.usage, run.finished_at = result.usage, utcnow()
        run.reported_metrics = {
            k: v for k, v in ((k, outputs.finite(v)) for k, v in
                              list(outputs.mapping(reported.get("metrics")).items())[:60])
            if v is not None
        }  # fmt: skip
        classes = reported.get("classes")
        details |= {
            "classes": outputs.listing(classes, 200) if isinstance(classes, list) else None,
            "rows_dropped": outputs.finite(reported.get("rows_dropped")),
            "fit_seconds": outputs.finite(reported.get("fit_seconds")),
            "features": outputs.listing(reported.get("features"), 2000),
        }
        for item in stored:
            db.add(Artifact(run_id=run.id, **item))
        if "curves.csv" in names:
            for point in outputs.curves(storage.read(names["curves.csv"]["digest"])):
                db.add(TrainingMetric(run_id=run.id, **point))
        if state == R.COMPLETED and "split.json" in names:
            details["split_overlap"] = _overlap(
                db, exp, storage.read(names["split.json"]["digest"])
            )
        run.details, run.state = details, state
        env = db.get(ExecutionEnvironment, exp.environment_id)
        if env and not env.packages and "environment.json" in names:
            try:
                seen = outputs.read_json(storage.read(names["environment.json"]["digest"]))
            except ValueError:
                seen = {}
            if isinstance(seen, dict):
                env.python_version = outputs.words(seen.get("python", ""), 40)
                env.packages = {k: outputs.words(v, 40) for k, v in
                                list(outputs.mapping(seen.get("packages")).items())[:200]}  # fmt: skip
                env.hardware = {k: outputs.small(seen.get(k)) for k in
                                ("cpu", "cpu_count", "machine", "platform", "gpu")}  # fmt: skip
        project = db.get(Project, exp.project_id)
        assert project is not None
        usage.record_usage(
            db, organization_id=project.organization_id, project_id=project.id,
            user_id=exp.approved_by, kind="compute", subject_id=run.id,
            cpu_seconds=result.usage.get("cpu_seconds") or 0.0,
            wall_seconds=result.usage.get("wall_seconds") or 0.0,
            peak_memory_mb=result.usage.get("peak_memory_mb") or 0.0,
            storage_bytes=sum(s["size"] for s in stored),
        )  # fmt: skip


def _overlap(db: Session, exp: Experiment, raw: bytes) -> int | None:
    version = db.get(DatasetVersion, exp.dataset_version_id)
    assert version is not None
    try:
        folds: Any = outputs.read_json(raw)
        frame = ds.load(Storage().path(version.digest), version.filename)
        target = exp.config.get("target") or version.target
        unused = exp.config.get("drop_columns") or []
        return max(ds.split_overlap(frame, target, f["train"], f["test"], unused) for f in folds)
    except (ValueError, KeyError, TypeError, IndexError):
        return None


def _finish(experiment_id: str, worker: str) -> None:
    storage = Storage()
    with session_scope() as db:
        exp = db.get(Experiment, experiment_id)
        assert exp is not None
        done = [r for r in exp.runs if r.state == R.COMPLETED]
        if not done:
            states = {r.state for r in exp.runs}
            reason = next((r.failure for r in exp.runs if r.failure), "No run completed.")
            if exp.cancel_requested or states <= {R.CANCELLED, R.PENDING}:
                ending, reason = E.CANCELLED, "Cancelled by a project member."
            elif R.TIMED_OUT in states and R.FAILED not in states:
                ending = E.TIMED_OUT
            else:
                ending = E.FAILED
                if any(r.details.get("reason") == "unavailable" for r in exp.runs):
                    reason = f"Unavailable: {reason}"
            _close(db, exp, ending, reason)
            return
        if exp.cancel_requested:
            _close(db, exp, E.CANCELLED, "Cancelled. Finished runs are kept but not evaluated.")
            return
        audit.transition(db, exp, E.COLLECTING, reason="Checking stored artifacts", actor=worker)
        for r in done:
            for a in r.artifacts:
                if not storage.verify(a.digest):
                    _close(db, exp, E.FAILED, f"The artifact {a.name} was not stored completely.")
                    return
    with session_scope() as db:
        exp = db.get(Experiment, experiment_id)
        assert exp is not None
        audit.transition(db, exp, E.EVALUATING, reason="Recomputing metrics", actor=worker)
        db.commit()
        from replicalab.services import experiments

        assert exp.protocol_id
        protocol = experiments.get_protocol(db, exp.project_id, exp.protocol_id)
        wanted = [m["metric"] for m in protocol.definition["metrics"]]
        problems = []
        for r in exp.runs:
            if r.state != R.COMPLETED or r.metrics:
                continue
            found = next((a for a in r.artifacts if a.kind == "predictions"), None)
            try:
                rows = outputs.evaluate(
                    storage.read(found.digest) if found else None, {"metrics": r.reported_metrics},
                    task=exp.config["task"], positive=exp.config["positive_label"], wanted=wanted,
                    classes=r.details.get("classes"),
                )  # fmt: skip
            except ValueError as exc:
                problems.append(f"Seed {r.seed}: {exc}")
                continue
            for row in rows:
                db.add(EvaluationResult(run_id=r.id, **row))
        db.flush()
        reason = (
            f"{sum(r.state == R.COMPLETED for r in exp.runs)} of {len(exp.runs)} runs completed."
        )
        _close(db, exp, E.COMPLETED, " ".join([reason, *problems]))


def _end(experiment_id: str, state: E, reason: str) -> None:
    with session_scope() as db:
        exp = db.get(Experiment, experiment_id)
        assert exp is not None
        _close(db, exp, state, reason)


def fail(experiment_id: str, reason: str) -> None:
    """Used when the executor itself broke. Leaves finished experiments alone."""
    with session_scope() as db:
        exp = db.get(Experiment, experiment_id)
        if exp and exp.state in ACTIVE | {E.QUEUED}:
            _close(db, exp, E.FAILED, reason)


def _close(db: Session, exp: Experiment, state: E, reason: str) -> None:
    exp.finished_at = utcnow()
    for r in exp.runs:
        if r.state in {R.PENDING, R.RUNNING}:
            r.state = R.CANCELLED if state == E.CANCELLED else R.FAILED
            r.failure = r.failure or "This run was not started."
    audit.transition(db, exp, state, reason=reason)
    audit.record(db, exp.project_id, f"experiment.{state.lower()}",
                 f"Experiment #{exp.number} ended: {state.lower().replace('_', ' ')}.",
                 subject=("experiment", exp.id), data={"reason": reason, "version": __version__})  # fmt: skip
    notify.notify_project(
        db, exp.project_id, f"Experiment #{exp.number} {state.lower().replace('_', ' ')}",
        body=reason, link=f"/app/projects/{exp.project_id}/experiments/{exp.id}",
        level="success" if state == E.COMPLETED else "warning",
    )  # fmt: skip
