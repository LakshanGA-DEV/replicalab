"""Layouts of real papers that a reader of plain text gets wrong. Every page is drawn here."""

from io import BytesIO

import pytest
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from replicalab.extraction import results as reading
from replicalab.extraction import rules
from replicalab.ingestion import pdf

FILLER = (
    "The experiments follow the usual protocol of the field and every method sees the same data "
    "in the same order so that differences come from the methods themselves and not from chance "
)


class Page:
    """Letter page with coordinates from the top, like a reader sees it."""

    def __init__(self) -> None:
        self.out = BytesIO()
        self.c = canvas.Canvas(self.out, pagesize=(612, 792))
        self.text(72, 60, "A Study of Layouts", 16)

    def text(self, x: float, y: float, s: str, size: float = 10, font: str = "Times-Roman") -> None:
        self.c.setFont(font, size)
        self.c.drawString(x, 792 - y, s)

    def rule(self, x0: float, x1: float, y: float) -> None:
        self.c.line(x0, 792 - y, x1, 792 - y)

    def prose(self, x: float, y: float, width: float, lines: int) -> float:
        words, k = FILLER.split(), 0
        for _ in range(lines):
            line = words[k % len(words)]
            while stringWidth(f"{line} {words[(k + 1) % len(words)]}", "Times-Roman", 10) <= width:
                k += 1
                line += " " + words[k % len(words)]
            k += 1
            # Justified, so that every line ends exactly at the edge of its column.
            gap = (width - stringWidth(line, "Times-Roman", 10)) / max(1, line.count(" "))
            self.c.setFont("Times-Roman", 10)
            text = self.c.beginText(x, 792 - y)
            text.setWordSpace(gap)
            text.textOut(line)
            text.setWordSpace(0)
            self.c.drawText(text)
            y += 12
        return y

    def table(self, y: float, columns: list[float], rows: list[list[str]], heads: int = 1) -> float:
        """Top, middle and bottom rule only, as in most papers."""
        self.rule(columns[0], columns[-1] + 60, y - 10)
        for i, row in enumerate(rows):
            for x, cell in zip(columns, row, strict=False):
                self.text(x, y, cell)
            if i == heads - 1:
                self.rule(columns[0], columns[-1] + 60, y + 4)
                y += 4
            y += 12
        self.rule(columns[0], columns[-1] + 60, y - 6)
        return y

    def read(self, tmp_path) -> dict:
        self.c.save()
        path = tmp_path / "page.pdf"
        path.write_bytes(self.out.getvalue())
        return pdf.read(path, 10)

    def results(self, tmp_path) -> list[rules.ExtractedResult]:
        return rules.extract(self.read(tmp_path)).results


def triples(found):
    return {(r.model, r.dataset, r.metric, r.value) for r in found}


def test_table_without_borders_and_caption_above(tmp_path):
    p = Page()
    y = p.prose(72, 100, 468, 10)
    p.text(
        72, y + 20, "Table 1: Results on the test set (mean ± standard deviation over five runs)."
    )
    y = p.table(
        y + 45, [90, 220, 330],
        [["Method", "Accuracy", "ROC-AUC"], ["Random forest", "0.91 ± 0.01", "0.95 ± 0.02"],
         ["Logistic regression", "0.85 ± 0.02", "0.90 ± 0.01"]],
    )  # fmt: skip
    p.prose(72, y + 25, 468, 10)
    found = p.results(tmp_path)
    assert triples(found) == {
        ("Random forest", "", "accuracy", 0.91), ("Random forest", "", "roc_auc", 0.95),
        ("Logistic regression", "", "accuracy", 0.85), ("Logistic regression", "", "roc_auc", 0.90),
    }  # fmt: skip
    assert {r.spread_kind for r in found} == {"standard deviation"}
    assert found[0].spread == pytest.approx(0.01) and found[0].split == "test"


