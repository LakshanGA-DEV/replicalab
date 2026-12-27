"""The benchmark on published papers: how it counts. Its scores are measured, never asserted."""

import pytest

from replicalab.core.errors import Invalid, Unavailable
from replicalab.demo import fixture
from replicalab.evaluation import real_papers
from replicalab.extraction.rules import Candidate, ExtractedField, ExtractedResult

EVIDENCE = Candidate(0, "", 0, 1, "Table 1")


def test_every_paper_has_a_checksum_an_address_and_answers():
    data = real_papers.load()
    assert len({p["id"] for p in data["papers"]}) == len(data["papers"]) == 47
    for p in data["papers"]:
        assert p["split"] in data["first_runs"] and len(p["sha256"]) == 64
        source = (
            "https://arxiv.org/pdf/"
            if p["split"] == "landmark"
            else "https://raw.githubusercontent.com/mlresearch/"
        )
        assert p["url"].startswith(source)
    for split, r in data["first_runs"].items():
        mine = [p for p in data["papers"] if p["split"] == split]
        assert r["papers"] == len(mine)
        tables = [t for p in mine for t in real_papers._tables(p).values()]
        assert r["values"] == sum(len(v) for t in tables for v in t.values())


def test_the_first_run_is_reported_as_it_was():
    assert real_papers.first_run("held-out") == {
        "precision": 0.674, "recall": 0.5885, "f1": 0.6283, "found": 227, "right": 153, "expected": 260}  # fmt: skip
    assert real_papers.first_run("fresh") == {
        "precision": 0.9379, "recall": 0.423, "f1": 0.583, "found": 161, "right": 151, "expected": 357}  # fmt: skip
    assert real_papers.first_run("landmark") == {
        "precision": 0.953, "recall": 0.5126, "f1": 0.6667, "found": 149, "right": 142, "expected": 277}  # fmt: skip


def test_a_set_that_is_out_of_reach_does_not_stop_the_others(monkeypatch, capsys):
    def run(split, folder=None):
        if split == "landmark":
            raise Unavailable("arXiv is not responding.")
        return {"split": split}

    monkeypatch.setattr(real_papers, "run", run)
    assert set(real_papers.run_all(save=False)) == {"held-out", "fresh", "fresh-2", "fresh-3"}
    assert "Skipped the set landmark: arXiv is not responding." in capsys.readouterr().err


def test_each_printed_value_counts_once():
    wanted = {"accuracy": [0.9, 0.9, 0.8], "f1": [0.7]}
    got = [("accuracy", 0.9), ("accuracy", 0.9), ("accuracy", 0.9), ("f1", 0.8)]
    assert real_papers.compare_table(wanted, got) == (2, 4, 4)


def test_a_right_value_with_the_wrong_dataset_is_an_error():
    r = [ExtractedResult("f1", 0.8, "0.8", EVIDENCE, model="MAD-TS", dataset="ECG1")]
    assert real_papers.label_right(["f1", 0.8, "MAD-TS", "ECG1"], r)
    assert not real_papers.label_right(["f1", 0.8, "MAD-TS", "ECG4"], r)


@pytest.mark.parametrize(("wanted", "value", "offered", "verdict"), [
    (["Adam"], "adam", [], "right"), (["Adam"], "SGD", [], "wrong"), (["Adam"], None, ["Adam", "SGD"], "offered"),
    ([], None, [], "right"), (["Adam"], None, [], "missing"), ([], "SGD", [], "wrong"),
])  # fmt: skip
def test_verdict_on_a_setting(wanted, value, offered, verdict):
    state = "EXTRACTED" if value else "CONFLICTING" if offered else "MISSING"
    f = ExtractedField("optimizer", value, state)
    f.alternatives = [Candidate(o, "", 0, 1, "") for o in offered]
    assert real_papers.compare_setting(wanted, f) == verdict


def test_a_changed_file_is_refused(tmp_path):
    paper = real_papers.load()["papers"][0]
    (tmp_path / f"{paper['id']}.pdf").write_bytes(fixture.paper())
    with pytest.raises(Invalid, match="has changed"):
        real_papers.read(paper, tmp_path)


def test_without_a_connection_the_command_ends_with_a_message(monkeypatch, tmp_path):
    from replicalab import cli

    def offline(*a, **k):
        raise Unavailable("PMLR is not responding.")

    monkeypatch.setattr(real_papers.Endpoint, "get", offline)
    with pytest.raises(SystemExit, match="could not be read: PMLR is not responding"):
        cli.main(["evaluate", "--split", "papers", "--dry-run", "--folder", str(tmp_path)])


def test_scoring_reads_a_paper_and_lists_every_error(monkeypatch, tmp_path):
    (tmp_path / "demo.pdf").write_bytes(fixture.paper())
    import hashlib

    published = fixture.PUBLISHED
    paper = {
        "id": "demo", "split": "held-out", "table": "2", "url": "",
        "sha256": hashlib.sha256(fixture.paper()).hexdigest(),
        "results": {"accuracy": [published["Random forest"]["accuracy"][0], 0.123]},
        "labels": [["accuracy", published["Random forest"]["accuracy"][0], "Random forest"],
                   ["accuracy", 0.123, "Nothing"]],
        "settings": {"train_fraction": [0.99]},
    }  # fmt: skip
    r = real_papers.score([paper], tmp_path)
    assert r["examples"] == 1 and r["results"]["labels_right"] == "1 of 2"
    kinds = {(e["field"], e["kind"]) for e in r["errors"]}
    assert ("Table 2", "values") in kinds and ("accuracy 0.123", "label") in kinds
    assert ("train_fraction", "wrong") in kinds or ("train_fraction", "missing") in kinds
