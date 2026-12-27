"""Dataset profiling and leakage checks."""

from __future__ import annotations

import gzip
import io
import re
import warnings
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from replicalab.core.errors import Invalid

ANALYZER = "dataset-analyst/3"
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
                finite = lambda n: float(n) if np.isfinite(n) else None  # Squares can overflow.
                info |= {
                    "mean": finite(v.mean()),
                    "std": finite(v.std(ddof=1)) if len(v) > 1 else None,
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


_SAMPLE = 20_000


def _agreement(x: pd.Series[Any], y: pd.Series[Any]) -> float | None:
    """How often the usual class of each value is right, from 0 (guessing) to 1 (always)."""
    (a, values), (b, classes) = pd.factorize(x), pd.factorize(y)
    table = np.bincount(a * len(classes) + b, minlength=len(values) * len(classes))
    grid = table.reshape(len(values), len(classes))
    base, purity = grid.sum(axis=0).max() / len(x), grid.max(axis=1).sum() / len(x)
    return float((purity - base) / (1 - base)) if base < 1 else None


def _single_feature_strength(x: pd.Series[Any], y: pd.Series[Any], labels: bool) -> float | None:
    """How well one column alone predicts the target, from 0 (not at all) to 1 (perfectly)."""
    keep = x.notna() & y.notna()
    x, y = x[keep], y[keep]
    if len(x) > _SAMPLE:
        x = x.sample(_SAMPLE, random_state=0)
        y = y.loc[x.index]
    if len(x) < 20 or x.nunique() < 2 or y.nunique() < 2 or (labels and y.nunique() > 100):
        return None
    few = x.nunique() <= max(20, len(x) // 10)
    if not pd.api.types.is_numeric_dtype(x) or pd.api.types.is_bool_dtype(x):
        return _agreement(x, y) if labels and few else None
    values = x.replace([np.inf, -np.inf], np.nan).astype(float)
    if values.isna().any():
        return None
    if not labels:
        # The rank finds a logarithm or a square of the target as well.
        both = [
            abs(float(values.corr(y.astype(float), method=m)))
            for m in ("pearson", "spearman")
        ]  # fmt: skip
        return max((v for v in both if np.isfinite(v)), default=None)
    if few:
        return _agreement(values, y)
    # A few cuts along the column. More would only learn single rows by heart.
    from sklearn.tree import DecisionTreeClassifier

    cuts = DecisionTreeClassifier(
        max_leaf_nodes=2 * int(y.nunique()), min_samples_leaf=3, random_state=0
    )
    codes = pd.Series(pd.factorize(y)[0], index=y.index)
    grid = values.to_numpy().reshape(-1, 1)
    return _agreement(pd.Series(cuts.fit(grid, codes).apply(grid), index=y.index), codes)


def _gaps_strength(x: pd.Series[Any], y: pd.Series[Any]) -> float:
    """Whether the empty cells of a column mark one class, as "date of death" does."""
    gaps = x.isna()
    if not 0.02 <= gaps.mean() <= 0.98 or y.nunique() > 100:
        return 0.0
    return max(abs(float(np.corrcoef(gaps, y == level)[0, 1])) for level in y.dropna().unique())


def analyze(frame: pd.DataFrame, target: str) -> dict[str, Any]:
    """Leakage and quality checks that need only the data itself."""
    if target and target not in frame.columns:
        raise Invalid(f"The table has no column named {target}.", code="unknown_target")
    checks: list[dict[str, Any]] = []
    out: dict[str, Any] = {"analyzer": ANALYZER, "target": target, "checks": checks}
    features = [c for c in frame.columns if c != target]

    id_like = [
        c for c in features
        if _ID_NAME.search(c) or (frame[c].nunique() == len(frame) and not
                                  pd.api.types.is_float_dtype(frame[c]) and len(frame) > 20)
    ]  # fmt: skip
    exact = int(frame.duplicated().sum())
    rest = [c for c in features if c not in id_like]
    apart = ""
    if not exact and len(rest) > 1 and len(rest) < len(features):
        # A new record number makes a copied row look new.
        exact = int(frame.duplicated(subset=[*rest, *([target] if target else [])]).sum())
        apart = f" apart from {', '.join(c for c in features if c in id_like)}" if exact else ""
    checks.append(
        _check(
            "duplicate_rows",
            "Repeated records",
            "WARNING" if exact else "CLEAR",
            f"{exact} rows repeat an earlier row{apart}. A random split can put copies on both sides."
            if exact
            else "No row appears twice.",
            count=exact,
        )
    )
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
            by = "values"
            if labels and (gaps := _gaps_strength(frame[c], y)) > (strength or 0.0):
                strength, by = gaps, "empty cells"
            if strength is not None and (strength >= 0.98 or (named and strength > 0.9)):
                suspects.append({"column": c, "strength": round(strength, 4), "by": by})
        shown = ", ".join(
            s["column"] + (" (by its empty cells)" if s["by"] == "empty cells" else "")
            for s in suspects
        )
        checks.append(
            _check(
                "target_leakage",
                "Target leakage",
                "CLEAR"
                if not suspects
                else "DETECTED"
                if any(s["strength"] >= 0.995 for s in suspects)
                else "WARNING",
                f"These columns alone predict the target almost perfectly: {shown}. They may be derived "
                "from it."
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


def split_overlap(
    frame: pd.DataFrame, target: str, train: list[int], test: list[int], unused: Sequence[str] = ()
) -> int:
    """Test rows whose inputs also occur in the training rows of an executed split."""
    # Two rows that differ only in a column the model never sees are copies for the model.
    features = [c for c in frame.columns if c != target and c not in unused]
    hashed = pd.util.hash_pandas_object(frame[features], index=False)
    return int(hashed.iloc[test].isin(set(hashed.iloc[train])).sum())
