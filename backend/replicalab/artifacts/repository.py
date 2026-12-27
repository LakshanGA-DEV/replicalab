"""Static inspection of source archives. Nothing from an archive is ever executed here."""

from __future__ import annotations

import ast
import io
import json
import re
import stat
import tomllib
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from replicalab.core.config import get_settings
from replicalab.core.errors import Invalid
from replicalab.extraction.catalogue import HYPERPARAMETER_PREFIX

INSPECTOR = "repository-inspector/2"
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
    "Ridge": "ridge", "RidgeCV": "ridge", "LinearRegression": "linear_regression", "MLP": "mlp",
}  # fmt: skip
# These names are complete. The others need "Classifier" or "Regressor" behind them.
_WHOLE_NAMES = {
    "LogisticRegression",
    "LinearSVC",
    "SVC",
    "SVR",
    "GaussianNB",
    "Ridge",
    "RidgeCV",
    "LinearRegression",
}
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


_CONFIG_KEYS = {
    "epochs": "epochs", "epoch": "epochs", "batch_size": "batch_size", "bs": "batch_size",
    "batch_sz": "batch_size", "train_batch_size": "batch_size", "lr": "learning_rate",
    "learning_rate": "learning_rate", "base_lr": "learning_rate", "init_lr": "learning_rate",
    "initial_lr": "learning_rate", "max_lr": "learning_rate", "lr_max": "learning_rate", "seed": "seeds", "random_seed": "seeds", "random_state": "seeds",
    "manual_seed": "seeds", "test_size": "test_fraction", "optimizer": "optimizer",
    "validation_split": "validation_fraction", "n_splits": "cross_validation", "k_folds": "cross_validation",
}  # fmt: skip
_HP_NAMES = {
    **{n: n for n in ("n_estimators", "max_depth", "dropout", "weight_decay", "momentum", "n_neighbors",
                      "alpha", "gamma", "kernel", "subsample", "min_samples_leaf", "min_samples_split",
                      "l1_ratio", "label_smoothing", "warmup_steps")},
    "dropout_rate": "dropout", "dropout_prob": "dropout", "drop_rate": "dropout", "wd": "weight_decay",
    "n_heads": "n_heads", "num_heads": "n_heads", "n_head": "n_heads", "nhead": "n_heads",
    "n_layers": "n_layers", "num_layers": "n_layers", "n_layer": "n_layers",
    "d_ff": "feedforward_size", "dim_feedforward": "feedforward_size", "ffn_dim": "feedforward_size",
    "warmup": "warmup_steps", "num_warmup_steps": "warmup_steps", "smoothing": "label_smoothing",
    "hidden_size": "hidden_size", "hidden_dim": "hidden_size", "d_model": "hidden_size",
}  # fmt: skip


def config_key(name: str) -> str | None:
    """The setting that a name such as "nb_epoch", "batchSz" or "--weight-decay" stands for."""
    low = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower().strip("_-").replace("-", "_")
    counted = re.sub(r"^(?:num|nb|n|max|total)_(?=epochs?$)", "", low)
    if counted in _CONFIG_KEYS:
        # A lone "epoch" is the counter of a loop unless its name says how many there are.
        return _CONFIG_KEYS[counted] if counted != "epoch" or counted != low else None
    return HYPERPARAMETER_PREFIX + _HP_NAMES[low] if low in _HP_NAMES else None


_OPTIMIZERS = {
    "adam": "Adam", "adamw": "AdamW", "sgd": "SGD", "rmsprop": "RMSprop", "adagrad": "Adagrad",
    "adadelta": "Adadelta", "nadam": "NAdam", "radam": "RAdam", "lbfgs": "LBFGS", "lion": "Lion",
}  # fmt: skip
_SPLITTERS = {"KFold", "StratifiedKFold", "GroupKFold", "StratifiedGroupKFold", "RepeatedKFold",
              "RepeatedStratifiedKFold", "TimeSeriesSplit", "ShuffleSplit", "StratifiedShuffleSplit"}  # fmt: skip
_NO_METHOD = {
    "verbose",
    "n_jobs",
    "random_state",
    "warm_start",
    "max_iter",
    "cache_size",
    "silent",
    "probability",
}
_UNKNOWN = object()


