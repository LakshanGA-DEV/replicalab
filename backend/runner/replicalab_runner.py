"""Runs one seed of one experiment inside the sandbox.

Input  (read-only): /work/input/config.json, /work/input/data.csv, optionally source/
Output (writable):  /work/output/predictions.csv, metrics.json, split.json, curves.csv,
                    environment.json, model.joblib

This file imports nothing from the application. The application recomputes every metric
from predictions.csv with its own code, so the scores written here are only a cross-check.
"""

from __future__ import annotations

import csv
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path
from typing import Any

INPUT = Path(os.environ.get("REPLICALAB_INPUT", "/work/input"))
OUTPUT = Path(os.environ.get("REPLICALAB_OUTPUT", "/work/output"))
PACKAGES = ("numpy", "pandas", "scipy", "scikit-learn", "torch", "joblib")


def progress(phase: str, **values: Any) -> None:
    print("@@progress " + json.dumps({"phase": phase, **values}), flush=True)


def write_json(name: str, data: Any) -> None:
    (OUTPUT / name).write_text(json.dumps(data, indent=2, sort_keys=True))


def environment() -> None:
    packages = {}
    for name in PACKAGES:
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    cpu = platform.processor() or platform.machine()  # Arm systems list no model name.
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    write_json(
        "environment.json",
        {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu": cpu,
            "cpu_count": os.cpu_count(),
            "gpu": None,
            "packages": packages,
        },
    )


def fail(message: str, code: int = 2) -> None:
    print(f"@@failure {message}", file=sys.stderr, flush=True)
    raise SystemExit(code)


# --- Data -----------------------------------------------------------------------------


