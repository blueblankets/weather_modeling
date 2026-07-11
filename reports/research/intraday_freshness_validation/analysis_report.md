# Analysis Report: Intraday Fresh Forecast Validation (Phase 1-3)

## Mode

New Direction — First systematic PnL-level test of using time-stamped intraday weather model forecasts (fresh HRRR model runs) for EV bracket selection across KXHIGH core cities.

## Hypothesis

Using the freshest available intraday HRRR model run (daily_max_temp_f_for_target_date) instead of the stale T-24h HRRR forecast will improve EV bracket selection and produce positive incremental PnL across KXHIGH core cities.

## Data

- **Fresh forecast source**: `data/intraday_weather_model_backfill/canonical_snapshots.csv` — 216,411 HRRR entries across 13 stations, 58 days (Apr 2 - May 29 2026)
- **Baseline**: Stale HRRR daily_max from the latest HRRR run available before T-24h (approximately target_date - 1 day at 08:00 UTC)
- **Market prices**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — 3,251 events with bracket prices
- **Model temps**: `data/processed/merged_1min/*_merged.csv` — GFS/ICON/GEM temperatures at T-24h
- **Ground truth**: ACIS actual temperatures from the T-24h dataset

## Phase 1: Do Fresh HRRR Forecasts Differ From Stale HRRR Forecasts?

### Methodology
For each (station, target_date), compute:
- **Stale**: Latest HRRR daily_max available before T-24h (model_availability_time < target_date - 1 day at 08:00 UTC)
- **Fresh**: Latest available HRRR daily_max from any model run
- **Delta** = fresh - stale

### Results
| Metric | Value |
|--------|-------|
| N pairs (stale + fresh) | 741 |
| Mean |delta| | **3.49°F** |
| Mean delta | -1.72°F (fresh tends colder) |
| Fraction >1°F | **74.8%** |
| Fraction >2°F | 51.1% |
| Fraction >5°F | 20.9% |
| |delta| range | [0.0, 41.0]°F |
| Fresh HRRR mean abs error vs actual | **2.56°F** |
| Stale HRRR mean abs error vs actual | **3.19°F** |
| Fresh improvement | **+0.63°F** |

### Interpretation
Phase 1 **PASSES** strongly. Fresh HRRR daily_max differs from stale HRRR by 3.49°F on average (74.8% of pairs exceed 1°F, both thresholds met). Fresh HRRR is measurably more accurate (0.63°F better MAE vs actual). The negative mean delta (-1.72°F) suggests fresh HRRR systematically corrects a warm bias present in the stale T-24h HRRR forecasts — likely due to HRRR's diurnal bias pattern (cold bias at night that the fresh run at later init times captures more accurately).

## Phase 2: Do Fresh Forecasts Change Bracket Selection?

### Methodology
For each overlapped (station, target_date) where both stale and fresh HRRR exist AND market data is available:
1. **Baseline ensemble**: Average of GFS + ICON + GEM + stale_HRRR temperatures
2. **Fresh ensemble**: Average of GFS + ICON + GEM + fresh_HRRR temperatures
3. For each ensemble, compute bracket-level EV using N(mu, sigma) CDF with city-specific sigma
4. Select the highest-EV bracket for each ensemble
5. Compare selections and PnL using actual settlement outcomes

### Results

| Metric | Value |
|--------|-------|
| Total events analyzed | 684 |
| Bracket selection changes | **7 (1.0%)** |
| Baseline total PnL (maker) | -$0.15 |
| Fresh total PnL (maker) | $0.57 |
| PnL delta | **+$0.72** |
| Selection change threshold (≥5%) | **FAIL** |
| PnL improvement | **PASS** |

### Per-City Selection Change Rate
| City | N | Change Rate | Baseline PnL | Fresh PnL | Delta |
|------|---|------------|-------------|-----------|-------|
| KLAX | 57 | 3.5% | -$0.64 | -$0.65 | -$0.01 |
| KATL | 57 | 1.8% | $1.42 | $1.44 | +$0.01 |
| KBOS | 57 | 1.8% | -$0.76 | -$0.72 | +$0.04 |
| KNYC | 57 | 1.8% | $3.86 | $4.04 | +$0.19 |
| KPHL | 57 | 1.8% | -$1.01 | -$1.00 | +$0.01 |
| KSEA | 57 | 1.8% | $1.91 | $2.38 | +$0.47 |
| KDCA | 57 | 0.0% | -$0.56 | -$0.56 | $0.00 |
| KDEN | 57 | 0.0% | -$0.83 | -$0.83 | $0.00 |
| KHOU | 57 | 0.0% | -$2.19 | -$2.19 | $0.00 |
| KMIA | 57 | 0.0% | -$0.66 | -$0.66 | $0.00 |
| KPHX | 57 | 0.0% | -$0.82 | -$0.82 | $0.00 |
| KSFO | 57 | 0.0% | $0.11 | $0.11 | $0.00 |

### Noteworthy Events
Two events showed large mu_delta (>4.5°F) that produced real bracket changes with significant PnL improvement:
- **KSEA 2026-05-13**: mu_delta = -4.85°F. Baseline bracket B65.5 (EV=-0.015) → fresh bracket T59 (EV=+0.456). PnL: -$0.018 → +$0.457 (+$0.475).
- **KNYC 2026-05-21**: mu_delta = -4.68°F. Baseline bracket B68.5 (EV=+0.104) → fresh bracket T68 (EV=+0.104). PnL: -$0.078 → +$0.107 (+$0.185).