def _uses_test_data(code: str) -> bool:
    """Whether an argument is the test set. "latest" and "contest" are not."""
    return bool(
        re.search(r"(?:^|[^a-z])[xy]?_?test(?:_?(?:set|data|x|y|ing)|s|\d)?(?![a-z])", code.lower())
    )


def _calculate(op: ast.operator, a: Any, b: Any) -> Any:
    if isinstance(op, ast.Add):
        return a + b
    if isinstance(op, ast.Sub):
        return a - b
    if isinstance(op, ast.Mult):
        return a * b
    if isinstance(op, ast.Div) and b:
        return a / b
    if isinstance(op, ast.Pow) and abs(a) <= 1000 and abs(b) <= 20:
        return a**b
    return _UNKNOWN


class _Names:
    """What the names of an archive stand for, read from the source without running it."""

    def __init__(self) -> None:
        self.constants: dict[str, dict[str, Any]] = {}  # File, name, value
        self.options: dict[str, dict[str, Any]] = {}  # File, command-line option, default

    def learn(self, path: str, tree: ast.AST) -> None:
        known, unclear = self.constants.setdefault(path, {}), set()
        options = self.options.setdefault(path, {})
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                value = self.value(node.value, path)
                for t in targets:
                    names = (
                        [_name(e) for e in t.elts]
                        if isinstance(t, ast.Tuple | ast.List)
                        else [_name(t)]
                    )
                    for name in names if isinstance(t, ast.Name | ast.Tuple | ast.List) else []:
                        clash = name in known and known[name] != value
                        if value is _UNKNOWN or clash or len(names) > 1:
                            unclear.add(name)
                        else:
                            known[name] = value
            elif isinstance(node, ast.AugAssign | ast.For | ast.comprehension):
                unclear |= {_name(n) for n in ast.walk(node.target)}
            elif isinstance(node, ast.Call):
                for flag, value in _option(node, lambda n: self.value(n, path)):
                    options[flag] = value
        for name in unclear:
            known.pop(name, None)

    def value(self, node: ast.AST, path: str, hidden: frozenset[str] = frozenset()) -> Any:
        """The constant that an expression stands for, or `_UNKNOWN`."""
        again = lambda n: self.value(n, path, hidden)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            v = again(node.operand)
            return -v if isinstance(v, int | float) else _UNKNOWN
        if isinstance(node, ast.BinOp):
            a, b = again(node.left), again(node.right)
            if all(type(v) in (int, float) for v in (a, b)):
                try:
                    return _calculate(node.op, a, b)
                except (OverflowError, ZeroDivisionError):
                    return _UNKNOWN
        if isinstance(node, ast.IfExp):  # "float(sys.argv[1]) if len(sys.argv) > 1 else 0.5"
            return again(node.orelse)
        if isinstance(node, ast.Tuple | ast.List):
            items = [again(e) for e in node.elts]
            return _UNKNOWN if any(v is _UNKNOWN for v in items) else items
        if isinstance(node, ast.Dict):
            pairs = [
                (again(k) if k else _UNKNOWN, again(v))
                for k, v in zip(node.keys, node.values, strict=True)
            ]
            return {k: v for k, v in pairs if isinstance(k, str) and v is not _UNKNOWN}
        if isinstance(node, ast.Call) and _name(node.func) == "dict" and not node.args:
            pairs = [(k.arg, again(k.value)) for k in node.keywords]
            return {k: v for k, v in pairs if k and v is not _UNKNOWN}
        if (
            isinstance(node, ast.Call)
            and _name(node.func) in {"int", "float", "str"}
            and len(node.args) == 1
        ):
            return again(node.args[0])
        if isinstance(node, ast.Name) and node.id not in hidden:
            return self.constants.get(path, {}).get(node.id, _UNKNOWN)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name | ast.Attribute):
            return self._attribute(node.attr, path)
        return _UNKNOWN

    def _attribute(self, name: str, path: str) -> Any:
        """`args.lr` or `settings.EPOCH`: an option here, else one that only one file defines."""
        if name in self.options.get(path, {}):
            return self.options[path][name]
        everywhere = [
            t[name] for t in [*self.options.values(), *self.constants.values()] if name in t
        ]
        same = everywhere and all(v == everywhere[0] for v in everywhere)
        return everywhere[0] if same else _UNKNOWN


