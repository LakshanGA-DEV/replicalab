# Deployment guide

ReplicaLab has not been deployed to a public server. The compose installation below was built and
tested on one machine: all services started, and the browser tests for the complete journey passed
against it. The base images were local replacements for the ones named in the files, because the
registry was not reachable there. The CI workflow builds with the named images.

## What you need

- A Linux host with Docker and the compose plugin. Start with 4 CPU cores, 8 GB of memory and 50 GB
  of disk. Experiments need more, according to their limits.
- A domain and a proxy with TLS.
- PostgreSQL with UTF-8 encoding. The compose file contains one.

A platform that only runs functions or static pages is not suitable for the API and the workers. The
execution worker needs a Docker engine.

## Steps

```bash
git clone https://github.com/LakshanGA-DEV/replicalab && cd replicalab
cp .env.example .env            # set POSTGRES_PASSWORD, PUBLIC_URL, DOCKER_GID
sudo install -d -o 10001 -g 10001 /var/lib/replicalab/runtime
make images                     # the sandbox image
docker compose build
docker compose up -d --wait
```

The web server listens on `127.0.0.1:3000`. Put the proxy in front of it. Example for Caddy:

```
replicalab.example.org {
  request_body { max_size 60MB }
  reverse_proxy 127.0.0.1:3000 { header_up X-Forwarded-For {remote_host} }
}
```

The proxy must overwrite `X-Forwarded-For`, because the login limit uses that address. Sign in, open
Usage and check that one worker is ready. Then run a demonstration project.

After the first accounts exist, set `REPLICALAB_REGISTRATION_OPEN=false` if the installation is private.

## Services

| Service | Network | Rights |
|---|---|---|
| `web` | Private, port 3000 on the host | No capabilities |
| `api` | Private and internet | Read-only system, user 10001 |
| `worker` | Private and internet | The same. Reads papers. |
| `runner` | Private only | The same, plus the Docker socket |
| `db` | Private only | |

## Settings

All settings are variables with the prefix `REPLICALAB_`. The full list with defaults is
`backend/replicalab/core/config.py`. Outside development the application refuses to start with SQLite,
without `COOKIE_SECURE=true` or with the process sandbox.

With `REPLICALAB_REGISTRATION_OPEN=false` only people with an open project invitation can register.

| Environment | Database | Sandbox |
|---|---|---|
| `development` | SQLite is enough | Docker, or process for templates |
| `testing` | SQLite or PostgreSQL | Process, and Docker for its own tests |
| `staging`, `production` | PostgreSQL | Docker |

## Updates and going back

1. Make a backup as described in [PRODUCTION_OPERATIONS.md](PRODUCTION_OPERATIONS.md).
2. `git pull`, `docker compose build`, `docker compose up -d --wait`. The API applies migrations on start.
3. To go back, stop the services, restore the backup into an empty database and start the old images.
   Migrations are not reversed in place.

## Growing

- More experiments: raise `REPLICALAB_WORKER_CPU` and `REPLICALAB_WORKER_MEMORY_MB`, or start more
  runners. Runners on other hosts need the database and the same storage folder.
- More readers: start the API with `--processes 2` or more. Each process counts rate limits for itself.
- Measured limits are in [REPLICALAB_PERFORMANCE_REPORT.md](REPLICALAB_PERFORMANCE_REPORT.md).
