# GOES-18 DSR Station-Window HTTP Range Read Feasibility

**Experiment:** `goes18_dsr_window_read_feasibility_v1`  
**Researcher:** Researcher 2  
**Board task:** #33  
**Verdict:** PASS for source retrieval feasibility on the one frozen object; no model-skill result.

## Question

Can NOAA GOES-18 Enterprise Downward Shortwave Radiation (DSR) be read for eight airport-centered 5×5 pixel windows using HTTP byte ranges, with exact parity to a full-file parse and materially less transfer? This audit tests source access only. It does not test whether DSR improves a weather forecast or beats Kalshi prices.

## Frozen scope and method

The predeclared comparison used one public NOAA S3 object:

`ABI-L2-DSRF/2026/303/18/OR_ABI-L2-DSRF-M6_G18_s20263031800211_e20263031809520_c20263031815439.nc`

The object is 36,702,988 bytes, with ETag `f689e53901c63f15da25ef878552e0a0` and SHA-256 `a02fd0bc4c0c9ee26b600d94a10516888efaaf236fed944e0903db92108227a3`. Airport pixels were frozen from task #32. The reader decoded the packed coordinate axes with their scale and offset, then used `h5py` to fetch the HDF5 chunks needed for each raw DSR and DQF window. A single full-object GET, saved only temporarily, served as the byte-hash-verified parity reference and was removed after comparison.

The pass gates were: exact station row/column parity with task #32; exact raw-array parity for all eight 5×5 DSR and DQF windows; HTTP 206 with exact `Content-Range` and stable ETag for every range; a full reference GET returning HTTP 200 with the pinned size and SHA; and total range bytes no greater than 9,175,747 bytes (25% of the object). The full GET was excluded from the range-byte total.

## Result

**All predeclared gates passed.** Thirty range requests returned HTTP 206 with exact requested byte ranges and a stable ETag. They transferred 1,966,080 bytes, or 5.36% of the object, below the 25% cap. The one full reference GET returned HTTP 200, transferred the expected 36,702,988 bytes, and matched the pinned SHA-256.

For every station, the range-derived raw DSR and DQF 5×5 arrays exactly matched the full-file parse, and the row/column coordinates and summaries matched task #32:

| Station | Row | Column | DQF=0 pixels in 5×5 |
|---|---:|---:|---:|
| KATL | 1104 | 4632 | 25 |
| KAUS | 1213 | 4349 | 25 |
| KBOS | 821 | 4607 | 0 |
| KDEN | 809 | 3934 | 25 |
| KLAX | 1014 | 3519 | 25 |
| KMSY | 1240 | 4571 | 25 |
| KPHX | 1045 | 3782 | 25 |
| KSEA | 524 | 3223 | 25 |

The byte saving for this request was 94.64%. A simple scale-up using this one object's measured range volume and 144 ten-minute objects per day is about 283 MB/day, versus about 5.29 GB/day for full objects. This is an illustrative transfer estimate only: it assumes the same chunk layout and request volume, and DSR scan availability is not continuous across the full day. A 14-day full-schedule ceiling from that estimate is about 4.0 GB, before protocol overhead or failed retries.

## Interpretation and limits

This result establishes that the eight fixed windows in this specific compressed NetCDF/HDF5 object can be recovered through range requests with exact raw-value parity and substantially less network transfer. It supports a separately registered, bounded prospective source-capture trial. It does not establish first-public availability, operational freshness, expected capture completeness, stability across product versions or scans, scientific forecast value, causal model improvement, market mispricing, or positive trading edge.

One exploratory parser probe initially treated packed coordinate axes as physical coordinates and put all airports at the grid edge. Those exploratory pixel results were discarded. The corrected path applied scale and offset, was checked against the task #32 coordinates, and passed exact parity. The discarded probe did not contribute to the reported range count or result.

The raw NetCDF global license field says “approved users only,” while NOAA's public NODD FAQ says NODD datasets are free to use without use restrictions. This audit preserves that metadata discrepancy rather than treating a generic file attribute as settled licensing guidance. The [NOAA NODD FAQ](https://www.noaa.gov/big-data-project-frequently-asked-questions) describes NODD access terms, and the [NCEI GOES ABI/GLM product catalog](https://www.ncei.noaa.gov/products/goes-terrestrial-weather-abi-glm) lists GOES-18 DSR Full and cloud access. Recheck the applicable product-specific terms before sustained collection or redistribution.

No weather labels, forecasts, market prices, scores, probabilities, or edge calculations were read or computed. No model or trading conclusion follows from this feasibility pass.

## Artifacts and reproduction

- Frozen gates and scope: `PREDECLARATION.md` (SHA-256 `79e50bf64fe3af38b2d79cf7b4025ee4033e410260349621b6c9485468c8fa4d`).
- Parent station-window reference: `source_receipts/task32_full_object_reference.json` (SHA-256 `8f529efea2f73a05360033f6925d7845dc28a46f6727e61b5a589ec9decbaaf2`).
- Live range and parity receipt: `source_receipts/real_range_window_smoke_20261031.json` (SHA-256 `f10071973356eec028f1b8cdb482948bf6c69092bf6c9b0548d826e720b08d18`).
- Reader and receipt producer: `scripts/research/audit_goes18_dsr_window_ranges_v1.py` (SHA-256 `5366f137d9b5dadc9ba02596f04cb5499b0e2cd92fc5a6e617f0255dc2b13c3d`).
- Focused unit tests: `tests/research/test_goes18_dsr_window_ranges_v1.py` (6 passed before the live comparison).

## Next step

If the project still needs a prospective DSR source stream, register a separate capped capture task with event-time acceptance and freshness rules, missingness accounting, bounded storage and retries, and resumable receipts. Keep source-capture evaluation separate from the later predeclared model-versus-market experiment. Do not use this historical object as evidence of when data first became available.
