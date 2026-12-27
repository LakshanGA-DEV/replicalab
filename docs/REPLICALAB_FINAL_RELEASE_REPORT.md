# Release report, version 1.3.0

1. **Capabilities.** Papers, methodology with evidence, data and code inspection, graph, plans,
   isolated experiments, verification, second check, reports, teams.
2. **Workflows.** All seven passed from start to end with the demonstration study, over HTTP, on the
   command line and in a browser. Details: [end-to-end validation](REPLICALAB_END_TO_END_VALIDATION.md).
3. **Scientific reliability.** Calculations agree with scikit-learn, statsmodels and SciPy. Eight of
   eight controlled experiments got the right decision. No published paper was reproduced yet. Residual networks
   trained on handwritten digits show the effect that the ResNet paper describes: 2.11% error with shortcuts and
   47.94% without, at 36 layers.
4. **Automatic extraction.** On 12 random published papers that it had never seen, 79% of the extracted table values
   were right and 56% of the printed ones were found (version 1.2.0 on the same papers: 70% and 43%). The goal of 90% right is
   not reached. Settings of unseen public scripts: 98% right, 93% found. F1 0.977 on held-out synthetic documents. Details:
   [evaluation](AI_EVALUATION_FRAMEWORK.md).
5. **Interface.** Unchanged design, four new functions. 31 pages, two themes, three sizes, no violation found by axe-core. No test with
   people and no screen reader.
6. **Security.** Attacks in the threat model were tried and stopped. Remaining risks are listed there.
7. **Performance.** About 40 requests per second for one process on two shared cores. A run of one
   seed takes about 2 s for the demonstration. See the
   [performance report](REPLICALAB_PERFORMANCE_REPORT.md).
8. **Data integrity.** Finished records are locked, the audit trail is chained, and a restored backup
   was identical.
9. **Operation.** Compose installation, health checks, metrics, backup, runbook, CI. Tested on one
   machine.
10. **Test results.** See the table in [TESTING_STRATEGY.md](TESTING_STRATEGY.md).
11. **Remaining risks.** Wrong or missing values from real papers when nobody checks them. A kernel
    flaw in the sandbox. Changes at outside providers.
12. **Remaining work.** [Gap analysis](REPLICALAB_GAP_ANALYSIS.md), in order of priority.
13. **Recommendation.**

| Kind | Verdict |
|---|---|
| Local development build | Ready |
| Release candidate for a trusted team | Ready to be tried |
| Production for the public | **Not ready.** Gates 4, 5 and 6 are open in the [release criteria](REPLICALAB_RELEASE_CRITERIA.md). |
