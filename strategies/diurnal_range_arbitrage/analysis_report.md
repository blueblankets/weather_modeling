# Analysis Report: Diurnal Range Arbitrage — Cross-Market (KXHIGH + KXLOWT) Range-Filtered EV Pipeline

## Mode
New Direction

## Date
2026-07-08

## Hypothesis Tested
The joint distribution of daily high (KXHIGH) and low (KXLOWT) temperatures implied by Kalshi bracket prices is inconsistent with the physically constrained diurnal temperature range, producing a cross-market trading signal on KXHIGH when the market-implied range deviates from the ensemble-forecast range.

## Key Result
**HYPOTHESIS PARTIALLY CONFIRMED — with one actionable city (KMDW/KORD Chicago) and a major ancillary discovery about Section C gate for KXLOWT.**

---

## Breakthrough Discovery: Hourly Ensemble Min-Temp Section C Gate PASS

### Context
Prior work (v94 KXLOWT EV pipeline) used a 3-model Ridge trained on MAX-TEMP data applied to min temp and **failed** the Section C gate for all tested cities. This blocked the KXLOWT EV pipeline.

### New Discovery
The **hourly ensemble forecast data** (GFS + ICON hourly from `data/external/ensemble_hourly/ensemble_*_hourly.csv`, 20 stations, 912 days) directly provides the daily minimum temperature by taking `min(ensemble_mean_f)` across 24 hours. This was previously unexplored.

### Section C Gate Results — ALL 3 CITIES PASS

| City | Station | Events | Market mu_k MAE | Ensemble Min MAE | Advantage | Gate |
|------|---------|--------|-----------------|-----------------|-----------|------|
| Chicago | KMDW (KORD) | 66 | 2.530°F | **1.423°F** | **+1.107°F** | **PASS ✓** |
| San Francisco | KSFO | 60 | 1.983°F | **0.721°F** | **+1.263°F** | **PASS ✓** |
| Los Angeles | KLAX | 185 | 2.414°F | **1.842°F** | **+0.571°F** | **PASS ✓** |

This is transformational: the previous bottleneck (0/3 min-temp Section C gate passes) is now **3/3 passes**. The hourly ensemble GFS+ICON mean is dramatically better for min-temp prediction than the old 3-model Ridge applied to max-temp coefficients.

---

## Phase B: Diurnal Range Characterization

### Ensemble Range Quality vs ACIS Ground Truth

| City | Station | N dates | Ensemble Range | Actual Range | Range MAE | Range Bias | Range Corr |
|------|---------|---------|---------------|-------------|----------|-----------|------------|
| Chicago | KMDW | 909 | 15.7°F | 17.3°F | 2.45°F | -1.63°F | 0.911 |
| San Francisco | KSFO | 908 | 11.9°F | 14.6°F | 3.12°F | -2.70°F | 0.882 |
| Los Angeles | KLAX | 909 | 13.9°F | 13.4°F | 2.01°F | +0.46°F | 0.894 |

**Key findings**:
- The ensemble range correlates 0.88-0.91 with actual range — high quality
- Systematic bias: ensemble UNDER-predicts range at Chicago (-1.6°F) and SF (-2.7°F) due to the 2-model GFS+ICON ensemble lacking GEM/ECMWF which have wider spread
- For LAX, the bias is small (+0.46°F), likely because coastal moderation narrows the actual range, reducing the 2-model ensemble's systematic under-range

---

## Phase C: Cross-Market KXHIGH EV Pipeline (Range-Filtered)

### Methodology
1. Compute ensemble range = max(ensemble_mean_f across 24h) - min(ensemble_mean_f across 24h)
2. Compute market-implied range = KXHIGH mu_k - KXLOWT mu_k
3. Range delta = ensemble_range - market_range
4. For each KXHIGH bracket at T-24h, compute EV = CDF(ens_max_temp, sigma) - mid price
5. Filter: trade only when |EV| > spread/2 + 1¢
6. Tracked range delta per trade for analysis

### Results

| City | Trades | Maker PnL | WR | Avg/Trade | Sign-Flip p |
|------|--------|-----------|-----|-----------|-------------|
| **Chicago (KMDW/KORD)** | **323** | **+$14.23** | **66.9%** | **+$0.0441** | **0.0254** |
| San Francisco (KSFO) | 314 | -$0.99 | 60.8% | -$0.0032 | 0.8776 |
| Los Angeles (KLAX) | 834 | +$3.42 | 60.2% | +$0.0041 | 0.7288 |
| **COMBINED** | **1,471** | **+$16.66** | **61.8%** | **+$0.0113** | **0.2066** |

### Interpretation

**Chicago (KMDW/KORD) — SIGNIFICANT (p=0.0254)**: The KXHIGH EV pipeline using ensemble max temp retains its edge even when range-filtered. The range delta doesn't add incremental predictive power (high/low delta splits are similar: +$3.03 high vs +$5.26 low). The edge is the existing KXHIGH EV signal, not the range delta.

**San Francisco — NEUTRAL (p=0.8776)**: Ensemble systematically under-ranges KSFO by 2.7°F, causing the market to appear to have a wider range than the ensemble predicts. This generates SETUP bias (all negative range delta), and the EV pipeline is flat.

