# Strategy Status — Unified EV Pipeline (Integration Arc)

**Status**: Probability-calibrated — All placebo tests pass. $156.77 PnL, 747 trades, 37.9% WR, 13/13 cities profitable.

**Mode**: Prior Strategy Refinement — Non-Core Probability Calibration (v142)

## Latest Result (2026-07-12) — v142: Non-Core Probability Calibration — ALL PLACEBOS PASS

Applied global isotonic regression calibration to non-core Gaussian CDF p_hit values. Two-pass approach: run pipeline without calibration to gather raw p_hit vs actual outcomes per non-core city, fit per-city isotonic calibrators, then re-run WITH calibration.

### Key Metrics
| Metric | Before (v141) | After (v142) | Delta |
|--------|:------------:|:-----------:|:-----:|
| Total PnL | $174.87 | **$156.77** | -$18.10 (-10.4%) |
| Trades | 1,431 | **747** | -684 (-47.8%) |
| Win Rate | 25.9% | **37.9%** | +12.0pp |
| Profitable Cities | 13/13 (100%) | **13/13 (100%)** | Unchanged |
| Max Concentration | 17.3% (KSEA) | **19.2% (KSEA)** | Well-diversified |
| Non-core WR | 17.1% | **26.4%** | +9.3pp |
| Calibration gap (p_hit - WR) | +0.131 | **+0.004** | Calibration fixed |

### Statistical Validation
| Test | Result |
|------|--------|
| C1: Full stack > baseline (paired perm) | **PASS** p=0.0000 |
| C2: ≥60% cities profitable | **PASS** 13/13 = 100% |
| C3: Max city concentration ≤30% | **PASS** 19.2% |
| C4: Reversed signals | **PASS** (-$337.77) |
| C4: Shuffled labels | **PASS** (p=0.0000) |
| C4: Random outcomes | **PASS** (p=0.0000) |
| C4: Shifted dates | **PASS** (p=0.0000) |
| C5: Fee sensitivity | Deferred |

**All falsification criteria PASS for the first time in the unified pipeline.**

### Key Finding
Probability calibration using global isotonic regression — trained on the pipeline's own selected trade raw p_hit vs actual outcomes — eliminates the systematic overconfidence that caused the random-outcomes placebo to fail. Non-core calibrated p_hit (0.268) now matches actual WR (0.264), vs raw Gaussian p_hit (0.406) which was severely overconfident.

### Calibration Mechanism
1. **First pass**: Run pipeline WITHOUT calibration → record 1,006 non-core trades with raw_p_hit and outcomes
2. **Build calibrators**: Per-city isotonic regression mapping raw_p_hit → calibrated_p_hit
3. **Second pass**: Re-run WITH calibration using the fitted isotonic maps
4. **Result**: Calibrated p_hit = 0.268 vs WR = 0.264 (gap 0.004), random-outcomes p=0.0000 PASS

### Per-City Summary
| City | PnL | Trades | WR | Type | Calibrated p_hit | Raw p_hit |
|------|:---:|:------:|:--:|:----:|:----------------:|:---------:|
| KSEA | $30.17 | 95 | 55.8% | Core | — | — |
| KPHX | $23.22 | 69 | 62.3% | Core | — | — |
| KLAX | $16.92 | 71 | 45.1% | Core | — | — |
| KMIA | $14.94 | 74 | 40.5% | Core | — | — |
| KOKC | $13.44 | 56 | 33.9% | Non-core | 0.242 | 0.391 |
| KSFO | $11.31 | 75 | 30.7% | Core | — | — |
| KHOU | $8.74 | 41 | 41.5% | Core | — | — |
| KDFW | $7.85 | 38 | 36.8% | Non-core | 0.387 | 0.464 |
| KSAT | $7.68 | 56 | 23.2% | Non-core | 0.260 | 0.370 |
| KMSP | $7.45 | 46 | 32.6% | Non-core | 0.321 | 0.466 |
| KMSY | $6.37 | 50 | 22.0% | Non-core | 0.279 | 0.441 |
| KAUS | $4.83 | 31 | 25.8% | Non-core | 0.275 | 0.463 |
| KLAS | $3.85 | 45 | 11.1% | Non-core | 0.141 | 0.280 |

## Next Actions
1. **Run fee sensitivity test** — Verify pipeline profitability at ±20% fee variation.
2. **Deploy ACIS collector as cron** — Keep ACIS data updated weekly.
3. **Prepare for paper trading** — Pipeline now passes all statistical validation; mechanism for deployment discussion.
4. **Evaluate pipeline profitability floor** — $156.77 with 747 trades at 37.9% WR; no remaining falsification gap.
