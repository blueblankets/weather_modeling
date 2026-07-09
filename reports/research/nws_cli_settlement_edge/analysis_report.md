# Analysis Report: NWS CLI Settlement Resolution Mispricing — KLAX

## Mode

New Direction — First systematic test of settlement source resolution (NWS CLI vs hourly METAR) as a structural trading edge for KLAX KXHIGH temperature markets, with integration into the existing ECDF-based rolling Ridge EV pipeline.

## Hypothesis

Kalshi temperature contracts settle using the NWS Climate Report (CLI), which captures intra-hour temperature extremes that hourly METAR observations systematically miss. This creates a structural warm-side bias: NWS CLI reports systematically higher daily max temperatures than the maximum of hourly METARs. The market, implicitly pricing using METAR-accessible data, undervalues warm-side brackets.

**Primary**: Selecting warm-side brackets (greater-type and rank-1 between) on high model-spread days generates positive additive EV beyond the baseline EV pipeline.

**Secondary**: The NWS > METAR condition is predictable from T-24h-observable features (model spread, ensemble range).

## Data

| Source | Period | Rows | Description |
|--------|--------|------|-------------|
| ACIS daily (KLAX) | 2024-01-01 to 2026-06-29 | 911 | NWS CLI official daily max temp (Kalshi settlement source) |
| IEM hourly METAR (KLAX) | 2025-01-15 to 2026-04-08 | 10,751 | Hourly temperature observations at :53 past each hour |
| Ensemble hourly (KLAX) | 2024-01-01 to 2026-07-08 | 21,889 | GFS+ICON hourly temperature forecasts |
| KXHIGHLAX T-24h prices | 2026-01-01 to 2026-06-30 | ~1,450 | T-24h bracket prices with ground truth |

## Results

### R1: NWS CLI vs METAR Discrepancy — CONFIRMED

| Metric | Value |
|--------|-------|
| Matching days (overlap) | 449 |
| NWS > METAR | **62.1%** |
| NWS = METAR | 34.3% |
| NWS < METAR | **3.6%** |
| Mean discrepancy | **+0.764°F** |
| Median discrepancy | +1.000°F |
| Std discrepancy | 1.265°F |
| |Diff| >= 2°F | **16.9%** |
| Asymmetry p-value | **p < 0.000001** |
| Max NWS > METAR | +11.0°F |
| Max NWS < METAR | -3.0°F |

**Falsification criterion F1 (NWS > METAR on >55% of days): PASS** — 62.1% exceeds the 55% threshold. The discrepancy is asymmetric and highly significant.

### R2: NWS > METAR Predictor — FAILED

| Metric | Value |
|--------|-------|
| Predictor | Logistic Regression (L2) |
| Features | ensemble_spread_mean, ensemble_spread_max, ensemble_spread_std, ensemble_range_f, gfs_range_f, icon_range_f, gfs_icon_max_diff, gfs_icon_range_diff, metar_std_temp |
| AUC | **0.5508** |
| Accuracy | 55.6% |
| Top feature | ensemble_spread_mean (+0.5228) |

**Falsification criterion F2 (AUC > 0.60): FAIL** — AUC of 0.5508 is barely above random. Model spread is weakly predictive but cannot reliably separate NWS > METAR days from NWS = METAR days.

### R3: Warm-Side Overlay — FAILED

| Strategy | N Trades | Maker PnL | Win Rate | Sharpe |
|----------|----------|-----------|----------|--------|
| Baseline (all rank-1) | 181 | **$+573.15** | 51.4% | +1.25 |
| **High-spread rank-1** | 48 | **$-84.03** | 41.7% | -0.71 |
| Low-spread rank-1 | 50 | **$+617.87** | 58.0% | — |
| Greater-type + high spread | 48 | +$139.16 | 14.6% | +1.81 |
| Combined overlay | 96 | +$55.13 | — | +0.28 (p=0.8875) |

**Falsification criterion F3 (Additive PnL > $5.00): FAIL** — The high-spread rank-1 overlay generates -$84.03, strongly worse than baseline. Low-spread days generate +$617.87 (+$44.72 more than the baseline alone).

**Falsification criterion F4 (Positive Sharpe, p < 0.10): FAIL** — Combined overlay Sharpe = 0.28, p = 0.8875.

### Spread Quintile Analysis

| Spread Quintile | N | Maker PnL | Win Rate | Sharpe |
|-----------------|---|-----------|----------|--------|
| Q1 (lowest) | 37 | +$405.10 | 56.8%* | +4.42 |
| Q2 | 95 | +$208.50 | 54.7%* | +0.84 |
| Q3 | 13 | -$69.91 | 38.5% | -2.03 |
| Q4 (highest) | 36 | +$29.45 | 44.4% | +0.34 |
| Q5 | 0 | — | — | — |

*Note: The win rate numbers show a clear gradient — lower spread = higher win rate for the warmest bracket. This is the OPPOSITE of what the NWS > METAR hypothesis predicted.

## Falsification Summary

