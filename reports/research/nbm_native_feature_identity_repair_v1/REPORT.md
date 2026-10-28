# NBM Native Feature V1 Identity-Repair Evaluation

Status: **REJECT — global adoption gate failed**
Evaluation date: **2026-10-28**
Experiment: `nbm_native_feature_v1`
Repair branch: `codex/nbm-native-feature-identity-repair-v1`

## Question and frozen comparison

Does deterministic NOAA NBM v4.1 add useful information to timestamp-native
HRRR/GFS daily-maximum forecasts? The decisive comparison was the predeclared,
station-level rolling Ridge screen: HRRR+GFS versus HRRR+GFS+NBM, with the
same causal schedule, source requirements, training dates, and held-out rows.
The original fixed 50/50 versus 37.5/37.5/25 blend remained diagnostic only.
The locked design is [RESEARCH_DESIGN.md](../nbm_native_feature/RESEARCH_DESIGN.md).

The prior evaluator attempt stopped before model fitting because the comparator
file had been copied to a different path than the source-recheck manifest
recorded. Full-file hashes proved the retained NBM and comparator bytes were
identical to the checked inputs. A path-only rebind was generated without
changing the source evidence, config, evaluator, forecast values, labels, or
gates. The rebound manifest hash matched the independently prepared identity
proof.

## Data and timing

- 3 stations: KATL, KDEN, KLAX; 120 frozen dates each, 360 scheduled
  station-dates.
- 115 complete dates / 345 complete station-dates remained after the frozen
  complete-case rule. Five dates were excluded; the 114-date coverage minimum
  passed.
- The rolling screen produced 75 walk-forward dates / 225 station-date rows.
  It used 60-observation windows, 40-observation minimum history, alpha 1.0,
  training-only standardization, and at least 24 hours of target availability
  lag. No hyperparameter tuning was permitted.
- Forecast availability used the frozen NOAA archive source certificates and
  15-minute margin. Labels were NOAA NCEI LCD daily maximum `SOD` values, not
  authoritative Kalshi settlement values.
- No Kalshi prices, payouts, candles, or market fields were read. This was a
  weather-only MAE screen, not a probability, RPS, or trading evaluation.

The exclusion ledger contains GFS URL/index URL mismatches and `nan` source
certificate timestamps, plus HRRR URL/index mismatches on some excluded
station-dates. The frozen lineage gate accepts only specified missing-data
reasons, so `all_lineage_and_no_market_gates_passed` is false even though the
minimum complete-date threshold passes.

## Decisive rolling-Ridge result

| Measure | HRRR + GFS | HRRR + GFS + NBM | Candidate improvement |
|---|---:|---:|---:|
| MAE | 2.02330°F | 1.94894°F | +0.07436°F (3.675%) |

The seven-date circular block bootstrap gave a one-sided 95% lower bound of
`+0.02106°F` and centered one-sided `p=0.01370` (100,000 draws, frozen seed
20260726). These pooled predictive metrics passed their individual gates.

| Station | Baseline MAE | Candidate MAE | Baseline minus candidate |
|---|---:|---:|---:|
| KATL | 1.63375°F | 1.65826°F | -0.02451°F |
| KDEN | 2.58178°F | 2.32998°F | +0.25180°F |
| KLAX | 1.85438°F | 1.85858°F | -0.00420°F |

Only KDEN improved, so the predeclared two-station improvement gate failed.
The lineage gate also failed. All other listed rolling-Ridge gates passed,
but the overall evaluator verdict is `REJECT`.

The diagnostic fixed blend performed worse: mean MAE improvement was
`-0.03156°F`, its bootstrap lower bound was `-0.10501°F` with `p=0.75863`,
and KLAX degraded by `0.20679°F`. This supports treating NBM as correlated
post-processed guidance rather than an independent ensemble member.

## Decision and limits

Do not adopt NBM globally, do not add a KDEN-specific override from these
exposed dates, and do not tune another NBM blend against this sample. The
KDEN result is an exploratory lead only. A materially new NBM hypothesis would
need a fresh, untouched confirmation set and clean source certificates; any
market claim would additionally require frozen Kalshi-compatible probabilities
and executable-price evaluation.

This result does not establish a Kalshi market edge. It uses proxy weather
labels, evaluates point forecasts rather than bracket probabilities, and has
historical source-certificate problems in the excluded dates. No promotion
candidate was produced, so no independent promotion audit was requested.

## Reproducibility

The input/config/evaluator hashes are in `scored_evaluator_output/summary.json`;
all output hashes are in `scored_evaluator_output/RESULT_MANIFEST.json`. The
rebound provenance manifest is committed at
`source-recheck-manifest.rebound.json`. The pre-score record is
`PRE_SCORE_VALIDATION.json` (18 tests and five evaluator validations passed).
The decisive MAE and station deltas were independently reconstructed from the
225 saved rolling-Ridge predictions and matched `summary.json` exactly.
