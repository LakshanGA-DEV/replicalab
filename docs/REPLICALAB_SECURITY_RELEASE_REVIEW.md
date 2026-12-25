# Security release review

The threat model and the list of attacks are in [SECURITY_THREAT_MODEL.md](SECURITY_THREAT_MODEL.md).
This page is the checklist for version 1.0.0.

| Area | Finding | Evidence |
|---|---|---|
| Sign-in | Argon2, random session tokens, same answer for unknown accounts, limited attempts | Tested |
| Permissions | Checked in the API for each route | Tested on every project route |
| Project and organization isolation | 404 for strangers, also for files, reports and artifacts | Tested |
| Uploads | Type by content, size while reading, archives with limits | Tested |
| Outside addresses | Only public, checked at connection time and on each redirect | Tested |
| Instructions inside papers | Text is only data. A model has no tools. | Tested with rules and scripted model answers |
| Repository code | Runs only in Docker. Never in the API or a paper worker. | Tested |
| Container | No network, no privileges, limits | Tested with hostile scripts |
| Secrets | Environment only, masked in logs, none in the repository | Tested, and the repository was searched before release |
| Dependencies | `pip-audit`: one accepted finding. `npm audit`: none. | Run on 25 December 2026 |
| Container images | **Not scanned** | |
| Reports | Text is escaped. Shown without scripts. | Code review |
| Logs | No passwords, tokens or file contents | Tested |
| Rate limits | Per process, in memory | Tested with one process |
| Resource exhaustion | Limits for uploads, PDF reading, runs, queue per organization | Tested |

An uploaded repository could not, in these tests, read host credentials or application secrets, reach
the network or other services, exceed its limits, change other files, or read data of another person.

## Before a public installation

1. HTTPS in front, `PUBLIC_URL` with `https://`.
2. Execution worker on its own machine, or gVisor as the Docker runtime.
3. Close the registration after the first account: `REPLICALAB_REGISTRATION_OPEN=false`. Invited
   addresses can still register. Addresses are not confirmed by mail, so invite only over a channel you trust.
4. Encrypted disk, backups on another machine.
5. Image scan and an outside penetration test.