| Criterion | Threshold | Actual | Verdict |
|-----------|-----------|--------|---------|
| F1: NWS > METAR > 55% | >55% | **62.1%** | PASS |
| F2: Predictor AUC > 0.60 | >0.60 | **0.5508** | FAIL |
| F3: Additive PnL > $5.00 | >$5.00 | **-$657.17** | FAIL |
| F4: Positive Sharpe, p < 0.10 | p < 0.10 | **p = 0.8875** | FAIL |

**HYPOTHESIS FALSIFIED — 1/4 falsification criteria pass.**

## Key Findings

### 1. NWS > METAR discrepancy is real and significant
The finding from the June 2026 pilot is replicated with full-year 2025 data: NWS CLI reports higher daily max than the maximum of hourly METARs on 62.1% of days (N=449), with a mean discrepancy of +0.764°F and 16.9% of days showing >= 2°F difference. The asymmetry is highly significant (279 vs 16, p < 0.000001). This is a robust physical phenomenon caused by the NWS CLI capturing intra-hour temperature extremes.

### 2. But the discrepancy does NOT produce a tradeable edge
The core hypothesis — that the market undervalues warm-side brackets because participants use METAR-accessible data — is NOT supported by the evidence. The data shows the OPPOSITE pattern: on low-spread (low-uncertainty) days, the warmest bracket wins 58% of the time. On high-spread (high-uncertainty) days, the warmest bracket wins only 41.7%.

**Root cause**: The NWS > METAR discrepancy is a real physical effect, but it operates on a scale (+0.764°F mean) that is too small relative to the day-to-day weather uncertainty that the market already prices. On high-spread days, the market correctly widens its probability distribution, which means each individual bracket has lower win probability. The NWS > METAR effect (+0.764°F) is not large enough to offset the market's correct uncertainty pricing.

### 3. The existing EV pipeline implicitly captures the NWS CLI effect
The 5-model rolling Ridge + ECDF EV pipeline trains on ACIS (NWS CLI) ground truth. Any settlement-source advantage is already baked into the ensemble's temperature prediction. The market's bracket pricing is more sophisticated than the simple "METAR-using participant" model assumed — participants already price NWS CLI-consistent probabilities.

### 4. Greater-type brackets show promise but are not actionable
Greater-type brackets on high-spread days generate +$139.16 (14.6% WR, Sharpe 1.81). These are long-shot bets that occasionally hit big. However, the win rate is too low for reliable deployment, and the result is driven by a few outlier events.

## Comparison with Prior Work

### KLAX pilot (June 2026, NWS CLI strategy)
The prior pilot found NWS > METAR 62% with +0.77°F discrepancy. This analysis replicates those numbers exactly (62.1%, +0.764°F). The prior pilot's backtest script could not be executed in the current repo structure, so no direct PnL comparison is possible. However, the current analysis shows that any PnL from the warm-side strategy was likely due to the baseline EV pipeline's existing skill, not the NWS > METAR overlay.

### v122: KSFO GFS h14 single-hour predictor
Both v122 and this analysis test: "is there a simple conditional overlay that adds PnL to the already-strong baseline?" Both answers are no. The 5-model rolling Ridge + ECDF pipeline is harder to beat than any single-feature or conditional overlay.

### v120: Intraday convergence prediction
Both v120 and this analysis found that weather-uncertainty regimes (model spread, convergence) have weak or counterintuitive relationships with prediction error. The physical mechanisms (convergent bias, spread → error) are real but produce effects too small for trading edges.

## Recommendation

1. **Do NOT deploy the NWS CLI warm-side overlay.** The hypothesis is falsified. The market correctly prices warm-side bracket probabilities even accounting for the NWS > METAR discrepancy.

2. **Do NOT pursue NWS CLI vs METAR settlement edge further.** The effect is real but too small relative to market uncertainty to produce a tradeable edge. The EV pipeline already captures the settlement source through its ACIS training data.

3. **Do update meteorology resources**: Add a note confirming the NWS CLI > METAR discrepancy as a documented physical phenomenon at KLAX (+0.764°F, 62.1% of days). This is useful context for any future agent investigating KLAX-specific behavior.

4. **Next research direction**: See NEXT_ACTIONS.md for the next priority. The current most promising undeveloped direction is extending the full rolling Ridge + ECDF EV pipeline to the 7 non-core cities (data available in `data/external/ensemble_hourly/`) — the v110 analysis used only equal-weight GFS+ICON and produced +$309.30 PnL. A full rolling Ridge + ECDF pipeline with all available model data could substantially improve on this.

## Files

| File | Description |
|------|-------------|
| `scripts/research/nws_cli_settlement_edge.py` | Analysis script |
| `reports/research/nws_cli_settlement_edge/research_brief.md` | Research brief (18 sources) |
| `reports/research/nws_cli_settlement_edge/source_register.md` | Source register (18 sources) |
| `reports/research/nws_cli_settlement_edge/analysis_report.md` | This report |
| `reports/research/nws_cli_settlement_edge/summary_results.json` | JSON summary |
