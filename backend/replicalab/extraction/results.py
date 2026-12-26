"""Published results: which numbers in a paper are metrics, and what they belong to.

A number becomes a result only when the paper names its metric: in the heading of the column, in
the label of the row, or as the only metric of the caption. Everything else stays out, because a
wrong published value would make every later comparison wrong.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from replicalab.verification.metrics import describe

if TYPE_CHECKING:
    from replicalab.extraction.rules import ExtractedResult, Rules, Section

MAX_RESULTS = 400

_F1 = r"F-?_?1(?:[- ]?(?:scores?|measure))?"
_CURVE = r"(?:the )?(?:curve|AUC)?"
METRIC_NAMES: list[tuple[str, str]] = [
    ("balanced_accuracy", r"balanced[- ]acc(?:uracy)?\.?|bAcc|BACC"),
    ("top5_error", r"top-?\s?5[- ](?:(?:classification|test|val(?:idation)?) )?err(?:or)?s?(?:[- ]rates?)?\.?"),
    ("map", r"mAP(?:\s?@\s?(?:\[[^\]]*\]|[\d.:]+))?|mean average precision"),
    ("bleu", r"BLEU(?![-\s]?\d)(?:[- ]scores?)?"),
    ("perplexity", r"PPL|perplexit(?:y|ies)"),
    ("error_rate", r"(?:test|classification|misclassification|top-1|top1)[- ]err(?:or)?s?(?:[- ]rates?)?\.?|error[- ]rates?|misclassification rate"),
    ("accuracy", r"(?:(?:test|classification|top-1|top1|overall|average|mean|avg\.?) )*acc(?:uracy|uracies|s)?\.?(?![a-z])"),
    *[
        (f"{base}_{avg}", rf"(?:{avg}[- ](?:averaged? )?(?:{names})|(?:{names})[- _]?\(?{avg}\)?)")
        for base, names in (("f1", _F1), ("precision", "precision"), ("recall", "recall"))
        for avg in ("macro", "micro", "weighted")
    ],
    ("pr_auc", r"PR[- ]?AUC|AU[- ]?C?[- ]?PRC?|AUC[- ]?PR|average precision|area under (?:the )?precision[- ]?[–/-]?\s?recall ?(?:curve)?s?"),
    ("roc_auc", r"ROC[- ]?AUC|AUC[- ]?ROC|AU[- ]?ROC|area under (?:the )?(?:ROC|receiver[- ]operating[- ]characteristics?) ?(?:curve)?|AUC(?![- ]?PR)"),
    ("f1", _F1 + r"|F[- ]measure|F-?scores?"),
    ("precision", r"prec(?:ision)?\.?(?![a-z])"),
    ("recall", r"rec(?:all)?\.?(?![a-z])|sensitivity"),
    ("log_loss", r"log[- ]?loss|NLL|negative log[- ]likelihood"),
    ("mcc", r"MCC|Matthews correlation(?: coefficient)?"),
    ("rmse", r"RMSE|root[- ]mean[- ]squared?[- ]errors?"),
    ("mse", r"MSE|mean[- ]squared?[- ]errors?"),
    ("mae", r"MAE|mean[- ]absolute[- ]errors?"),
    ("r2", r"R\s?\^?\s?2(?!\d)|R²|R-squared"),
]  # fmt: skip
_RX = [(k, re.compile(rf"(?<![\w@]){rx if rx.startswith('(?') else f'(?:{rx})'}(?![\w@])", re.I))
       for k, rx in METRIC_NAMES]  # fmt: skip
# Case matters for these: "acc" is a metric, but "mae" inside a name or "auc" in a word is not.
_NOT_THE_LEVEL = re.compile(
    r"\b(?:drop|reduc\w+|gains?|improv\w+|diff\w*|chang\w+|delta|decreas\w+|increas\w+|gaps?|degrad\w+|std|variance|rank)\b|Δ|∆",
    re.I,
)
_OTHER_QUANTITY = re.compile(
    r"top-?\s?5|@|\b(?:times?|sec(?:onds)?|hours?|ms|minutes?|params?|parameters|flops?|macs?|memory|size|epochs?|iterations?|steps?|"
    r"speed|speed-?up|cost|rank|hits|mrr|bleu-?\d|rouge\S*|rg-\w+|m?iou|dice|ndcg|psnr|ssim|fid|perc(?:entile)?|"
    r"p-?values?|views?|layers?|depth|dim(?:ensions?)?|prevalence|(?:test|testing|train|training|val|validation) loss|loss$|ratio|#\w*|num(?:ber)?|count|samples|year|specificity|ece|brier|kappa|"
    r"rounds?|bits?|sparsity|budget|coverage|fairness|parity|regret|reward)\b|^#|\(s\)|\(ms\)|\(h\)|^[^\W\d_]$|^[α-ωΑ-Ω]\b",
    re.I,
)
_RESULT_HEADING = (
    r"(?:(?:test|classification)\s+)?(?:err(?:or)?s?\.?|scores?|results?)\s*(?:[(\[]\s*%\s*[)\]])?"
)
_TEST_SET = re.compile(r"\btest set\b|\bbenchmark\b|\bdata ?set\b", re.I)
_N = r"[-+−–]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d*\.?\d+)"
_CELL = re.compile(
    rf"^[*†‡∗•\s]*(?P<v>{_N})\s*(?P<p>%)?\s*(?:(?:±|\+/-|\\pm)\s*(?P<s>{_N})\s*%?)?"
    # "6.43 (6.61 ± 0.16)" is the best run with the mean of all runs. The best run is the value.
    rf"\s*(?:\(\s*{_N}\s*%?\s*±\s*{_N}\s*%?\s*\))?"
    rf"\s*(?:[(\[]\s*(?:±\s*)?(?P<a>{_N})\s*%?(?:\s*(?:[-–−,;]|to)\s*(?P<b>{_N})\s*%?)?\s*[)\]])?\s*(?P<q>%)?[*†‡∗•\s]*$"
)  # fmt: skip

# "100K", "2.3M" and "3.3 · 10^18" are sizes. They describe a row but are not its name.
_SIZE = re.compile(
    r"[~≈]?\s*[\d.,]+\s*(?:[kKMBG]|(?:[·×x*]\s*[\d.,]+\s*(?:\^\s*[-−]?\d+)?))(?:\s+[\d.,]+\s*[·×x*]\s*[\d.,^ ]+)?"
)


@dataclass
class _Cell:
    """One number of a table with everything that says what it is."""

    metric: str
    value: float
    percent: bool
    text: str
    spread: float | None
    kind: str
    row: list[str]
    column: str
    label: str
    section: int
    extra: str = field(default="")


def _to_float(text: str) -> float:
    return float(text.replace(",", "").replace("−", "-").replace("–", "-"))


def metric_in(text: str) -> tuple[str, str] | None:
    """The metric that a heading or label names, and the text without that name."""
    text = " ".join(text.split())
    hits = [(m.start(), -(m.end() - m.start()), k, m) for k, rx in _RX for m in rx.finditer(text)]
    if not hits:
        return None
    # Later parts of a heading are closer to the numbers. Longer names win over their parts.
    last = max(hits, key=lambda h: (h[3].end(), -h[1]))
    key, m = last[2], last[3]
    rest = text[: m.start()] + " " + text[m.end() :]
    if _NOT_THE_LEVEL.search(rest) or re.search(r"top-?\s?5|@\s?\d", rest, re.I):
        return None
    if key == "map" and "@" in m.group(0):
        rest += " " + m.group(0)[m.group(0).index("@") :]  # The overlap is part of the definition.
    spec = describe(key)
    better = spec.direction if spec else "higher"
    if ("↓" in rest and better == "higher") or ("↑" in rest and better == "lower"):
        return None  # "Acc. ↓" is a drop in accuracy, not an accuracy.
    rest = re.sub(r"[↑↓]|\(\s*(?:%|in %)?\s*\)|(?<!\d)%|\[\s*%?\s*\]", " ", rest)
    rest = " ".join(rest.split()).strip(" -–—:,;/")
    return key, rest.rstrip("( ") if rest.count("(") > rest.count(")") else rest


def _caption_metrics(title: str) -> tuple[str | None, str | None]:
    """The metric of the whole table and the one in brackets, where the caption is clear."""
    text = re.sub(r"^(?:Table|Tab\.)\s*\S+", "", title, flags=re.I)
    spans: list[tuple[int, int, str]] = []
    for k, rx in _RX:
        for m in rx.finditer(text):
            if any(a <= m.start() and m.end() <= b for a, b, _ in spans):
                continue
            spans = [s for s in spans if not (m.start() <= s[0] and s[1] <= m.end())]
            after = text[m.end() : m.end() + 14]
            if re.match(r"\s*(?:drop|reduction|gain|improvement|loss|difference|gap)", after, re.I):
                return None, None
            spans.append((m.start(), m.end(), k))
    bracket = None
    for a, b, k in spans:
        inside = re.search(r"\((?:and|with)\s+$", text[:a], re.I)
        if inside or re.match(
            r"\s*\(?(?:in |shown in )?(?:brackets?|parenthes[ei]s)\b", text[b:], re.I
        ):
            bracket = k
    kinds = {k for _, _, k in spans} - {bracket}
    # With "ROUGE-L F1" or "Hits@10 and MRR" in the caption the columns have different metrics.
    unclear = re.search(r"\b(?:rouge|hits|mrr|iou|top-?1/5|loss and|loss \()\b", text, re.I)
    if len(kinds) != 1 or unclear:
        return None, bracket
    return kinds.pop(), bracket


def to_scale(
    metric: str, value: float, percent: bool, siblings: Iterable[float] = ()
) -> tuple[float, bool]:
    """Bring a bounded metric to 0..1. Returns the value and whether it was a percentage."""
    spec = describe(metric) or describe(f"{metric}_binary")
    if spec is None or not spec.is_fraction:
        return value, False
    if percent or abs(value) > 1 or any(abs(v) > 1 for v in siblings):
        return round(value / 100, 10), True
    return value, False


def _possible(metric: str, value: float) -> bool:
    spec = describe(metric) or describe(f"{metric}_binary")
    if spec is None:
        return False
    return (spec.lower is None or value >= spec.lower) and (
        spec.upper is None or value <= spec.upper
    )


def spread_kind(text: str) -> str:
    if re.search(r"standard deviations?|\bstd\.?\b|± ?s\.?d|\(sd\)", text, re.I):
        return "standard deviation"
    if re.search(r"standard errors?|\bs\.?e\.?m?\b(?=\W)|std\. err", text, re.I):
        return "standard error"
    if re.search(r"confidence intervals?|\b95 ?% ?CI", text, re.I):
        return "95% confidence interval"
    return "unspecified"


def _short(heading: str, first: str) -> str:
    """The name of a setting. A heading that was only spread from the first column says nothing."""
    if heading == first:
        return ""
    return heading if len(heading) <= 8 else heading.rsplit(maxsplit=1)[-1]


def _clean(text: str) -> str:
    text = " ".join(re.sub(r"\(cid:\d+\)|[∗†‡]", " ", text).split())
    return re.sub(r"^\(\s*([^()]*?)\s*\)$", r"\1", text)[:200]


def _whole(s: Section) -> tuple[list[str], list[list[str]]]:
    """Heading and rows, with merged cells written out."""
    width = max(len(r) for r in s.rows)
    grid = [r + [""] * (width - len(r)) for r in s.rows]
    heads = [grid.pop(0)]
    # A second row of plain numbers without a label still belongs to the heading: "λ | 0 | 0.1".
    while len(grid) > 1 and any(grid[0]):
        words = [c for c in grid[0] if c and not _CELL.match(c)]
        later = any(c and not _CELL.match(c) for r in grid[1:] for c in r)
        numbers = [c for c in grid[0] if _CELL.match(c)]
        if words and any(metric_in(c) for c in words) and not numbers and len(words) > 1:
            heads.append(grid.pop(0))  # "| Accuracy | F1" under a merged heading
        elif numbers and not words and later and re.fullmatch(r"[\d., ]+", "".join(numbers)):
            heads.append(grid.pop(0))
        else:
            break
    if len(heads) > 1:
        for j in range(1, width):
            if not heads[0][j] and heads[1][j] and heads[0][j - 1]:
                heads[0][j] = heads[0][j - 1]
    header = [" ".join(dict.fromkeys(h[j] for h in heads if h[j])) for j in range(width)]
    for j in range(width):
        filled = [r[j] for r in grid if r[j]]
        if (
            grid[0][j]
            and filled
            and len(filled) < 0.8 * len(grid)
            and not any(_CELL.match(c) or _SIZE.fullmatch(c) for c in filled)
        ):
            for above, row in zip(grid, grid[1:], strict=False):
                row[j] = row[j] or above[j]
    return header, grid


def _read_table(rules: Rules, index: int, s: Section) -> list[_Cell]:
    header, rows = _whole(s)
    if not rows:
        return []
    width = len(header)
    kind = spread_kind(f"{s.title} {_near(rules, s.title)}")
    percent = bool(re.search(r"\(%\)|\[%\]|in percent|percentages?", s.title, re.I))
    numeric = [
        j for j in range(width)
        if sum(bool(_CELL.match(r[j])) for r in rows) >= 0.5 * max(1, sum(bool(r[j]) for r in rows))
        and any(_CELL.match(r[j]) for r in rows)
    ]  # fmt: skip
    # Without any label the first column of numbers says what varies: "K | 1 | 3 | 5".
    if len(numeric) > 1 and not any(r[j] for r in rows for j in range(width) if j not in numeric):
        index_column = numeric.pop(0)
    else:
        index_column = -1
    columns = {j: found for j in numeric if (found := metric_in(header[j]))}
    # "P | R | F1" are precision and recall only because F1 stands next to them.
    beside_f1 = {rest for key, rest in columns.values() if key.startswith("f1")}
    for j in numeric:
        short = re.fullmatch(r"(?:(.*)\s)?([PR])", header[j].strip())
        if j not in columns and short and (short[1] or "") in beside_f1:
            columns[j] = ({"P": "precision", "R": "recall"}[short[2]], short[1] or "")
    by_caption, in_brackets = _caption_metrics(s.title)
    # "mAP | @.5 | @[.5, .95]": the corner names the metric of all columns.
    corner = next(
        (f for j in range(width) if j not in numeric and header[j] and (f := metric_in(header[j]))), None
    )  # fmt: skip
    if corner and not columns and not by_caption:
        by_caption = corner[0]
    if by_caption and not columns:
        # "method | # layers | error (%)": only the column that says so holds the results.
        named = [j for j in numeric if re.fullmatch(_RESULT_HEADING, header[j].strip(), re.I)]
        columns = dict.fromkeys(named, (by_caption, ""))
    elif by_caption and {key for key, _ in columns.values()} == {by_caption}:
        # A further test set whose heading does not repeat the metric of the caption.
        for j in numeric:
            if (
                j not in columns
                and _TEST_SET.search(header[j])
                and not _OTHER_QUANTITY.search(header[j])
            ):
                columns[j] = (by_caption, header[j])
    first = min(columns, default=numeric[0] if numeric else 0)
    out: list[_Cell] = []
    printed = s.rows[-len(rows) :]
    for row, original in zip(rows, printed, strict=True):
        labels = [(j, row[j]) for j in range(width) if row[j] and not _CELL.match(row[j])]
        in_row = next(
            ((j, f) for j, t in labels if len(t) < 60 and (f := metric_in(t))
             and not re.search(r"\w{3,} \w{3,} \w{3,}", f[1])),
            None,
        )  # fmt: skip
        parts = [
            t if re.search(r"\w", t) else f"{header[j]} {t}".strip()  # "With recovery ✓"
            for j, t in labels
            if not (in_row and j == in_row[0])
            and not (_SIZE.fullmatch(t) and len(labels) > 1)
            and (re.search(r"\w", t) or (header[j] and t in {"✓", "✗", "✔", "✘", "√", "×"}))
        ]
        if in_row and in_row[1][1]:
            parts.append(in_row[1][1])
        if index_column >= 0 and row[index_column]:
            parts.append(
                f"{(header[index_column].split(' / ')[0].split() or [''])[-1]} {row[index_column]}".strip()
            )
        settings = ", ".join(
            f"{_short(header[j], header[labels[0][0]] if labels else '')} {row[j]}".strip(" #")
            for j in range(first)
            if j != index_column and (_CELL.match(row[j]) or _SIZE.fullmatch(row[j]))
        )  # fmt: skip
        leading = re.sub(r"\([^)]*\)", "", labels[0][1]) if labels else ""
        if re.match(r"\d+[- ]", leading):
            leading = ""  # "34 layers" is the name of a model, "layers" would be a quantity.
        for j in numeric:
            m = _CELL.match(row[j])
            if not m:
                continue
            other = bool(_OTHER_QUANTITY.search(re.sub(r"\([^)]*\d[^)]*\)", "", header[j])))
            if by_caption == "map" and re.match(r"\S.*@\s?[\[.\d]|^@", header[j]):
                other = False
            bracket = None
            if j in columns:
                metric, column = columns[j]
                if in_row and not in_row[1][1] and in_row[1][0] != metric:
                    metric, column = in_row[1][0], header[j]
            elif in_row and (not other or re.search(r"\s\d*\.?\d+$", header[j])):
                metric, column = in_row[1][0], header[j]
            elif by_caption and not (other or in_row or columns or _OTHER_QUANTITY.search(leading)):
                metric, column, bracket = by_caption, header[j], in_brackets
            else:
                continue
            spread, low, high = m["s"], m["a"], m["b"]
            how, half = kind, None
            if spread:
                half = abs(_to_float(spread))
            elif low and high:
                half = abs(_to_float(high) - _to_float(low)) / 2
                how = kind if kind == "95% confidence interval" else "interval"
            elif low and not bracket and kind != "unspecified":
                half = abs(_to_float(low))
            shared = bool(m["p"] or m["q"]) or percent or bool(re.search(r"(?<!\d)%", header[j]))
            out.append(
                _Cell(metric, _to_float(m["v"]), shared, row[j].strip(), half,
                      how if half is not None else "", original, column, " ".join(parts), index, settings)
            )  # fmt: skip
            if bracket and low and not high:
                out.append(
                    _Cell(bracket, _to_float(low), False, row[j].strip(), None, "", original, column,
                          " ".join(parts), index, settings)
                )  # fmt: skip
    return out


def published(rules: Rules, model: str | None) -> list[ExtractedResult]:
    from replicalab.extraction.rules import Candidate, ExtractedResult

    results: list[ExtractedResult] = []
    for i, s in enumerate(rules.sections):
        if s.kind != "table" or len(s.rows) < 2:
            continue
        cells = _read_table(rules, i, s)
        scale: dict[str, list[float]] = {}
        for c in cells:
            scale.setdefault(c.metric, []).append(c.value)
        names = Counter((c.metric, c.label, c.column) for c in cells)
        flip = _methods_are_columns(cells)
        for c in cells:
            value, scaled = to_scale(c.metric, c.value, c.percent, scale[c.metric])
            if not _possible(c.metric, value):
                continue
            label = c.label
            if names[(c.metric, c.label, c.column)] > 1 and c.extra:
                label = f"{label} ({c.extra})"
            who, where = (c.column, label) if flip else (label, c.column)
            quote = " | ".join(x for x in c.row if x)[:600]
            results.append(
                ExtractedResult(
                    c.metric, value, c.text[:80],
                    Candidate(value, quote, i, s.page_start, s.title[:120]),
                    spread=round(c.spread / (100 if scaled else 1), 10)
                    if c.spread is not None else None,
                    spread_kind=c.kind, model=_clean(who), dataset=_clean(where),
                    split="test" if re.search(r"\btest\b", s.title, re.I) else "",
                )
            )  # fmt: skip
    if not results:
        results = _from_prose(rules)
    results = results[:MAX_RESULTS]
    _qualify(rules, results)
    _choose_primary(results, model)
    return results


def _methods_are_columns(cells: list[_Cell]) -> bool:
    from replicalab.extraction.rules import MODELS

    rx = re.compile(r"\b(?:ours?|proposed|" + "|".join(p for _, p in MODELS) + r")\b", re.I)
    rows = {c.label for c in cells if rx.search(c.label)}
    columns = {c.column for c in cells if rx.search(c.column)}
    return len(columns) > len(rows) and len({c.column for c in cells}) > 1


def _near(rules: Rules, title: str) -> str:
    label = re.match(r"(?:Table|Tab\.)\s*([\w.]+?)[.:]?(?:\s|$)", title, re.I)
    if not label:
        return ""
    rx = re.compile(rf"\b(?:Tables?|Tab\.)\s*{re.escape(label.group(1))}\b", re.I)
    return " ".join(s.text for s in rules.sentences if rx.search(s.text))


def _from_prose(rules: Rules) -> list[ExtractedResult]:
    from replicalab.extraction.rules import Candidate, ExtractedResult

    out: list[ExtractedResult] = []
    seen: set[tuple[str, float]] = set()
    verb = (
        r"\b(?:achiev|obtain|reach|report|attain|yield|result|perform|score|accuracy (?:is|was|of))"
    )
    for s in rules.sentences:
        if not re.search(verb, s.text, re.I) or re.search(
            r"\bprior work|previous(?:ly)?\b|\bet al\b|\bimprov\w+ (?:by|of)\b|\bincreas|\bdrop", s.text, re.I
        ):  # fmt: skip
            continue
        for key, name in METRIC_NAMES:
            for m in re.finditer(
                rf"(?<![\w@])(?:{name})(?![\w@])\s*(?:scores?\s*)?(?:of|is|was|=|:|reached|reaches)\s*(?P<v>\d*\.?\d+)\s*(?P<p>%)?(?![\d.]*\s*[×x]\s*10)"
                rf"(?:\s*±\s*(?P<s>\d*\.?\d+))?", s.text, re.I
            ):  # fmt: skip
                before = s.text[max(0, m.start() - 12) : m.start()].lower()
                if key in {"f1", "precision", "recall"} and re.search(
                    r"(macro|micro|weighted)[- ]$", before
                ):
                    continue
                if re.search(r"top-?5\s*$|balanced\s*$", before) and key == "accuracy":
                    continue
                value, scaled = to_scale(key, float(m["v"]), bool(m["p"]))
                if (key, value) in seen or not _possible(key, value):
                    continue
                seen.add((key, value))
                c = Candidate(value, s.text[:600], s.section, s.page, rules.where(s.section))
                spread = float(m["s"]) / (100 if scaled else 1) if m["s"] else None
                out.append(
                    ExtractedResult(
                        key, value, m["v"] + (m["p"] or ""), c, spread=spread,
                        spread_kind=spread_kind(s.text) if spread is not None else "",
                    )
                )  # fmt: skip
    return out


def _qualify(rules: Rules, results: list[ExtractedResult]) -> None:
    """Attach the averaging the paper states elsewhere, or say that it is not stated."""
    for base, name in (("f1", _F1), ("precision", "precision"), ("recall", "recall")):
        mine = [r for r in results if r.metric == base]
        if not mine:
            continue
        stated = {
            a.lower()
            for s in rules.sentences
            for a in re.findall(rf"\b(macro|micro|weighted)\b[^.]{{0,40}}\b{name}", s.text, re.I)
            + re.findall(rf"\b{name}[^.]{{0,60}}\b(macro|micro|weighted)\b", s.text, re.I)
        }
        for r in mine:
            if len(stated) == 1:
                r.metric = f"{base}_{next(iter(stated))}"
            else:
                r.ambiguity = (
                    "The paper does not say how this metric is averaged (positive class, macro, "
                    "micro or weighted)."
                )


def _choose_primary(results: list[ExtractedResult], model: str | None) -> None:
    """Mark the results of the paper's own model, but only when there is no choice to make."""
    from replicalab.extraction.rules import MODELS

    pattern = dict(MODELS).get(model or "")
    ours = [r for r in results if re.search(r"\b(?:ours|proposed)\b", r.model, re.I)]
    mine = [r for r in results if pattern and re.search(rf"\b(?:{pattern})", r.model, re.I)]
    chosen = ours or mine or (results if len({r.model for r in results}) == 1 else [])
    if not chosen:
        return
    first = chosen[0]
    group = [
        r for r in chosen
        if r.model == first.model and r.dataset == first.dataset
        and r.evidence.section == first.evidence.section
    ]  # fmt: skip
    settings = {
        (r.model, r.dataset) for r in chosen if r.evidence.section == first.evidence.section
    }
    if len(settings) == 1 and len({r.metric for r in group}) == len(group):
        for r in group:
            r.is_primary = True
