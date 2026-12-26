"""Turns an approved methodology into a configuration, a plan and preflight checks."""

from __future__ import annotations

import math
from typing import Any

from replicalab.core.config import get_settings
from replicalab.core.enums import EvidenceState as S
from replicalab.extraction.catalogue import HYPERPARAMETER_PREFIX
from replicalab.planning.config import (
    MODEL_PARAMETERS,
    NETWORKS,
    TRAINING_NAMES,
    ExperimentConfig,
    Limits,
)

PLANNER = "experiment-planner/2"
_NAMES = {"hidden_layers": "hidden_layer_sizes"}


def origin_of(field: dict[str, Any] | None) -> str:
    return {
        S.EXTRACTED: "PAPER", S.INFERRED: "INFERRED", S.USER_SUPPLIED: "USER",
    }.get((field or {}).get("state", ""), "DEFAULT")  # fmt: skip


def draft(
    fields: dict[str, dict[str, Any]], analysis: dict[str, Any], separator: str = ","
) -> tuple[ExperimentConfig, dict[str, dict[str, Any]], list[str]]:
    """A configuration, the origin of every value, and what the paper left open."""
    fields = dict(fields)
    origins: dict[str, dict[str, Any]] = {}
    gaps: list[str] = []
    data: dict[str, Any] = {"split": {}, "preprocessing": {}, "model": {}, "training": {}}

    def take(path: str, key: str, default: Any, convert: Any = None, why: str = "") -> Any:
        field = fields.get(key)
        value = field.get("value") if field else None
        if value is not None and convert:
            value = convert(value)
        if value is None:
            origins[path] = {"origin": "DEFAULT", "value": default, "paper_value": None,
                             "note": why or f"The paper does not state {_label(field, key)}."}  # fmt: skip
            gaps.append(origins[path]["note"])
            value = default
        else:
            assert field is not None
            origins[path] = {"origin": origin_of(field), "value": value,
                             "paper_value": field.get("paper_value"),
                             "note": field.get("explanation", "")}  # fmt: skip
        section, _, name = path.partition(".")
        if name:
            data[section][name] = value
        else:
            data[path] = value
        return value

    target = analysis.get("target") or ""
    data["target"] = target or "target"
    data["separator"] = separator
    origins["target"] = {"origin": "USER", "value": data["target"], "paper_value":
                         (fields.get("target") or {}).get("value"),
                         "note": "Set on the dataset."}  # fmt: skip
    task = analysis.get("task", "classification")
    data["task"] = task
    if task == "classification" and analysis.get("class_count") == 2:
        labels = sorted(c["label"] for c in analysis["class_distribution"])
        data["positive_label"] = labels[-1]
        origins["positive_label"] = {
            "origin": "DEFAULT", "value": labels[-1], "paper_value": None,
            "note": f"{labels[-1]} is used as the positive class. Check that the paper agrees.",
        }  # fmt: skip

    folds = (fields.get("cross_validation") or {}).get("value")
    if folds:
        data["split"]["method"] = "cross_validation"
        take("split.folds", "cross_validation", 5, int)
    else:
        take("split.test_fraction", "test_fraction", 0.2, float)
        validation = fields.get("validation_fraction") or {}
        if validation.get("value"):
            take("split.validation_fraction", "validation_fraction", 0.0, float)
    take(
        "split.stratified", "stratified", False, bool,
        "The paper does not say whether the split is stratified.",
    )  # fmt: skip
    if task == "regression":
        data["split"]["stratified"] = False

    has_missing = bool(analysis.get("missing_cells"))
    treatment = (fields.get("missing_values") or {}).get("value")
    if has_missing or treatment:
        known = {"none", "mean", "median", "most_frequent", "zero", "drop"}
        take(
            "preprocessing.missing", "missing_values", "median" if has_missing else "none",
            lambda v: v if v in known else None,
            "The data has missing values and the paper does not say how they were treated.",
        )  # fmt: skip
    take("preprocessing.scaling", "normalization", "none",
         lambda v: v if v in {"none", "standard", "minmax", "robust"} else None)  # fmt: skip
    if analysis.get("has_categorical"):
        take("preprocessing.encoding", "encoding", "one-hot",
             lambda v: v if v in {"one-hot", "ordinal"} else None)  # fmt: skip

    model = (fields.get("model") or {}).get("value")
    framework = str((fields.get("framework") or {}).get("value") or "").lower()
    deep = model in {"resnet", "transformer"}
    network = deep or (model == "mlp" and "torch" in framework)
    data["framework"] = "pytorch" if network else "sklearn"
    fallback = "random_forest" if task == "classification" else "ridge"
    supported = lambda v: v if v in MODEL_PARAMETERS else None
    if deep:
        name = data["model"]["name"] = "mlp"  # Not used. The architecture below decides.
        take("training.architecture", "model", "mlp")
        gaps.append(
            f"The template builds a {NETWORKS[str(model)].lower()} for tables. It follows the idea of the "
            "paper, not its exact layers. For images or text, run the authors' code instead."
        )
    else:
        name = take(
            "model.name", "model", fallback, supported,
            f"The paper's model ({str(model).replace('_', ' ')}) has no built-in template. Run the authors' code instead."
            if model and model not in MODEL_PARAMETERS
            else "The paper does not name its model clearly.",
        )  # fmt: skip
    if network:
        take("training.epochs", "epochs", 20, int)
        take("training.batch_size", "batch_size", 32, int)
        take("training.learning_rate", "learning_rate", 1e-3, float)
        take("training.optimizer", "optimizer", "adam",
             lambda v: v.lower() if v.lower() in {"adam", "adamw", "sgd", "rmsprop"} else None)  # fmt: skip
        if not deep:
            take("training.hidden_layers", "hp.hidden_layers", [64], list)
        for extra in ("dropout", "weight_decay", "momentum", "label_smoothing", "beta1", "beta2"):
            if (fields.get(f"hp.{extra}") or {}).get("value") is not None:
                take(f"training.{extra}", f"hp.{extra}", 0.0, float)
        if (fields.get("hp.warmup_steps") or {}).get("value"):
            take("training.warmup_steps", "hp.warmup_steps", 0, int)
            data["training"]["schedule"] = "warmup"
        if deep:
            sizes = [("n_layers", 3, "number of layers"), ("hidden_size", 64, "width"),
                     ("feedforward_size", 128, "width inside a block")]  # fmt: skip
            if model == "transformer":
                sizes.append(("n_heads", 4, "number of heads"))
            for stated, usual, words in sizes:
                fields.setdefault(f"hp.{stated}", {"label": words})
                take(f"training.{TRAINING_NAMES[stated]}", f"hp.{stated}", usual, int)
            if (
                data["training"].get("heads")
                and data["training"]["width"] % data["training"]["heads"]
            ):
                data["training"]["heads"] = 1
                gaps.append("The width is not a multiple of the heads, so one head is used.")
    else:
        parameters: dict[str, Any] = {}
        accepted = MODEL_PARAMETERS[name]
        for key, field in fields.items():
            if not key.startswith(HYPERPARAMETER_PREFIX) and key != "learning_rate":
                continue
            short = key.removeprefix(HYPERPARAMETER_PREFIX)
            short = _NAMES.get(short, short)
            if name == "mlp" and short == "learning_rate":
                short = "learning_rate_init"
            if short not in accepted:
                if field.get("value") is not None:
                    gaps.append(
                        f"The paper sets {short} to {field['value']}. The {name.replace('_', ' ')} "
                        "template has no such parameter, so it is not used."
                    )
                continue
            if field.get("value") is None:
                if field.get("explanation") and field.get("state") != "MISSING":
                    gaps.append(f"{short}: {field['explanation']}")
                continue
            value = field["value"]
            parameters[short] = float(value) if accepted[short][0] == "float" else value
            origins[f"model.parameters.{short}"] = {
                "origin": origin_of(field), "value": parameters[short],
                "paper_value": field.get("paper_value"), "note": field.get("explanation", ""),
            }  # fmt: skip
        core = [p for p in ("n_estimators", "max_depth", "C", "n_neighbors", "alpha",
                            "hidden_layer_sizes") if p in accepted]  # fmt: skip
        for p in core:
            if p not in parameters:
                note = f"The paper does not state {p}. The scikit-learn default is used."
                origins[f"model.parameters.{p}"] = {
                    "origin": "DEFAULT", "value": None, "paper_value": None, "note": note,
                }  # fmt: skip
                gaps.append(note)
        data["model"]["parameters"] = parameters

    seeds = (fields.get("seeds") or {}).get("value")
    runs = (fields.get("run_count") or {}).get("value") or 0
    if seeds and len(seeds) >= 3:
        take("seeds", "seeds", [0], list)
    else:
        start = list(seeds or [])
        wanted = max(5, min(int(runs), 50))
        unused = (s for s in range(1000) if s not in start)
        chosen = start + [next(unused) for _ in range(wanted - len(start))]
        note = (
            f"The paper names seed {', '.join(map(str, start))}. More seeds are added so the "
            "spread between runs can be measured."
            if start
            else f"The paper does not state its seeds. Seeds 0 to {wanted - 1} are used."
        )
        data["seeds"] = chosen
        origins["seeds"] = {"origin": "DEFAULT", "value": chosen, "paper_value": seeds,
                            "note": note}  # fmt: skip
        gaps.append(note)
    return ExperimentConfig.model_validate(data), origins, gaps


