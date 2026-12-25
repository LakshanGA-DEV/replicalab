# Operations

## Health

| Address on the API | Meaning |
|---|---|
| `/health/live` | The process answers |
| `/health/ready` | The database answers and the storage folder can be written. Otherwise 503. |
| `/metrics` | Numbers for Prometheus. Not forwarded by the web server. |

Metrics: requests by route and status, response times, provider calls, queue depth, workers online and
stored bytes.

Suggested alarms: not ready for 2 minutes, no worker online for 5 minutes, queue growing for 15
minutes, more than 2% answers with status 5xx, disk above 80%.

## Logs

One JSON object per line with time, level, message and `trace_id`. A user can read the identifier in an
error message. Searching for it shows the request, its job and the worker's lines. Passwords, tokens
and keys are masked. Paper text and data are not logged.

OpenTelemetry export is not built in. The identifier can be taken from the header `X-Request-Id`.

## Backup

```bash
mkdir -p backups && sudo chown 10001 backups
docker compose run --rm -v "$PWD/backups:/backups" api replicalab backup /backups --keep 14
```

The backup contains the database, all files and a manifest with checksums and row counts. The database
is saved first. Files never change, so every file a row needs is included. Copy the folder to another
place, and encrypt it there: it contains private data.

Suggested targets, to be adjusted: at most 24 hours of lost work (one backup per day) and at most 1
hour until the service runs again.

## Restore

Restore only into an empty database and an empty storage volume:

```bash
docker compose run --rm -v "$PWD/backups:/backups" api replicalab restore /backups/replicalab-<time>
docker compose run --rm api replicalab verify
```

`restore` checks the checksums of the backup first and compares row counts afterwards. `verify` reads
every file again and recalculates every audit chain.

`make restore-drill` does all of this with two PostgreSQL databases. It was run on 25 December 2026
with a demonstration project: 65 files, no difference in any table, backup 1 s, restore and check 2 s.
Repeat it with your own data, and note the time.

## Retention

Run `replicalab purge --days 30` once a day. It erases projects that were deleted more than 30 days
ago, files nobody refers to, old sessions, and finished jobs and read notifications after 90 days.

## Dependencies

`uv.lock` and `package-lock.json` fix all versions. `make audit` compares them with known
vulnerabilities, also in CI. `make sbom` writes the list of components. Update with
`uv lock --upgrade` and `npm update`, then run all tests.

One finding is accepted: CVE-2026-137940 in Pillow 13.0.0, a crash in the division of `ImageMath`. No
fixed release existed on 25 December 2026. ReplicaLab does not use Pillow itself. It comes with
pdfplumber and reportlab. Remove the exception in the `Makefile` when a new version is out.

Container images are not scanned. Add a scanner of your choice to the registry or the CI.

## Releases

CI checks style, types, tests on SQLite and PostgreSQL, the sandbox, the build, the browser journey,
known vulnerabilities and the compose installation. It never deploys. Deployment is a decision of a
person.
