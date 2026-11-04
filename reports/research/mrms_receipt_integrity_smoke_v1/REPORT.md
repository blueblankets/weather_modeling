# MRMS receipt-integrity smoke: terminal report

**Experiment:** `mrms_receipt_integrity_smoke_v1`

**Board task:** #29, downstream of accepted source-feasibility task #28

**Branch:** `codex/mrms-receipt-integrity-smoke-v1`

**Base:** `392209f8e69b4a2e01093180af1d79dc76b13c3c`

**Verdict:** bounded source smoke stopped at the unique accepted-object cap with 59 unresolved object records. The terminal audit is partial because two first-poll listing bodies were not retained. No model or market result was produced.

## Question and scope

The smoke tested whether the public NOAA MRMS 2.00-km MergedReflectivityQC feed could be listed, retrieved with receipt metadata, decoded into the existing eight-airport grid points, resumed safely, and bounded by the registered runtime and unique accepted-object budget. Radar echo evolution could supply storm-arrival timing not represented by neighboring surface temperatures or cloud-state categories, but this collection did not test that hypothesis against a model.

The frozen contract used `CONUS/MergedReflectivityQC_02.00/` from the public [NOAA MRMS S3 bucket](https://noaa-mrms-pds.s3.amazonaws.com/), the existing eight-station local decision-window union, a 120-second poll interval, a 24-hour deadline, and a 500,000,000-byte cap on accepted unique objects. The station-coordinate identity is SHA-256 `3EB7638563F288FC6F593BA727B7400CB0E70ABC8916EE0C58FE96154758073C`. Accepted records identify EcCodes 2.47.0 and retain the product filename time, listing receipt, GET attempts and response metadata, parse completion, source hash, decoded grid metadata, and station-nearest-point values.

## Capture outcome

The run began at `2026-10-30T04:52:30.495Z` and ended at `2026-10-31T03:13:41.434Z`, 80,470.939 seconds after start and before the frozen deadline `2026-10-31T04:52:30.495Z`. It stopped when the next listed object would have exceeded the remaining accepted-object budget.

| Measure | Terminal value |
|---|---:|
| Polls recorded | 76 |
| Object records | 451 accepted; 6 retryable-error; 53 listed |
| Accepted source objects | 451 |
| Accepted unique-object bytes | 499,018,204 of 500,000,000 |
| GET payload bytes, including repeats and unaccepted transfers | 505,409,394 |
| GET payload over the cap value | 5,409,394 bytes |
| Local raw capture-directory bytes | 510,799,679 |
| Recorded request errors | 73: 59 `URLError`, 14 `PermissionError` |
| Unresolved object records at stop | 59 |

The unique accepted-object cap was met. The aggregate GET counter exceeded the same numeric value because it includes repeated and unaccepted transfers; these are distinct measures and the report preserves both. The 59 unresolved entries include 53 objects listed but not downloaded before the cap and six retryable records. Of the six retryable records, one has a complete local payload that was not accepted, three have partial files, and two have no retained payload file. The cap-stop object remained `listed`.

The accepted product-time range was `2026-10-30T09:00:37Z` through `2026-10-31T00:12:39Z`. The earliest accepted key was first seen by this collector at `2026-10-30T14:17:41.052Z` and its GET completed at `14:17:41.731Z`; the latest accepted product's GET completed at `2026-10-31T03:11:33.978Z`. These are local collector receipts. They do not establish the source's first-public time. The first eligible poll occurred when the local decision-window union opened, so the first collected product timestamp predates that receipt by several hours; this is scheduler-window censoring, not evidence of publication delay. S3 `LastModified` is also not treated as first-public timing.

## Terminal integrity and coverage

The audit binds manifest SHA-256 `6DF117367D38C5069E99FA52BCB3271DBA43ED319B05E906C39D4C40B2BAD003`. It verified the size and SHA-256 of all 451 accepted files and the one complete retryable file in `objects/` (452 local payload files total), checked gzip integrity and the GRIB `GRIB`/`7777` envelope, checked recorded grid and station identities, matched the accepted-byte total, and matched the object-directory inventory. It also verified both quarantined-file hashes/sizes, the three retained partial-file sizes, and all 150 retained listing-page bodies after decompression.

The terminal audit status is **partial**, with no integrity mismatches among retained files. Two successful HTTP 200 listing responses from the first poll have no retained raw body: the 2026-10-29 page (273,888 bytes) and 2026-10-30 page (55,768 bytes). Their response sizes, hashes, and status remain in the manifest, but those hashes cannot be independently recomputed without the bodies. The other 150 of 152 listing pages were checked. The manifest's retained listing-body total is 32,318,656 bytes; the two missing bodies account for the additional 329,656 bytes in reported page-response sizes.

The collector uses an atomically replaced `manifest.json` with poll, object-attempt, execution-session, and error histories; there is no separate hash-chained ledger file. The final manifest hash above binds the audited snapshot. Partial-download checkpoints retain byte counts but not independent partial-file hashes.

Nearest-gridpoint dBZ was nonmissing at these counts across the 451 accepted scans:

| Station | Nonmissing / accepted scans |
|---|---:|
| KATL | 0 / 451 |
| KAUS | 289 / 451 |
| KBOS | 18 / 451 |
| KDEN | 0 / 451 |
| KLAX | 0 / 451 |
| KMSY | 0 / 451 |
| KPHX | 60 / 451 |
| KSEA | 298 / 451 |

This is nearest-point parser coverage over one bounded sample, not coverage of the adapter's full neighborhoods or a climatological estimate. NOAA/NSSL marks `-99` as Missing and `-999` as No Coverage for this product; neither sentinel means zero reflectivity or proves that no storm echo exists ([official MRMS product table](https://www.nssl.noaa.gov/projects/mrms/operational/tables.php)). Three stations had repeated nearest-point support, KBOS had sparse support, and four had none in this sample. Missing cells must remain missing in any later all-decision evaluation.

## Validation and interpretation

The focused collector and terminal-auditor suite passed **10 tests**. The collector tests cover interruption/resume, idempotent acceptance, corruption detection and repair, cap-stop behavior, recovery from the validating state, exclusion of pre-run scans, and resumed-session history. The auditor tests cover accepted payload and compressed listing verification, an unaccepted complete payload, missing listing-body evidence, and tampering.

This smoke supports that the public product can be captured and decoded at the frozen station points within the unique-object budget. It also shows sparse nearest-point support in this single run. It does not establish event-level feature coverage, incremental forecast skill, calibrated contract probabilities, or an edge over Kalshi. No labels, market prices, model scores, or trades were accessed.

The next scientifically valid step is a separate, predeclared conditional-with-fallback model comparison after the accepted-event producer and prospective paired confirmation dependencies (#21 and #11) are usable. It should report both eligible-row and all-decision results, preserve missingness, enforce the existing receipt and age gates, and use an untouched confirmation set. Task #30's adapter remains source-processing work and is not a substitute for that registration.

## Reproduction and artifacts

- Read-only terminal audit: [`TERMINAL_INTEGRITY_AUDIT_20261104.json`](TERMINAL_INTEGRITY_AUDIT_20261104.json), SHA-256 `767D69009CF3C873DDAA58C735023514D1906C291E6A7A6B10053EDA05B967A3`.
- Collector: `scripts/research/capture_mrms_receipt_integrity_smoke_v1.py`, SHA-256 `C5DEE17D4B72A5AF12E8BACF845521062285E410ADA0D9EB603CB0DDF993D982`.
- Terminal auditor: `scripts/research/audit_mrms_receipt_integrity_smoke_v1.py`, SHA-256 `A5746BAF871DC185A6BCB389C7737BAC15D05E2C413FD576EE3B1BF6D42A0072`.
- Raw run manifest: `data/raw/mrms_receipt_integrity_smoke_v1/manifest.json` (ignored raw data; hash above).
- Test command: `python -m pytest -q tests/test_capture_mrms_receipt_integrity_smoke_v1.py tests/test_audit_mrms_receipt_integrity_smoke_v1.py` (10 passed).
- The bounded task is terminal. Do not resume this run beyond its frozen deadline or cap. Any new capture or model evaluation requires its own board task and frozen contract.
