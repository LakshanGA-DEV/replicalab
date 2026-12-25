"""Response times of the API under parallel readers. Uses a real account and real records.

    python scripts/load_test.py --email demo@replicalab.example --password ... --users 1 10 25

It measures the machine it runs on, together with the client. It is not a capacity promise.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import statistics
import time

import httpx

HEADERS = {"X-Requested-With": "replicalab"}


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--email", default="demo@replicalab.example")
    p.add_argument("--password", default=os.environ.get("DEMO_PASSWORD", ""))
    p.add_argument("--users", type=int, nargs="+", default=[1, 10, 25])
    p.add_argument("--seconds", type=float, default=10)
    a = p.parse_args()
    async with httpx.AsyncClient(base_url=f"{a.url}/api/v1", headers=HEADERS, timeout=60, trust_env=False,
                                 limits=httpx.Limits(max_connections=200)) as c:  # fmt: skip
        r = await c.post("/auth/login", json={"email": a.email, "password": a.password})
        r.raise_for_status()
        # A production session cookie is Secure. The client would not send it over plain HTTP.
        c.headers["Cookie"] = r.headers["set-cookie"].split(";")[0]
        c.cookies.clear()
        project = (await c.get("/projects")).json()["items"][-1]["id"]
        experiment = (await c.get(f"/projects/{project}/experiments")).json()[-1]["id"]
        paths = {
            "health": f"{a.url}/health/live", "session": "/me", "dashboard": "/dashboard",
            "overview": f"/projects/{project}/overview", "methodology": f"/projects/{project}/methodologies/latest",
            "experiment": f"/projects/{project}/experiments/{experiment}",
            "verification": f"/projects/{project}/verifications", "audit trail": f"/projects/{project}/audit",
        }  # fmt: skip
        levels = []
        for users in a.users:
            times: dict[str, list[float]] = {k: [] for k in paths}
            failures = 0
            end = time.perf_counter() + a.seconds

            async def reader(
                offset: int, times: dict[str, list[float]] = times, end: float = end
            ) -> int:
                failed, names, i = 0, list(paths), offset
                while time.perf_counter() < end:
                    name = names[i % len(names)]
                    start = time.perf_counter()
                    r = await c.get(paths[name])
                    times[name].append((time.perf_counter() - start) * 1000)
                    failed += r.status_code != 200
                    i += 1
                return failed

            began = time.perf_counter()
            failures = sum(await asyncio.gather(*(reader(u) for u in range(users))))
            took = time.perf_counter() - began
            every = [t for v in times.values() for t in v]

            def row(v: list[float]) -> dict[str, float]:
                q = statistics.quantiles(v, n=100) if len(v) > 1 else v * 99
                return {"median_ms": round(q[49], 1), "p95_ms": round(q[94], 1), "p99_ms": round(q[98], 1)}  # fmt: skip

            levels.append(
                {"parallel_users": users, "requests": len(every), "failures": failures,
                 "requests_per_second": round(len(every) / took, 1), "all": row(every),
                 "by_page": {k: row(v) for k, v in times.items() if v}}
            )  # fmt: skip
    print(json.dumps({"machine": {"cpus": os.cpu_count(), "python": platform.python_version()},
                      "seconds_per_level": a.seconds, "levels": levels}, indent=2))  # fmt: skip


asyncio.run(main())
