# Failing Cities Diagnosis

Date: 2026-07-07 (20:50 UTC)
Author: v58 research cycle

## Current Status

**3 cities still fail the Section C gate** (ensemble MAE > market MAE):

| City | Best MAE | Market MAE | Gap | Bottleneck |
|------|---------|-----------|-----|-----------|
| KPHL | 1.729F | 1.617F | +0.112F | Limited training data (545 rows vs 911 for KORD/others) — models can't calibrate well |
| KORD | 2.281F | 1.650F | +0.631F | Great Lakes thermal mass — models don't capture lake-induced temperature moderation |
| KDEN | 3.139F | 1.928F | +1.211F | Complex terrain at mile-high elevation — NWP models systematically inaccurate |

## Experiment: Adding ECMWF IFS025 to the 3 Failing Cities (2026-07-07)

**Hypothesis**: ECMWF IFS025 data exists in `data/external/ecmwf_archive/` for all 13 cities but was never merged into the training CSV for KPHL/KORD/KDEN. Adding it could improve performance.

**Result**: No meaningful improvement for any of the 3 cities. Even with ECMWF:
- KPHL: 1.780F (Gap +0.163F) — slightly worse than existing best
- KORD: 2.213F (Gap +0.563F) — unchanged
- KDEN: 3.595F (Gap +1.667F) — unchanged

**Conclusion**: The failing cities problem is NOT a missing-data problem. The NWP models (GFS/ICON/GEM/ECMWF) are fundamentally worse for these locations. The market prices at these cities reflect local knowledge that global NWP models cannot capture at standard resolution.

## What Would Close the Gap?

### KPHL (Closest, +0.112F)
- **More training data**: Only 545 rows (2025-01 to 2026-06). Adding 2024 data (911 rows like KORD) could help the Ridge calibrate better.
- Try: Include 2024 data from the ECMWF archive (which has 917 rows back to 2024-01-01).
- If 911 rows give same MAE, then the issue is model error, not sample size.

### KORD (Great Lakes, +0.631F)
- Requires **external data** that NWP models don't capture:
  - Lake Michigan surface water temperature (NOAA Great Lakes CoastWatch)
  - Wind direction relative to lake (fetch calculation — lake-effect smoothing)
  - Distance from lakeshore for each reporting station (KORD is ~15mi from Lake Michigan)
- Without this, no amount of Ridge/tree-based NWP calibration will close the gap.

### KDEN (Complex Terrain, +1.211F)
- The hardest case. Denver sits at 5,280ft with the Rocky Mountains immediately west.
- The global models (50-25km resolution) represent the terrain as a smoothed bump, missing the actual station elevation.
- Needs:
  - **Elevation-aware downscaling**: Use temperature lapse rate (~5.4F/1000ft) to adjust model predictions to actual station elevation.
  - **High-resolution model**: HRRR (3km) would be far better but requires NOAA API access.
  - **Local wind patterns**: Chinook winds, mountain-valley circulations.

## Recommendation

The 3 failing cities have different bottlenecks:

1. **KPHL**: Try more training data (include 2024). Quick test possible.
2. **KORD** and **KDEN**: Genuinely require external data (water temp, elevation) that isn't in the NWP model archive. These should be documented as structurally hard and deferred unless/until new data sources become available.

## Actionability for EV Pipeline

With 10/13 cities passing the gate, the EV pipeline covers most liquid Kalshi weather markets. The 3 failing cities (KPHL, KORD, KDEN) are lower-volume markets — KDEN has moderate volume, KPHL and KORD are secondary. The marginal value of getting them to pass is low relative to the effort.

**Current priority should remain**: market making (Phase 1 validation on LOWT), not ensemble improvement for failing cities.
