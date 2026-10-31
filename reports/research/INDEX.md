# Research Evidence Index

Status: **CANONICAL LOCATOR**
As of: **2026-09-11**

This is a curated index of evidence that currently affects project decisions.
It is not a complete listing of every historical report. A report's verdict is
limited to its declared station, date, decision-time, target, and source scope.

| Evidence | Scope | Current interpretation | Integration state |
|---|---|---|---|
| `intraday_probability_forecast_adapter_v6/` | 96-month canonical forecast adapter | Full-history adapter complete and reusable | main |
| `intraday_probability_model_v5_operator_residual/` | eight-station mixed-intraday weather model | Current retrospective location comparator; not production | main |
| `intraday_probability_model_v5_conditional_width/` | frozen V5 location plus conditional scale | Development improvement; requires corrected/fresh confirmation | main |
| `intraday_kalshi_settlement_rule_audit_v1/` | captured station/series rules and payouts | Exact settlement sources/rules are station/version specific | main |
| `nbm_native_feature_identity_repair_v1/` | KATL/KDEN/KLAX NBM development screen | Global acceptance failed; KDEN exploratory only | generated result not fully integrated |
| `weather_feature_priority_audit_v1/` | feature availability and prioritization | Residual-state families are hypotheses; seasonality not identified from half-year support | branch `a438e80` |
| `intraday_settlement_running_lower_bound_v1/` | V5 held-out decisions and exact-payout subset | Raw running max invalid as hard floor; reconstructed candidates soft-feature only | branch `f6de1e2` |
| `intraday_probability_residual_innovation_v2/` | exact 05:00, July-August 2026 | Universal HRRR residual not promoted; station diagnostics exploratory | branch `8b192fb` |
| `intraday_settlement_window_alignment_v1/` | eight-station observation/forecast/label window semantics and corrected V5 reruns | Fixed-LST membership accepted; main V5 gates pass with small score changes; NBM and Innovation V2 remain source-limited | main |
| `additional_forecast_collection_v1/` | free archived additional forecast sources | LAV adapter/plan active; live overnight-readiness evidence pending | branch `1c45151` |
| `hrrr_pblh_mixing_feasibility_v1/` | NOAA HRRR PBL-height samples, key-only V5 panel schedule, 5,436-record index coverage audit, and reproducible ecCodes decodes | All bounded-schedule indexes list HPBL; exact indexed ranges total 15.87 GB (14.780 GiB). The committed decoder reproduces four manifest-bound archive samples and the 2026-10-31 03Z/f01 live payload; `DECODE_REPRODUCTION.json` SHA-256 `5ce069a51805b476a41a1122a9c5713cfbef9f8360c208964ba5a1ba07dde9fa`, `LIVE_CAPTURE_DECODE_T03Z_20261031.json` SHA-256 `f72a3bfe174ca2b0dba2ac132bf55a46bb2aa895680ae4d9c9c71c1aad92cd3a`, receipt summary SHA-256 `47e08afbd3e709447c3f6e7a949738f9af1c7c1aba123fe8712b40c530479138`. The live payload arrived at 03:55Z, about five minutes before 04Z valid time, after 54 retryable 404s; it is a local receipt, not a first-publication rule. A paired 04Z/f01 NOMADS/S3 check at 04:31Z found HTTP 404 on both routes; receipt JSON SHA-256 `e92a54316bedb4782042b553eaea73632680a640fb688aa054d5a31301104f46`, with no earlier-route evidence from this single snapshot. NOAA confirms the output HPBL diagnostic is hybrid for HRRRv3+ and distinct from the theta-v-only gust-potential diagnosis; exact model-version identity in C1+B rows still needs binding. A scoped literature screen notes that one ECMWF Tmax study found shortwave/cloud errors dominant versus a short control-run quasi-analysis, while a Pacific Northwest HRRR field study found PBLH more accurate on cloud-free days and only modest 2-m-temperature improvement from experimental physics; C1+B has cloud cover and solar elevation but no direct shortwave measurement, so HPBL could proxy missing radiative/mixing state; its incremental value versus more direct radiation inputs remains unknown. No labels or scores used. A second cycle-specific local receipt was captured for 04Z/f01: index HTTP 200 at 04:53:44.651Z after 47 404s; the exact 2,907,090-byte range returned HTTP 206 at 04:54:45.018Z, five minutes before 05Z valid. Receipt JSON SHA-256 `61fce53ecbf233321651f6f053dd74339ff9e4e23b9c672603a5ab018cde1c04`, append-only ledger SHA-256 `3ad396e16388454c098567abec1359abd29b188f11830388212ce6f00a3ce8d5`, payload SHA-256 `ae9415d1e62878eeee70c8b98133e59042519dc4c7219f58a98b7d801e19f42a`, decoded receipt SHA-256 `98c5da6e6a06df025a18fc84850b2d8d891199e8d5894cd34d72b328e0dfa76b`; full grid and station mapping pass. This is local receipt evidence only, not a first-publication/availability rule or event eligibility. The T04 collector restart-cadence repair reconstructs its next request from the durable ledger; its focused suite passes 9 tests, including 404 cadence, transient backoff, and corrupt-ledger cases. Future-run monitor SHA-256 `3c4fe9a5e114c8a5e2c65e89cd4649d194fa06839734f751fc64e6ca210aed72`. The event-driven C1+B schedule, historical availability, and model value remain unverified | branch `codex/hrrr-pblh-mixing-feasibility-v1` |
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |

**HRRR prospective timing and intake note (2026-10-31):** NOAA TIN 14-32 and TIN 16-26 give historical, pre-v4 delivery timing context but no current HPBL f01 AWS availability rule. The HRRR AWS Registry lists a `NewHRRRObject` SNS topic, and its linked guide describes new-object notifications with SQS/Lambda subscription examples. The README inconsistently mentions GFS chunks and specifies no delivery latency. Treat notification-driven capture as an unverified prospective lead only; no subscription or cloud resource was created. See the bounded details in `hrrr_pblh_mixing_feasibility_v1/REPORT.md`.

**AWS notification caveat:** General S3 event notifications are at-least-once, usually seconds-level but sometimes delayed a minute or more, and can be duplicated or reordered. The actual semantics of `NewHRRRObject` remain unverified because its linked HRRR guide has an inconsistent object-family phrase; any prospective trigger would only reduce discovery lag and cannot establish or advance forecast-object publication. No subscription/resource was created. See the HRRR report for primary links and limitations.

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
