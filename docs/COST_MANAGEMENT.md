# Cost management

## Before a run

The plan shows an estimate of CPU time with a range, memory and storage, from the size of the data and
the kind of model. It is an order of magnitude and is labelled as an estimate. For the authors' code
nothing is known, so the limits are used as the worst case.

An experiment above the project's threshold (1800 CPU seconds unless changed) needs a second
confirmation. An experiment that does not fit into the remaining quota is refused with the reason.

## Measured

| What | From | Shown |
|---|---|---|
| CPU time, wall time, peak memory | Each run | Run details, Usage |
| Stored bytes | Each artifact | Usage |
| Tokens in, out and cached, number of requests | The answer of the provider | Usage |
| Cost of a model call | `config/llm_pricing.yaml`, filled in by the operator | "Estimated" |
| Cost reported by the provider | The answer, if it contains one | Stored separately |

ReplicaLab ships without prices. A model that is not listed has no estimate instead of a wrong one.
Local execution has no cloud charge, and the page says so.

## Quotas

Per organization: experiments at the same time (2), CPU seconds per month (36,000) and model tokens per
month (1,000,000). Per project: CPU seconds per month. Administrators get a notification at 80%.
Running experiments are never stopped by a quota.

Administrators can also set a monthly CPU limit for each person. 0 means that there is none. The person
who approves an experiment uses the quota.

## Savings

Equal files are stored once. The same PDF in one project is recognised. Methodology is extracted once
per paper version and extractor version. A model is asked only about fields that are still missing.
