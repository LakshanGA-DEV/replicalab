"""Dataset providers: Hugging Face, Kaggle and direct open-access links."""

from __future__ import annotations

import base64
import json
import re
from typing import Any
from urllib.parse import quote, urlsplit

from replicalab.core.config import get_settings
from replicalab.core.errors import Invalid, Unavailable
from replicalab.providers.net import Endpoint, default_fetcher

HUGGINGFACE = Endpoint(
    "Hugging Face",
    (
        "huggingface.co",
        "cdn-lfs.huggingface.co",
        "cdn-lfs.hf.co",
        "cdn-lfs-us-1.hf.co",
        "cas-bridge.xethub.hf.co",
        "us.aws.cdn.hf.co",
    ),
)
KAGGLE = Endpoint("Kaggle", ("www.kaggle.com", "storage.googleapis.com"))
TABULAR = (".csv", ".tsv", ".csv.gz", ".tsv.gz")
_SLUG = re.compile(r"^[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9][\w.-]{0,95}$")


def parse_slug(text: str, host: str) -> str:
    text = text.strip()
    if "//" in text:
        parts = urlsplit(text)
        if (parts.hostname or "").removeprefix("www.") != host:
            raise Invalid(f"Enter a {host} dataset address.")
        bits = [b for b in parts.path.split("/") if b and b != "datasets"]
        text = "/".join(bits[:2])
    if not _SLUG.match(text) or ".." in text:
        raise Invalid("Enter the dataset as owner/name.", code="invalid_dataset")
    return text


def huggingface(dataset: str, endpoint: Endpoint = HUGGINGFACE) -> dict[str, Any]:
    slug = parse_slug(dataset, "huggingface.co")
    r = endpoint.get(f"https://huggingface.co/api/datasets/{slug}")
    try:
        d = json.loads(r.body)
    except ValueError as exc:
        raise Unavailable("Hugging Face sent an unreadable answer.") from exc
    files = [f.get("rfilename", "") for f in d.get("siblings") or []]
    card = d.get("cardData") or {}
    lic = card.get("license") or next(
        (t.split(":", 1)[1] for t in d.get("tags") or [] if t.startswith("license:")), ""
    )
    return {
        "id": d.get("id", slug),
        "revision": d.get("sha", ""),
        "last_modified": d.get("lastModified", ""),
        "license": ", ".join(lic) if isinstance(lic, list) else str(lic),
        "gated": bool(d.get("gated")),
        "description": (d.get("description") or "").strip()[:2000],
        "files": files[:500],
        "tabular_files": [f for f in files if f.lower().endswith(TABULAR)],
        "url": f"https://huggingface.co/datasets/{slug}",
    }


def huggingface_file(info: dict[str, Any], path: str, endpoint: Endpoint = HUGGINGFACE) -> bytes:
    if info["gated"]:
        raise Unavailable(
            "This dataset is gated. Accept its terms on Hugging Face, download the file "
            "yourself and upload it here.",
            code="gated_dataset",
        )
    if path not in info["tabular_files"]:
        raise Invalid("Choose one of the CSV or TSV files in this dataset.")
    # The download is pinned to the revision that was inspected, never to "main".
    url = (
        f"https://huggingface.co/datasets/{info['id']}/resolve/{info['revision']}/"
        f"{quote(path, safe='/')}"
    )
    return endpoint.get(url, max_bytes=get_settings().max_dataset_bytes).body


def kaggle(dataset: str, endpoint: Endpoint = KAGGLE) -> dict[str, Any]:
    s = get_settings()
    key = s.kaggle_key.get_secret_value()
    if not s.kaggle_username or not key:
        raise Unavailable(
            "Kaggle is not configured. Set REPLICALAB_KAGGLE_USERNAME and "
            "REPLICALAB_KAGGLE_KEY, or upload the file yourself.",
            code="not_configured",
        )
    slug = parse_slug(dataset, "kaggle.com")
    auth = base64.b64encode(f"{s.kaggle_username}:{key}".encode()).decode()
    r = endpoint.get(
        f"https://www.kaggle.com/api/v1/datasets/view/{slug}",
        headers={"Authorization": f"Basic {auth}"},
    )
    d = json.loads(r.body)
    return {
        "id": slug,
        "revision": str(d.get("currentVersionNumber", "")),
        "last_modified": d.get("lastUpdated", ""),
        "license": d.get("licenseName", ""),
        "gated": False,
        "description": (d.get("subtitle") or "")[:2000],
        "files": [],
        "tabular_files": [],
        "url": f"https://www.kaggle.com/datasets/{slug}",
    }


def direct(url: str) -> tuple[str, bytes]:
    r = default_fetcher().get(url, max_bytes=get_settings().max_dataset_bytes)
    if r.status >= 400:
        raise Unavailable(f"The server answered HTTP {r.status}.", code="refused")
    if r.content_type == "text/html":
        raise Invalid("This address is a web page, not a data file. Use the file's own link.")
    name = urlsplit(r.url).path.rsplit("/", 1)[-1] or "dataset.csv"
    return name, r.body


def status() -> dict[str, Any]:
    s = get_settings()
    configured = bool(s.kaggle_username and s.kaggle_key.get_secret_value())
    return {
        "Hugging Face": HUGGINGFACE.status() | {"configured": True},
        "Kaggle": KAGGLE.status() | {"configured": configured},
    }
