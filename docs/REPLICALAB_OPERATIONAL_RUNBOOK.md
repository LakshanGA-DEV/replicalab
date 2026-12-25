# Runbook

`dc` stands for `docker compose`. Start with `dc ps` and `dc logs --since 15m`.

| Situation | How to notice | What to do |
|---|---|---|
| **Site does not answer** | Proxy shows 502 | `dc ps`. Restart `web`. If the page loads but says that the server cannot be reached, continue with the API. |
| **API not ready** | `/health/ready` gives 503 | Database: `dc logs db`. Storage: `df -h`, rights of the volume. Then `dc restart api`. Nothing is lost: open work is in the database. |
| **Database down** | API logs show connection errors | `dc restart db`. If data is damaged, restore. Workers continue by themselves when it is back. |
| **Queue grows** | Usage page, `replicalab_queue_depth` | Is a worker online? Are jobs larger than the worker? Raise its limits or start another one. |
| **Worker gone** | "No worker is online" | `dc logs runner`. After the lease (60 s) another worker continues with the open seeds. |
| **Sandbox not ready** | Usage page names the reason | `docker images \| grep runner`, then `make images`. Check `DOCKER_GID`. |
| **Disk full** | Alarm, uploads fail | `replicalab purge`, `docker image prune`. Then add space. Do not delete files in the storage folder by hand. |
| **Paper provider down** | Usage page shows "Failing" | Nothing. People can upload PDFs. Calls start again by themselves. |
| **Language model down** | Papers show a warning | Nothing. Fixed rules still work. |
| **Experiment failed** | Experiment page | Read the log of the seed. Memory: raise the limit in a new version. Missing package: another image. The failed one stays in the history. |
| **Backup needed back** | | See Restore in [PRODUCTION_OPERATIONS.md](PRODUCTION_OPERATIONS.md) |

## Security incident

1. Stop new runs: `dc stop runner`. Close registration.
2. Save the logs and a backup before changing anything.
3. End all sessions: `DELETE FROM user_sessions;`
4. Change the database password and all provider keys.
5. Run `replicalab verify`. It names changed files and broken audit chains.
6. If code left the sandbox, treat the host as lost and rebuild it.
7. Inform the people whose projects are affected.

## Request to delete data

- A person can delete the account in Settings. Name and email are removed. Entries in audit trails keep
  a neutral label.
- An owner deletes a project in its settings. After that run `replicalab purge --days 0` to erase its
  records. Files that nobody else uses are removed by the first purge a day later.
- Old backups still contain the data until they rotate (14 backups). Tell the person this.

## Lost password

There is no reset by mail. An operator sets a new password hash in the database after checking the
identity:

```bash
dc exec api python3 -c "from replicalab.core.security import hash_password; print(hash_password(input()))"
```
