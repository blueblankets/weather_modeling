# Timestamp-Certified T-24 Forensic Audit

Generated: 2026-07-24 PDT

## Verdict

The timestamp-certified HRRR+GFS T-24 policy is **not verified as positive EV**.

After repairing the evaluator, the correctly specified whole-degree settlement
test produced:

- 722 taker trades across 61 event dates
- Total PnL: +$9.179 for one contract per selected station/event
- Mean PnL: +$0.01271 per contract
- Observed PnL rate: +$0.1505 per calendar day
- Date-block bootstrap 95% interval: -$12.989 to +$31.790
- One-sided event-date sign-flip p-value: 0.2153

The interval includes zero and the p-value is not significant. The defensible
deployable estimate remains $0/day until an untouched holdout verifies the
policy.

## Evaluator Defects Found

1. The cloud evaluator passed only May-June predictions into the 90-event
   residual calibrator. No city could accumulate 90 prior observations, so the
   original zero-trade report was an evaluator failure, not a strategy result.
2. The legacy residual mapping treated an integer bracket such as 78-79 as the
   continuous interval [78, 79]. Kalshi settles on whole-degree values, so the
   corresponding latent interval is [77.5, 79.5). The old mapping roughly
   halved many bracket probabilities and generated spurious NO signals.
3. Repeated collection left 85 duplicate valid rows. They contained no price or
   result conflicts, but the evaluator now rejects conflicting duplicates and
   deterministically deduplicates identical quotes.

With defect 1 fixed but the legacy continuous-boundary error retained, the
result was 724 trades, -$17.972 PnL, and p=0.9272. With both defects fixed, the
result is the +$9.179, p=0.2153 result above.

## Coverage

- Kalshi enumeration: 830 events, 4,918 successful rows in the repaired pass,
  and 62 market-level retrieval errors.
- Final unique valid between-bracket quotes: 10,353.
- Evaluation market coverage: all 732 station-dates from May 1 through
  June 30, 2026.
- NOAA jobs: 7,500 successful of 7,507 planned; 7 failed.
- Weather panel: 3,593 of 3,636 possible warmup station-dates (98.82%).
- Evaluation predictions: 725 of 732 possible station-dates (99.04%).
- Trades: 722; ten market events had no trade, primarily because weather
  features were unavailable.
- Kalshi settlement versus ACIS: zero disagreements in the evaluation period.
  Four pre-evaluation events used the API value `scalar`; they did not affect
  trade settlement or model training.

## Leakage Audit

- NOAA feature availability after the decision: 0 violations for HRRR and GFS.
- Closest GFS availability margin: 26 seconds before the decision.
- Closest HRRR availability margin: 7,839 seconds before the decision.
- Candle after decision: 0 violations.
- Candle more than one hour stale: 0 accepted rows.
- Ridge fit: exactly 120 prior outcomes, with a conservative 48-hour outcome
  availability lag.
- Residual ECDF: exactly 90 prior, already-available outcomes.
- Trade multiplicity: at most one contract per station/event.
- Recomputed predictions matched the cloud predictions to less than 5e-14.

No timestamp leakage was detected in the accepted causal panel.

## Calibration Check

Across 2,890 candidate evaluation brackets:

- HRRR+GFS model Brier score: 0.14461
- Kalshi midpoint Brier score: 0.13168
- Model-minus-market difference: +0.01294
- Date-block bootstrap 95% interval for the difference: +0.00868 to +0.01687

Lower is better, so the market probabilities were materially better calibrated
than the model probabilities during this holdout.

## Post-Hoc Finding

After seeing the holdout, filtering to estimated EV >= $0.20 produced 240
trades, +$13.92, and p=0.0151. EV >= $0.25 produced 136 trades, +$12.01, and
p=0.0131. These thresholds were not locked in advance and are therefore
hypothesis generation, not verified alpha. Testing either threshold again on
May-June would be data reuse. It requires a later untouched period or a
predeclared walk-forward threshold-selection procedure.

## Primary Artifacts

- `corrected_evaluator/summary.json`
- `corrected_evaluator/taker_trades.csv`
- `corrected_evaluator/causal_event_panel.csv`
- `corrected_evaluator/causal_predictions.csv`
- `corrected_audit/calibration_audit.json`
- `corrected_audit/variant_summary.json`
- `results/data/market_candles/locked_t24_native/kalshi_exact_t24_candles.csv`
- `results/data/intraday_weather_model_backfill/locked_t24_native/progress.json`