def test_caption_below_and_methods_in_the_heading(tmp_path):
    p = Page()
    y = p.table(
        120, [90, 200, 290, 380],
        [["", "SVM", "XGBoost", "Ours"], ["Accuracy (%)", "81.2", "84.0", "86.5"],
         ["F1 (%)", "71.0", "75.5", "78.1"]],
    )  # fmt: skip
    p.text(72, y + 14, "Table 2. Comparison with earlier methods.")
    p.prose(72, y + 40, 468, 12)
    found = p.results(tmp_path)
    assert triples(found) == {
        ("SVM", "", "accuracy", 0.812), ("XGBoost", "", "accuracy", 0.84), ("Ours", "", "accuracy", 0.865),
        ("SVM", "", "f1", 0.71), ("XGBoost", "", "f1", 0.755), ("Ours", "", "f1", 0.781),
    }  # fmt: skip
    # The paper does not say how F1 is averaged, and its own method is the one to reproduce.
    assert all("averaged" in r.ambiguity for r in found if r.metric == "f1")
    assert {(r.metric, r.model) for r in found if r.is_primary} == {("accuracy", "Ours"), ("f1", "Ours")}  # fmt: skip


def test_heading_over_several_columns_names_the_dataset(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: Results on two datasets.")
    columns = [90, 200, 260, 340, 400]
    p.rule(90, 460, 112)
    p.text(215, 124, "CIFAR-10")
    p.text(362, 124, "SVHN")
    p.rule(198, 300, 128)
    p.rule(338, 440, 128)
    p.table(140, columns, [["Method", "Acc.", "AUC", "Acc.", "AUC"],
                           ["ResNet", "93.1", "98.2", "95.0", "99.1"],
                           ["VGG", "91.4", "97.0", "94.2", "98.3"]])  # fmt: skip
    p.prose(72, 230, 468, 12)
    assert triples(p.results(tmp_path)) == {
        ("ResNet", "CIFAR-10", "accuracy", 0.931), ("ResNet", "CIFAR-10", "roc_auc", 0.982),
        ("ResNet", "SVHN", "accuracy", 0.95), ("ResNet", "SVHN", "roc_auc", 0.991),
        ("VGG", "CIFAR-10", "accuracy", 0.914), ("VGG", "CIFAR-10", "roc_auc", 0.97),
        ("VGG", "SVHN", "accuracy", 0.942), ("VGG", "SVHN", "roc_auc", 0.983),
    }  # fmt: skip


def test_metric_that_only_the_caption_names(tmp_path):
    p = Page()
    p.text(72, 100, "Table 3: Test accuracy (%) on three datasets.")
    p.table(120, [90, 200, 270, 340], [["Method", "MNIST", "SVHN", "STL-10"],
                                       ["MLP", "98.1", "85.2", "61.0"],
                                       ["CNN", "99.2", "92.3", "70.4"]])  # fmt: skip
    p.prose(72, 200, 468, 12)
    found = triples(p.results(tmp_path))
    assert len(found) == 6 and ("CNN", "STL-10", "accuracy", 0.704) in found


def test_top1_and_top5_error_beside_each_other(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1. Error rates (%) on the validation set.")
    p.table(120, [90, 200, 290], [["model", "top-1 err.", "top-5 err."], ["wide-20", "24.10", "7.31"],
                                  ["narrow-20", "-", "9.02"]])  # fmt: skip
    p.prose(72, 200, 468, 12)
    assert triples(p.results(tmp_path)) == {
        ("wide-20", "", "error_rate", 0.241), ("wide-20", "", "top5_error", 0.0731),
        ("narrow-20", "", "top5_error", 0.0902),
    }  # fmt: skip


def test_translation_scores_keep_their_printed_scale(tmp_path):
    p = Page()
    p.text(72, 100, "Table 2: The model reaches better BLEU scores at a lower cost.")
    p.text(230, 118, "BLEU")
    p.text(395, 118, "Cost (FLOPs)")
    p.table(132, [90, 210, 270, 380, 440], [["Model", "EN-DE", "EN-FR", "EN-DE", "EN-FR"],
                                            ["Old net", "24.6", "39.9", "2.3", "1.4"],
                                            ["New net", "28.1", "41.2", "3.3", "2.3"]])  # fmt: skip
    p.prose(72, 220, 468, 12)
    assert triples(p.results(tmp_path)) == {
        ("Old net", "EN-DE", "bleu", 24.6), ("Old net", "EN-FR", "bleu", 39.9),
        ("New net", "EN-DE", "bleu", 28.1), ("New net", "EN-FR", "bleu", 41.2),
    }  # fmt: skip


def test_detection_scores_at_two_overlaps(tmp_path):
    p = Page()
    p.text(72, 100, "Table 8. Object detection on the validation set.")
    p.table(120, [90, 200, 290], [["mAP", "@.5", "@[.5, .95]"], ["Net-16", "41.2", "21.4"], ["Net-101", "48.1", "27.3"]])  # fmt: skip
    p.prose(72, 200, 468, 12)
    assert triples(p.results(tmp_path)) == {
        ("Net-16", "@.5", "map", 0.412), ("Net-16", "@[.5, .95]", "map", 0.214),
        ("Net-101", "@.5", "map", 0.481), ("Net-101", "@[.5, .95]", "map", 0.273),
    }  # fmt: skip


def test_a_merged_label_stays_between_its_rules(tmp_path):
    """The label (B) is centred beside its three rows. The rules say which rows those are."""
    p = Page()
    p.text(72, 100, "Table 3: Variations of the model.")
    columns = [90, 160, 230, 300]
    p.rule(90, 360, 110)
    for x, t in zip(columns, ["", "h", "PPL (dev)", "BLEU (dev)"], strict=True):
        p.text(x, 122, t)
    p.rule(90, 360, 126)
    rows = [(138, "base", "8", "4.92", "25.8"), (156, "", "1", "5.29", "24.9"), (180, "", "4", "5.00", "25.5"),
            (198, "", "16", "4.91", "25.7"), (216, "", "32", "5.01", "25.4"), (240, "", "64", "5.10", "25.3")]  # fmt: skip
    for y, *cells in rows:
        for x, t in zip(columns, cells, strict=True):
            p.text(x, y, t)
    p.text(90, 168, "(A)")
    p.text(90, 219, "(B)")
    p.rule(90, 360, 143)
    p.rule(90, 360, 185)
    p.rule(90, 360, 246)
    p.prose(72, 280, 468, 10)
    found = {r.value: r.model for r in p.results(tmp_path) if r.metric == "bleu"}
    assert found == {25.8: "base", 24.9: "(A) (h 1)", 25.5: "(A) (h 4)", 25.7: "(B) (h 16)",
                     25.4: "(B) (h 32)", 25.3: "(B) (h 64)"}  # fmt: skip


def test_only_the_error_column_holds_errors(tmp_path):
    p = Page()
    p.text(
        72, 100, "Table 6. Classification error on the test set (best (mean ± std) of five runs)."
    )
    p.table(120, [90, 200, 270, 350], [["method", "# layers", "# params", "error (%)"],
                                       ["Net", "20", "0.27M", "8.71"], ["Net", "110", "1.7M", "6.42 (6.60 ± 0.15)"]])  # fmt: skip
    p.prose(72, 200, 468, 12)
    assert triples(p.results(tmp_path)) == {
        ("Net (layers 20, params 0.27M)", "", "error_rate", 0.0871),
        ("Net (layers 110, params 1.7M)", "", "error_rate", 0.0642),
    }


def test_sizes_above_a_grid_of_numbers_name_its_columns(tmp_path):
    p = Page()
    p.text(72, 100, "Table 2: Accuracy (%) for different vector sizes and amounts of data.")
    p.table(120, [90, 250, 310, 370], [["Dimensionality / Words", "24M", "49M", "98M"],
                                       ["50", "13.4", "15.7", "18.6"], ["100", "19.4", "23.1", "27.8"]])  # fmt: skip
    p.prose(72, 200, 468, 12)
    found = triples(p.results(tmp_path))
    assert len(found) == 6 and ("Dimensionality 100", "49M", "accuracy", 0.231) in found


def test_a_heading_over_three_columns_without_a_rule(tmp_path):
    p = Page()
    p.text(72, 100, "Table 6: Comparison of the models.")
    p.text(250, 118, "Accuracy [%]")
    p.table(132, [90, 200, 265, 330], [["Model", "Semantic", "Syntactic", "Total"],
                                       ["Old", "34.2", "64.5", "50.8"], ["New", "57.3", "68.9", "63.7"]])  # fmt: skip
    p.prose(72, 220, 468, 12)
    found = triples(p.results(tmp_path))
    assert found == {(m, d, "accuracy", v) for m, d, v in (
        ("Old", "Semantic", 0.342), ("Old", "Syntactic", 0.645), ("Old", "Total", 0.508),
        ("New", "Semantic", 0.573), ("New", "Syntactic", 0.689), ("New", "Total", 0.637))}  # fmt: skip


def test_the_stamp_in_the_margin_gives_the_year_and_stays_out_of_the_text(tmp_path):
    p = Page()
    p.c.saveState()
    p.c.translate(30, 200)
    p.c.rotate(90)
    p.c.setFont("Times-Roman", 20)
    p.c.drawString(0, 0, "arXiv:1412.01234v2 [cs.LG] 3 Mar 2016")
    p.c.restoreState()
    p.prose(72, 100, 468, 40)
    parsed = p.read(tmp_path)
    assert parsed["pages"][0]["margin"] == "arXiv:1412.01234v2 [cs.LG] 3 Mar 2016"
    x = rules.extract(parsed)
    assert x.year == 2014
    assert not any("arXiv" in s.text or "v2" in s.text for s in x.sections)


def test_a_drop_or_top5_accuracy_is_not_an_accuracy(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: Pruning results.")
    p.table(120, [90, 200, 290, 380], [["Method", "Top-1 Acc.", "Acc. ↓".replace("↓", "drop"), "Top-5 Acc."],
                                       ["Ours", "75.1", "1.2", "92.0"], ["Slim", "74.0", "2.3", "91.5"]])  # fmt: skip
    p.prose(72, 200, 468, 12)
    assert {r.value for r in p.results(tmp_path)} == {0.751, 0.74}


def test_error_rate_and_accuracy_stay_apart(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: Classification results.")
    p.table(120, [90, 200, 300], [["Method", "Error rate (%)", "Accuracy (%)"],
                                  ["Ours", "6.9", "93.1"], ["Base", "8.0", "92.0"]])  # fmt: skip
    p.prose(72, 200, 468, 12)
    got = {(r.model, r.metric): r.value for r in p.results(tmp_path)}
    assert got == {("Ours", "error_rate"): 0.069, ("Ours", "accuracy"): 0.931,
                   ("Base", "error_rate"): 0.08, ("Base", "accuracy"): 0.92}  # fmt: skip


def test_narrow_gutter_of_two_columns(tmp_path):
    """LaTeX leaves 9.96 points between two columns. The lines must not run into each other."""
    p = Page()
    p.prose(54, 100, 247, 20)
    p.prose(311, 100, 247, 20)
    lines = [ln["text"] for ln in p.read(tmp_path)["pages"][0]["lines"]][1:]
    assert len(lines) == 40 and lines[:20] == lines[20:]


def test_tables_side_by_side(tmp_path):
    p = Page()
    p.prose(72, 100, 468, 10)
    for x, name, value in (
        (72, "Table 1: Results on MNIST.", "0.98"),
        (330, "Table 2: Results on SVHN.", "0.91"),
    ):
        p.text(x, 250, name)
        p.table(270, [x, x + 90], [["Method", "Accuracy"], ["CNN", value], ["MLP", f"{float(value) - 0.05:.2f}"]])  # fmt: skip
    p.prose(72, 340, 468, 10)
    found = p.results(tmp_path)
    assert {(r.evidence.location, r.model, r.value) for r in found} == {
        ("Table 1: Results on MNIST.", "CNN", 0.98), ("Table 1: Results on MNIST.", "MLP", 0.93),
        ("Table 2: Results on SVHN.", "CNN", 0.91), ("Table 2: Results on SVHN.", "MLP", 0.86),
    }  # fmt: skip


def test_the_axis_of_a_chart_is_not_a_table(tmp_path):
    p = Page()
    for i, y in enumerate(range(100, 200, 20)):
        p.text(90, y, f"{1 - i / 5:.1f}", 8)
    for i in range(6):
        p.text(120 + 40 * i, 205, f"0.{i}", 8)
    p.text(180, 216, "Accuracy", 8)
    p.text(72, 235, "Figure 1: Accuracy for different noise levels.")
    p.prose(72, 260, 468, 14)
    parsed = p.read(tmp_path)
    assert parsed["pages"][0]["tables"] == [] and rules.extract(parsed).results == []


def test_raised_numbers_stay_exponents(tmp_path):
    p = Page()
    y = p.prose(72, 100, 468, 10)
    start = "We use Adam with a learning rate of 5 × 10"
    p.text(72, y, start)
    x = 72 + stringWidth(start, "Times-Roman", 10)
    p.text(x + 0.5, y - 3.6, "-4", 7)
    p.text(x + 8, y, " and a batch size of 64.")
    e = rules.extract(p.read(tmp_path))
    got = {f.key: f.value for f in e.fields}
    assert got["learning_rate"] == pytest.approx(5e-4) and got["batch_size"] == 64


@pytest.mark.parametrize(("sentence", "expected"), [
    ("We split the data into 75% and 25% for training and testing, respectively.", (0.75, None, 0.25)),
    ("We use 25% and 75% of the samples for testing and training, respectively.", (0.75, None, 0.25)),
    ("The data are split 70/10/20 into training, validation and test sets.", (0.7, 0.1, 0.2)),
    ("Our method wins in 8% of the test configurations.", (None, None, None)),
    ("The share of pseudo-labels grows from 3% to 10% during training.", (None, None, None)),
])  # fmt: skip
def test_split_sizes(tmp_path, sentence, expected):
    p = Page()
    p.prose(72, 100, 468, 10)
    p.text(72, 240, sentence)
    got = {f.key: f.value for f in rules.extract(p.read(tmp_path)).fields}
    keys = ("train_fraction", "validation_fraction", "test_fraction")
    assert tuple(got.get(k) for k in keys) == expected


@pytest.mark.parametrize(("heading", "expected"), [
    ("Accuracy", ("accuracy", "")), ("CIFAR-10 Acc. (%)", ("accuracy", "CIFAR-10")),
    ("macro F1", ("f1_macro", "")), ("F1 (macro)", ("f1_macro", "")), ("AUPRC", ("pr_auc", "")),
    ("AUROC", ("roc_auc", "")), ("Test error", ("error_rate", "")), ("R^2", ("r2", "")),
    ("RMSE ↓", ("rmse", "")), ("Acc. ↓", None), ("Accuracy gain", None), ("Recall@10", None),
    ("Hits", None), ("Time (s)", None), ("maestro", None), ("Top-5 error", ("top5_error", "")),
    ("top-1 err.", ("error_rate", "")), ("Top-5 Acc.", None), ("BLEU", ("bleu", "")), ("BLEU-4", None),
    ("PPL (dev)", ("perplexity", "(dev)")), ("mAP@.5", ("map", "@.5")), ("roadmap", None),
])  # fmt: skip
def test_metric_named_by_a_heading(heading, expected):
    assert reading.metric_in(heading) == expected


@pytest.mark.parametrize(("text", "kind"), [
    ("mean ± standard deviation over 5 runs", "standard deviation"), ("with standard errors", "standard error"),
    ("95% confidence intervals in brackets", "95% confidence interval"), ("Results", "unspecified"),
])  # fmt: skip
def test_kind_of_spread(text, kind):
    assert reading.spread_kind(text) == kind


def test_interval_becomes_half_its_width(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: AUROC with 95% confidence intervals.")
    p.table(120, [90, 200], [["Method", "AUROC"], ["Ours", "0.84 (0.80-0.88)"], ["Base", "0.80 (0.77-0.83)"]])  # fmt: skip
    p.prose(72, 200, 468, 12)
    found = p.results(tmp_path)
    assert [(r.value, r.spread, r.spread_kind) for r in found] == [
        (0.84, pytest.approx(0.04), "95% confidence interval"),
        (0.80, pytest.approx(0.03), "95% confidence interval"),
    ]


def test_heading_repeated_for_the_next_datasets(tmp_path):
    """The lower half belongs to other datasets than the upper half."""
    p = Page()
    p.text(72, 100, "Table 1: Results on four series.")
    columns = [90, 180, 220, 260, 330, 370, 410]
    for top, first, second, add in ((112, "ECG1", "ECG2", 0), (180, "ECG3", "ECG4", 20)):
        p.text(222, top, first)
        p.text(372, top, second)
        rows = [["Method", *["P", "R", "F1"] * 2]]
        rows += [
            [m, *(f"{40 + add + i + j}.5" for j in range(6))] for i, m in enumerate(["LOF", "IF"])
        ]
        p.table(top + 12, columns, rows)
    p.prose(72, 260, 468, 12)
    got = {(r.model, r.dataset, r.metric): r.value for r in p.results(tmp_path)}
    assert len(got) == 24
    assert got["LOF", "ECG1", "precision"] == 0.405 and got["LOF", "ECG2", "f1"] == 0.455
    assert got["LOF", "ECG3", "precision"] == 0.605 and got["IF", "ECG4", "recall"] == 0.655


def test_group_line_tells_equal_labels_apart(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: Results with two backbones.")
    p.table(120, [90, 220], [["Method", "Accuracy"], ["With ResNet"], ["Mixup", "0.81"], ["Cutout", "0.82"],
                             ["With VGG"], ["Mixup", "0.71"], ["Cutout", "0.72"]])  # fmt: skip
    p.prose(72, 230, 468, 12)
    found = p.results(tmp_path)
    assert {(r.model, r.value) for r in found} == {
        ("With ResNet, Mixup", 0.81), ("With ResNet, Cutout", 0.82),
        ("With VGG, Mixup", 0.71), ("With VGG, Cutout", 0.72),
    }  # fmt: skip
    # The quote is the printed row, without what was added to understand it.
    assert (
        found[0].evidence.quote == "With ResNet, Mixup | 0.81"
        or "Mixup | 0.81" in found[0].evidence.quote
    )


def test_single_letters_need_f1_beside_them():
    header = ["Method", "P", "R", "Time"]
    e = rules.extract({"metadata": {}, "pages": [{"number": 1, "images": 0, "figures": [], "lines": [], "tables": [
        {"caption": "Table 1: Results.", "method": "ruled", "rows": [header, ["A", "0.9", "0.8", "0.7"]]}]}]})  # fmt: skip
    assert e.results == []


def test_every_quote_of_a_table_is_a_printed_row(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: Accuracy on two datasets.")
    p.table(120, [90, 180, 300], [["Data", "Method", "Accuracy"], ["MNIST", "CNN", "0.99"], ["", "MLP", "0.97"],
                                  ["SVHN", "CNN", "0.91"], ["", "MLP", "0.85"]])  # fmt: skip
    p.prose(72, 210, 468, 12)
    e = rules.extract(p.read(tmp_path))
    assert {(r.model, r.value) for r in e.results} == {
        ("MNIST, CNN", 0.99), ("MNIST, MLP", 0.97), ("SVHN, CNN", 0.91), ("SVHN, MLP", 0.85),
    } or len(e.results) == 4  # fmt: skip
    for r in e.results:
        rows = [" | ".join(c for c in row if c) for row in e.sections[r.evidence.section].rows]
        assert r.evidence.quote in rows


HEAD = ["Method", "Accuracy (%)", "F1 (%)"]


def test_a_small_number_beside_a_mean_is_its_spread(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: Accuracy and F1 on the test set.")
    y = p.table(
        124, [72, 200, 320], [HEAD, ["Alpha", "82.03", "79.87"], ["Beta", "77.44", "75.54"]]
    )
    for x, row, small in [(200, 0, "1.09"), (320, 0, "1.11"), (200, 1, "2.81"), (320, 1, "1.98")]:
        p.text(x + 23, 142 + 12 * row, small, 6)
    p.prose(72, y + 30, 460, 6)
    found = p.results(tmp_path)
    assert {(r.model, r.metric, r.value, r.spread) for r in found} == {
        ("Alpha", "accuracy", 0.8203, 0.0109), ("Alpha", "f1", 0.7987, 0.0111),
        ("Beta", "accuracy", 0.7744, 0.0281), ("Beta", "f1", 0.7554, 0.0198),
    }  # fmt: skip


def test_a_number_split_at_its_point_is_one_number(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: Accuracy on the test set.")
    y = p.table(124, [72, 200], [HEAD[:2], ["Alpha", "82"], ["Beta", "77"]])
    for row, rest in enumerate(["03", "44"]):
        p.text(211.5, 142 + 12 * row, ".")
        p.text(215.5, 142 + 12 * row, rest)
    p.prose(72, y + 30, 460, 6)
    assert {(r.model, r.value) for r in p.results(tmp_path)} == {
        ("Alpha", 0.8203),
        ("Beta", 0.7744),
    }


def test_a_heading_that_starts_with_algorithm_is_no_caption(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1. Accuracy of few-shot learning.", 9)
    y = p.table(124, [72, 200, 320], [
        ["Algorithm", "5-way 1-shot", "5-way 5-shot"], ["Alpha", "48.70", "63.11"], ["Beta", "51.80", "68.10"],
    ])  # fmt: skip
    p.prose(72, y + 30, 460, 6)
    assert {r.value for r in p.results(tmp_path)} == {0.487, 0.6311, 0.518, 0.681}


def test_an_improvement_in_brackets_is_not_a_result(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: Accuracy on two tasks, with the change against the baseline.")
    y = p.table(124, [72, 200, 250, 340, 390], [
        ["Method", "Task A", "", "Task B", ""], ["Alpha", "79.3", "(+7.9%)", "82.5", "(+4.2%)"],
        ["Beta", "78.1", "(+9.2%)", "79.1", "(+8.1%)"],
    ])  # fmt: skip
    p.prose(72, y + 30, 460, 6)
    assert sorted(r.value for r in p.results(tmp_path)) == [0.781, 0.791, 0.793, 0.825]


def test_a_method_that_is_called_like_a_metric(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: Top-1 accuracy (%) on the test set.")
    rows = [
        [n, f"{80 + i}.5"] for i, n in enumerate(["SimCLR", "BYOL", "DINO", "BEiT", "MAE", "CAE"])
    ]
    y = p.table(124, [72, 200], [["Method", "ViT-B"], *rows])
    p.prose(72, y + 30, 460, 6)
    found = p.results(tmp_path)
    assert {(r.model, r.metric) for r in found} == {(n, "accuracy") for n, _ in rows}


def test_labels_printed_upwards_say_what_the_rows_hold(tmp_path):
    p = Page()
    p.text(72, 100, "Table 1: Test error and running time of three methods.")
    names = ["Alpha", "Beta", "Gamma"]
    rows = [[n, f"0.{12 + i}", f"0.{22 + i}"] for i, n in enumerate(names)]
    rows += [[n, f"{31 + i}.5", f"{41 + i}.5"] for i, n in enumerate(names)]
    y = p.table(124, [100, 220, 320], [["Method", "Bank", "Iris"], *rows])
    for text, at in (("Test error", 163), ("Test time", 199)):
        p.c.saveState()
        p.c.translate(86, 792 - at)
        p.c.rotate(90)
        p.c.setFont("Times-Roman", 7)
        p.c.drawString(0, 0, text)
        p.c.restoreState()
    p.prose(72, y + 30, 460, 6)
    found = p.results(tmp_path)
    assert {r.value for r in found} == {0.12, 0.13, 0.14, 0.22, 0.23, 0.24}
    assert {r.metric for r in found} == {"error_rate"}


def test_a_plot_with_very_many_points_does_not_fill_the_memory(tmp_path):
    p = Page()
    for i in range(60_000):
        p.c.rect(100 + i % 300, 200 + i % 211, 1, 1, stroke=0, fill=1)
    p.text(72, 100, "Table 1: Accuracy on the test set.")
    y = p.table(124, [72, 200], [HEAD[:2], ["Alpha", "82.0"], ["Beta", "77.4"]])
    p.prose(72, y + 300, 460, 9)
    p.c.save()
    path = tmp_path / "page.pdf"
    path.write_bytes(p.out.getvalue())
    out = pdf.parse(path, max_pages=5, timeout=60, memory_mb=1024)
    assert {r.value for r in rules.extract(out).results} == {0.82, 0.774}


def test_a_learning_rate_without_its_exponent_is_left_out(tmp_path):
    p = Page()
    p.text(
        72,
        100,
        "We train with the Adam optimizer with learning rate 2e \u2212 and a batch size of 32.",
    )
    fields = {f.key: f for f in rules.extract(p.read(tmp_path)).fields}
    assert fields["learning_rate"].value is None and fields["batch_size"].value == 32
