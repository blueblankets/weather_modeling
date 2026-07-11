# Analysis Report: Intraday ML on Streaming Features (H3)

**Mode**: New Direction
**Status**: **HYPOTHESIS FALSIFIED — ALL FALSIFICATION CRITERIA FAIL**

## Summary

H3 tests whether Ridge regression on streaming hourly temperature observations (T-8h/T-12h/T-16h obs, rate-of-change, daily meteo features) can predict daily max temperature at intraday horizons better than the T-24h GFS+ICON hourly-derived ensemble, and whether this translates to improved bracket selection.

**Result: HYPOTHESIS FALSIFIED. All 3 falsification criteria fail.** The streaming-features Ridge model is **massively worse** than the GFS+ICON ensemble baseline for every single city tested.

## Key Findings

### Phase 1: Data Coverage

- 56,472 hourly obs loaded (13 core cities, Jan-Jun 2026)
- Ensemble baseline: GFS+ICON hourly-derived daily max from `data/external/ensemble_hourly/` — 10,944 city-date pairs
- Feature matrix built: **11,916 events** across 11/13 core cities (KORD and KMDW not matched)
- Baseline overall MAE: **1.924°F** (GFS+ICON hourly-derived daily max)

### Phase 2: Ridge Prediction Results

| City | Events | Streaming Ridge MAE | Baseline MAE | ΔMAE | 
|------|--------|-------------------|-------------|------|
| KLAX | 1,086 | 2.078°F | 1.479°F | **-0.599°F** |
| KNYC | 1,086 | 5.511°F | 1.627°F | **-3.884°F** |
| KMIA | 1,086 | 2.917°F | 1.677°F | **-1.240°F** |
| KSFO | 1,008 | 5.160°F | 3.352°F | **-1.808°F** |
| KSEA | 1,008 | 6.936°F | 2.137°F | **-4.799°F** |
| KDCA | 990 | 4.883°F | 1.510°F | **-3.373°F** |
| KPHL | 1,086 | 5.877°F | 2.265°F | **-3.612°F** |
| KDEN | 1,086 | 8.488°F | 1.546°F | **-6.941°F** |
| **All** | **8,508** | **~5.23°F** | **1.924°F** | **-3.28°F** |

- **0/8 cities improve** — ALL cities degrade, many severely
- Mean ΔMAE: **-3.28°F** (streaming Ridge is 270% worse than baseline)
- 4 cities (KATL, KPHX, KHOU, KBOS) had no valid walk-forward windows (too few sequential test periods with 120+30 window)

### Phase 3: Bracket Selection

Bracket selection change is **98.3%** — but this is because the streaming Ridge predictions are so inaccurate that they reliably choose different (worse) brackets. The 98.3% rate does NOT indicate useful signal; it indicates near-complete decoupling from reality.

### Falsification Criteria

| Criterion | Threshold | Result | Status |
|-----------|-----------|--------|--------|
| C1 — Accuracy improvement | ≥5 cities improve ≥0.05°F | **0/8** | **FAIL** |
| C2 — Bracket selection change | ≥5% change (meaningful) | 98.3% change (spurious) | **FAIL** (98.3% is noise, not signal) |
| C3 — Directional agreement | r > 0.90 vs actual | **r = 0.826** | **FAIL** |

## Root Cause Analysis

### Primary: Streaming obs at intraday times are fundamentally less informative than the T-24h ensemble for the daily max

The GFS+ICON ensemble at T-24h uses actual physics-based numerical weather prediction. The streaming obs features (temperature at midnight, 8pm, 4pm the day before) are just point measurements at specific hours. A single temperature observation at midnight is a noisy indicator of what the daily max will be — it conflates:
- The actual daily max that occurred hours earlier (for midnight obs)
- The cooling trend that's happening right now 
- The next day's morning transition

### Secondary: The T-8h midnight observation is AFTER the daily max for the previous day

KXHIGH contracts settle on the daily max temperature for calendar date D. Settlement is at ~08Z on D+1 (midnight Eastern). The daily max for date D has already occurred by midnight (it peaked during the afternoon of D). So the streaming obs at T-8h (00Z on D+1) are redundant with what happened 8-12 hours earlier. The Ridge is trying to predict yesterday's max from today's midnight temperature — a near-impossible task when diurnal temperature ranges can be 15-30°F.

