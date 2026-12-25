"""Dataset checks and static repository inspection."""

import io
import stat
import zipfile

import numpy as np
import pandas as pd
import pytest

from replicalab.artifacts import datasets as ds
from replicalab.artifacts import repository as rp
from replicalab.core.errors import Invalid
from replicalab.demo import fixture


def table(n=200, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    return pd.DataFrame(
        {"x1": x, "x2": rng.normal(size=n), "target": (x + rng.normal(size=n) > 0).astype(int)}
    )


def check(frame, key, target="target"):
    return next(c for c in ds.analyze(frame, target)["checks"] if c["key"] == key)


def test_clean_table_raises_no_alarm():
    states = {c["key"]: c["state"] for c in ds.analyze(table(), "target")["checks"]}
    assert (
        states["duplicate_rows"] == states["target_leakage"] == states["entity_overlap"] == "CLEAR"
    )
    assert states["test_set_tuning"] == "NOT_DETECTABLE"


def test_duplicate_rows_and_conflicting_labels():
    f = table()
    assert check(pd.concat([f, f.head(5)]), "duplicate_rows")["data"]["count"] == 5
    clash = f.head(3).assign(target=1 - f.head(3)["target"])
    assert check(pd.concat([f, clash]), "conflicting_labels")["data"]["count"] == 3


@pytest.mark.parametrize(
    "leak", [lambda f: f["target"] * 2.0 + 1, lambda f: f["target"].map({0: "no", 1: "yes"})]
)
def test_target_leakage(leak):
    f = table()
    found = check(f.assign(copy=leak(f)), "target_leakage")
    assert found["state"] == "DETECTED" and [c["column"] for c in found["data"]["columns"]] == [
        "copy"
    ]


def test_regression_leakage():
    f = table().drop(columns="target")
    f["price"] = f["x1"] * 3 + f["x2"] * 7.7
    assert check(f, "target_leakage", "price")["state"] == "CLEAR"
    assert (
        check(f.assign(price_eur=f["price"] * 0.9), "target_leakage", "price")["state"]
        == "DETECTED"
    )


def test_entities_dates_and_constants():
    f = table().assign(
        patient_id=np.repeat(np.arange(50), 4),
        visit=pd.date_range("2024-01-01", periods=200).astype(str),
        unit="mm",
    )
    assert check(f, "entity_overlap")["data"]["columns"] == ["patient_id"]
    assert check(f, "future_information")["data"]["columns"] == ["visit"]
    assert check(f, "constant_columns")["data"]["columns"] == ["unit"]


def test_overlap_of_an_executed_split():
    f = pd.DataFrame({"a": [1, 2, 3, 1, 5], "target": [0, 1, 0, 1, 1]})
    assert ds.split_overlap(f, "target", [0, 1], [3, 4]) == 1
    assert ds.split_overlap(f, "target", [1, 2], [3, 4]) == 0


def test_profile_counts_missing_and_infinite_values():
    f = pd.DataFrame({"a": [1.0, np.nan, np.inf, 4], "b": ["x", None, "x", "y"]})
    p = ds.profile(f)
    a, b = p["columns"]
    assert (a["missing"], a["infinite"], a["max"], b["missing"], p["missing_cells"]) == (
        1,
        1,
        4.0,
        1,
        2,
    )


@pytest.mark.parametrize(
    "raw", [b"", b"only one column\n1\n2\n", b"a,b\n", b"\x00\x01\x02binary", b"a,a\n1,2\n3,4\n5,6"]
)
def test_unusable_tables(tmp_path, raw):
    path = tmp_path / "t.csv"
    path.write_bytes(raw)
    if raw.startswith(b"a,a"):  # pandas renames the second column, which keeps the table usable
        assert ds.load(path, "t.csv").shape == (3, 2)
        return
    with pytest.raises(Invalid):
        ds.load(path, "t.csv")


def archive(files, **attributes):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = attributes.get("mode", 0) << 16
            z.writestr(info, text)
    return out.getvalue()


@pytest.mark.parametrize(
    "name", ["../evil.py", "/etc/passwd", "a/../../b.py", "C:/x.py", "..\\evil.py"]
)
def test_archives_cannot_leave_their_folder(name, tmp_path):
    with pytest.raises(Invalid) as err:
        rp.extract_to(archive({name: "x"}), tmp_path / "out")
    assert err.value.code == "unsafe_archive"
    assert not (tmp_path / "evil.py").exists()


def test_links_bombs_and_garbage_are_refused(tmp_path):
    with pytest.raises(Invalid):
        rp.inspect(archive({"link": "/etc/passwd"}, mode=stat.S_IFLNK | 0o777))
    with pytest.raises(Invalid):
        rp.inspect(archive({"bomb.txt": b"0" * (60 * 1024 * 1024)}))
    with pytest.raises(Invalid):
        rp.inspect(b"not a zip")


def test_inspection_reads_code_without_running_it(tmp_path):
    marker = tmp_path / "ran"
    found = rp.inspect(
        archive({"r/train.py": f"open({str(marker)!r}, 'w')\nimport subprocess\neval('1')\n"})
    )
    assert not marker.exists()
    assert {r["what"].split(":")[0] for r in found["risks"]} == {"subprocess", "calls eval()"}


def test_demo_repository_against_the_paper():
    found = rp.inspect(fixture.repository())
    roles = {f["path"]: f["roles"] for f in found["files"]}
    assert (
        "training" in roles["train.py"]
        and found["entrypoints"] == ["train.py"]
        and found["license"] == "MIT"
    )
    fields = {k: {"value": v, "label": k} for k, v in fixture.as_facts().items()}
    c = rp.compare(found, fields)
    rows = {r["key"]: r for r in c["rows"]}
    assert (
        rows["model"]["state"]
        == rows["hp.n_estimators"]["state"]
        == rows["hp.max_depth"]["state"]
        == "MATCH"
    )
    assert (
        rows["test_fraction"]["state"] == "MISMATCH"
        and rows["test_fraction"]["evidence"][0]["file"] == "train.py"
    )
    assert c["mismatches"] == 1 and "pandas" in c["unpinned_dependencies"]


LEAKY = """
from sklearn.preprocessing import StandardScaler
from sklearn.feature_selection import SelectKBest
from sklearn.model_selection import train_test_split
from xgboost import XGBClassifier
scaler = StandardScaler()
X = scaler.fit_transform(X)
X = SelectKBest(k=5).fit_transform(X, y)
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=7)
model = XGBClassifier(n_estimators=300, max_depth=4)
model.fit(X_train, y_train, eval_set=[(X_test, y_test)])
"""


def test_leaks_in_code():
    found = rp.inspect(archive({"train.py": LEAKY, "broken.py": "def ("}))
    assert {x["key"] for x in found["leaks"]} == {
        "preprocessing_before_split",
        "feature_selection_before_split",
        "test_set_tuning",
    }
    assert found["unparsed"] == ["broken.py"]
    assert {m["model"] for m in found["models"]} == {"gradient_boosting"}
    clean = LEAKY.replace("fit_transform(X)", "fit(X_train)").replace(
        "SelectKBest(k=5).fit_transform(X, y)", "X"
    )
    keys = {
        x["key"]
        for x in rp.inspect(archive({"t.py": clean.replace(", eval_set=[(X_test, y_test)]", "")}))[
            "leaks"
        ]
    }
    assert not keys


def test_settings_from_config_files_arguments_and_notebooks():
    import json

    note = json.dumps(
        {"cells": [{"cell_type": "code", "source": ["%matplotlib inline\n", "BATCH_SIZE = 64\n"]}]}
    )
    cli = "import argparse\np = argparse.ArgumentParser()\np.add_argument('--lr', default=0.01)\n"
    found = rp.inspect(
        archive(
            {
                "c.yaml": "train:\n  epochs: 12\n",
                "n.ipynb": note,
                "cli.py": cli,
                "requirements.txt": "numpy==1.26\nscipy>=1\n",
            }
        )
    )
    values = {v["key"]: v["value"] for v in found["values"]}
    assert values == {"epochs": 12, "batch_size": 64, "learning_rate": 0.01}
    assert [(d["name"], d["constraint"]) for d in found["dependencies"]] == [
        ("numpy", "==1.26"),
        ("scipy", ">=1"),
    ]


def test_none_can_be_a_class_and_stays_one(tmp_path):
    """pandas reads "None" as missing. In a column of labels that would drop a whole class."""
    f = tmp_path / "sleep.csv"
    labels = ["None", "Insomnia", "None", "Apnea"] * 10
    f.write_text(
        "age,weight,disorder\n"
        + "".join(f"{i},{'None' if i == 3 else 60 + i},{x}\n" for i, x in enumerate(labels))
    )
    frame = ds.load(f, "sleep.csv")
    assert frame["disorder"].value_counts().to_dict() == {"None": 20, "Insomnia": 10, "Apnea": 10}
    # Between numbers it can only mean that the value is missing.
    assert frame["weight"].isna().sum() == 1 and frame["weight"].dtype == float
    a = ds.analyze(frame, "disorder")
    assert a["class_count"] == 3


def test_platform_and_runner_read_files_alike(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("runner", Path("runner/replicalab_runner.py"))
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    assert runner.MISSING == ds.MISSING
    monkeypatch.setattr(runner, "INPUT", tmp_path)
    (tmp_path / "data.csv").write_text("a;b;y\n1;None;None\n2;3.5;x\nNA;4;None\n;5;NA\n")
    config = {"target": "y", "separator": ";", "task": "classification", "drop_columns": [],
              "preprocessing": {"missing": "none"},
              "split": {"split_column": "", "group_column": "", "time_column": ""}}  # fmt: skip
    frame, x, y, dropped = runner.load(config)
    mine = ds.load(tmp_path / "data.csv", "data.csv")
    pd.testing.assert_frame_equal(
        frame.reset_index(drop=True), mine[mine["y"].notna()].reset_index(drop=True)
    )
    assert y.tolist() == ["None", "x", "None"] and dropped == 1 and list(x.columns) == ["a", "b"]


@pytest.mark.parametrize(("head", "name", "expected"), [
    (b"a,b\n1,2", "x.csv", ","), (b"a;b\n1;2", "x.csv", ";"), (b"a\tb\n", "x.csv", "\t"), (b"a,b\n", "x.tsv", "\t"),
    (b'\xef\xbb\xbf"fixed; acidity",b\n', "x.csv", ","), (b"", "x.csv", ","),
])  # fmt: skip
def test_separator(head, name, expected):
    assert ds.separator(head, name) == expected


def test_unreadable_tables_say_what_to_do(tmp_path):
    f = tmp_path / "t.csv"
    f.write_bytes("name;y\nJosé;1\nAna;0\n".encode("latin-1"))
    with pytest.raises(Invalid, match="UTF-8"):
        ds.load(f, "t.csv")
    f.write_text("x;y\n1,5;a\n2,5;b\n")
    with pytest.raises(Invalid, match="decimal comma"):
        ds.load(f, "t.csv")
