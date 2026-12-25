"""Static inspection of source archives. Nothing from an archive is ever executed here."""

from __future__ import annotations

import ast
import io
import json
import re
import stat
import tomllib
import zipfile
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from replicalab.core.config import get_settings
from replicalab.core.errors import Invalid
from replicalab.extraction.catalogue import HYPERPARAMETER_PREFIX

INSPECTOR = "repository-inspector/1"
_MAX_SOURCE = 1024 * 1024
CHECKPOINTS = (".pt", ".pth", ".ckpt", ".h5", ".onnx", ".pkl", ".joblib", ".safetensors", ".pb")
_LICENSES = [
    ("Apache-2.0", r"Apache License\s+Version 2\.0"),
    ("GPL-3.0", r"GNU GENERAL PUBLIC LICENSE\s+Version 3"),
    ("GPL-2.0", r"GNU GENERAL PUBLIC LICENSE\s+Version 2"),
    ("LGPL-3.0", r"GNU LESSER GENERAL PUBLIC LICENSE\s+Version 3"),
    ("BSD-3-Clause", r"Neither the name of"),
    ("BSD-2-Clause", r"Redistributions in binary form must reproduce"),
    ("MIT", r"Permission is hereby granted, free of charge"),
    ("MPL-2.0", r"Mozilla Public License Version 2\.0"),
    ("CC-BY-4.0", r"Creative Commons Attribution 4\.0"),
]
ESTIMATORS = {
    "RandomForest": "random_forest", "ExtraTrees": "extra_trees",
    "GradientBoosting": "gradient_boosting", "HistGradientBoosting": "gradient_boosting",
    "XGB": "gradient_boosting", "LGBM": "gradient_boosting", "CatBoost": "gradient_boosting",
    "LogisticRegression": "logistic_regression", "LinearSVC": "svm", "SVC": "svm", "SVR": "svm",
    "KNeighbors": "knn", "DecisionTree": "decision_tree", "GaussianNB": "naive_bayes",
    "Ridge": "ridge", "LinearRegression": "linear_regression", "MLP": "mlp",
}  # fmt: skip
_FITTERS = {"StandardScaler", "MinMaxScaler", "RobustScaler", "SimpleImputer", "KNNImputer",
            "PCA", "SelectKBest", "SelectFromModel", "RFE", "SMOTE", "OneHotEncoder",
            "OrdinalEncoder", "Normalizer", "PowerTransformer", "QuantileTransformer"}  # fmt: skip
_RISKY = {
    "subprocess": "starts other programs", "socket": "opens network connections",
    "requests": "makes web requests", "urllib": "makes web requests", "paramiko": "uses SSH",
    "ctypes": "calls native code",
}  # fmt: skip


def open_archive(data: bytes | Path) -> zipfile.ZipFile:
    """Open a zip after checking every entry for traversal, links and decompression bombs."""
    s = get_settings()
    try:
        z = zipfile.ZipFile(io.BytesIO(data) if isinstance(data, bytes) else data)
        entries = z.infolist()
    except (zipfile.BadZipFile, ValueError, NotImplementedError) as exc:
        raise Invalid("This file is not a readable zip archive.", code="bad_archive") from exc
    if len(entries) > s.max_archive_files:
        raise Invalid(f"The archive has more than {s.max_archive_files} files.", code="bad_archive")
    total = 0
    for e in entries:
        name = e.filename.replace("\\", "/")
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or re.match(r"^[A-Za-z]:", name):
            raise Invalid("The archive contains an unsafe path.", code="unsafe_archive")
        if stat.S_ISLNK(e.external_attr >> 16):
            raise Invalid("The archive contains symbolic links.", code="unsafe_archive")
        if e.flag_bits & 0x1:
            raise Invalid("The archive is password protected.", code="bad_archive")
        total += e.file_size
        if e.file_size > 10 * 1024 * 1024 and e.file_size > 200 * max(e.compress_size, 1):
            raise Invalid("The archive unpacks to a suspicious size.", code="unsafe_archive")
    if total > s.max_archive_unpacked_bytes:
        raise Invalid("The archive is too large when unpacked.", code="unsafe_archive")
    return z


