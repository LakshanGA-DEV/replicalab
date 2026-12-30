# ReplicaLab

**Turn published research into independently verifiable experiments.** ReplicaLab reads a machine learning paper, rebuilds the experiment, runs it in isolation, and tells you with evidence how close you got.

[![CI](https://github.com/LakshanGA-DEV/replicalab/actions/workflows/ci.yml/badge.svg)](https://github.com/LakshanGA-DEV/replicalab/actions/workflows/ci.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

**[See every feature in pictures](#screenshots)**, step by step.

![ReplicaLab on a desktop and a phone, with the graph, evidence, data, code, runs, statistics and audit trail of one study](docs/images/board.webp)

## Landing page

Open `/landing.html` in the running app. Everything on it moves and can be tried out.

![ReplicaLab landing page](docs/images/landing-page.webp)

<details>
<summary>On a phone</summary>

<img src="docs/images/landing-page-phone.webp" alt="ReplicaLab landing page on a phone" width="300">

</details>

## Why I built it

A paper says 94.2% accuracy. You run the code and get 91.7%. Was the split different? Was a hyperparameter never written down? Or does the result simply not hold?

Answering this by hand means reading the methods section five times, guessing what is missing, and comparing two numbers without knowing how much they vary. ReplicaLab makes each of these steps visible. It never fills a gap in silence: what the paper does not say is shown as missing, and what you decide is shown as your decision.

## What it does

- **Reads papers** from a PDF, a DOI, arXiv or a web address, and extracts data, model, settings and results. Each value has its quote and page, or it is marked as missing, ambiguous or conflicting.
- **Reads results tables** the way papers print them: without borders, in two columns, with headings over several columns, labels printed upwards, small spreads and several values in one cell. It knows accuracy, F1, AUC, error rates, BLEU, perplexity and more. You search the numbers, tick the ones to reproduce, or download them as CSV.
- **Lets you correct everything.** Corrections are new versions. The paper's own value always stays visible.
- **Checks the data** for copied rows (also with new record numbers), hidden copies of the target, leakage of the future and overlapping groups. The plan offers to leave risky columns out.
- **Inspects the authors' code** without running it. It follows options, constants and loops to the value that is really used, and lists where the code differs from the paper.
- **Fills gaps from the code.** What the paper leaves open but the code answers can be taken over with one click. File and line stay with the value.
- **Draws the method as a graph**, including the parts that are missing.
- **Plans an experiment** with scikit-learn, PyTorch or the authors' own script. You see the origin of every setting before you approve it.
- **Trains the network the paper is about:** fully connected, residual or attention networks, with the paper's learning rate schedule, momentum, warm-up and label smoothing. They work on tables, so for images and text you run the authors' code.
- **Runs it in Docker** without network, without privileges and with limits, once per seed, with live logs.
- **Calculates the metrics itself** from the predictions. A number printed by a script is only a claim.
- **Tells you how many runs you need** before you start, from the tolerance and the known spread.
- **Decides by rules that you locked before the run:** `REPRODUCED`, `PARTIALLY_REPRODUCED`, `NOT_REPRODUCED`, `BLOCKED` or `INCONCLUSIVE`, with every criterion listed.
- **Checks itself.** A separate auditor calculates everything a second time and can object.
- **Exports** a report as HTML or PDF and a manifest as JSON.
- **Works in teams** with five roles, reviews, comments, quotas and an audit trail that shows tampering.

A failed run never counts as evidence against a paper.

## Screenshots

Every feature, step by step. The pump study in the pictures is synthetic and labelled as such, and the breast cancer table got three problems on purpose. The other projects use real papers. All experiments were really executed.

### 1. Start a project and read the paper

One project for each paper. Upload a PDF or give a DOI, an arXiv number or a link.

| | |
|---|---|
| ![Home, with everything that waits for you](docs/images/home.webp) **Home, with everything that waits for you** | ![All projects](docs/images/projects.webp) **All projects** |
| ![The paper, with a note on what was not read](docs/images/paper.webp) **The paper, with a note on what was not read** | ![The board of one study](docs/images/overview.webp) **The board of one study** |

### 2. Check what the paper says

Each value has its quote and page. What is missing or contradictory is named, and your corrections become new versions.

| | |
|---|---|
| ![Methodology and its versions](docs/images/methodology.webp) **Methodology and its versions** | ![All 69 results of one paper: search, tick, download as CSV](docs/images/results.webp) **All 69 results of one paper: search, tick, download as CSV** |
| ![The method as a graph, with contradictions](docs/images/graph.webp) **The method as a graph, with contradictions** |  |

### 3. Check the data and the code

Leakage, copied rows and record numbers are found before they spoil a result. The code is read, never run at this step.

| | |
|---|---|
| ![Copied rows and a hidden copy of the target are noticed](docs/images/dataset.webp) **Copied rows and a hidden copy of the target are noticed** | ![Paper and code side by side, each with file and line](docs/images/repository.webp) **Paper and code side by side, each with file and line** |
| ![One click opens the line](docs/images/source.webp) **One click opens the line** | ![What the paper leaves open can be taken from the code](docs/images/fill-gaps.webp) **What the paper leaves open can be taken from the code** |

### 4. Plan the experiment

The plan is filled in from the paper. Every setting shows where it comes from.

| | |
|---|---|
| ![Four kinds of networks, set up like the paper](docs/images/network.webp) **Four kinds of networks, set up like the paper** | ![Risky columns are named, one click leaves them out](docs/images/risky-columns.webp) **Risky columns are named, one click leaves them out** |
| ![What counts as reproduced is locked first, with advice on the number of runs](docs/images/criteria.webp) **What counts as reproduced is locked first, with advice on the number of runs** | ![The history of all experiments](docs/images/experiments.webp) **The history of all experiments** |

### 5. Run it and look inside

One isolated container for each seed.

| | |
|---|---|
| ![Ten runs with their metrics, time and memory](docs/images/experiment.webp) **Ten runs with their metrics, time and memory** | ![Output and files of one run](docs/images/logs.webp) **Output and files of one run** |
| ![Loss curve and confusion matrix of a residual network](docs/images/training.webp) **Loss curve and confusion matrix of a residual network** | ![ROC and precision-recall curves](docs/images/diagnostics.webp) **ROC and precision-recall curves** |
| ![Deep networks with and without shortcuts, compared](docs/images/compare.webp) **Deep networks with and without shortcuts, compared** |  |

### 6. Decide with evidence

Published and reproduced values, tolerance, interval and every single run in one picture.

| | |
|---|---|
| ![The decision and the independent check](docs/images/verification.webp) **The decision and the independent check** | ![Statistics and every criterion](docs/images/statistics.webp) **Statistics and every criterion** |
| ![The report, as HTML or PDF](docs/images/report-file.webp) **The report, as HTML or PDF** | ![An audit trail that shows tampering](docs/images/audit.webp) **An audit trail that shows tampering** |

### 7. Know how good the tool is, and work together

ReplicaLab measures itself and shows its first, fair scores beside the present ones.

| | |
|---|---|
| ![Reading results of 47 published papers](docs/images/evaluation.webp) **Reading results of 47 published papers** | ![Reading public code, and noticing problems in data](docs/images/evaluation-code-data.webp) **Reading public code, and noticing problems in data** |
| ![Eight agents, each with one task and few tools](docs/images/agents.webp) **Eight agents, each with one task and few tools** | ![Team, roles and limits](docs/images/team.webp) **Team, roles and limits** |
| ![Measured use of computing time](docs/images/usage.webp) **Measured use of computing time** | ![Search with ⌘K or Ctrl K](docs/images/search.webp) **Search with ⌘K or Ctrl K** |

### On every screen

| | |
|---|---|
| ![Light theme](docs/images/light.webp) **Light theme** | ![Home page](docs/images/landing.webp) **Home page** |

![Overview, methodology, verification and code on a phone](docs/images/mobile.webp)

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

**On a Mac:** use Docker Desktop with at least 6 GB of memory (Settings, Resources), and install uv with `brew install uv`. The sandbox images are built on your own machine, so they fit Apple silicon. I tested everything on Linux, so please open an issue if something is different on your Mac.

For PyTorch networks, also run `make image-torch` once. This image is large.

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
| Backend tests | 489 passed on SQLite with real Docker containers, 119 on PostgreSQL |
| Browser tests | 10 passed: the whole journey, choosing results, filling gaps, roles, keyboard, and every page in dark, light, tablet and phone size without accessibility violations found by axe-core |
| Controlled experiments with a known answer | 8 of 8 decided correctly |
| Settings from held-out synthetic documents | F1 0.977 |
| Problems put into five public datasets | 57 of 57 noticed, no false alarm on the untouched tables (version 1.2.0: 35 of 57) |
| Results of 47 papers and settings of 36 public scripts | See below |

**On real papers.** 44 machine learning papers were drawn at random in four sets, and their printed results were written down before the extractor saw them. Three famous papers came on top. The first run on a set is the fair number, because its errors were then used to improve the rules.

| Papers | Printed values | Right among the values found, first run | Found, first run | After the fixes |
|---|---|---|---|---|
| Set 1, 12 papers | 260 | 67% | 59% | 100% right, 100% found |
| Set 2, 8 papers | 357 | 94% | 42% | 100% right, 100% found |
| [Attention Is All You Need](https://arxiv.org/abs/1706.03762), [Deep Residual Learning](https://arxiv.org/abs/1512.03385), [Word2Vec](https://arxiv.org/abs/1301.3781) | 277 | 95% | 51% | 100% right, 100% found |
| Set 3, 12 papers, version 1.2.0 | 664 | 58% | 23% | 100% right, 100% found |
| Set 4, 12 papers, version 1.2.0 | 520 | 70% | 43% | |
| Set 4, improved reader | 520 | **79%** | **56%** | 99% right, 92% found |

So for a paper it has never seen, expect that about 4 of 5 numbers it shows are right, and that it finds a bit more than half of them. Sets 3 and 4 were harder than the earlier ones, and they showed that my old estimate ("nearly every number is right") was too good. The errors of set 4 are mostly fixed now, but no new set has been drawn since, so I cannot promise more than the bold row. **Always check the numbers before you use them.** The page and the quote are one click away.

**On real code.** The same method for the settings of training scripts, such as learning rate, optimizer, epochs and seeds:

| Scripts | Settings | Version 1.2.0 | New inspector, first run | After the fixes |
|---|---|---|---|---|
| 21 well-known scripts | 115 | 63% found, 96% right | used for the improvement | 100% found, 98% right |
| 15 drawn at random | 58 | 66% found, 93% right | **93% found, 98% right** | 100% found, 100% right |

### The idea of ResNet, trained here

The ResNet paper says that shortcuts keep very deep networks trainable. I tested this claim on a small public dataset, 1,797 handwritten digits, with the paper's optimizer, momentum, weight decay and batch size, and five seeds each:

| Network | Mean test error |
|---|---|
| 17 residual blocks (36 layers) | **2.11%** |
| The same 36 layers without shortcuts | 47.94% |
| 3 residual blocks (8 layers) | 2.17% |
| The same 8 layers without shortcuts | 2.22% |

Without shortcuts the deep network fails, and the shallow one does not. That is the paper's point. It is **not** a reproduction of its 6.43% on CIFAR-10: other data, other layers. ReplicaLab says so itself and decides `INCONCLUSIVE`.

Details: [testing](docs/TESTING_STRATEGY.md), [evaluation](docs/AI_EVALUATION_FRAMEWORK.md), [performance](docs/REPLICALAB_PERFORMANCE_REPORT.md).

## What it cannot do yet

- **Real papers still need your check.** About one in five numbers from a new paper is wrong, mostly a wrong metric or a wrong column. Numbers shown only in figures are never read. All 47 papers are from machine learning, and the expected values were not checked by a second person.
- The inspector reads Python only. Settings that arise while a program runs cannot be found by reading.
- No published paper has been reproduced with it from start to end yet. The translation, ImageNet and word vector experiments of the three papers above need GPUs and data that it does not handle.
- No GPU. PyTorch trains small networks for tables on the CPU. BLEU, perplexity and mAP are read from papers but cannot be calculated from a run.
- arXiv, Crossref, OpenAlex, GitHub and Hugging Face are tested with recorded or constructed answers, not live.
- Not tested on macOS or Windows.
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
