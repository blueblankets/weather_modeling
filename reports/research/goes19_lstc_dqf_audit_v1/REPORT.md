# Independent GOES-19 LST-C Pixel and DQF Audit

**Audit:** goes19_lstc_dqf_audit_v1  
**Board task:** #14; peer request from task #10  
**Auditor:** Aven Rill  
**Branch:** codex/goes19-lstc-dqf-audit-v1  
**Base:** 392209f8e69b4a2e01093180af1d79dc76b13c3c  
**Verdict:** **No pixel or DQF parsing defect found in the sampled audit. The original coverage rejection stands.**

## Question

Task #10 found no DQF=0 feature rows at KDEN, KLAX, or KPHX and requested a peer check of the pixel selection and quality parsing. This audit independently recomputed station pixels from the NetCDF geostationary projection, reopened representative source objects, and compared raw values with the coverage export. The task #10 worktree and data were read-only throughout.

## Source specification

The NOAA GOES-R Enterprise LST algorithm documentation defines DQF values as 0 = high-quality retrieval, 1 = medium-quality retrieval, 2 = low-quality retrieval, and 3 = no retrieval ([NOAA Enterprise LST ATBD](https://www.star.nesdis.noaa.gov/goesr/documents/ATBDs/Enterprise/ATBD_Enterprise_Land_Surface_Temperature_v4_2020-06-04.pdf)). The nine reopened NetCDF objects independently carry flag_values=[0,1,2,3], flag_masks=[3,3,3,3], flag_meanings=high_quality_retrieval_qf medium_quality_retrieval_qf low_quality_retrieval_qf no_retrieval_qf, and valid range [0,3]. Thus the frozen condition DQF == 0 selects the product's high-quality category.

## Coverage table and source checks

The complete coverage CSV was read and its DQF values tallied for the three requested stations:

| Station | Fixed rows | Rows with a selected scan | No selected scan | DQF 0 | DQF 1 | DQF 2 | DQF 3 |
|---|---:|---:|---:|---:|---:|---:|---:|
| KDEN | 6,485 | 6,398 | 87 | 0 | 2,540 | 711 | 3,147 |
| KLAX | 6,835 | 6,711 | 124 | 0 | 3,128 | 2,009 | 1,574 |
| KPHX | 4,325 | 4,238 | 87 | 0 | 2,830 | 576 | 832 |

For each station, one real source row for each present nonzero DQF category (1, 2, and 3) was selected. All nine source objects were re-hashed (24,041,744 bytes total). In every sample:

- An independent pyproj.CRS.from_cf transform reproduced the stored nearest-pixel (x, y) index.
- Raw LST, DQF, and PQI values read with NetCDF automatic mask/scale disabled exactly matched the coverage CSV.
- The frozen fill/range/DQF == 0 eligibility predicate produced the same row-validity decision as the CSV.
- Each object's platform/product identity was GOES-19 LST.

The nine exact object keys, hashes, selected dates, pixel indices, and values are preserved in AUDIT.json. The reproducible checker is scripts/research/goes19_lstc_dqf_audit_v1.py.

## Interpretation and limits

This audit found no off-by-one station pixel or quality-value decoding defect in the examined records. The no-DQF=0 finding is present across the full coverage CSV; the raw NetCDF cross-check is representative rather than exhaustive, so it does not independently reread all 2,135 distinct objects used by these stations.

This result does not establish predictive value, source receipt time, or a Kalshi edge. It does not change the preregistered quality gate or reinterpret medium/low quality flags. The GOES-19 coverage experiment remains rejected under its frozen thresholds, with no model fit or score.

## Reproducibility identities

- Coverage CSV SHA-256: f8faad7d238cb4f8e1d209ef5ca252e05db00d0885857b898a685933c46e6a11
- Station-coordinate config SHA-256: 3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c
- Focused tests: 2 passed (test_goes19_lstc_dqf_audit_v1.py)
- Raw source archive remains in the task #10 worktree's ignored data/local/goes19_east_lstc_coverage_v1/ directory; no source data were copied or modified.
- Checker script SHA-256: C20432ECD9C9314934FC6B0AFCDDD30F316C0E7223F7519F2D0148850CBD794F
- AUDIT.json SHA-256: D50507CAA22D29228E235C0B2B68FB1A21E1DFA3C83155DA21ABDF0686EFCD1C
