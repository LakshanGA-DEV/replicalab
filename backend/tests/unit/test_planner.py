"""What the planner makes of a paper that describes a deep network."""

import pytest
from pydantic import ValidationError

from replicalab.planning import planner
from replicalab.planning.config import TRAINING_NAMES, ExperimentConfig, TrainingConfig

ANALYSIS = {"target": "digit", "task": "classification", "class_count": 10}


def stated(**values):
    return {
        k.replace("__", "."): {"value": v, "state": "EXTRACTED", "explanation": "", "label": k}
        for k, v in values.items()
    }


def test_an_attention_paper_becomes_an_attention_network_for_tables():
    fields = stated(
        model="transformer", hp__n_layers=6, hp__n_heads=8, hp__hidden_size=512, hp__feedforward_size=2048,
        hp__dropout=0.1, hp__label_smoothing=0.1, hp__warmup_steps=4000, hp__beta2=0.98, optimizer="Adam",
    )  # fmt: skip
    before = dict(fields)
    config, origins, gaps = planner.draft(fields, ANALYSIS)
    t = config.training
    assert config.framework == "pytorch" and t.architecture == "transformer"
    assert (t.blocks, t.heads, t.width, t.feedforward) == (6, 8, 512, 2048)
    assert (t.dropout, t.label_smoothing, t.beta2, t.warmup_steps, t.schedule) == (
        0.1,
        0.1,
        0.98,
        4000,
        "warmup",
    )
    assert origins["training.blocks"]["origin"] == "PAPER"
    assert origins["training.epochs"]["origin"] == "DEFAULT"
    assert any("not its exact layers" in g for g in gaps)
    assert fields == before  # The specification itself is never changed.
    plan = planner.build_plan(config, origins, gaps)
    assert "Attention network with 6 blocks of width 512 and 8 heads" in plan["steps"][2]["detail"]


def test_a_residual_paper_becomes_a_residual_network_for_tables():
    fields = stated(
        model="resnet", hp__momentum=0.9, hp__weight_decay=1e-4, optimizer="SGD", batch_size=128
    )
    config, _, gaps = planner.draft(fields, ANALYSIS)
    t = config.training
    assert (t.architecture, t.momentum, t.weight_decay, t.optimizer) == ("resnet", 0.9, 1e-4, "sgd")
    assert t.blocks == 3 and any("number of layers" in g for g in gaps)


def test_a_model_without_a_template_is_named_in_the_gaps():
    _, origins, gaps = planner.draft(stated(model="word_embedding"), ANALYSIS)
    assert origins["model.name"]["origin"] == "DEFAULT"
    assert any("word embedding" in g and "authors' code" in g for g in gaps)


@pytest.mark.parametrize("wrong", [
    {"architecture": "transformer", "width": 64, "heads": 5}, {"schedule": "warmup"}, {"momentum": 1.0},
    {"architecture": "lstm"}, {"blocks": 0},
])  # fmt: skip
def test_impossible_networks_are_refused(wrong):
    with pytest.raises(ValidationError):
        TrainingConfig(**wrong)


def test_names_of_the_paper_lead_to_existing_settings():
    assert set(TRAINING_NAMES.values()) <= set(TrainingConfig.model_fields)


def test_an_attention_network_over_many_columns_is_estimated_as_slower():
    config = ExperimentConfig(
        framework="pytorch", target="y", training={"architecture": "transformer"}
    )
    few, many = (planner.estimate(config, 2000, c, 10_000)["cpu_seconds"] for c in (5, 65))
    assert many > few
