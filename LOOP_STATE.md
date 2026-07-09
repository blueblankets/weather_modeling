|# Loop State
|
|Date: 2026-07-08 (update — v124: NWS CLI Settlement Resolution Mispricing — KLAX — HYPOTHESIS FALSIFIED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)

## Completed Work

### v123: KORD Lake Michigan SST Lake-Breeze Ensemble Error Correction (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

**Mode**: New Direction — First test of Lake Michigan SST + wind-direction features as KORD 5-model rolling Ridge ensemble error predictor. The mechanism (lake-breeze mesoscale dynamics) was identified as KORD's primary bottleneck in 3 prior failing-cities diagnoses. Data collected: NDBC buoy SST (467 days), Open-Meteo hourly wind (22,080 rows), LMHOFS FVCOM gridded SST (31 days).

**Result**: **ALL FALSIFICATION CRITERIA FAIL — HYPOTHESIS FALSIFIED.** Lake-breeze features degrade MAE by -0.0266°F (-2.87%) on the 5-model (GFS/ICON/GEM/ECMWF IFS04/IFS025 + HRRR) rolling Ridge baseline:
- Overall: Baseline MAE 0.9445°F vs Augmented 0.9521°F (-0.0266°F)
- ΔT vs abs_error correlation: -0.0234 (essentially zero)
- Lake-breeze days (N=10): +0.1218°F improvement (small + promising but only 18% of total breeze days reachable due to SST data gaps)
- Non-breeze days (N=194): -0.0342°F degradation (net-negative trade-off)

#### Key findings
1. **Root cause**: HRRR at 3km already resolves lake-breeze effects. The 5-model ensemble (0.9445°F MAE) is far below the Section C gate threshold. Lake SST data adds no new information beyond HRRR.
2. **Buoy SST spatial mismatch**: Chicago Buoy 45198 is ~14mi offshore in 85ft water — too distant and deep to capture the nearshore surface temperature that drives the lake breeze at KORD.
3. **Data availability limited**: SST data starts May 2024 (50% NaN delta_t values). Only 10 of 55 total lake-breeze days had sufficient data density for the rolling evaluation.
4. **The lake-breeze mechanism is real but already priced in by HRRR**. The 5-model ensemble with HRRR captures what SST data alone would provide.
5. **Prior meteorology diagnosis updated**: The "KORD needs lake SST" hypothesis (from the abridged meteorology notes) is refuted. HRRR resolves the lake-breeze mechanism.

#### Files
- `scripts/research/kord_lake_breeze_correction.py` — 4-model experiment script
- `scripts/research/kord_lake_breeze_correction_v5.py` — 5-model+HRRR experiment script
- `reports/research/kord_lake_breeze_correction/research_brief.md` — Research brief (18 sources)
- `reports/research/kord_lake_breeze_correction/source_register.md` — Source register (18 sources)
- `reports/research/kord_lake_breeze_correction/analysis_report.md` — Full analysis report
- `reports/research/kord_lake_breeze_correction/kord_5model_baseline.csv` — Baseline results
- `reports/research/kord_lake_breeze_correction/kord_5model_augmented.csv` — Augmented results
- `reports/research/kord_lake_breeze_correction/summary_5model.json` — JSON summary

