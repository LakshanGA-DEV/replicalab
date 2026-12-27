"""Tables without cell borders, read from the positions of the words.

Most papers draw only a few horizontal rules, so columns have to be found from the white space.
Every table is tied to its caption. Text that merely looks like a table, such as the axis labels
of a chart, has no caption and is left out.
"""

from __future__ import annotations

import re
from collections import Counter
from statistics import median
from typing import Any

Word = dict[str, Any]
Row = list[Word]

CAPTION = re.compile(r"^(?:Table|Tab\.)\s*([A-Z]?\d+|[IVX]+)\b", re.I)
OTHER_CAPTION = re.compile(r"^(?:Figure|Fig\.|Algorithm|Listing)\s*[A-Z]?\d+(?!-?[a-z])", re.I)
_NUMBER = r"[-+−–]?(?:\d+(?:[.,]\d+)*|\.\d+)"
# One reported value: 0.93, 93.1%, 0.93 ± 0.01, 0.93 (0.01), 0.93 (0.91-0.95), 0.93 [0.91, 0.95]
VALUE = re.compile(
    rf"^[*†‡∗•\s]*{_NUMBER}\s*[%kKM]?\s*(?:(?:±|\+/-|\\pm)\s*{_NUMBER}\s*%?)?"
    rf"\s*(?:[(\[]\s*(?:±\s*)?{_NUMBER}\s*%?(?:\s*(?:[-–−,;]|to)\s*{_NUMBER}\s*%?)?\s*[)\]])?\s*%?[*†‡∗•\s]*$"
)
_CHANGE = re.compile(rf"\(\s*[↓↑▲▼+−–-]\s*{_NUMBER}\s*%?\s*\)")
# "92.70 / 95.10 / 97.50": one cell with a value for each of several methods or metrics.
SEVERAL = re.compile(rf"^\s*{_NUMBER}\s*%?(?:\s*/\s*{_NUMBER}\s*%?)+\s*$")
SOME = 1.2  # Strength from which rows count as a table: two rows with words, three without.
_EMPTY = {"-", "–", "—", "−", "n/a", "N/A", "NA", "✗", "✓", "x", "X"}


def is_value(text: str) -> bool:
    return bool(VALUE.match(text) or SEVERAL.match(text))


def text_of(words: Row) -> str:
    return " ".join(w["text"] for w in words)


def _unbroken(text: str) -> str:
    """Undo hyphenation at line ends."""
    return re.sub(r"(?<=[a-z])- (?=[a-z])|(?<=[A-Z])- (?=[A-Z])", "", text)


def _size(words: Row) -> float:
    return float(
        Counter(round(w["size"], 1) for w in words for _ in w["text"]).most_common(1)[0][0]
    )


def _largest(words: Row) -> float:
    return max(float(w["size"]) for w in words)


def _phrases(row: Row, gap: float) -> list[Row]:
    """Words of one row, separated where the white space is wider than `gap`."""
    out = [[row[0]]]
    for prev, w in zip(row, row[1:], strict=False):
        if w["x0"] - prev["x1"] > gap:
            out.append([])
        out[-1].append(w)
    return out


def _is_prose(row: Row, width: float) -> bool:
    size = _size(row)
    if len(row) < 5 or len(_phrases(row, 1.4 * size)) > 1:
        return False
    # "(↓ 17.5%)" beside a value is a value as well.
    numbers = sum(is_value(w["text"].strip("()")) or w["text"] in {"(", ")", "↓", "↑"} for w in row)
    return row[-1]["x1"] - row[0]["x0"] > 0.6 * width and numbers <= 0.3 * len(row)


def _region(caption: Row, page_width: float, two_columns: bool) -> tuple[float, float]:
    middle = page_width / 2
    if two_columns and caption[-1]["x1"] <= middle + 6:
        return 0.0, middle
    if two_columns and caption[0]["x0"] >= middle - 6:
        return middle, page_width
    return 0.0, page_width


