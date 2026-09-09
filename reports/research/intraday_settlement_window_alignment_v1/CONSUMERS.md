# Settlement-day consumer inventory

The search covered research producers, validators and completed model configs in
this worktree, plus the two residual experiments in the read-only original
checkout. Classification concerns settlement-day membership; a civil decision
clock is a separate object.

| Consumer | Classification | Disposition |
|---|---|---|
| `build_intraday_probability_panel_v2.py` and `build_intraday_probability_panel_causal_v1.py` | Repaired now | Central fixed-LST helper, versioned rules hash; observation running-day features, HRRR/GFS remaining maxima, GEFS member distributions/probabilities, and derived consensus/disagreement. |
| `validate_intraday_probability_panel_v2.py` | Repaired now | Same reviewed day contract; independent raw-source/QC/cycle reconstruction retained. |
| V5 operator-residual and conditional width | Affected downstream, rerun complete | New eight-station panels, identical training/test keys and fold dates; independent model validators PASS. |
| V4 reserved observation-QC comparator | Affected shared parent, rerun complete | Four corrected QC views; frozen V4 procedure, independent validator PASS. |
| V5 captured payout sensitivity | Affected downstream, rerun complete | Same exact payouts; no refit or label mutation. |
| V5 versus retained legacy rolling ridge | Affected downstream, rerun complete | New V5 distribution, same legacy predictions and matched dates. Legacy issue-time limitation remains. |
| Current-run residual augmentation V1 | Affected downstream, rerun complete | Same four residual additions, mixed intraday train/calibration, exact-05 test; corrected C0 reproduces new V5 OOF. `residual_v1/AUDIT.json` is authoritative for the original bootstrap stream. |
| Residual innovation V2 source planner / fresh feature builder | Affected downstream; full replay blocked by missing local evidence | Versioned wrapper applies central day rule to observations and forecast-hour sets, refits historical second-stage targets from corrected C0. Full 393-row ledger retained; 32 missing requests affect KDEN 2026-07-16. Available matched rows are descriptive only. |
| `generate_nbm_native_feature_panel.py` / `evaluate_nbm_native_feature.py` | Affected independent historical experiment, explicitly superseded | Frozen producers remain reproducible; corrected schedule wrapper keeps cycles and certificates and rejects missing LST hours. Coverage NO-GO. |
| `collect_noaa_native_geographic_v2.py` / `audit_geographic_v2_timestamp_readiness_v1.py` | Affected downstream; needs a versioned LST coverage qualification before model use | Civil-day completeness does not certify a settlement-day trajectory. Existing exact issuance evidence is not erased, but cannot establish displaced-hour coverage. Geographic V2 was not the evaluated V5 parent; no existing score is relabeled corrected. |
| Historical V1 five-day panel validator / frozen V1–V4 pre-QC pilot and development artifacts | Not applicable as downstream corrected V5 evaluations; superseded for settlement-day claims | These are ancestors/separate pilot surfaces, not models fitted to the affected V5 QC parent. Preserve frozen artifacts for reproduction. Do not revive their civil-window settlement claims; successor evaluations use the corrected V5/QC surfaces. The old five-day fixture itself fails its original source hashes at the base commit. |
| Raw V6 UTC forecasts, source grids and issuance identities | Structurally unaffected | Existing bytes reused; no history regenerated or recollected. |
| `normalize_intraday_daily_outcomes_v2.py` | Structurally unaffected by valid-time regrouping | ACIS values already daily; its civil midnight is a historical label-availability convention. Labels, availability times and embargo remain unchanged. This repair does not certify that convention as exact publication evidence. |
| Current observations, current-time slopes/residuals, HRRR supplemental values | Structurally unaffected; proven invariant in these panels | Full materialized comparison checks exact current source identities, availability fields and cycles. |
| `collect_locked_t24_noaa_features.py` | Not applicable to settlement aggregation | Civil midnight defines a decision clock; keep it unchanged. Any future climate-day feature producer must separately bind the LST rule. |
| `collect_geographic_holdout_quotes.py` | Not applicable | Market-close-minus-24h candle timing, not a weather-day aggregate. |
| `validate_kalshi_klax_model_contract_v3.py` | Not applicable | Eastern 23:59 contract close clock, not the climate day. |
| Old-versus-new diagnostic civil helper | Intentionally retained comparison | Civil window is the historical comparator, never the corrected producer. |

Corrected configs explicitly opt into `settlement_window` with the reviewed rule
hash. Absence of that contract retains old civil semantics for frozen historical
reproduction. New model/data work must use the corrected index and contract;
merging code alone does not silently migrate old frozen configs.

No other worker's checkout was modified. The residual experiments were idle at
inspection; their available code and artifacts were replayed locally instead of
using the active-worker exception.
