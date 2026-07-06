# Strategy Status

Status: validated (ensemble beats market for 4/13 cities — Section C gate passed for KLAX, KATL, KMIA, KBOS)

## Latest Result (2026-07-06) — Section C Gate: Ensemble vs Market MAE

### Key Finding: 4 Cities Pass the Hard Gate

The 4-model Ridge ensemble (GFS + ICON + GEM + ECMWF IFS025) beats the Kalshi market's implied temperature (mu_k) in MAE for 4 of 13 tracked cities on 2026 OOS data:

| City | Ensemble MAE | Market MAE | Advantage | N |
|------|-------------|-----------|-----------|---|
| **KLAX** | 0.988F | 1.539F | **+0.551F** | 180 |
| **KMIA** | 1.052F | 1.172F | **+0.120F** | 180 |
| **KATL** | 1.398F | 1.760F | **+0.362F** | 146 |
| **KBOS** | 1.710F | 1.969F | **+0.259F** | 145 |

Cities where the market beats the ensemble (no EV edge from this direction):
KHOU (-0.014F), KPHX (-0.377F), KNYC (-0.100F), KPHL (-0.196F), KDCA (-0.090F), KSFO (-0.478F), KORD (-0.860F), KSEA (-1.555F), KDEN (-1.446F)

**Implication**: The previous claim that "only KLAX passes the gate" was outdated. We have 4 cities where investing in the EV pipeline is justified per RESEARCH_DIRECTIONS.md Section C.

### Previous Status
- Static 4-model Ridge = production optimal (confirmed by 3+ independent tests)
- GFS bias correction not competitive (~0.0F average improvement)
- 3 live paper trades pending settlement (KATL, KDCA, KBOS July 6 events)
- Next frontier: Section C EV pipeline for gate-passing cities

### Live Trading Status (2026-07-06 21:00 UTC)
- **3 open paper trades** from July 5-6, all waiting July 7 settlement
  - KATL: Buy YES 89-90F (cool) at $0.33
  - KDCA: Buy YES 88-89F (warm) at $0.30
  - KBOS: Buy YES 75-76F (warm) at $0.18
- Settlement check: July 7 05:00 UTC (~8h from now) — too early
- Latest signal scan: KATL July 6 COMBINED signal still present but duplicate (already traded)
- July 7+ events exist on Kalshi (KATL, KDCA, KBOS, KLAX) but only Ridge-only signals — no combined

### Files Created/Updated
- `strategies/weather_modeling/section_c_gate_results.csv` — Per-city gate results
- `LOOP_STATE.md` — Updated with current state and next actions

### Current State
1. **4 cities pass Section C gate**: KLAX, KATL, KMIA, KBOS — ensemble beats market
2. **Production ensemble**: Static 4-model Ridge — confirmed by 4 independent tests
3. **3 paper trades pending settlement** (July 7 UTC)
4. **Next: Build EV pipeline for gate-passing cities** — sigma estimation, bracket probability, Kelly sizing

### Next Steps
1. **July 7 settlement capture** (~8h from now) — Run --settle-only or settlement_watch.py
2. **Build Section C EV pipeline** — For KLAX/KATL/KMIA/KBOS:
   - Estimate sigma around ensemble forecast per city-season
   - Map N(mu, sigma) to bracket probabilities via CDF
   - Compute EV = P(hit) × $1 - current YES price for each bracket
   - Trade where |EV| > spread + safety margin
3. **Post-settlement trading** — Check for new July 7+ event signals, trade via automated executor
4. **GFS-only cities improvement**: iteratively improve ensemble for cities that fail the gate
