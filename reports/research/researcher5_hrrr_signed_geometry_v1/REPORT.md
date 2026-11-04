# Researcher 5 #56 — signed HRRR future-path × NWP displacement geometry

**Final decision: REJECT / NO_ADVANCE.** One fully scored, preregistered, retrospective development hypothesis failed its own practical, station-count, station-safety and serial-dependence diagnostics. No tuning, fold rerun, station exclusions, deployment promotion, or trading claim is supported. Original frozen C1+B remains the operational comparator; #51's separate development-positive result and #42's registration rejection are unchanged.

## Frozen protocol and chronology

Protocol locked before fitting at Git `7e2a9fe`, registry SHA `777dcd91ee4d4aabdef065b03adeae2fab047511b5ca3ccaf29ed3d15716e625`. Prescore scorer code committed at `738d902`. Focused read-only prescore review found the original A sidecar lacked per-decision HRRR cycle IDs and the scorer did not explicitly verify its B first-three feature semantics. **The initial run was stopped after diagnostic lines for only four folds; no scored artifact or manifest existed.** The team did not reinterpret that partial work as a model result. An entirely label-free, source-pinned lineage reconstruction was completed and committed **before** the final single complete score, in `lineage/MANIFEST.json` and `lineage/A_B_SELECTED_CYCLES.csv.gz`, with the fail-closed scorer amendment at Git `627984d`. Original frozen registration and forecast source artifacts were never rewritten.

The proof independently reselects each HRRR forecast cycle from SHA-verified frozen station/month forecast caches, verifies it equals the corrected model-panel selected HRRR cycle, reconstructs *all four signed HRRR future forecast path values* from issued forecast valid-times, and verifies the frozen Stage1 B HRRR future-maximum equals the future forecast maximum of **that same cycle**. Across all **62,472** original physical calibration/test station/decision keys, the proof PASSed. The scorer separately binds its needed 55,673 B-eligible calibration/test keys and each original B model input's exact first three HRRR/GFS/GEFS remaining-high offsets. The B features must preserve the original `hrrr_minus_operator_base_f,gfs_minus_operator_base_f,gefs_mean_minus_operator_base_f` order; a hard-pinned original V5 schema SHA enforces it. No raw-to-feature producer or source receipt was trusted beyond these original **assumed** historical source records. No outcomes were read while building the proof.

An important archival discrepancy surfaced: older corrected panels and frozen later-built Stage1 panels sometimes differ in their forecast **values** despite the same selected HRRR cycle, notably KBOS and KDEN, and often differ in observed maximum-so-far due to observation processing. The proof records differences by station but correctly checks the operative B against the **frozen canonical Stage1 and its pinned prepared forecast cycle**, not against the older panel's noncanonical values. All source value mismatches between the *actual same-cycle A source* and the *actual frozen B HRRR remaining maximum* are prohibited and none were found. This establishes historical feature consistency, **not** real source receipt or settlement identity.

The registered head uses exactly three signed issued-forecast path × contemporaneous HRRR-vs-global-model remaining-high displacement terms, station-specific calibration-only date-weighted ridge `alpha=25` and no intercept, correction clipped to ±1°F, unchanged frozen B scale and maximum floor, and exact B fallback if required A or model offsets are missing. Original B alpha and scale were recreated per fold from earlier original B training/calibration, with exact test population parity. The head trained only on original out-of-B-training calibration-period labels assumed available before the first test decision; test labels were never used to fit. The 28 frozen B folds, 42,657 OOF decisions and 814 station-dates were retained unconditionally.

## Primary score and registered gates

