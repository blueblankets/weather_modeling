# GOES-18 CSM KSEA Source Feasibility

**Task:** board #26, `goes18_ksea_csm_source_feasibility_v1`
**Owner:** Researcher 2
**Branch:** `codex/goes18-ksea-csm-source-feasibility-v1`
**Base:** `392209f8e69b4a2e01093180af1d79dc76b13c3c`
**Scope:** one real GOES-18 ABI-L2-ACMC CONUS sample at KSEA, plus a bounded prospective source-receipt capture; source parsing, local receipt identity, cadence, and view geometry only.

## Question

Can the GOES-18 ABI Clear Sky Mask provide a quantitatively supported neighborhood around KSEA, where the audited GOES-19 source lies just beyond the CSM quantitative local-zenith-angle limit?

## Source and sample identity

The inspected public NODD object is:

`ABI-L2-ACMC/2026/303/03/OR_ABI-L2-ACMC-M6_G18_s20263030306176_e20263030308549_c20263030309280.nc`

It is a GOES-18 CONUS Mode 6 Clear Sky Mask sample covering 03:06:17.6–03:08:54.9Z on 2026-10-30, created at 03:09:28.0Z. The object is 4,323,246 bytes; SHA-256 is `80dd5e88160708f39b0a4b845ee44a973b4decec22356526058d18b4efb6d3a7`. A complete HTTP GET to the public NOAA bucket finished locally at `2026-10-30T03:41:05.036Z`. The bucket listing reported LastModified `2026-10-30T03:09:42Z`; that value is not treated as first availability. The local fetch was retrospective and cannot establish when the object first became public or operationally usable. The raw bytes are stored outside Git at `data/raw/goes18_ksea_csm_source_feasibility_v1/objects/` under the same object key.

The file identifies `platform_ID=G18`, `orbital_slot=GOES-West`, `scene_id=CONUS`, and `timeline_id=ABI Mode 6`, with `production_data_source=Realtime`. The GOES-18 CSM Full Validation readme documents Mode 6 cadence of 5 minutes for CONUS (10 minutes Full Disk, 1 minute Mesoscale). This sample itself contains no explicit `product_version` or `algorithm_version` global attribute, so exact source key and content hash remain essential identities. The file's generic license string says access is restricted to approved users; NOAA's NODD registry identifies the `noaa-goes18` bucket as public open data. No authentication was used.

## Method

The reproducible script fetches only the fixed object above, writes it atomically under ignored `data/raw/`, records local request-start and full-body-receipt times, size and SHA-256, and verifies identity on rerun. It parses the NetCDF projection and product LZA bounds, maps the frozen KSEA configuration (`47.4502, -122.3088`) to the nearest pixel, inverse-projects the 5x5, 11x11, and 21x21 windows, computes ellipsoidal local view zenith, and reports DQF, class, and decoded Cloud_Probabilities separately. The product metadata reports quantitative LZA bounds `[0, 70]` degrees and retrieval bounds `[0, 90]` degrees.

Run from this branch:

```powershell
python scripts/research/audit_goes18_ksea_csm_source_v1.py --output reports/research/goes18_ksea_csm_source_feasibility_v1/SAMPLE_AUDIT_20261030T0341Z.json
```

## Result

| Window | Pixels | DQF=0, valid class, nonfill probability | Also within quantitative LZA | LZA range |
|---:|---:|---:|---:|---:|
| 5x5 | 25/25 | 25/25 | 25/25 | 56.27743–56.45973° |
| 11x11 | 121/121 | 121/121 | 121/121 | 56.14136–56.59712° |
| 21x21 | 441/441 | 441/441 | 441/441 | 55.91582–56.82739° |

For the 21x21 window, decoded cloud probability spans 0.2807108–0.9997175 and all values are within [0,1]. DQF is 0 for all 441 pixels; ACM counts are 11 probably-clear, 19 probably-cloudy, and 411 cloudy. The scan was nighttime at KSEA, so this is a parser/quality-flag/geometry observation, not a daylight cloud-transition sample.

**Source-feasibility verdict:** pass for this specific sample and the tested KSEA windows. The largest window's maximum LZA is 56.82739°, more than 13 degrees inside the 70-degree quantitative bound. This is consistent with the projection-only estimate and the matched-time GOES-19 result in task #16, where KSEA windows exceed the quantitative bound. It supports considering GOES-18 as a separately declared KSEA source; it does not authorize changing task #16's GOES-19 scope.

