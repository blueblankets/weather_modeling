# Full-History Intraday Probability Panel V2 — Research Brief

Date: 2026-09-01

## Decision question

Can the completed V6 canonical forecast history be joined to immutable
station observations and daily maximum-temperature outcomes to create a
causal, deterministic, multi-station panel suitable for honest walk-forward
training of the weather-only threshold model?

## Why this step exists

The completed V6 run produced the expensive standardized forecast layer. It
did not duplicate raw archives, and it did not claim to produce observations,
daily outcomes, or engineered decision-time features. Panel V2 consumes that
forecast layer; it must never regenerate it for a downstream-only change.

The accepted V1 panel proves the mechanics for five KLAX dates only. Its
source contract is intentionally locked to that bounded sample and cannot be
silently widened into a statistical training claim.

## Evidence audited before implementation

### Canonical forecasts

- Local V6 output covers 96 months, 2018-07 through 2026-06.
- It contains 15,568 data files and 3,336,015,348 data bytes.
- The four canonical model partitions are GEFS, GFS, HRRR temperature, and
  HRRR supplemental variables for 20 stations.
- Forecast rows retain cycle time, valid time, assumed availability time,
  grid identity, source artifact identity, and collector identity.

### Station observations

The local immutable NCEI ASOS bronze collection targets the same 20 stations
and three products. Restricting its append-only terminal ledger to the V6
window gives 5,760 unique station-product-month keys:

| Product | OK | Explicit source-not-listed | Invalid payload |
|---|---:|---:|---:|
| Five-minute | 1,864 | 56 | 0 |
| One-minute page 1 | 1,818 | 102 | 0 |
| One-minute page 2 | 1,850 | 69 | 1 |

The collection is complete as an audit: there are no unresolved keys, but
source gaps must remain explicit. A panel row may use a lower-cadence accepted
observation product only under a declared product-selection rule; it may not
invent or substitute station data.

### Daily outcomes

- The lineage-certified ACIS geographic-v2 output currently materialized
  locally contains only KLAX from 2025-09-01 through 2026-06-30.
- A separate NCEI LCD daily-maximum collector is independently tested, but the
  recovered accepted output covers only 360 station-dates for KATL, KDEN, and
  KLAX in an NBM experiment.
- Therefore no audited daily-outcome table presently spans all 20 stations and
  the 2018-07 through 2026-06 forecast period.
- ACIS and NCEI daily maxima are weather-training labels, not automatically
  authoritative Kalshi settlement labels. Exact Kalshi/NWS settlement
  comparison remains a later gate before market claims.

## Proposed V2 data layers

1. **Observation inventory and normalization**
   - Resolve one accepted record per station/product/month from the immutable
     terminal ledger.
   - Verify raw gzip bytes against each accepted ledger SHA-256.
   - Parse temperature observations into a canonical station/time table.
   - Preserve product, source identity, and assumed availability separately.

2. **Daily outcome table**
   - Collect or derive one daily maximum per station/local date under a locked
     source and station catalog.
   - Preserve source, retrieval evidence, publication assumption, and whether
     the value is authoritative for Kalshi settlement.
   - Refuse duplicates, station substitution, silent missing-day filling, and
     conflicting values.

3. **Decision-time feature panel**
   - Select only forecasts and observations assumed available by each decision.
   - Use station-specific IANA time zones, including daylight-saving changes.
   - Carry explicit missingness and age fields.
   - Keep outcome and market fields outside the weather feature allowlist.

4. **Training view**
   - Group rows by complete station/date/decision states.
   - Generate threshold labels from the daily maximum only after feature
     construction.
   - Split evaluation by complete event dates, never random intraday rows.

## First bounded implementation

Build a KLAX pilot over 2025-09-01 through 2026-06-29. The outcome source
continues through June 30, but the final V6 checkpoint's modeled local-date
boundary is June 29; the panel must use the true common surface rather than
infer coverage from the partition name. This pilot is a scaling and causality
test, not the final full-history statistical evaluation.

The pilot must read the existing immutable V6 files and observation ledger,
produce new derived outputs, and leave all accepted V1 artifacts unchanged.

## Acceptance gates

- Every consumed input byte is bound to an accepted ledger/checkpoint identity.
- No forecast or observation is selected before its declared availability.
- Station, local date, time zone, and source-product identities are explicit.
- Duplicate keys and conflicting values fail closed.
- Every missing source is accounted for; no silent station or month fallback.
- Repeated clean runs produce identical canonical content.
- An independent validator reconstructs coverage and causal selection.
- The pilot may certify panel mechanics only. Statistical model claims require
  the later multi-year, multi-station panel.

## Falsifiers

Stop and repair the source layer if any of the following occurs:

- accepted raw bytes do not match their ledger hashes;
- temperature fields cannot be parsed unambiguously from the selected NCEI
  product;
- observation timestamps or station labels disagree with the target key;
- daily outcomes conflict across accepted sources without an explicit policy;
- the panel needs future information to reproduce an existing V1 feature;
- deterministic rebuilds differ for reasons other than declared compression.

## Immediate implementation order

1. Publish a machine-readable V6-window observation coverage audit.
2. Implement and test the canonical NCEI temperature parser on recorded bytes.
3. Build the bounded KLAX observation and label tables.
4. Generalize the causal panel over the bounded overlap and independently
   validate it.
5. Expand daily-outcome coverage before scaling to all 20 stations.
