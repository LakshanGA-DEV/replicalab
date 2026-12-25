# Performance report

Measured on 25 December 2026 on one virtual machine with 2 CPU cores (Xeon, 2.3 GHz) and 8 GB of
memory. Server, database, workers, web and the measuring program shared these two cores. The numbers
describe this machine. They are not a promise for another one.

## API under parallel readers

Compose installation with PostgreSQL 16, one API process. Each reader sends the next request as soon as
the answer arrives, which is much more than a person does. 10 seconds per level.
Command: `make load`.

| Parallel readers | Requests per second | Median | 95% | 99% | Errors |
|---:|---:|---:|---:|---:|---:|
| 1 | 41 | 26 ms | 49 ms | 60 ms | 0 |
| 10 | 41 | 245 ms | 526 ms | 607 ms | 0 |
| 25 | 37 | 669 ms | 1.2 s | 1.5 s | 0 |
| 50 | 38 | 1.4 s | 2.3 s | 2.7 s | 0 |

One process answers about 40 requests per second here. More readers wait, but nothing fails. The page
of one person causes 3 to 6 requests. The slowest route is the list of verifications (48 ms alone).

## Whole operations

Development installation with SQLite, one worker, Docker sandbox. Command: `make measure`.

| Operation | Time |
|---|---:|
| One paper of 2 pages until it can be reviewed, including up to 1 s of waiting for the worker | 1.3 s |
| 9 papers sent at the same moment, all finished | 9.0 s |
| 32 published papers, complete import with storage and check | 0.9 to 10.1 s, median 2.3 s |
| Upload and analysis of a table with 40 MB and 563,387 rows, through the web server | 9.2 s |
| Draft of a plan | 11 ms |
| Approval | 18 ms |
| 4 experiments with 3 seeds each, from the first plan to the last decision | 32 s |
| One seed (200 trees, 2,000 rows), including the start of the container | about 2.1 s |
| HTML and PDF report | 85 ms |

## Pages in the browser

Chromium on the same machine, empty cache, no network delay.

| Page | First content | Largest content | Layout shift | Transferred |
|---|---:|---:|---:|---:|
| Landing | 572 ms | 572 ms | 0 | 307 KB |
| Dashboard | 248 ms | 408 ms | 0 | 491 KB |
| Project overview | 400 ms | 532 ms | 0 | 507 KB |
| Verification | 368 ms | 612 ms | 0 | 518 KB |
| Graph | 300 ms | 380 ms | 0 | 585 KB |

## Limits

| Limit | Value |
|---|---|
| PDF | 25 MB, 120 pages |
| Table | 50 MB. 40 MB was tested. |
| Code archive | 50 MB, 200 MB unpacked, 5,000 files |
| Seeds per experiment | 50 |
| Time per seed | 600 s by default, 24 h at most |
| Parallel experiments | 2 per organization by default, and the free CPU and memory of the workers |
| GPU | None |
| Workers | Two at the same time were tested for the queue. Several hosts were not tested. |

## Not measured

Many people in different projects, a database with thousands of projects, long experiments, memory use
over days, and access over a slow network.
