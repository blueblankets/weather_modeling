# Loop State

Date: 2026-07-07 (update 42 — 03:00 UTC)

## Current Objective

**v42 research cycle: Deep failing cities experiment — expanded features tested on all 6 gate-failing cities. KSFO shows most improvement (-0.247F → +0.076F gap) with marine layer + nonlinear features, but none pass the gate yet.**

### Timing
03:00 UTC Jul 7 — about 2h to Jul 6 trade settlement (~05:00 UTC Jul 7),
~26h to Jul 7 trade settlement (~05:00 UTC Jul 8).

## Settlement Schedule

| Event Date | Settlement Time | Positions | Status |
|---|---|---|---|
| Jul 6 | ~05:00 UTC Jul 7 (in ~2h) | KATL B89.5, KDCA B88.5, KBOS B75.5, KDEN B98.5 | All LOSSES confirmed. Automated settlement via Windows Task Scheduler (`\HermesAgent\HermesAgent_Jul6Settlement` at 05:00 UTC Jul 7, repeats every 10 min for 1 hour) — STATUS: Ready, verified. |
| Jul 7 | ~05:00 UTC Jul 8 | KATL B95.5, KDCA B87.5, KSFO B62.5, KBOS B65.5, KMIA B88.5 | Trade day TODAY (Jul 7). Peak heating ~12-18Z. |

## Automated Tasks

- **Jul 6 settlement**: Windows Task Scheduler `\HermesAgent\HermesAgent_Jul6Settlement` at 05:00 UTC Jul 7, retries every 10 min for 1 hour — STATUS: READY
- **Jul 7 peak temp check**: ~12-18Z Jul 7 (~09:00-15:00 UTC). Not yet due. Automated via next research cycle.

## Major Research Result: Failing Cities Expanded Features Experiment

### What Was Tested
Tested 5 feature sets per city (Raw model, SAFE+ECMWF, SAFE+Expanded, Expanded only, GFS+Bias) on all 6 gate-failing cities using the engineered_features_training.csv dataset with a 75/25 time-split and RidgeCV.

### Results

| City | Best Set | Best MAE | Market MAE | Gap | Was Gap |
|------|---------|---------|-----------|-----|---------|
| KPHX | GFS+Bias | 1.337F | 1.068F | +0.269F | -0.424F |
| KPHL | Raw model | 1.780F | 1.617F | +0.163F | -0.112F |
| KSFO | SAFE+Expanded | 1.839F | 1.763F | +0.076F | -0.247F |
| KORD | GFS+Bias | 2.259F | 1.650F | +0.609F | -0.631F |
| KSEA | Expanded only | 2.092F | 1.524F | +0.568F | -0.798F |
| KDEN | SAFE+Expanded | 3.045F | 1.928F | +1.117F | -1.211F |

Note: These use a different time split (75/25) than the original gate test (last 180 days OOS), so MAEs are not directly comparable to the original gate results.

### Key Findings

1. **KSFO most improved**: Marine layer + nonlinear features cut MAE by ~0.17F vs SAFE+ECMWF. The `gfs_sq` and `model_spread_sq` nonlinear terms, plus temperature trend, are the strongest signals. Gap improved from -0.247F to +0.076F — still not passing, but much closer.

2. **KSEA also improved**: Expanded-only features dropped MAE substantially (2.092F vs 2.322F original). Marine layer signal helps coastal cities.

3. **KPHX best raw improvement**: GFS+Bias (simple bias correction) gave 1.337F vs 1.492F original. Still far from market's 1.068F.

4. **KDEN still hardest**: Even with expanded features, MAE=3.045F vs market 1.928F. The terrain/elevation complexity requires fundamentally different modeling.

5. **KPHL simplest**: Raw 4-model was the best — expanded features overfit the limited (545 row) data.

6. **KORD**: Great Lakes thermal regulation resistant to all feature sets tested.

### Conclusion
The expanded features help but do not close the gate for any failing city. Coastal cities (KSFO, KSEA) respond best to marine layer + nonlinear features. The remaining gap likely requires:
- More data (3+ years for seasonal patterns)
- Different model architectures (not linear Ridge for complex terrain)
- External humidity/pressure/wind data (currently not in the training set)

### Files Updated
- `scripts/research/failing_cities_expanded_features.py` — New experiment script
- `scripts/research/ksfo_marine_layer_experiment.py` — KSFO-focused deep experiment

## Jul 6 Trades: All 4 Confirmed LOSSES — Awaiting API Settlement (~05:00 UTC)

Not yet settled (03:00 UTC — settlement at ~05:00 UTC). Task Scheduler auto-runs.

## Jul 7 Trades (5 open, trade day TODAY, settling ~05:00 UTC Jul 8)

### Existing Positions:
1. **KATL B95.5 @ $0.04** — Ridge pred ~93.5F, well below 95F bracket. LIKELY LOSS.
2. **KDCA B87.5 @ $0.115** — Ridge pred ~84.5F, well below 87F bracket. LIKELY LOSS.
3. **KSFO B62.5 @ $0.15** — Ridge pred ~63.4F, at bracket boundary (62-63F). MARGINAL LOSS (~85% loss, ~15% win).

### Newly Paper-Traded (from previous cycle):
4. **KMIA B88.5 (88-89F) @ $0.04** — Ridge pred 90.0F, sigma 1.2F, P(hit)=16.3%, EV=+11.80¢, Kelly=65.6%.
5. **KBOS B65.5 (65-66F) @ $0.10** — Ridge pred 66.7F, sigma 2.0F, P(hit)=16.4%, EV=+8.41¢, Kelly=26.3%.

## Portfolio Summary
- **Total cost basis**: $1.305 across 9 positions
- **Jul 6 trades (4)**: All LOSSES = -$0.86 realized (settlement automated)
- **Jul 7 trades (5)**: Trade day today
  - KATL B95.5, KDCA B87.5, KSFO B62.5 — projected losses
  - **KMIA B88.5** — 16.3% P(hit) positive EV
  - **KBOS B65.5** — 16.4% P(hit) positive EV
- **Current market value**: ~$0.365 (cost=$1.305, unrealized PnL=-$0.940)

## Jul 8+ Events Check
No Jul 8+ events active for any gate-passing city as of 03:00 UTC Jul 7.

## Current Weather Observations (03:00 UTC = nighttime)
- All stations well below peak-heating temps. Peak heating (~12-18Z) is ~6h from now.

## Next Steps
1. **~05:00 UTC Jul 7** — Settlement capture for Jul 6 trades (automated via Windows Task Scheduler)
2. **Jul 7 peak heating (~12-18Z / 08:00-14:00 EDT)** — Check NWS actuals for KATL/KDCA/KSFO/KMIA/KBOS via next research cycle
3. **Failing city ensemble improvement** — Coastal cities (KSFO, KSEA) respond to marine layer features but still don't pass. Next attempt: add external humidity/wind data from NWS or ACIS to improve marine layer detection.
4. **Market making Phase 1** — Continuous order book collection needed. Check if GCP VM data is available.
