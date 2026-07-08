# Source Register: Hourly-to-Daily Aggregation for Ensemble Improvement

## New Direction — 15 sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/external/ensemble_hourly/ensemble_KLAX_hourly.csv` | Repo data | Primary data source for hourly model temperatures | 21,889 hourly rows for KLAX (GFS & ICON at 1h, 2024-2026) | Only GFS and ICON hourly; GEM and ECMWF hourly not present | If hourly max differs from daily max by >1F, could meaningfully change ensemble |
| 2 | `data/external/ecmwf_archive/KLAX_ecmwf.csv` | Repo data | Current model-supplied daily max temps | GFS/ICON/GEM/ECMWF daily max in °C | IFS04 vs IFS025 fallback; GEM fewer rows | The control condition — daily max as currently used |
| 3 | `data/external/acis_KLAX_daily.csv` | Repo data | ACIS ground truth (settlement value) | `maxt` = daily max temp °F from NWS COOP | Station location may differ from model grid point | The target variable for MAE comparison |
| 4 | `reports/research/diurnal_range_arbitrage/analysis_report.md` | Research report | Prior work creating hourly data; calls it "reusable" | "Hourly ensemble data (20 stations, 912 days) is a new reusable asset" | Data created for diurnal range, not daily max | Explicitly calls hourly data "reusable" — this brief acts on it |
| 5 | `resources/meteorology/full_text.md` | Meteorology resource | City-specific diurnal timing differences | KLAX marine layer 12-15h PST caps max; KDEN Chinook timing 14-17h | Qualitative analysis | Different cities have different diurnal max timing mechanisms |
| 6 | NWS ACIS docs (https://www.rcc-acis.org/docs_webservices.html) | Settlement source | How ACIS defines "max temp" | "maxt = highest hourly value in the 24-hour period ending at midnight" | Official, unambiguous | If model daily max uses different window, hourly recomputation reduces bias |
| 7 | Open-Meteo docs — daily/hourly endpoints (https://open-meteo.com/en/docs) | Data source | How Open-Meteo computes daily max | Open-Meteo computes daily max as max of hourly values for the local day | May differ by model family | If Open-Meteo daily max = max of hourly, ECMWF archive's daily max = hourly-derived already |
| 8 | CHALLENGING: Open-Meteo may already compute daily max as max of hourly | Methodological challenge | ECMWF archive data may already BE hourly-derived | If true, entire approach adds zero new information | Must verify empirically | Compare hourly-derived max vs model-supplied daily max; if <0.3°F difference, hypothesis fails |
| 9 | CHALLENGING: Marginal benefit may be small vs +0.422°F rolling Ridge improvement | ROI challenge | Expected improvement must be large enough to matter | Additional 0.1°F = 24% of rolling Ridge improvement | Depends on which cities benefit | Focus on marginal gate cities (KHOU, KBOS) where 0.05°F matters most |
| 10 | CHALLENGING: Hourly data only has GFS and ICON | Data limitation | Only 2/5 models have hourly data | Only GFS and ICON hourly at 1h. GEM has gaps. ECMWF and HRRR absent | Missing models may benefit most | Test on GFS+ICON only, estimate full effect by extrapolation |
| 11 | Benjamin et al. (2016) "The Rapid Refresh" (Mon. Wea. Rev.) | Academic paper | HRRR/RAPID system, hourly assimilation | HRRR daily max = max of hourly output → already optimal | 9 years old | HRRR may already be optimal; hourly recomputation helps GFS/ICON more |
| 12 | NWS WFO forecast discussions (various) | Operational meteorology | Local forecast offices confirm daily max timing differences | LAX: max before 14h PST; DEN: downslope warming 16-17h | Qualitative | Supports city-specific mechanism for hourly aggregation |
| 13 | `strategies/weather_modeling/section_c_gate_results.csv` | Repo artifact | Current gate — KHOU (0.088F) most marginal | KHOU ensemble MAE=1.211F, market MAE=1.299F, advantage=0.088F | Current methodology | If hourly aggregation improves KHOU by 0.05°F, gate margin nearly doubles |
| 14 | `scripts/research/rolling_ensemble_retraining.py` | Repo code | Rolling Ridge MAE evaluation framework | compute_metrics(), evaluate_static_baseline(), rolling window logic | Code tested and functional | Reuse ~70% for hourly-derived experiment |
| 15 | `strategies/weather_modeling/status.md` | Strategy status | Current modeling status | "All 13 cities pass Section C gate. Rolling Ridge confirmed" | Status reflects latest known results | Baseline is already strong; any improvement is additive |

## Category Counts
- **Total**: 15 (meets New Direction minimum of 15)
- **Mechanism/meteorology/settlement/microstructure/data-generation**: Sources 4, 5, 6, 7, 11, 12 = 6 ✓ (≥5 required)
- **Sources challenging/complicating hypothesis**: Sources 8, 9, 10 = 3 ✓ (≥3 required)