def _option(node: ast.Call, value: Callable[[ast.AST], Any]) -> Iterator[tuple[str, Any]]:
    """The name and the default of a command-line option of argparse, click, absl or TensorFlow."""
    name = _name(node.func)
    given = {k.arg: k.value for k in node.keywords if k.arg}
    words = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
    default = _UNKNOWN
    if name in {"add_argument", "option", "Option"} and words and "default" in given:
        default = value(given["default"])
        long = [w for w in words if w.startswith("--")] or words
        flag = str(value(given["dest"])) if "dest" in given else long[0].split("/")[0].lstrip("-")
    elif re.fullmatch(r"DEFINE_(?:float|integer|string|bool\w*|enum)", name) and len(node.args) > 1:
        flag, default = words[0] if words else "", value(node.args[1])
    if default is not _UNKNOWN and flag:
        yield flag.replace("-", "_"), default


class _Visitor(ast.NodeVisitor):
    """Collects findings from one Python file, each with its line number."""

    def __init__(self, path: str, names: _Names | None = None) -> None:
        self.path = path
        self.names = names or _Names()
        self.values: list[dict[str, Any]] = []
        self.fallback: list[dict[str, Any]] = []
        self.models: list[dict[str, Any]] = []
        self.leaks: list[dict[str, Any]] = []
        self.risks: list[dict[str, Any]] = []
        self.imports: set[str] = set()
        self.split_line: int | None = None
        self.fits: list[tuple[str, int, str]] = []
        self.has_main = False
        self.trains = self.evaluates = self.loads = self.modules = False
        self.fitters: dict[str, str] = {}
        self.classes: set[str] = set()
        self.hidden: frozenset[str] = frozenset()

    def value(self, node: ast.AST) -> Any:
        return self.names.value(node, self.path, self.hidden)

    def add(self, key: str, value: Any, line: int, code: str) -> None:
        self._record(self.values, key, value, line, code)

    def _record(self, to: list[dict[str, Any]], key: str, value: Any, line: int, code: str) -> None:
        if value is None or value is _UNKNOWN or isinstance(value, dict):
            return
        if key == "learning_rate" and (not isinstance(value, int | float) or value <= 0):
            return
        if key == "optimizer":
            value = _OPTIMIZERS.get(str(value).lower(), value)
        entry = {"key": key, "value": value, "file": self.path, "line": line, "code": code[:160]}
        if entry not in to:
            to.append(entry)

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
        self.classes.add(node.name)
        if any(_name(b) in {"Module", "LightningModule", "Model"} for b in node.bases):
            self.modules = True
            self.models.append(
                {"model": "custom_network", "name": node.name, "file": self.path,
                 "line": node.lineno, "parameters": {}}
            )  # fmt: skip
        if any(_name(b) in {"Dataset", "IterableDataset"} for b in node.bases):
            self.loads = True
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        arguments = [*node.args.posonlyargs, *node.args.args]
        defaults = zip(arguments[::-1], node.args.defaults[::-1], strict=False)
        named = [*defaults, *zip(node.args.kwonlyargs, node.args.kw_defaults, strict=True)]
        if re.match(
            r"(?:main|train|run|fit|make_model|build_model|create_model)(?:_|$)", node.name
        ):
            for a, default in named:
                # A default counts only when nothing else in the file says what is used.
                if default is not None and (key := config_key(a.arg)):
                    self._record(self.fallback, key, self.value(default), a.lineno,
                                 f"def {node.name}({a.arg}={ast.unparse(default)})")  # fmt: skip
        before = self.hidden
        self.hidden |= {a.arg for a in [*arguments, *node.args.kwonlyargs]}
        self.generic_visit(node)
        self.hidden = before

    def visit_If(self, node: ast.If) -> None:
        if isinstance(node.test, ast.Compare) and _name(node.test.left) == "__name__":
            self.has_main = True
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:
        """`for epoch in range(start, start + 200)` runs 200 epochs."""
        it = node.iter
        if isinstance(it, ast.Call) and it.args and _name(it.func) in {"tqdm", "trange"}:
            it = it.args[0] if _name(it.func) == "tqdm" else it
        counts = isinstance(it, ast.Call) and _name(it.func) in {"range", "trange"} and it.args
        if counts and re.search(r"(?:^|_)epochs?(?:$|_)|^ep$", _name(node.target).lower()):
            assert isinstance(it, ast.Call)
            total: Any = _UNKNOWN
            if len(it.args) == 1:
                total = self.value(it.args[0])
            else:
                start, stop = it.args[0], it.args[1]
                first, last = self.value(start), self.value(stop)
                if isinstance(stop, ast.BinOp) and isinstance(stop.op, ast.Add) \
                        and ast.dump(stop.left) == ast.dump(start):  # fmt: skip
                    total = self.value(stop.right)
                elif type(last) is int:
                    # An unknown start is where a stopped run goes on, so the end is the total.
                    total = last - first if type(first) is int else last
            if type(total) is int and total > 0:
                self.add("epochs", total, node.lineno, ast.unparse(node).splitlines()[0])
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            self._named(name, self.value(node.value), node.lineno, ast.unparse(node))
            if isinstance(node.value, ast.Call) and _name(node.value.func) in _FITTERS:
                self.fitters[name] = _name(node.value.func)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if isinstance(node.target, ast.Name) and node.value is not None:
            self._named(node.target.id, self.value(node.value), node.lineno, ast.unparse(node))
        self.generic_visit(node)

    def visit_Dict(self, node: ast.Dict) -> None:
        for k, v in zip(node.keys, node.values, strict=True):
            if isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value != "alpha":
                self._named(k.value, self.value(v), k.lineno, f"{k.value!r}: {ast.unparse(v)}")
        self.generic_visit(node)

    def _named(self, name: str, value: Any, line: int, code: str) -> None:
        key = config_key(name)
        if key is None or isinstance(value, bool | list):
            return
        if isinstance(value, str) and (
            key not in {"optimizer", "hp.kernel", "hp.gamma"}
            or (key == "optimizer" and value.lower() not in _OPTIMIZERS)
        ):
            return
        if key in {"test_fraction", "validation_fraction"} and not (
            type(value) is float and 0 < value < 1
        ):
            return
        if key == "cross_validation" and not (type(value) is int and value > 1):
            return
        self.add(key, value, line, code)

    def _seed(self, node: ast.AST) -> Any:
        """`1337 + rank` still begins with a known seed."""
        value = self.value(node)
        if value is _UNKNOWN and isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            parts = [v for v in (self.value(node.left), self.value(node.right)) if type(v) is int]
            value = parts[0] if len(parts) == 1 else _UNKNOWN
        return value if type(value) is int else _UNKNOWN

    def visit_Call(self, node: ast.Call) -> None:
        name = _name(node.func)
        code = ast.unparse(node)
        kwargs: dict[str, Any] = {}
        for k in node.keywords:
            value = self.value(k.value)
            if k.arg is None and isinstance(value, dict):
                kwargs |= value  # Model(**params)
            elif k.arg and value is not _UNKNOWN:
                kwargs[k.arg] = value
        estimator = self._estimator(name, kwargs, node, code)
        self._split(name, kwargs, node, code)
        self._optimizer(name, kwargs, node, code)
        if name in {"StandardScaler", "MinMaxScaler", "RobustScaler"}:
            kind = {"StandardScaler": "standard", "MinMaxScaler": "minmax"}.get(name, "robust")
            self.add("normalization", kind, node.lineno, code)
        if name == "SimpleImputer":
            self.add("missing_values", kwargs.get("strategy", "mean"), node.lineno, code)
        if name == "OneHotEncoder":
            self.add("encoding", "one-hot", node.lineno, code)
        if name in {"Dropout", "Dropout1d", "Dropout2d", "SpatialDropout1D", "AlphaDropout"}:
            rate = kwargs.get(
                "p", kwargs.get("rate", self.value(node.args[0]) if node.args else _UNKNOWN)
            )
            if type(rate) in (int, float):
                self.add(HYPERPARAMETER_PREFIX + "dropout", rate, node.lineno, code)
        if (
            name.endswith("seed") or name in {"seed_everything", "default_rng", "RandomState"}
        ) and node.args:
            self.add("seeds", self._seed(node.args[0]), node.lineno, code)
        if name in {"batch", "padded_batch"} and isinstance(node.func, ast.Attribute) and node.args:
            size = self.value(node.args[0])
            self.add("batch_size", size if type(size) is int else None, node.lineno, code)
        for flag, value in _option(node, self.value):
            self._named(flag, value, node.lineno, code)
        # Step sizes of a schedule share their names with settings of models.
        if (
            not estimator
            and not re.search(r"LR$|Scheduler$|Dropout", name)
            and name != "add_argument"
        ):
            for given, value in kwargs.items():
                if given == "random_state" or not (
                    name == "train_test_split" or name in _SPLITTERS
                    # "alpha" of a function is the transparency of a plot more often than a penalty.
                    or (name[:1].islower() and given in {"alpha", "gamma", "kernel"})
                ):  # fmt: skip
                    self._named(given, value, node.lineno, code)
        if name in {"fit", "backward", "train_on_batch", "fit_generator"}:
            self.trains = True
        if name in {
            "predict",
            "predict_proba",
            "score",
            "eval",
            "classification_report",
            "evaluate",
        } or (name.endswith("_score")):
            self.evaluates = True
        if name in {
            "read_csv",
            "load_dataset",
            "loadtxt",
            "genfromtxt",
            "read_parquet",
            "load_data",
            "DataLoader",
        }:
            self.loads = True
        if name in {"fit", "fit_transform", "fit_resample"} and isinstance(
            node.func, ast.Attribute
        ):
            self._fit(node, node.func.value, code)
        if name in {"eval", "exec"} and isinstance(node.func, ast.Name):
            self.risks.append({"file": self.path, "line": node.lineno, "what": f"calls {name}()"})
        if name == "system" and code.startswith("os."):
            self.risks.append({"file": self.path, "line": node.lineno, "what": "runs a shell"})
        self.generic_visit(node)

    def _estimator(self, name: str, kwargs: dict[str, Any], node: ast.Call, code: str) -> bool:
        for start, model in ESTIMATORS.items():
            whole = name == start and start in _WHOLE_NAMES and name not in self.classes
            if not whole and not re.fullmatch(rf"{start}(?:Classifier|Regressor|Cls|Reg)", name):
                continue
            self.models.append(
                {"model": model, "name": name, "file": self.path, "line": node.lineno,
                 "parameters": {k: v for k, v in kwargs.items() if v is None or isinstance(v, str | int | float | list)}}
            )  # fmt: skip
            for k, v in kwargs.items():
                if k == "random_state":
                    self.add("seeds", v, node.lineno, code)
                elif k == "solver" and model == "mlp":
                    self.add("optimizer", v, node.lineno, code)
                elif k not in _NO_METHOD:
                    self.add(HYPERPARAMETER_PREFIX + k, v, node.lineno, code)
            return True
        return False

    def _split(self, name: str, kwargs: dict[str, Any], node: ast.Call, code: str) -> None:
        if name in _SPLITTERS:
            folds = kwargs.get("n_splits", self.value(node.args[0]) if node.args else _UNKNOWN)
            self.add(
                "cross_validation", folds if folds is not _UNKNOWN else None, node.lineno, code
            )
            if not node.args and not node.keywords:
                self.add("cross_validation", 10 if "Shuffle" in name else 5, node.lineno, code)
        elif type(kwargs.get("cv")) is int:
            self.add("cross_validation", kwargs["cv"], node.lineno, code)
        if name in _SPLITTERS or name == "train_test_split":
            for given, key in (("test_size", "test_fraction"), ("train_size", "train_fraction")):
                if type(kwargs.get(given)) is float:
                    self.add(key, kwargs[given], node.lineno, code)
        if name != "train_test_split":
            return
        self.split_line = min(self.split_line or node.lineno, node.lineno)
        words = {k.arg for k in node.keywords}
        if not words & {"test_size", "train_size", None}:
            self.add("test_fraction", 0.25, node.lineno, code)  # The default of scikit-learn.
        stratify = any(
            k.arg == "stratify" and not (isinstance(k.value, ast.Constant) and not k.value.value)
            for k in node.keywords
        )
        self.add("stratified", stratify, node.lineno, code)

    def _optimizer(self, name: str, kwargs: dict[str, Any], node: ast.Call, code: str) -> None:
        known = _OPTIMIZERS.get(re.sub(r"Optimizer$", "", name).lower())
        if known is None or name in self.classes or not name[:1].isupper():
            return
        self.add("optimizer", known, node.lineno, code)
        betas = kwargs.get("betas")
        if isinstance(betas, list) and len(betas) == 2:
            for name_, beta in zip(("beta1", "beta2"), betas, strict=True):
                self.add(HYPERPARAMETER_PREFIX + name_, beta, node.lineno, code)
        first = [v for v in map(self.value, node.args[:2]) if type(v) in (int, float)]
        if first and "lr" not in kwargs and "learning_rate" not in kwargs:
            self.add("learning_rate", first[0], node.lineno, code)

    def _fit(self, node: ast.Call, owner: ast.AST, code: str) -> None:
        kind = (
            _name(owner.func) if isinstance(owner, ast.Call) else self.fitters.get(_name(owner), "")
        )
        args = " ".join(ast.unparse(a) for a in node.args)
        if kind in _FITTERS:
            self.fits.append((kind, node.lineno, args))
        if _uses_test_data(args):
            self.leaks.append(self._leak("fit_on_test", node.lineno, code,
                "The test data is passed to fit()."))  # fmt: skip
        if any(k.arg in {"eval_set", "validation_data"} and _uses_test_data(ast.unparse(k.value))
               for k in node.keywords):  # fmt: skip
            self.leaks.append(self._leak("test_set_tuning", node.lineno, code,
                "The test set drives early stopping or model selection."))  # fmt: skip

    def _leak(self, key: str, line: int, code: str, why: str) -> dict[str, Any]:
        return {"key": key, "file": self.path, "line": line, "code": code[:160], "why": why}

    def finish(self) -> None:
        said = {v["key"] for v in self.values}
        self.values += [v for v in self.fallback if v["key"] not in said]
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
        names, parsed = _Names(), {}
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
                    tree = ast.parse(code)
                    names.learn(path, tree)
                except (
                    SyntaxError,
                    ValueError,
                    RecursionError,
                    AttributeError,
                    TypeError,
                    MemoryError,
                ):
                    found["unparsed"].append(path)
                else:
                    parsed[path] = (tree, roles)
            listing.append({"path": path, "size": entry.file_size, "roles": roles})
    for path, (tree, roles) in parsed.items():  # Now the names of every file are known.
        low, base = path.lower(), path.rsplit("/", 1)[-1].lower()
        v = _Visitor(path, names)
        try:
            v.visit(tree)
        except RecursionError:
            found["unparsed"].append(path)
            continue
        v.finish()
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
        # Many scripts have no main block and simply start: they loop or read options at the top level.
        starts = any(
            isinstance(n, ast.For | ast.While)
            or any(isinstance(c, ast.Call) and _name(c.func) == "parse_args" for c in ast.walk(n))
            for n in tree.body if not isinstance(n, ast.FunctionDef | ast.ClassDef)
        )  # fmt: skip
        if (v.has_main or (starts and v.trains)) and low.endswith(".py"):
            entrypoints.append(path)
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
    paper_model = fields.get("model", {}).get("value")
    if paper_model:
        plain = lambda t: re.sub(r"[^a-z0-9]", "", str(t).lower())
        own = [m for m in inspection["models"] if m["model"] == "custom_network"]
        known = [m for m in inspection["models"] if m["model"] != "custom_network"]
        # A network written by the authors has no fixed name. Its class often carries the paper's.
        hit = [m for m in known if m["model"] == paper_model]
        hit = hit or [m for m in own if plain(paper_model) in plain(m["name"])]
        state = "MATCH" if hit else "MISMATCH" if known and not own else "NOT_FOUND"
        names = [
            m["name"] if m["model"] == "custom_network" else m["model"]
            for m in hit or [*known, *own]
        ]
        rows.append(
            {"key": "model", "label": "Model", "paper": paper_model,
             "code": ", ".join(list(dict.fromkeys(names))[:6]) or None, "state": state,
             "evidence": [{"file": m["file"], "line": m["line"], "code": m["name"]}
                          for m in (hit or [*known, *own])[:5]]}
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
        values: list[Any] = []
        for v in found:
            if not any(_same(v["value"], w) for w in values):  # 1 and 1.0 are one value.
                values.append(v["value"])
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
