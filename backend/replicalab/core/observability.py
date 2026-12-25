"""Structured logs, trace identifiers and in-process metrics."""

from __future__ import annotations

import json
import logging
import re
import sys
import threading
import time
from collections import defaultdict
from contextvars import ContextVar
from typing import Any

trace_id: ContextVar[str] = ContextVar("trace_id", default="")

_SECRET = re.compile(
    r"(?i)(authorization|cookie|password|token|api[_-]?key|secret)(\"?\s*[:=]\s*\"?)([^\s\",;]+)"
)


def redact(text: str) -> str:
    return _SECRET.sub(r"\1\2[redacted]", text)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        body: dict[str, Any] = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
        }
        if trace_id.get():
            body["trace_id"] = trace_id.get()
        body.update(getattr(record, "fields", {}))
        if record.exc_info:
            body["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(body, default=str)


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True
    for noisy in ("httpx", "pdfminer"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class Metrics:
    """Counters and latency histograms in Prometheus text format."""

    BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._hist: dict[str, list[int]] = defaultdict(lambda: [0] * (len(self.BUCKETS) + 1))
        self._sum: dict[str, float] = defaultdict(float)

    def count(self, name: str, value: float = 1.0, **labels: str) -> None:
        with self._lock:
            self._counters[(name, tuple(sorted(labels.items())))] += value

    def observe(self, name: str, seconds: float) -> None:
        with self._lock:
            row = self._hist[name]
            for i, edge in enumerate(self.BUCKETS):
                if seconds <= edge:
                    row[i] += 1
            row[-1] += 1
            self._sum[name] += seconds

    def render(self, gauges: dict[str, float]) -> str:
        lines: list[str] = []
        with self._lock:
            for (name, labels), value in sorted(self._counters.items()):
                tag = ",".join(f'{k}="{v}"' for k, v in labels)
                lines.append(f"{name}{{{tag}}} {value:g}" if tag else f"{name} {value:g}")
            for name, row in sorted(self._hist.items()):
                for edge, n in zip(self.BUCKETS, row, strict=False):
                    lines.append(f'{name}_bucket{{le="{edge:g}"}} {n}')
                lines.append(f'{name}_bucket{{le="+Inf"}} {row[-1]}')
                lines.append(f"{name}_sum {self._sum[name]:.6f}")
                lines.append(f"{name}_count {row[-1]}")
        lines.extend(f"{k} {v:g}" for k, v in sorted(gauges.items()))
        return "\n".join(lines) + "\n"


metrics = Metrics()
