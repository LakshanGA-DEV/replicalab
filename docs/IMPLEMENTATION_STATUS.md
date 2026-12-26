# Implementation status

Version 1.2.0, 26 December 2026. One line per requirement is in the
[traceability matrix](REPLICALAB_MASTER_REQUIREMENTS_TRACEABILITY.md). This page is the short version.

## Works and is tested

The complete way from a PDF to a report. Extraction with evidence, corrections as versions, leakage
checks, code inspection, graph, plans, isolated runs, repeated seeds, statistics, locked criteria,
second check, HTML and PDF, manifests, teams, quotas, audit trail, backup and restore.

## Works with limits

| Part | Limit |
|---|---|
| Extraction from real papers | On papers it had never seen, 94% to 95% of the extracted table values were right and 42% to 51% of the printed ones were found. Check them, and type in what is missing. Equations and pictures are not interpreted. |
| arXiv, Crossref, OpenAlex, GitHub, Hugging Face | Tested with recorded or constructed answers, not live |
| Language model | Tested with a local server that gives scripted answers. No real model was evaluated. |
| PyTorch | Fully connected, residual and attention networks for tables, on the CPU. They follow the idea of a paper, not its exact layers. |
| BLEU, perplexity, mAP | Read from papers and shown. Runs save class predictions, so these cannot be calculated or chosen as a target. |
| Authors' code | Python scripts that write their predictions to a file. Packages must be in the image. |
| Data | CSV and TSV up to 50 MB, separated by comma, semicolon or tab, saved as UTF-8 with decimal points |
| Checkpoints | A stopped experiment continues with the next seed. A single run starts again. |
| Files | A shared folder. No S3. |

## Does not exist

- GPU runs. A request for a GPU is refused with this reason.
- Kaggle download. Only information, and only with an account.
- Network access during a run.
- Search by meaning over papers (embeddings).
- Email, password reset, second factor.
- Export of traces to OpenTelemetry. Scan of container images.

## Never done

A reproduction of a published paper. The central claim of the ResNet paper was tested on a small dataset, which
is not a reproduction of its numbers. A test with real users. A deployment on a server. A penetration
test from outside. An evaluation with annotations made or checked by other people.

## Simulated for development

The demonstration study (paper, data and code) is synthetic and labelled in every place where it
appears. Its runs and numbers are real. Nothing else in the application is simulated.