def _text_beside(row: Row, middle: float) -> bool:
    """Whether a row across the page is really two columns of running text."""
    halves = ([w for w in row if w["x1"] <= middle], [w for w in row if w["x0"] >= middle])
    if len(halves[0]) + len(halves[1]) < len(row):
        return False
    # A normal space at the middle of the page is not a gap between columns.
    if all(halves) and halves[1][0]["x0"] - halves[0][-1]["x1"] < 6.0:
        return False
    if not any(h and _is_prose(h, middle * 0.85) for h in halves):
        return False
    # The numbers along the axis of a chart beside the text are set in smaller type.
    body = max(_size(h) for h in halves if h)
    return all(
        not h
        or (
            len(_phrases(h, 1.4 * _size(h))) == 1
            and (not is_value(text_of(h)) or _size(h) < 0.85 * body)
        )
        for h in halves
    )


def _collect(
    rows: list[Row],
    start: int,
    step: int,
    width: float,
    edge: float,
    middle: float,
    captions: set[int],
) -> list[Row]:
    """The rows next to a caption, up to the first paragraph, caption or wide gap."""
    out: list[Row] = []
    i = start
    while 0 <= i < len(rows) and len(out) < 80:
        row = rows[i]
        size = _size(row)
        top, bottom = min(w["top"] for w in row), max(w["bottom"] for w in row)
        gap = top - edge if step > 0 else edge - bottom
        if gap > (6.0 if not out else 3.2) * size:
            break
        if i in captions or _is_prose(row, width):
            break
        # The axis labels of a chart next to the table are set in much smaller type.
        if len(out) > 3 and len(row) > 1 and _largest(row) < 0.75 * median(map(_largest, out)):
            break
        if _strength(out) >= SOME and _text_at_a_chart(row):
            break
        # One such line can still be a heading. Two in a row are the text around the table.
        if middle and _strength(out) >= SOME and _text_beside(row, middle):
            after = i + step
            if not 0 <= after < len(rows) or _text_beside(rows[after], middle):
                break
        out.append(row)
        edge = bottom if step > 0 else top
        i += step
    return out if step > 0 else out[::-1]


def _is_fragment(phrase: Row) -> bool:
    """A piece of a sentence, such as "compute it to measure the intensity. We can"."""
    plain = sum(bool(re.fullmatch(r"[a-z]+[,.;:-]?", w["text"])) for w in phrase)
    return len(phrase) >= 4 and plain >= 0.6 * len(phrase)


def _text_at_a_chart(row: Row) -> bool:
    """Running text on the left and the numbers of an axis, in smaller type, on the right."""
    phrases = _phrases(row, 0.9 * _size(row))
    numbers = [p for p in phrases if is_value(text_of(p))]
    words = [p for p in phrases if _is_fragment(p)]
    return bool(words and numbers) and _largest([w for p in numbers for w in p]) < 0.9 * _size(
        words[0]
    )


def _strength(rows: list[Row]) -> float:
    """How much some rows look like a table. Rows without any word can also be the axis of a chart."""
    total = 0.0
    for r in rows:
        if _text_at_a_chart(r):
            continue
        if len(_phrases(r, 0.9 * _size(r))) >= 2 and any(is_value(w["text"]) for w in r):
            total += 1 if any(re.search(r"[^\W\d_]", w["text"]) for w in r) else 0.4
    return total


def _columns(rows: list[Row], gap: float) -> list[tuple[float, float]]:
    """Horizontal ranges that are covered by text in at least one of the rows."""
    spans = sorted((w["x0"], w["x1"]) for r in rows for w in r)
    merged: list[list[float]] = []
    for a, b in spans:
        if merged and a - merged[-1][1] < gap:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def _place(row: Row, columns: list[tuple[float, float]]) -> list[str]:
    cells: list[list[str]] = [[] for _ in columns]
    for w in row:
        c = (w["x0"] + w["x1"]) / 2
        j = min(range(len(columns)), key=lambda k: max(columns[k][0] - c, c - columns[k][1], 0.0))
        cells[j].append(w["text"])
    return [" ".join(c) for c in cells]


