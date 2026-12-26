# Final requirements audit

The matrix with one row per requirement, its module, test, limit and status is
[REPLICALAB_MASTER_REQUIREMENTS_TRACEABILITY.md](REPLICALAB_MASTER_REQUIREMENTS_TRACEABILITY.md). It
covers all specifications, so it is not repeated here. This page answers the six questions of the
review.

**Product.** A person can go from a paper to a report without leaving the interface. This was done in
a browser with the demonstration study. With a real paper the way is the same, but more values have
to be typed in.

**Scientific reliability.** Metrics, statistics and decision rules agree with independent libraries
and with eight experiments of known outcome. About half of the
results of a new paper are found, and nearly all of those are right. Uncertain: how well this works outside
machine learning, and whether the default criteria suit every field. The researcher sets the criteria.

**Engineering.** All tests, type checks and builds passed on 26 December 2026. Numbers are in
[TESTING_STRATEGY.md](TESTING_STRATEGY.md).

**Security.** Isolation between projects and between code and host was attacked in tests and held.
Open: shared kernel, no outside test, no image scan, no second factor.

**Production.** It can be installed for a team that trusts its members. For open registration by
strangers, first follow the list in the [security review](REPLICALAB_SECURITY_RELEASE_REVIEW.md).

**Remaining gaps.** They are listed with reasons and priorities in
[REPLICALAB_GAP_ANALYSIS.md](REPLICALAB_GAP_ANALYSIS.md).
