"""The benchmarks themselves. Scores of the held-out set are recorded, never asserted upwards."""

from replicalab.demo import fixture
from replicalab.evaluation import benchmark, scenarios


def test_every_controlled_scenario_gets_the_right_decision():
    result = scenarios.run()
    assert result["examples"] == 8 and result["errors"] == []


def test_development_set_does_not_regress():
    r = benchmark.extraction("development")
    assert r["results"]["overall"]["f1"] == 1.0 and r["results"]["quotes_in_document"] == 1.0


def test_sets_are_separate():
    from replicalab.evaluation.corpus import DOCUMENTS

    names = [d.key for d in DOCUMENTS]
    assert len(set(names)) == len(names) and {d.split for d in DOCUMENTS} == {
        "development",
        "held-out",
    }


def test_the_numbers_printed_in_the_demo_paper_were_measured():
    measured = fixture.reference_results()
    for model, row in fixture.PUBLISHED.items():
        for metric, (mean, std) in row.items():
            assert abs(measured[model][metric][0] - mean) < 0.005, (model, metric)
            assert abs(measured[model][metric][1] - std) < 0.005, (model, metric)


def test_saved_results_reach_the_interface(client):
    benchmark.run_all("development")
    shown = client.ok("GET", "/evaluation")["benchmarks"]
    assert {b["benchmark"] for b in shown} == {
        "Methodology extraction", "Reproduction decisions", "Dataset problems"}  # fmt: skip
    assert all(b["limitations"] and b["examples"] for b in shown)