def as_label(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


# The same rules as in the platform: "None" can be a class, but in a column of numbers it is missing.
MISSING = ("", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan", "1.#IND", "1.#QNAN",
           "<NA>", "N/A", "NA", "NULL", "NaN", "n/a", "nan", "null")  # fmt: skip


def load(config: dict[str, Any]):
    import pandas as pd

    frame = pd.read_csv(INPUT / "data.csv", sep=config.get("separator", ","), keep_default_na=False,
                        na_values=list(MISSING))  # fmt: skip
    for c in frame.columns:
        if pd.api.types.is_numeric_dtype(frame[c]) or not (frame[c] == "None").any():
            continue
        rest = frame[c].where(frame[c] != "None")
        numbers = pd.to_numeric(rest, errors="coerce")
        if rest.notna().any() and numbers.notna().sum() == rest.notna().sum():
            frame[c] = numbers
    frame.columns = [str(c).strip() for c in frame.columns]
    target = config["target"]
    before = len(frame)
    split = config["split"]
    keys = [split[k] for k in ("split_column", "group_column", "time_column") if split[k]]
    for key in keys:
        if empty := int(frame[key].isna().sum()):
            fail(f"The split column {key} has {empty} empty cells, so these rows belong nowhere.")
    frame = frame[frame[target].notna()]
    if config["preprocessing"]["missing"] == "drop":
        # Gaps in a column the experiment does not use are no reason to lose the row.
        frame = frame.dropna(subset=[c for c in frame.columns if c not in config["drop_columns"]])
        if frame.empty:
            fail("Every row has a missing value, so dropping them leaves no data.")
    y = frame[target]
    if config["task"] == "classification":
        y = y.map(as_label)
    else:
        y = y.astype(float)
    not_features = {target, *config["drop_columns"], *keys}
    x = frame.drop(columns=[c for c in not_features if c in frame.columns])
    if x.shape[1] == 0:
        fail("No feature columns are left.")
    return frame, x, y, before - len(frame)


def make_splits(config, frame, y, seed):
    """Lists of (fold, train positions, validation positions, test positions)."""
    import numpy as np
    from sklearn.model_selection import (
        GroupShuffleSplit,
        KFold,
        StratifiedKFold,
        train_test_split,
    )

    s = config["split"]
    seed = s["split_seed"] if s["split_seed"] is not None else seed
    rows = np.arange(len(frame))
    strata = y.to_numpy() if s["stratified"] and config["task"] == "classification" else None
    method = s["method"]
    if method == "cross_validation":
        kind = StratifiedKFold if strata is not None else KFold
        folds = kind(n_splits=s["folds"], shuffle=True, random_state=seed)
        return [(i, a, a[:0], b) for i, (a, b) in enumerate(folds.split(rows, strata))]
    if method == "predefined":
        column = frame[s["split_column"]].map(as_label).to_numpy()
        train, test = rows[column == s["train_value"]], rows[column == s["test_value"]]
    elif method == "group":
        groups = frame[s["group_column"]].to_numpy()
        splitter = GroupShuffleSplit(1, test_size=s["test_fraction"], random_state=seed)
        train, test = next(splitter.split(rows, groups=groups))
    elif method == "chronological":
        import pandas as pd

        order = np.argsort(pd.to_datetime(frame[s["time_column"]]).to_numpy(), kind="stable")
        cut = len(rows) - math.ceil(len(rows) * s["test_fraction"])
        train, test = order[:cut], order[cut:]
    else:
        train, test = train_test_split(
            rows, test_size=s["test_fraction"], random_state=seed, stratify=strata
        )
    if not len(train) or not len(test):
        fail("The split leaves an empty training or test set.")
    validation = train[:0]
    if s["validation_fraction"]:
        share = s["validation_fraction"] / (1 - s["test_fraction"])
        train, validation = train_test_split(
            train,
            test_size=share,
            random_state=seed,
            stratify=strata[train] if strata is not None else None,
        )
    return [(0, train, validation, test)]


def preprocessor(config, x):
    """Everything here is fitted on training rows only, inside the pipeline."""
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import (
        MinMaxScaler,
        OneHotEncoder,
        OrdinalEncoder,
        RobustScaler,
        StandardScaler,
    )

    p = config["preprocessing"]
    numeric = [c for c in x.columns if x[c].dtype.kind in "biuf"]
    categorical = [c for c in x.columns if c not in numeric]
    if categorical and p["encoding"] == "none":
        fail("Text columns need an encoding: " + ", ".join(categorical[:5]))
    num: list[Any] = []
    if p["missing"] in {"mean", "median", "most_frequent"}:
        num.append(("impute", SimpleImputer(strategy=p["missing"])))
    elif p["missing"] == "zero":
        num.append(("impute", SimpleImputer(strategy="constant", fill_value=0)))
    scalers = {"standard": StandardScaler, "minmax": MinMaxScaler, "robust": RobustScaler}
    if p["scaling"] != "none":
        num.append(("scale", scalers[p["scaling"]]()))
    cat: list[Any] = []
    if p["missing"] in {"mean", "median", "most_frequent", "zero"}:
        cat.append(("impute", SimpleImputer(strategy="most_frequent")))
    if p["encoding"] == "one-hot":
        cat.append(("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False)))
    else:
        cat.append(("encode", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)))
    parts = []
    if numeric:
        parts.append(("numeric", Pipeline(num) if num else "passthrough", numeric))
    if categorical:
        parts.append(("categorical", Pipeline(cat), categorical))
    return ColumnTransformer(parts)


# --- Models ---------------------------------------------------------------------------


def sklearn_model(config, seed):
    from sklearn import ensemble, linear_model, naive_bayes, neighbors, neural_network, svm, tree

    classify = config["task"] == "classification"
    table = {
        "logistic_regression": (linear_model.LogisticRegression, None),
        "linear_regression": (None, linear_model.LinearRegression),
        "ridge": (linear_model.RidgeClassifier, linear_model.Ridge),
        "random_forest": (ensemble.RandomForestClassifier, ensemble.RandomForestRegressor),
        "extra_trees": (ensemble.ExtraTreesClassifier, ensemble.ExtraTreesRegressor),
        "gradient_boosting": (
            ensemble.GradientBoostingClassifier,
            ensemble.GradientBoostingRegressor,
        ),
        "svm": (svm.SVC, svm.SVR),
        "knn": (neighbors.KNeighborsClassifier, neighbors.KNeighborsRegressor),
        "decision_tree": (tree.DecisionTreeClassifier, tree.DecisionTreeRegressor),
        "naive_bayes": (naive_bayes.GaussianNB, None),
        "mlp": (neural_network.MLPClassifier, neural_network.MLPRegressor),
    }
    kind = table[config["model"]["name"]][0 if classify else 1]
    if kind is None:
        fail(f"{config['model']['name']} does not support {config['task']}.")
    params = dict(config["model"]["parameters"])
    if "hidden_layer_sizes" in params:
        params["hidden_layer_sizes"] = tuple(params["hidden_layer_sizes"])
    known = kind().get_params()
    if "random_state" in known:
        params["random_state"] = seed
    if kind is linear_model.LogisticRegression and "C" in params and "alpha" in known:
        params["alpha"] = 1 / params.pop("C")  # The same setting under its new name.
    return kind(**params)


def fit_sklearn(config, x, y, train, _validation, test, seed):
    import numpy as np
    from sklearn.pipeline import Pipeline

    pipe = Pipeline([("prepare", preprocessor(config, x)), ("model", sklearn_model(config, seed))])
    pipe.fit(x.iloc[train], y.iloc[train])
    model = pipe.named_steps["model"]
    scores, classes = None, None
    if config["task"] == "classification":
        classes = [str(c) for c in model.classes_]
        if hasattr(model, "predict_proba"):
            scores = pipe.predict_proba(x.iloc[test])
        elif hasattr(model, "decision_function"):
            # Distances from the boundary rank the rows, which is all a ROC curve needs.
            scores = pipe.decision_function(x.iloc[test])
            if scores.ndim == 1:
                scores = np.column_stack([-scores, scores])
    curves = [
        (i, "training_loss", float(v)) for i, v in enumerate(getattr(model, "loss_curve_", []), 1)
    ]
    return pipe, pipe.predict(x.iloc[test]), scores, classes, curves


def build_network(t, width, outputs):
    """The networks of the PyTorch template. Each takes one row of a table."""
    import torch
    from torch import nn

    size, hidden, drop = t.get("width", 64), t.get("feedforward", 128), t["dropout"]
    kind = t.get("architecture", "mlp")
    if kind == "mlp":
        layers: list[Any] = []
        for units in t["hidden_layers"]:
            layers += [nn.Linear(width, units), nn.ReLU()]
            if drop:
                layers.append(nn.Dropout(drop))
            width = units
        layers.append(nn.Linear(width, outputs))
        return nn.Sequential(*layers)

    class Block(nn.Module):
        """Two layers. With a shortcut they learn what to add to their input: x + F(x)."""

        def __init__(self, shortcut):
            super().__init__()
            self.shortcut = shortcut
            self.body = nn.Sequential(
                nn.BatchNorm1d(size), nn.ReLU(), nn.Linear(size, hidden),
                nn.BatchNorm1d(hidden), nn.ReLU(), nn.Dropout(drop), nn.Linear(hidden, size),
            )  # fmt: skip

        def forward(self, x):
            return x + self.body(x) if self.shortcut else self.body(x)

    if kind in {"resnet", "plain"}:
        return nn.Sequential(
            nn.Linear(width, size),
            *(Block(kind == "resnet") for _ in range(t["blocks"])),
            nn.BatchNorm1d(size),
            nn.ReLU(),
            nn.Linear(size, outputs),
        )

    class Attention(nn.Module):
        """Every column becomes a token. Self-attention lets the columns look at each other."""

        def __init__(self):
            super().__init__()
            self.weight = nn.Parameter(torch.empty(width, size))
            self.bias = nn.Parameter(torch.empty(width, size))
            self.answer = nn.Parameter(torch.empty(1, 1, size))
            for p in (self.weight, self.bias, self.answer):
                nn.init.uniform_(p, -(size**-0.5), size**-0.5)
            layer = nn.TransformerEncoderLayer(
                size, t["heads"], hidden, drop, "gelu", batch_first=True, norm_first=True
            )
            self.encoder = nn.TransformerEncoder(layer, t["blocks"], enable_nested_tensor=False)
            self.head = nn.Sequential(nn.LayerNorm(size), nn.ReLU(), nn.Linear(size, outputs))

        def forward(self, x):
            tokens = x.unsqueeze(-1) * self.weight + self.bias
            tokens = torch.cat([self.answer.expand(len(x), -1, -1), tokens], dim=1)
            return self.head(self.encoder(tokens)[:, 0])

    return Attention()


def rate_factor(t, step, total):
    """What the learning rate is multiplied with in update `step` (from 1) of `total`."""
    schedule = t.get("schedule", "constant")
    if schedule == "step":  # Divided by 10 after half and after three quarters of the training.
        return 0.1 ** ((step > total * 0.5) + (step > total * 0.75))
    if schedule == "cosine":
        return 0.5 * (1 + math.cos(math.pi * (step - 1) / max(1, total)))
    if schedule == "warmup":  # Linear rise, then the inverse square root of the step.
        rise = t["warmup_steps"]
        return min(step / rise, (rise / step) ** 0.5)
    return 1.0


def fit_torch(config, x, y, train, validation, test, seed):
    import numpy as np
    import torch
    from torch import nn

    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(max(1, int(float(os.environ.get("REPLICALAB_CPUS", "1")))))
    t = config["training"]
    classify = config["task"] == "classification"
    prepare = preprocessor(config, x)
    blocks = {"train": prepare.fit_transform(x.iloc[train])}
    blocks["validation"] = prepare.transform(x.iloc[validation]) if len(validation) else None
    blocks["test"] = prepare.transform(x.iloc[test])
    tensors = {
        k: torch.tensor(np.asarray(v), dtype=torch.float32)
        for k, v in blocks.items()
        if v is not None
    }
    if any(not torch.isfinite(v).all() for v in tensors.values()):
        fail("Inputs contain missing or infinite values. Choose a missing-value treatment.")
    classes = sorted(set(y.iloc[train])) if classify else None

    def targets(rows):
        if classify:
            unknown = set(y.iloc[rows]) - set(classes)
            if unknown:
                fail(f"Classes missing from the training split: {sorted(unknown)}")
            return torch.tensor([classes.index(v) for v in y.iloc[rows]])
        return torch.tensor(y.iloc[rows].to_numpy(), dtype=torch.float32).unsqueeze(1)

    net = build_network(t, tensors["train"].shape[1], len(classes) if classify else 1)
    betas = {"betas": (t.get("beta1", 0.9), t.get("beta2", 0.999))}
    pushed = {"momentum": t.get("momentum", 0.0)}
    kind, extra = {
        "adam": (torch.optim.Adam, betas),
        "adamw": (torch.optim.AdamW, betas),
        "sgd": (torch.optim.SGD, pushed),
        "rmsprop": (torch.optim.RMSprop, pushed),
    }[t["optimizer"]]
    optimizer = kind(
        net.parameters(), lr=t["learning_rate"], weight_decay=t["weight_decay"], **extra
    )
    loss_fn = (
        nn.CrossEntropyLoss(label_smoothing=t.get("label_smoothing", 0.0))
        if classify
        else nn.MSELoss()
    )
    # Batch normalisation cannot use a last batch of one row.
    norm = any(isinstance(m, nn.BatchNorm1d) for m in net.modules())
    if norm and (t["batch_size"] < 2 or len(train) < 2):
        fail("This network needs batches of at least two rows.")
    leave_out = norm and len(train) % t["batch_size"] == 1
    updates = math.ceil(len(train) / t["batch_size"]) - leave_out
    step, every = 0, updates * t["epochs"]
    y_train = targets(train)
    y_val = targets(validation) if len(validation) else None
    order = torch.Generator().manual_seed(seed)
    curves, best, best_state, waited = [], math.inf, None, 0
    for epoch in range(1, t["epochs"] + 1):
        net.train()
        total = 0.0
        seen = 0
        for batch in torch.randperm(len(train), generator=order).split(t["batch_size"]):
            if leave_out and len(batch) == 1:
                continue
            step, seen = step + 1, seen + len(batch)
            for group in optimizer.param_groups:
                group["lr"] = t["learning_rate"] * rate_factor(t, step, every)
            optimizer.zero_grad()
            loss = loss_fn(net(tensors["train"][batch]), y_train[batch])
            if not torch.isfinite(loss):
                fail(f"Training diverged in epoch {epoch}: the loss is not finite.")
            loss.backward()
            optimizer.step()
            total += loss.item() * len(batch)
        curves.append((epoch, "training_loss", total / seen))
        if y_val is not None:
            net.eval()
            with torch.no_grad():
                value = loss_fn(net(tensors["validation"]), y_val).item()
            curves.append((epoch, "validation_loss", value))
            if t["early_stopping_patience"]:
                if value < best - 1e-9:
                    best, waited = value, 0
                    best_state = {k: v.clone() for k, v in net.state_dict().items()}
                else:
                    waited += 1
                    if waited >= t["early_stopping_patience"]:
                        progress("training", epoch=epoch, epochs=t["epochs"], stopped_early=True)
                        break
        progress("training", epoch=epoch, epochs=t["epochs"])
    if best_state:
        net.load_state_dict(best_state)
    net.eval()
    with torch.no_grad():
        out = net(tensors["test"])
    model = {"prepare": prepare, "layers": str(net), "state": net.state_dict()}
    if classify:
        p = torch.softmax(out.double(), dim=1).numpy()
        return model, np.array([classes[i] for i in p.argmax(axis=1)]), p, classes, curves
    return model, out.squeeze(1).double().numpy(), None, None, curves


# --- Scores (cross-check only) ----------------------------------------------------------


def reported_scores(config, y_true, y_pred, scores, classes):
    from sklearn import metrics as m

    out: dict[str, float] = {}
    if config["task"] == "regression":
        out["mse"] = m.mean_squared_error(y_true, y_pred)
        out["rmse"] = math.sqrt(out["mse"])
        out["mae"] = m.mean_absolute_error(y_true, y_pred)
        out["r2"] = m.r2_score(y_true, y_pred)
        return {k: float(v) for k, v in out.items()}
    out["accuracy"] = m.accuracy_score(y_true, y_pred)
    out["error_rate"] = m.zero_one_loss(y_true, y_pred)
    out["balanced_accuracy"] = m.balanced_accuracy_score(y_true, y_pred)
    out["mcc"] = m.matthews_corrcoef(y_true, y_pred)
    positive = config["positive_label"] or classes[-1]
    two = len(classes) == 2 and set(y_true) <= set(classes) and positive in classes
    averages = ["macro", "micro", "weighted"] + (["binary"] if two else [])
    for average in averages:
        extra = {"pos_label": positive} if average == "binary" else {}
        for name, fn in (
            ("precision", m.precision_score),
            ("recall", m.recall_score),
            ("f1", m.f1_score),
        ):
            out[f"{name}_{average}"] = fn(y_true, y_pred, average=average, zero_division=0, **extra)
    if scores is not None and set(y_true) == set(classes):
        shares = scores.min() >= 0 and abs(scores.sum(axis=1) - 1).max() < 1e-6
        if two:
            col = classes.index(positive)
            truth = [v == positive for v in y_true]
            out["roc_auc"] = m.roc_auc_score(truth, scores[:, col])
            out["pr_auc"] = m.average_precision_score(truth, scores[:, col])
        else:
            each = [m.roc_auc_score(y_true == c, scores[:, i]) for i, c in enumerate(classes)]
            out["roc_auc"] = sum(each) / len(each)
        if shares:
            out["log_loss"] = m.log_loss(y_true, scores, labels=classes)
    return {k: float(v) for k, v in out.items()}


# --- Entry points -----------------------------------------------------------------------


def run_template(config: dict[str, Any], seed: int) -> None:
    import joblib
    import numpy as np

    progress("loading")
    frame, x, y, dropped = load(config)
    splits = make_splits(config, frame, y, seed)
    fit = fit_torch if config["framework"] == "pytorch" else fit_sklearn
    rows, curves, split_record, per_fold, classes = [], [], [], [], None
    started = time.perf_counter()
    model = None
    for number, (fold, train, validation, test) in enumerate(splits, 1):
        progress("fitting", fold=number, folds=len(splits))
        model, predicted, scores, classes, history = fit(
            config, x, y, train, validation, test, seed
        )
        truth = y.iloc[test].to_numpy()
        predicted = np.asarray(predicted)
        if config["task"] == "regression" and not np.isfinite(predicted.astype(float)).all():
            fail("The model predicted NaN or infinite values.")
        per_fold.append(reported_scores(config, truth, predicted, scores, classes))
        curves += [(fold, *point) for point in history]
        source = frame.index.to_numpy()
        split_record.append(
            {
                "fold": fold,
                "train": source[train].tolist(),
                "validation": source[validation].tolist(),
                "test": source[test].tolist(),
            }
        )
        for i, row in enumerate(test):
            extra = [repr(float(v)) for v in scores[i]] if scores is not None else []
            value = predicted[i]
            shown = value if config["task"] == "classification" else repr(float(value))
            actual = truth[i] if config["task"] == "classification" else repr(float(truth[i]))
            rows.append([int(source[row]), fold, actual, shown, *extra])
    progress("saving")
    has_scores = len(rows[0]) > 4
    header = ["row", "fold", "y_true", "y_pred"]
    header += [f"score_{i}" for i in range(len(classes))] if has_scores and classes else []
    with (OUTPUT / "predictions.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    if curves:
        with (OUTPUT / "curves.csv").open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["fold", "step", "name", "value"])
            writer.writerows(curves)
    write_json("split.json", split_record)
    shared = set.intersection(*(set(s) for s in per_fold))
    write_json(
        "metrics.json",
        {
            "metrics": {k: float(np.mean([s[k] for s in per_fold])) for k in sorted(shared)},
            "per_fold": per_fold,
            "classes": classes,
            "rows_dropped": dropped,
            "features": list(x.columns),
            "fit_seconds": round(time.perf_counter() - started, 4),
            "source": "template",
        },
    )
    joblib.dump(model, OUTPUT / "model.joblib")


def run_repository(config: dict[str, Any], seed: int) -> None:
    source = Path(os.environ.get("TMPDIR", "/tmp")) / "source"  # noqa: S108
    shutil.copytree(INPUT / "source", source)
    entry = (source / config["entrypoint"]).resolve()
    if not entry.is_relative_to(source.resolve()) or not entry.is_file():
        fail("The entry point does not exist in this snapshot.")
    values = {"{seed}": str(seed), "{data}": str(INPUT / "data.csv"), "{output}": str(OUTPUT)}
    args = []
    for a in config["arguments"]:
        for k, v in values.items():
            a = a.replace(k, v)
        args.append(a)
    progress("running repository code")
    env = dict(
        os.environ,
        REPLICALAB_SEED=str(seed),
        REPLICALAB_DATA=values["{data}"],
        REPLICALAB_OUTPUT=str(OUTPUT),
    )
    done = subprocess.run([sys.executable, str(entry), *args], cwd=source, env=env, check=False)
    if done.returncode:
        fail(f"The repository script ended with exit code {done.returncode}.", done.returncode)
    if not (OUTPUT / "predictions.csv").is_file() and not (OUTPUT / "metrics.json").is_file():
        fail("The script finished but wrote neither predictions.csv nor metrics.json.")


def usage() -> None:
    import resource

    own, children = (
        resource.getrusage(w) for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
    )
    unit = 1024 * 1024 if sys.platform == "darwin" else 1024
    cpu = own.ru_utime + own.ru_stime + children.ru_utime + children.ru_stime
    peak = max(own.ru_maxrss, children.ru_maxrss) / unit
    line = {"cpu_seconds": round(cpu, 3), "peak_memory_mb": round(peak, 1)}
    print("@@usage " + json.dumps(line), flush=True)


def main() -> None:
    seed = int(sys.argv[1])
    config = json.loads((INPUT / "config.json").read_text())
    environment()
    try:
        if config["framework"] == "repository":
            run_repository(config, seed)
        else:
            run_template(config, seed)
        progress("done")
    finally:
        usage()


if __name__ == "__main__":
    main()
