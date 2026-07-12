# Experiment Log — Unified EV Pipeline

## v141: ACIS Refinement + Calibration Analysis (2026-07-12)

**Mode**: Prior Strategy Refinement
**Script**: `scripts/research/ev_pipeline_unified.py`

### Changes
1. Integrated ACIS ground truth for all 7 non-core KXHIGH cities (923 rows each)
2. Added p_hit threshold filter (≥0.15) — REMOVED after testing showed it didn't help
3. Added shifted-dates placebo test to statistical validation
4. Ran full calibration analysis

### Results
- **$174.87 PnL**, 1,431 trades, 25.9% WR, 13/13 cities profitable
- C1: Paired perm p=0.0000 PASS
- C2: 13/13 cities profitable PASS
- C3: max concentration 17.3% PASS
- C4: Reversed signals PASS (-$865.87), shuffles labels PASS (p=0.0000), random outcomes FAIL (p=1.0000)
- C5: Not tested

### Key Finding
**Probability calibration gap**: 2-model GFS+ICON ensemble for non-core cities produces overconfident p_hit estimates. Avg p_hit 0.31 vs actual WR 0.18 for 1,006 non-core trades. $76.55 calibration loss (30.4% of expected PnL).

### Decision
- **REMOVED p_hit threshold filter** — made calibration worse by concentrating on overconfident trades
- **NEXT: Platt scaling / isotonic regression** for non-core p_hit calibration

### Files
- `reports/research/unified_ev_pipeline/research_brief_acis_refinement.md` — 25 sources
- `reports/research/unified_ev_pipeline/source_register_acis_refinement.md` — 25 sources
- `reports/research/unified_ev_pipeline/analysis_report.md` — Updated with calibration analysis
- `strategies/weather_modeling/unified_ev_pipeline/status.md` — Updated status
