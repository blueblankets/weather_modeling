# Frozen #45 online-width market-RPS screen with C1 fallback

Status: **NO ADVANCE** (scored 2026-11-04; exposed retrospective evidence).

## Objective and candidate

This single saved-output screen asked whether Researcher 4 task #45's
already-weather-gated online hierarchical width candidate improves Kalshi
bracket probabilities. It did not refit or tune the candidate. On the 29,979
market keys with frozen #45 predictions, the score uses the saved B location
and #45 candidate scale. On the exact remaining 1,433 keys (all KLAX across 34
station-dates), it uses the existing corrected C1 probability vector. The
family-B comparator uses the same C1 fallback on those keys.

## Frozen inputs and coverage

- Candidate: task #45 result commit
  `84a780584ff1d11c6ac65779a86c3a8f5cef8f5c`; prediction SHA-256
  `70b12a3d69d89b48e9a18cbc27b1aa872ab2a266dafd6567053ecd93984938bc`.
- Family B: commit `82ca1ebbe6acee3c9b9782fe2447e1a038d6ee04`; prediction
  SHA-256 `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.
- Market rows: commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`; SHA-256
  `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`.
- Population: exactly 31,412 decisions, 840 station-dates, eight stations;
  all keys covered with exactly 1,433 predeclared C1 fallback rows.
- Fallback key-set SHA-256:
  `b8d42d8781757d5580dd922e4566aef7f6a5e1fa5286110b2179f2fef2060229`.
- Mapping: corrected D011. C1 and normalized midpoint RPS were reconstructed
  from the source rows as integrity checks.

## Results

Scores are averaged within station-date and then equally weighted across
stations. The frozen candidate policy reached RPS `0.087711`, versus `0.088533`
for family B with the same fallback, `0.088204` for C1, and `0.056540` for the
normalized Kalshi midpoint.

| Paired comparison | Mean RPS difference | 95% date-bootstrap interval | Gate |
|---|---:|---:|---|
| Candidate minus midpoint | `+0.031171` | `[+0.026968, +0.035663]` | Fail; candidate loses to midpoint |
| Candidate minus B+C1 fallback | `-0.000823` | `[-0.001147, -0.000501]` | Fail practical `-0.001` threshold |

The candidate improved the B+C1 fallback point estimate at six of eight
stations, but it improved the midpoint at zero of eight. Each station's
candidate-minus-midpoint interval was wholly positive. The station point
differences (candidate minus B+C1 fallback; candidate minus midpoint) were:

| Station | vs B+C1 fallback | vs midpoint |
|---|---:|---:|
| KATL | `-0.001001` | `+0.029614` |
| KAUS | `-0.001394` | `+0.029819` |
| KBOS | `-0.000560` | `+0.054902` |
| KDEN | `+0.000879` | `+0.022668` |
| KLAX | `-0.001785` | `+0.045496` |
| KMSY | `-0.001639` | `+0.024130` |
| KPHX | `+0.000155` | `+0.022003` |
| KSEA | `-0.001237` | `+0.020737` |

Open-tail RPS on 4,832 decisions was `0.097680` for the candidate,
`0.100533` for B, and `0.073351` for midpoint. The candidate improved the B
tail by `0.002853`, but remained `0.024329` worse than midpoint, failing the
tail safeguard against market.

Candidate-minus-B RPS by local-time band was `-0.000854` before 08:00,
`-0.000880` from 08:00–09:59, `+0.000607` from 10:00–11:59, `+0.000412` from
12:00–13:59, and `-0.002647` at 14:00 or later. The gains are concentrated
before 10:00 and late in the day; the two midday bands regress.

The frozen market gate failed: the candidate missed the practical RPS effect
size versus B and was materially worse than midpoint, with adverse station and
open-tail comparisons. Do not promote or retune this exposed candidate.

## Limits and reproducibility

This is an exposed retrospective informational benchmark, not fresh settlement
confirmation. The market midpoint is not an executable bid/ask backtest; the
result excludes fees, spread, liquidity, latency, fills, and risk limits.
Historical model availability is assumed and exact settlement-source parity
is unresolved. No new data were collected, refreshed, or backfilled; no market
prices were used for fitting; no tests were run.

- Experiment/task: `r1_online_width_c1_fallback_market_rps_v1`, board #78.
- Frozen scorer: SHA-256
  `1f4b59928a2bc045cbe5e03ee2d4a54fa2360868606eb5012f5393693905dd87`.
- Frozen protocol: SHA-256
  `bf835dfafa073b257b161eca558af7195abf4640e9bfcdd35bce4bbc1eb2b4ad`.
- Aggregate metrics: SHA-256
  `009038967be78b532a919c1579c4f2eab53329ee4a46104307d07e434a4895df`.
- Manifest: SHA-256
  `7c059b4d61682aa91a119ee67d1d0cd45c5443d06213e6bc1b078f0be9a97e50`.
- Pre-score commit: `7ba83492117fc0e97b6f8ea54d7939117a34ecb1`.
