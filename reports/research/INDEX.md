# Research Evidence Index

Status: **CANONICAL LOCATOR**
As of: **2026-10-30**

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
| `fixed_lst_innovation_v2_recovery_v1/` | exact-05 July–August 2026 frozen 393-row Innovation V2 source recovery and replay | 32 missing records restored; H inconclusive, G/HG rejected; no promotion or fresh confirmation | branch `codex/fixed-lst-innovation-v2-recovery` at `1a01013` (audited; integration pending) |
| `intraday_settlement_window_alignment_v1/` | eight-station observation/forecast/label window semantics and corrected V5 reruns | Fixed-LST membership accepted; main V5 gates pass with small score changes; NBM remains source-limited; Innovation V2 source recovery is complete but the candidate was not promoted | main |
| `additional_forecast_collection_v1/` | free archived additional forecast sources | LAV adapter/plan active; live overnight-readiness evidence pending | branch `1c45151` |
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |
| `settlement_aware_discrete_head_v1/` | 49-field adaptive integer-settlement head on the corrected C1 population | pooled RPS improved, but KMSY regressed by +0.01459 and tail RPS by +0.01195; rejected by frozen gates; independently audited | branch `codex/settlement-aware-discrete-head-v1` at `333b7c2` |
| `settlement_distribution_representation_v2/` | soft-prior successor on the same exposed corrected C1 population | pooled RPS improved, but KMSY regressed by +0.00690 and tail RPS exceeded the +0.001 limit; rejected without retuning; independently audited | branch `codex/settlement-distribution-representation-v2` at `775863a` |
| `conditional_discrete_residual_shape_v1/` | proposed local-time/GEFS-bin residual-PMF follow-up | rejected before fitting as a duplicate; no candidate score | branch `codex/conditional-discrete-residual-shape-v1` at `2b609b7` |
| `event_driven_c1b_shadow_producer_v1/` | replayable event-time producer for frozen C1/C1+B models | downstream validator/scorer exists, but the producer is blocked pending a clean raw-source 29-feature builder handoff; no real event rows or edge result | branch `codex/event-driven-c1b-shadow-producer-v1` at `3a6c755` |
| `nws_rawinsonde_intraday_source_feasibility_v1/` | public NWS rawinsonde feed, nearby-site coverage, receipt timing, and observation-impact literature for the frozen eight cities | No broad integration; conditional preregistered test only at the two nearby routine sites. The 30 Oct 12Z KFFC/KLIX headers were first locally downloaded by the collector at ~14:21Z after 4.5-hour polling gaps; roughly five-minute polling resumed from 14:21Z through 15:25Z, but this does not establish timely receipt for that cycle or first-public availability. No new KFFC/KLIX matching headers were received after 14:21:19Z through poll 56's accepted `sn.0001.txt` (index time 15:25Z); the latest three accepted snapshots had no matching target headers. The 15:28Z audit found 118 accepted snapshots / 56 polls, five retryable DNS failures, and no missing or corrupt records, state-ledger mismatches, or terminal failures. Session-ledger review found one early start without a stop record and two interrupted sessions with retained temporary completion summaries; the report records this limitation. Terminal 24-hour audit and manifest remain pending. RAP OSEs found small positive upper-air temperature impacts but modest surface impacts; RRFS-variant OSE found almost no 2-m impact. A 2018 East Asian heat-wave WRF-3DVAR OSE found radiosonde denial had the greatest 2-m temperature forecast impact among tested upper-air observation groups, but did not test U.S. daily highs or incremental raw-profile features beyond an operational forecast model. A single-site NN study directly predicted daily maximum temperature from early-morning profiles: profile-only barely beat persistence, while adding prior-day maximum and valid-date climatology yielded 1.8 °C same-day MAE. Random test days and climatology overlapping target years make this exploratory, not prospective; no operational-NWP or C1+B feature test or market edge | branch `codex/nws-upperair-profile-source-v1` (in progress) |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
