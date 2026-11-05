# GOES ABI fractional snow cover source feasibility v1

**Status:** bounded source preflight complete; model score not run

**Board task:** #99

**Experiment ID:** `goes_abi_fsc_snow_source_feasibility_v1`

**Research branch:** `codex/rrfs-operational-temperature-feasibility-v1`

## Question

Could receipt-timed GOES-18/19 ABI fractional snow cover (FSC) supply an
independent observed snow state at the eight frozen airport stations, useful
for conditioning an RRFS remaining-window temperature correction?

This is a source-coverage check only. It does not claim that snow cover improves
daily-high forecasts or Kalshi probabilities.

## Sample and source identity

The audit covers 18 NOAA `ABI-L2-FSCC` NetCDF products from GOES-18 and GOES-19,
for nine scan epochs across a winter storm and its following day, a separate
winter date, a summer date, and a current-source smoke sample. The sample spans
morning and afternoon scans where available and all eight stations. The NetCDF
sample totals 5,368,713 bytes, within the task's 20 MiB cap. Per-object URLs,
keys, byte counts, SHA-256 values, scan metadata, and retrieval receipts are in
the adjacent `samples/*/receipt.json` files; raw NetCDF files remain local.

Station anchors are FAA airport reference points from the
AviationWeather.gov airport API. The captured response has eight FAA `ARP`
records, 5,837 bytes, SHA-256
`64ac11342be50adc3d1bf5bccbc4b920e775744d263ff81e53b0f04428716ef2`, captured
at 2026-11-05 10:06:59Z. The audit verifies the raw response against its receipt
before mapping pixels. This corrects the initial preflight's approximate HRRR
grid-point anchors.

## Method and result

For each product and station, the auditor projects the FAA coordinate into the
product's geostationary grid, selects the nearest pixel, rejects points outside
the product domain or farther than half a grid cell from the target, and counts
a value as usable only when DQF is 0 and FSC is in [0, 100] percent.

| Scope | Station-pixels | Good retrievals | Good FSC > 0 |
|---|---:|---:|---:|
| All 18 products | 144 | 35 (24.3%) | 0 |
| Jan 25 storm scans | 32 | 3 (9.4%) | 0 |
| Jan 26 post-storm scans | 32 | 7 (21.9%) | 0 |
| Jan 15 winter scans | 32 | 6 (18.8%) | 0 |
| Jul 15 summer scans | 32 | 13 (40.6%) | 0 |
| Nov 4 source smoke | 16 | 6 (37.5%) | 0 |

The verified audit output is `PIXEL_AUDIT.json`, SHA-256
`638bb34be55c67d278feb55d2dde3096921d996c95f671ada5dcfb7eb8f17f7a`. The
auditor passed Python compilation and reran against all 18 receipt-bound
products. It records product-level DQF counts and each station's nearest-pixel
coordinates, quality flag, FSC value, and eligibility reason.

## Interpretation

This bounded sample does not demonstrate usable snow information at the target
airports: only 35 of 144 station-pixels had a good retrieval, and none of those
retrievals reported positive FSC. The active-storm dates also had very low
airport-level good-retrieval coverage. Cloud, night/solar-angle rejection,
product quality controls, and station geometry all limit the feature's
availability.

Historical S3 object metadata and the embedded scan/creation times do not prove
the product's first-public time. The local historical downloads happened on
2026-11-05, so they are not causal decision-time receipts. No weather labels,
model rows, market quotes, or outcomes were accessed for scoring.

## Verdict and next step

**No model experiment is justified by this sample.** Keep the GOES FSC idea at
source-feasibility status; do not infer zero conditional model value from the
absence of positive FSC in this small sample. A materially new preflight would
first need confirmed snow-covered frozen stations, daylight scans, useful
station-level DQF coverage, and a documented causal availability path. If those
gates pass, a separate experiment can test one snow-conditioned RRFS residual
with exact C1+B fallback and a predeclared model evaluation. Until then, no
candidate score or market claim is supported.
