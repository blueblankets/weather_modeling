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
| `intraday_settlement_window_alignment_v1/` | eight-station observation/forecast/label window semantics and corrected V5 reruns | Fixed-LST membership accepted; main V5 gates pass with small score changes; NBM and Innovation V2 remain source-limited | main |
| `additional_forecast_collection_v1/` | free archived additional forecast sources | LAV adapter/plan active; live overnight-readiness evidence pending | branch `1c45151` |
| `legacy_openmeteo_validity_v2/` | legacy rolling-ridge input construction | Causal benchmark hard drop due post-decision full-day maxima | completed branch history; integration pending |
| `weather_vs_kalshi_authoritative_benchmark_v1/` | corrected C1/Kalshi informational RPS on 31,412 decisions and 840 station-dates | C1 RPS 0.08820 is authoritative; one-degree-shifted mapping prohibited | main |

| `goes18_ksea_csm_source_feasibility_v1/` | GOES-18 CSM source feasibility for KSEA | One real sample passes 5x5/11x11/21x21 quantitative-LZA and quality-field checks (21x21 max 56.82739 degrees). Live receipt capture runs through 2026-11-13T08:00Z at a 20 GB cap. Through 2026-10-30T14:59:24Z, 121 objects / 510,287,031 bytes passed size/hash checks; 109 scans began in-window. Continuity audit found 3 local poll gaps >90s (16,388s, 16,009s, 99.826s), with 84/109 scans first listed after a gap. These local gaps prevent a prospective availability-coverage conclusion and do not establish NOAA publication timing or outages. No model-score claim; settlement task #12 is rejected and event-producer task #21 is blocked, so the model-value gates remain closed. Artifacts: `REPORT.md`, `SAMPLE_AUDIT_20261030T0341Z.json`, `CAPTURE_INTEGRITY_20261030T0357Z.json`, `CAPTURE_POLL_CONTINUITY_20261030T0357Z.json`, `CAPTURE_INTEGRITY_20261030T1459Z.json`, `CAPTURE_POLL_CONTINUITY_20261030T1459Z.json`, `scripts/research/collect_goes18_acm_csm_capture_v1.py` | task #26, branch `codex/goes18-ksea-csm-source-feasibility-v1` |

## Index update rule

Add an entry when an experiment changes `PROJECT_STATUS.md`, `DECISIONS.md`, or
`NEXT_ACTIONS.md`. Keep detailed methods, metrics, hashes, and limitations in
the experiment directory. Never replace a negative report merely because a new
experiment supersedes its decision.
