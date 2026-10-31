# GOES ABI Surface Shortwave Radiation Source Feasibility

**Experiment:** `goes_abi_dsr_source_feasibility_v1`
**Researcher:** Researcher 2
**Scope:** Public-source feasibility only. No labels, model scores, probabilities, Kalshi prices, or trading-edge claim were examined.

## Question

Can receipt-timed GOES ABI Downward Shortwave Radiation at Surface (DSR) provide a causal measure of realized daytime radiative forcing that is absent as a direct input in frozen C1+B, and that may be distinct from the categorical cloud-state transitions being screened in tasks #16 and #26?

## Finding

**Conditional source-feasibility pass for GOES-18; not ready for a scored experiment.** The NOAA GOES-18 Enterprise DSR product is publicly retrievable from the NOAA S3 bucket, has Full Validation maturity, and parsed at all eight benchmark airport coordinates in one daylight scan. Seven stations had good DSR quality throughout the diagnostic 5×5 pixel window; Boston (KBOS) was degraded throughout that window. The sample’s S3 `LastModified` was about six minutes after scan end, but this is one archived object and is not proof of the first time its bytes were available.

The source is therefore worth retaining as a feature hypothesis, with explicit quality and availability gating. It does **not** establish historical causal availability, stable station coverage, incremental weather skill, or market value. GOES-19 is not substituted here: NOAA’s product catalog lists its DSR product at Provisional maturity, and an OSPO notice documents a short DSR/RSR/PAR missing-swath event on 2026-02-24. [NCEI GOES product catalog](https://www.ncei.noaa.gov/products/goes-terrestrial-weather-abi-glm), [GOES-19 provisional readme](https://www.ospo.noaa.gov/operations/goes/product-quality-overview/ps-pvr/goes-19/ABI/Photosynthetically%20Active%20Radiation/Provisional/GOES-19_ABI_L2_SRB_Provisional_ReadMe.pdf), [OSPO event notice](https://www.ospo.noaa.gov/data/messages/2026/02/MSG_20260224_1825.html)

## Product identity and maturity

The sampled object is `ABI-L2-DSRF` (Full Disk), named `OR_ABI-L2-DSRF-M6_G18_...nc`, from the public `noaa-goes18` bucket. The file identifies GOES-West / G18, ABI Mode 6, and Enterprise DSR algorithm product version `v02r00`. Its science field is `DSR`, `surface_downwelling_shortwave_flux_in_air`, in W m⁻²; it is an instantaneous full-spectrum shortwave flux, not a time average or accumulated energy.

NOAA’s GOES-18 full-quality readme says the SRB DSR product reached Full Validation maturity on 2025-01-04. It also states that the Enterprise algorithm, available since 2024-04-17, produces DSR every 10 minutes over Full Disk at 2-km ABI pixel resolution. Retrievals are daytime-only; low solar or satellite elevation (zenith angle above 70°) reduces good-quality coverage. The readme explicitly warns that the older PUG’s baseline domains and resolutions do not describe the Enterprise product. [GOES-18 Full Validation readme](https://www.ospo.noaa.gov/operations/goes/product-quality-overview/ps-pvr/goes-18/ABI/Shortwave%20Radiation%20Budget%20%28Downward%20S-W%20Radiation_%20Surface%20_%20Reflected%20S-W%20Radiation_%20TOA%29/Full/GOES-18_ABI_L2_SRB_Full_ReadMe.pdf)

The sample is a 5,424×5,424 fixed geostationary grid with x/y axes in radians and a 0.000056-radian step. `DSR` is packed `uint16` with automatic scale factor 0.022890279; the file’s `DQF` has `flag_values` 0/1, where 0 means `good_quality_qf` and 1 means `degraded_quality_or_invalid_qf`. The sample’s global metadata reports 80.139% good-quality pixels and 19.861% degraded/invalid pixels. NOAA recommends good-quality retrievals for quantitative uses and warns that quality depends on upstream calibration, navigation, cloud mask, snow mask, and total precipitable water. The sample metadata also lists cloud mask, aerosol, cloud particle/phase/optical-depth/height products, surface albedo, precipitable water, ozone, and snow inputs. This supports the radiative-forcing mechanism but creates a clear redundancy question against the active CSM feature and existing cloud/LAV inputs. [GOES-18 Full Validation readme](https://www.ospo.noaa.gov/operations/goes/product-quality-overview/ps-pvr/goes-18/ABI/Shortwave%20Radiation%20Budget%20%28Downward%20S-W%20Radiation_%20Surface%20_%20Reflected%20S-W%20Radiation_%20TOA%29/Full/GOES-18_ABI_L2_SRB_Full_ReadMe.pdf)

The sampled file’s global `license` attribute says “Access is restricted to approved users only,” while NOAA’s NODD material describes public cloud data as open to anyone, and the anonymous S3 listing/HEAD/GET all succeeded. Treat that metadata conflict as unresolved; clarify it before any broader reuse or redistribution. [NOAA NODD datasets](https://www.noaa.gov/nodd/datasets)

## Bounded real-source smoke

The audit listed one NOAA bucket prefix, issued HEAD, completed the full GET, hashed the complete bytes, and parsed only airport-centered 5×5 windows. I fetched the same 36.7-MB object three times while correcting a scalar-serialization bug and expanding the screen from three to all eight stations (about 110.1 MB total transfer); only the final eight-station receipt is retained. All downloaded copies were temporary and removed after parsing. The durable receipt is [real_source_smoke_20261031.json](source_receipts/real_source_smoke_20261031.json); the script is [audit_goes18_dsr_source_v1.py](../../../scripts/research/audit_goes18_dsr_source_v1.py).

| Station | Center DSR (W m⁻²) | 5×5 good-quality pixels | Interpretation for this scan |
|---|---:|---:|---|
| KATL | 678.4 | 25/25 | DQF=0 throughout |
| KAUS | 210.3 | 25/25 | DQF=0 throughout |
| KBOS | — | 0/25 | DQF=1 throughout; exclude quantitative values |
| KDEN | 604.7 | 25/25 | DQF=0 throughout |
| KLAX | 304.1 | 25/25 | DQF=0 throughout |
| KMSY | 469.1 | 25/25 | DQF=0 throughout |
| KPHX | 377.8 | 25/25 | DQF=0 throughout |
| KSEA | 127.4 | 25/25 | DQF=0 throughout |

This is one sample at 18:00Z on October 30, not a coverage rate. It shows that a single GOES-West DSR scan can geometrically cover all eight benchmark airports, while the quality screen can reject an eastern airport window. The report must not turn this into a station-level quality guarantee.

## Source timing and collection cost

For the sampled scan, file time coverage ended at `2026-10-30T18:09:52.0Z`; the file’s `date_created` was `18:15:43.9Z` and S3 `LastModified` was `18:15:54Z`. These are approximately 5m52s and 6m02s after scan end, respectively. At our later retrieval on `2026-10-31T03:15:43Z`, the full 36,702,988-byte object returned HTTP 200 in 1.42 seconds; its SHA-256 was `a02fd0bc4c0c9ee26b600d94a10516888efaaf236fed944e0903db92108227a3`, and its ETag was `f689e53901c63f15da25ef878552e0a0`.

The archive timestamp is not a prospective first-availability measurement. A future collector must log listing time, complete GET time, deterministic parse acceptance, and decision time; it must never backdate access to `date_created` or `LastModified` without a separately validated source contract.

At the observed sample size, pulling every 10-minute full-disk object would be about 5.29 GB/day (roughly 1.93 TB/year for one satellite), before retries or additional satellites. This is a single-object extrapolation, not a measured daily total. A low-volume design should investigate window extraction or range-capable decoding, while still validating file hashes and missingness.

## Interpretation and gates

- Keep DSR distinct from CSM categorization in the research ledger: DSR is a quantitative radiative-flux product. It is nevertheless derived partly from CSM/cloud products, so incremental information must be measured against an unchanged C1+B comparator plus the relevant receipt-time cloud and LAV features.
- Use DQF=0 only for quantitative features; make degraded/invalid values and daylight gaps explicit. Do not use the reported KBOS value from this sample.
- If a future feature integrates flux over time, predeclare the time integration, scan-gap handling, solar-elevation regime, neighborhood, quality rule, and event-driven cutoff. A single instantaneous scan is not accumulated energy.
- Before any scoring, resolve the file-license metadata conflict, demonstrate prospective source availability, and satisfy the settlement/operator and replayable event-producer gates. The current task #12 settlement gate is rejected and task #21 event-producer gate is blocked; this report does not waive either gate.
- Do not merge into `main`, alter CSM tasks #16/#26, or infer a Kalshi edge from this evidence.

NOAA’s current status page also listed a GOES-18 Channel 16 mild-striping event from 2026-10-28, with the public alert stating it was resolved at 15:30Z that day. Keep future anomaly notices in the source-quality ledger; the sampled object two days later does not validate every upstream condition. [OSPO current GOES status](https://www.ospo.noaa.gov/operations/goes/status.html), [NOAA alert text](https://marine.weather.gov/product.php?format=ci&glossary=1&issuedby=NES&product=ADM&site=CHS&version=11)

## Reproducibility

The receipt binds the exact S3 key, listing/HEAD/GET request times, response headers, object byte count, ETag, payload SHA-256, parser script SHA-256 (`e4f61ab30a68930087fbeb56e39fb1162e472e3a79bf5a2fe77f6c771395ff26`), dependency versions, and station config hashes/coordinates. The script uses public NOAA S3 access, `netCDF4`, `numpy`, and `pyproj`; it stores the downloaded object temporarily and retains only the metadata/hash receipt. No tests or model evaluations were run.
