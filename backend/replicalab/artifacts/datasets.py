"""Dataset profiling and leakage checks."""

from __future__ import annotations

import gzip
import io
import re
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from replicalab.core.errors import Invalid
from replicalab.verification.metrics import MetricUndefined, _auc

ANALYZER = "dataset-analyst/2"
MAX_COLUMNS = 2000
_ID_NAME = re.compile(
    r"(?:^|_|\b)(?:id|uuid|patient|subject|user|customer|person|group|session|device)(?:$|_|\b)",
    re.I,
)
_TARGET_NAMES = ("target", "label", "class", "outcome", "y", "diagnosis", "response")


# What an empty cell can look like. pandas also counts "None", but that is often a class of its own,
# such as "no sleep disorder". The runner reads files in exactly the same way.
MISSING = ("", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan", "1.#IND", "1.#QNAN",
           "<NA>", "N/A", "NA", "NULL", "NaN", "n/a", "nan", "null")  # fmt: skip


def separator(head: bytes, filename: str) -> str:
    """Comma, tab or semicolon, decided by the first line."""
    if ".tsv" in filename.lower():
        return "\t"
    first = head.decode("utf-8", errors="replace").lstrip("\ufeff").splitlines()[:1]
    line = re.sub(r'"[^"]*"', "", first[0]) if first else ""
    return next((s for s in (",", ";", "\t") if s in line), ",")


def separator_of(path: Path, filename: str) -> str:
    with path.open("rb") as f:
        head = f.read(200_000)
    if head[:2] == b"\x1f\x8b":
        with gzip.open(path) as z:
            head = z.read(200_000)
    return separator(head, filename)


def none_to_missing(frame: pd.DataFrame) -> pd.DataFrame:
    """In a column of numbers "None" can only mean that the value is missing."""
    for c in frame.columns:
        if pd.api.types.is_numeric_dtype(frame[c]) or not (frame[c] == "None").any():
            continue
        rest = frame[c].where(frame[c] != "None")
        numbers = pd.to_numeric(rest, errors="coerce")
        if rest.notna().any() and numbers.notna().sum() == rest.notna().sum():
            frame[c] = numbers
    return frame