def _prefix(z: zipfile.ZipFile) -> str:
    tops = {e.filename.split("/", 1)[0] for e in z.infolist() if "/" in e.filename}
    loose = any("/" not in e.filename for e in z.infolist())
    return f"{tops.pop()}/" if len(tops) == 1 and not loose else ""


def files(z: zipfile.ZipFile) -> Iterator[tuple[str, zipfile.ZipInfo]]:
    cut = len(_prefix(z))
    for e in z.infolist():
        if not e.is_dir() and e.filename[cut:]:
            yield e.filename[cut:], e


def extract_to(data: bytes | Path, target: Path) -> None:
    """Unpack for a sandbox. Sizes are enforced again while the bytes are written."""
    with open_archive(data) as z:
        for name, entry in files(z):
            out = (target / name).resolve()
            if not out.is_relative_to(target.resolve()):
                raise Invalid("The archive contains an unsafe path.", code="unsafe_archive")
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(entry) as src, out.open("wb") as dst:
                left = entry.file_size
                while chunk := src.read(min(1 << 20, left + 1)):
                    left -= len(chunk)
                    if left < 0:
                        raise Invalid("The archive entry is larger than declared.")
                    dst.write(chunk)


def read_text(data: bytes | Path, wanted: str, limit: int = _MAX_SOURCE) -> str:
    with open_archive(data) as z:
        for name, entry in files(z):
            if name == wanted:
                with z.open(entry) as f:
                    return f.read(limit).decode("utf-8", errors="replace")
    raise Invalid("The archive has no file with this name.", code="unknown_file")


def _notebook(text: str) -> str:
    cells = json.loads(text).get("cells", [])
    code = ["".join(c.get("source", [])) for c in cells if c.get("cell_type") == "code"]
    return "\n".join(re.sub(r"(?m)^\s*[%!].*$", "", c) for c in code)


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


