# Post-score settlement-lineage review

Review date: 2026-10-29  
Experiment: `causal_market_prior_exact_minute_v1`  
Board task: #24  
Scored result commit: `ada3ad45b986f66044a65d292d0c3f34f552beb4`  
Pinned input SHA-256: `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`

## Correction

A post-score review of the pre-score board messages #371 and #373 found that
the requested settlement-source/version check had not been completed before
candidate scoring. The run should have remained **NO_SCORE for
contract-market interpretation** until that gate was satisfied. The scorer's
saved numeric result is retained for auditability; its `INCONCLUSIVE` verdict
applies only to its predeclared metric gates against the pinned benchmark labels.
It cannot establish either an edge or no edge against settled Kalshi contracts.

## Evidence reviewed

The pinned decomposition artifact contains event date, station, contract
TICKERS, `settlement_temperature_f`, bracket outcomes, quotes, and weather
probabilities. It does not include per-event immutable rule hashes, the
controlling source/site and climate-date mapping, a source record's finality,
revision/issue time or payload hash, or exchange-side receipt/adjudication
identity. The upstream root-cause audit verified that its stored label and
captured payout select the same bracket and reconstructed contract semantics;
that does not bind the exact source version available to or used by the exchange.

The historical ASOS CLI settlement-version audit (`codex/asos-cli-version-audit-v1`,
commit `188e9bc`, task #12) remains **PARTIAL / NO-GO**. Its report records that
captured rules at KAUS, KDEN, and KLAX do not bind an exact CLI product plus
latest-revision instruction; correction order remains unresolved for KAUS,
KMSY, and KSEA; and exchange-side receipt/version or adjudication is not
established. The exact-minute sample includes all eight stations, including
those with unresolved bindings. The benchmark's own label-to-payout bracket
agreement is therefore insufficient to clear this lineage gate.

## Interpretation and next gate

- Keep the stored metrics, report, and scorer verdict unchanged as a record of
  what the frozen computation produced.
- Treat the computation as an exposed-label diagnostic only. Project status for
  settlement-matched/contract-market scoring is **NO_SCORE**.
- Do not promote, trade, or use this result as evidence that the weather model
  beats, ties, or loses to Kalshi.
- Do not retune this candidate on the exposed dates. Any future market evaluation
  needs the exact event rule/source mapping and final source record, plus the
  exchange settled outcome/adjudication cross-check under the project's gate.
  Historical source availability is not inferred from the LAV 30-minute lag.

This addendum corrects interpretation and process status only. The original
metrics bytes and scorer run were not changed or rerun.
