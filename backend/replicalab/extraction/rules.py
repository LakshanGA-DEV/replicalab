"""Deterministic, source-grounded extraction.

Each rule proposes candidates that carry the exact sentence or table row they came from.
A field with one distinct value is EXTRACTED, with several it is CONFLICTING, and with none
it is MISSING. Values worked out from another value are INFERRED and say how. Nothing is
filled in from general knowledge.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from replicalab.core.enums import EvidenceState as S
from replicalab.extraction.catalogue import FIELDS, HYPERPARAMETER_PREFIX
from replicalab.verification.metrics import METRICS

VERSION = "rules-1.1.0"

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
            if not text or re.fullmatch(r"\d{1,4}", text) or text in table_rows:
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
    return re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)


# --- Value patterns -------------------------------------------------------------------

_NUM = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
_SCI = r"(\d+(?:\.\d+)?(?:\s*[x×·]\s*10\s*\^?\s*[-−–]\s*\d+|e[-−–]?\d+)?|10\s*\^?\s*[-−–]\s*\d+)"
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
    ("cnn", r"convolutional neural networks?|CNNs?|ResNet-?\d*|VGG-?\d*|U-Net|EfficientNet"),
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
    ("weight_decay", r"weight decay" + _V.format(_SCI), "sci"),
    ("subsample", r"subsample" + _V.format(_NUM), "float"),
    ("hidden_layers", r"hidden layers? (?:of|with|sizes?(?: of)?)\s*(?P<v>\(?\d+(?:\s*(?:,|and|,\s*and)\s*\d+)*\)?)", "layers"),
]  # fmt: skip


def _number(text: str) -> float:
    text = text.replace(",", "").replace("−", "-").replace("–", "-").replace(" ", "")
    if m := re.fullmatch(r"(\d+(?:\.\d+)?)[x×·]10\^?-(\d+)", text):
        return float(m.group(1)) * 10 ** -int(m.group(2))
    if m := re.fullmatch(r"10\^?-(\d+)", text):
        return float(f"1e-{m.group(1)}")
    return float(text)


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
    def __init__(self, sections: list[Section]) -> None:
        self.sections = sections
        self.sentences = list(sentences(sections))
        self.found: dict[str, list[Candidate]] = {}
        self.inferred: dict[str, tuple[Any, str, Candidate]] = {}

    def where(self, index: int) -> str:
        s = self.sections[index]
        return s.title[:120]

    def add(self, key: str, value: Any, s: Sentence) -> None:
        self.found.setdefault(key, []).append(
            Candidate(value, s.text[:600], s.section, s.page, self.where(s.section))
        )

    def scan(self, key: str, pattern: str, convert: Any = None, flags: int = re.I) -> None:
        rx = re.compile(pattern, flags)
        for s in self.sentences:
            for m in rx.finditer(s.text):
                raw = m.groupdict().get("v") or (m.group(1) if m.groups() else m.group(0))
                value = convert(raw) if convert else raw.strip(" ,;:.")
                if value not in (None, "", []):
                    self.add(key, value, s)

    def first_sentence(self, key: str, pattern: str, where: str = "") -> None:
        """Keep the whole sentence as the value: the text is the finding."""
        rx = re.compile(pattern, re.I)
        for s in self.sentences:
            if where and not re.search(where, self.sections[s.section].title, re.I):
                continue
            if rx.search(s.text):
                self.add(key, s.text[:400], s)
                return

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

    def dataset(self) -> None:
        name = r"((?:[A-Z0-9][\w'’/.-]*)(?:\s+(?:[A-Z0-9][\w'’/.-]*|of|and|for)){0,5})"
        self.scan(
            "dataset_name",
            rf"\b(?:on|using|use|used|from|with|called)\s+the\s+(?:public(?:ly available)?\s+|synthetic\s+)?{name}\s+(?:data ?set|corpus|benchmark)\b",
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
                r"\b(CIFAR-?100?|MNIST|Fashion-MNIST|ImageNet|SST-2|IMDB|SQuAD|AG News|Iris|COCO)\b",
                None,
                0,
            )
        self.scan(
            "dataset_source",
            r"\b(?:obtained|downloaded|available|retrieved|taken|collected|sourced)\s+(?:\w+\s+)?(?:from|at)\s+(?:the\s+)?([^.;,()]{3,90}?(?:\.\w{2,4}[^\s;,()]*)?)(?=[.;,()]|\s+(?:and|which|that|on|in)\b|$)",
        )
        self.scan(
            "dataset_version",
            r"\b(?:version|release)\s+(v?\d+(?:\.\d+)*)\s+of\s+the\s+(?:\w+\s+){0,4}(?:data|corpus)|(?:data ?set|corpus)[^.]{0,40}?\((?:version\s+|v)(?P<v>\d+(?:\.\d+)*)\)",
        )
        to_int = lambda t: int(_number(t))

        def size(t: str) -> int | None:
            n = to_int(t)
            return n if n >= 20 else None  # "8 images" is a batch, not a dataset.

        unit = r"(?:samples|records|instances|examples|rows|observations|patients|images|sentences|reviews|data points|documents|participants|time steps|cases)"
        self.scan(
            "sample_count",
            rf"(?<!batch size )(?<!batches )(?<!batch )\b(?:contains?|consists? of|compris(?:es|ing)|includes?|has|have|with|of|total of|on|are)\s+(?:a total of\s+)?{_NUM}\s+(?:\w+\s+){{0,2}}{unit}\b",
            size,
        )
        self.scan(
            "feature_count",
            rf"\b{_NUM}\s+(?:\w+\s+){{0,2}}(?:features|attributes|predictors|variables|covariates)\b",
            to_int,
        )
        self.scan(
            "target",
            r"\b(?:target(?: variable| column)?|(?:outcome|response) variable|class label)\s*(?:is|was|,)?\s*(?:named|called)?\s*(?:the\s+)?[\"“'`]([\w -]{2,40})[\"”'`]",
        )
        self.first_sentence(
            "class_distribution",
            r"\bclass(?:es)?\b[^.]*\b(?:balanced|imbalanced|distribution|ratio)\b|\d+(?:\.\d+)?\s*%\s+(?:of\s+\w+\s+)?(?:are\s+|were\s+|is\s+)?positives?\b",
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
            r"(z-?score(?: normali[sz]ation| standardi[sz]ation)?|standardi[sz](?:ed|ation|ing)|min-?max (?:scal\w+|normali[sz]\w+)|zero mean and unit variance|(?:no|without) (?:feature )?(?:scaling|normali[sz]ation)|scaled to (?:the range )?\[0,\s*1\]|robust scal\w+)",
            self._scaling,
        )
        self.scan(
            "encoding",
            r"(one-?hot[- ]encod\w+|ordinal[- ]encod\w+|label[- ]encod\w+|dummy variables)",
            lambda t: "one-hot" if t.lower().startswith(("one", "dummy")) else "ordinal",
        )

    @staticmethod
    def _dataset_name(text: str) -> str | None:
        text = re.sub(r"\s+(?:of|and|for)$", "", text.strip(" ."))
        return None if text.lower() in {"the", "our", "this", "a", "training", "test"} else text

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

    def splits(self) -> None:
        pct = r"(\d{1,2}(?:\.\d+)?)\s*%"
        for s in self.sentences:
            # "93% accuracy on the test set" is a score, not a share of the data.
            score = r"(?:accuracy|precision|recall|scores?|AUC|F1|m?AP|errors?|improvement|loss)"
            percent = r"\d+(?:\.\d+)?\s*%"
            t = re.sub(
                rf"{score}\s*(?:rates?\s*)?(?:of|=|is|was|:)?\s*{percent}|{percent}\s+(?:[\w-]+\s+){{0,3}}?{score}",
                " ", s.text, flags=re.I,
            )  # fmt: skip
            if not re.search(r"split|train|test|validat|held[- ]out|partition", t, re.I):
                continue
            ratio = re.search(r"\b(\d{2})\s*[/:–-]\s*(\d{1,2})(?:\s*[/:–-]\s*(\d{1,2}))?\b", t)
            if ratio and re.search(r"split|partition|ratio", t, re.I):
                parts = [int(g) for g in ratio.groups() if g]
                if sum(parts) == 100:
                    self.add("train_fraction", parts[0] / 100, s)
                    if len(parts) == 3:
                        self.add("validation_fraction", parts[1] / 100, s)
                    self.add("test_fraction", parts[-1] / 100, s)
                    continue
            for key, word in (
                ("train_fraction", r"train(?:ing)?"),
                ("validation_fraction", r"validat\w+|development"),
                ("test_fraction", r"test(?:ing)?|held[- ]out|evaluation"),
            ):
                m = re.search(
                    rf"{pct}\s*(?:of (?:the )?(?:\w+\s){{0,2}})?(?:is |was |are |were )?(?:\w+\s){{0,2}}?(?:for|as|in(?:to)?|to)?\s*"
                    rf"(?:the |a )?(?:{word})\b", t, re.I
                ) or re.search(rf"\b(?:{word})\s*(?:set|split)?\s*(?:\(|of|:|=|contains)\s*{pct}", t, re.I)  # fmt: skip
                if m and 0 < float(m.group(1)) < 100:
                    self.add(key, round(float(m.group(1)) / 100, 6), s)
        self.scan("stratified", r"\b(stratif\w+)\b", lambda _: True)
        self.scan(
            "cross_validation",
            r"\b(\d{1,2}|two|three|five|ten)[- ]?fold\s+(?:\w+\s+)?cross[- ]?validat",
            lambda t: _WORDS.get(t.lower()) or int(t),
        )

    def training(self) -> None:
        self.scan(
            "optimizer",
            r"\b(AdamW|Adam|SGD|stochastic gradient descent|RMSprop|Adagrad|L-?BFGS)\b",
            lambda t: {"stochastic gradient descent": "SGD"}.get(t.lower(), t),
            0,
        )
        self.scan(
            "loss",
            r"\b((?:binary |categorical )?cross[- ]entropy|mean squared error loss|MSE loss|hinge loss|focal loss|L1 loss)\b",
            str.lower,
        )
        self.scan(
            "learning_rate",
            r"learning[- ]rate(?: of| was set to| set to| is| was| to|\s*=|\s*:)?\s*" + _SCI,
            _number,
        )
        self.scan(
            "lr_scheduler",
            r"\b(cosine (?:annealing|decay|schedule)|step decay|exponential decay|linear warm-?up|warm-?up|reduce(?:d)? on plateau)\b",
            str.lower,
        )
        self.scan(
            "batch_size",
            r"(?:mini-?)?batch(?:es)?(?:[- ]size)?(?: of(?: size)?| was set to| set to| is| was| to|\s*=|\s*:)\s*(\d+)",
            int,
        )
        self.scan(
            "epochs",
            r"(?<!patience of )(?<!patience )\b(\d+)\s+(?:training\s+)?epochs\b|epochs\s*(?:=|:)\s*(?P<v>\d+)",
            int,
        )
        self.scan(
            "early_stopping",
            r"\b(early stopping(?: with (?:a )?patience (?:of )?\d+(?: epochs)?)?)",
            str.lower,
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
            r"\b(?:over|across|repeated|averaged? (?:over|across)|mean of)\s+(\d+|two|three|five|ten)\s+(?:independent\s+|different\s+|random\s+)*(?:runs|times|seeds|repetitions|trials)\b",
            lambda t: _WORDS.get(t.lower()) or int(t),
        )

    def model(self) -> None:
        """The proposed model is the one tied to a first-person verb, else the most used."""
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
        if strong:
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

    def hyperparameters(self) -> None:
        for name, pattern, kind in HYPERPARAMETERS:
            self.scan(HYPERPARAMETER_PREFIX + name, pattern, lambda t, k=kind: _coerce(t, k))
        known = {n: k for n, _, k in HYPERPARAMETERS}
        aliases = {
            "number of trees": "n_estimators", "trees": "n_estimators", "maximum depth": "max_depth",
            "max depth": "max_depth", "regularization c": "C", "hidden layers": "hidden_layers",
            "neighbours": "n_neighbors", "neighbors": "n_neighbors",
        }  # fmt: skip
        plain: dict[str, tuple[str, Callable[[str], Any]]] = {"learning rate": ("learning_rate", _number), "batch size": ("batch_size", int),
                 "epochs": ("epochs", int), "optimizer": ("optimizer", str)}  # fmt: skip
        for i, s in enumerate(self.sections):
            if s.kind != "table" or not re.search(r"param|config|setting", s.title, re.I):
                continue
            for row in s.rows:
                cells = [c for c in row if c]
                if len(cells) < 2:
                    continue
                label, raw = cells[0].strip().lower(), cells[1].strip()
                sentence = Sentence(" | ".join(cells), i, s.page_start)
                name = aliases.get(label, label.replace(" ", "_") if label != "c" else "C")
                try:
                    if label in plain:
                        key, conv = plain[label]
                        self.add(key, conv(raw), sentence)
                    elif name in known:
                        self.add(HYPERPARAMETER_PREFIX + name, _coerce(raw, known[name]), sentence)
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

    def resolve(self) -> list[ExtractedField]:
        out: list[ExtractedField] = []
        hp = sorted(k for k in self.found if k.startswith(HYPERPARAMETER_PREFIX))
        for key in [f.key for f in FIELDS] + hp:
            found = self.found.get(key, [])
            distinct: dict[str, Candidate] = {}
            for c in found:
                distinct.setdefault(str(c.value).lower(), c)
            if len(distinct) == 1:
                out.append(ExtractedField(key, found[0].value, S.EXTRACTED, evidence=found[0]))
            elif len(distinct) > 1:
                options = list(distinct.values())
                same_place = len({c.quote for c in options}) == 1
                state = S.AMBIGUOUS if same_place else S.CONFLICTING
                listed = ", ".join(str(c.value) for c in options[:5])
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


# --- Published results ----------------------------------------------------------------

_METRIC_NAMES: list[tuple[str, str]] = [
    ("balanced_accuracy", r"balanced acc(?:uracy)?\.?"),
    ("accuracy", r"(?:test |classification |top-1 )?acc(?:uracy)?\.?"),
    *[
        (f"{base}_{avg}", rf"(?:{avg}[- ](?:averaged? )?(?:{names})|(?:{names})[- ]?\(?{avg}\)?)")
        for base, names in (("f1", r"F1(?:[- ]?(?:score|measure))?"), ("precision", "precision"), ("recall", "recall"))
        for avg in ("macro", "micro", "weighted")
    ],
    ("f1", r"F1(?:[- ]?(?:score|measure))?|F[- ]measure|F-?score"),
    ("precision", r"prec(?:ision)?\.?"),
    ("recall", r"rec(?:all)?\.?|sensitivity"),
    ("pr_auc", r"PR[- ]?AUC|AUPRC|average precision"),
    ("roc_auc", r"(?:ROC[- ]?AUC|AUC[- ]?ROC|AUROC|AUC)"),
    ("log_loss", r"log[- ]loss"),
    ("mcc", r"MCC|Matthews correlation(?: coefficient)?"),
    ("rmse", r"RMSE"),
    ("mse", r"MSE"),
    ("mae", r"MAE"),
    ("r2", r"R\^?2|R²"),
]  # fmt: skip
_VALUE = re.compile(
    r"^\*{0,2}\s*(-?\d*\.?\d+)\s*(%)?\s*(?:(?:±|\+/-|\\pm)\s*(\d*\.?\d+)\s*%?|\((\d*\.?\d+)\))?\s*(%)?\s*\*{0,2}$"
)


def metric_key(header: str) -> str | None:
    text = re.sub(r"[↑↓*]|\((?:%|↑|↓)\)|%", "", header).strip()
    for key, rx in _METRIC_NAMES:
        if re.fullmatch(rf"(?:{rx})", text, re.I):
            return key
    return None


def to_scale(
    metric: str, value: float, percent: bool, siblings: Iterable[float] = ()
) -> tuple[float, bool]:
    """Bring a bounded metric to 0..1. Returns the value and whether it was a percentage."""
    spec = METRICS.get(metric) or METRICS.get(f"{metric}_binary")
    if spec is None or not spec.is_fraction:
        return value, False
    if percent or abs(value) > 1 or any(abs(v) > 1 for v in siblings):
        return round(value / 100, 10), True
    return value, False


def _spread_kind(text: str) -> str:
    if re.search(r"standard deviation|\bstd\b|± ?s\.?d", text, re.I):
        return "standard deviation"
    if re.search(r"standard error", text, re.I):
        return "standard error"
    return (
        "95% confidence interval"
        if re.search(r"confidence interval", text, re.I)
        else "unspecified"
    )


def published_results(rules: Rules, model: str | None) -> list[ExtractedResult]:
    results: list[ExtractedResult] = []
    for i, s in enumerate(rules.sections):
        if s.kind != "table" or len(s.rows) < 2:
            continue
        header_at = next(
            (
                r
                for r, row in enumerate(s.rows[:3])
                if any(metric_key(c) for c in row) and not any(_VALUE.match(c) for c in row)
            ),
            None,
        )
        if header_at is not None:
            columns = {j: k for j, c in enumerate(s.rows[header_at]) if (k := metric_key(c))}
            headers = s.rows[header_at]
            body = s.rows[header_at + 1 :]
            cells = [
                (row, j, k, " ".join(c for n, c in enumerate(row) if n not in columns and c))
                for row in body
                for j, k in columns.items()
                if j < len(row)
            ]
        else:  # Metrics as rows: "Accuracy | 0.93"
            headers = s.rows[0]
            cells = [
                (row, j, k, headers[j] if j < len(headers) else "")
                for row in s.rows
                if row and (k := metric_key(row[0]))
                for j in range(1, len(row))
            ]
        by_column: dict[tuple[int, str], list[float]] = {}
        for row, j, k, _ in cells:
            if m := _VALUE.match(row[j]):
                by_column.setdefault((j, k), []).append(float(m.group(1)))
        caption_percent = bool(re.search(r"\(%\)|in percent|percentages?", s.title, re.I))
        for row, j, k, label in cells:
            m = _VALUE.match(row[j])
            if not m:
                continue
            head = headers[j] if header_at is not None and j < len(headers) else ""
            percent = bool(m.group(2) or m.group(5)) or "%" in head or caption_percent
            value, scaled = to_scale(k, float(m.group(1)), percent, by_column[(j, k)])
            spread = m.group(3) or m.group(4)
            quote = " | ".join(c for c in row if c)
            c = Candidate(value, quote, i, s.page_start, s.title[:120])
            results.append(
                ExtractedResult(
                    k, value, row[j].strip(), c,
                    spread=round(float(spread) / (100 if scaled else 1), 10) if spread else None,
                    spread_kind=_spread_kind(s.title + " " + _near(rules, s.title)) if spread else "",
                    model=label, split="test" if re.search(r"\btest\b", s.title, re.I) else "",
                )
            )  # fmt: skip
    if not results:
        results = _from_prose(rules)
    _qualify(rules, results)
    _choose_primary(results, model)
    return results


def _near(rules: Rules, title: str) -> str:
    label = re.match(r"(Table\s*\w+)", title, re.I)
    if not label:
        return ""
    return " ".join(
        s.text for s in rules.sentences if re.search(rf"\b{label.group(1)}\b", s.text, re.I)
    )


def _from_prose(rules: Rules) -> list[ExtractedResult]:
    out: list[ExtractedResult] = []
    seen: set[tuple[str, float]] = set()
    verb = (
        r"\b(?:achiev|obtain|reach|report|attain|yield|result|perform|score|accuracy (?:is|was|of))"
    )
    for s in rules.sentences:
        if not re.search(verb, s.text, re.I) or re.search(
            r"\bprior work|previous(?:ly)?\b", s.text, re.I
        ):
            continue
        for key, rx in _METRIC_NAMES:
            for m in re.finditer(
                rf"\b(?:{rx})(?![\w])\s*(?:score\s*)?(?:of|is|was|=|:|reached|reaches)\s*(\d*\.?\d+)\s*(%)?"
                rf"(?:\s*±\s*(\d*\.?\d+))?", s.text, re.I
            ):  # fmt: skip
                before = s.text[max(0, m.start() - 12) : m.start()].lower()
                if key in {"f1", "precision", "recall"} and re.search(
                    r"(macro|micro|weighted)[- ]$", before
                ):
                    continue
                value, scaled = to_scale(key, float(m.group(1)), bool(m.group(2)))
                if (key, value) in seen:
                    continue
                seen.add((key, value))
                c = Candidate(value, s.text[:600], s.section, s.page, rules.where(s.section))
                spread = float(m.group(3)) / (100 if scaled else 1) if m.group(3) else None
                out.append(
                    ExtractedResult(
                        key, value, m.group(1) + (m.group(2) or ""), c, spread=spread,
                        spread_kind=_spread_kind(s.text) if spread is not None else "",
                    )
                )  # fmt: skip
    return out


def _qualify(rules: Rules, results: list[ExtractedResult]) -> None:
    """Attach the averaging the paper states elsewhere, or say that it is not stated."""
    for r in results:
        if r.metric not in {"f1", "precision", "recall"}:
            continue
        name = {"f1": r"F1"}.get(r.metric, r.metric)
        stated = {
            a.lower()
            for s in rules.sentences
            for a in re.findall(rf"\b(macro|micro|weighted)\b[^.]{{0,40}}\b{name}", s.text, re.I)
            + re.findall(rf"\b{name}[^.]{{0,60}}\b(macro|micro|weighted)\b", s.text, re.I)
        }
        if len(stated) == 1:
            r.metric = f"{r.metric}_{stated.pop()}"
        else:
            r.ambiguity = (
                "The paper does not say how this metric is averaged (positive class, macro, "
                "micro or weighted)."
            )


def _choose_primary(results: list[ExtractedResult], model: str | None) -> None:
    if not results:
        return
    pattern = dict(MODELS).get(model or "")
    mine = [r for r in results if pattern and re.search(rf"\b(?:{pattern})", r.model, re.I)]
    ours = [r for r in results if re.search(r"\b(?:ours|proposed)\b", r.model, re.I)]
    labels = {r.model for r in results}
    chosen = ours or mine or (results if len(labels) == 1 else [])
    if len({r.model for r in chosen}) > 1:
        chosen = [r for r in chosen if r.model == chosen[0].model]
    for r in chosen:
        r.is_primary = True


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
    rules = Rules(sections)
    for step in (rules.research, rules.dataset, rules.splits, rules.training, rules.model,
                 rules.hyperparameters, rules.infer):  # fmt: skip
        step()
    fields = rules.resolve()
    model = next((f.value for f in fields if f.key == "model"), None)
    results = published_results(rules, model)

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
    title, authors, year = _front_matter(parsed)
    abstract = next(
        (clean_text(s) for s in sections if s.title.strip(" .0123456789").lower() == "abstract"), ""
    )
    if not abstract:
        front = clean_text(sections[0]) if sections else ""
        if m := re.search(r"\babstract\b[\s.:—-]*(.+)", front, re.I | re.S):
            abstract = m.group(1)
    abstract = " ".join(abstract.split())[:4000]
    return Extraction(title, authors, year, abstract, sections, fields, results, claims, warnings)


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
        for ln in upper[run[-1] + 1 : run[-1] + 4]:
            text = ", ".join(ln.get("cells") or [ln["text"]])
            text = re.sub(r"[\d*†‡§¶∗]+", "", text).strip(" ,")
            if re.search(
                r"@|abstract|universit|institute|department|laborator|research\b|\binc\b",
                text,
                re.I,
            ):
                break
            names = [n.strip() for n in re.split(r",| and |&", text) if n.strip()]
            if names and all(re.fullmatch(r"(?:[A-ZÀ-Þ][\w'’.-]*\s*){2,5}", n) for n in names):
                authors += names
    blob = " ".join(ln["text"] for ln in parsed["pages"][0]["lines"])
    stated = re.search(
        r"(?:©|\(c\)|Published|Preprint|Proceedings|arXiv)[^.]{0,60}?\b((?:19|20)\d{2})\b",
        blob,
        re.I,
    )
    year = int(stated.group(1)) if stated else None
    return title.strip(), authors, year