|#### Recommendation
|- **Do NOT deploy lake SST features** for KORD ensemble prediction
|- **Do NOT pursue KORD-specific ensemble improvement further** — 0.94°F MAE is below Section C gate threshold; moving on is optimal
|- **Update meteorology resource notes** to reflect HRRR sufficiency for KORD lake breeze
|
|### v124: NWS CLI Settlement Resolution Mispricing — KLAX (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08
|
|**Mode**: New Direction — First systematic test of settlement source resolution (NWS CLI vs hourly METAR) as a structural trading edge for KLAX KXHIGH temperature markets, integrated into the ECDF-based rolling Ridge EV pipeline.
|
|**Result**: **1/4 FALSIFICATION CRITERIA PASS — HYPOTHESIS FALSIFIED.** The NWS > METAR discrepancy is confirmed (+0.764°F, 62.1% of days, N=449, p<0.000001) but does NOT produce a tradeable edge:
|- F1 (NWS > METAR > 55%): **PASS** — 62.1%
|- F2 (Predictor AUC > 0.60): **FAIL** — AUC 0.5508
|- F3 (Additive PnL > $5.00): **FAIL** — High-spread overlay generates -$84.03 maker vs +$617.87 low-spread
|- F4 (Positive Sharpe, p < 0.10): **FAIL** — Combined overlay Sharpe 0.28, p = 0.8875
|
|#### Key findings
|1. **NWS > METAR discrepancy confirmed**: +0.764°F mean, 62.1% of days, 16.9% >= 2°F. Asymmetric (279 vs 16). This is a robust physical phenomenon.
|2. **But the market correctly prices warm-side brackets**: On low-spread (certain) days, the warmest bracket wins 58%. On high-spread (uncertain) days, it wins 41.7%. The NWS > METAR effect (+0.764°F) is too small to overcome market uncertainty pricing.
|3. **The existing EV pipeline already captures the settlement source**: Rolling Ridge + ECDF trains on ACIS (NWS CLI) ground truth. No conditional overlay can add PnL beyond what the baseline pipeline already achieves.
|4. **Greater-type brackets show promise but not actionable**: $+139.16 on high-spread days (14.6% WR, Sharpe 1.81) driven by outlier events.
|
|#### Recommendation
|- **Do NOT deploy the NWS CLI warm-side overlay**
|- **Do NOT pursue NWS CLI vs METAR settlement edge further**
|- **Do update meteorology resources**: Document the +0.764°F discrepancy as a confirmed KLAX physical phenomenon
|
|#### Source Register Counts
- Total substantive sources: 18 (meets 15 minimum for New Direction)
- Mechanism/meteorology sources: 12 (exceeds 5 minimum)
- Challenging sources: 6 (exceeds 3 minimum)

### v122: KSFO GFS h14 Single-Hour Predictor in ECDF-based EV Pipeline (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

**Mode**: New Direction — First test of the v121 serendipitous finding (KSFO GFS h14 MAE=1.855°F vs 2.265°F baseline, +18.1%) in the ECDF-based rolling Ridge EV pipeline. Hypothesis: GFS h14 as sole predictor improves KSFO maker PnL by >=15% vs 5-model rolling Ridge + ECDF.

**Result**: **ALL FALSIFICATION CRITERIA FAIL — HYPOTHESIS FALSIFIED.** GFS h14 underperforms the 5-model baseline in every dimension:
- KSFO MAE: 1.739°F (GFS h14) vs 1.551°F (5-model) = -0.189°F degradation
- KSFO Maker PnL: **$6.94 vs $15.25 = -$8.31 (-54.5%)**
- Win rate: 63.0% vs 65.5% = -2.5pp
- All 4 coastal cities degrade with GFS h14: KLAX -$19.15, KSEA -$9.54, KBOS -$9.54

#### Key findings
1. **Root cause**: The v121 finding was valid only against the old 2-model (GFS+ICON daily max) static Ridge baseline (2.265°F). The current 5-model rolling Ridge baseline is too strong (1.551°F) — GFS h14 cannot beat it.
2. **The 5-model rolling Ridge + HRRR ensemble is now the dominant temperature predictor** for KSFO.
3. **v121 recommendation revised**: Do NOT deploy GFS h14 for KSFO.
4. Both GFS h14 and 5-model residuals are statistically non-normal.

#### Recommendation
- **Do NOT deploy GFS h14 for KSFO EV pipeline**
- 5-model rolling Ridge + ECDF remains the strongest KSFO configuration
- Cross-reference v121 to note that the KSFO finding is superseded

### v121: Multi-Hour Ensemble Prediction via Full Diurnal Forecast Cycle (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

(unchanged — see prior LOOP_STATE for full details)

**NOTE: v121 KSFO GFS h14 finding superseded by v122/v123.** GFS h14 underperforms 5-model rolling Ridge + ECDF.

### v120: Intraday Ensemble Forecast Convergence as Error Predictor (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

(unchanged — see prior LOOP_STATE for full details)

### v119: Empirical CDF vs Gaussian CDF for EV Pipeline Bracket Selection (New Direction) — HYPOTHESIS CONFIRMED 2026-07-08

(unchanged — see prior LOOP_STATE for full details)

### v118: Quantile Mapping Calibration — Post-Processing Correction (New Direction) — HYPOTHESIS FALSIFIED 2026-07-08

(unchanged — see prior LOOP_STATE)

### v117: City-Specific Model Subset EV Pipeline Implementation (Prior Strategy Refinement) — HYPOTHESIS CONFIRMED 2026-07-08

(unchanged — see prior LOOP_STATE)
