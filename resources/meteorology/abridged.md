# Meteorology: Abridged Summary

## Three Failing Cities — Mechanisms That Defeat Global NWP Ensembles

### KDEN (Denver) — Complex Terrain + Elevation
- Elevation: 5,404 ft; NWP models at 25-50km cannot resolve the Front Range orography
- **Key mechanism**: Elevation mismatch → NWP models have ~3-5°F systematic errors at Denver's station
- **Non-linear effects**: Chinook winds (30-50°F rise in hours), thunderstorm outflow boundaries (15-20°F drop in minutes)
- **Recommendation**: Needs HRRR (3km) data or lapse-rate correction; unlikely to pass gate with current global model approach
- **Gap**: +1.211F (largest — 3.14F ensemble vs 1.93F market)

### KORD (Chicago O'Hare) — Great Lakes Lake Breeze
- Elevation: 668 ft; ~15 mi from Lake Michigan; humid continental climate
- **Key mechanism**: Lake Michigan's thermal mass moderates temperatures; lake breeze in summer can drop max temps 5-10°F when it reaches KORD
- **Non-linear effect**: Lake breeze is a threshold phenomenon (present/absent) — Ridge regression cannot learn this
- **Missing data**: Lake Michigan SST (NOAA CoastWatch), wind direction × ΔT interaction feature
- **Gap**: +0.631F (2.28F ensemble vs 1.65F market)

### KPHL (Philadelphia) — Coastal Plain Urban Heat + Data Poverty
- Elevation: 36 ft; adjacent to Delaware River; humid subtropical
- **Key mechanism**: Urban heat island during heat waves; occasional bay breeze from Delaware Bay
- **Main bottleneck**: Only 545 rows of training data (vs 911 for KORD). ECMWF IFS025 missing.
- **Gap**: +0.112F (1.73F ensemble vs 1.62F market) — closest to passing, probably data-limited
- **Recommendation**: Add 2024 data (366+ more rows); if gap persists, accept as irreducible

### Cross-Cutting Finding
All 3 cities share a common failure: relevant physics operates at **1-10 km** (lake breeze, mountain wave, outflow boundary), but global NWP models operate at **25-50 km**. Ridge regression on these inputs cannot learn missing mesoscale information. The market beats the ensemble because traders incorporate local knowledge (wind forecasts, SST, seasonal timing) that is absent from the feature set.

### Bottom Line
- **KPHL** is the closest to passing (+0.112F) and can likely be fixed with more data (not new features)
- **KORD** and **KDEN** require fundamentally new data sources (lake SST, HRRR) or a different approach (spread forecasting, market making)
- The marginal value of these 3 low-volume cities passing the gate does not justify significant investment