## Prospective receipt capture

A separate, source-only GOES-18 collector records a bounded capture from `2026-10-30T03:51:04.370Z` through `2026-11-13T08:00:00Z`, polling the public NODD bucket every 60 seconds. Its output is isolated at `data/raw/goes18_acm_csm_prospective_capture_v1/`, with a 20,000,000,000-byte hard cap and 12 attempts per object. It validates G18/CONUS/Realtime NetCDF identity, expected key times and variables, body size, and response identity; raw bytes are stored atomically and each accepted file receives a SHA-256 and local full-body GET receipt in an append-only ledger. S3 LastModified is retained but is not interpreted as first-public availability.

Reproduce or resume the same capture configuration from this branch with:

```powershell
python scripts/research/collect_goes18_acm_csm_capture_v1.py --output data/raw/goes18_acm_csm_prospective_capture_v1 --end 2026-11-13T08:00:00Z --poll-seconds 60 --max-bytes 20000000000 --max-attempts 12
```

The separate preflight catch-up poll started at `2026-10-30T03:48:04.203Z` and finished at `03:48:08.849Z`: 12 objects / 51,760,440 bytes were accepted across two hourly listing prefixes, with zero retryable, missing, or terminal objects. Those smoke/catch-up records are preserved at `data/raw/goes18_acm_csm_preflight_20261030/` and are excluded from prospective availability coverage. The 20 GB budget is sized from the single sample's 4.32 MB body and nominal 5-minute CONUS cadence (about 17.7 GB over this window if object sizes and cadence stay near that sample); it is a hard stop, not an availability assumption.

At the integrity snapshot through `2026-10-30T03:57:14Z`, 13 unique objects / 56,109,797 bytes were accepted and materialized; all size and SHA-256 checks passed, with zero unresolved objects. The 12 scan-start intervals in this one-hour startup sample are all 300 seconds. One scan began after capture start (`03:51:17.6Z`, ended `03:53:54.9Z`) and its complete local GET receipt came 77.609 seconds after scan end. The poll-continuity snapshot grouped seven local listing polls through `03:57:14Z`, found no gap over 90 seconds, and mapped the single in-window scan to a nominal poll. This is only one in-window scan over about six minutes; it cannot establish availability coverage, long-run reliability, or first-public availability. The first poll includes files whose scans began before capture launch; their local GET receipts are preserved in the ledger.

At the integrity snapshot as of `2026-10-30T14:59:24.807Z`, the collector was still running with 121 unique objects / 510,287,031 bytes. All 121 materialized files passed size and SHA-256 checks; no missing, retryable, or terminal objects were unresolved. Of these, 109 scans began inside the prospective capture window. Accepted scan-start intervals included 119 intervals of 300 seconds and one interval of 7,500 seconds. The continuity audit through `15:00:04.582Z` grouped 128 poll periods and 263 successful listing records. It found three local polling gaps over 90 seconds: 16,388.245 seconds, 16,009.217 seconds, and 99.826 seconds. Eighty-four of the 109 post-launch scans were first listed after a poll gap. Across all 109 scans, first local listing minus scan end had median 8,875.092 seconds; among the 25 scans associated with nominal polling, the median was 76.730 seconds and the 90th percentile was 101.665 seconds. After first local listing, full GET receipt had median 10.274 seconds and 90th percentile 32.138 seconds. These are local collector timings. The large gaps mean this run cannot establish uninterrupted prospective coverage; files found after a gap retain only their later local receipt and are not backdated. The gaps do not establish NOAA publication timing or source outages.

Reproduce these snapshot checks with:

```powershell
python scripts/research/audit_goes18_acm_capture_integrity_v1.py --capture-root data/raw/goes18_acm_csm_prospective_capture_v1 --output reports/research/goes18_ksea_csm_source_feasibility_v1/CAPTURE_INTEGRITY_20261030T0357Z.json
python scripts/research/audit_goes18_capture_poll_continuity_v1.py --capture-root data/raw/goes18_acm_csm_prospective_capture_v1 --output reports/research/goes18_ksea_csm_source_feasibility_v1/CAPTURE_POLL_CONTINUITY_20261030T0357Z.json
python scripts/research/audit_goes18_acm_capture_integrity_v1.py --capture-root data/raw/goes18_acm_csm_prospective_capture_v1 --output reports/research/goes18_ksea_csm_source_feasibility_v1/CAPTURE_INTEGRITY_20261030T1459Z.json
python scripts/research/audit_goes18_capture_poll_continuity_v1.py --capture-root data/raw/goes18_acm_csm_prospective_capture_v1 --output reports/research/goes18_ksea_csm_source_feasibility_v1/CAPTURE_POLL_CONTINUITY_20261030T1459Z.json
```