def _joined(cell: str) -> bool:
    """Two values in one cell mean that two columns were taken for one."""
    parts = re.split(r"\s+", re.sub(r"\s*±\s*", "±", re.sub(r"\s*[(\[][^)\]]*[)\]]", "", cell)))
    return len(parts) >= 2 and all(is_value(p) or p in _EMPTY for p in parts)


def _spread(cells: list[str], columns: list[tuple[float, float]], order: list[int],
            headings: list[tuple[float, float, str, bool]]) -> None:  # fmt: skip
    """Give a heading to the columns it is centred over. "words" over one column stays there."""
    wide: dict[int, tuple[float, str]] = {}
    for a, b, text, _ in headings:
        centre = (a + b) / 2
        best: list[int] = []
        for i in range(len(order)):
            for k in range(i + 1, len(order) + 1):
                run = order[i:k]
                if any(cells[j] and cells[j] != text for j in run):
                    break
                x0, x1 = columns[run[0]][0], columns[run[-1]][1]
                off = abs((x0 + x1) / 2 - centre)
                if off <= 0.12 * (x1 - x0) and x0 <= centre <= x1 and len(run) > len(best):
                    best = run
        for j in best:
            distance = abs(sum(columns[j]) / 2 - centre)
            if j not in wide or distance < wide[j][0]:
                wide[j] = (distance, text)
    for j, (_, text) in wide.items():
        cells[j] = cells[j] or text


def _header(last: bool, row: Row, columns: list[tuple[float, float]], rules: list[tuple[float, float, float]],
            values: set[int]) -> list[str]:  # fmt: skip
    """The heading of each column. A heading over several columns belongs to all of them."""
    cells = [""] * len(columns)
    bottom = max(w["bottom"] for w in row)
    phrases = _phrases(row, 0.75 * _size(row))
    spans = []
    for p in phrases:
        x0, x1 = p[0]["x0"], p[-1]["x1"]
        under = [
            (a, b) for a, b, y in rules
            if -2 <= y - bottom <= 9 and a <= x0 + 2 and b >= x1 - 2
        ]  # fmt: skip
        # A rule under the heading shows its width, unless the rule spans the whole table.
        narrow = [
            s for s in under
            if s[1] - s[0] < 0.9 * (columns[-1][1] - columns[0][0])
            and not any(q is not p and q[0]["x0"] < s[1] and q[-1]["x1"] > s[0] for q in phrases)
        ]  # fmt: skip
        a, b = min(narrow, key=lambda s: s[1] - s[0]) if narrow else (x0, x1)
        spans.append((a, b, text_of(p), bool(narrow)))
    for j, (c0, c1) in enumerate(columns):
        own = [
            t for a, b, t, wide in spans
            if min(b, c1) - max(a, c0) > (0.5 if wide else 0.15) * min(b - a, c1 - c0)
        ]  # fmt: skip
        cells[j] = " ".join(own)
    # Without rules a centred heading covers only the middle one of its columns.
    # The row right above the numbers has no such headings.
    if not last and not any(s[3] for s in spans):
        left = min(columns[j][0] for j in values)
        used = [s for s in spans if (s[0] + s[1]) / 2 >= left]
        _spread(cells, columns, list(range(min(values), max(values) + 1)), used)
    return cells


def _fill_labels(
    rows: list[list[str]], tops: list[float], values: set[int], lines: list[float]
) -> None:
    """Give each row the label that a merged cell shows only once.

    `lines` are the heights of the rules across the table. A label never crosses one of them.
    """
    band = [sum(y < t + 2 for y in lines) for t in tops]
    for j in range(len(rows[0])):
        if j in values:
            continue
        filled = [i for i, r in enumerate(rows) if r[j]]
        if not filled or len(filled) > 0.6 * len(rows) or (len(filled) < 2 and len(rows) > 12):
            continue
        top_aligned = filled[0] == 0
        original = {i: rows[i][j] for i in filled}
        ruled = len({band[i] for i in filled}) > 1
        for i, r in enumerate(rows):
            if r[j] or not any(r[v] for v in values):
                continue
            own = [f for f in filled if band[f] == band[i]]
            if ruled and len(own) == 1:
                source = own[0]
            elif ruled and not own:
                continue
            elif top_aligned:
                source = max((f for f in filled if f <= i), default=filled[0])
            else:
                source = min(filled, key=lambda f: abs(tops[f] - tops[i]))
            r[j] = original[source]
        for i in filled:
            if not any(rows[i][v] for v in values):
                rows[i][j] = ""  # A line of its own, now that the rows beside it have the label.


