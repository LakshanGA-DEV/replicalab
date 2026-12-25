"""The methodology graph, built only from stored records and foreign keys."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from replicalab.db.models import (
    Dataset,
    DatasetVersion,
    Experiment,
    Paper,
    Project,
    Repository,
    ResearchClaim,
    VerificationResult,
)
from replicalab.services import papers
from replicalab.verification.metrics import METRICS

_GROUPS = {
    "Preprocessing": ("cleaning", "missing_values", "normalization", "encoding",
                      "feature_engineering"),
    "Data split": ("train_fraction", "validation_fraction", "test_fraction", "stratified",
                   "cross_validation"),
    "Training": ("optimizer", "learning_rate", "lr_scheduler", "batch_size", "epochs",
                 "early_stopping", "loss", "seeds", "run_count"),
}  # fmt: skip


def show(value: Any) -> str:
    if value is None:
        return "not stated"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, list):
        return ", ".join(map(str, value))
    return str(value).replace("_", " ")


def build(db: Session, project: Project) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    issues: list[dict[str, str]] = []

    def node(id_: str, kind: str, label: str, detail: str = "", state: str = "OK",
             facts: list[dict[str, Any]] | None = None, link: str = "") -> str:  # fmt: skip
        nodes.append({"id": id_, "kind": kind, "label": label[:80], "detail": detail[:200],
                      "state": state, "facts": facts or [], "link": link})  # fmt: skip
        return id_

    def edge(a: str, b: str, relation: str, state: str = "OK") -> None:
        edges.append({"id": f"{a}>{b}:{relation}", "source": a, "target": b, "relation": relation,
                      "state": state})  # fmt: skip

    def issue(node_id: str, kind: str, text: str) -> None:
        issues.append({"node": node_id, "kind": kind, "text": text})

    root = f"/app/projects/{project.id}"
    m = papers.latest(db, project.id)
    paper = db.get(Paper, m.paper_id) if m and m.paper_id else None
    if m is None:
        return {"nodes": [], "edges": [], "issues": []}
    top = "method"
    if paper:
        top_paper = node("paper", "paper", paper.title or "Untitled paper",
                         ", ".join(paper.authors[:3]), link=f"{root}/paper",
                         facts=[{"label": "Year", "value": show(paper.year)},
                                {"label": "Pages", "value": show(paper.page_count)}])  # fmt: skip
        claims = db.scalars(select(ResearchClaim).where(
            ResearchClaim.paper_id == paper.id, ResearchClaim.kind == "performance").limit(4))  # fmt: skip
        for c in claims:
            e = c.evidence
            node(f"claim:{c.id}", "claim", c.text, f"Page {e.page}, {e.location}" if e else "",
                 facts=[{"label": "Quote", "value": c.text, "page": e.page if e else None}])  # fmt: skip
            edge(top_paper, f"claim:{c.id}", "claims")
    fields = {f.key: f for f in m.fields}

    def fact(key: str) -> dict[str, Any]:
        f = fields[key]
        e = f.evidence
        return {"label": f.label, "value": show(f.value), "state": f.state,
                "page": e.page if e else None, "location": e.location if e else "",
                "quote": e.quote if e else "", "explanation": f.explanation}  # fmt: skip

    def summary_state(keys: list[str]) -> str:
        states = {fields[k].state for k in keys if k in fields}
        if states & {"CONFLICTING", "AMBIGUOUS"}:
            return "CONFLICT"
        known = states & {"EXTRACTED", "INFERRED", "USER_SUPPLIED"}
        return "OK" if known else "MISSING"

    objective = fields.get("objective")
    node(top, "methodology", f"Methodology v{m.version}",
         show(objective.value) if objective and objective.value else "",
         link=f"{root}/methodology",
         facts=[fact(k) for k in ("objective", "task", "hypotheses") if k in fields])  # fmt: skip
    if paper:
        edge("paper", top, "describes")

    def spec(id_: str, kind: str, label: str, keys: list[str], relation: str, source: str) -> None:
        keys = [k for k in keys if k in fields]
        state = summary_state(keys)
        known = [k for k in keys if fields[k].value is not None]
        node(id_, kind, label, "; ".join(f"{fields[k].label}: {show(fields[k].value)}"
                                         for k in known[:3]), state, [fact(k) for k in keys],
             f"{root}/methodology")  # fmt: skip
        edge(source, id_, relation, state)
        if state == "MISSING":
            issue(id_, "missing", f"The paper does not describe: {label.lower()}.")
        for k in keys:
            if fields[k].state in {"CONFLICTING", "AMBIGUOUS"}:
                issue(id_, "contradiction", f"{fields[k].label}: {fields[k].explanation}")

    name = fields.get("dataset_name")
    spec("dataset", "dataset", show(name.value) if name and name.value else "Dataset",
         ["dataset_name", "dataset_source", "dataset_version", "sample_count", "class_distribution"],
         "uses", top)  # fmt: skip
    spec("features", "features", "Features", ["feature_count", "features", "target"], "has",
         "dataset")  # fmt: skip
    spec("preprocessing", "preprocessing", "Preprocessing", list(_GROUPS["Preprocessing"]),
         "is prepared by", "dataset")  # fmt: skip
    spec("split", "split", "Data split", list(_GROUPS["Data split"]), "is divided by",
         "preprocessing")  # fmt: skip
    model = fields.get("model")
    spec("model", "model", show(model.value) if model and model.value else "Model",
         ["model", "architecture"], "trains", top)  # fmt: skip
    hyper = [k for k in fields if k.startswith("hp.")]
    if hyper:
        spec("hyperparameters", "hyperparameters", "Hyperparameters", hyper, "is configured by",
             "model")  # fmt: skip
    spec("training", "training", "Training", list(_GROUPS["Training"]), "is fitted by", "model")
    edge("split", "training", "provides data to")

    for metric in dict.fromkeys(r.metric for r in m.results if r.is_primary):
        s = METRICS.get(metric)
        node(f"metric:{metric}", "metric", s.name if s else metric.upper(),
             s.formula if s else "Averaging not stated",
             "OK" if s else "CONFLICT",
             [{"label": "Definition", "value": s.definition},
              {"label": "Better when", "value": s.direction}] if s else [])  # fmt: skip
        edge("training", f"metric:{metric}", "is evaluated by", "OK" if s else "CONFLICT")
        if not s:
            issue(
                f"metric:{metric}", "contradiction", "The averaging of this metric is not stated."
            )
    for r in [r for r in m.results if r.is_primary][:8]:
        e = r.evidence
        node(f"published:{r.id}", "published", f"{r.reported_text}", r.model or "Published result",
             facts=[{"label": "Published", "value": r.reported_text, "state": r.state,
                     "page": e.page if e else None, "location": e.location if e else "",
                     "quote": e.quote if e else ""}])  # fmt: skip
        edge(f"metric:{r.metric}", f"published:{r.id}", "was reported as")
    if not any(r.is_primary for r in m.results):
        issue(top, "missing", "No published result is linked to the main model.")

    versions = db.scalars(select(DatasetVersion).join(DatasetVersion.dataset)
                          .where(Dataset.project_id == project.id)).all()  # fmt: skip
    for v in versions:
        rows = fields.get("sample_count")
        clash = rows is not None and rows.value is not None and rows.value != v.rows
        node(f"file:{v.id}", "file", f"{v.dataset.name} v{v.version}", f"{v.rows} rows",
             "CONFLICT" if clash else "OK",
             [{"label": "SHA-256", "value": v.digest}, {"label": "License",
              "value": v.dataset.license or "not recorded"}], f"{root}/datasets")  # fmt: skip
        edge("dataset", f"file:{v.id}", "is stored as", "CONFLICT" if clash else "OK")
        if clash and rows:
            issue(f"file:{v.id}", "contradiction",
                  f"The paper reports {rows.value} rows and this file has {v.rows}.")  # fmt: skip
    if not versions:
        issue("dataset", "missing", "No data file is attached.")
    for repo in db.scalars(select(Repository).where(Repository.project_id == project.id)):
        if not repo.snapshots:
            continue
        s_ = repo.snapshots[-1]
        bad = s_.comparison.get("mismatches", 0)
        node(f"repo:{repo.id}", "repository", repo.name, s_.commit_sha[:10] or "uploaded archive",
             "CONFLICT" if bad else "OK", link=f"{root}/repository")  # fmt: skip
        edge("model", f"repo:{repo.id}", "is implemented by", "CONFLICT" if bad else "OK")
        for row in s_.comparison.get("rows", []):
            if row["state"] == "MISMATCH":
                issue(f"repo:{repo.id}", "contradiction",
                      f"{row['label']}: the paper says {show(row['paper'])}, the code uses "
                      f"{show(row['code'])}.")  # fmt: skip

    experiments = db.scalars(select(Experiment).where(
        Experiment.project_id == project.id, Experiment.approved_at.is_not(None))
        .order_by(Experiment.number.desc()).limit(4)).all()  # fmt: skip
    for x in experiments:
        node(f"run:{x.id}", "execution", f"Experiment #{x.number}", x.state.replace("_", " ").lower(),
             "OK" if x.state == "COMPLETED" else "MISSING", link=f"{root}/experiments/{x.id}")  # fmt: skip
        edge("training", f"run:{x.id}", "was executed as")
        edge(f"file:{x.dataset_version_id}", f"run:{x.id}", "was input to")
        v_ = db.scalars(select(VerificationResult).where(VerificationResult.experiment_id == x.id)
                        .order_by(VerificationResult.created_at.desc()).limit(1)).first()  # fmt: skip
        if v_ is None:
            continue
        for c in v_.comparisons:
            if c.get("reproduced") is None:
                continue
            shown = (
                f"{c['reproduced'] * 100:.2f}%" if c["is_fraction"] else f"{c['reproduced']:.4g}"
            )
            nid = f"reproduced:{x.id}:{c['metric']}"
            node(nid, "reproduced", shown, f"{c['label']}, mean of {c['summary']['n']} runs",
                 "OK" if c["state"] == "PASSED" else "CONFLICT",
                 [{"label": "Decision", "value": c["reason"]}], f"{root}/verification")  # fmt: skip
            edge(f"run:{x.id}", nid, "produced")
            target = next((r for r in m.results if r.metric == c["published_metric"] and r.is_primary
                           and abs(r.value - c["published"]) < 1e-12), None)  # fmt: skip
            if target and any(n["id"] == f"published:{target.id}" for n in nodes):
                edge(nid, f"published:{target.id}", "is compared with",
                     "OK" if c["state"] == "PASSED" else "CONFLICT")  # fmt: skip
    known_nodes = {n["id"] for n in nodes}
    edges = [e for e in edges if e["source"] in known_nodes and e["target"] in known_nodes]
    return {"nodes": nodes, "edges": edges, "issues": issues}
