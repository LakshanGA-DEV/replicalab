# Execution infrastructure

## What happens after approval

1. The approval, the runs (one per seed) and the job are written in one transaction.
2. A worker with enough free CPU and memory leases the job.
3. The worker checks the checksums of data and code and writes an input folder.
4. For each seed it starts one container, streams the log and watches time and disk.
5. It collects regular files from the output folder, checks sizes and stores them by checksum.
6. Metrics are computed from `predictions.csv`. The verification job follows.

A container that starts is not a success. A run is complete only if the process ended with code 0 and
the predictions are valid.

## Contract for a script

The script gets the arguments the researcher wrote. `{data}`, `{output}` and `{seed}` are replaced.

| File | Content | Needed |
|---|---|---|
| `predictions.csv` | `y_true`, `y_pred`, and `score_<class>` for each class if available | Yes |
| `metrics.json` | Numbers the script calculated itself. Compared, not trusted. | No |
| `curves.csv` | `step`, `name`, `value` | No |

The output folder is also in the environment variable `REPLICALAB_OUTPUT`.

## Images

| Image | Content |
|---|---|
| `replicalab/runner-sklearn` | Python 3.12, NumPy, pandas, SciPy, scikit-learn with fixed versions |
| `replicalab/runner-torch` | The same with PyTorch (CPU) |

The digest of the image, the Python and package versions, the processor and the limits are stored with
the experiment. To support other packages, build an image with another requirements file and set
`REPLICALAB_RUNNER_IMAGE`.

## Limits per run

CPU cores 1, memory 1024 MB, time 600 s, disk 512 MB, 128 processes, artifacts 100 MB. All can be
changed in the plan. Larger plans need a second confirmation of the cost.

## Two sandboxes

`docker` is the supported one. `process` runs the built-in templates in a child process for development
without Docker. It refuses repository code, and the settings refuse it outside development.