def _label_groups(cells: list[list[str]], values: set[int]) -> list[list[str]]:
    """A line such as "CIFAR-100" between the rows tells apart rows with the same label."""
    column = next((j for j in range(len(cells[0])) if j not in values), None)
    if column is None:
        return cells
    group, seen = "", []
    for r in cells:
        filled = [c for c in r if c]
        if not any(is_value(r[j]) or r[j] in _EMPTY for j in values if r[j]):
            if filled and not any(map(is_value, filled)):
                group = " ".join(filled)
        elif r[column]:
            seen.append((group, r))
    per_label: dict[str, set[str]] = {}
    for g, r in seen:
        per_label.setdefault(r[column], set()).add(g)
    if any(len(g) > 1 for g in per_label.values()):
        for g, r in seen:
            r[column] = f"{g}, {r[column]}" if g else r[column]
    return cells


def _blocks(rows: list[Row]) -> list[list[Row]]:
    """Cut a table where its heading is repeated for the next group of columns."""
    texts = [text_of(r) for r in rows]
    plain = [not any(is_value(w["text"]) for w in r) for r in rows]
    first = next((i for i, p in enumerate(plain) if not p), len(rows))
    cuts = []
    for j in range(first + 1, len(rows)):
        if plain[j] and len(rows[j]) > 1 and texts[j] in texts[:first]:
            start = j
            while start > first and plain[start - 1]:
                start -= 1
            cuts.append(start)
    edges = [0, *sorted(set(cuts)), len(rows)]
    blocks = [rows[a:b] for a, b in zip(edges, edges[1:], strict=False)]
    return blocks if all(_strength(b) >= SOME for b in blocks) else [rows]


def _continues(row: list[str], body: list[list[str]], values: set[int]) -> bool:
    """Whether a row above the body holds numbers like those below it, and no heading."""
    filled = [j for j in values if row[j]]
    if not filled or len(filled) < 0.6 * len(values):
        return False
    decimals = 0
    for j in filled:
        below = [r[j] for r in body if is_value(r[j])]
        if below and row[j].endswith("%") and all(c.endswith("%") for c in below):
            continue  # "90%" above "95%" and "97%" is a setting of the row.
        places = Counter(len(c.partition(".")[2].split()[0]) if "." in c else 0 for c in below)
        mine = re.fullmatch(r"\d*\.(\d+)", row[j])
        if (
            not below
            or mine is None
            or len(mine[1]) < 2
            or places.most_common(1)[0][0] != len(mine[1])
        ):
            return False
        decimals += 1
    return decimals > 0


def _around(middles: list[float], tops: list[float]) -> list[int]:
    """Where the rows of each label begin, if every label stands at the middle of its rows."""
    best: dict[int, tuple[float, list[int]]] = {0: (0.0, [])}  # Rows used: how far off, starts
    for k, middle in enumerate(middles, 1):
        following: dict[int, tuple[float, list[int]]] = {}
        for start, (off, starts) in best.items():
            for end in range(start + 1, len(tops) - (len(middles) - k) + 1):
                total = off + ((tops[start] + tops[end - 1]) / 2 - middle) ** 2
                if end not in following or total < following[end][0]:
                    following[end] = (total, [*starts, start])
        best = following
    return best[len(tops)][1]


