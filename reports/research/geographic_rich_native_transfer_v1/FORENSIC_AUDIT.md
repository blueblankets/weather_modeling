# Geographic Rich Native Transfer v1: Forensic Audit

## Verdict

The v1 geographic replication is invalid and was stopped before evaluation.
It cannot produce a usable HRRR feature panel under its locked configuration.
The failed cloud attempt is preserved as:

`20260727T023439Z-noaa-native-collector-1`

Final statuses were ACIS 0, NOAA 143, quotes 143, and evaluation 99. The VM
was terminated after the failure artifacts were uploaded.

## Blocking Defects

1. The runner uses an `08Z` pseudo-decision. The HRRR three-hour selection lag
   therefore chooses `05Z` runs. Non-extended HRRR cycles have only 19 forecast
   hours, while `aggregate_runs` requires exactly 24 hours for a local-day
   trajectory. No holdout HRRR feature row can be constructed.

2. The quote collector defines T-24 as API `close_time - 24h`. Kalshi
   `close_time` is an automatic lifecycle field and is not the contractual Last
   Trading Time. Public contract checks showed offsets of 61 to 120 minutes.
   For example, Dallas June 26 closed in the API at 06:00Z while contractual
   11:59 PM CDT was 04:59Z. The v1 policy therefore receives later information
   than a true T-24 policy.

3. The cloud runner downloads a mutable GCS bundle without verifying a fixed
   object generation or expected SHA-256 before extraction. The runner itself
   is not included in the policy implementation hashes, and dependencies are
   installed without a lock.

4. This panel is a geographic replication after extensive prior repository
   exposure, not pristine independent OOS evidence. A nominal p-value cannot be
   interpreted as if no earlier strategy or city search occurred.

5. ACIS-versus-Kalshi label disagreements are reported but do not block the v1
   `verified` condition. The implementation also does not require contract
   rules to name the configured settlement station, exactly one bracket to
   resolve Yes, or all bracket results to agree with `expiration_value`.

6. The coverage gate permits only 400 of 728 station-dates overall and 35 of 91
   per station. Up to roughly 45% of the panel can be removed through missing
   exact quotes without a missingness test.

7. The evaluator trusts a quote CSV hash stored in its editable companion
   manifest but does not independently verify raw evidence, canonical evidence,
   coverage, NOAA inputs, or ACIS inputs. Result hashes omit weather and target
   inputs.

8. No gate requires every bracket in one event to use the same signal and
   execution timestamps. The panel adopts the earliest event timestamp, so a
   later bracket could be scored as though it were observed earlier.

9. The displayed confidence interval resamples dates independently even though
   the primary dependence control is a seven-day moving block.

## Controls That Worked

- Market-model training excludes holdout-city market outcomes.
- YES and NO taker-side conversion is correct.
- Inference includes zero-trade calendar dates.
- Whole-cent execution debit treatment is consistent with the locked
  one-contract fee convention.

## Required v2 Corrections

The replacement must use contractual Last Trading Time minus 24 hours, extended
HRRR cycles that cover the complete local day, exact +60-second execution,
station-rule and settlement-integrity gates, at least 90% coverage overall and
per station, independent hashes of every input layer, common event timestamps,
a block confidence interval, and an immutable bundle SHA and GCS generation.

Because v1 already collected part of the panel, v2 remains a replication after
prior exposure. It must never be described as pristine confirmation.
