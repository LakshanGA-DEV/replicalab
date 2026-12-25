# Gap analysis

The repository was empty at the start, so every requirement began as "not implemented". This page
lists the gaps that remain after version 1.0.0. The finished parts are in the
[traceability matrix](REPLICALAB_MASTER_REQUIREMENTS_TRACEABILITY.md).

| Gap | Exists today | Consequence | How to close it | Test and acceptance | Priority |
|---|---|---|---|---|---|
| Real annotated papers | 12 synthetic documents, 3 real papers read by hand | Accuracy on real papers is unknown | 20 open-access papers, two annotators each, corpus format exists | Held-out scores with sources, agreement of the annotators | 1 |
| Published results in unusual tables | Tables with common metric names | Typing by hand | More metric names and table forms, or a language model with quote check | Numeric recall on the new corpus | 1 |
| Live provider calls | Recorded answers | A change at a provider is noticed late | Small nightly check with real calls | All providers answer, failure is reported | 2 |
| Test with people | Checklist and automatic checks | Unknown obstacles | Five people, plan in the [usability review](REPLICALAB_USABILITY_REVIEW.md) | Four of five finish | 2 |
| Screen reader, zoom | axe-core, keyboard | Unknown obstacles | Manual test with NVDA and VoiceOver | No blocking problem | 2 |
| Stronger isolation | Docker without privileges and network | A kernel flaw reaches the host | gVisor as runtime, worker on its own machine | Sandbox tests pass with it | 2, first for open registration |
| Password reset, email, second factor | Password, sessions, limits | An operator must help | Mail service, reset token, TOTP | Reset works once and expires | 2 |
| S3 files | Folder by checksum | Several hosts need a shared volume | Second class with the same five functions | Storage tests pass with it | 3 |
| GPU | Honest refusal | No large networks | Detect in the worker, `--gpus` per container, own image | Two jobs never share a GPU | 3 |
| Checkpoints inside a run | Seeds are kept | Long runs start again | Folder for checkpoints that survives the container | A killed run continues with equal result | 3 |
| Shared rate limits | In memory, per process | Limits multiply with processes | Table or Redis | Limit holds with two processes | 3 |
| Trace export, image scan | Trace numbers, component list | Fewer tools for operators | OpenTelemetry package, scanner in CI | Spans arrive, no critical finding | 3 |
