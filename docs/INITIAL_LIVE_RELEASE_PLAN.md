# Initial live release plan

Current build date: 2026-12-14. The system is not yet approved to publish a real forecast. The next planned monthly cycle is:

- Data collection and source-health audit: through 2026-12-30.
- First release cutoff: 2026-12-31 23:59 UTC.
- First target interval: 2027-01-01 through 2027-01-31 UTC.
- First outcome resolution window: after 2027-01-31 closes and authoritative sources have published enough evidence; some monthly macro indicators will resolve later because of release lags.

Before publication, require:
1. Live source connectivity tested and raw response snapshots preserved.
2. At least one authoritative source and one fallback for each forecast question.
3. Frozen operational definitions and outcome rules.
4. Candidate forecasts compared with base-rate/persistence baselines.
5. Full forecast ledger, evidence manifest, model version, code hash, and UTC cutoff.
6. Human review of ambiguous or high-impact claims.

If any requirement fails, publish a data-readiness report rather than fabricate forecasts. Initial live release should contain a small set of resolvable questions, not an unbounded narrative about everything that may happen.
