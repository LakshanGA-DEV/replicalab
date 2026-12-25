"""Writes a synthetic paper with several results tables. The browser tests use it."""

import sys
from pathlib import Path

from replicalab.demo.pdf_builder import PaperSpec, TableSpec, build

TEXT = (
    "We compare three networks on public image datasets. Every number is the mean over five runs, "
    "and the test set is the same for all methods. "
)
DATA = ("MNIST", "SVHN", "CIFAR-10")


def table(number: int, name: str, start: float) -> TableSpec:
    rows = [["Method", *(f"{d} {name}" for d in DATA)]]
    for i, model in enumerate(("ResNet", "VGG", "MLP")):
        rows.append([model, *(f"{start - 2.1 * i - 6.3 * j:.1f}" for j in range(3))])
    return TableSpec(f"Table {number}: {name} (%) on the test set.", rows)


parts = [TEXT * 3, table(1, "Accuracy", 98.4), TEXT * 3, table(2, "AUROC", 99.2)]
paper = PaperSpec(
    "Three networks on three datasets", ["Test Author"], "", TEXT * 2, [("1 Results", parts)]
)
Path(sys.argv[1]).write_bytes(build(paper))
