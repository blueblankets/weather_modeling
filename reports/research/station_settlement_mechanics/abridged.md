# Station-Specific Settlement Mechanics — Abridged

## What This Is

A systematic catalog of ASOS station characteristics for all 13 cities tracked in this repo, documenting how each station's siting, sensor, microclimate, and rounding pipeline affects the gap between NWP model predictions and Kalshi settlement values.

## Key Findings

1. **The settlement pipeline** has 3 layers of measurement convention that NWP models do not model: 5-minute running averages (not instantaneous), Celsius→Fahrenheit rounding (adds ±0.5-1.0°F noise), and the first-published CLI rule (ignores corrections).

2. **Wind direction is the single most informative station feature** not present in the ensemble. At KDCA (SW warm bias ~1.2°F), KORD (lake breeze cold bias), KLAX (marine layer), and KBOS (sea breeze timing), wind direction conditions the dominant bias.

3. **KORD and KDEN are structurally hard** not just because of weather, but because their station microclimates (lake breeze at O'Hare, complex terrain at DIA) operate at scales (1-10km) that global NWP models cannot resolve.

4. **KHOU has a station-ID inconsistency**: The Kalshi ticker maps to "KHOU" but the actual ASOS station is KIAH (Bush Intercontinental). This should be verified against ACIS metadata.

5. **KNYC (Central Park) is the only non-airport station** — its urban-park microclimate is unique.

6. **The two-layer rounding is an irreducible noise floor** of ±0.5-1.0°F. Any predicted edge smaller than this should be treated as noise at bracket boundaries.

## Trading Recommendations

| City | Station Trust | Key Bias | Recommendation |
|------|:------------:|----------|---------------|
| KLAX | High | Marine layer (seasonal) | Best for EV trading — ensemble already leads by +0.55°F |
| KNYC | High | Park urban heat island | Safest for maker quoting — well-characterized |
| KPHX | High | Desert heat island | Good EV target — high liquidity |
| KATL | High | Urban heat island | Solid ensemble advantage |
| KMIA | Medium | Sea breeze, station history | Verify station mapping |
| KBOS | Medium | Sea breeze timing | Monitor afternoon wind |
| KSEA | Medium | Puget Sound convergence | Thin advantage (+0.20°F) |
| KDCA | Low-Medium | SW flow warm bias (+1.2°F) | Wind-direction correction would close the gap |
| KSFO | Low-Medium | Marine layer (massive) | Thinnest gate pass (+0.04°F) — needs intraday data |
| KPHL | Low | Data-limited, urban heat | More training data needed |
| KORD | Low | Lake breeze (5-10°F drops) | Needs lake SST + wind features |
| KDEN | Very Low | Complex terrain (3-5°F errors) | Needs HRRR data or accept as irrecoverable |

## Files Created
- `research_brief.md` — Full brief with hypothesis, mechanism, falsification criteria
- `source_register.md` — 21 sources (9 mechanics/meteo/microstructure, 4 challenging)
- `full_text.md` — Complete station catalog with per-city details and trading implications

## Next Step (Recommended)
Phase 2: Historical bias analysis — compute per-city residual vs ACIS, partition by wind direction using Open-Meteo hourly data, produce a `station_bias_corrections.json` overlay.
