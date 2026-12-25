# Data governance

| Class | Examples | Who can read it | Kept |
|---|---|---|---|
| Public research metadata | Title, authors, DOI | Project members | With the project |
| Uploaded documents | PDFs | Project members | With the project |
| Research annotations | Corrections, comments, reviews | Project members | With the project, all versions |
| Private datasets | Tables | Project members, sandbox of the project's experiments | With the project |
| Code snapshots | Archives | Project members, sandbox | With the project |
| Configurations, protocols, decisions | | Project members | With the project, cannot be changed |
| Logs and artifacts | Output, predictions, models | Project members | With the project, also of failed runs |
| Audit events | Who did what and when | Project members | With the project |
| Personal data | Name, email, password hash, sessions | The person, and members of shared projects (name, email) | Until the account is deleted |
| Usage | CPU time, tokens | Members of the organization | With the organization |

Nothing is public by default, and there are no public links.

## Deletion

| What | How | When it is gone |
|---|---|---|
| Temporary uploads | Removed after the request. Leftovers on worker start. | At once, at most one hour |
| Working folders of runs | Removed after collection | At once |
| Project | Owner confirms with the name | Invisible at once, erased by `purge` after 30 days |
| Files | No record refers to them | Next `purge`, at least one day old |
| Account | In Settings, with the password | At once. Owned projects without other members are deleted too. |
| Sessions | Expired | Next `purge` |
| Backups | Rotation | After 14 backups |

Finished experiments cannot be deleted one by one, because that would hide unwelcome results. The only
way is to delete the project.

## Export

Any member can download a project as a ZIP with all records as JSON and one manifest per decision.
Files are not in the ZIP. They can be downloaded one by one.

## Versions

Papers, methodologies, datasets, snapshots, configurations, protocols, decisions and reports all have
versions. Old ones stay visible.

## Open points

There is no automatic retention for old projects, no encryption by the application, and no legal
review of these rules.
