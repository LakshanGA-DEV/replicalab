# Research provider integrations

| Provider | Used for | Needs an account | Tested with |
|---|---|---|---|
| arXiv | Metadata, PDF, version of a preprint | No | A recorded real answer |
| Crossref | Metadata of a DOI | No. A contact address is polite. | A recorded real answer |
| OpenAlex | Open-access link, missing metadata | No | A recorded real answer |
| GitHub | Metadata, exact commit, archive | No. A token raises the limit. | Constructed answers in the documented format |
| Hugging Face | Dataset information, license, files | No, for public data | A recorded real answer |
| Kaggle | Dataset information and license | Yes | Missing credentials only |

Not verified: live calls from the automated tests. The development environment could not reach these
services from its shell. The first real call of an installation is therefore a test of its own.
Kaggle files are not imported. The person downloads the file and uploads it, after seeing the license.

## Common behaviour

One class (`providers/net.py`) handles all calls: fixed host per provider, 20 s timeout, size limit,
spacing between calls, up to three attempts with growing pauses, respect for `Retry-After`, and a
pause after repeated failures. The Usage page shows the state of each provider.

- One provider down does not stop the other. Crossref data without OpenAlex is still stored.
- If two providers disagree on a title or year, the paper shows a warning.
- If no open PDF exists, the record is kept and the person is asked for the file.
- The original identifier, address and arXiv version stay with the paper. A preprint and its journal
  version are not treated as the same text.
- The newest commit of a repository is not assumed to be the one of the paper. The page shows the
  commit and its date.
