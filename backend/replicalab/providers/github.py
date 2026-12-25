"""GitHub repositories: metadata, the exact commit, and an archive of that commit."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlsplit

from replicalab.core.config import get_settings
from replicalab.core.errors import Invalid, NotFound, Unavailable
from replicalab.providers.net import Endpoint

GITHUB = Endpoint("GitHub", ("api.github.com", "codeload.github.com"))
_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


@dataclass(frozen=True)
class RepoRef:
    owner: str
    name: str
    ref: str = ""


def parse_url(url: str) -> RepoRef:
    parts = urlsplit(url.strip() if "//" in url else f"https://{url.strip()}")
    if (parts.hostname or "").removeprefix("www.") != "github.com":
        raise Invalid("Enter a github.com repository address.", code="invalid_repository")
    bits = [b for b in parts.path.split("/") if b]
    if len(bits) < 2:
        raise Invalid("The address must include the owner and the repository name.")
    owner, name = bits[0], bits[1].removesuffix(".git")
    if not _NAME.match(owner) or not _NAME.match(name) or name in {".", ".."}:
        raise Invalid("Enter a github.com repository address.", code="invalid_repository")
    ref = "/".join(bits[3:]) if len(bits) > 3 and bits[2] in {"tree", "commit"} else ""
    return RepoRef(owner, name, ref)


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token := get_settings().github_token.get_secret_value():
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _get(path: str, endpoint: Endpoint) -> Any:
    r = endpoint.get(f"https://api.github.com{path}", headers=_headers())
    try:
        return json.loads(r.body)
    except ValueError as exc:
        raise Unavailable("GitHub sent an unreadable answer.", code="bad_response") from exc


def metadata(ref: RepoRef, endpoint: Endpoint = GITHUB) -> dict[str, Any]:
    base = f"/repos/{ref.owner}/{ref.name}"
    repo = _get(base, endpoint)
    if repo.get("private"):
        raise Invalid("Only public repositories are supported.", code="private_repository")
    wanted = ref.ref or repo["default_branch"]
    commit = _get(f"{base}/commits/{quote(wanted, safe='')}", endpoint)
    try:
        release = _get(f"{base}/releases/latest", endpoint)
    except (NotFound, Unavailable):
        release = {}
    return {
        "full_name": repo["full_name"],
        "description": repo.get("description") or "",
        "default_branch": repo["default_branch"],
        "license": (repo.get("license") or {}).get("spdx_id") or "",
        "archived": bool(repo.get("archived")),
        "pushed_at": repo.get("pushed_at") or "",
        "commit_sha": commit["sha"],
        "commit_date": commit["commit"]["committer"]["date"],
        "requested_ref": wanted,
        "latest_release": release.get("tag_name", ""),
        "latest_release_at": release.get("published_at", ""),
    }


def download(ref: RepoRef, sha: str, endpoint: Endpoint = GITHUB) -> bytes:
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise Invalid("The commit identifier is not valid.")
    r = endpoint.get(
        f"https://api.github.com/repos/{ref.owner}/{ref.name}/zipball/{sha}",
        headers=_headers(),
        max_bytes=get_settings().max_archive_bytes,
    )
    return r.body


def status() -> dict[str, Any]:
    return GITHUB.status() | {"authenticated": bool(get_settings().github_token.get_secret_value())}


__all__ = ["RepoRef", "download", "metadata", "parse_url", "status"]
