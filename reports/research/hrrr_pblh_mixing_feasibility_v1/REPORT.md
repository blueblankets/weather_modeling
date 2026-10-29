# HRRR Boundary-Layer Height Feasibility V1

Status: **SOURCE-SAMPLE PASS; NOT READY FOR MODEL SCORING**  
Evaluation date: **2026-10-29**  
Experiment/task: `hrrr_pblh_mixing_feasibility_v1` / board task `#18`  
Branch: `codex/hrrr-pblh-mixing-feasibility-v1`  
Base: `392209f8e69b4a2e01093180af1d79dc76b13c3c` (fetched `origin/main`)

## Question and hypothesis

The frozen V5 operator-residual config does not contain a boundary-layer-height
feature (config SHA-256
`ea9bee894cb4e7a64933b82833e95918fc51e38b8d6fcc73128577896cd42c44`). A
later one-feature experiment could test whether the latest causally available
HRRR PBL height adds information about the remaining daily high beyond the
frozen baseline. The proposed mechanism is forecast mixing depth; it may be
redundant with temperature, wind, moisture, cloud, and solar-state features.
This report tests source feasibility only. It contains no predictive score.

The source question is distinct from active task #5 (neighboring METAR), #13
(NDFD daytime MaxT), and #16 (GOES-19 cloud state). Their data were not read or
modified.

## Official source and field

NOAA's HRRR public-data registry describes hourly updates, an archive since
2014, and public-use availability. The NOAA HRRR page lists HRRRv3's
2018-07-12 implementation and HRRRv4's 2020-12-02 implementation. NOAA's
parameter memo describes the v2-and-later boundary-layer-depth diagnosis as a
hybrid using turbulent kinetic energy in low sensible-heat-flux conditions and
virtual-potential-temperature structure otherwise. Sources:

- https://registry.opendata.aws/noaa-hrrr-pds/
- https://rapidrefresh.noaa.gov/hrrr/
- https://rapidrefresh.noaa.gov/Diag-vars-NOAA-TechMemo.pdf

The official public S3 object examined is an HRRR surface forecast file,
`wrfsfcf01.grib2`. Its `.idx` entry identifies GRIB2 `HPBL`, surface,
1-hour forecast. ecCodes 2.47.0 decoded the message as `shortName=blh`,
`name=Boundary layer height`, `units=m`, `stepType=instant`, on a Lambert grid
with 1,799 x 1,059 points.

## Bounded sample evidence

Four single-field byte-range samples were obtained from the NOAA public S3
bucket. Each range starts at the HPBL offset in the corresponding public index
and ends one byte before the next field. All four returned HTTP 206; ranges were
2.87–3.00 MB, compared with full source objects around 115–143 MB where size
was observed. The 11,759,902 sampled GRIB bytes are under the ignored
`data/external/hrrr_pblh_mixing_feasibility_v1/raw/` directory. The
hash-bound details and exact URLs/ranges are in `SAMPLE_MANIFEST.json` (SHA-256
`ea28ca30414936adbcc1680a0b351c12c2a3e0d7ea837007717b30d23ba18caf`).

| Sample | Cycle / lead | Decoded field | Grid values | KDEN nearest HPBL |
|---|---|---|---:|---:|
| 2018-07-20 HRRRv3 era | 03Z / f01, valid 04Z | `blh`, m | 1,905,141 finite | 31.1 m |
| 2020-12-03 HRRRv4 era | 03Z / f01, valid 04Z | `blh`, m | 1,905,141 finite | 373.2 m |
| 2026-09-16 archive sample | 03Z / f01, valid 04Z | `blh`, m | 1,905,141 finite | 411.1 m |
| 2026-10-29 live archive sample | 03Z / f01, valid 04Z | `blh`, m | 1,905,141 finite | 90.7 m |

The values differ because they are different dates and conditions; they are
nonempty decode checks, not evidence of predictive skill. Across all four
samples, nearest grid-cell coordinates for KATL, KAUS, KBOS, KDEN, KLAX, KMSY,
KPHX, and KSEA matched the existing `configs/hrrr_zarr_grid_map_v1.json`
points within 1e-5 degrees. Station-to-cell distances were 0.685–1.896 km, and
all 32 station-sample values were finite. The source/config identities are
recorded in the sample manifest.

## Timing, coverage, and storage limits

Historical archive retrieval in this screen does not establish original public
availability. For the live 2026-10-29 sample, the index GET completed at
04:43:36.303564Z and the field GET at 04:43:36.472080Z; the forecast is valid
at 04:00Z. This proves local receipt only at 04:43Z, not first publication or
availability at the 04:00 decision. Do not use S3 `Last-Modified` as proof of
first availability. A future feature may only enter after its recorded receipt
(or another conservative, validated availability rule).

The sample spans two named implementation eras and one current archive date;
it does not establish full cycle/date coverage, all version-change behavior,
missingness rates, or target-date availability. We have not materialized any
model rows or started a long collector.

At the first bounded data check, C: had 337,181,405,184 bytes free. Each unique
cycle/lead HPBL message cost about 2.9 MB in these samples, so 1,000 unique
messages would be about 2.9 GB. The full experiment key count is not yet known;
size must be recalculated from the exact selected cycle/lead schedule before
any collection beyond a smoke sample.

## Verdict and next gates

**Source sample feasibility: PASS. Model feasibility: OPEN.** The required
field exists in public HRRR surface forecast outputs in the sampled periods,
decodes consistently with meter units, and maps to all eight target grid
points. This does not show incremental model value, causal availability for
historical scoring, or a Kalshi edge.

Before any score:

1. Key-only join the exact frozen development decision schedule to unique HRRR
   cycle/lead outputs, report gaps by station-date and model-era, and estimate
   total bytes.
2. Establish a receipt-time capture or another conservative availability rule
   that is earlier than intended decisions; the current live sample arrived
   after its valid hour.
3. Freeze and commit a separate one-scalar candidate registration before
   opening labels or producing a score. Keep the C1+B baseline, rows, folds,
   target, and station-date uncertainty unchanged; do not add interactions or
   tune a feature family.
4. Preserve the exact settlement/source gate before any market-probability or
   market-value claim. No Kalshi prices, payouts, or labels were read here.

No weather score, market comparison, promotion recommendation, or trading claim
was produced.
