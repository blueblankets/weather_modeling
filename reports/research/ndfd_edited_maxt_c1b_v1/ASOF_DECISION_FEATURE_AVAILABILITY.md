# NDFD as-of decision feature availability V1

Date: 2026-10-30
Experiment: `ndfd_edited_maxt_c1b_v1`
Status: **SOURCE-ONLY AVAILABILITY AUDIT; NO SCORE**

## Question

For the first captured fixed-LST event date, can the NDFD Daytime MaxT value
and its exact GRIB interval be selected using only the collector's local GET
receipt recorded strictly before each decision time?

This is a bounded availability check on the existing 57-point civil-local
05:00–19:00 grid. It does not redefine the canonical event-driven decision
schedule and does not establish when the NDFD object first became public.

## Method and identities

The source is the hash-bound alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T032700Z.jsonl`
(SHA-256
`a73d347cb3843f865f126787943197a7d405a3a2001787ad7199fd4c967bcce7`). It
contains 50 parsed source objects and is aligned to fixed-LST event dates. The
availability cutoff is the successful seven-key poll at
`2026-10-30T03:25:58.558Z`; the later polls 151 and 152 returned no new object.

For each station, event date `2026-10-29`, and local decision time from 05:00
through 19:00 inclusive at 15-minute steps, the selector chooses the unique
most recent station/date row whose successful local GET receipt is strictly
earlier than the decision timestamp. Exact-time ties fail closed. S3
`LastModified` and WMO issue time do not qualify availability. Decisions after
the source snapshot cutoff are marked unobserved and receive no feature.

The selected value retains its issue, reference time, source hash, local
receipt age, interval start/end, and interval phase at the decision. NDFD MaxT
is interpreted as a maximum over its encoded GRIB interval, not as the full
24-hour fixed-LST settlement maximum or a hard lower bound.

## Result

The output has 456 decision rows: 57 for each of eight stations. All 456 have
one locally received NDFD issue available before the decision; none is missing
or later than the snapshot cutoff. A separate source-to-output reconstruction
matched each selected object key, hash, and value for all 456 rows. Across each
station's 57 decisions, the
selected source changes among 10 issue objects, with nine issue switches. The
receipt-age sequence is identical across stations because the eight point
values share the same downloaded GRIB objects: 1.160 minutes minimum,
82.915-minute median, and 496.418-minute maximum. These repeated station rows
are not independent observations.

This establishes that the collector's local receipt ledger can support a
strict as-of selector for this one event day. It does not establish forecast
skill, incremental information, first-public availability, settlement-label
validity, or trading value. The capture remains far short of the 75-date
target, and the task #12 settlement/source-version gate remains unresolved.
No labels, outcomes, Kalshi quotes, prices, or scores were read.

### Interval phase at decision time

The selected MaxT value is available at every decision, but its GRIB interval
is not always wholly in the future. Across the 456 rows, 44 decisions occur
before the selected interval starts, 378 occur within its interval, and 34 are
at or after its interval end. The station counts are:

| Station | Before interval start | Within interval | At/after interval end |
|---|---:|---:|---:|
| KATL | 12 | 45 | 0 |
| KAUS | 8 | 48 | 1 |
| KBOS | 12 | 45 | 0 |
| KDEN | 4 | 48 | 5 |
| KLAX | 0 | 48 | 9 |
| KMSY | 8 | 48 | 1 |
| KPHX | 0 | 48 | 9 |
| KSEA | 0 | 48 | 9 |
| **Total** | **44** | **378** | **34** |

Thus availability alone does not make the feature a forecast of only the
remaining settlement-day hours: most decisions fall inside a partial-day GRIB
interval, and some western-station decisions occur at or after its end. Any
future feature must preserve interval start/end and phase; it must not treat
the interval maximum as a full fixed-LST daily maximum or a hard floor. This
is a timing interpretation, not a predictive result.

### Selected interval duration on the bounded Oct 29 grid

The hash-bound 456-row selector output also shows that the selected band-1
interval length changes with issue time. Only 132/456 rows select a 12-hour
interval; the other 324 rows select shorter periods from 2.5 to 9.5 hours.
The repeated row counts reflect the same selected issue across station and
decision-time rows; they are not independent samples.

| Selected interval duration | Decision rows |
|---:|---:|
| 2.5 hours | 108 |
| 3 hours | 16 |
| 3.5 hours | 16 |
| 4 hours | 16 |
| 4.5 hours | 16 |
| 5 hours | 8 |
| 6.5 hours | 56 |
| 7 hours | 16 |
| 9.5 hours | 72 |
| 12 hours | 132 |
| **Total** | **456** |

This makes interval duration a first-class feature-identity field alongside
phase and bounds. The latest-issue temperature cannot be compared as though
every decision used the same fixed 12-hour target window. This remains a
source-timing characterization only; no outcomes or forecast scores were used.

## Artifacts

- As-of selector: `scripts/research/ndfd_asof_decision_features_v1.py`,
  SHA-256 `35bb37cf13adc83cc8c7c50ff3e34b15bed65cb904052f8e1487148c37ca8dab`.
- Focused tests: `tests/test_ndfd_asof_decision_features_v1.py`, SHA-256
  `e50dc9f6bc8ce7ecd4c44007c37b2c9ced7455b2ea5503b44a95b4c1f47acb75`.
- Availability rows:
  `data/derived/ndfd_edited_maxt_c1b_v1/decision_feature_availability_asof_20261030T032558Z.jsonl`,
  SHA-256 `19e871e114d5f0a619ab6f8f4c2f0eef12f36208e963aee5ddf9abeb3f5046e5`.
- Combined alignment, timing, and as-of selector tests: 19 passed.

## Next use

Keep collecting and auditing the remaining event-local dates. After the
capture is complete, bind the exact settlement target and pre-register a
separate feature experiment before any score. The one-day availability result
is not a basis for choosing a feature effect or a market decision.

## Two-date receipt-only refresh through poll 260 — 2026-10-31 03:22Z

Using alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261031T032207Z.jsonl`
(SHA-256
`4e1516201ea24d0914e50e542cb2a7ba896d08c1eb7522c9204c71a06f2c9a22`), I
extended the same bounded selector to the two completed local event dates,
Oct 29 and Oct 30. The strict as-of cutoff is `2026-10-31T03:22:07Z`, the
successful poll-260 time; no future decision rows were included. Output
`data/derived/ndfd_edited_maxt_c1b_v1/decision_feature_availability_asof_20261031T032207Z.jsonl`
has SHA-256
`bcc00bd562b43248df56d5f5f06e38a2f4d046eacbc58eed18610708a0b02a97` and binds
the alignment artifact, its ledger tail, and the 96-object source set.

All 912 rows (57 civil-local 05:00–19:00 decisions for each of eight stations
on each date) have a successful local GET receipt strictly before the decision;
zero are missing and zero exceed the capture cutoff. For each date, 44 of 456
rows fall before the selected GRIB interval starts, 378 fall within it, and 34
are at or after its end. Thus receipt availability does not imply that the
selected partial-period maximum forecasts only the remaining settlement-day
hours. The selected intervals span 2.5–12 hours on Oct 29 and 1–12 hours on
Oct 30. Across the repeated station rows, the selected issue object switched
72 times on Oct 29 and 50 times on Oct 30. The eight target values share each
downloaded GRIB object, so these switch counts are not independent
observations.

This is still only a two-date availability and feature-timing characterization
on the bounded 05:00–19:00 schedule, not the canonical event-driven schedule,
weather skill, Kalshi value, or a trading result. No labels, market data,
outcomes, or scores were read or produced. The 75-date capture and exact
settlement/source-version gate remain incomplete.
