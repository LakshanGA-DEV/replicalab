"""Validated experiment configuration and where each value came from."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from replicalab.verification.metrics import METRICS

Origin = Literal["PAPER", "INFERRED", "USER", "DEFAULT"]

# Parameters each model accepts, with type and range. Anything else is rejected, so a
# configuration can never smuggle an unexpected argument into the runner.
_int = lambda low, high: ("int", low, high)
_float = lambda low, high: ("float", low, high)
_TREE = {
    "max_depth": _int(1, 1000),
    "min_samples_split": _int(2, 100_000),
    "min_samples_leaf": _int(1, 100_000),
    "max_features": ("choice", ["sqrt", "log2"], None),
}
MODEL_PARAMETERS: dict[str, dict[str, tuple[str, Any, Any]]] = {
    "logistic_regression": {"C": _float(1e-8, 1e8), "max_iter": _int(1, 100_000)},
    "linear_regression": {},
    "ridge": {"alpha": _float(0, 1e8)},
    "random_forest": {"n_estimators": _int(1, 5000), **_TREE},
    "extra_trees": {"n_estimators": _int(1, 5000), **_TREE},
    "gradient_boosting": {
        "n_estimators": _int(1, 5000),
        "learning_rate": _float(1e-6, 10),
        "subsample": _float(0.01, 1),
        **_TREE,
    },
    "svm": {
        "C": _float(1e-8, 1e8),
        "kernel": ("choice", ["linear", "poly", "rbf", "sigmoid"], None),
        "gamma": _float(1e-10, 1e6),
    },
    "knn": {
        "n_neighbors": _int(1, 10_000),
        "weights": ("choice", ["uniform", "distance"], None),
    },
    "decision_tree": _TREE,
    "naive_bayes": {},
    "mlp": {
        "hidden_layer_sizes": ("layers", 1, 4096),
        "alpha": _float(0, 1e4),
        "learning_rate_init": _float(1e-8, 10),
        "max_iter": _int(1, 10_000),
        "batch_size": _int(1, 100_000),
    },
}

# What scikit-learn uses when a parameter is left out. A test compares this table with the library.
LIBRARY_DEFAULTS: dict[str, dict[str, Any]] = {
    "logistic_regression": {"C": 1.0, "max_iter": 100},
    "ridge": {"alpha": 1.0},
    "random_forest": {"n_estimators": 100, "max_depth": None, "min_samples_split": 2,
                      "min_samples_leaf": 1},
    "extra_trees": {"n_estimators": 100, "max_depth": None, "min_samples_split": 2,
                    "min_samples_leaf": 1},
    "gradient_boosting": {"n_estimators": 100, "learning_rate": 0.1, "subsample": 1.0,
                          "max_depth": 3, "min_samples_split": 2, "min_samples_leaf": 1},
    "svm": {"C": 1.0, "kernel": "rbf", "gamma": "scale"},
    "knn": {"n_neighbors": 5, "weights": "uniform"},
    "decision_tree": {"max_depth": None, "min_samples_split": 2, "min_samples_leaf": 1},
    "mlp": {"hidden_layer_sizes": [100], "alpha": 0.0001, "learning_rate_init": 0.001,
            "max_iter": 200},
}  # fmt: skip


def model_options() -> dict[str, dict[str, dict[str, Any]]]:
    """The same table for the interface, so its form cannot drift from the validation."""
    return {
        model: {
            name: {"kind": kind, "choices": low}
            if kind == "choice"
            else {"kind": kind, "min": low, "max": high}
            for name, (kind, low, high) in parameters.items()
        }
        for model, parameters in MODEL_PARAMETERS.items()
    }


CLASSIFIERS_ONLY = {"logistic_regression", "naive_bayes"}
REGRESSORS_ONLY = {"linear_regression"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SplitConfig(Strict):
    method: Literal["holdout", "group", "chronological", "predefined", "cross_validation"] = (
        "holdout"
    )
    test_fraction: float = Field(default=0.2, gt=0, lt=1)
    validation_fraction: float = Field(default=0.0, ge=0, lt=1)
    stratified: bool = False
    split_seed: int | None = Field(default=None, ge=0, le=2**32 - 1)
    folds: int = Field(default=5, ge=2, le=50)
    split_column: str = ""
    train_value: str = ""
    test_value: str = ""
    group_column: str = ""
    time_column: str = ""

    @model_validator(mode="after")
    def _complete(self) -> SplitConfig:
        if self.test_fraction + self.validation_fraction >= 1:
            raise ValueError("The test and validation fractions leave no training data.")
        needed = {"group": ["group_column"], "chronological": ["time_column"],
                  "predefined": ["split_column", "train_value", "test_value"]}  # fmt: skip
        for name in needed.get(self.method, []):
            if not getattr(self, name):
                raise ValueError(f"A {self.method} split needs {name}.")
        return self


class PreprocessingConfig(Strict):
    missing: Literal["none", "mean", "median", "most_frequent", "zero", "drop"] = "none"
    scaling: Literal["none", "standard", "minmax", "robust"] = "none"
    encoding: Literal["none", "one-hot", "ordinal"] = "one-hot"


class ModelConfig(Strict):
    name: str = "logistic_regression"
    parameters: dict[str, Any] = {}

    @model_validator(mode="after")
    def _known(self) -> ModelConfig:
        allowed = MODEL_PARAMETERS.get(self.name)
        if allowed is None:
            raise ValueError(f"Unknown model {self.name}.")
        for key, value in self.parameters.items():
            if key not in allowed:
                raise ValueError(f"{self.name} has no parameter {key}.")
            kind, low, high = allowed[key]
            if kind == "choice":
                ok = value in low
            elif kind == "layers":
                ok = (
                    isinstance(value, list)
                    and 1 <= len(value) <= 10
                    and all(type(v) is int and low <= v <= high for v in value)
                )
            else:
                right = type(value) is int or (kind == "float" and type(value) is float)
                ok = right and low <= value <= high
            if not ok:
                raise ValueError(f"{key} is out of range for {self.name}.")
        return self


# Networks of the PyTorch template, in the words of the interface.
NETWORKS = {
    "mlp": "Fully connected network",
    "plain": "Deep network without shortcuts",
    "resnet": "Residual network",
    "transformer": "Attention network",
}
# How a paper's settings are called in the training configuration.
TRAINING_NAMES = {
    "n_layers": "blocks", "hidden_size": "width", "n_heads": "heads",
    "feedforward_size": "feedforward",
}  # fmt: skip


class TrainingConfig(Strict):
    """Used by the PyTorch template."""

    architecture: Literal["mlp", "plain", "resnet", "transformer"] = "mlp"
    blocks: int = Field(default=3, ge=1, le=64)
    width: int = Field(default=64, ge=2, le=2048)
    feedforward: int = Field(default=128, ge=2, le=8192)
    heads: int = Field(default=4, ge=1, le=64)
    momentum: float = Field(default=0.0, ge=0, lt=1)
    beta1: float = Field(default=0.9, ge=0, lt=1)
    beta2: float = Field(default=0.999, ge=0, lt=1)
    label_smoothing: float = Field(default=0.0, ge=0, lt=1)
    schedule: Literal["constant", "step", "cosine", "warmup"] = "constant"
    warmup_steps: int = Field(default=0, ge=0, le=1_000_000)
    epochs: int = Field(default=20, ge=1, le=5000)
    batch_size: int = Field(default=32, ge=1, le=100_000)
    learning_rate: float = Field(default=1e-3, gt=0, le=10)
    optimizer: Literal["adam", "adamw", "sgd", "rmsprop"] = "adam"
    weight_decay: float = Field(default=0.0, ge=0, le=10)
    hidden_layers: list[int] = Field(default=[64], max_length=10)
    dropout: float = Field(default=0.0, ge=0, lt=1)
    early_stopping_patience: int = Field(default=0, ge=0, le=1000)

    @field_validator("hidden_layers")
    @classmethod
    def _sizes(cls, value: list[int]) -> list[int]:
        if any(not 1 <= v <= 4096 for v in value):
            raise ValueError("Layer sizes must be between 1 and 4096.")
        return value

    @model_validator(mode="after")
    def _fits(self) -> TrainingConfig:
        if self.architecture == "transformer" and self.width % self.heads:
            raise ValueError("The width of an attention network must be a multiple of its heads.")
        if self.schedule == "warmup" and not self.warmup_steps:
            raise ValueError("A warm-up needs at least one warm-up step.")
        return self


class ExperimentConfig(Strict):
    framework: Literal["sklearn", "pytorch", "repository"] = "sklearn"
    task: Literal["classification", "regression"] = "classification"
    target: str = Field(min_length=1, max_length=200)
    positive_label: str | None = None
    drop_columns: list[str] = []
    separator: Literal[",", "\t", ";"] = ","
    split: SplitConfig = SplitConfig()
    preprocessing: PreprocessingConfig = PreprocessingConfig()
    model: ModelConfig = ModelConfig()
    training: TrainingConfig = TrainingConfig()
    seeds: list[int] = Field(default=[0], min_length=1, max_length=50)
    entrypoint: str = ""
    arguments: list[str] = Field(default=[], max_length=40)

    @model_validator(mode="after")
    def _consistent(self) -> ExperimentConfig:
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("Each seed can be used once.")
        if any(not 0 <= s < 2**32 for s in self.seeds):
            raise ValueError("Seeds must be between 0 and 4294967295.")
        if self.framework == "sklearn":
            if self.task == "regression" and self.model.name in CLASSIFIERS_ONLY:
                raise ValueError(f"{self.model.name} is a classifier, but the task is regression.")
            if self.task == "classification" and self.model.name in REGRESSORS_ONLY:
                raise ValueError(f"{self.model.name} cannot be used for classification.")
        if self.framework == "repository":
            if not self.entrypoint.endswith(".py") or ".." in self.entrypoint:
                raise ValueError("Choose a Python file from the snapshot as the entry point.")
            if self.entrypoint.startswith("/"):
                raise ValueError("The entry point must be a relative path.")
        if any(len(a) > 300 or re.search(r"[\x00-\x1f]", a) for a in self.arguments):
            raise ValueError("Arguments must be short single-line values.")
        return self


class Limits(Strict):
    cpus: float = Field(default=1.0, gt=0, le=64)
    memory_mb: int = Field(default=1024, ge=128, le=262_144)
    timeout_seconds: int = Field(default=600, ge=5, le=86_400)
    disk_mb: int = Field(default=512, ge=16, le=102_400)
    pids: int = Field(default=128, ge=16, le=4096)
    artifact_mb: int = Field(default=100, ge=1, le=10_240)
    gpus: int = Field(default=0, ge=0, le=16)
    network: Literal["none"] = "none"


class MetricTarget(Strict):
    metric: str
    published_metric: str
    published_value: float
    tolerance: float = Field(gt=0)
    tolerance_kind: Literal["absolute", "relative"] = "absolute"
    mode: Literal["two_sided", "non_inferior"] = "two_sided"
    required: bool = True

    @model_validator(mode="after")
    def _valid(self) -> MetricTarget:
        if self.metric not in METRICS:
            raise ValueError(f"Unknown metric {self.metric}.")
        if self.tolerance_kind == "relative" and self.published_value == 0:
            raise ValueError("A relative tolerance needs a published value other than zero.")
        return self


CONDITIONS = (
    "dataset_identity", "split_match", "preprocessing_match", "model_match",
    "hyperparameters_match", "seed_policy",
)  # fmt: skip


class ProtocolDefinition(Strict):
    """What counts as reproduced. Fixed before the first run."""

    metrics: list[MetricTarget] = Field(min_length=1, max_length=20)
    required_runs: int = Field(default=3, ge=1, le=50)
    conditions: list[Literal[
        "dataset_identity", "split_match", "preprocessing_match", "model_match",
        "hyperparameters_match", "seed_policy",
    ]] = ["dataset_identity", "split_match", "model_match"]  # fmt: skip
    confidence_level: float = Field(default=0.95, ge=0.8, le=0.999)
    alpha: float = Field(default=0.05, gt=0, lt=0.5)
    equivalence_required: bool = False
    correction: Literal["none", "holm", "benjamini-hochberg"] = "holm"
    evaluation_split: str = "test"
    notes: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def _unique(self) -> ProtocolDefinition:
        names = [m.metric for m in self.metrics]
        if len(set(names)) != len(names):
            raise ValueError("Each metric can appear once in a protocol.")
        if not any(m.required for m in self.metrics):
            raise ValueError("At least one metric must be required.")
        if self.equivalence_required and self.required_runs < 3:
            raise ValueError("Equivalence testing needs at least three runs.")
        return self
