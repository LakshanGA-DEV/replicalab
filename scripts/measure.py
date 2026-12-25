"""Times complete operations against a running installation: papers, uploads, planning, runs, reports.

    python scripts/measure.py --url http://localhost:3000 --email ... --password ...

Creates projects named "Measurement" and deletes them at the end. The limit of parallel
experiments of the organization is raised for the run and then set back.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import io
import json
import os
import random
import statistics
import time
from typing import Any

import httpx

from replicalab.demo import fixture


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:3000")
    p.add_argument("--email", default="demo@replicalab.example")
    p.add_argument("--password", default=os.environ.get("DEMO_PASSWORD", ""))
    p.add_argument("--papers", type=int, default=10)
    p.add_argument("--experiments", type=int, default=4)
    p.add_argument("--dataset-mb", type=int, default=40)
    a = p.parse_args()
    c = httpx.Client(base_url=f"{a.url}/api/v1", timeout=300, trust_env=False,
                     headers={"X-Requested-With": "replicalab"})  # fmt: skip
    r = c.post("/auth/login", json={"email": a.email, "password": a.password})
    r.raise_for_status()
    c.headers["Cookie"] = r.headers["set-cookie"].split(";")[0]
    c.cookies.clear()

    def ok(method: str, path: str, **kw: Any) -> Any:
        r = c.request(method, path, **kw)
        if r.is_error:
            raise SystemExit(f"{method} {path}: {r.status_code} {r.text[:400]}")
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else r.content

    def timed(f: Any) -> tuple[float, Any]:
        start = time.perf_counter()
        value = f()
        return round(time.perf_counter() - start, 3), value

    def project() -> str:
        return ok("POST", "/projects", json={"name": "Measurement"})["id"]

    def wait(path: str, done: Any) -> Any:
        while True:
            v = ok("GET", path)
            if done(v):
                return v
            time.sleep(0.1)

    made: list[str] = []
    result: dict[str, Any] = {}
    paper, csv = fixture.paper(), fixture.csv()

    # Papers: all submitted at the same moment, timed until the methodology can be reviewed.
    def ingest(pid: str) -> float:
        def run() -> None:
            ok(
                "POST",
                f"/projects/{pid}/papers/upload",
                files={"file": ("p.pdf", paper, "application/pdf")},
            )
            wait(f"/projects/{pid}/papers", lambda v: v[0]["state"] in {"REVIEW_REQUIRED", "FAILED"})  # fmt: skip

        return timed(run)[0]

    pids = [project() for _ in range(a.papers)]
    made += pids
    result["one_paper_seconds"] = ingest(pids[0])
    with cf.ThreadPoolExecutor(a.papers) as pool:
        took, each = timed(lambda: list(pool.map(ingest, pids[1:])))
    result["parallel_papers"] = {"count": len(each), "all_done_seconds": took,
                                 "median_seconds": round(statistics.median(each), 3)}  # fmt: skip

    # A dataset near the upload limit.
    rng = random.Random(0)
    out = io.StringIO()
    out.write("a,b,c,d,e,f,label\n")
    while out.tell() < a.dataset_mb * 1_000_000:
        out.write(",".join(f"{rng.gauss(0, 1):.8f}" for _ in range(6)) + f",{rng.randrange(2)}\n")
    big = out.getvalue().encode()
    seconds, d = timed(lambda: ok("POST", f"/projects/{pids[0]}/datasets/upload", data={"target": "label"},
                                  files={"file": ("big.csv", big, "text/csv")}))  # fmt: skip
    result["large_dataset"] = {"megabytes": round(len(big) / 1e6, 1), "rows": d["rows"], "upload_and_analysis_seconds": seconds}  # fmt: skip

    # Planning, approval, queueing and a report.
    pid = pids[1]
    m = ok("GET", f"/projects/{pid}/methodologies/latest")
    ok("POST", f"/projects/{pid}/methodologies/{m['id']}/approve")
    small = ok("POST", f"/projects/{pid}/datasets/upload", data={"target": "failure"}, files={"file": ("d.csv", csv, "text/csv")})  # fmt: skip
    result["plan_seconds"], draft = timed(
        lambda: ok(
            "POST", f"/projects/{pid}/experiments/draft", json={"dataset_version_id": small["id"]}
        )
    )
    s = ok("GET", f"/projects/{pid}/protocols/suggestion")
    protocol = ok("POST", f"/projects/{pid}/protocols", json={"definition": {"metrics": s["metrics"], "required_runs": 3}, "lock": True})  # fmt: skip
    config = draft["config"] | {"seeds": [0, 1, 2]}
    ids, submit = [], []
    org = ok("GET", "/me")["organizations"][0]
    ok("PATCH", f"/organizations/{org['id']}", json={"max_concurrent_runs": a.experiments})
    began = time.perf_counter()
    for i in range(a.experiments):
        e = ok("POST", f"/projects/{pid}/experiments", json={"name": f"Load {i}", "config": config, "dataset_version_id": small["id"]})  # fmt: skip
        t, _ = timed(lambda e=e: ok("POST", f"/projects/{pid}/experiments/{e['id']}/approve", json={"protocol_id": protocol["id"]}))  # fmt: skip
        ids.append(e["id"])
        submit.append(t)
    cards = wait(f"/projects/{pid}/experiments", lambda v: all(x["outcome"] for x in v))
    result["experiments"] = {"count": len(ids), "runs_each": 3, "submit_median_seconds": round(statistics.median(submit), 3),
                             "all_verified_seconds": round(time.perf_counter() - began, 1),
                             "outcomes": sorted({x["outcome"] for x in cards})}  # fmt: skip
    ok("PATCH", f"/organizations/{org['id']}", json={"max_concurrent_runs": org["max_concurrent_runs"]})  # fmt: skip
    v = ok("GET", f"/projects/{pid}/verifications")[0]
    result["report_seconds"], report = timed(
        lambda: ok("POST", f"/projects/{pid}/reports", json={"verification_id": v["id"]})
    )
    result["pdf_download_seconds"], pdf = timed(
        lambda: ok("GET", f"/projects/{pid}/reports/{report['id']}/pdf")
    )
    result["pdf_kilobytes"] = round(len(pdf) / 1000)
    for x in made:
        ok("DELETE", f"/projects/{x}", params={"confirm": "Measurement"})
    print(json.dumps(result, indent=2))


main()
