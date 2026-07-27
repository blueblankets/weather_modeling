# Sealed July Market-Prior Holdout Audit

## Verdict

The locked `market_prior_weather_correction_v1` policy is **not verified**.

The authoritative cloud attempt failed closed during lineage validation, before
the confirmatory evaluator ran:

- Attempt: `20260727T005344Z-noaa-native-collector-1`
- GCS prefix:
  `gs://kalshi-weather-research-noaa-native-20260712/market-prior-holdout/attempts/20260727T005344Z-noaa-native-collector-1/results/`
- NOAA collection: complete, 5,833/5,834 jobs successful or previously complete
- Kalshi market enumeration: complete, 300/300 station-dates settled
- Exact one-minute quote coverage: 263/300 station-dates
- Prediction coverage: 300/300 station-dates
- Lineage status: failed (`2`)
- Evaluation status: not run (`99`)

The failure is real and must not be relabeled as a passing holdout. Five
weather-label values in the generated prediction artifact disagreed with
Kalshi's settled expiration values.

## Five Label Conflicts

All five conflicts are Houston/Hobby (`KXHIGHTHOU`, `KHOU`):

| Event date | Prediction artifact label | Kalshi settlement |
|---|---:|---:|
| 2026-07-02 | 92 F | 96 F |
| 2026-07-03 | 95 F | 98 F |
| 2026-07-04 | 95 F | 99 F |
| 2026-07-05 | 96 F | 98 F |
| 2026-07-06 | 96 F | 98 F |

Kalshi's public series metadata points to NWS `CLIHOU`; the NWS report names
the location Houston/Hobby Airport. The repository's current
`data/external/acis_KHOU_daily.csv` agrees with all five Kalshi settlements.
The incorrect values therefore entered the cloud prediction artifact through
an inconsistent or stale ACIS label state, not through a different Kalshi
settlement station. The exact stale-file cause cannot be proven because the
cloud attempt did not preserve its fetched ACIS files in the immutable result
bundle.

This also exposes a broader weakness: the rolling simulation assigns ACIS
observations a synthetic 48-hour availability time. It does not preserve the
historical ACIS response or revision timestamp. Future causal simulations
should use Kalshi's public `settlement_ts` and `expiration_value` for every
market-era outcome, and should archive the raw market record and retrieval
timestamp.

## Frozen-Policy Sensitivity

For economic diagnosis only, the frozen evaluator was rerun locally with the
single aggregate lineage flag suppressed. No policy, model, threshold, quote,
fee, prediction, or trade-selection parameter was changed. This is **not** a
confirmatory result because the official lineage gate failed.

- Trades: 48
- Event dates traded: 21
- Net taker PnL: **+$2.85**
- Mean PnL per trade: +$0.0594
- Date sign-flip p-value: **0.2021**
- Three-day moving-block p-value: **0.1850**
- 95% date-bootstrap total-PnL interval: **[-$3.87, +$8.98]**

Even under this favorable diagnostic treatment, both pre-registered p-values
miss 0.05. The locked policy is economically positive but statistically
unverified and cannot satisfy its success rule.

The separate base weather-only policy produced 298 trades and -$1.359 with a
one-sided date sign-flip p-value of 0.570. It is also falsified for this window.

## Preserved Evidence

- `cloud_run_status.json`: authoritative stage exit codes
- `holdout_lineage.json`: hashes, coverage, and violation counts
- `holdout_market_manifest.json`: exact quote and settlement coverage
- `native_lineage_violations.csv`: fail-closed violation summary
- `diagnostic_holdout_result.json`: explicitly non-confirmatory sensitivity

The untouched next test must use a newly locked policy and data not used to
select it. July 1-25 may not be appended, rescored, or reused to rescue either
policy.
