"""The synthetic demonstration study.

Nothing here is a real publication. The dataset comes from a formula with a fixed seed. The
"published" numbers in the paper are the measured means of a reference run of the same method
with seeds 100 to 109, so they are real measurements of synthetic data. The function
`reference_results` repeats that measurement, and a test checks it against `PUBLISHED`.
"""

from __future__ import annotations

import io
import zipfile
from typing import Any

import numpy as np
import pandas as pd

from replicalab.demo.pdf_builder import PaperSpec, TableSpec, build

DATASET_NAME = "Synthetic Pump Failure"
FILENAME = "synthetic_pump_failure.csv"
ROWS = 2000
REFERENCE_SEEDS = tuple(range(100, 110))
SPLIT = 0.2
FOREST = {"n_estimators": 200, "max_depth": 10}
PUBLISHED: dict[str, dict[str, tuple[float, float]]] = {
    "Random forest": {
        "accuracy": (0.8972, 0.014),
        "f1_macro": (0.8922, 0.0144),
        "roc_auc": (0.9637, 0.0055),
    },
    "Logistic regression": {
        "accuracy": (0.87, 0.0246),
        "f1_macro": (0.8631, 0.0258),
        "roc_auc": (0.9237, 0.021),
    },
}


def dataset() -> pd.DataFrame:
    rng = np.random.default_rng(20261225)
    n = ROWS
    hours = rng.gamma(4.0, 900.0, n)
    pressure = rng.normal(6.2, 0.9, n)
    temperature = 38 + 5.5 * (pressure - 6.2) + rng.normal(0, 4.5, n)
    vibration = rng.gamma(3.0, 0.8, n) + hours / 6000
    flow = 52 - 3.1 * (vibration - 3) + rng.normal(0, 5, n)
    current = rng.normal(14, 1.6, n) + 0.06 * (temperature - 38)
    humidity = rng.uniform(25, 85, n)
    age = rng.integers(1, 16, n)
    site = rng.choice(["north", "south", "coast"], n, p=[0.45, 0.35, 0.2])
    grade = rng.choice(["A", "B", "C"], n, p=[0.3, 0.5, 0.2])
    score = (
        0.9 * (vibration - 3.0) + 0.16 * (temperature - 38) - 0.07 * (flow - 52)
        + 0.0002 * (hours - 3600) + 0.9 * (site == "coast") + 0.8 * (grade == "C")
        + 2.4 * ((vibration > 4) & (temperature > 41)) + 1.1 * (pressure - 6.2) ** 2
        + rng.logistic(0, 0.3, n)
    )  # fmt: skip
    frame = pd.DataFrame(
        {
            "operating_hours": hours.round(0), "pressure_bar": pressure.round(2),
            "temperature_c": temperature.round(1), "vibration_mm_s": vibration.round(3),
            "flow_l_min": flow.round(1), "current_a": current.round(2), "humidity_pct": humidity.round(1),
            "age_years": age, "site": site, "seal_grade": grade,
        }
    )  # fmt: skip
    for column, share in (("humidity_pct", 0.04), ("current_a", 0.03)):
        frame.loc[rng.random(n) < share, column] = np.nan
    frame["failure"] = (score > np.quantile(score, 0.6)).astype(int)
    return frame


def csv() -> bytes:
    return dataset().to_csv(index=False, lineterminator="\n").encode()


def reference_results(
    seeds: tuple[int, ...] = REFERENCE_SEEDS,
) -> dict[str, dict[str, tuple[float, float]]]:
    """Measure the numbers printed in the paper. Written separately from the runner."""
    from sklearn.compose import make_column_transformer
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    frame = pd.read_csv(io.BytesIO(csv()))
    x, y = frame.drop(columns="failure"), frame["failure"]
    text = ["site", "seal_grade"]
    numeric = [c for c in x.columns if c not in text]
    scores: dict[str, dict[str, list[float]]] = {}
    for seed in seeds:
        a, b, ya, yb = train_test_split(x, y, test_size=SPLIT, random_state=seed, stratify=y)
        models = {
            "Random forest": RandomForestClassifier(random_state=seed, **FOREST),
            "Logistic regression": LogisticRegression(max_iter=1000),
        }
        for name, model in models.items():
            prepare = make_column_transformer(
                (make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), numeric),
                (OneHotEncoder(handle_unknown="ignore"), text),
            )
            fitted = make_pipeline(prepare, model).fit(a, ya)
            p = fitted.predict(b)
            row = scores.setdefault(name, {"accuracy": [], "f1_macro": [], "roc_auc": []})
            row["accuracy"].append(accuracy_score(yb, p))
            row["f1_macro"].append(f1_score(yb, p, average="macro"))
            row["roc_auc"].append(roc_auc_score(yb, fitted.predict_proba(b)[:, 1]))
    return {
        name: {m: (float(np.mean(v)), float(np.std(v, ddof=1))) for m, v in row.items()}
        for name, row in scores.items()
    }


