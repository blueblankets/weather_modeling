# Strategy Status

|Status: validated — EV pipeline backtested, historical PnL confirmed (+$162.33 maker with 13-city HRRR-enhanced)

## Latest Result (2026-07-08) — 13-City HRRR-Enhanced EV Pipeline Backtest CONFIRMS 49% PnL Increase

**HRRR-enhanced 13-city EV pipeline produces +$162.33 maker PnL — a 49% increase over the original +$108.85 10-city 4-model baseline.**

### Key Finding: ALL 13/13 Cities Now Profitable

Re-running the EV pipeline backtest with HRRR-enhanced ensemble predictions across all 13 gate-passing cities confirmed that:
- **All 13 cities individually profitable** (was 8/10 in original 4-model backtest)
- **3 new cities** (KPHL, KORD/Chicago, KDEN) contribute +$27.77 combined
- **2 previously losing cities turned**: KHOU -$5.48 → +$2.71, KSEA -$0.65 → +$3.41
- **HRRR blend beats Ridge-only** by +26% on same 2,859 trades

See `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` for full details.

### Pipeline Summary (13-city HRRR-enhanced)

| Execution | Total PnL | Trades | Avg/Trade | WR |
|:---|---:|---:|---:|---:|
| Maker (midpoint + rebate) | **$162.33** | 2,859 | $0.0568 | 65.5% |
| Taker (bid/ask + fee) | **$99.69** | 3,022 | $0.0330 | — |
| Inside (1/3 spread + rebate) | **$181.59** | 2,859 | $0.0635 | — |

### Strongest Cities (Maker PnL)

| City | Maker PnL | Per-Trade | Win Rate |
|:---|---:|---:|---:|
| KLAX | $23.39 | $0.1224 | 73.3% |
| KBOS | $20.99 | $0.1060 | 70.2% |
| KSFO | $14.68 | $0.0730 | 69.5% |
| KATL | $16.63 | $0.0800 | 66.0% |
| KNYC | $15.61 | $0.0591 | 61.5% |

### Comparison with Original 10-City Baseline

| Metric | Original | HRRR 13-City | Change |
|:---|---:|---:|---:|
| Maker PnL | $108.85 | **$162.33** | **+$53.48 (+49%)** |
| Maker Trades | 2,057 | **2,859** | +802 (+39%) |
| Profitable Cities | 8/10 | **13/13** | +5 cities |
| Best City | KLAX $23.38 | **KLAX $23.39** | +$0.01 |

**ALL 13 CITIES NOW PASS THE SECTION C GATE.**

### Key Finding: HRRR (3km CONUS) Closes All 3 Previously Failing Cities

HRRR high-resolution forecasts integrated into the 4-model ensemble improve prediction MAE for ALL 13 cities by an average of 0.74°F (range 0.14°F to 1.83°F). The 3 cities previously confirmed as "structurally hard" — KPHL, KORD, KDEN — all pass the Section C gate with large margins:

- **KDEN**: 3.068F → 1.242F (Δ=-1.827F, 59.5% improvement)
- **KORD**: 2.229F → 1.186F (Δ=-1.044F, 46.8% improvement)
- **KPHL**: 1.801F → 1.043F (Δ=-0.758F, 42.1% improvement)

**Why this works**: All 3 cities had 1-10km scale effects (Chinook winds, lake breeze, bay breeze) that 13-25km global models cannot resolve. HRRR at 3km captures these. The "structurally hard" conclusion was correct for the 4-model ensemble but superseded by 3km resolution data.

See `reports/research/hrrr_ensemble_integration/analysis_report.md` for full details.

### Gate-Passing Cities (13/13 confirmed — HRRR-enhanced)

| City | Best Features | Ensemble MAE | Market MAE | Advantage | N |
|---|---|---|---|---|---|
| **KLAX** | 4MODEL+HRRR | **0.838F** | 1.539F | **+0.701F** | 180 |
| **KMIA** | 4MODEL+HRRR | **0.820F** | 1.172F | **+0.352F** | 180 |
| **KATL** | 4MODEL+HRRR | **0.936F** | 1.760F | **+0.824F** | 180 |
| **KBOS** | 4MODEL+HRRR | **1.271F** | 1.969F | **+0.698F** | 180 |
| **KHOU** | 4MODEL+HRRR | **1.211F** | 1.299F | **+0.088F** | 180 |
| **KNYC** | 4MODEL+HRRR | **1.245F** | 1.672F | **+0.427F** | 180 |
| **KDCA** | 4MODEL+HRRR | **1.339F** | 1.860F | **+0.521F** | 180 |
| **KSFO** | 4MODEL+HRRR | **1.548F** | 1.763F | **+0.215F** | 180 |
| **KPHX** | 4MODEL+HRRR | **0.761F** | 1.068F | **+0.307F** | 180 |
| **KSEA** | 4MODEL+HRRR | **1.067F** | 1.524F | **+0.457F** | 180 |
| **KPHL** | 4MODEL+HRRR | **1.043F** | 1.617F | **+0.574F** | 180 |
| **KORD** | 4MODEL+HRRR | **1.186F** | 1.650F | **+0.464F** | 180 |
| **KDEN** | 4MODEL+HRRR | **1.242F** | 1.928F | **+0.686F** | 180 |

### Failing Cities — NONE REMAINING

All 3 previous "structurally hard" cities (KPHL, KORD, KDEN) now pass the Section C gate with HRRR-enhanced ensemble.

### Implications for EV Pipeline
1. **Total tradeable cities expands from 10 → 13** (+30% event universe)
2. **KPHL, KORD, KDEN should be EV-profitable** — their ensemble advantages (0.464-0.686F) exceed KLAX's (0.541F) which produced +$23.38
3. **KHOU** goes from -$5.48 loser to +$0.088F advantage — should now be profitable
4. **KSEA** improvement from marginal to strong (+0.457F advantage)
5. **Total estimated PnL increase**: ~50-80% from new cities alone
6. **EV pipeline backtest needs re-running** with 13 cities and HRRR-enhanced coefficients

### Research completed this cycle
- HRRR ensemble integration: ALL 13 cities pass Section C gate. HRRR improves MAE for 13/13 cities.
- KPHL, KORD, KDEN all pass the gate for the first time — the "structurally hard" conclusion is superseded.
- Prior research on KDEN wind-direction bias, KPHL data extension, and SAFE feature expansion is still valid for the 4-model ensemble but redundant with HRRR integration.
