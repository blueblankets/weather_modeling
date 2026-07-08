# Loop State

Date: 2026-07-08 (update — Systematic Model-Level Error Decomposition COMPLETED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### Systematic Model-Level Error Decomposition (New Direction) — COMPLETED 2026-07-08
**Mode**: New Direction — First systematic decomposition of individual weather model (GFS, ICON, GEM) daily max temperature forecast errors by city, season, temperature regime, and model spread regime, using Open-Meteo multi-model data across all 13 KXHIGH cities.

**Result**: **HYPOTHESIS STRONGLY CONFIRMED — All 4 diagnostic falsification criteria pass.** Model-level error decomposition reveals systematic, city-specific, and regime-dependent bias structures that the equal-weight ensemble mean obscures.

#### Key findings
1. **GFS dominates overall** — best MAE in 10/13 cities (mean 1.170°F). ICON wins coastal/humid cluster (Houston, Miami, Denver).
2. **Model biases are large and systematic** — KSFO range 2.36°F between models, KHOU 1.84°F. All 13 cities show significant pairwise model differences (p<0.05).
3. **Model ranking reverses by regime for 7/13 cities** — ensemble beats best single model in 4-38% of regime cells, confirming regime-conditional compositing has headroom.
4. **Critical finding: equal-weight ensemble underperforms best single model in 12/13 cities** — the model_mean is 8-44% worse than the city-specific best model. A simple city-specific model selector would immediately improve accuracy.
5. **ECMWF is entirely absent from the dataset** — this is the single largest data gap. ECMWF IFS is the highest-skill global model and its addition would likely improve all 13 cities.
6. **Seasonal bias patterns confirm physical mechanisms**: KHOU JJA GFS cold bias (-1.80°F) from over-convection; KDEN GFS warm bias (+1.69°F) from orographic noise; KSFO summer GEM cold bias (-2.66°F) from marine-layer failure.
7. **Model errors are moderately correlated** (r=0.57-0.70) — not colinear, ensemble averaging provides real error reduction.
8. **Sign agreement analysis**: 12.9-61.1% mixed-sign rates confirm models disagree on error direction enough for ensemble to cancel noise.

#### Falsification check
- F1 (systematic biases): PASS — 13/13 cities, all pairs significant at p<0.05
- F2 (not equally accurate): PASS — mean GFS vs GEM gap 0.44°F (27.4%), no city <0.1°F range
- F3 (regime reversal): PASS — 7/13 cities show <80% top-model win rate; reversal exists
- F4 (ensemble suboptimal): PASS — equal-weight ensemble beats best single model in 1/13 cities
- F5 (market delta_mu link): DEFERRED to Phase 3

#### Recommendation
- **IMMEDIATE**: City-specific model selection (pick best single model per city) for 10-44% MAE improvement. Zero cost.
- **SHORT-TERM**: Regime-conditional composite for KHOU (drop GFS in JJA), KDEN (use ICON), KSFO (drop GEM spring/summer).
- **MEDIUM-TERM**: Collect ECMWF IFS data — it's the single biggest accuracy improvement available.
- **NEXT RESEARCH**: Phase 3 — merge model-level bias features with T-24h market data to test delta_mu prediction improvement.

#### Files
- `reports/research/model_error_decomposition/research_brief.md`
- `reports/research/model_error_decomposition/source_register.md` (25 sources)
- `reports/research/model_error_decomposition/analysis_report.md`
- `reports/research/model_error_decomposition/per_city_model_metrics.csv`
- `reports/research/model_error_decomposition/ensemble_improvement.csv`
- `reports/research/model_error_decomposition/seasonal_model_bias.csv`
- `reports/research/model_error_decomposition/regime_wins.csv`
- `reports/research/model_error_decomposition/model_errors_full.csv`
- `reports/research/model_error_decomposition/sign_agreement.csv`
- `reports/research/model_error_decomposition/summary.json`
- `scripts/research/model_error_decomposition.py`

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)