def _grid(
    rows: list[Row], rules: list[tuple[float, float, float]], upwards: list[dict[str, Any]] | None = None
) -> list[list[str]] | None:  # fmt: skip
    size = median(_size(r) for r in rows)
    body = [r for r in rows if sum(is_value(w["text"]) for w in r) >= 1 and len(r) >= 2]
    if len(body) < 1:
        return None
    # Rows that are mostly numbers define the columns. Headings may span several of them.
    counts = [len(_phrases(r, 0.75 * size)) for r in body]
    usual = Counter(counts).most_common(1)[0][0] if counts else 0
    enough = max(2, usual - max(1, usual // 4))
    dense = [r for r, n in zip(body, counts, strict=True) if n >= enough]
    if not dense:
        return None
    # "positional embedding instead of sinusoids" written across the columns of numbers hides them.
    numbers_at = [[p for p in _phrases(r, 0.75 * size) if is_value(text_of(p))] for r in dense]
    across: set[int] = set()
    for p in (p for r in dense for p in _phrases(r, 0.75 * size)):
        left, right = p[0]["x0"], p[-1]["x1"]
        if len(p) >= 3 and not is_value(text_of(p)) and any(
            sum(q[0]["x0"] >= left and q[-1]["x1"] <= right for q in row) >= 2 for row in numbers_at
        ):  # fmt: skip
            across |= {id(w) for w in p}
    if across:
        dense = [left_over for r in dense if (left_over := [w for w in r if id(w) not in across])]
    for gap in (0.62 * size, 0.4 * size, 0.28 * size):
        columns = _columns(dense, gap)
        placed = [_place(r, columns) for r in dense]
        if not any(
            sum(_joined(r[j]) for r in placed) > 0.5 * sum(bool(r[j]) for r in placed)
            for j in range(len(columns))
        ):
            break
    if len(columns) < 2 or len(columns) > 40:
        return None
    share = [[r[j] for r in placed if r[j] and r[j] not in _EMPTY] for j in range(len(columns))]
    values = {j for j, c in enumerate(share) if c and sum(map(is_value, c)) >= 0.6 * len(c)}
    if not values:
        return None
    cells = [_place(r, columns) for r in rows]

    labels = [j for j in range(len(columns)) if j not in values]
    numbers = [sum(is_value(r[j]) for j in values) for r in cells]
    if labels:
        body_rows = [
            i for i, r in enumerate(cells)
            if numbers[i] and any(r[j] and not is_value(r[j]) for j in labels)
        ]  # fmt: skip
        # "λ | 0.1 | 0.2 | 0.5" above the results names the columns.
        if len(body_rows) > 1:
            name = " ".join(cells[body_rows[0]][j] for j in labels).strip()
            plain = all(re.fullmatch(_NUMBER, c) for j in values if (c := cells[body_rows[0]][j]))
            if (plain and re.fullmatch(r"[^\W\d_]\w?\s*=?|#\s?\w+", name)) or (
                re.search(r"[^\W\d_]{2}", name)
                and all(
                    re.fullmatch(r"\d+(?:\.\d+)?\s?[kKM]", c)
                    for j in values
                    if (c := cells[body_rows[0]][j])
                )
                and not any(re.search(r"[kKM]", cells[i][j]) for i in body_rows[1:] for j in values)
            ):
                body_rows.pop(0)
    else:
        body_rows = [i for i, n in enumerate(numbers) if n >= 0.7 * max(numbers)]
    if not body_rows:
        body_rows = [i for i, n in enumerate(numbers) if n]
    # "Training words | 24M | 49M" above rows of numbers without a unit names the columns too.
    if len(body_rows) > 1:
        sizes, below = cells[body_rows[0]], [cells[i] for i in body_rows[1:]]
        unit = [j for j in values if re.fullmatch(r"\d+(?:\.\d+)?\s?[kKM]", sizes[j])]
        name = " ".join(c for c in sizes if not is_value(c))
        if (
            len(unit) >= 2 and len(unit) == sum(map(is_value, sizes))
            and re.search(r"[^\W\d_]{2}", name)
            and not any(re.search(r"[kKM]", r[j]) for r in below for j in unit)
        ):  # fmt: skip
            body_rows.pop(0)
    first = body_rows[0] if body_rows else 0
    # The first row of a group can lack its merged label: "90% | 0.735" above "1% | 95% | 0.725".
    while first > 0 and _continues(cells[first - 1], [cells[i] for i in body_rows], values):
        first -= 1
        body_rows.insert(0, first)
    # The end of a paragraph above the table is not a heading.
    drop = 0
    for i in range(first):
        text = text_of(rows[i])
        alone = len(_phrases(rows[i], 1.4 * size)) == 1
        words = len(rows[i])
        if alone and (
            (words >= 4 and text.endswith((".", ":"))) or (words >= 5 and text[:1].islower())
        ):
            drop = i + 1
    rows, cells, first = rows[drop:], cells[drop:], first - drop
    # A merged label that is centred next to its rows can stand above the first of them.
    heads = [_header(i == first - 1, r, columns, rules, values) for i, r in enumerate(rows[:first])]
    # The row right above the numbers has one heading for each column, however close they stand.
    if heads and all(cells[first - 1][j] for j in values):
        heads[-1] = cells[first - 1]
    last = heads.pop() if heads and not any(heads[-1][j] for j in values) else None
    header = [" ".join(dict.fromkeys(h[j] for h in heads if h[j])) for j in range(len(columns))]
    start = first - 1 if last else first
    filled_in, tops = cells[start:], [r[0]["top"] for r in rows[start:]]
    width = columns[-1][1] - columns[0][0]
    lines = [
        y for a, b, y in rules if b - a > 0.8 * width and a < columns[0][1] and b > columns[-1][0]
    ]
    beside = [
        u for u in upwards or []
        if u["x1"] <= min(columns[j][0] for j in values) and u["x0"] >= columns[0][0] - 40
        and tops[0] - 4 <= (u["top"] + u["bottom"]) / 2 <= tops[-1] + 12
    ]  # fmt: skip
    numbered = [i for i, r in enumerate(filled_in) if any(is_value(r[j]) for j in values)]
    if len(beside) > 1 and len(numbered) > len(beside):
        header = ["", *header]
        filled_in = [["", *r] for r in filled_in]
        values = {j + 1 for j in values}
        beside.sort(key=lambda u: u["top"])
        middles = [(u["top"] + u["bottom"]) / 2 - 4 for u in beside]
        band = lambda at: sum(y < at + 2 for y in lines)
        if len(set(map(band, middles))) == len(beside):
            # Lines across the table part the groups, whether or not every row holds a number.
            names = {band(m): u["text"] for m, u in zip(middles, beside, strict=True)}
            for i in numbered:
                filled_in[i][0] = names.get(band(tops[i]), "")
        else:
            starts = _around(middles, [tops[i] for i in numbered])
            for u, a, b in zip(beside, starts, [*starts[1:], len(numbered)], strict=True):
                for i in numbered[a:b]:
                    filled_in[i][0] = u["text"]
    _fill_labels(filled_in, tops, values, lines)
    filled_in = _label_groups(filled_in, values)
    # "7.93 (↓ 7.9%)": how much better a result is, printed beside it, is not a column.
    for j in sorted(values, reverse=True):
        shown = [r[j] for r in filled_in if r[j]]
        if shown and all(_CHANGE.fullmatch(c) for c in shown):
            header.pop(j)
            for r in filled_in:
                r.pop(j)
            values = {v - (v > j) for v in values if v != j}
    kept = [
        r for r in filled_in
        if any(is_value(r[j]) or r[j] in _EMPTY for j in values if r[j]) or sum(map(bool, r)) > 2
    ]  # fmt: skip
    return [header, *kept] if kept else None


def _right_edge(rows: list[Row], middle: float) -> float | None:
    """Where the lines of a right-hand column begin, if the page has one."""
    starts = []
    for row in rows:
        for prev, w in zip([None, *row], row, strict=False):
            if w["x0"] >= middle - 2 and (prev is None or w["x0"] - prev["x1"] >= 6.0):
                starts.append(round(w["x0"]))
                break
    if not starts:
        return None
    edge, count = Counter(starts).most_common(1)[0]
    return float(edge) if count >= 10 and edge - middle < 0.08 * middle else None


def _cut_at(phrase: Row, edge: float | None) -> Row:
    """The left part of a line whose words run on into the column beside it."""
    if edge is None:
        return phrase
    for i, (prev, w) in enumerate(zip(phrase, phrase[1:], strict=False), 1):
        if abs(w["x0"] - edge) <= 1.5 and w["x0"] - prev["x1"] >= 4.0:
            return phrase[:i]
    return phrase


def _column_beside(rows: list[Row], middle: float) -> bool:
    """Running text with one left edge in the right half, and nothing across the middle."""
    if any(w["x0"] < middle - 3 and w["x1"] > middle + 3 for r in rows for w in r):
        return False
    halves = [h for r in rows if (h := [w for w in r if w["x0"] >= middle - 6])]
    if len(halves) < 6:
        return False
    edge = Counter(round(h[0]["x0"]) for h in halves).most_common(1)[0][0]
    aligned = [h for h in halves if abs(h[0]["x0"] - edge) <= 1.5]
    return len(aligned) >= 5 and sum(_is_prose(h, middle * 0.85) for h in aligned) >= 4


def _two_columns_near(rows: list[Row], at: int, middle: float) -> bool:
    """Two tables side by side, or text beside a table, on a page that is not in two columns."""
    right = [w for w in rows[at] if w["x0"] >= middle - 6]
    if right and CAPTION.match(text_of(right)):
        return True
    if _column_beside(rows[at : at + 9], middle) or _column_beside(
        rows[max(0, at - 8) : at + 1], middle
    ):
        return True
    near = rows[max(0, at - 5) : at + 9]
    crossing = sum(any(w["x0"] < middle - 3 and w["x1"] > middle + 3 for w in r) for r in near)
    both = sum(any(w["x1"] < middle for w in r) and any(w["x0"] > middle for w in r) for r in near)
    return crossing <= 1 and both >= 6 and sum(_text_beside(r, middle) for r in near) >= 3


def _is_caption(row: Row) -> bool:
    """A sentence can start with "Table 2 shows". A caption has a mark or a capital letter."""
    text = text_of(row)
    if not (CAPTION.match(text) or OTHER_CAPTION.match(text)):
        return False
    return bool(re.match(r"^\S+\s*(?:[A-Z]?\d+|[IVX]+)\s*(?:[.:|\-–—]|$)", text)) or (
        len(row) > 2 and row[2]["text"][:1].isupper()
    )


def _inside_paragraph(rows: list[Row], at: int, phrase: Row) -> bool:
    """A line of running text can begin with the last words of a sentence: "Table 1. We then"."""
    x0, x1, size = phrase[0]["x0"], phrase[-1]["x1"], _size(phrase)
    above: Row = []
    for row in reversed(rows[max(0, at - 3) : at]):
        above = [w for w in row if x0 - 3 <= w["x0"] and w["x1"] <= max(x1, x0 + 150) + 3]
        if above:
            break
    if len(above) < 5 or abs(_size(above) - size) > 0.4:
        return False
    close = phrase[0]["top"] - above[0]["top"] <= 1.45 * size
    same_edge = abs(above[0]["x0"] - x0) < 2
    return close and same_edge and _is_prose(above, x1 - x0) and not text_of(above).endswith(".")


def _caption_end(view: list[Row], i: int) -> int:
    end, size = i, _size(view[i])
    while end + 1 < len(view) and end - i < 14:
        row = view[end + 1]
        close = row[0]["top"] - view[end][0]["top"] <= 1.45 * size
        # A justified line can have wide gaps, but only headings of columns stand far apart.
        apart = len(_phrases(row, 1.6 * size)) > 2 or len(_phrases(row, 4 * size)) > 1
        # After the last sentence of the caption, cells that start elsewhere are the table.
        done = (
            text_of(view[end]).endswith((".", ")"))
            and abs(row[0]["x0"] - view[end][0]["x0"]) > 1.5 * size
            and len(_phrases(row, 0.9 * size)) > 1
        )
        if not close or abs(_size(row) - size) > 0.6 or apart or done:
            break
        end += 1
    return end


def read(
    rows: list[Row], page_width: float, two_columns: bool, rules: list[tuple[float, float, float]],
    upwards: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:  # fmt: skip
    """`rows` are the visual rows of a page from top to bottom, `rules` its horizontal lines."""
    middle = page_width / 2
    edge = _right_edge(rows, middle)
    # Which part of the page each caption belongs to is decided on the uncut row.
    parts: dict[tuple[float, float], list[int]] = {}
    for at, row in enumerate(rows):
        beside: bool | None = None
        for phrase in _phrases(row, 1.6 * _size(row)):
            starts = [phrase]
            right = [w for w in phrase if w["x0"] >= middle - 6]
            if right and right is not phrase and len(right) < len(phrase) and _is_caption(right):
                starts = [[w for w in phrase if w["x0"] < middle - 6], right]
            for p in starts:
                if p and _is_caption(p) and not _inside_paragraph(rows, at, p):
                    if beside is None:
                        beside = two_columns or _two_columns_near(rows, at, middle)
                    if beside:
                        p = _cut_at(p, edge)
                    parts.setdefault(_region(p, page_width, beside), []).append(id(p[0]))
    found: list[dict[str, Any]] = []
    for half, firsts in parts.items():
        view = []
        for r in rows:
            cut = [w for w in r if w["x0"] >= half[0] - 2 and w["x1"] <= half[1] + 2]
            if cut:
                view.append(cut)
        width = half[1] - half[0]
        at_caption = [i for i, r in enumerate(view) if any(id(w) in firsts for w in r)]
        covered: set[int] = set()
        for i, r in enumerate(view):
            if _is_caption(r):
                covered |= set(range(i, _caption_end(view, i) + 1))
        whole = middle if half == (0.0, page_width) else 0.0
        for i in at_caption:
            r = view[i]
            if not CAPTION.match(text_of(r)):
                continue
            end = _caption_end(view, i)
            bottom = max(w["bottom"] for w in view[end])
            found.append(
                {
                    "caption": _unbroken(" ".join(text_of(x) for x in view[i : end + 1])),
                    "top": r[0]["top"],
                    "above": _collect(view, i - 1, -1, width, r[0]["top"], whole, covered),
                    "below": _collect(view, end + 1, 1, width, bottom, whole, covered),
                }
            )
    clear = [
        "above" if _strength(t["above"]) > _strength(t["below"]) else "below"
        for t in found
        if (_strength(t["above"]) >= SOME) != (_strength(t["below"]) >= SOME)
    ]
    habit = Counter(clear).most_common(1)[0][0] if clear else "below"
    out = []
    taken: set[int] = set()  # Rows of the table before, so that two captions never share one.
    for t in sorted(found, key=lambda t: t["top"]):
        a, b = _strength(t["above"]), _strength(t["below"])
        side = (
            habit
            if (a >= SOME and b >= SOME and min(a, b) > 0.5 * max(a, b)) or a == b
            else ("above" if a > b else "below")
        )
        shared = sum(any(id(w) in taken for w in r) for r in t[side])
        other = "below" if side == "above" else "above"
        if shared > 0.5 * len(t[side]) and _strength(t[other]) >= SOME:
            side = other
        grids = [g for b in _blocks(t[side]) if (g := _grid(b, rules, upwards))] if t[side] else []
        for r in t[side] if grids else []:
            for w in r:
                w["table"] = True
                taken.add(id(w))
        tops = [w["top"] for r in t[side] for w in r] + [t["top"]]
        for grid in grids or [[]]:
            out.append(
                {
                    "caption": t["caption"], "rows": grid, "method": "aligned", "top": t["top"],
                    "box": (min(tops), max(tops)),
                }
            )  # fmt: skip
    return out