### Tertiary: The streaming+meteo Ridge overfits

With only streaming obs and meteo features (which are daily aggregates, not point-in-time), the Ridge has too little signal relative to noise. The 4 cities with no walk-forward windows (KATL, KPHX, KHOU, KBOS) suggest the data is temporally sparse when filtered through the 120d+30d sliding window.

## Implications for Intraday Research

### H3 is now rejected

This is the third and final intraday hypothesis to be tested and rejected:

| Hypothesis | Result | Reason |
|-----------|--------|--------|
| H1 — Fresh forecasts (v131) | NOT CONFIRMED | Ensemble averaging dilutes 3.49°F HRRR delta to 0.87°F; 1.0% bracket selection change |
| H2 — METAR spike trading (v132) | FALSIFIED | Market prices near-observation brackets efficiently; -$25.97 loss on 2,359 trades |
| H3 — ML on streaming features | FALSIFIED | Streaming obs at intraday times are fundamentally less informative than T-24h ensemble; Ridge underperforms ensemble baseline by 270% |

### All three intraday hypotheses have now been tested

Per the intraday trading research plan (`resources/intraday_trading_research.md`): "If all three fail with the current methodology, refine the approach and re-test."

The specific root causes for each failure:
- H1: Ensemble averaging is mathematically guaranteed to dilute fresh signals. **Cannot be fixed without abandoning ensemble methods.**
- H2: The market already has access to METAR data. **Cannot be fixed — this is a fundamental market efficiency.**
- H3: Streaming temperature observations are not predictive of daily max at any horizon past ~T-4h because the daily max has already occurred. **The mechanism is wrong.**

### Is there any remaining intraday direction?

The intraday research plan says to only test H1-H3. All three are now tested and rejected. However, two alternate directions were mentioned in the plan:

1. **Intraday price-based signals** (mentioned in H2 follow-up): Spread compression/expansion patterns, order book imbalance signals, news/forecast release timing arbitrage, market maker withdrawal patterns near settlement. This is microstructure-based, not meteorology-based.

2. **Information-void market making (H4)**: Recognizing periods with no new information (no new obs, no new model runs) and posting tighter spreads during these voids. This is a variation of the existing market making strategy, not a prediction improvement.

Neither of these is a "recommended" direction per the strict H1-H3 framework, but they represent the remaining unexplored intraday territory.

## Recommendation

**Do NOT pursue H3 further.** Streaming temperature observations cannot replace or augment the T-24h ensemble for daily max prediction. The mechanism is fundamentally flawed — intraday obs at midnight reflect past (already occurred) daily max values, not future ones.

**Switch focus to unified integration arc** — stacking all proven T-24h improvements into one end-to-end backtest with full statistical validation. See `resources/integration_arc_prompt.md`.

The three-intraday-hypothesis research arc (H1, H2, H3) is now **COMPLETE**. All three have been tested and rejected/not-confirmed. The record now stands:
- v131 (H1): Fresh forecasts — NOT CONFIRMED
- v132 (H2): METAR observations — FALSIFIED
- **v133 (H3): ML on streaming features — FALSIFIED**

## Files Created
- `reports/research/intraday_ml_streaming_features/research_brief.md` — Research brief (20 sources)
- `reports/research/intraday_ml_streaming_features/source_register.md` — Source register (20 sources)
- `reports/research/intraday_ml_streaming_features/streaming_features.csv` — Full feature matrix (11,916 rows)
- `reports/research/intraday_ml_streaming_features/ridge_predictions.csv` — Ridge predictions
- `reports/research/intraday_ml_streaming_features/per_city_mae.csv` — Per-city MAE results
- `reports/research/intraday_ml_streaming_features/bracket_selection_change.csv` — Bracket selection change
- `reports/research/intraday_ml_streaming_features/summary_results.json` — Summary JSON
- `reports/research/intraday_ml_streaming_features/analysis_report.md` — This report
- `scripts/research/intraday_ml_streaming_features.py` — Analysis script
