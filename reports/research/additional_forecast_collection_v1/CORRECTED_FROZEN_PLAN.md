# Corrected frozen LAV collection plan

Date: 2026-09-07

## Frozen plan

Path:
`reports/research/additional_forecast_collection_v1/frozen_collection_plan_full_source.json`

Plan SHA-256:
`b1e939b5328046daebf505a59b059c209b633d2696b8a6df02eef5d81de1290f`

Superseded historical plan SHA-256:
`00f258a981e3e74676c0b6fb424823dfd71e96937bd51c5538b6224165b5c513`

The old plan is preserved unchanged. It remains evidence of the original
05:00-local test-slice collection and is not the project-wide collection plan.

## Exact fresh HEAD inventory

The corrected inventory performed one successful HEAD identity capture for every
planned monthly source-hour object.

* Months: 96, 2018-07 through 2026-06 inclusive.
* Archive hours: all 24 nominal hours, `00:30Z` through `23:30Z`.
* Objects: **2,304**.
* HEAD attempts: **2,304**.
* Missing inventory objects: **0**.
* Expected compressed source bytes: **25,317,451,620**
  (~25.32 GB decimal; ~23.58 GiB).
* Estimated extracted bytes: **53,506,028**, using the extraction/source-byte
  ratio measured by the prior real LAV collection.
* Nominal download time at the prior measured 3,447,560.08 B/s rate:
  **7,343.59 seconds** (~122.4 minutes).
* Conservative 1.75x runtime estimate: **12,851.27 seconds**
  (~214.2 minutes, ~3.57 hours).

The runtime estimate is a planning value, not a guarantee. The object identities
and exact byte total are the fresh inventory facts.

## Reuse audit

The existing output root contains 311 active accepted **raw source objects**
from the superseded plan. Every one of the 311:

* is a member of the corrected plan;
* has the same source URL, ETag, Last-Modified, and Content-Length as the fresh
  corrected HEAD inventory;
* has the expected local source size and SHA-256 from its acceptance ledger;
* has the expected legacy extracted size and SHA-256 from its predecessor
  acceptance ledger; those legacy extracts are preserved for lineage but are
  not accepted as corrected-plan schema-v2 output.

Raw-source reuse verdict: **311 / 311 reusable; 0 identity/hash mismatches**.

Corrected-plan completion requires each reusable raw object to be reparsed
locally into `extracted_v2/` and replaced in the append-only active ledger by an
atomic `reextracted_accepted` event. This migration performs no source GET when
the predecessor raw identity and hash remain valid.

Reusable accepted source bytes: **3,120,684,686**.

Remaining corrected-plan source bytes after reuse:
**22,196,766,934** (~20.67 GiB).

The previously failed `lamp_lav/202309/0930` object is in the corrected plan but
is not counted among the 311 reusable predecessor acceptances. Its quarantined
raw bytes remain preserved. A bounded real-source acceptance smoke has already
confirmed that the corrected parser accepts the monthly object as 600 canonical
station-runs with exactly one explicit null/anomaly at KLAS 2023-09-01 09:30Z;
the production collection must still record its final corrected-plan acceptance
before full-plan PASS is claimed.

## Expected logical coverage

Before genuine source-level missing dates/values:

* calendar days: 2,922;
* canonical stations: 20;
* expected station-runs: **1,402,560**;
* historical-standard TMP horizons per station-run: 25;
* expected TMP horizon values: **35,064,000**.

Object-level availability does not imply original publication-time
certification. `Last-Modified` remains source identity metadata only;
`availability_certified=false` is retained.
