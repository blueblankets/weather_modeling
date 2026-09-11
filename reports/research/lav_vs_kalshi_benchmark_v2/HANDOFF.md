# LAV versus Kalshi benchmark V2 handoff

## Status

Complete on branch `codex/lav-vs-kalshi-benchmark-v2` in isolated worktree
`.lav-vs-kalshi-benchmark-v2`. The user's dirty main checkout was not modified.

The pre-outcome seal is local commit `3fafa09`; the first complete score run is
local commit `5915155`. A remote push was attempted only for the seal and was
blocked by the environment because the remote destination was not approved.
No workaround push was attempted.

## Frozen primary result

- 31,412 decisions, 840 station-dates, eight stations.
- C0 RPS 0.09763; C1 RPS 0.09592; Kalshi midpoint RPS 0.05654.
- C1-minus-Kalshi +0.03938, 95% bootstrap interval +0.03512 to +0.04379.
- C1-minus-C0 -0.00170, interval -0.00262 to -0.00078.
- Exact-same-minute reference: 10,652 decisions; C1 0.09294 versus Kalshi
  0.05719.
- Expanded <=60m: 40,762 decisions; C1 0.09507 versus Kalshi 0.05393.
- Independent final audit: PASS.

## Artifacts

- `PREDECLARATION.md`: sealed rules and interpretation limits.
- `INPUT_MANIFEST.json`: frozen hashes; ZIP explicitly excluded as duplicate.
- `MARKET_METADATA_INVENTORY.json`: pre-score metadata-only coverage/mapping.
- `CONTRACT_MAPPING.json`: generic six-bracket semantics.
- `COVERAGE.json`: coverage and exclusions.
- `METRICS.json`: primary, exact, expanded, lag, station/time/month/delay scores.
- `DIAGNOSTICS.json`: center-error, dispersion-ceiling, temporal, and station clues.
- `paired_scores_v2.csv.gz`: deterministic 122,286-row paired audit table.
- `FINAL_AUDIT.json`: independent artifact-level recomputation.
- `REPORT.md`: result and interpretation.

Production scripts:

- `scripts/research/inventory_recovered_kalshi_lav_v2.py`
- `scripts/research/benchmark_lav_vs_kalshi_v2.py`
- `scripts/research/analyze_lav_vs_kalshi_v2.py`
- `scripts/research/audit_lav_vs_kalshi_v2.py`

Focused tests: `tests/test_benchmark_lav_vs_kalshi_v2.py`.

## Re-run order

From this worktree using the parent workspace virtual environment:

1. Run `benchmark_lav_vs_kalshi_v2.py`.
2. Run `analyze_lav_vs_kalshi_v2.py`.
3. Run `audit_lav_vs_kalshi_v2.py`.
4. Run the focused pytest file.

The recovered raw candle files are intentionally ignored and resolved from the
sibling main workspace at `data/external/legacy_gce_20260703/kalshi_1min`.
Their hashes are mandatory. Do not substitute the ZIP or restore legacy
Open-Meteo columns.

## Next work

Treat the market result as an informational diagnostic, not an execution
backtest. The next model task should be a causal intraday settlement-state and
time-varying-dispersion implementation. Preserve a morning-only evaluation to
separate forecast-input quality from late observation assimilation. Address
KMSY, KPHX, and KBOS explicitly rather than assuming one global LAV effect.

Prospective collection is still required for sequence-level reaction timing,
fills, book depth, and any alpha claim.
