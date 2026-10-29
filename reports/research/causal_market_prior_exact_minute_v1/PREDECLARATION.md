# Causal exact-minute market prior plus frozen C1 update V1

Status: **PREDECLARED BEFORE CANDIDATE SCORING**

Board task: **#24**

Researcher identity: **Mistral (Researcher 3)**

Branch: `codex/causal-market-prior-exact-minute-v1`

Base: `392209f8e69b4a2e01093180af1d79dc76b13c3c`

Machine registration: `experiments/registry/causal_market_prior_exact_minute_v1.json`

Detailed settings: `configs/causal_market_prior_exact_minute_v1.json`

## Hypothesis and new information

The normalized Kalshi midpoint distribution may omit useful physical forecast information already present in the frozen C1 weather distribution. A single global linear pool can test whether that weather information improves bracket probabilities beyond the contemporaneous market prior without refitting C1 or learning station-specific exceptions.

The candidate is exactly `p = (1 - lambda) * p_market + lambda * p_C1`, with `lambda` on `0.00, 0.05, ..., 1.00`. The fit chooses the smallest lambda among equal training-score ties. This is the only model family and only search dimension.

## Frozen population and inputs

Use the identity-bound source artifact `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz` from commit `792759098c80caa6df2a959313e7c8d5c63fa64e`, SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`. Use only its `exact_minute` rows: 10,652 decision rows, 755 station-dates, eight stations, 2026-01-31 through 2026-06-29. The parent artifact contains the authoritative lag-30, primary-eligible benchmark population. The exact-minute filter requires all six selected quote epochs to equal the decision epoch, so no forward quote enters the market prior.

The market baseline is the frozen normalized midpoint PMF. The weather comparator and update are the frozen corrected C1 PMF. Corrected integer settlement brackets and row keys are inherited from the audited benchmark artifact. No outcome-dependent row filtering is allowed.

C1's 30-minute source-lag population is retained. The root-cause audit states that historical LAV first-receipt timing is assumed rather than certified; this experiment cannot repair or promote that limitation. The daily 15-minute grid is not an all-update live evaluation.

## Chronological fit and evaluation

Sort unique eligible calendar event dates. The first half is initial history; divide the remaining dates into five contiguous near-equal test blocks. For each block, fit one lambda using only eligible rows whose event dates are at least seven calendar days before the block starts, then hold it fixed through that block. The seven-day label-age buffer is a conservative declared assumption; exact payout-publication timestamps are not certified. No station-date or calendar date may cross a test boundary.

Fit and score with equal-station/equal-station-date weighting: average decision rows within each station-date, station-dates within station, and then stations equally. Select lambda by six-category RPS on training dates only. Compare the candidate with the market-only baseline on the concatenated outer-test dates; also report frozen C1 as context. No evaluation result may change the population, split, lambda grid, weighting, or candidate.

The primary uncertainty interval is a paired 20,000-replicate calendar-date cluster bootstrap (seed `20261029`), keeping all station observations from a sampled date together and recomputing equal-station weighting. Required slices are station, the frozen local-time bands, tail versus interior winners, and each test block. Report selected lambda per block and entropy/winning-bracket probability alongside RPS.

## Gates

Advance only to a separately predeclared fresh confirmation if all are true: the pooled candidate-minus-market 95% interval is below zero; no station has a 95% interval entirely above zero; no station point degradation exceeds `+0.005` RPS; tail-winner point degradation does not exceed `+0.005` RPS; and a positive lambda is selected in at least four of five blocks.

Reject if the pooled 95% interval lower bound is at least zero, all selected lambdas are zero, or a frozen station/tail safeguard fails. Otherwise record **INCONCLUSIVE**. These exposed historical dates cannot support a confirmation or promotion claim.

## Claims outside scope

This is an informational probability comparison. It does not use executable bid/ask costs, fees, depth, fills, latency, or prospective telemetry. It cannot establish trading profit, market inefficiency, or a live advantage. There are no trade decisions, no C1 changes, and no station/time/contract-specific pool weights.

No candidate RPS, fitted lambda, or candidate-versus-market result has been computed before this registration is committed and frozen.