# Release criteria

## Releases

| Release | Contents | State |
|---|---|---|
| A, functional core | Paper, methodology with evidence, data and code inspection, plan, isolated execution, metrics, decision, report, projects, tests from start to end | Reached |
| B, research platform | Extended statistics, second check, benchmarks, eight agents, outside providers, provenance, teams, usage, scheduling | Reached, with two open points: real annotated papers and live provider calls |
| C, production platform | Monitoring, backup and restore, performance, security review, accessibility, deployment guide, runbook, CI, test with real people | **Not reached** |

Release C is missing: a test with real users, a deployment on real infrastructure with its own
monitoring, an image scan, an outside security test, and a check with a screen reader.

## Gates

| Gate | Requirement | Result | Evidence |
|---|---|---|---|
| 1 Function | All critical workflows work | Passed | [End-to-end validation](REPLICALAB_END_TO_END_VALIDATION.md) |
| 2 Science | Calculations and decisions are validated | Passed for calculations and decisions. Extraction from real papers is not validated. | [Statistics](STATISTICAL_VALIDATION_PROTOCOL.md), [Evaluation](AI_EVALUATION_FRAMEWORK.md) |
| 3 Data | History and origin are preserved | Passed | `test_history_cannot_be_rewritten`, `test_tampering_with_the_audit_trail_is_found`, restore drill |
| 4 Security | Critical tests pass, risks are written down | Passed for a trusted team. Not enough for open registration by strangers. | [Security review](REPLICALAB_SECURITY_RELEASE_REVIEW.md) |
| 5 Use | Main workflows are usable and accessible | Partly. Automatic checks passed, no people were asked. | [Usability](REPLICALAB_USABILITY_REVIEW.md) |
| 6 Operation | Deployment, monitoring, backup and recovery are written down and tested | Passed on one machine. Never deployed on a server. | [Operations](PRODUCTION_OPERATIONS.md) |
| 7 Documentation | Status, limits, evidence and release notes are complete | Passed | [Status](IMPLEMENTATION_STATUS.md), [Changelog](../CHANGELOG.md) |

A release is blocked when a critical gate (1 to 4) fails for its purpose. For a production release,
gates 4, 5 and 6 are open.
