"""The fields of a methodology specification, in display order."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    group: str
    kind: str = "text"  # text, integer, number, fraction, list, boolean
    affects_run: bool = False


def _f(group: str, *rows: tuple[str, str, str, bool]) -> list[FieldSpec]:
    return [FieldSpec(k, label, group, kind, run) for k, label, kind, run in rows]


FIELDS: list[FieldSpec] = [
    *_f(
        "research",
        ("objective", "Research objective", "text", False),
        ("problem", "Problem formulation", "text", False),
        ("task", "Learning task", "text", True),
        ("inputs_outputs", "Inputs and outputs", "text", False),
        ("hypotheses", "Research hypotheses", "text", False),
    ),
    *_f(
        "dataset",
        ("dataset_name", "Dataset", "text", True),
        ("dataset_source", "Original source", "text", False),
        ("dataset_version", "Dataset version", "text", False),
        ("sample_count", "Number of samples", "integer", True),
        ("feature_count", "Number of features", "integer", True),
        ("features", "Feature descriptions", "text", False),
        ("target", "Target variable", "text", True),
        ("class_distribution", "Class distribution", "text", False),
        ("cleaning", "Data cleaning", "text", False),
        ("missing_values", "Missing-value treatment", "text", True),
        ("feature_engineering", "Feature engineering", "text", False),
        ("normalization", "Normalization", "text", True),
        ("encoding", "Encoding", "text", True),
    ),
    *_f(
        "experiment",
        ("train_fraction", "Training split", "fraction", True),
        ("validation_fraction", "Validation split", "fraction", True),
        ("test_fraction", "Test split", "fraction", True),
        ("stratified", "Stratified split", "boolean", True),
        ("cross_validation", "Cross-validation folds", "integer", True),
        ("model", "Model", "text", True),
        ("architecture", "Architecture details", "text", False),
        ("optimizer", "Optimizer", "text", True),
        ("loss", "Loss function", "text", False),
        ("learning_rate", "Learning rate", "number", True),
        ("lr_scheduler", "Learning-rate schedule", "text", False),
        ("batch_size", "Batch size", "integer", True),
        ("epochs", "Epochs", "integer", True),
        ("seeds", "Random seeds", "list", True),
        ("run_count", "Number of runs", "integer", True),
        ("early_stopping", "Early stopping", "text", False),
        ("framework", "Framework", "text", False),
        ("hardware", "Hardware", "text", False),
        ("code_url", "Source code", "text", False),
    ),
]
BY_KEY = {f.key: f for f in FIELDS}
HYPERPARAMETER_PREFIX = "hp."


def spec_for(key: str) -> FieldSpec:
    if key in BY_KEY:
        return BY_KEY[key]
    if key.startswith(HYPERPARAMETER_PREFIX):
        return FieldSpec(
            key, key.removeprefix(HYPERPARAMETER_PREFIX), "hyperparameters", "any", True
        )
    raise KeyError(key)


# Settings of iterative training that these models do not have.
_TRAINING = {"optimizer", "learning_rate", "batch_size", "epochs"}
_NOT_TRAINED = {
    "random_forest", "extra_trees", "decision_tree", "knn", "naive_bayes", "linear_regression",
    "ridge", "svm", "logistic_regression",
}  # fmt: skip


def affects_run(key: str, values: dict[str, Any]) -> bool:
    """Whether the experiment needs this field, given what the paper states elsewhere."""
    if not spec_for(key).affects_run or values.get(key) is not None:
        return spec_for(key).affects_run
    model = values.get("model")
    if key in _TRAINING and model in _NOT_TRAINED:
        return False
    if key in _TRAINING - {"learning_rate"} and model == "gradient_boosting":
        return False
    if values.get("cross_validation") is not None:
        return key not in {"train_fraction", "validation_fraction", "test_fraction"}
    if values.get("test_fraction") is not None:
        return key not in {"train_fraction", "validation_fraction", "cross_validation"}
    return True
