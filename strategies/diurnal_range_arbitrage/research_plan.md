# Research Plan: Diurnal Range Arbitrage

## Phase 1: Data Assembly (COMPLETE)
- [x] Collect hourly ensemble data for KMDW, KSFO, KLAX (20 stations available)
- [x] Extract daily min and max from hourly ensemble_mean_f
- [x] Compute KXHIGH mu_k from T-24h bracket prices (probability-weighted mean)
- [x] Compute KXLOWT mu_k from LOWT bracket prices (rank-1 bracket center)
- [x] Merge all data sources by date

## Phase 2: Section C Gate (COMPLETE)
- [x] Compare hourly ensemble min-temp MAE vs KXLOWT market mu_k MAE
- [x] Test: does the ensemble beat the market for min-temp prediction?
- [x] Result: ALL 3 cities PASS — breakthrough finding

## Phase 3: Diurnal Range Characterization (COMPLETE)
- [x] Compute ensemble daily range = max - min of hourly ensemble_mean_f
- [x] Compare ensemble range vs ACIS actual range (MAE, bias, correlation)
- [x] Compute market-implied range = KXHIGH mu_k - KXLOWT mu_k
- [x] Compute range delta = ensemble_range - market_range

## Phase 4: Cross-Market EV Pipeline (COMPLETE)
- [x] Run KXHIGH EV pipeline on dates with both KXHIGH and KXLOWT data
- [x] Filter by range delta magnitude
- [x] Sign-flip permutation test (5000 iterations)
- [x] Per-city breakdown and robustness checks (time split, direction, sign)

## Phase 5: LOWT Min-Temp EV Pipeline (COMPLETE)
- [x] Run KXLOWT EV pipeline using hourly ensemble min temp as prediction
- [x] Evaluate PnL, WR, per-city breakdown

## Phase 6: Documentation (COMPLETE)
- [x] Write analysis report
- [x] Update LOOP_STATE.md, NEXT_ACTIONS.md
- [x] Create strategy folder with about.md, status.md, assumptions.md, experiment_log.md

## Remaining
- [ ] Add HRRR min-temp to hourly ensemble to close range bias gap
- [ ] Proper sigma calibration for KXLOWT CDF computation