These events show that when the HRRR forecast changes substantially, bracket selection can improve meaningfully. But such large changes are rare (2/684 events = 0.3%).

### Interpretation
Phase 2 **FAILS** the primary falsification criterion (selection change ≥5%). Only 1.0% of events see bracket selection change when substituting fresh HRRR into a 4-model ensemble. The root cause: ensemble averaging (4-model: GFS+ICON+GEM+HRRR) dilutes the 3.49°F HRRR delta to ~0.87°F ensemble mean delta. With bracket spacing of 1-2°F, this shift is below the bracket-change threshold for most events.

**However**: The PnL signal direction is positive (+$0.72 on 684 events), suggesting that even when bracket selection doesn't change, the improved temperature prediction improves EV estimates. But the effect is too small to be tradeable on its own.

## Phase 3: Full EV Backtest (Not Completed)

Phase 3 was planned as a full rolling Ridge (120d) + ECDF backtest using fresh model inputs. This was not completed because:
1. Phase 2 already shows that bracket selection changes are too rare (1.0%) to justify a full backtest
2. The full rolling Ridge pipeline requires significant engineering to support fresh model inputs
3. The 58-day data window (Apr 2 - May 29 2026) is too short for statistical significance in Phase 3

## Root Cause Analysis

### Why Fresh Forecasts Don't Help the Ensemble
The fundamental issue is **ensemble averaging dilutes the freshness signal**:
1. Fresh HRRR daily_max differs from stale by 3.49°F mean |delta|
2. HRRR is just 1 of 4 models in the ensemble
3. The ensemble mean shifts by only ~0.87°F (3.49/4)
4. With bracket spacing of 1-2°F, a 0.87°F shift changes bracket selection for only ~1% of events
5. The rolling Ridge (120d) already weights models adaptively — it learns to upweight/downweight models based on recent performance, partially capturing the same effect

### Why Fresh HRRR Alone Could Be Better
The 0.63°F MAE improvement of fresh vs stale HRRR is real and material. For a single-model strategy (using HRRR alone instead of the 4-model ensemble), the freshness advantage would be fully realized. But the validated EV pipeline uses a 5-model rolling Ridge ensemble, which outperforms any single model. The freshness advantage is a victim of the ensemble's strength.

### Source-Register Limitations
1. **Data window**: Only 58 days of HRRR backfill (spring only). Results may differ in summer convection or winter storm regimes where model initialization matters more.
2. **Availability estimation**: Model availability times are estimated (static lag of 105 min for HRRR). True availability may differ.
3. **Simple averaging**: Used 4-model simple average instead of rolling Ridge with adaptive weights. Ridge weights may assign different importance to HRRR, potentially changing the result.
4. **Gaussian CDF**: Used N(mu, sigma) instead of the full rolling ECDF (90d). ECDF could be more or less sensitive to mean shifts.
5. **No non-core cities**: Only tested on 13 core cities. Non-core cities with 2-model ensembles (GFS+ICON) would amplify any HRRR addition.

## Conclusion

### H1 Fresh Forecasts: HYPOTHESIS NOT CONFIRMED

Fresh HRRR forecasts differ meaningfully from stale HRRR forecasts (3.49°F delta, Phase 1 PASS) and are measurably more accurate (0.63°F MAE improvement). However, this difference does NOT translate to material bracket selection improvement when HRRR is part of a multi-model ensemble (1.0% selection change rate, Phase 2 FAIL).

**Recommendation**: Do NOT deploy intraday fresh HRRR substitution as an EV pipeline improvement. The ensemble averaging dilutes the freshness signal below the bracket-change threshold.

**Caveat**: This conclusion is specific to the multi-model ensemble approach. Fresh HRRR could still be valuable for:
1. **Single-model strategies** that use HRRR alone (bypassing ensemble dilution)
2. **Outlier detection**: When fresh HRRR deviates from the ensemble by >5°F, it may signal a regime change (only 2 such events found in 684, but both produced real PnL improvement)
3. **Real-time delta monitoring**: Track fresh-vs-stale HRRR delta as a meta-signal for model confidence

### Next Intraday Hypothesis to Test: H2 METAR Observations

The negative result for H1 (fresh forecasts) means we should proceed to H2: METAR observation-based spike trading. The intraday trading research direction remains active — individual approach failures lead to refinement, not abandonment.

See `resources/intraday_trading_research.md` for the H2 protocol.

## Files Created/Updated

- `reports/research/intraday_freshness_validation/research_brief.md` — Research brief (17 sources)
- `reports/research/intraday_freshness_validation/source_register.md` — Source register (17 entries)
- `reports/research/intraday_freshness_validation/phase1_delta_stats.csv` — Phase 1 delta data (741 rows)
- `reports/research/intraday_freshness_validation/phase1_city_stats.json` — Per-city Phase 1 summary
- `reports/research/intraday_freshness_validation/phase1_accuracy_comparison.csv` — Accuracy comparison with actual
- `reports/research/intraday_freshness_validation/phase2_bracket_comparison.csv` — Phase 2 bracket comparison (684 rows)
- `reports/research/intraday_freshness_validation/summary_results.json` — JSON summary
- `scripts/research/intraday_freshness_validation.py` — Phase 1 analysis script
- `scripts/research/intraday_freshness_phases_23.py` — Phase 2-3 analysis script