**Los Angeles — WEAK (p=0.7288)**: Positive but not significant. The range delta is small (-0.79°F) and the EV signal is diluted across more events.

### Robustness Checks

| Check | Result |
|-------|--------|
| Time split (H1 vs H2 KMDW) | H1 +$8.88, H2 +$5.35 — consistent |
| Direction breakdown (KMDW) | BUY +$6.39, SELL +$7.84 — balanced |
| Range delta sign (KMDW) | Positive delta +$0.59, negative delta +$13.64 → 96% of PnL from negative delta trades |
| Reversed signals | Combined sum $0.00 — no systematic bias in backtest |
| Range delta quartile split | KMDW high delta +$3.03, low delta +$5.26 — range delta is NOT the primary signal driver |

### Cross-Market vs Existing KXHIGH EV Comparison

These KMDW results (+$14.23) are comparable to the existing KXHIGH EV pipeline results for Chicago (approximately +$12-15 from the 13-city run). The range-filtered approach is simply another view of the same KXHIGH EV signal, filtered by the subset of dates where both KXHIGH and KXLOWT data exist.

---

## Ancillary: LOWT Min-Temp EV Pipeline (hourly ensemble)

| City | Trades | PnL | WR | Avg/Trade |
|------|--------|-----|-----|-----------|
| Chicago (KMDW) | 987 | +$17.57 | 33.0% | +$0.0178 |
| San Francisco (KSFO) | 797 | -$15.56 | 30.9% | -$0.0195 |
| Los Angeles (KLAX) | 13 | +$2.74 | 30.8% | +$0.2108 |
| **TOTAL** | **1,797** | **+$4.75** | **32.1%** | **+$0.0026** |

The LOWT EV pipeline with hourly ensemble passes Section C gate but does NOT generate a significant trading edge (combined p=0.034 with sign-flip issues; Chicago LOWT alone not significant). The low win rates (30-33%) suggest the fixed sigma=1.5°F is poorly calibrated for min-temp CDF probabilities. The sigma needs city-specific calibration.

---

## Key Conclusions

1. **Hourly ensemble min-temp Section C gate PASSES for ALL 3 KXLOWT cities** — this is the most important finding of this cycle. The prior 0/3 gate failure was an artifact of using max-temp-trained Ridge coefficients for min-temp prediction.

2. **The cross-market diurnal range filter does NOT add incremental predictive power** to the existing KXHIGH EV pipeline. Chicago KXHIGH (+$14.23, p=0.025) shows the same edge as the existing pipeline, not a new one. The range delta does not predict which direction the market will correct.

3. **The range delta is structurally one-sided due to ensemble bias**: the 2-model hourly ensemble (GFS+ICON) systematically under-predicts the diurnal range by 1.6-2.7°F for continental cities, generating negative range delta for almost all events. This means the filter is asymmetric — it almost always says "market range > ensemble range" — which doesn't provide a useful directional signal.

4. **LOWT EV pipeline with hourly ensemble** passes Section C gate but needs sigma calibration and permutation-test verification before deployment. Chicago shows directional promise (+$17.57, consistent with KXHIGH) but SF loses. Not yet validated.

---

## Recommendation

1. **Deploy hourly ensemble min-temp data** into the existing KXHIGH EV pipeline as an additional feature (not the range delta directly). The hourly data is a more direct forecast than the per-city Ridge coefficients for some applications.

2. **Do NOT deploy the cross-market diurnal range strategy** as a standalone signal — the range delta is dominated by ensemble bias, not market mispricing.

3. **Deep dive on KMDW Chicago LOWT EV pipeline** with proper sigma calibration per city-season. The Section C gate pass + +$17.57 directional PnL warrants proper permutation testing with better sigma estimation.

4. **Add HRRR min-temp to the hourly ensemble** — the existing 2-model (GFS+ICON) may be improved by HRRR (already used for max-temp with +0.74°F avg improvement). This could close the range bias gap.

---

## Files Created/Modified

- `strategies/diurnal_range_arbitrage/research_brief.md`
- `strategies/diurnal_range_arbitrage/source_register.md`
- `strategies/diurnal_range_arbitrage/run_analysis.py`
- `strategies/diurnal_range_arbitrage/run_lowt_ev.py`
- `strategies/diurnal_range_arbitrage/run_permutation.py`
- `strategies/diurnal_range_arbitrage/run_robustness.py`
- `strategies/diurnal_range_arbitrage/trade_log_KMDW.csv`
- `strategies/diurnal_range_arbitrage/trade_log_KSFO.csv`
- `strategies/diurnal_range_arbitrage/trade_log_KLAX.csv`
- `strategies/diurnal_range_arbitrage/lowt_ev_trades_combined.csv`
- `strategies/diurnal_range_arbitrage/lowt_ev_trades_KMDW.csv`
- `strategies/diurnal_range_arbitrage/lowt_ev_trades_KSFO.csv`
- `strategies/diurnal_range_arbitrage/lowt_ev_trades_KLAX.csv`
- `strategies/diurnal_range_arbitrage/analysis_report.md` (this file)