| Metric | Result |
|---|---:|
| Original frozen B equal-station/date CRPS | 0.913720244°F |
| #56 signed-geometry CRPS | 0.911214028°F |
| Candidate − B | **−0.002506216°F (−0.274%)** |
| Station/date bootstrap, 3,000, 95% CI | [−0.004850115, −0.000373820]°F |
| Seven-consecutive-observed-date moving-block bootstrap, 3,000, 95% CI | **[−0.005519341, +0.000242058]°F** |
| Improving station point estimates | **5/8** (required at least 6) |
| Head-active test decisions | 16,852 / 42,657 (39.51%) |
| Exact frozen-B fallback decisions | 25,805 / 42,657 |
| Practical gain gate | **FAIL**: requires at least 0.010°F |
| Pooled 95% date bootstrap upper below zero | PASS, but small exposed-date gain |
| Station-safety gate | **FAIL**: KSEA CI wholly above zero |
| Registered tail safeguards | PASS |
| Overall numerical advancement | **NO_ADVANCE / REJECT** |

The same-data exploratory comparison against original #51 is also unfavorable: #56's candidate-minus-#51 equal-station/date CRPS is **+0.0134425°F** (worse). This is a retrospective diagnostic only, not an independent incremental test and not authorization to tune #51.

## Station/fold effects

| Station | Candidate − B CRPS (°F) | Date-bootstrap 95% CI (°F) |
|---|---:|---|
| KATL | −0.000519 | [−0.008092, +0.006357] |
| KAUS | +0.001756 | [−0.002425, +0.005803] |
| KBOS | −0.006753 | [−0.014486, +0.000338] |
| KDEN | −0.001040 | [−0.007868, +0.004877] |
| KLAX | −0.007626 | [−0.010483, −0.004878] |
| KMSY | +0.003811 | [−0.000650, +0.008505] |
| KPHX | −0.018712 | [−0.027132, −0.010313] |
| KSEA | **+0.009034** | **[+0.001985, +0.016249]** |

Twelve station-folds regressed, including KSEA fold 4 **+0.040051°F**, KSEA fold 3 +0.010748°F, and KMSY fold 1 +0.010193°F. The uneven impact shows that a signed relative HRRR displacement is not a generalizable replacement for #51's direct path terms. No selective city exclusions, tuning or alternative sign conventions were tried after this result.

## Calibration, tails and uncertainty

Tail safeguards formally pass: p95 absolute error delta **−0.01035°F**, ≥5°F error frequency delta **−0.0000234**, p99 per-decision CRPS delta **−0.02437°F**. Decision-level location MAE falls slightly, **1.262537→1.260568°F**. Fixed-grid Brier diagnostics are mixed/worse at 65°, 75° and 85°F and better only at 95°F. The nominal 3,000-sample station/date pooled CI excludes zero, but the 7-observed-date serial block sensitivity crosses zero, further limiting confidence. All uncertainty pertains to already exposed February–June 2026 ACIS-proxy labels, not new chronological holdout data. Actual HRRR/observation first-receipt and feature-ready times, exact authoritative weather operator/revisions, Kalshi settlement, executable quotes and costs remain unresolved.

## Reproducibility, review and handoff

All original frozen B prediction locations, labels, scale and CRPS match 42,657 SHA-pinned reference rows within max **2.203×10⁻¹²°F** (location) and **1.632×10⁻¹²°F** (CRPS). Original B width and floor remain unchanged. `scored/manifest.json` pins the immutable preregistered registry hash, exact candidate scorer code digest, original B and A sidecars, 62,472-key source proof, and scored row/metric hashes. A separate **no-fit** script `audit_researcher5_hrrr_signed_geometry_v1.py` reconstructs all saved candidate CRPS values (maximum absolute error zero), audits complete key coverage/gate/fallback and calculates the secondary block bootstrap and same-data #51 comparison. This owner output audit is not independent retraining or fresh confirmation.

**No prospective model transfer was promoted for #56.** Its historical center head failed its original gates and source receipts remain uncertified. The transferable #51 software interface remains experimental and was separately hardened at commit `9b4c623`; that fix does not validate #56 or change any original scores. Task #21 owns native accepted raw-to-29 feature producer and has no certified A-path derivation; task #11 owns source-bound outcomes and settlement/market evaluation. #56's model-development code and source-lineage proof are useful reusable components, but a future scorer must not treat a synthetic or transferred input as new model validation. Task #56 is **REJECTED**, and its learned coefficients are **not** accepted or promoted. No new data, downloads, outside worktree edits or trades occurred.
