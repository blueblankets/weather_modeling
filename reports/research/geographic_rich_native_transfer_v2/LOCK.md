# Geographic Rich NOAA-Native Transfer V2 Lock

## Status

V2 began as an implementation-only hostile-audit repair of V1. The first
deployment failed before evaluation because ACIS represents an ICAO identifier
as `STATION 5` in response metadata rather than echoing the request spelling
`STATION icao`. The parser was repaired using that metadata schema only, the
old policy/checkpoint namespace was discarded, and this document and policy
were relocked before the replacement collection. No result, PnL, model score,
or settlement value from that failed run was used to alter the strategy.

This remains a **geographic replication after prior exposure**, not pristine
independent confirmation. Earlier repository research examined the cities and
dates. A nominal `p < 0.05` from V2 must be described within that limitation.

- Policy: `configs/geographic_rich_native_transfer_v2.json`
- Raw policy SHA-256:
  `f6e03cb2438922b4b2b7b8f41044603e285dd612cbf8274c498b556e757a1b53`
- Canonical policy SHA-256:
  `6cd7b6aba1a2da9f8161c132cc8c891a14d43d5531f052714a55e2cf87089f6c`
- Normalized policy SHA-256:
  `f6e03cb2438922b4b2b7b8f41044603e285dd612cbf8274c498b556e757a1b53`
- Fixed replication window: 2026-04-01 through 2026-06-30
- NOAA weather-training window: 2025-09-01 through 2026-06-30
- Policy count: 1
- Optional stopping: prohibited

## Implementation Pins

- Quote collector:
  `0362344eeb73d303001a79db97d04c47670f38146cc0f5095d066ddf39b0b088`
- NOAA collector:
  `c66598738d968ea2661bfb95772863056f836bf295c7bc3d7bdf4f4ccc36b2bd`
- NOAA decoder dependency:
  `848c07e18608ce1549ea5c16285e59bf3583c547cda1fcf8c1debbe971ee13c1`
- ACIS collector:
  `08b3c0392dd27b4499f8bed1fe8c97dedf961846876147631a302fb7dfe6dd0c`
- NOAA source rechecker:
  `2fd42d27e776cc4b1fbe7df4b3d8db846ea322485d29fbcee3004984de38c73c`
- Evaluator:
  `acaca88c9d9e5d2b1cb96aae1b50a5b5c29ba3f59c2ba6dc1ba104acba7aafde`
- Cloud runner, normalized and current raw SHA-256:
  `ee9673ac0a4545eaf4db1d0a44cf8b9e80e3f8b6f8b90454037597ebbd3be18c`

At deployment, the immutable bundle object generation, bundle SHA-256, and raw
metadata-startup runner SHA-256 must be supplied as VM metadata. The startup
runner checks its own raw bytes; the bundled runner is checked by the normalized
hash frozen in the policy so Git/Windows line-ending conversion cannot alter
the semantic lock. Dependencies are installed at the exact versions frozen in
the policy.

## Corrected Event Clock

The signal clock is independent of API `close_time`:

1. Parse the target date from the event ticker.
2. Construct contractual Last Trading Time as 23:59:00 on that target date in
   the configured settlement-station timezone.
3. Require the contract rules to name both the 23:59 schedule and configured
   settlement station.
4. Set signal time to LTT minus exactly 86,400 seconds.
5. Require a candle ending at that exact second and another ending exactly 60
   seconds later. Nearby candles are never substituted.
6. Require every bracket in the station-date event to share both timestamps.

`close_time` is retained as evidence but cannot influence the decision clock.

## Settlement Gates

Every enumerated station-date must pass all of the following:

- Rules identify the configured settlement station.
- The event-ticker date agrees with the target date.
- Every bracket is settled.
- Every bracket has the same numeric `expiration_value`.
- Exactly one bracket resolves Yes.
- Each bracket result is consistent with its strike and expiration value.
- ACIS maximum temperature exactly agrees with Kalshi settlement temperature.

Any mismatch blocks verification. It is not an exclusion.

## NOAA Gates

- HRRR is restricted to extended 00/06/12/18 UTC cycles.
- GFS uses the same causal candidate-cycle rule.
- Every extended cycle within the 48-hour horizon that can cover the complete
  local day is collected, with at least four required, so the evaluator selects
  the latest eligible run without a fixed publication-lag approximation.
- A trajectory must contain exactly every real UTC hour in the target local
  calendar day: 23, 24, or 25 hours across DST.
- Source availability is the maximum of independently recorded GRIB and index
  `Last-Modified` timestamps across every required forecast slice.
- Immediately before evaluation, every unique NOAA GRIB and index URL is
  re-HEADed. ETag, Last-Modified, and object length must match the original
  certificate, and the recheck may be no more than 60 minutes old.
- An eligible trajectory must be fully source-certified at least 15 minutes
  before the signal.
- All 20 stations receive NOAA weather history from 2025-09-01, regardless of
  when their Kalshi series launched.

## Lineage And Coverage

The evaluator independently:

- reconstructs canonical quote evidence from append-only raw evidence;
- distinguishes certified candle absence from API or schema failure;
- reconstructs quote and coverage CSVs from canonical evidence;
- independently reconstructs exact signal and execution BBOs from raw candles;
- verifies embedded market and candle hashes;
- verifies every NOAA/ACIS/quote file against its manifest;
- verifies NOAA row policy, collector, source, HTTP, and trajectory lineage;
- verifies every locked source and implementation hash.

Hard contract, enumeration, settlement, and label validity require 100%
coverage. Exact T-24/+60 quote eligibility must be at least 90% overall and
for every core and holdout station. Missing quote dates remain in the coverage
denominator. Missingness is reported by settlement outcome, volume, open
interest, spread availability, and station.

## Frozen Strategy And Inference

The model, features, residual calibration, market correction, EV threshold,
fees, and one-contract taker execution match the single V1 candidate. V2
changes validity controls, not the candidate chosen after seeing outcomes.

Verification requires every policy gate plus:

1. Positive net PnL.
2. One-sided event-date sign-flip `p < 0.05`.
3. One-sided centered seven-day circular moving-block `p < 0.05`.
4. A non-centered seven-day moving-block 95% total-PnL interval whose lower
   endpoint is above zero.
5. At least five of eight holdout stations profitable.
6. Every leave-one-station-out portfolio profitable.
7. No positive station contributes more than 45% of total PnL.

Both tests include all 91 calendar dates, including zero-trade dates, with
1,000,000 fixed-seed draws.
