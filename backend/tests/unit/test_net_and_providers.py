"""Outbound requests: address checks, redirects, limits, retries and provider parsing."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from replicalab.core.errors import AppError, Invalid, NotFound, TooLarge, Unavailable
from replicalab.providers import datasets, github, net, research
from replicalab.providers.net import Endpoint, Fetcher, Response, is_public, validate_url

FIXTURES = Path(__file__).parents[1] / "fixtures" / "providers"


@pytest.mark.parametrize("url", [
    "http://localhost/x", "http://127.0.0.1/", "http://127.1/", "http://2130706433/", "http://0x7f.0.0.1/",
    "http://[::1]/", "http://[::ffff:10.0.0.1]/", "http://10.0.0.5/", "http://192.168.1.1/", "http://172.16.0.1/",
    "http://169.254.169.254/latest/meta-data/", "http://metadata.google.internal/", "http://100.64.0.1/", "http://0.0.0.0/",
    "file:///etc/passwd", "gopher://example.org/", "ftp://example.org/", "http://user:pw@example.org/",
    "http://example.org:8080/", "http://example.org:22/", "http://exa mple.org/", "https:///nohost", "http://example.org\\@evil/",
    "http://printer.local/", "http://224.0.0.1/",
])  # fmt: skip
def test_unsafe_addresses_are_refused_before_any_connection(url):
    with pytest.raises(Invalid):
        validate_url(url)


@pytest.mark.parametrize(("address", "ok"), [
    ("93.184.216.34", True), ("2606:2800:220:1:248:1893:25c8:1946", True), ("10.1.2.3", False), ("::1", False),
    ("fe80::1%eth0", False), ("fd00::1", False), ("::ffff:127.0.0.1", False), ("64:ff9b::7f00:1", False),
    ("2002:7f00:1::", False), ("not-an-ip", False)])  # fmt: skip
def test_public_address_check(address, ok):
    assert is_public(address) is ok


@pytest.mark.parametrize("answers", [["127.0.0.1"], ["93.184.216.34", "10.0.0.1"], ["::1"]])
def test_a_public_name_with_a_private_address_is_refused(answers):
    with pytest.raises(Invalid) as err:
        Fetcher(lambda h, p: answers, proxy="").get("http://innocent.example.org/")
    assert err.value.code == "blocked_address"


def test_unknown_host():
    with pytest.raises(Unavailable) as err:
        Fetcher(lambda h, p: [], proxy="").get("http://missing.example.org/")
    assert err.value.code == "dns_failure"


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/to-metadata":
            self.send_response(302)
            self.send_header("Location", "http://169.254.169.254/latest/")
            self.end_headers()
        elif self.path == "/loop":
            self.send_response(302)
            self.send_header("Location", "/loop")
            self.end_headers()
        elif self.path == "/big":
            self.send_response(200)
            self.end_headers()
            for _ in range(64):
                self.wfile.write(b"x" * 65536)
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.headers["Host"].encode())

    def log_message(self, *_):
        pass


@pytest.fixture
def site(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real = net._PinnedBackend.connect_tcp

    # Only this test server may be reached, and only through the pinned lookup.
    monkeypatch.setattr(net, "is_public", lambda a: a == "127.0.0.1")
    monkeypatch.setattr(
        net._PinnedBackend,
        "connect_tcp",
        lambda self, host, port, **k: real(self, host, server.server_port, **k),
    )
    yield Fetcher(lambda h, p: ["127.0.0.1"], proxy="")
    server.shutdown()


def test_connects_to_the_checked_address_and_keeps_the_host_name(site):
    assert site.get("http://papers.example.org/").body == b"papers.example.org"


def test_redirects_are_checked_again(site):
    with pytest.raises(Invalid) as err:
        site.get("http://papers.example.org/to-metadata")
    assert err.value.code == "blocked_address"
    with pytest.raises(Invalid):
        site.get("http://papers.example.org/loop")


def test_size_limit_is_enforced_while_reading(site):
    with pytest.raises(TooLarge):
        site.get("http://papers.example.org/big", max_bytes=100_000)


def test_provider_hosts_are_pinned(site):
    with pytest.raises(Invalid):
        site.get("http://papers.example.org/", allowed_hosts=("api.crossref.org",))


class Fake:
    """Stands in for the network with a list of prepared answers."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        return a


def reply(body, status=200, **headers):
    return Response(
        status,
        "https://x",
        {k.replace("_", "-"): v for k, v in headers.items()},
        body if isinstance(body, bytes) else json.dumps(body).encode(),
    )


def endpoint(*answers, **kw):
    naps = []
    e = Endpoint("Test", ("x",), fetcher=Fake(*answers), sleep=naps.append, **kw)
    e.naps = naps
    return e


def test_retries_outages_and_honours_retry_after():
    e = endpoint(reply({}, 503), reply({}, 429, retry_after="3"), reply({"ok": 1}))
    assert e.get("https://x").status == 200 and len(e.fetcher.calls) == 3 and 3.0 in e.naps


def test_does_not_retry_refusals():
    e = endpoint(reply({}, 403))
    with pytest.raises(Unavailable):
        e.get("https://x")
    assert len(e.fetcher.calls) == 1
    with pytest.raises(NotFound):
        endpoint(reply({}, 404)).get("https://x")


def test_circuit_opens_after_repeated_failures():
    e = endpoint(Unavailable("down"), failure_limit=2)
    for _ in range(2):
        with pytest.raises(Unavailable):
            e.get("https://x")
    calls = len(e.fetcher.calls)
    with pytest.raises(Unavailable):
        e.get("https://x")
    assert len(e.fetcher.calls) == calls and not e.status()["healthy"]


