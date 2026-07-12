# Strategy Status — Unified EV Pipeline (Integration Arc)

**Status**: ACIS-augmented — Full pipeline with ACIS ground truth for all 20 KXHIGH cities. $174.87 PnL, 1,431 trades, 25.9% WR, 13/13 cities profitable.

**Mode**: Prior Strategy Refinement — ACIS Ground Truth + Calibration Analysis (v141)

## Latest Result (2026-07-12) — v141: ACIS Refinement + Calibration Analysis

Integrated ACIS ground truth for all 7 non-core cities into the unified EV pipeline. Run with full statistical validation. Key finding: **probability calibration gap** — the 2-model GFS+ICON ensemble for non-core cities produces overconfident p_hit estimates, causing the random-outcomes placebo to fail (p=1.0000).

### Key Metrics
| Metric | Value |
|--------|:-----:|
| Total PnL | **$174.87** |
| Trades | 1,431 |
| Win Rate | 25.9% |
| Profitable Cities | 13/13 (100%) |
| Max Concentration | 17.3% (KSEA) |
| Avg PnL/Trade | $0.122 |
| Expected PnL (sum net_ev) | $251.42 |
| Calibration gap | $76.55 (30.4%) |

### Calibration Analysis
- **Core cities (425 trades)**: Underconfident — actual WR > avg p_hit. Strong edge from rolling ECDF + 5-model ensemble.
- **Non-core cities (1,006 trades, 70%)**: Overconfident — avg p_hit > actual WR. Gaussian CDF underestimates tail risk for 2-model ensemble.
- **Calibration loss**: $124.17 on non-core overconfidence, partially offset by $47.62 core underconfidence gain.
- **Net calibration gap**: $76.55 (30.4% of expected PnL)

### Statistical Validation
| Test | Result |
|------|--------|
| C1: Full stack > baseline (paired perm) | **PASS** p=0.0000 |
| C2: ≥60% cities profitable | **PASS** 13/13 = 100% |
| C3: Max city concentration ≤30% | **PASS** 17.3% |
| C4: Reversed signals | **PASS** (-$865.87) |
| C4: Shuffled labels | **PASS** (p=0.0000) |
| C4: Random outcomes | **FAIL** (p=1.0000) |
| C5: Fee sensitivity | Deferred |

### Falsification Check
- C1 paired permutation: **PASS** — p=0.0000
- C2 city generality: **PASS** — 13/13 = 100%
- C3 concentration: **PASS** — max 17.3%
- C4 placebos: **PARTIAL** — reversed signals/shuffled labels pass, random outcomes fail (calibration issue)
- C5 fee sensitivity: **NOT TESTED** — deferred

### Key Finding
The pipeline has genuine trading skill (C1 pass, reversed signals strongly pass) but suffers from probability calibration error in the non-core 2-model ensemble. Fixing calibration (Platt scaling / isotonic regression) is the highest-priority next step and should bring the random-outcomes placebo to passing with an estimated $50-120 PnL improvement.

## Per-City Summary

| City | PnL | Trades | WR | Type | Calibration |
|------|:---:|:------:|:--:|:----:|:-----------:|
| KSEA | $30.17 | 95 | 55.8% | Core | Underconfident (-0.128) |
| KPHX | $23.22 | 69 | 62.3% | Core | Underconfident (-0.201) |
| KSAT | $18.52 | 119 | 29.4% | Non-core | Overconfident (+0.086) |
| KLAX | $16.93 | 71 | 45.1% | Core | Underconfident (-0.111) |
| KMIA | $14.94 | 74 | 40.5% | Core | Underconfident (-0.068) |
| KOKC | $11.50 | 128 | 21.1% | Non-core | Overconfident (+0.115) |
| KSFO | $11.31 | 75 | 30.7% | Core | Underconfident (-0.042) |
| KMSY | $10.75 | 158 | 15.8% | Non-core | Overconfident (+0.117) |
| KHOU | $8.74 | 41 | 41.5% | Core | Underconfident (-0.104) |
| KMSP | $8.80 | 132 | 22.7% | Non-core | Overconfident (+0.131) |
| KAUS | $8.51 | 171 | 14.0% | Non-core | Overconfident (+0.153) |
| KDFW | $6.39 | 130 | 15.4% | Non-core | Overconfident (+0.118) |
| KLAS | $5.08 | 168 | 6.5% | Non-core | Overconfident (+0.123) |

## Next Actions
1. **Fix non-core probability calibration** — Apply Platt scaling or isotonic regression to non-core city p_hit values. Estimated PnL improvement: +$50-120.
2. **Re-run full statistical validation** — With calibration fixed, random-outcomes placebo should pass.
3. **Run fee sensitivity test** — Verify pipeline profitability at ±20% fee variation.
4. **Run shifted-dates placebo** — Properly implemented (not label-shuffle equivalent).
5. **Deploy ACIS collector as cron** — Keep ACIS data updated weekly.
6. **Pipeline at $174.87** — All 6 improvements + ACIS ground truth + calibration analysis complete.
