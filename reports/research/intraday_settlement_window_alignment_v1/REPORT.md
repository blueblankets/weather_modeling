# Settlement-window alignment: final implementation and audit

The settlement-day mismatch is proven and repaired in the versioned eight-station
V5 pipeline. The corrected panels and main model evaluations pass. Selected
forecast cycles, availability gates, decision timestamps and event labels remain
unchanged. Overall V5 performance changes only slightly. Two downstream full
experiments remain source-coverage NO-GO: NBM and residual innovation V2.

## What was wrong

The old panel grouped valid timestamps by DST-changing civil midnight. The audited
contracts instead require the fixed Local Standard Time climate day:
`[event-date 00:00 LST, next-event-date 00:00 LST)`. It is always 24 hours.
The event-date label and civil decision clock do not change. Fixed offsets are
centralized in `configs/intraday_settlement_window_rules_v1.json` and its tested
helper, not duplicated throughout feature code. The [ASOS User's Guide](https://www.weather.gov/media/asos/aum-toc.pdf),
section 5.6.1, describes the LST climate-day convention.

The KBOS observation at 2026-05-18 04:24 UTC was 23:24 LST on May 17; the old
May 18 civil-day panel included it incorrectly. All 2,498,643 captured source-LST
observation dates independently match the fixed-offset mapping. Start is included
and next midnight excluded. KPHX is the zero-change control because its civil
UTC−7 clock already agrees with LST.

This is target-window misspecification, not evidence that a later forecast cycle
was used. The original diagnostic's unconditional availability flag was insufficient.
The production comparison instead checks every materialized threshold row, source
identity, selected cycle, current observation availability field and label field.
All remain equal. This proves the repair does not change the existing information
gates; it does **not** upgrade historical assumed availability to exact release-time
certification.

## Rebuilt data and change inventory

The full rebuild reproduced 413,136 rows and 137,712 decision states. Civil and LST
windows differ structurally for 70,623 decisions. Actual values change in 21,749
(15.7931%), across 954 station-dates, giving 65,247 changed materialized rows.
The three-threshold repetition is explicitly verified rather than counted as three
independent decisions. Ordering, unique keys, schemas, null behavior, retained
training samples, labels and causal/source fields pass their validators.

| Station | Changed decisions | Changed rows | Changed dates | Retained training decisions |
|---|---:|---:|---:|---:|
| KATL | 3,196 | 9,588 | 136 | 14,746 |
| KAUS | 2,910 | 8,730 | 107 | 10,698 |
| KBOS | 3,234 | 9,702 | 137 | 13,408 |
| KDEN | 3,126 | 9,378 | 138 | 15,453 |
| KLAX | 2,860 | 8,580 | 168 | 17,180 |
| KMSY | 2,555 | 7,665 | 123 | 13,715 |
| KPHX | 0 | 0 | 0 | 11,587 |
| KSEA | 3,868 | 11,604 | 145 | 14,790 |

| Changed feature | Materialized rows |
|---|---:|
| `consensus_remaining_max_f` | 2,490 |
| `current_minus_max_f` | 27,009 |
| `deterministic_max_exceeded` | 1,884 |
| `dist_threshold_max` | 32,256 |
| `gefs_mean_max_f` | 1,392 |
| `gefs_q10_max_f` | 699 |
| `gefs_q50_max_f` | 414 |
| `gefs_q90_max_f` | 198 |
| `gefs_raw_prob_ge_threshold` | 50 |
| `gefs_skew_max_f` | 1,392 |
| `gefs_std_max_f` | 1,392 |
| `gefs_weighted_prob_ge_threshold` | 50 |
| `gfs_remaining_max_f` | 333 |
| `hrrr_remaining_max_f` | 1,065 |
| `max_temp_so_far_f` | 32,256 |
| `mins_since_max_temp` | 32,256 |
| `model_disagreement_std_f` | 2,490 |
| `near_max_count_1f` | 62,712 |
| `near_max_duration_mins` | 62,712 |

Feature counts overlap and must not be added to estimate distinct rows. Most
changes concern the observed running day: its maximum, time since maximum, and
near-maximum count/duration. Current-minus-maximum changes because the maximum
changes, while the current temperature stays fixed. All current-time observation
slopes/residuals and HRRR supplemental current values remain unchanged.

HRRR, GFS and GEFS do have real numeric changes, including GEFS threshold
probabilities; they are not universally invariant. Many other forecast maxima
remain equal because their maximizing valid hour is inside both windows, or the
selected run's horizon/lead lattice has no changed sample capable of changing the
maximum. Numerical equality does not validate the old window. The exact source
and time inventories remain in `affected_rows_by_source.csv`, each station's
`CHANGE_INVENTORY.json` and `changes.csv.gz`, and `FEATURE_TIME_INVENTORY.json`.

## Main V5 results

Same 44,367 held-out decisions, 840 station-dates, 8 stations and 28 folds; no new
feature search or parameter grid. Scores use the frozen 40–110°F survival grid.
Intraday scores are averaged within station-date, then dates within station, then
stations equally. Paired uncertainty uses the original station-stratified date
bootstrap (10,000 draws, seed 20260905). These are exposed retrospective dates.

| Metric | Old civil window | Corrected LST | Corrected minus old, 95% CI |
|---|---:|---:|---|
| V5 location CRPS | 0.986718 | 0.985851 | -0.000867 [-0.009038, 0.006868] |
| Conditional-width CRPS | 0.970522 | 0.969192 | -0.001330 [-0.008992, 0.005940] |
| V5 center MAE (°F) | 1.375336 | 1.362384 | -0.012951 [-0.027902, -0.000015] |

V5 versus its own operator baseline changes from −0.338974 to −0.341833 CRPS
(corrected CI [−0.376347, −0.308448]); all eight station point estimates favor V5.
Conditional versus fixed width changes from −0.016196 to −0.016658 (corrected CI
[−0.021798, −0.011689]); seven of eight station point estimates favor conditional
width. Both existing engineering gates and independent validators pass. These
conclusions survive; the repair does not establish a substantial new predictive gain.

| Station | Old V5 CRPS | Corrected V5 CRPS | Difference, 95% CI | Old → corrected MAE |
|---|---:|---:|---|---|
| KATL | 1.123853 | 1.117082 | -0.006771 [-0.022354, 0.007207] | 1.4822 → 1.4723 |
| KAUS | 1.018027 | 1.023050 | +0.005023 [-0.004173, 0.016791] | 1.4623 → 1.4585 |
| KBOS | 1.263795 | 1.217322 | -0.046473 [-0.099038, -0.009035] | 1.7120 → 1.6156 |
| KDEN | 1.017880 | 1.030956 | +0.013076 [-0.008222, 0.043801] | 1.3396 → 1.3365 |
| KLAX | 0.926286 | 0.931451 | +0.005164 [0.000047, 0.011020] | 1.2098 → 1.2145 |
| KMSY | 0.822519 | 0.823376 | +0.000857 [-0.003144, 0.004681] | 1.4037 → 1.4068 |
| KPHX | 0.677458 | 0.677458 | +0.000000 [0.000000, 0.000000] | 1.0379 → 1.0379 |
| KSEA | 1.043922 | 1.066109 | +0.022187 [-0.002204, 0.056741] | 1.3552 → 1.3570 |

The original width-model time bands split decision progress `(civil hour − 5)/14`
into thirds (early before 09:40, mid before 14:20, late thereafter).

| Band | Decisions | V5 CRPS change, 95% CI | Conditional-width change, 95% CI |
|---|---:|---|---|
| early | 14,859 | +0.000078 [-0.010615, 0.010680] | +0.000492 [-0.009002, 0.009925] |
| mid | 14,793 | -0.004154 [-0.013280, 0.004734] | -0.003915 [-0.012618, 0.004687] |
| late | 14,715 | -0.001453 [-0.009016, 0.005232] | -0.003736 [-0.011544, 0.003027] |

Calibration is descriptive, not retuned on test outcomes. Equal-station/date 50%
and 90% central logistic interval coverage is:

| Distribution | Old 50% | Corrected 50% | Old 90% | Corrected 90% |
|---|---:|---:|---:|---:|
| Fixed V5 | 50.15% | 50.86% | 88.87% | 89.08% |
| Conditional width | 49.13% | 49.80% | 92.05% | 91.97% |

Full station/time calibration and mean survival bias, MAE intervals and
leave-one-station-out influence are recorded in `comparison_location.json` and
`comparison_width.json`. The overall CRPS-change intervals span zero.

## Completed downstream replays

- **Current-run residual V1:** all 791 original exact-05 rows retained. Corrected
  C0 reproduces the new V5 OOF locations and probabilities to 1e−8. The four
  residual additions and mixed-intraday fitting protocol are unchanged. The
  original C1−C0 result was −0.008786, CI [−0.020487, 0.002928], mechanically
  REJECT (three station point degradations). Corrected C1−C0 is −0.011446,
  CI [−0.022711, −0.000124], with six improving stations: it narrowly passes the
  old mechanical gate. This is a fragile retrospective reversal, not new
  confirmation or permission to promote. `residual_v1/AUDIT.json` uses the exact
  original bootstrap stream and supersedes the exploratory wrapper's provisional
  CI in `metrics.json`; no fit or prediction changed during that score audit.
- **V4 reserved QC comparator:** its adjusted-minus-unadjusted CRPS changes from
  −1.039007 to −1.037506, CI [−1.144384, −0.927495]. The existing gate and
  independent validator still pass on the corrected four-station views.
- **Captured payout sensitivity:** unchanged 41,299 decisions / 778 station-dates.
  V5−operator CRPS changes from −0.303390 to −0.304521, CI
  [−0.345021, −0.262884]. Payout and ACIS are equal within this held-out subset,
  so label sensitivity remains zero. The known KLAX mismatch is outside it.
- **Descriptive legacy comparison:** same 647 exact-05 station-dates / six stations.
  V5 conditional-width minus legacy CRPS changes from +0.394553 to +0.394834,
  CI [0.284269, 0.498949]. The retained legacy predictions still score better.
  Their forecast issuance/availability identities remain incomplete, so this
  remains an optimistic descriptive comparator, not a causal production benchmark.

## Coverage-limited downstream results

**NBM:** the old civil-window experiment is superseded. The corrected source
selection preserves the original policy, cycles and source certificates, but
complete coverage falls from 115 dates / 345 station-dates to 43 / 129. Rolling
ridge evaluation falls from 225 rows to only 9 rows / 3 dates. All complete rows
are outside the DST-shifted windows; missing displaced valid hours are not imputed.
Fixed-screen baseline/candidate MAE is 2.830191/2.897376°F. The nine-row ridge
baseline/candidate MAE is 1.535248/1.312812°F, but its nominal seven-day block
bootstrap is degenerate on only three dates and supplies no reliable evidence of
improvement. Coverage and lineage gates fail. The result is
`NO_GO_CORRECTED_SETTLEMENT_WINDOW_SOURCE_COVERAGE`; old certificate failures
are retained separately from new missing-hour failures.

**Residual innovation V2:** July–August's 393 original decision/source keys and
current observations/cycles remain invariant. LST changes 306 observation running-day
states and 59 GFS/GEFS valid-hour sets; HRRR future-hour sets do not change.
Historical innovation values remain current-time features, but their second-stage
targets are refitted from corrected historical C0 OOF locations. No July–August
labels enter fitting. Full local coverage is blocked by GFS plus all 31 GEFS
members for cycle 2026-07-16 06:00 UTC, lead 24, affecting KDEN 2026-07-16.
The 32 request IDs are retained in `innovation_v2/SOURCE_WINDOW_AUDIT.json`.
The full ledger is never reduced. A matched available-source diagnostic is
reported separately below; the complete experiment remains NO-GO regardless of
its numeric result. No new raw V6 job or cloud collection was run.

| Innovation arm | Old matched-subset CRPS difference | Corrected difference, 95% CI |
|---|---:|---|
| g minus C0 | +0.016221 | +0.017969 [0.011794, 0.024248] |
| h minus C0 | -0.001170 | -0.000474 [-0.001514, 0.000583] |
| hg minus C0 | +0.022237 | +0.023271 [0.015441, 0.031217] |

This diagnostic uses 392 identical source-complete keys in both versions. The original full 393-row H result was −0.001182, CI [−0.003953, 0.001583], inconclusive. The new subset must not be described as its fresh reconfirmation.

## Validation, provenance and unresolved limits

The independently reconstructed diagnostic, eight corrected panels and eight
training views pass. V5 location, conditional width and V4 model validators pass.
The focused suite passed 43 tests. The broader suite passed 75 and failed 1:
`test_real_build_deterministic_and_validator_pass` requires old five-day source
fixture hashes that are absent locally. Copying the available fixture produces
10 causal tests passed / 1 failed; both original base code and repaired code reject
the same two mismatched hashes. No test or frozen hash was weakened.
`TEST_STATUS.json` records that proof and lint results. This is a known validation
limitation, not an all-green test claim.

The integration fixture explicitly proves KPHX invariance, DST-fixed 24-hour days,
KBOS reassignment, inclusive start/exclusive end, the displaced final forecast
hour, unchanged availability/cycle choice, invariant current residual/supplemental
features, and decision versus three-threshold row counts. Production comparisons
then check all real rows. Reproduction and artifact SHA-256 identities are in
`HANDOFF.md`, the per-station manifests, and `ARTIFACTS.json`.

The corrected output index is the migration boundary. Frozen historical configs
remain civil-day reproductions unless they explicitly bind the settlement rule.
`CONSUMERS.md` classifies all identified consumers, including Geographic V2,
which needs a separate LST valid-hour completeness qualification before use as a
settlement-aligned feature source. Exact issue timestamps alone do not establish
that target-window coverage.

The repair does not solve the one-minute Page-2 versus running five-minute ASOS
climate-extremum measurement operator. No observed or reconstructed running maximum
is certified as a guaranteed absorbing probability floor. ACIS daily proxy maxima
remain unchanged; they are not reconstructed from hourly data. The captured
payout evidence remains 1,132 exact payouts, 1,131 ACIS matches, with KLAX
2026-01-04 paying 63°F versus later ACIS 62°F. Revision/source semantics remain
unproven for KAUS, KDEN and KLAX. Neither timestamps nor this day repair closes
those separate evidence gaps.

All edits are confined to the existing `codex/settlement-window-alignment-v1`
worktree. The original dirty checkout remains read-only input evidence. Historical
frozen outputs are preserved. Raw V6 data was not regenerated or recollected.
No cloud work, model promotion, main merge or main push occurred.