def test_arxiv_record_from_a_recorded_answer():
    r = research.arxiv("1201.0490", endpoint(reply((FIXTURES / "arxiv_feed.xml").read_bytes())))
    assert (
        r.title == "Scikit-learn: Machine Learning in Python" and r.authors[1] == "Gaël Varoquaux"
    )
    assert (r.arxiv_id, r.version_label, r.year) == ("1201.0490", "arXiv v4", 2012)
    assert r.pdf_url == "https://arxiv.org/pdf/1201.0490v4"
    assert len(r.warnings) == 2  # A later version, and a published version that may differ.


def test_crossref_and_openalex_records_from_recorded_answers():
    doi = "10.1038/s41586-020-2649-2"
    c = research.crossref(doi, endpoint(reply((FIXTURES / "crossref_work.json").read_bytes())))
    o = research.openalex(doi, endpoint(reply((FIXTURES / "openalex_work.json").read_bytes())))
    assert c.title == o.title == "Array programming with NumPy" and c.venue == o.venue == "Nature"
    assert c.year == o.year == 2020 and c.doi == doi and "<" not in c.abstract
    assert o.open_access == "open" and o.license == "cc-by" and o.pdf_url.endswith(".pdf")
    merged = research.merge(c, o)
    assert (
        merged.provider == "crossref"
        and merged.pdf_url == o.pdf_url
        and merged.open_access == "open"
    )


def test_one_provider_outage_does_not_stop_the_other(monkeypatch):
    record = research.PaperRecord("openalex", title="T", doi="10.1/x")
    monkeypatch.setattr(
        research, "crossref", lambda d: (_ for _ in ()).throw(Unavailable("Crossref is down."))
    )
    monkeypatch.setattr(research, "openalex", lambda d: record)
    got = research.resolve_doi("10.1000/xyz")
    assert got.title == "T" and "Crossref is down." in got.warnings[0]
    monkeypatch.setattr(research, "crossref", lambda d: (_ for _ in ()).throw(NotFound("no")))
    monkeypatch.setattr(research, "openalex", lambda d: (_ for _ in ()).throw(NotFound("no")))
    with pytest.raises(NotFound) as err:
        research.resolve_doi("10.1000/xyz")
    assert err.value.code == "doi_not_found"


@pytest.mark.parametrize(("text", "doi"), [
    ("https://doi.org/10.1038/S41586-020-2649-2", "10.1038/s41586-020-2649-2"), ("doi:10.1000/abc(1)x.", "10.1000/abc(1)x"),
    ("(10.1000/abc)", "10.1000/abc")])  # fmt: skip
def test_doi_cleaning(text, doi):
    assert research.normalize_doi(text) == doi


@pytest.mark.parametrize(("text", "wanted"), [
    ("arXiv:2106.09685v2", "2106.09685v2"), ("https://arxiv.org/abs/2106.09685", "2106.09685"),
    ("https://arxiv.org/pdf/2106.09685v1.pdf", "2106.09685v1"), ("hep-th/9901001", "hep-th/9901001"),
    ("10.48550/arXiv.2106.09685", "2106.09685"), ("hello", None)])  # fmt: skip
def test_arxiv_identifiers(text, wanted):
    assert research.parse_arxiv_id(text) == wanted


def test_broken_provider_answers():
    with pytest.raises(Unavailable):
        research.crossref("10.1/x", endpoint(reply(b"<html>")))
    with pytest.raises(Unavailable):
        research.arxiv("1201.0490", endpoint(reply(b"not xml")))
    empty = b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
    with pytest.raises(NotFound):
        research.arxiv("9999.99999", endpoint(reply(empty)))


SHA = "a" * 40


def test_github_pins_the_commit():
    e = endpoint(
        reply(
            {
                "full_name": "o/r",
                "default_branch": "main",
                "license": {"spdx_id": "MIT"},
                "private": False,
            }
        ),
        reply({"sha": SHA, "commit": {"committer": {"date": "2024-01-01T00:00:00Z"}}}),
        reply({}, 404),
        reply(b"zip"),
    )
    info = github.metadata(github.parse_url("https://github.com/o/r/tree/v1.0"), e)
    assert (
        info["commit_sha"] == SHA
        and info["requested_ref"] == "v1.0"
        and info["latest_release"] == ""
    )
    assert github.download(github.RepoRef("o", "r"), SHA, e) == b"zip"
    assert e.fetcher.calls[-1][0].endswith(f"/zipball/{SHA}")
    with pytest.raises(Invalid):
        github.download(github.RepoRef("o", "r"), "main", e)


@pytest.mark.parametrize(
    "url",
    [
        "https://gitlab.com/a/b",
        "https://github.com/only",
        "https://github.com.evil.org/a/b",
        "https://github.com/a/..",
    ],
)
def test_github_addresses(url):
    with pytest.raises(Invalid):
        github.parse_url(url)


def test_huggingface_from_a_recorded_answer():
    info = datasets.huggingface(
        "scikit-learn/iris", endpoint(reply((FIXTURES / "hf_dataset.json").read_bytes()))
    )
    assert info["tabular_files"] == ["Iris.csv"] and info["license"] == "cc0-1.0"
    e = endpoint(reply(b"a,b\n1,2\n"))
    datasets.huggingface_file(info, "Iris.csv", e)
    assert info["revision"] in e.fetcher.calls[0][0]
    with pytest.raises(Invalid):
        datasets.huggingface_file(info, "../secret.csv", e)
    with pytest.raises(Unavailable):
        datasets.huggingface_file(info | {"gated": True}, "Iris.csv", e)


def test_kaggle_without_credentials_says_so():
    with pytest.raises(AppError) as err:
        datasets.kaggle("owner/name")
    assert err.value.code == "not_configured"