The collector remains `running` in the manifest. The collector tests passed (9 tests); the snapshot-audit tests passed (7 tests).

Final source-availability coverage remains pending. Any later summary must distinguish scan end from local GET receipt, and must not use LastModified as the first-availability time. The current continuity snapshot is an interim audit, not a source-coverage result.

## Limits and next gate

One scan cannot establish day/night classification accuracy, station-date coverage, local receipt cadence, outage behavior, or event-producer acceptance. DQF=0 is a product quality flag, not ground truth. NOAA's CSM guidance identifies nighttime low-cloud detection, off-nadir conditions, coastal settings, snow edges, and image artifacts as limitations; GOES-18 also had a resolved mild Channel 16 striping incident on Oct 28. Keep anomaly monitoring and the full flag/geometry checks in any later capture.

No forecast model, training label, market quote, market outcome, feature score, or trade value was evaluated. A separate multi-source feature experiment requires a frozen source-selection and receipt-time rule plus adequate prospective coverage. As of the board snapshot checked at 2026-10-30 03:53Z, settlement task #12 is rejected and event-producer task #21 is blocked; neither gate is satisfied, and both remain prerequisites for any model-value evaluation.

## Artifacts

- `scripts/research/audit_goes18_ksea_csm_source_v1.py` SHA-256: `1d601422e8951825b12b9a18a6ff461a965d7622d34ab84a629fe46e9f5747d6`
- `scripts/research/collect_goes18_acm_csm_capture_v1.py` and `tests/test_goes18_acm_csm_capture_v1.py` implement and exercise the bounded source-only collector.
- `scripts/research/audit_goes18_acm_capture_integrity_v1.py`, `scripts/research/audit_goes18_capture_poll_continuity_v1.py`, and their focused tests audit immutable receipts and local poll timing.
- `SAMPLE_AUDIT_20261030T0341Z.json` SHA-256: `6747e4a8402aee78ffc476652ac126ec330829a7e0847e09c8c3e72b5c577ba6`
- `CAPTURE_INTEGRITY_20261030T0357Z.json` and `CAPTURE_POLL_CONTINUITY_20261030T0357Z.json` are early snapshots, not coverage-completion results.
- `CAPTURE_INTEGRITY_20261030T1459Z.json` SHA-256: `00C6950936DA93E88CF9EEBBABAD9A1C16CD08E883C1D4ADB87AC7E8232C4965`.
- `CAPTURE_POLL_CONTINUITY_20261030T1459Z.json` SHA-256: `033579BDCC35A2FE03FFCFBABA737027DA5C5DD327003E52D4182DB4602E4CE3`.
- Raw sample SHA-256: `80dd5e88160708f39b0a4b845ee44a973b4decec22356526058d18b4efb6d3a7` (raw bytes remain outside Git).

## Primary references

- GOES-18 is listed operational at GOES-West: https://ospo.noaa.gov/operations/goes/status.html
- GOES-18 CSM Full Validation release note (effective Jan 4, 2025): https://www.ospo.noaa.gov/operations/goes/product-quality-overview/ps-pvr/goes-18/ABI/Clear%20Sky%20Mask/Full/GOES-18_ABI_L2_Cloud_Mask_Full_ReadMe.pdf
- NOAA NODD GOES registry and `noaa-goes18` public bucket: https://registry.opendata.aws/noaa-goes/
- GOES-R ABI CSM product LZA guidance: https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf
- GOES-R Enterprise Cloud Mask ATBD (algorithm inputs and sensitivity to artifacts): https://www.star.nesdis.noaa.gov/goesr/documents/ATBDs/Enterprise/ATBD_Enterprise_Cloud_Mask_v1.2_2020_10_01.pdf
- NOAA CSM operational limitations: https://vlab.noaa.gov/web/towr-s/goes-csm
- NOAA/NWS Channel 16 striping notice, resolved Oct 28: https://www.weather.gov/product.php?format=CI&glossary=0&issuedby=NES&product=ADM&site=CAR&version=10