def _label(field: dict[str, Any] | None, key: str) -> str:
    return str((field or {}).get("label") or key.removeprefix("hp.")).lower()


def flatten(config: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in config.items():
        path = f"{prefix}{k}"
        if isinstance(v, dict):
            out |= flatten(v, f"{path}.")
        else:
            out[path] = v
    return out


def mark_changes(
    before: dict[str, Any], after: dict[str, Any], origins: dict[str, dict[str, Any]]
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Record every value the researcher changed, keeping the paper's value beside it."""
    a, b = flatten(before), flatten(after)
    result, changes = dict(origins), []
    for path in sorted(set(a) | set(b)):
        if a.get(path) != b.get(path):
            old = origins.get(path, {})
            result[path] = {
                "origin": "USER", "value": b.get(path), "paper_value": old.get("paper_value"),
                "note": f"Changed from {a.get(path)!r}.",
            }  # fmt: skip
            changes.append(f"{path}: {a.get(path)!r} → {b.get(path)!r}")
    return result, changes


def build_plan(
    config: ExperimentConfig, origins: dict[str, dict[str, Any]], gaps: list[str]
) -> dict[str, Any]:
    c = config
    split = {
        "holdout": f"Hold out {c.split.test_fraction:.0%} for testing"
        + (", stratified by class" if c.split.stratified else ""),
        "group": f"Hold out {c.split.test_fraction:.0%} of the groups in {c.split.group_column}",
        "chronological": f"Test on the latest {c.split.test_fraction:.0%} by {c.split.time_column}",
        "predefined": f"Use the split in the column {c.split.split_column}",
        "cross_validation": f"{c.split.folds}-fold cross-validation"
        + (", stratified by class" if c.split.stratified else ""),
    }[c.split.method]
    if c.framework == "repository":
        steps = [
            ("Dataset preparation", "The dataset is mounted read-only beside the source code."),
            ("Implementation", f"Run {c.entrypoint} from the repository snapshot, unchanged."),
            ("Evaluation", "Read predictions.csv, or metrics.json when there are no predictions."),
        ]
    else:
        p = c.preprocessing
        if c.framework == "pytorch":
            t = c.training
            size = (
                f"{t.hidden_layers}" if t.architecture == "mlp"
                else f"with {t.blocks} blocks of width {t.width}"
                + (f" and {t.heads} heads" if t.architecture == "transformer" else "")
            )  # fmt: skip
            model = (f"{NETWORKS[t.architecture]} {size}, {t.optimizer}, learning rate "
                     f"{t.learning_rate:g}, batch size {t.batch_size}, {t.epochs} epochs")  # fmt: skip
        else:
            given = ", ".join(f"{k}={v}" for k, v in c.model.parameters.items())
            model = f"{c.model.name.replace('_', ' ')} ({given or 'library defaults'})"
        steps = [
            ("Dataset preparation", f"Predict {c.target}. {split}."),
            ("Preprocessing", f"Missing values: {p.missing}. Scaling: {p.scaling}. Encoding: "
             f"{p.encoding}. Fitted on training rows only."),
            ("Model", f"{model}. This is a reconstruction from the paper, not the authors' code."),
            ("Evaluation", "Save every test prediction. Metrics are recomputed from that file."),
        ]  # fmt: skip
    settings = get_settings()
    image = settings.torch_runner_image if c.framework == "pytorch" else settings.runner_image
    return {
        "planner": PLANNER,
        "steps": [{"title": t, "detail": d} for t, d in steps],
        "runs": len(c.seeds),
        "origins": origins,
        "image": image,
        "expected_outputs": ["predictions.csv", "metrics.json", "split.json", "environment.json"]
        + (["model.joblib"] if c.framework != "repository" else []),
        "reconstructed": c.framework != "repository",
        "gaps": gaps,
        "deviations": [
            {"path": k, "value": v["value"], "paper_value": v.get("paper_value"),
             "origin": v["origin"], "note": v["note"]}
            for k, v in origins.items()
            if v["origin"] in {"DEFAULT", "USER"} and k not in {"target"}
        ],
    }  # fmt: skip


def estimate(config: ExperimentConfig, rows: int, columns: int, bytes_: int) -> dict[str, Any]:
    """A rough range from data size and model work. Actual use is recorded separately."""
    work = {"random_forest": 1.0, "extra_trees": 0.7, "gradient_boosting": 1.5}
    params = config.model.parameters
    folds = config.split.folds if config.split.method == "cross_validation" else 1
    n, d = max(rows, 1), max(columns - 1, 1)
    if config.framework == "repository":
        seconds = None
    elif config.framework == "pytorch":
        t = config.training
        size = sum(t.hidden_layers) / 128 if t.architecture == "mlp" else t.blocks * t.width / 48
        if t.architecture == "transformer":  # Every column is a token, and tokens meet in pairs.
            size *= 1 + (d + 1) * t.batch_size / 256
        seconds = 3 + t.epochs * (n / t.batch_size) * 4e-4 * max(1, size)
    elif config.model.name in work:
        trees = params.get("n_estimators", 100)
        seconds = 2 + work[config.model.name] * trees * n * math.log2(n + 2) * math.sqrt(d) * 6e-8
    elif config.model.name == "svm":
        seconds = 2 + n * n * d * 2e-9
    elif config.model.name == "mlp":
        seconds = 2 + params.get("max_iter", 200) * n * 2e-5
    else:
        seconds = 2 + n * d * 1e-7
    frame_mb = bytes_ * 4 / 1e6
    memory = 250 + frame_mb * 3 + (450 if config.framework == "pytorch" else 0)
    total = None if seconds is None else seconds * folds * len(config.seeds)
    return {
        "kind": "estimate",
        "runs": len(config.seeds),
        "cpu_seconds": None if total is None else round(total, 1),
        "cpu_seconds_range": None if total is None else [round(total / 3, 1), round(total * 4, 1)],
        "memory_mb": round(memory),
        "storage_mb": round(1 + rows * 60 * len(config.seeds) / 1e6, 1),
        "gpus": 0,
        "cloud_cost": None,
        "note": "The script is unknown, so its running time cannot be estimated."
        if total is None
        else "Order-of-magnitude estimate from data size and model type. "
        "Local execution has no cloud charge.",
    }


def preflight(
    config: ExperimentConfig,
    limits: Limits,
    *,
    profile: dict[str, Any],
    inspection: dict[str, Any] | None,
    blob_ok: bool,
    archive_ok: bool,
    est: dict[str, Any],
    workers: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []

    def add(key: str, label: str, ok: bool | None, detail: str, blocks: bool = True) -> None:
        state = "PASSED" if ok else ("BLOCKED" if blocks else "WARNING")
        checks.append({"key": key, "label": label, "state": state, "detail": detail})

    columns = {c["name"]: c for c in profile["columns"]}
    add("dataset_file", "Dataset file", blob_ok,
        "The stored file matches its checksum." if blob_ok
        else "The dataset file is missing or its checksum has changed.")  # fmt: skip
    named = [config.target, *config.drop_columns]
    named += [c for c in (config.split.split_column, config.split.group_column,
                          config.split.time_column) if c]  # fmt: skip
    unknown = [c for c in named if c not in columns]
    add("columns", "Columns", not unknown,
        f"These columns do not exist: {', '.join(unknown)}." if unknown
        else "Every configured column exists.")  # fmt: skip
    if config.target in columns and config.framework != "repository":
        t = columns[config.target]
        if config.task == "regression":
            add("target_type", "Target type", t["kind"] == "numeric",
                "The target is numeric." if t["kind"] == "numeric"
                else "Regression needs a numeric target.")  # fmt: skip
        else:
            ok = 2 <= t["unique"] <= 200
            add("target_type", "Target classes", ok, f"The target has {t['unique']} classes."
                + ("" if ok else " Classification needs 2 to 200."))  # fmt: skip
        used = [c for n, c in columns.items() if n != config.target and n not in named]
        holes = sum(c["missing"] for c in used)
        if holes and config.preprocessing.missing == "none":
            tolerant = config.framework == "sklearn" and config.model.name in {
                "random_forest", "extra_trees", "decision_tree"}  # fmt: skip
            add("missing_values", "Missing values", tolerant,
                f"{holes} input cells are empty. "
                + ("This model handles them itself." if tolerant
                   else "Choose a missing-value treatment."))  # fmt: skip
    if config.framework == "repository":
        ok = bool(inspection) and archive_ok
        add("snapshot", "Repository snapshot", ok,
            "The pinned archive is stored and intact." if ok
            else "Attach a repository snapshot first.")  # fmt: skip
        if inspection:
            paths = {f["path"] for f in inspection["files"]}
            add("entrypoint", "Entry point", config.entrypoint in paths,
                f"{config.entrypoint} exists in the snapshot." if config.entrypoint in paths
                else f"{config.entrypoint} is not in the snapshot.")  # fmt: skip
            stdlib_ok = {"numpy", "pandas", "scipy", "sklearn", "joblib", "replicalab"}
            import sys

            local = {p.split("/")[0].removesuffix(".py") for p in paths} | {
                p.rsplit("/", 1)[-1].removesuffix(".py") for p in paths}  # fmt: skip
            foreign = [m for m in inspection["imports"]
                       if m not in stdlib_ok and m not in sys.stdlib_module_names
                       and m not in local]  # fmt: skip
            add("dependencies", "Dependencies", not foreign,
                f"The sandbox image does not contain: {', '.join(foreign)}. Runs have no network, "
                "so packages cannot be installed while they run." if foreign
                else "Everything the code imports is in the sandbox image.")  # fmt: skip
            if inspection["risks"]:
                add("risk", "Risky calls", False,
                    f"{len(inspection['risks'])} calls that start programs or use the network. "
                    "The sandbox has no network and no privileges.", blocks=False)  # fmt: skip
    if limits.gpus:
        add("gpu", "GPU", False, "GPU execution is not available in this installation.")
    need = est["memory_mb"]
    add("memory", "Memory", limits.memory_mb >= need,
        f"About {need} MB expected, {limits.memory_mb} MB allowed.", blocks=False)  # fmt: skip
    fits = [w for w in workers if w["cpus"] >= limits.cpus and w["memory_mb"] >= limits.memory_mb]
    if not workers:
        add("worker", "Worker", False,
            "No execution worker is online. The experiment will wait in the queue.",
            blocks=False)  # fmt: skip
    else:
        ready = [w for w in fits if w["sandbox_ready"]]
        problem = next((w["sandbox_error"] for w in fits if w["sandbox_error"]), "")
        add("worker", "Worker", bool(ready),
            "A worker with enough capacity is online." if ready
            else problem or "No worker is large enough for these limits.")  # fmt: skip
    return checks