class _Visitor(ast.NodeVisitor):
    """Collects findings from one Python file, each with its line number."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.values: list[dict[str, Any]] = []
        self.models: list[dict[str, Any]] = []
        self.leaks: list[dict[str, Any]] = []
        self.risks: list[dict[str, Any]] = []
        self.imports: set[str] = set()
        self.split_line: int | None = None
        self.fits: list[tuple[str, int, str]] = []
        self.has_main = False
        self.trains = self.evaluates = self.loads = self.modules = False
        self.fitters: dict[str, str] = {}

    def add(self, key: str, value: Any, line: int, code: str) -> None:
        self.values.append(
            {"key": key, "value": value, "file": self.path, "line": line, "code": code[:160]}
        )

    def visit_Import(self, node: ast.Import) -> None:
        for a in node.names:
            self._import(a.name, node.lineno)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module and not node.level:
            self._import(node.module, node.lineno)

    def _import(self, module: str, line: int) -> None:
        top = module.split(".", maxsplit=1)[0]
        self.imports.add(top)
        if top in _RISKY:
            self.risks.append({"file": self.path, "line": line, "what": f"{top}: {_RISKY[top]}"})

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if any(_name(b) in {"Module", "LightningModule", "Model"} for b in node.bases):
            self.modules = True
            self.models.append(
                {"model": "custom_network", "name": node.name, "file": self.path,
                 "line": node.lineno, "parameters": {}}
            )  # fmt: skip
        if any(_name(b) in {"Dataset", "IterableDataset"} for b in node.bases):
            self.loads = True
        self.generic_visit(node)

    def visit_If(self, node: ast.If) -> None:
        if isinstance(node.test, ast.Compare) and _name(node.test.left) == "__name__":
            self.has_main = True
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if isinstance(node.value, ast.Constant):
                self._named(name, node.value.value, node.lineno, ast.unparse(node))
            if isinstance(node.value, ast.Call) and _name(node.value.func) in _FITTERS:
                self.fitters[name] = _name(node.value.func)
        self.generic_visit(node)

    def _named(self, name: str, value: Any, line: int, code: str) -> None:
        if key := config_key(name):
            self.add(key, value, line, code)

    def visit_Call(self, node: ast.Call) -> None:
        name = _name(node.func)
        code = ast.unparse(node)
        kwargs = {
            k.arg: k.value.value
            for k in node.keywords
            if k.arg and isinstance(k.value, ast.Constant)
        }
        for start, model in ESTIMATORS.items():
            if name == start or re.fullmatch(rf"{start}(?:Classifier|Regressor|Cls|Reg)", name):
                self.models.append(
                    {"model": model, "name": name, "file": self.path, "line": node.lineno,
                     "parameters": kwargs}
                )  # fmt: skip
                for k, v in kwargs.items():
                    if k == "random_state":
                        self.add("seeds", v, node.lineno, code)
                    elif k == "max_iter":
                        continue
                    elif k:
                        self.add(HYPERPARAMETER_PREFIX + k, v, node.lineno, code)
                break
        if name == "train_test_split":
            self.split_line = min(self.split_line or node.lineno, node.lineno)
            if isinstance(kwargs.get("test_size"), float):
                self.add("test_fraction", kwargs["test_size"], node.lineno, code)
            if isinstance(kwargs.get("train_size"), float):
                self.add("train_fraction", kwargs["train_size"], node.lineno, code)
            if "random_state" in kwargs:
                self.add("seeds", kwargs["random_state"], node.lineno, code)
            stratify = any(
                k.arg == "stratify"
                and not (isinstance(k.value, ast.Constant) and not k.value.value)
                for k in node.keywords
            )
            self.add("stratified", stratify, node.lineno, code)
        if name in {"StandardScaler", "MinMaxScaler", "RobustScaler"}:
            kind = {"StandardScaler": "standard", "MinMaxScaler": "minmax"}.get(name, "robust")
            self.add("normalization", kind, node.lineno, code)
        if name == "SimpleImputer":
            self.add("missing_values", kwargs.get("strategy", "mean"), node.lineno, code)
        if name == "OneHotEncoder":
            self.add("encoding", "one-hot", node.lineno, code)
        if name in {"KFold", "StratifiedKFold"}:
            folds = kwargs.get("n_splits") or next(
                (a.value for a in node.args if isinstance(a, ast.Constant)), 5
            )
            self.add("cross_validation", folds, node.lineno, code)
        if name in {"Adam", "AdamW", "SGD", "RMSprop"} and "sklearn" not in code:
            self.add("optimizer", name, node.lineno, code)
            if "lr" in kwargs:
                self.add("learning_rate", kwargs["lr"], node.lineno, code)
        if name == "DataLoader" and "batch_size" in kwargs:
            self.add("batch_size", kwargs["batch_size"], node.lineno, code)
        if name in {"seed", "manual_seed", "seed_everything", "default_rng"} and node.args:
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, int):
                self.add("seeds", first.value, node.lineno, code)
        if name == "add_argument" and node.args and isinstance(node.args[0], ast.Constant):
            flag = str(node.args[0].value).lstrip("-").replace("-", "_")
            if "default" in kwargs:
                self._named(flag, kwargs["default"], node.lineno, code)
        if name in {"fit", "backward", "train_on_batch"}:
            self.trains = True
        if name in {"predict", "predict_proba", "score", "eval", "classification_report"} or (
            name.endswith("_score")
        ):
            self.evaluates = True
        if name in {"read_csv", "load_dataset", "loadtxt", "genfromtxt", "read_parquet"}:
            self.loads = True
        if name in {"fit", "fit_transform", "fit_resample"} and isinstance(
            node.func, ast.Attribute
        ):
            owner = node.func.value
            kind = (
                _name(owner.func)
                if isinstance(owner, ast.Call)
                else self.fitters.get(_name(owner), "")
            )
            args = " ".join(ast.unparse(a) for a in node.args)
            if kind in _FITTERS:
                self.fits.append((kind, node.lineno, args))
            if re.search(r"\b\w*test\w*\b", args, re.I):
                self.leaks.append(self._leak("fit_on_test", node.lineno, code,
                    "The test data is passed to fit()."))  # fmt: skip
            if any(k.arg in {"eval_set", "validation_data"} and "test" in ast.unparse(k.value).lower()
                   for k in node.keywords):  # fmt: skip
                self.leaks.append(self._leak("test_set_tuning", node.lineno, code,
                    "The test set drives early stopping or model selection."))  # fmt: skip
        if name in {"eval", "exec"} and isinstance(node.func, ast.Name):
            self.risks.append({"file": self.path, "line": node.lineno, "what": f"calls {name}()"})
        if name == "system" and code.startswith("os."):
            self.risks.append({"file": self.path, "line": node.lineno, "what": "runs a shell"})
        self.generic_visit(node)

    def _leak(self, key: str, line: int, code: str, why: str) -> dict[str, Any]:
        return {"key": key, "file": self.path, "line": line, "code": code[:160], "why": why}

    def finish(self) -> None:
        if self.split_line is None:
            return
        for kind, line, args in self.fits:
            if line < self.split_line and "train" not in args.lower():
                selection = kind in {"SelectKBest", "SelectFromModel", "RFE"}
                self.leaks.append(
                    self._leak(
                        "feature_selection_before_split" if selection
                        else "preprocessing_before_split",
                        line, f"{kind}.fit({args})",
                        f"{kind} is fitted on all rows before train_test_split on line "
                        f"{self.split_line}.",
                    )
                )  # fmt: skip


_CONFIG_KEYS = {
    "epochs": "epochs", "num_epochs": "epochs", "n_epochs": "epochs", "max_epochs": "epochs",
    "batch_size": "batch_size", "bs": "batch_size", "lr": "learning_rate",
    "learning_rate": "learning_rate", "seed": "seeds", "random_seed": "seeds",
    "random_state": "seeds", "test_size": "test_fraction", "optimizer": "optimizer",
}  # fmt: skip
_HP_NAMES = {"n_estimators", "max_depth", "dropout", "weight_decay", "n_neighbors", "alpha",
             "gamma", "kernel", "subsample", "min_samples_leaf", "min_samples_split"}  # fmt: skip


def config_key(name: str) -> str | None:
    low = name.lower()
    if low in _CONFIG_KEYS:
        return _CONFIG_KEYS[low]
    return HYPERPARAMETER_PREFIX + low if low in _HP_NAMES else None


def _flatten(node: Any, depth: int = 0) -> Iterator[tuple[str, Any]]:
    if isinstance(node, dict) and depth < 8:
        for k, v in node.items():
            if isinstance(v, dict | list):
                yield from _flatten(v, depth + 1)
            else:
                yield str(k), v


def _requirements(name: str, text: str) -> list[dict[str, str]]:
    lines: list[str] = []
    base = name.rsplit("/", 1)[-1].lower()
    try:
        if base.endswith(".txt"):
            lines = [ln.split("#")[0].strip() for ln in text.splitlines()]
        elif base == "pyproject.toml":
            data = tomllib.loads(text)
            lines = list(data.get("project", {}).get("dependencies", []))
            poetry = data.get("tool", {}).get("poetry", {}).get("dependencies", {})
            lines += [f"{k}{v if isinstance(v, str) else ''}" for k, v in poetry.items()]
        elif base in {"environment.yml", "environment.yaml"}:
            for d in (yaml.safe_load(text) or {}).get("dependencies", []):
                lines += d.get("pip", []) if isinstance(d, dict) else [str(d).replace("=", "==", 1)]
    except (tomllib.TOMLDecodeError, yaml.YAMLError, AttributeError, TypeError):
        return []
    out = []
    for ln in lines:
        if m := re.match(r"^([A-Za-z0-9][\w.-]*)(?:\[[^\]]*\])?\s*([=<>!~^].*)?$", str(ln).strip()):
            out.append({"name": m.group(1), "constraint": (m.group(2) or "").strip(), "file": name})
    return out


def inspect(data: bytes | Path) -> dict[str, Any]:
    with open_archive(data) as z:
        listing: list[dict[str, Any]] = []
        found: dict[str, list[Any]] = {
            k: [] for k in ("values", "models", "leaks", "risks", "dependencies", "unparsed")
        }
        imports: set[str] = set()
        license_name, readme, entrypoints = "", "", []
        for path, entry in files(z):
            low, base = path.lower(), path.rsplit("/", 1)[-1].lower()
            roles: list[str] = []
            if low.endswith(CHECKPOINTS):
                roles.append("checkpoint")
            source = low.endswith((".py", ".ipynb"))
            wants = source or base.endswith((".md", ".rst", ".txt", ".toml", ".yml", ".yaml",
                                             ".json", ".cfg")) or "license" in base  # fmt: skip
            text = ""
            if wants and entry.file_size <= _MAX_SOURCE:
                with z.open(entry) as f:
                    text = f.read(_MAX_SOURCE).decode("utf-8", errors="replace")
            if base.startswith(("license", "licence", "copying")) and "/" not in path:
                roles.append("license")
                license_name = next(
                    (n for n, rx in _LICENSES if re.search(rx, text, re.I)), "unrecognised"
                )
            if base.startswith("readme") and "/" not in path:
                roles.append("documentation")
                readme = text[:20_000]
            if re.fullmatch(r"requirements[\w.-]*\.txt|pyproject\.toml|environment\.ya?ml", base):
                roles.append("dependencies")
                found["dependencies"] += _requirements(path, text)
            elif low.endswith((".yml", ".yaml", ".json")) and text and "package" not in base:
                try:
                    tree = yaml.safe_load(text) if low.endswith("ml") else json.loads(text)
                except (yaml.YAMLError, ValueError):
                    tree = None
                pairs = [(config_key(k), k, v) for k, v in _flatten(tree)]
                for key, raw, value in pairs:
                    if key and isinstance(value, int | float | str):
                        line = next(
                            (i for i, ln in enumerate(text.splitlines(), 1) if raw in ln), 1
                        )
                        found["values"].append(
                            {"key": key, "value": value, "file": path, "line": line,
                             "code": f"{raw}: {value}"}
                        )  # fmt: skip
                if any(k for k, _, _ in pairs):
                    roles.append("configuration")
            if source and text:
                try:
                    code = _notebook(text) if low.endswith(".ipynb") else text
                    v = _Visitor(path)
                    v.visit(ast.parse(code))
                    v.finish()
                except (SyntaxError, ValueError, RecursionError):
                    found["unparsed"].append(path)
                else:
                    imports |= v.imports
                    found["values"] += v.values
                    found["models"] += v.models
                    found["leaks"] += v.leaks
                    found["risks"] += v.risks
                    is_test = base.startswith("test_") or "/tests/" in f"/{low}"
                    if v.trains and not is_test:
                        roles.append("training")
                    if v.evaluates and not is_test:
                        roles.append("evaluation")
                    if (v.modules or v.models) and not is_test:
                        roles.append("model")
                    if v.loads:
                        roles.append("data loading")
                    if v.fits:
                        roles.append("preprocessing")
                    if v.has_main and low.endswith(".py"):
                        entrypoints.append(path)
            listing.append({"path": path, "size": entry.file_size, "roles": roles})
    return {
        "inspector": INSPECTOR,
        "files": sorted(listing, key=lambda f: (not f["roles"], f["path"]))[:2000],
        "file_count": len(listing),
        "license": license_name,
        "readme": readme,
        "entrypoints": sorted(entrypoints),
        "imports": sorted(imports),
        "leakage_checked": any(f["roles"] and "training" in f["roles"] for f in listing),
        **{k: v[:500] for k, v in found.items()},
    }


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    try:
        x, y = float(a), float(b)
    except (TypeError, ValueError):
        return str(a).strip().lower() == str(b).strip().lower()
    return abs(x - y) <= 1e-9 * max(1.0, abs(x), abs(y))


def compare(inspection: dict[str, Any], fields: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Line up what the code does with what the paper says. Every row cites file and line."""
    rows: list[dict[str, Any]] = []
    by_key: dict[str, list[dict[str, Any]]] = {}
    for v in inspection["values"]:
        by_key.setdefault(v["key"], []).append(v)
    models = {m["model"] for m in inspection["models"]}
    paper_model = fields.get("model", {}).get("value")
    if paper_model:
        hit = [m for m in inspection["models"] if m["model"] == paper_model]
        state = "MATCH" if hit else ("MISMATCH" if models else "NOT_FOUND")
        rows.append(
            {"key": "model", "label": "Model", "paper": paper_model,
             "code": ", ".join(sorted(models)) or None, "state": state,
             "evidence": [{"file": m["file"], "line": m["line"], "code": m["name"]}
                          for m in (hit or inspection["models"])[:5]]}
        )  # fmt: skip
    comparable = {
        "test_fraction", "train_fraction", "stratified", "cross_validation", "optimizer",
        "learning_rate", "batch_size", "epochs", "seeds", "normalization", "missing_values",
        "encoding",
    }  # fmt: skip
    for key in sorted(set(fields) | set(by_key)):
        if key not in comparable and not key.startswith(HYPERPARAMETER_PREFIX):
            continue
        field = fields.get(key, {})
        stated, found = field.get("value"), by_key.get(key, [])
        if stated is None and not found:
            continue
        values = list({str(v["value"]): v["value"] for v in found}.values())
        wanted = stated if isinstance(stated, list) else [stated]
        if stated is None:
            state = "CODE_ONLY"
        elif not found:
            state = "NOT_FOUND"
        elif all(any(_same(w, v) for v in values) for w in wanted):
            state = "MATCH" if len(values) <= len(wanted) else "PARTIAL"
        else:
            state = "MISMATCH"
        rows.append(
            {"key": key, "label": field.get("label") or key.removeprefix(HYPERPARAMETER_PREFIX),
             "paper": stated, "code": values[0] if len(values) == 1 else (values or None),
             "state": state,
             "evidence": [{"file": v["file"], "line": v["line"], "code": v["code"]}
                          for v in found[:5]]}
        )  # fmt: skip
    roles = {r for f in inspection["files"] for r in f["roles"]}
    missing = [
        {"component": name, "why": why}
        for name, why in (
            ("training", "No script that fits a model was found."),
            ("evaluation", "No script that computes predictions or scores was found."),
            ("dependencies", "No dependency manifest was found, so versions are unknown."),
            ("license", "No license file was found. Reuse is not clearly permitted."),
        )
        if name not in roles
    ]
    unpinned = [d["name"] for d in inspection["dependencies"] if "==" not in d["constraint"]]
    return {
        "rows": rows,
        "missing_components": missing,
        "unpinned_dependencies": unpinned[:50],
        "mismatches": sum(r["state"] == "MISMATCH" for r in rows),
        "matches": sum(r["state"] == "MATCH" for r in rows),
        "leaks": inspection["leaks"],
        "unavailable_checkpoints": "checkpoint" not in roles,
    }
