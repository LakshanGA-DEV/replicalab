# ReplicaLab

**Turn published research into independently verifiable experiments.** ReplicaLab reads a machine learning paper, rebuilds the experiment, runs it in isolation, and tells you with evidence how close you got.

[![CI](https://github.com/LakshanGA-DEV/replicalab/actions/workflows/ci.yml/badge.svg)](https://github.com/LakshanGA-DEV/replicalab/actions/workflows/ci.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

**[See it in action](#screenshots)**: screenshots of the main pages.

![Home page of ReplicaLab](docs/images/landing.webp)

## Why I built it

A paper says 94.2% accuracy. You run the code and get 91.7%. Was the split different? Was a hyperparameter never written down? Or does the result simply not hold?

Answering this by hand means reading the methods section five times, guessing what is missing, and comparing two numbers without knowing how much they vary. ReplicaLab makes each of these steps visible. It never fills a gap in silence: what the paper does not say is shown as missing, and what you decide is shown as your decision.

## What it does

- **Reads papers** from a PDF, a DOI, arXiv or a web address, and extracts data, model, settings and results. Each value has its quote and page, or it is marked as missing, ambiguous or conflicting.
- **Reads results tables** the way papers print them: without borders, in two columns, with headings over several columns and with ± or intervals. You search the numbers and tick the ones to reproduce.
- **Lets you correct everything.** Corrections are new versions. The paper's own value always stays visible.
- **Checks the data** for duplicates across the split, leakage of the target or the future, and overlapping groups.
- **Inspects the authors' code** without running it, and lists where it differs from the paper.
- **Draws the method as a graph**, including the parts that are missing.
- **Plans an experiment** with scikit-learn, PyTorch or the authors' own script. You see the origin of every setting before you approve it.
- **Runs it in Docker** without network, without privileges and with limits, once per seed, with live logs.
- **Calculates the metrics itself** from the predictions. A number printed by a script is only a claim.
- **Decides by rules that you locked before the run:** `REPRODUCED`, `PARTIALLY_REPRODUCED`, `NOT_REPRODUCED`, `BLOCKED` or `INCONCLUSIVE`, with every criterion listed.
- **Checks itself.** A separate auditor calculates everything a second time and can object.
- **Exports** a report as HTML or PDF and a manifest as JSON.
- **Works in teams** with five roles, reviews, comments, quotas and an audit trail that shows tampering.

A failed run never counts as evidence against a paper.

## Screenshots

| | |
|---|---|
| ![Project overview](docs/images/overview.webp) **Project overview** | ![Methodology with evidence](docs/images/methodology.webp) **Methodology with quotes and pages** |
| ![Methodology graph](docs/images/graph.webp) **Methodology graph** | ![Plan of an experiment](docs/images/plan.webp) **Plan, with the origin of each setting** |
| ![Finished experiment](docs/images/experiment.webp) **Experiment with five seeds** | ![Verification](docs/images/verification.webp) **Verification, criterion by criterion** |
| ![Evaluation lab](docs/images/evaluation.webp) **Evaluation lab** | ![Dashboard on a phone](docs/images/mobile.webp) **On a phone** |

The study in the pictures is synthetic and labelled as such. The experiments were really executed.

## Quick start

You need [Docker](https://www.docker.com/products/docker-desktop), [uv](https://docs.astral.sh/uv/) and Node.js 22 or newer.

```bash
git clone https://github.com/LakshanGA-DEV/replicalab.git
cd replicalab
make install     # Python and Node packages
make images      # the sandbox that runs the experiments
make demo        # from paper to report in about a minute, prints your sign-in
make dev         # http://localhost:3000
```

The demonstration has two experiments. The first follows the text of the paper and is `REPRODUCED`. The second runs the authors' script, which splits the data 75/25 instead of 80/20, and is only `PARTIALLY_REPRODUCED` although the numbers are close.

For a server with PostgreSQL and separate workers, follow the [deployment guide](docs/DEPLOYMENT_GUIDE.md). `make help` lists all commands.

## How it works

```mermaid
flowchart LR
  P[Paper] --> M[Methodology with evidence]
  D[Data] --> E[Plan]
  C[Code] --> E
  M --> E
  E -->|you approve| S[Sandbox, one run per seed]
  S --> V[Verification engine]
  V --> A[Independent auditor]
  A --> R[Report and manifest]
```

| Layer | Choice | Why |
|---|---|---|
| Web | Next.js, React, TypeScript, Tailwind CSS | Types are generated from the API, so both sides cannot drift apart |
| API and workers | Python, FastAPI, SQLAlchemy | One package, separate processes with separate rights |
| Database and queue | PostgreSQL, or SQLite for development | An experiment and its job are saved together or not at all, so no Redis is needed |
| Science | NumPy, pandas, SciPy, scikit-learn, PyTorch | Own metric and statistics code is checked against scikit-learn and statsmodels |
| Isolation | Docker | No network, no privileges, limits for everything |

Extraction uses fixed rules, so the same paper always gives the same result and costs nothing. You can connect any language model server with a `/chat/completions` address. It may only fill gaps, and only with a quote that really exists in the paper.

## How good is it?

| Check | Result |
|---|---|
| Backend tests | 356 passed on SQLite with real Docker containers, 95 on PostgreSQL |
| Browser tests | 9 passed: the whole journey, choosing results, roles, keyboard, and every page in dark, light, tablet and phone size without accessibility violations found by axe-core |
| Controlled experiments with a known answer | 8 of 8 decided correctly |
| Settings from held-out synthetic documents | F1 0.977 (0.969 before any change) |
| Results tables of 20 published papers | See below |
| Backup and restore on PostgreSQL | No difference |

**On real papers.** 20 machine learning papers were drawn at random, and one results table of each was written down before the extractor saw it. The first run on a set is the fair number, because its errors were then used to improve the rules.

| Papers | Printed values | Right among the values found, first run | Found, first run | After the fixes |
|---|---|---|---|---|
| First 12 | 260 | 67% | 59% | 100% right, 100% found |
| Next 8, with the improved rules | 357 | **94%** | **42%** | 100% right, 67% found |

So for a paper it has never seen, expect that nearly every number it shows is right, and that about half of the numbers are missing. Version 1.0.0 found 14% on the first 12 papers.

Details: [testing](docs/TESTING_STRATEGY.md), [evaluation](docs/AI_EVALUATION_FRAMEWORK.md), [performance](docs/REPLICALAB_PERFORMANCE_REPORT.md).

## What it cannot do yet

- **Real papers still need your check.** Tables with several values in one cell, rotated labels and numbers shown only in figures are often missed. The 20 papers are all from machine learning, and the expected values were not checked by a second person.
- No published paper has been reproduced with it from start to end yet.
- No GPU. PyTorch runs small networks for tables on the CPU.
- arXiv, Crossref, OpenAlex, GitHub and Hugging Face are tested with recorded or constructed answers, not live.
- It fits a team that trusts its members. Before you open it to strangers, read the [security review](docs/REPLICALAB_SECURITY_RELEASE_REVIEW.md).
- There is no password reset by email.

The complete list is in the [implementation status](docs/IMPLEMENTATION_STATUS.md), and every requirement with its test is in the [traceability matrix](docs/REPLICALAB_MASTER_REQUIREMENTS_TRACEABILITY.md).

## Documentation

| Topic | Page |
|---|---|
| Product and architecture | [Product](docs/PRODUCT_SPECIFICATION.md) · [Architecture](docs/SYSTEM_ARCHITECTURE.md) · [Database](docs/DATABASE_DESIGN.md) · [API](docs/API_REFERENCE.md) |
| Science | [Methodology](docs/SCIENTIFIC_METHODOLOGY.md) · [Verification rules](docs/VERIFICATION_PROTOCOL.md) · [Statistics](docs/STATISTICAL_VALIDATION_PROTOCOL.md) · [Provenance](docs/DATA_PROVENANCE.md) |
| Execution | [Sandbox](docs/EXECUTION_INFRASTRUCTURE.md) · [Scheduling](docs/EXECUTION_SCHEDULING.md) · [Agents](docs/AGENT_ARCHITECTURE.md) |
| Operation | [Deployment](docs/DEPLOYMENT_GUIDE.md) · [Operations](docs/PRODUCTION_OPERATIONS.md) · [Runbook](docs/REPLICALAB_OPERATIONAL_RUNBOOK.md) · [Threat model](docs/SECURITY_THREAT_MODEL.md) |
| Design | [Aurora Voltage](docs/AURORA_VOLTAGE_DESIGN_SYSTEM.md) |

## License

[MIT](LICENSE)