def load(path: Path, filename: str = "") -> pd.DataFrame:
    raw = path.read_bytes()
    if raw[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            raw = f.read(500 * 1024 * 1024 + 1)
        if len(raw) > 500 * 1024 * 1024:
            raise Invalid("The unpacked file is larger than 500 MB.")
    if b"\x00" in raw[:4096]:
        raise Invalid("This is not a text table. Upload a CSV or TSV file.", code="not_tabular")
    sep = separator(raw[:200_000], filename)
    try:
        frame = none_to_missing(
            pd.read_csv(io.BytesIO(raw), sep=sep, keep_default_na=False, na_values=list(MISSING))
        )
    except UnicodeDecodeError as exc:
        raise Invalid(
            "The table is not saved as UTF-8. Save it again with this encoding and upload it.",
            code="not_utf8",
        ) from exc
    except (ValueError, pd.errors.ParserError) as exc:
        raise Invalid(f"The table could not be read: {str(exc)[:200]}", code="not_tabular") from exc
    if frame.shape[1] < 2 or frame.shape[0] < 2:
        raise Invalid("The table needs at least two columns and two rows.", code="not_tabular")
    if sep == ";" and any(
        frame[c].dropna().astype(str).head(200).str.fullmatch(r"-?\d+,\d+").mean() > 0.9
        for c in frame.columns if not pd.api.types.is_numeric_dtype(frame[c])
    ):  # fmt: skip
        raise Invalid(
            "The numbers use a decimal comma. Save the table with decimal points and upload it again.",
            code="decimal_comma",
        )
    if frame.shape[1] > MAX_COLUMNS:
        raise Invalid(f"The table has more than {MAX_COLUMNS} columns.", code="too_wide")
    frame.columns = [str(c).strip() for c in frame.columns]
    if frame.columns.duplicated().any():
        raise Invalid("Two columns have the same name.", code="duplicate_columns")
    return frame


def guess_target(frame: pd.DataFrame) -> str:
    lowered = {c.lower(): c for c in frame.columns}
    for name in _TARGET_NAMES:
        if name in lowered:
            return lowered[name]
    return ""


def is_classification(target: pd.Series[Any]) -> bool:
    if not pd.api.types.is_numeric_dtype(target) or pd.api.types.is_bool_dtype(target):
        return True
    values = target.dropna()
    return bool(values.nunique() <= 20 and np.allclose(values, values.round()))


def _is_date(series: pd.Series[Any]) -> bool:
    if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        return False
    sample = series.dropna().astype(str).head(200)
    if sample.empty or not sample.str.contains(r"\d{1,4}[-/:]\d{1,2}").mean() > 0.9:
        return False
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return bool(pd.to_datetime(sample, errors="coerce").notna().mean() > 0.9)


def profile(frame: pd.DataFrame) -> dict[str, Any]:
    columns = []
    for name in frame.columns:
        s = frame[name]
        numeric = pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
        info: dict[str, Any] = {
            "name": name,
            "dtype": str(s.dtype),
            "kind": "numeric" if numeric else "date" if _is_date(s) else "categorical",
            "missing": int(s.isna().sum()),
            "unique": int(s.nunique()),
        }
        if numeric:
            v = s.replace([np.inf, -np.inf], np.nan).dropna().astype(float)
            info["infinite"] = int(np.isinf(s.astype(float)).sum())
            if len(v):
                counts, edges = np.histogram(v, bins=min(20, max(1, info["unique"])))
                info |= {
                    "mean": float(v.mean()),
                    "std": float(v.std(ddof=1)) if len(v) > 1 else None,
                    "min": float(v.min()),
                    "median": float(v.median()),
                    "max": float(v.max()),
                    "histogram": {
                        "counts": counts.tolist(),
                        "edges": [float(e) for e in edges],
                    },
                }
        else:
            top = s.astype("string").value_counts().head(10)
            info["top"] = [{"value": str(k)[:80], "count": int(n)} for k, n in top.items()]
        columns.append(info)
    return {
        "rows": len(frame),
        "columns": columns,
        "missing_cells": int(frame.isna().sum().sum()),
        "duplicate_rows": int(frame.duplicated().sum()),
    }


def _check(key: str, label: str, state: str, explanation: str, **data: Any) -> dict[str, Any]:
    return {"key": key, "label": label, "state": state, "explanation": explanation, "data": data}


def _single_feature_strength(x: pd.Series[Any], y: pd.Series[Any], labels: bool) -> float | None:
    """How well one column alone predicts the target, from 0 (not at all) to 1 (perfectly)."""
    keep = x.notna() & y.notna()
    x, y = x[keep], y[keep]
    if len(x) < 20 or x.nunique() < 2 or y.nunique() < 2:
        return None
    if pd.api.types.is_numeric_dtype(x) and not pd.api.types.is_bool_dtype(x):
        values = x.to_numpy(dtype=float)
        if labels:
            if y.nunique() > 20:
                return None
            strengths = []
            for level in y.unique():
                try:
                    auc = _auc((y == level).to_numpy(), values)
                except MetricUndefined:
                    continue
                strengths.append(abs(2 * auc - 1))
            return min(strengths) if strengths else None
        return abs(float(np.corrcoef(values, y.to_numpy(dtype=float))[0, 1]))
    if not labels or x.nunique() > max(20, len(x) // 10):
        return None
    table = pd.crosstab(x, y)
    base = float(y.value_counts(normalize=True).max())
    purity = float(table.max(axis=1).sum() / len(x))
    return (purity - base) / (1 - base) if base < 1 else None


def analyze(frame: pd.DataFrame, target: str) -> dict[str, Any]:
    """Leakage and quality checks that need only the data itself."""
    if target and target not in frame.columns:
        raise Invalid(f"The table has no column named {target}.", code="unknown_target")
    checks: list[dict[str, Any]] = []
    out: dict[str, Any] = {"analyzer": ANALYZER, "target": target, "checks": checks}
    features = [c for c in frame.columns if c != target]

    exact = int(frame.duplicated().sum())
    checks.append(
        _check(
            "duplicate_rows",
            "Repeated records",
            "WARNING" if exact else "CLEAR",
            f"{exact} rows repeat an earlier row. A random split can put copies on both sides."
            if exact
            else "No row appears twice.",
            count=exact,
        )
    )
    id_like = [
        c for c in features
        if _ID_NAME.search(c) or (frame[c].nunique() == len(frame) and not
                                  pd.api.types.is_float_dtype(frame[c]) and len(frame) > 20)
    ]  # fmt: skip
    repeated = [c for c in id_like if 1 < frame[c].nunique() < len(frame) * 0.98]
    checks.append(
        _check(
            "entity_overlap",
            "Records from the same entity",
            "WARNING" if repeated else "CLEAR",
            f"{', '.join(repeated)} repeats across rows. Split by this column, or the same "
            "entity can appear in both training and test data."
            if repeated
            else "No repeated identifier column was recognised by name.",
            columns=repeated,
        )
    )
    out["identifier_columns"] = id_like

    if target:
        y = frame[target]
        labels = is_classification(y)
        out["task"] = "classification" if labels else "regression"
        out["target_missing"] = int(y.isna().sum())
        if labels:
            counts = y.astype("string").value_counts()
            out["class_distribution"] = [
                {"label": str(k), "count": int(n), "share": float(n / counts.sum())}
                for k, n in counts.head(50).items()
            ]
            out["class_count"] = int(y.nunique())
        conflicts = 0
        if features:
            groups = frame.groupby(features, dropna=False, observed=True)[target].nunique()
            conflicts = int((groups > 1).sum())
        checks.append(
            _check(
                "conflicting_labels",
                "Conflicting labels",
                "WARNING" if conflicts else "CLEAR",
                f"{conflicts} groups of identical inputs have different targets."
                if conflicts
                else "Identical inputs always have the same target.",
                count=conflicts,
            )
        )
        suspects: list[dict[str, Any]] = []
        for c in features:
            if c in id_like:
                continue
            strength = _single_feature_strength(frame[c], y, labels)
            named = len(target) > 2 and target.lower() in c.lower()
            if (strength is not None and strength >= 0.995) or (named and (strength or 0) > 0.9):
                suspects.append({"column": c, "strength": round(strength or 0.0, 4)})
        checks.append(
            _check(
                "target_leakage",
                "Target leakage",
                "DETECTED" if suspects else "CLEAR",
                "These columns alone predict the target almost perfectly: "
                + ", ".join(s["column"] for s in suspects)
                + ". They may be derived from it."
                if suspects
                else "No single column predicts the target almost perfectly. Leakage spread "
                "over several columns cannot be found this way.",
                columns=suspects,
            )
        )
    dates = [c for c in features if _is_date(frame[c])]
    checks.append(
        _check(
            "future_information",
            "Future information",
            "WARNING" if dates else "NOT_DETECTABLE",
            f"{', '.join(dates)} looks like a date. With a random split, the model can learn "
            "from records that come after the ones it is tested on."
            if dates
            else "There is no date column, so time order cannot be checked.",
            columns=dates,
        )
    )
    constant = [c for c in features if frame[c].nunique(dropna=False) <= 1]
    checks.append(
        _check(
            "constant_columns",
            "Constant columns",
            "WARNING" if constant else "CLEAR",
            f"{', '.join(constant)} never changes." if constant else "Every column varies.",
            columns=constant,
        )
    )
    for key, label, why in (
        ("preprocessing_before_split", "Preprocessing before the split",
         "The file does not show how it was prepared. Repository inspection checks the code."),
        ("test_set_tuning", "Test set used for tuning",
         "This depends on the experiment code, not on the data. See repository inspection."),
    ):  # fmt: skip
        checks.append(_check(key, label, "NOT_DETECTABLE", why))
    return out


def split_overlap(frame: pd.DataFrame, target: str, train: list[int], test: list[int]) -> int:
    """Test rows whose inputs also occur in the training rows of an executed split."""
    features = [c for c in frame.columns if c != target]
    hashed = pd.util.hash_pandas_object(frame[features], index=False)
    return int(hashed.iloc[test].isin(set(hashed.iloc[train])).sum())
