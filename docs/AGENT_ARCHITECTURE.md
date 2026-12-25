# Agent architecture

An agent here is a role with one task, a typed input and output, a fixed list of tools and limits. The
code is in `backend/replicalab/agents`. By default all agents work with fixed rules. The Research
Analyst can use a language model for missing fields.

| Agent | Task | Tools | Attempts, time |
|---|---|---|---|
| Research Analyst | Read the paper, write the methodology with evidence | `extract_paper` | 2, 300 s |
| Methodology Auditor | Find contradictions, impossible values and quotes that are not in the paper | `read_methodology`, `metric_range` | 1, 300 s |
| Repository Inspector | Read code and compare it with the methodology | `inspect_snapshot` | 1, 300 s |
| Dataset Analyst | Profile the data and look for leakage | `read_dataset` | 1, 300 s |
| Experiment Planner | Write a configuration. It cannot approve or start it. | `draft_experiment` | 1, 300 s |
| Execution Controller | Run an experiment that a person approved | `run_approved_experiment` | 1, limited by the plan |
| Verification Analyst | Apply the locked protocol | `compute_verification` | 1, 300 s |
| Independent Auditor | Recompute from files and object | `audit_from_stored_files` | 1, 300 s |

The current limits, versions and failure conditions of all agents are shown on the Agents page and at
`GET /agents`, directly from the code.

## Rules the runtime enforces

- An agent gets only its own tools. A request for another tool fails and is logged.
- Input and output are validated. An invalid output is a failure, not a result.
- Agents cannot call agents. The order is fixed in the services, so there are no loops.
- Every run is stored with version, mode, input, output, attempts, duration, error and trace.
- Any unexpected error ends the run as failed.
- Only a person can approve a methodology, a protocol or an experiment.

Tests: `test_agents_log_failures_and_cannot_use_other_tools`,
`test_execution_controller_refuses_unapproved_experiments`.

## Independence of the auditor

The auditor does not read the conclusion of the Verification Analyst before it has its own. It uses
scikit-learn instead of the platform's formulas and has its own copy of the decision rules. It shares
the stored files and the published values, so it cannot find a mistake in those.
