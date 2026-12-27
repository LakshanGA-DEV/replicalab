"""Deterministic, source-grounded extraction.

Each rule proposes candidates that carry the exact sentence or table row they came from.
A field with one distinct value is EXTRACTED, with several it is CONFLICTING, and with none
it is MISSING. Values worked out from another value are INFERRED and say how. Nothing is
filled in from general knowledge.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

from replicalab.core.enums import EvidenceState as S
from replicalab.extraction.catalogue import FIELDS, HYPERPARAMETER_PREFIX
from replicalab.extraction.results import abbreviations, metric_in, published

VERSION = "rules-1.4.0"

KNOWN_HEADINGS = {
    "abstract", "introduction", "background", "related work", "method", "methods",
    "methodology", "materials and methods", "data", "dataset", "datasets", "data and methods",
    "experiments", "experimental setup", "experimental design", "experiment", "results",
    "results and discussion", "discussion", "limitations", "conclusion", "conclusions",
    "references", "acknowledgements", "acknowledgments", "appendix", "evaluation",
    "implementation details", "training details", "reproducibility",
}  # fmt: skip


@dataclass
class Section:
    title: str
    kind: str  # section, table, figure
    page_start: int
    page_end: int
    text: str = ""
    rows: list[list[str]] = field(default_factory=list)


@dataclass
class Sentence:
    text: str
    section: int
    page: int


@dataclass
class Candidate:
    value: Any
    quote: str
    section: int
    page: int
    location: str


@dataclass
class ExtractedField:
    key: str
    value: Any
    state: str
    explanation: str = ""
    evidence: Candidate | None = None
    alternatives: list[Candidate] = field(default_factory=list)


@dataclass
class ExtractedResult:
    metric: str
    value: float
    reported_text: str
    evidence: Candidate
    spread: float | None = None
    spread_kind: str = ""
    model: str = ""
    dataset: str = ""
    split: str = ""
    is_primary: bool = False
    ambiguity: str = ""


@dataclass
class Extraction:
    title: str
    authors: list[str]
    year: int | None
    abstract: str
    sections: list[Section]
    fields: list[ExtractedField]
    results: list[ExtractedResult]
    claims: list[tuple[str, Candidate]]
    warnings: list[str]
    unsupported: list[dict[str, Any]] = field(default_factory=list)


# --- Document structure ---------------------------------------------------------------


def _heading(line: dict[str, Any], body: float) -> str | None:
    text = line["text"].strip()
    if len(text) > 90 or not text or len(line.get("cells", [])) > 2:
        return None
    numbered = re.match(r"^(?:\d+(?:\.\d+)*\.?|[IVX]+\.|[A-Z]\.)\s+([A-Z][^.!?]{2,80})$", text)
    name = (numbered.group(1) if numbered else text).strip(" :.").lower()
    if name in KNOWN_HEADINGS:
        return text
    prominent = line["size"] > body * 1.08 or line["bold"]
    if prominent and (numbered or line["size"] > body * 1.15) and not text.endswith((",", ".")):
        return text
    return None


def build_sections(parsed: dict[str, Any]) -> list[Section]:
    weights: dict[float, int] = {}
    for page in parsed["pages"]:
        for ln in page["lines"]:
            weights[ln["size"]] = weights.get(ln["size"], 0) + len(ln["text"])
    body = max(weights, key=lambda s: weights[s]) if weights else 10.0
    sections = [Section("Front matter", "section", 1, 1)]
    first = parsed["pages"][0]["lines"][:15] if parsed["pages"] else []
    title_size = max((ln["size"] for ln in first), default=0.0)
    tables: list[Section] = []
    for page in parsed["pages"]:
        n = page["number"]
        table_rows = {" ".join(c for c in r if c) for t in page["tables"] for r in t["rows"]}
        for ln in page["lines"]:
            text = ln["text"].strip()
            if (
                not text
                or re.fullmatch(r"\d{1,4}", text)
                or text in table_rows
                or ln.get("in_table")
            ):
                continue
            if ln["size"] < 0.7 * body:  # Labels inside charts are not running text.
                continue
            in_title = n == 1 and ln["size"] >= title_size - 0.2 and title_size > body * 1.15
            heading = None if in_title and len(sections) == 1 else _heading(ln, body)
            if heading:
                sections.append(Section(heading, "section", n, n))
                continue
            current = sections[-1]
            current.page_end = n
            # The form feed marks a page change so that sentences keep their page.
            current.text += f"\n\f{n}\f{text}" if text else ""
        for i, t in enumerate(page["tables"], 1):
            title = t["caption"] or f"Untitled table {i} on page {n}"
            tables.append(Section(title, "table", n, n, t["caption"], t["rows"]))
        for caption in page["figures"]:
            tables.append(Section(caption, "figure", n, n, caption))
    return [s for s in sections if s.text] + tables


# Names with an inner capital that a line break splits.
_BROKEN = re.compile(r"\b(?:Py-Torch|Tensor-Flow|Light-GBM|XG-Boost|Cat-Boost|Res-Net)\b")
_ABBREVIATION = re.compile(
    r"(?:\b(?:e\.g|i\.e|al|Fig|Figs|Eq|Eqs|Tab|Sec|vs|cf|approx|No|resp|Dr|St)\.|\b[A-Z]\.)$"
)


def sentences(sections: list[Section]) -> Iterator[Sentence]:
    for i, s in enumerate(sections):
        if s.kind != "section" or s.title.strip(" .0123456789").lower() == "references":
            continue
        page, buffer = s.page_start, ""
        start = page
        for chunk in s.text.split("\n"):
            m = re.match(r"\f(\d+)\f(.*)", chunk)
            if not m:
                continue
            page, text = int(m.group(1)), m.group(2)
            if not buffer:
                start = page
            if buffer.endswith("-") and text[:1].islower():
                buffer = buffer[:-1] + text
            elif re.search(r"\w-$", buffer) and text[:1].isalnum():
                buffer += text
                buffer = _BROKEN.sub(lambda m: m.group(0).replace("-", ""), buffer)
            else:
                buffer = f"{buffer} {text}".strip()
            while True:
                cut = next(
                    (
                        e.end(1)
                        for e in re.finditer(r"([.!?])\s+(?=[\"'“(\[]?[A-Z0-9])", buffer)
                        if not _ABBREVIATION.search(buffer[: e.end(1)])
                    ),
                    None,
                )
                if cut is None:
                    break
                yield Sentence(buffer[:cut].strip(), i, start)
                buffer, start = buffer[cut:].strip(), page
        if buffer:
            yield Sentence(buffer, i, start)


def clean_text(section: Section) -> str:
    text = re.sub(r"\n\f\d+\f", "\n", section.text).strip()
    return _BROKEN.sub(
        lambda m: m.group(0).replace("-", ""), re.sub(r"-\n(?=(\w))", _at_line_end, text)
    )


def _at_line_end(m: re.Match[str]) -> str:
    """A hyphen before a small letter splits a word. "CIFAR-" before "10" keeps it."""
    return "" if m.group(1).islower() else "-"


# --- Value patterns -------------------------------------------------------------------

_NUM = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
_SCI = (
    r"(10\s*\^?\s*[-−–]\s*\d+|\d+(?:\.\d+)?\s*[x×·∗*]\s*10\s*\^?\s*[-−–]\s*\d+|\d+(?:\.\d+)?e(?:\s*[-−–]\s*)?\d+|"
    r"\d*\.?\d+(?!\s*[x×·]\s*10|[\d^]|\.\d))"
)
_WORDS = {w: i for i, w in enumerate(
    ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"])}  # fmt: skip

MODELS: list[tuple[str, str]] = [
    ("random_forest", r"random forests?(?: classifiers?| regressors?)?"),
    ("extra_trees", r"extra[- ]trees|extremely randomi[sz]ed trees"),
    ("gradient_boosting", r"gradient[- ]boost(?:ing|ed)(?: (?:machines?|decision trees|trees|classifiers?|regressors?))?|XGBoost|LightGBM|CatBoost"),
    ("logistic_regression", r"logistic regression"),
    ("svm", r"support[- ]vector (?:machines?|classifiers?|regression)|SVMs?|SVC"),
    ("knn", r"k[- ]nearest[- ]neighbou?rs?|k-?NN"),
    ("decision_tree", r"(?<!boosted )decision trees?(?: classifiers?| regressors?)?"),
    ("naive_bayes", r"(?:Gaussian )?na[iï]ve Bayes"),
    ("ridge", r"ridge regression"),
    ("linear_regression", r"(?:ordinary least squares|(?<!non-)linear regression)"),
    ("mlp", r"multi[- ]?layer perceptrons?|MLPs?|feed[- ]?forward (?:neural )?networks?"),
    ("resnet", r"ResNets?(?:-?\d+)?|(?:deep )?residual (?:neural )?(?:net(?:work)?s?|learning)"),
    ("cnn", r"convolutional neural networks?|CNNs?|VGG-?\d*|U-Net|EfficientNet"),
    ("word_embedding", r"word2vec|skip-?gram|CBOW|continuous bag[- ]of[- ]words"),
    ("rnn", r"LSTMs?|GRUs?|recurrent neural networks?"),
    ("transformer", r"transformer(?: encoder| model)?s?|BERT|RoBERTa|ViT"),
]  # fmt: skip

# Hyperparameters: (key, pattern with the value in the group "v").
_V = r"\s*(?:=|:|of|to|was set to|set to|is|was|at|,)?\s*(?P<v>{})"
HYPERPARAMETERS: list[tuple[str, str, str]] = [
    ("n_estimators", r"n_estimators" + _V.format(_NUM), "int"),
    ("n_estimators", r"(?P<v>" + _NUM + r")\s+(?:decision |boosted )?(?:trees|estimators|boosting (?:rounds|stages))\b", "int"),
    ("n_estimators", r"number of (?:trees|estimators)" + _V.format(_NUM), "int"),
    ("max_depth", r"(?:max_depth|max(?:imum)?(?: tree)? depth)" + _V.format(_NUM), "int"),
    ("min_samples_leaf", r"min_samples_leaf" + _V.format(_NUM), "int"),
    ("min_samples_split", r"min_samples_split" + _V.format(_NUM), "int"),
    ("C", r"(?:\bC\s*=\s*|regulari[sz]ation (?:parameter|strength),?\s*C?\s*(?:=|of|to)\s*)(?P<v>" + _NUM + ")", "float"),
    ("kernel", r"(?P<v>RBF|radial basis function|linear|polynomial|sigmoid)\s+kernel", "kernel"),
    ("gamma", r"(?:\bgamma|γ)\s*(?:=|of)\s*(?P<v>" + _NUM + ")", "float"),
    ("n_neighbors", r"(?:n_neighbors|(?:neighbou?rs?|k-?NN)[^.]{0,30}\bk\s*=|number of neighbou?rs)" + _V.format(_NUM), "int"),
    ("alpha", r"(?:\balpha|α)\s*(?:=|of)\s*(?P<v>" + _NUM + ")", "float"),
    ("dropout", r"dropout(?: rate| probability)?" + _V.format(_NUM), "float"),
    ("dropout", r"\bP\s?_?drop\s*=\s*(?P<v>" + _NUM + ")", "float"),
    ("momentum", r"(?<!Nesterov )\bmomentum" + _V.format(r"0?\.\d+"), "float"),
    ("label_smoothing", r"label smoothing(?: of| with)?(?: value| rate| factor)?(?: [ϵε]\s?(?:ls)?)?" + _V.format(r"0?\.\d+"), "float"),
    ("warmup_steps", r"warm-?up[_ ]steps" + _V.format(_NUM), "int"),
    ("n_heads", r"\bh\s*=\s*(?P<v>\d+)\s+(?:parallel )?attention|\b(?P<w>\d+)\s+(?:self-)?attention heads\b", "int"),
    ("n_layers", r"\bN\s*=\s*(?P<v>\d+)\s+identical layers", "int"),
    ("hidden_size", r"\bd\s?_?model\s*=\s*(?P<v>\d+)", "int"),
    ("feedforward_size", r"\bd\s?_?ff\s*=\s*(?P<v>\d+)", "int"),
    ("beta1", r"\bβ\s?_?1\s*=\s*(?P<v>0?\.\d+)", "float"),
    ("beta2", r"\bβ\s?_?2\s*=\s*(?P<v>0?\.\d+)", "float"),
    ("weight_decay", r"weight decay" + _V.format(_SCI), "sci"),
    ("subsample", r"subsample" + _V.format(_NUM), "float"),
    ("hidden_layers", r"hidden layers? (?:of|with|sizes?(?: of)?)\s*(?P<v>\(?\d+(?:\s*(?:,|and|,\s*and)\s*\d+)*\)?)", "layers"),
]  # fmt: skip


# One-letter names mean many things in a paper. They count only next to a model that has them.
_ONLY_WITH = {
    "C": r"\bSVMs?\b|\bSVC\b|support[- ]vector|logistic regression",
    "kernel": r"\bSVMs?\b|\bSVC\b|support[- ]vector|Gaussian process|kernel ridge",
    "gamma": r"\bSVMs?\b|\bSVC\b|support[- ]vector|kernel ridge",
    "alpha": r"\bridge\b|\blasso\b|elastic net",
}


def _number(text: str) -> float:
    text = text.replace(",", "").replace("−", "-").replace("–", "-").replace(" ", "")
    if m := re.fullmatch(r"(\d+(?:\.\d+)?)[x×·∗*]10\^?-(\d+)", text):
        return float(m.group(1)) * 10 ** -int(m.group(2))
    if m := re.fullmatch(r"10\^?-(\d+)", text):
        return float(f"1e-{m.group(1)}")
    return float(text)


def _shown(value: Any) -> str:
    return f"{value:,}" if isinstance(value, int) and value >= 10_000 else str(value)


def _coerce(text: str, kind: str) -> Any:
    if kind == "int":
        return int(_number(text))
    if kind in {"float", "sci"}:
        return _number(text)
    if kind == "kernel":
        return {"rbf": "rbf", "radial basis function": "rbf", "linear": "linear",
                "polynomial": "poly", "sigmoid": "sigmoid"}[text.lower()]  # fmt: skip
    if kind == "layers":
        return [int(x) for x in re.findall(r"\d+", text)]
    return text


class Rules:
    def __init__(self, sections: list[Section], title: str = "") -> None:
        self.title = title
        self.sections = sections
        self.sentences = list(sentences(sections))
        self.abbreviations = abbreviations(
            [s.text for s in self.sentences] + [s.title for s in sections if s.kind == "table"]
        )
        self.found: dict[str, list[Candidate]] = {}
        self.inferred: dict[str, tuple[Any, str, Candidate]] = {}

    def where(self, index: int) -> str:
        s = self.sections[index]
        return s.title[:120]

    def add(self, key: str, value: Any, s: Sentence) -> None:
        self.found.setdefault(key, []).append(
            Candidate(value, s.text[:600], s.section, s.page, self.where(s.section))
        )

    def scan(
        self, key: str, pattern: str, convert: Any = None, flags: int = re.I, context: str = ""
    ) -> None:
        rx = re.compile(pattern, flags)
        for s in self.sentences:
            if convert and "(cid:" in s.text:
                continue  # Text of a formula. Its numbers are not settings.
            if context and not re.search(context, s.text, re.I):
                continue
            for m in rx.finditer(s.text):
                named = m.groupdict()
                raw = named.get("v") or named.get("w") or (m.group(1) if m.groups() else m.group(0))
                value = convert(raw) if convert else raw.strip(" ,;:.")
                if value not in (None, "", []):
                    self.add(key, value, s)

    def first_sentence(self, key: str, pattern: str, where: str = "") -> None:
        """Keep the whole sentence as the value: the text is the finding."""
        rx = re.compile(pattern, re.I)
        found = [
            s for s in self.sentences
            if len(s.text.split()) >= 5 and s.text[-1] in ".:;!?)" and rx.search(s.text)
            and not (where and not re.search(where, self.sections[s.section].title, re.I))
        ]  # fmt: skip
        if not found:
            return
        # "The dominant models are based on" describes the field, not this paper.
        field_wide = r"\b(?:dominant|existing|popular|typically|recent(?:ly)?|best performing|most competitive)\b"

        def others(s: Sentence) -> bool:
            c = Candidate(None, s.text, s.section, s.page, self.where(s.section))
            mine = re.search(r"\b(?:we|our|us|this (?:paper|work|study))\b", s.text, re.I)
            return self._about_others(c) or bool(re.search(field_wide, s.text, re.I) and not mine)

        s = next((s for s in found if not others(s)), found[0])
        self.add(key, re.sub(r"\s*\(cid:\d+\)", "", s.text)[:400], s)

    # Each group below fills one part of the specification.

    def research(self) -> None:
        self.first_sentence(
            "objective",
            r"\b(?:we (?:propose|present|introduce|aim|study|investigate|evaluate|compare)|"
            r"this (?:paper|work|study) (?:\w+ )?(?:proposes|presents|introduces|aims|studies|investigates|evaluates|"
            r"compares|examines|describes)|the (?:goal|aim|objective) (?:of|is))",
        )
        self.first_sentence(
            "problem", r"\b(?:problem|task) (?:is|of|as)\b|\bformulate|\bwe predict\b"
        )
        self.first_sentence(
            "hypotheses", r"\bhypothes[ie]s\b|\bwe hypothesi[sz]e\b|\bwe expect that\b"
        )
        self.first_sentence(
            "inputs_outputs",
            r"\binputs?\b.{0,80}\boutputs?\b|\bgiven\b.{0,120}\b(?:predict|output)",
        )
        self.scan(
            "task",
            r"\b(binary classification|multi-?class classification|multi-?label classification|"
            r"image classification|text classification|sentiment classification|regression (?:task|problem)|"
            r"time[- ]series forecasting|semantic segmentation|object detection|machine translation)\b",
            lambda t: re.sub(r"\s*(task|problem)$", "", t.lower()).replace(
                "multi-class", "multiclass"
            ),
        )
        # An introduction names tasks to explain why the field matters. That is no statement
        # about the experiment.
        own = [
            c for c in self.found.get("task", [])
            if re.search(r"\b(?:we|our|us|this (?:paper|work|study))\b|experiments? on", c.quote, re.I)
            or not re.search(r"introduction|background|related|conclusion|future|discussion", c.location, re.I)
        ]  # fmt: skip
        if len({c.value for c in own}) == 1:
            self.found["task"] = own
        elif not own:
            self.found.pop("task", None)

    def dataset(self) -> None:
        name = r"((?:[A-Z0-9][\w'’/.-]*)(?:\s+(?:[A-Z0-9][\w'’/.-]*|of|and|for)){0,5})"
        self.scan(
            "dataset_name",
            rf"\b(?:on|using|use|used|from|with|called)\s+the\s+(?:(?:public(?:ly available)?|synthetic|standard|popular|well-known|common|(?:\w+ly )?larger|smaller|full)\s+)?{name}\s+(?:data ?set|corpus|benchmark)\b",
            self._dataset_name,
            0,
        )
        self.scan(
            "dataset_name",
            rf"\bThe\s+{name}\s+(?:data ?set|corpus|benchmark)\s+(?:contains|consists|comprises|includes|has|is|was)\b",
            self._dataset_name,
            0,
        )
        if "dataset_name" not in self.found:
            self.scan(
                "dataset_name",
                r"\b(?<!pretrained on )(?<!pre-trained on )(CIFAR-?100?|Fashion-MNIST|MNIST|ImageNet|SST-2|IMDB|SQuAD|AG News|Iris|COCO)\b",
                None,
                0,
                context=r"^(?!.*\bpre-?train)",
            )
        self.scan(
            "dataset_source",
            r"\b(?:(?:obtained|downloaded|retrieved|taken|collected|sourced)\s+(?:\w+\s+)?(?:from|at|through)|available\s+(?:\w+\s+)?(?:from|at|on|through))\s+(?:the\s+)?"
            r"(https?://[^\s;,()]+(?=\s)|[^.;,()]{3,90}?(?:\.\w{2,4}[^\s;,()]*)?)(?=[.;,()]|\s+(?:and|which|that|on|in)\b|$)",
            self._source,
            context=r"\b(?:data|data ?sets?|corpus|corpora|records|images|recordings|cohorts?|samples|benchmark)\b",
        )
        self.scan(
            "dataset_version",
            r"\b(?:version|release)\s+(v?\d+(?:\.\d+)*)\s+of\s+the\s+(?:\w+\s+){0,4}(?:data|corpus)|(?:data ?set|corpus)[^.]{0,40}?\((?:version\s+|v)(?P<v>\d+(?:\.\d+)*)\)",
        )

        def to_int(t: str) -> int:
            """ "50k", "4.5 million" and "36M" are written out."""
            m = re.fullmatch(r"([\d.,]+)\s*(k|thousand|m|million|b|billion)?", t.strip(), re.I)
            unit = (m[2] or "").lower()[:1] if m else ""
            return round(
                _number(m[1] if m else t) * {"k": 1e3, "t": 1e3, "m": 1e6, "b": 1e9}.get(unit, 1)
            )

        def size(t: str) -> int | None:
            n = to_int(t)
            return n if n >= 20 else None  # "8 images" is a batch, not a dataset.

        unit = r"(?:samples|records|instances|examples|rows|observations|patients|images|sentences|reviews|data points|documents|participants|cases|(?:sentence |image )?pairs)"
        large = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?(?:\s*(?:[kKM]\b|thousand\b|million\b))?)"
        self.scan(
            "sample_count",
            rf"(?<!batch size )(?<!batches )(?<!batch )(?<!\d )(?<!number )(?<!samples )\b(?:contains?|consists? of|compris(?:es|ing)|includes?|has|have|with|of|total of|on|are)\s+(?:a total of\s+|about\s+|around\s+|approximately\s+|over\s+)?{large}\s+(?!(?:train|test|valid|dev)\w*\s)(?:[^\W\d]\w*\s+){{0,2}}{unit}\b",
            size,
            context=r"^(?!.*\b(?:task|challenge) consists of)",
        )
        self._train_and_test(unit, large, to_int)
        self.scan(
            "feature_count",
            # Not "ResNet-50 features", "7 spurious features" or the χ² variables of a formula.
            rf"(?<![-χ/^] )(?<![-/^.\w]){_NUM}\s+(?!(?:\w+\s+)?(?:spurious|irrelevant|noisy|latent|random|most|important|selected|additional|new)\b)"
            r"(?:\w+\s+){0,2}(?:features|attributes|predictors|variables|covariates)\b",
            lambda t: n if (n := to_int(t)) and n > 1 else None,
            context=r"^(?!.*χ\s*\^?\s*2)",
        )
        self.scan(
            "target",
            r"\b(?:target(?: variable| column)?|(?:outcome|response) variable|class label)\s*(?:is|was|,)?\s*(?:named|called)?\s*(?:the\s+)?[\"“'`]([\w -]{2,40})[\"”'`]",
        )
        self.first_sentence(
            "class_distribution",
            r"\bclass(?:es)?[- ](?:im)?(?:balanced?|distributions?|ratios?)\b|\bclass(?:es)?\b[^.]{0,60}\b(?:is|are|was|were)\b[^.]{0,20}\b(?:im)?balanced\b|\b(?:im)?balanced\b[^.]{0,30}\bclass(?:es)?\b|\d+(?:\.\d+)?\s*%\s+(?:of\s+\w+\s+)?(?:are\s+|were\s+|is\s+)?positives?\b",
        )
        self.first_sentence(
            "features", r"\bfeatures\b[^.]*\b(?:include|are|describe|represent|such as)\b"
        )
        self.first_sentence(
            "cleaning",
            r"\b(?:removed?|dropped?|excluded?|discarded?|dedupl\w+)\b[^.]*\b(?:duplicates?|outliers?|records?|rows?|samples?|entries)\b",
        )
        self.first_sentence(
            "feature_engineering",
            r"\b(?:feature (?:engineering|selection|extraction)|derived features?|PCA|principal component|TF-IDF|data augmentation)\b",
        )
        self.scan(
            "missing_values",
            r"((?:median|mean|mode|most[- ]frequent|zero|k-?NN)[- ]imput\w+|(?:imputed?|filled|replaced)\s+(?:\w+\s+){0,3}(?:with|by|using)\s+(?:the\s+)?(?:column\s+|training\s+|feature\s+)*(?:median|mean|mode|most frequent|zeros?)|no missing values|(?:rows|records|samples) with missing values were (?:removed|dropped|discarded|excluded))",
            self._missing,
        )
        self.scan(
            "normalization",
            r"(z-?score(?: normali[sz]ation| standardi[sz]ation)?|standardi[sz](?:ed|ation|ing)|min-?max (?:scal\w+|normali[sz]\w+)|zero mean and unit variance|(?:no|without) (?:any )?(?:feature|input|data) (?:scaling|normali[sz]ation)|(?:no|without) normali[sz]ation|scaled to (?:the range )?\[0,\s*1\]|robust scal\w+)",
            self._scaling,
        )
        self.scan(
            "encoding",
            r"(one-?hot[- ]encod\w+|ordinal[- ]encod\w+|label[- ]encod\w+|dummy variables)",
            lambda t: "one-hot" if t.lower().startswith(("one", "dummy")) else "ordinal",
            # The one-hot vector of a label or an architecture says nothing about the columns.
            context=r"^(?!.*\b(?:representations?|vectors?|labels|classes|architectures?|cells?)\b)",
        )

    def _train_and_test(self, unit: str, large: str, to_int: Callable[[str], int]) -> None:
        """ "50k training images and 10k testing images" give the size of the dataset together."""
        rx = re.compile(
            rf"{large}\s+training\s+{unit}\s+and\s+{large}\s+test(?:ing)?\s+{unit}\b", re.I
        )
        found: dict[tuple[int, int], Sentence] = {}
        for s in self.sentences:
            for m in rx.finditer(s.text):
                a, b = to_int(m[1]), to_int(m[2])
                found.setdefault((a, b), s)
        if len(found) == 1 and "sample_count" not in self.found:
            (a, b), s = next(iter(found.items()))
            self.inferred["sample_count"] = (
                a + b,
                f"The sum of {a:,} training and {b:,} test examples.",
                Candidate(a + b, s.text[:600], s.section, s.page, self.where(s.section)),
            )

    @staticmethod
    def _dataset_name(text: str) -> str | None:
        text = re.sub(r"\s+(?:of|and|for|\d+(?:\.\d+)?[KMB])$", "", text.strip(" ."))
        return None if text.lower() in {"the", "our", "this", "a", "training", "test"} else text

    @staticmethod
    def _source(text: str) -> str | None:
        """A place has a name or an address. "Different sources" is neither."""
        text = text.strip(" .")
        named = re.search(
            r"https?://|www\.|\.(?:org|com|edu|gov|net)\b|(?<![\w-])[A-Z][A-Za-z]{2,}", text
        )
        return (
            text if named and not re.search(r"\b(?:Eq|Fig|Table|Section|Algorithm)", text) else None
        )

    @staticmethod
    def _missing(text: str) -> str:
        t = text.lower()
        for word, name in (("median", "median"), ("mean", "mean"), ("frequent", "most_frequent"),
                           ("mode", "most_frequent"), ("zero", "zero"), ("no missing", "none"),
                           ("nn", "knn")):  # fmt: skip
            if word in t:
                return name
        return "drop"

    @staticmethod
    def _scaling(text: str) -> str:
        t = text.lower()
        if t.startswith(("no ", "without")):
            return "none"
        if "min" in t[:4] or "[0" in t:
            return "minmax"
        return "robust" if t.startswith("robust") else "standard"

    def _listed(self, text: str, s: Sentence) -> bool:
        """ "75% and 25% for training and testing": shares and sets in the same order."""
        shares = [
            (m.start(), float(m.group(1))) for m in re.finditer(r"(\d{1,2}(?:\.\d+)?)\s*%", text)
        ]
        named = [
            (m.start(), key)
            for key, rx in (("train_fraction", r"\btrain(?:ing)?\b"),
                            ("validation_fraction", r"\b(?:validation|validating|development)\b"),
                            ("test_fraction", r"\b(?:test(?:ing)?|held[- ]out|evaluation)\b"))
            if (m := re.search(rx, text, re.I))
        ]  # fmt: skip
        named.sort()
        if len(shares) not in {2, 3} or len(shares) != len(named):
            return False
        if abs(sum(v for _, v in shares) - 100) > 1e-9:
            return False
        if not (shares[-1][0] < named[0][0] or named[-1][0] < shares[0][0]):
            return False
        for (_, v), (_, key) in zip(shares, named, strict=True):
            self.add(key, round(v / 100, 6), s)
        return True

    def splits(self) -> None:
        pct = r"(\d{1,2}(?:\.\d+)?)\s*%"
        sets = r"train(?:ing)?|test(?:ing)?|validation|development"
        for s in self.sentences:
            # "93% accuracy on the test set" is a score, not a share of the data.
            score = r"(?:accuracy|precision|recall|scores?|AUC|F1|m?AP|errors?|improvement|loss)"
            percent = r"\d+(?:\.\d+)?\s*%"
            t = re.sub(
                rf"{score}\s*(?:rates?\s*)?(?:of|=|is|was|:)?\s*{percent}|{percent}\s+(?:[\w-]+\s+){{0,3}}?{score}",
                " ", s.text, flags=re.I,
            )  # fmt: skip
            if not re.search(
                r"\b(?:split|partition|divid|held[- ]out|hold|reserv|(?:sub)?sets?\b|remaining|rest\b)|%\s*(?:of [\w ]{3,30})?(?:for|as)\s|"
                r"\d\s*[/:-]\s*\d+\s*[/:-]\s*\d", t, re.I
            ) or re.search(r"%\s*(?:to|[-–])\s*\d+(?:\.\d+)?\s*%", t):  # fmt: skip
                continue
            ratio = re.search(r"\b(\d{2})\s*[/:–-]\s*(\d{1,2})(?:\s*[/:–-]\s*(\d{1,2}))?\b", t)
            # "1%, 5% or 10% of the total training set" is a part of the training data.
            if re.search(
                r"%\s*of\s+(?:the\s+|all\s+|our\s+)?(?:(?!(?:for|as|in|to)\b)\w+\s+){0,2}training\b",
                t,
                re.I,
            ):
                continue
            if self._listed(t, s):
                continue
            if ratio and re.search(r"split|partition|ratio", t, re.I):
                parts = [int(g) for g in ratio.groups() if g]
                if sum(parts) == 100:
                    self.add("train_fraction", parts[0] / 100, s)
                    if len(parts) == 3:
                        self.add("validation_fraction", parts[1] / 100, s)
                    second = "test_fraction"
                    if (
                        len(parts) == 2
                        and re.search(r"validat|\bdev", t, re.I)
                        and not re.search(r"\btest", t, re.I)
                    ):
                        second = "validation_fraction"
                    self.add(second, parts[-1] / 100, s)
                    continue
            for key, word in (
                ("train_fraction", r"train(?:ing)?"),
                ("validation_fraction", r"validat\w+|development"),
                ("test_fraction", r"test(?:ing)?|held[- ]out|evaluation"),
            ):
                m = re.search(
                    rf"{pct}\s*(?!on\b)(?!of (?:the |all |our )?(?:(?:original|whole|full|entire) )?(?:{sets})\b)(?:of (?:the )?(?:\w+\s){{0,2}})?(?:is |was |are |were )?(?:\w+\s){{0,2}}?(?:for|as|in(?:to)?|to)?\s*"
                    rf"(?:the |a )?(?:{word})\b", t, re.I
                ) or re.search(rf"\b(?:{word})\s*(?:set|split)?\s*(?:\(|of|:|=|contains)\s*{pct}", t, re.I)  # fmt: skip
                if m and 0 < float(m.group(1)) < 100:
                    self.add(key, round(float(m.group(1)) / 100, 6), s)
        self.scan(
            "stratified",
            r"\b(stratif\w+)\b",
            lambda _: True,
            context=r"\b(?:splits?|sampl\w+|folds?|cross[- ]?validation|partition\w*|train\w*|divid\w+|class(?:es)?|hold-?out)\b",
        )
        self.scan(
            "cross_validation",
            r"\b(\d{1,2}|two|three|four|five|ten)[- ]?fold\s+(?:\w+\s+)?cross[- ]?validat|"
            r"\b(?P<v>\d{1,2}|two|three|four|five|ten)\s+cross[- ]?validation\s+folds\b|"
            r"\b(?:over|from|across)\s+(?P<w>\d{1,2}|two|three|four|five|ten)\s+folds\b",
            lambda t: _WORDS.get(t.lower()) or int(t),
        )

    def training(self) -> None:
        self.scan(
            "optimizer",
            r"(?<!such as )(?<!e\.g\. )(?<![A-Z] )(?<!e\.g\., )\b(AdamW|Adam|ADAM|SGD|stochastic gradient descent|RMSprop|Adagrad|L-?BFGS)\b",
            lambda t: {"stochastic gradient descent": "SGD", "adam": "Adam"}.get(t.lower(), t),
            0,
            context=r"^(?!.*\bwe compare).*(?:train|optimi[sz]\w+ (?:with|using|by)|experiments? \w+ carried out|\b[Ww]e use|optimi[sz]er|learning rate|momentum|weight decay|fine-?tun|\bfit\b|minimi[sz])",
        )
        self.scan(
            "loss",
            r"\b((?:binary |categorical )?cross[- ]entropy|mean squared error loss|MSE loss|hinge loss|focal loss|L1 loss)\b",
            lambda t: t.lower().replace("cross entropy", "cross-entropy"),
        )
        rates = r"(?<!minimum )(?<!final )(?<!min )learning[- ]rates?(?: for [^.=\d]{0,50}?)?(?: of| was set to| set to| is| was| are| were| to| from| as|\s*=|\s*:)?\s*"
        self._several("learning_rate", rates, _SCI, _number)
        self.scan(
            "lr_scheduler",
            r"\b(cosine (?:annealing|decay|schedule)|step decay|exponential decay|linear warm-?up|warm-?up|reduce(?:d)? on plateau)\b",
            str.lower,
        )
        self._several(
            "batch_size",
            r"(?:mini-?)?batch(?:es)?(?:[- ]?sizes?(?: of| was set to| set to| is| was| to| as|\s*=|\s*:)?|\s+of(?:\s+size)?)\s*",
            r"(\d+)(?!\.\d)",
            int,
        )
        self.scan(
            "epochs",
            r"(?<!patience of )(?<!patience )\b(\d+)\s+(?:training\s+)?epochs\b|epochs\s*(?:=|:|(?:is|are|was|were)\s+(?:set\s+to|fixed\s+to))\s*(?P<v>\d+)|"
            r"\b(?:used|for|using)\s+(?:just\s+|only\s+)?(?P<w>one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:training\s+)?epochs?\b",
            lambda t: _WORDS.get(t.lower()) or int(t),
        )
        self.scan(
            "early_stopping",
            r"\b(early stopping(?: with (?:a )?patience (?:of )?\d+(?: epochs)?)?)",
            str.lower,
            context=r"^(?!.*\b(?:without|no|not use|did not|do not|nor)\b[^.]{0,40}\bearly stopping)",
        )
        self.scan(
            "framework",
            r"\b(scikit-learn|PyTorch|TensorFlow|Keras|JAX|XGBoost library|Weka|MATLAB)\b(?:\s+(?:version\s+|v)?\d+(?:\.\d+)*)?",
            None,
            0,
        )
        self.scan(
            "hardware",
            r"\b((?:NVIDIA\s+)?(?:Tesla\s+|GeForce\s+)?(?:V100|A100|H100|P100|T4|RTX\s*\d{4}|GTX\s*\d{4}|TPU\s*v\d)|(?:\d+[- ]core\s+)CPU|single CPU)\b",
            self._hardware,
        )
        self.scan(
            "code_url",
            r"(https?://(?:www\.)?(?:github|gitlab)\.com/[\w.-]+/[\w.-]+?)(?=[.,;)]?(?:\s|$))",
        )
        self.scan(
            "seeds",
            r"\b(?:random )?seeds?\s*(?:=|:|of|to|\(|(?:was|were|is|are)?\s*(?:(?:set|fixed)\s*(?:to|at))?)\s*((?:\d+)(?:\s*(?:,|and|,\s*and)\s*\d+)*)",
            lambda t: [int(x) for x in re.findall(r"\d+", t)],
        )
        self.scan(
            "run_count",
            r"\b(?:over|across|averaged? (?:over|across)|mean of|with|using)\s+(\d+|two|three|five|ten)\s+(?:independent\s+|different\s+|random\s+|\d+\s*%?\s*/\s*\d+\s*%?\s+|train\w*\s*/\s*test\w*\s+)*(?:runs|seeds|repetitions|trials|experiments|splits|partitions|initiali[sz]ations)\b",
            lambda t: _WORDS.get(t.lower()) or int(t),
        )
        self.scan(
            "run_count",
            r"\b(?:run|trained?|repeat(?:ed)?|evaluated?)\b[^.]{0,80}?\bfor\s+(\d+|two|three|five|ten)\s+(?:independent\s+|different\s+|random\s+)*(?:runs|seeds|trials|repetitions)\b",
            lambda t: _WORDS.get(t.lower()) or int(t),
        )
        self.scan(
            "run_count",
            r"\brepeat(?:ed)?\s+(?:[\w-]+\s+){0,4}?(\d+|two|three|five|ten)\s+times\b",
            lambda t: _WORDS.get(t.lower()) or int(t),
            context=r"\b(?:experiments?|training|procedure|runs?|splits?|evaluation|process)\b",
        )

    def _several(self, key: str, lead: str, one: str, convert: Callable[[str], Any]) -> None:
        """A value, or each value of a list such as "0.1, 0.01 and 0.001"."""
        rx = re.compile(rf"{lead}(?P<all>{one}(?:\s*(?:,|and|or|,\s*and)\s*{one})*)", re.I)
        for s in self.sentences:
            if "(cid:" in s.text:
                continue
            for m in rx.finditer(s.text):
                # "2e −" with nothing after it: the exponent is lost, and "2" would be wrong.
                if re.match(r"\s*e\s*[-−–]", s.text[m.end() :]):
                    continue
                for raw in re.finditer(one, m["all"]):
                    value = convert(raw.group(0))
                    if value:
                        self.add(key, value, s)

    @staticmethod
    def _hardware(text: str) -> str:
        """The same card is written with and without its maker."""
        t = re.sub(r"NVIDIA|GeForce|Tesla", "", text, flags=re.I).strip()
        return re.sub(r"^(RTX|GTX)\s*(\d)", r"\1 \2", t, flags=re.I)

    def model(self) -> None:
        """The proposed model is the one tied to a first-person verb, else the most used."""
        named = self._introduced()
        if named:
            self.add("model", *named)
        counts: dict[str, int] = {}
        strong: list[tuple[str, Sentence]] = []
        fallback: dict[str, Sentence] = {}
        lead = r"\b(?:we (?:train|use|fit|propose|employ|evaluate)|our (?:model|method|classifier)|(?:the )?(?:proposed|final|main|best) (?:model|method|classifier)|is trained|was trained)\b"
        for s in self.sentences:
            hits = [
                (k, m)
                for k, rx in MODELS
                for m in re.finditer(rf"(?<![\w-])(?:{rx})(?![\w])", s.text, re.I)
            ]
            for k, _ in hits:
                counts[k] = counts.get(k, 0) + 1
                fallback.setdefault(k, s)
            baseline = re.search(
                r"\b(?:baselines?|compared? (?:to|with|against)|outperform)", s.text, re.I
            )
            if hits and re.search(lead, s.text, re.I) and not baseline:
                kinds = {k for k, _ in hits}
                if len(kinds) == 1:
                    strong.append((kinds.pop(), s))
        if named:
            pass
        elif strong:
            for k, s in strong:
                self.add("model", k, s)
        elif counts:
            best = max(counts, key=lambda k: counts[k])
            tied = [k for k, c in counts.items() if c == counts[best]]
            if len(tied) == 1:
                s = fallback[best]
                self.inferred["model"] = (
                    best,
                    "The paper does not state its main model in one sentence. This is the model "
                    "it mentions most often.",
                    Candidate(best, s.text[:600], s.section, s.page, self.where(s.section)),
                )
            else:
                for k in tied:
                    self.add("model", k, fallback[k])
        self.first_sentence(
            "architecture",
            r"\b(?:architecture|hidden layers?|encoder|decoder|residual|convolution\w* layers?)\b",
        )

    def _introduced(self) -> tuple[str, Sentence] | None:
        """ "We propose a new architecture, the Transformer": the model with its own name."""
        title = self.sentences[0] if self.sentences and self.title else None
        in_title = {k for k, rx in MODELS if re.search(rf"\b(?:{rx})(?![\w-])", self.title, re.I)}
        if title and len(in_title) == 1:
            return in_title.pop(), Sentence(self.title, title.section, title.page)
        for s in self.sentences[:40]:
            if not re.search(r"\bwe (?:propose|introduce|present)\b", s.text, re.I):
                continue
            hits = {
                k for k, rx in MODELS
                if re.search(rf",\s+(?:called |named |termed )?(?:the |an? )?(?:{rx})(?![\w-])\s*[,.]", s.text, re.I)
            }  # fmt: skip
            if len(hits) == 1:
                return hits.pop(), s
        return None

    def hyperparameters(self) -> None:
        text = " ".join(s.text for s in self.sentences)
        for name, pattern, kind in HYPERPARAMETERS:
            needed = _ONLY_WITH.get(name)
            if needed and not re.search(needed, text, re.I):
                continue
            self.scan(HYPERPARAMETER_PREFIX + name, pattern, lambda t, k=kind: _coerce(t, k))
        known = {n: k for n, _, k in HYPERPARAMETERS}
        aliases = {
            "number of trees": "n_estimators", "trees": "n_estimators", "maximum depth": "max_depth",
            "max depth": "max_depth", "regularization c": "C", "hidden layers": "hidden_layers",
            "neighbours": "n_neighbors", "neighbors": "n_neighbors",
        }  # fmt: skip
        plain: dict[str, tuple[str, Callable[[str], Any]]] = {"learning rate": ("learning_rate", _number), "batch size": ("batch_size", int),
                 "epochs": ("epochs", int), "optimizer": ("optimizer", str), "optimization": ("optimizer", str)}  # fmt: skip
        for i, s in enumerate(self.sections):
            if s.kind != "table" or not re.search(r"param|config|setting", s.title, re.I):
                continue
            own = next((j for j, c in enumerate(s.rows[0]) if re.search(r"\bours?\b", c, re.I)), 0)
            for row in s.rows:
                cells = [c for c in row if c]
                if len(cells) < 2:
                    continue
                label = cells[0].strip().lower()
                # One column for each model: the paper's own one, or every value to choose from.
                raws = [row[own]] if own and own < len(row) and row[own] else cells[1:]
                if any(metric_in(c) for c in s.rows[0]):
                    raws = cells[1:2]  # "Learning rate | 0.01 | 0.19": the rest are results.
                sentence = Sentence(" | ".join(cells), i, s.page_start)
                name = aliases.get(label, label.replace(" ", "_") if label != "c" else "C")
                for raw in raws:
                    raw = re.sub(r"\s*\([^)]*\)\s*$", "", raw.strip())
                    try:
                        if label in plain:
                            key, conv = plain[label]
                            self.add(key, conv(raw), sentence)
                        elif name in known:
                            value = _coerce(raw, known[name])
                            self.add(HYPERPARAMETER_PREFIX + name, value, sentence)
                    except (ValueError, KeyError):
                        continue

    def infer(self) -> None:
        def single(key: str) -> Candidate | None:
            values = {str(c.value) for c in self.found.get(key, [])}
            return self.found[key][0] if len(values) == 1 else None

        train, test = single("train_fraction"), single("test_fraction")
        val = single("validation_fraction")
        used = val.value if val else 0.0
        if train and "test_fraction" not in self.found and 0 < 1 - train.value - used < 1:
            left = round(1 - train.value - used, 6)
            self.inferred["test_fraction"] = (
                left,
                f"The rest of the data after a {train.value:.0%} training split.",
                train,
            )
        if test and "train_fraction" not in self.found and 0 < 1 - test.value - used < 1:
            left = round(1 - test.value - used, 6)
            self.inferred["train_fraction"] = (
                left,
                f"The rest of the data after a {test.value:.0%} test split.",
                test,
            )
        seeds = single("seeds")
        if seeds and len(seeds.value) > 1 and "run_count" not in self.found:
            n = len(seeds.value)
            self.inferred["run_count"] = (n, f"The paper lists {n} seeds.", seeds)

    def _about_others(self, c: Candidate) -> bool:
        title = self.sections[c.section].title
        if re.search(r"related work|prior work|literature", title, re.I):
            return True
        if re.search(r"background|introduction", title, re.I):
            return not re.search(r"\b(?:we|our|us)\b", c.quote, re.I)
        cited = re.search(r"\bet al\b|\(\d{4}\)|\b(?:19|20)\d{2}\)", c.quote)
        return bool(cited) and not re.search(r"\b(?:we|our|us)\b", c.quote, re.I)

    def resolve(self) -> list[ExtractedField]:
        out: list[ExtractedField] = []
        hp = sorted(k for k in self.found if k.startswith(HYPERPARAMETER_PREFIX))
        for key in [f.key for f in FIELDS] + hp:
            found = self.found.get(key, [])
            distinct: dict[str, Candidate] = {}
            for c in found:
                distinct.setdefault(str(c.value).lower(), c)
            if len(distinct) > 1:
                own = [c for c in found if key == "code_url" or not self._about_others(c)]
                values = {str(c.value).lower() for c in own}
                if len(values) == 1:
                    others = [c for v, c in distinct.items() if v not in values]
                    listed = ", ".join(str(c.value) for c in others[:4])
                    out.append(
                        ExtractedField(
                            key, own[0].value, S.EXTRACTED,
                            f"Other values appear only where the paper describes other work: {listed}.",
                            own[0], others,
                        )
                    )  # fmt: skip
                    continue
            if len(distinct) == 1:
                out.append(ExtractedField(key, found[0].value, S.EXTRACTED, evidence=found[0]))
            elif len(distinct) > 1:
                options = list(distinct.values())
                same_place = len({c.quote for c in options}) == 1
                state = S.AMBIGUOUS if same_place else S.CONFLICTING
                listed = ", ".join(_shown(c.value) for c in options[:5])
                out.append(
                    ExtractedField(
                        key, None, state,
                        f"The paper gives more than one value: {listed}. Choose the right one.",
                        options[0], options,
                    )
                )  # fmt: skip
            elif key in self.inferred:
                value, why, c = self.inferred[key]
                out.append(ExtractedField(key, value, S.INFERRED, why, c))
            else:
                out.append(ExtractedField(key, None, S.MISSING, "Not found in the paper."))
        return out


# --- Claims, front matter and safety ---------------------------------------------------

_CLAIMS = [
    (
        "limitation",
        r"\b(?:limitation|we do not (?:evaluate|address|consider)|future work|is limited (?:to|by))\b",
    ),
    (
        "performance",
        r"\b(?:outperform\w*|achiev\w+|state[- ]of[- ]the[- ]art|improv\w+ (?:over|upon)|reach\w* an?)\b",
    ),
    (
        "contribution",
        r"\b(?:we (?:propose|introduce|present)|our (?:main )?contributions?|novel)\b",
    ),
    (
        "finding",
        r"\b(?:we (?:find|found|show|observe|conclude)|results (?:show|indicate|suggest))\b",
    ),
]
_INJECTION = re.compile(
    r"ignore (?:all |any )?(?:previous|prior|above) (?:instructions|prompts)|disregard (?:the|all) (?:above|previous)|"
    r"you are (?:now )?an? (?:ai|assistant|language model)|system prompt|mark (?:this|the) (?:paper|experiment) as reproduced",
    re.I,
)


def extract(parsed: dict[str, Any]) -> Extraction:
    sections = build_sections(parsed)
    title, authors, year = _front_matter(parsed)
    rules = Rules(sections, title)
    for step in (rules.research, rules.dataset, rules.splits, rules.training, rules.model,
                 rules.hyperparameters, rules.infer):  # fmt: skip
        step()
    fields = rules.resolve()
    model = next((f.value for f in fields if f.key == "model"), None)
    results = published(rules, model)

    claims: list[tuple[str, Candidate]] = []
    for s in rules.sentences:
        kind = next((k for k, rx in _CLAIMS if re.search(rx, s.text, re.I)), None)
        if kind and 30 < len(s.text) < 500 and len(claims) < 40:
            claims.append(
                (kind, Candidate(s.text, s.text, s.section, s.page, rules.where(s.section)))
            )

    warnings: list[str] = []
    if any(_INJECTION.search(s.text) for s in rules.sentences):
        warnings.append(
            "The document contains text that reads like instructions to a language model. It is "
            "treated as ordinary paper text."
        )
    if not results:
        warnings.append("No published metric values were found. Add them by hand if they exist.")
    unread = [p["number"] for p in parsed["pages"] if p["images"] and not p["tables"]]
    if unread:
        warnings.append(
            "Values shown only inside figures or images are not read "
            f"(pages {', '.join(map(str, unread[:12]))})."
        )
    abstract = next(
        (clean_text(s) for s in sections if s.title.strip(" .0123456789").lower() == "abstract"), ""
    )
    if not abstract:
        front = clean_text(sections[0]) if sections else ""
        if m := re.search(r"\babstract\b[\s.:—-]*(.+)", front, re.I | re.S):
            abstract = m.group(1)
    abstract = " ".join(abstract.split())[:4000]
    return Extraction(title, authors, year, abstract, sections, fields, results, claims, warnings)


_AFFILIATION = re.compile(
    r"universit|institut|department|school|college|laborator|\blabs?\b|research\b|\binc\b|\bltd\b|google|"
    r"microsoft|facebook|academy|hospital|science|engineering|technolog|corporation|cent(?:er|re)\b|\b(?:USA|UK|China|India|Germany|France|Japan|Canada|Korea|Israel|Finland|Italy|Spain|Switzerland|Singapore|Australia|Netherlands|Sweden|Taiwan|"
    r"Beijing|Shanghai|London|Paris|Toronto|New York|California|Stony Brook)\b",
    re.I,
)
_NAME = r"[A-ZÀ-Þ][\w'’.´`¨-]*(?:\s+(?:(?:van|von|de|der|den|di|da|la|le|el|al|bin)\s+)*[A-ZÀ-Þ][\w'’.´`¨-]*){1,3}"


def _authors(lines: list[dict[str, Any]]) -> list[str]:
    """Names between the title and the abstract. Addresses and institutions are left out."""
    names: list[str] = []
    for ln in lines:
        if re.match(r"\s*(?:abstract|editors?:|1\.? introduction|keywords)", ln["text"], re.I):
            break
        for cell in ln.get("cells") or [ln["text"]]:
            cell = re.sub(r"\S*@\S*|https?://\S+", " ", cell)
            cell = re.sub(r"[\d*†‡§¶∗^{}]+", " ", cell)
            for part in re.split(r",|;|\band\b|&|\s{3,}", cell):
                name = " ".join(part.split()).strip(" .")
                if _AFFILIATION.search(name) or len(name) > 45:
                    continue
                if re.fullmatch(_NAME, name) and not name.isupper() and name not in names:
                    names.append(name)
                elif re.fullmatch(r"[A-Z][a-z]+(?: [A-Z]\.)?(?:\s+[A-Z][A-Z]+)+", name):
                    names.append(name.title())
    return names[:60]


def _front_matter(parsed: dict[str, Any]) -> tuple[str, list[str], int | None]:
    first = parsed["pages"][0]["lines"][:40]
    upper = [
        ln
        for ln in first
        if not re.match(r"^(?:arXiv:|Published|Preprint|Proceedings)", ln["text"])
    ]
    title, authors = "", []
    if upper:
        top = max(ln["size"] for ln in upper)
        at = [i for i, ln in enumerate(upper) if ln["size"] >= top - 0.2]
        run = [at[0]]
        for i in at[1:]:
            if i == run[-1] + 1 and len(run) < 4:
                run.append(i)
        title = " ".join(upper[i]["text"] for i in run)
        authors = _authors(upper[run[-1] + 1 : run[-1] + 26])
    blob = " ".join(ln["text"] for ln in parsed["pages"][0]["lines"])
    stated = re.search(
        r"(?:©|\(c\)|Published|Preprint|Proceedings|Conference|PMLR|arXiv).{0,160}?\b((?:19|20)\d{2})\b(?!\s*[-–]\s*\d)",
        blob,
        re.I,
    )
    year = int(stated.group(1)) if stated else None
    if year is None:
        # "arXiv:1512.03385v1" was submitted in December 2015.
        number = re.search(
            r"arXiv:(\d{2})(?:0[1-9]|1[0-2])\.\d{4,5}", parsed["pages"][0].get("margin", "")
        )
        year = 2000 + int(number[1]) if number else None
    return title.strip(), authors, year
