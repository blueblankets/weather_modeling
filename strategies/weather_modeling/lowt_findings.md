# LOWT (Low Temperature) Weather Modeling Analysis

## Overview

The LOWT (KXLOWT*) series is Kalshi's daily low temperature contracts — the inverse of KXHIGH*
(high temp). Data exists for Los Angeles (KXLOWTLAX), Chicago (KXLOWTCHI), and San Francisco
(KXLOWTSFO).

## Data Quality

| City | Events | Resolved | Date Range | Schema |
|------|--------|----------|------------|--------|
| LAX  | 198    | 185      | 2025-12-13 to 2026-07-04 | Old 17-col format (no candle ts) |
| CHI  | 68     | 66       | 2026-05-23 to 2026-06-29 | Mixed 15/17-col format |
| SFO  | 60     | 60       | 2026-04-24 to 2026-06-23 | Mixed 15/17-col format |

All CSVs have been normalized to a unified 19-column schema by `scripts/lowt_csv_fix.py`.

## Market Error (mu_k vs actual)

The market's implied low temperature (mu_k from R1 bracket) vs actual observed low:

| City  | MAE   | Mean Error | N    | Notes |
|-------|-------|------------|------|-------|
| LAX   | 2.41F | +0.44F     | 185  | Market slightly warm-biased |
| CHI   | 2.61F | +1.11F     | 56   | Market significantly warm-biased |
| SFO   | 1.98F | +1.36F     | 50   | Best MAE but warm-biased |

Compare to KXHIGH: ~1.5-1.6F MAE. LOWT markets appear ~40-60% less efficient.

## mu_k Estimation

For LOWT contracts, the bracket semantics differ from KXHIGH:
- **B** (Between) prefix: e.g. B55.5 means "55 <= temp < 56", center = 55.5
- **T** (Threshold) prefix in LOWT: TXX means "temp < XX" (less-than), center = XX - 0.5
- Rank 1 = highest midpoint = most likely bracket (coldest bracket in LOWT context)

This is the inverse of KXHIGH where T means "greater than".

## Ensemble Discrepancy Signal

The existing ridge coefficients were trained on daily **MAX** temperature. For LOWT we need
daily **MIN** temperature coefficients. The current SERIES_TO_STATION mapping now includes
LOWT cities, but the discrepancy signal uses MAX-temp predictions which are not appropriate
for LOWT contracts.

### To Build LOWT-Specific Ridge Coefficients:
1. Fetch Open-Meteo archive `temperature_2m_min` for KLAX, KORD, KSFO (same lat/lon)
2. Join with LOWT market data (KXLOWTLAX, KXLOWTCHI, KXLOWTSFO)
3. Train 4-model ridge (GFS/ICON/GEM/ECMWF) predicting daily min temp
4. Save coefficients and add to ensemble_discrepancy_signal.py

## Files
- `scripts/lowt_csv_fix.py` — CSV normalization
- `scripts/lowt_analysis.py` — Analysis + offline ensemble test
- `data/processed/lowt_analysis/lowt_analysis_results.json` — Results output
