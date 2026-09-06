# Rolling daily-high source readiness V1

Correction of scope, 2026-09-06: this audit inspected only the V6-derived
training inputs. Geographic rich native v2 is a separate HRRR/GFS collection
with recorded NOAA GRIB/index Last-Modified times, ETags, and complete-day
trajectories. Actual mirrored rows retain historical source timestamps distinct
from their later retrieval times. The NO-GO below must not be generalized to
that collection or to the whole project. Before proceeding with the proposed
assumption-conditioned experiment, audit and qualify those source certificates
under `geographic_v2_timestamp_readiness_v1/TASK.md`.

The existing eight-station views support a bounded, assumption-conditioned
engineering comparison. They do **not** support a claim that the selected
forecasts were demonstrably available at 05:00 local. The strict historical
availability gate is **NO-GO**. No model was fitted and no outcome score was
calculated in this milestone.

## Scope and evidence

The audit starts from the station artifacts pinned by
`configs/intraday_probability_model_v5_operator_residual.json`, verifies their
bytes, and follows their exact training-view config, panel, and assembled
forecast manifest bindings. It scans 11,925,376 forecast rows, joins each
retained 05:00 decision to its panel without substituting later decisions,
and traces every selected model cycle to its assembled forecast identity.
Forecast features agree exactly between the view and bound panel.

All 11,925,376 source rows declare `availability_certified=false`. Their
availability method is a configured delay assumption; selected HRRR and HRRR
supplemental rows use 45 minutes, GFS 210 minutes, and GEFS 240 minutes. All
7,788 nonmissing selected family/decision records satisfy their assumed
availability cutoff. None supplies certified historical availability.
Eight additional records explicitly have no selected GFS/GEFS cycle.

This is materially stronger run identity than the target-date legacy archive,
but it does not remove publication-timing uncertainty. The selected source
ledger retains station, cycle, grid, raw artifact path/hash, collection,
collector, availability fields, valid-time bounds, assembled-table hash, and
checkpoint hash. The compact training view alone omits the run lineage.
The bound assembled bytes are verified here; raw cloud object generations
were not independently re-queried. Their upstream evidence must remain intact.

## Exact 05:00 coverage

Each station's panel has 302 dates from 2025-09-01 through 2026-06-29.
The QC view retains only decisions with the required observation state.

| Station | Retained 05:00 dates | Excluded 05:00 dates | All three temperature families present | HRRR ends before final local hour |
|---|---:|---:|---:|---:|
| KATL | 258 | 44 | 257 | 258 |
| KAUS | 198 | 104 | 198 | 198 |
| KBOS | 228 | 74 | 227 | 228 |
| KDEN | 277 | 25 | 277 | 277 |
| KLAX | 300 | 2 | 300 | 174 |
| KMSY | 245 | 57 | 245 | 245 |
| KPHX | 197 | 105 | 196 | 197 |
| KSEA | 246 | 56 | 245 | 145 |
| Total | 1,949 | 467 | 1,945 | 1,722 |

The horizon check compares the selected run's last valid timestamp with the
last hourly timestamp of the local day. It is a necessary diagnostic, not proof
of complete temporal coverage. HRRR supplemental has the same counts. GFS and
GEFS have no selected-run end-horizon failures by this check. No forecast was
extended, imputed, or replaced. HRRR remaining maxima must not be relabeled as
complete forecast daily highs: 1,722 of 1,949 selected HRRR runs end too early.

## Research decision

Do not launch the originally described strictly causal rolling-ridge experiment
from these compact views alone. Full-history outcome collection is useful but
cannot repair forecast-publication evidence or forecast horizons.

The next coherent milestone is a frozen daily forecast input contract and
availability-evidence assessment. It should reconstruct one source-bound row
per station-date from the immutable V6 table, retain explicit run lineage and
per-family horizon coverage, and distinguish certified receipt/publication
times from delay assumptions. Preserve the current run rule as a named input
definition; any older run chosen for a longer horizon is a separately declared
definition with its own identity, never a silent substitute.

If existing historical publication evidence cannot certify the surface, record
that absence and predeclare a clearly labeled conditional engineering experiment
plus conservative timing sensitivity. That experiment can hold HRRR/GFS/GEFS
inputs constant while comparing expanding and 120-calendar-day daily fits. It
does not require waiting for full-history labels. Reserve direct-versus-residual
architecture and V5-prior integration for separate declared comparisons; do not
add exponential decay before resolving the simpler rolling hypothesis.

Exact ICON/GEM/ECMWF history is a separate recovery investigation. These families
are absent from the eight bound assembled sources; this audit makes no claim
that they are unavailable from every external archive. No legacy archive value
is accepted as a causal substitute.

Any model follow-up must freeze complete-date training/calibration/test rules,
label availability and embargo checks, identical comparison samples, station
weighting, proper scores, uncertainty procedure, and acceptance gates before
execution. A 120-calendar-day window must not become 120 surviving observations
when dates are missing. This previously inspected ten-month surface cannot
provide untouched confirmation or promotion evidence. ACIS remains a weather
proxy with revision/as-of limitations, and no market-edge claim follows.

## Verification and reproduction

Run `.venv/Scripts/python.exe scripts/research/audit_causal_rolling_source_readiness_v1.py`.
The six focused tests protect exact local time across DST, reject later-row
substitution, distinguish assumed from certified availability, reject late
availability, and detect same-length byte changes. Ruff and `git diff --check`
pass. Independent reconstruction from the emitted ledger reproduces 1,949
decisions, 7,788 assumed-only records, eight missing records, and 1,722 short
HRRR horizons, and checks every nonmissing assumed cutoff.

Input hashes and station coverage are in `audit.json`; the row-level artifact
is `selected_source_lineage.csv.gz` (7,796 records), SHA-256
`6c89c04fba924e927aabffd673e37578ef04304b8edef036975debb7b5a688dc`.
The source audit does not independently reconstruct numerical forecast maxima
or revalidate latest-run selection; those remain upstream validator duties.