def paper(published: dict[str, dict[str, tuple[float, float]]] | None = None) -> bytes:
    results = published or PUBLISHED
    cell = lambda pair: f"{pair[0] * 100:.2f} ± {pair[1] * 100:.2f}"
    rows = [["Model", "Accuracy (%)", "F1 macro (%)", "ROC-AUC (%)"]]
    rows += [
        [name, *(cell(r[m]) for m in ("accuracy", "f1_macro", "roc_auc"))]
        for name, r in results.items()
    ]
    best = results["Random forest"]["accuracy"][0] * 100
    spec = PaperSpec(
        title="Predicting Pump Failure from Routine Sensor Readings: A Synthetic Demonstration Study",
        authors=["Demo Author", "Example Researcher"],
        note="SYNTHETIC FIXTURE. This is not a real publication. It was written to demonstrate ReplicaLab.",
        abstract=(
            "This study examines whether routine sensor readings can predict pump failure. We train a random "
            "forest on a fully synthetic table and compare it with a logistic regression baseline. The random "
            f"forest reaches a mean test accuracy of {best:.2f}% over ten runs. All data in this document are "
            "artificial."
        ),
        sections=[
            ("1 Introduction", [
                "Unplanned pump failure interrupts production. The goal of this work is to predict failure from "
                "readings that are already collected. We treat the problem as binary classification of each pump.",
                "We hypothesize that vibration and temperature together carry most of the signal, and that a "
                "nonlinear model can use their interaction.",
            ]),
            ("2 Data", [
                f"We use the {DATASET_NAME} dataset, which was generated by a published formula with a fixed seed. "
                f"The dataset contains {ROWS} records with 10 features. The features include operating hours, "
                "pressure, temperature, vibration, flow, current, humidity, age, site and seal grade. The target "
                "variable is called \"failure\". The classes are imbalanced: 40% of the pumps failed.",
                "Two columns have missing readings. Missing values were replaced with the training median. Numeric "
                "features were standardized to zero mean and unit variance. Site and seal grade were one-hot encoded.",
            ]),
            ("3 Methods", [
                "The data were split 80/20 into training and test sets, stratified by class. All preprocessing "
                "steps were fitted on the training set only.",
                "Our model is a random forest classifier. Table 1 lists its settings. Logistic regression serves as "
                "a baseline.",
                TableSpec("Table 1. Hyperparameters of the random forest.",
                          [["Parameter", "Value"], ["Number of trees", "200"], ["Maximum depth", "10"]]),
                "All models were implemented in scikit-learn. The experiment was repeated over ten independent runs "
                "with different random splits.",
            ]),
            ("4 Results", [
                "Table 2 reports the mean and standard deviation of each metric on the test set over the ten runs.",
                TableSpec("Table 2. Test performance in percent, mean ± standard deviation.", rows),
                f"The random forest achieves an accuracy of {best:.2f}% and outperforms the logistic regression "
                "baseline on every metric except where noted." if best >= results["Logistic regression"]["accuracy"][0] * 100
                else f"The random forest achieves an accuracy of {best:.2f}%. The logistic regression baseline is "
                "slightly better, which suggests that most of the signal is linear.",
            ]),
            ("5 Limitations", [
                "The data are synthetic, so the numbers say nothing about real pumps. We do not report the random "
                "seeds of the individual runs, and we do not evaluate other splits.",
            ]),
        ],
    )  # fmt: skip
    return build(spec)


TRAIN_PY = '''"""Training script of the synthetic demonstration study."""

import argparse
import os

import pandas as pd
from sklearn.compose import make_column_transformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

CATEGORICAL = ["site", "seal_grade"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()

    frame = pd.read_csv(args.data)
    x, y = frame.drop(columns="failure"), frame["failure"]
    # The paper reports a 20% test split. This script uses 25%.
    x_train, x_test, y_train, y_test = train_test_split(
        x, y, test_size=0.25, random_state=args.seed, stratify=y
    )
    numeric = [c for c in x.columns if c not in CATEGORICAL]
    prepare = make_column_transformer(
        (make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), numeric),
        (OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
    )
    model = RandomForestClassifier(n_estimators=200, max_depth=10, random_state=args.seed)
    pipeline = make_pipeline(prepare, model)
    pipeline.fit(x_train, y_train)
    predicted = pipeline.predict(x_test)
    print(f"accuracy {accuracy_score(y_test, predicted):.4f}")
    pd.DataFrame({"y_true": y_test, "y_pred": predicted}).to_csv(
        os.path.join(args.output, "predictions.csv"), index=False
    )


if __name__ == "__main__":
    main()
'''
README_MD = """# Synthetic pump failure study

Code of the synthetic ReplicaLab demonstration. Not a real research project.

    python train.py --data data.csv --output results --seed 1
"""


def repository() -> bytes:
    files = {
        "README.md": README_MD, "train.py": TRAIN_PY,
        "requirements.txt": "pandas\nscikit-learn==1.10.0\n",
        "LICENSE": "MIT License\n\nPermission is hereby granted, free of charge, to any person obtaining a copy\n",
    }  # fmt: skip
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(zipfile.ZipInfo(f"synthetic-pump-study/{name}", (2026, 1, 1, 0, 0, 0)), text)
    return out.getvalue()


def as_facts() -> dict[str, Any]:
    """Ground truth for tests: what a correct reading of the paper contains."""
    return {
        "sample_count": ROWS, "feature_count": 10, "target": "failure", "test_fraction": SPLIT,
        "train_fraction": 1 - SPLIT, "stratified": True, "model": "random_forest", "hp.n_estimators": 200,
        "hp.max_depth": 10, "missing_values": "median", "normalization": "standard", "encoding": "one-hot",
        "run_count": 10, "task": "binary classification", "dataset_name": DATASET_NAME,
    }  # fmt: skip
