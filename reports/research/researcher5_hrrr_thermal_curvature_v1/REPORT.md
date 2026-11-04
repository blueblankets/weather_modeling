# Researcher 5 #71 — issued HRRR hourly heating-rate curvature

**Final classification: REJECTED / NO_ADVANCE (historical development only; no production or independent confirmation).** This was a distinct second mechanism preregistered before the first #68 outcome: the *three consecutive hourly issued HRRR 2m forecast changes* add heating-rate acceleration / plateau information absent from #51's three-hour aggregate/peak timing. Its single **completed** 28-fold evaluation improved weather CRPS but missed the unchanged minimum **0.010°F practical gain**, and KDEN/KSEA remain slightly adverse. Operational frozen C1+B remains unchanged. All original R5 #42/#56/#63/#64/#68 rejected outcomes and stronger, but unconfirmed, #51 remain preserved.

## Registered scientific method, input provenance and execution chronology

`experiments/registry/researcher5_hrrr_thermal_curvature_v1.json` was committed at **`3f29489`**, original file SHA-256 **`9285f02c1afa2725acf35f86d5f9679cb808f4a9a706dd22b26aefc85b4eb273`**, *before #68's first candidate score and before any #71 candidate fitting*. Label-free source extractor committed at `ff12e3b`. Source-only 62,472-key monthly forecast proof and fixed #71 scorer/no-fit-auditor/six prescore synthetic tests committed at **`9bcd785`**, before any #71 test-row fitting/scoring. The exact preregistration and scorer feature formula/weights/thresholds were not modified after a test outcome was seen.

From the canonical Stage1 station/month source (manifest SHA **`3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`**), recover original #56 label-free B A/HRRR selected forecast-cycle proof SHA **`f265ae3c227d9a2cd4e56bbb7c796a13cd83865f2f7ad5c92e7da380825ec420`**, then use only the same original selected HRRR forecast cycle's 2m **forecast temperature** `T0` most recently valid at/before decision (<=60 min old), plus three successive model-issued forecast `T1/T2/T3` temperatures strictly after decision, exactly hourly, within decision+3h and original fixed-LST settlement day. The *model predictions* at future valid times are available at decision under Stage1's **assumed** issue+45min policy; they are not post-decision realized weather. No new data/source downloads, actual future observations, market prices or outcomes were used to construct features. Weather outcome labels were opened only in the frozen original calibration/test scoring stage.

No-label sidecar `lineage/HRRR_ISSUED_THERMAL_HOURLY.csv.gz` SHA-256 **`a300308bba11455472c6ea0ad5f741cdbd6bf74ad4d5a7f0d50b711152a07e77`**, source manifest SHA **`dbcf3ec051f97a93a665bed53d157426a29f93bc0e25bd17904570e448b5f9a3`**. All **62,472 original B calibration/test source keys** remain present, with 47,128 having valid exact issued temperature T0/T1/T2/T3 and 15,344 explicitly missing T0 at decision (fail-closed exact B). Among the 55,673 original required B cal/test keys, 41,989 contain the path. Every used station/month shard SHA matched its Stage1 station cache manifest and the original B/HRRR selected cycle; station canonical forecast source bytes matched #56, not the older corrected-panel revision. Actual collector first receipt, extraction-ready time and exact settlement remain *not certified*.

The candidate is exactly one four-term `X=[1,clip((T1−T0)/4,±2),clip((T2−T1)/4,±2),clip((T3−T2)/4,±2)]` station/fold alpha=25 no-intercept date-weighted ridge on **original B out-of-B-training calibration residuals**, with calibration label publication assumed at least 24 hours after local event-day end and before first held-out test decision. Apply only under original preregistered #51 **physically heating-gated** daytime rule using original A future-model geometry (civil local 07:00–15:00, forecast peak lead 60–480min, future 3h range >=1°F). Add `0.5*clip(Xβ,−2,2)`°F to original frozen B location, keep original B location floor and logistic scale. Missing path, stale/late/wrong cycle, physical gate failure and later hour => exact B on original full key set. No station/fold selection, new width, tail adaptation, post-score retuning, model replacement, source refresh or new training labels.

**Governance caveat about an interrupted execution:** One initial #71 invocation began producing partial individual fold scores in memory but the app/process session was interrupted **before any complete metrics, scored predictions or manifest were saved**. The invocation was unavailable on resumption, and repository/artifact inspection verified the scored output directory absent. The *unchanged prescore-committed* program was then run again to completion, producing the single full immutable 28-fold saved result below. **This is two score invocations (one partial, one complete), so it must not be advertised as strict one-attempt compliance even though there was no formula or gate tuning and no previously saved evaluation to repeat.** The preregistered numerical verdict is negative regardless; future independent model advancement is barred absent a new properly frozen, unexposed, receipt-certified confirmation. This deviation has been disclosed rather than claiming perfect single-submission governance.

## Frozen complete original B comparison

| Metric | Result |
|---|---:|
| Frozen original B equal-station/date CRPS | **0.913720244°F** |
| #71 candidate | **0.906306997°F** |
| Candidate − B CRPS | **−0.007413247°F (−0.811%)** |
| Registered 3,000 station/date bootstrap 95% CI | **[−0.009224338, −0.005699852]°F** |
| Descriptive 3,000 seven-observed-date moving-block 95% CI | **[−0.009884613, −0.005355278]°F** |
| Stations improving | **6 / 8** |
| Regressing station-folds | **9 / 28** |
| Complete original B 28-fold, 814 station-date, 42,657 OOF decisions | **PASS** |
| Physically gated head active | 12,604 / 42,657 = **29.55%** |
| Exact B fallback | 30,053 / 42,657 = **70.45%** |
| Registered 0.010°F minimum practical improvement | **FAIL → REJECT / NO_ADVANCE** |
| Registered station and tail safety gates | PASS |

The 3,000 station/date bootstrap interval excludes zero, but it is not an independent confirmation interval and **cannot substitute for the practical effect-size gate**. The improvement is smaller than the preexisting exposed #51 −0.015949°F, and also smaller than independently preregistered #68's −0.008980°F, without any permission to choose a new mixture/combination on these repeatedly exposed labels.

### Station and adverse fold effects

| Station | Candidate − B CRPS (°F) | 95% date bootstrap CI (°F) |
|---|---:|---:|
| KATL | −0.010831 | [−0.017182,−0.005058] |
| KAUS | −0.012494 | [−0.018844,−0.005630] |
| KBOS | −0.001930 | [−0.004275,+0.000256] |
| KDEN | **+0.000132** | [−0.004310,+0.004440] |
| KLAX | −0.008267 | [−0.010810,−0.005663] |
| KMSY | −0.014051 | [−0.020599,−0.006973] |
| KPHX | −0.013411 | [−0.018894,−0.008065] |
| KSEA | **+0.001546** | [−0.001218,+0.004392] |

Nine adverse station-folds include KSEA4 **+0.011174°F**, KDEN1 **+0.005530°F**, KLAX1 **+0.004071°F**, KSEA3 **+0.002550°F**, KDEN3 **+0.001758°F**, KDEN2 **+0.001025°F**, KBOS3 +0.001224°F, KATL3 +0.000391°F and KSEA1 +0.000093°F. Neither aggregate KDEN nor KSEA improvement is established: station confidence intervals include both signs. Do not selectively remove their model corrections on these exposed outcomes.

Decision-band deltas under the existing physical gate: local 05:00–09:59 **−0.010122°F**, 10:00–13:59 **−0.013238°F**, 14:00–19:59 **−0.000897°F**, all descriptive and not a basis for changing the hour cutoff. Candidate Brier minus B at original 65/75/85/95°F thresholds: −0.00002008, −0.00004425, −0.00021550, −0.00008744. Original tail safety checks: p95 center absolute error **−0.016685°F** (improved), abs error >=5°F fraction **−0.00004689**, p99 per-decision CRPS **+0.002274°F** (slight worsening), each within its original bound. No market-bin settlement reliability inference.

## Saved evaluation and independent no-fit arithmetic check

`scored/scored_rows.csv.gz`, `metrics.json`, `manifest.json` contain the completed 28-fold result with source SHA, original frozen B identity, registration and scorer hashes, and every original key. The separate `audit_researcher5_hrrr_thermal_curvature_v1.py` verified all 42,657 saved CRPS distributions independently of fitting, source/registry hashes, station-date mean, seven-observed-date block CI and exact B fallback on 30,053 inactive rows. Original B location max discrepancy **2.203e−12°F**, original B CRPS max discrepancy **1.632e−12°F**; labels and scale match exactly. Saved candidate CRPS and paired delta arithmetic max discrepancy **0.0**. Audit verdict `NO_FIT_OUTPUT_AND_SOURCE_ID_AUDIT_PASS_NOT_INDEPENDENT_TRAINING`. Six synthetic source/scorer unit tests and syntax checks pass. This arithmetic audit is *not* fresh independent training, outcome or raw source receipt validation.

**Handoff:** #71 **REJECTED**, #68 **REJECTED**; do not open another site-specific heat/curve feature or activation search on this same full exposed 2026 benchmark merely because two negative attempts were near the −0.010°F cutoff. Focus Researcher 5 forward effort on genuinely independent source-certified accepted B+#51 forecast-path events and authoritative labels, for which #21/#11 currently expose zero real confirmation keys. The improved #64 native #21 cryptographic event/model ledger checker in separate clean branch `codex/researcher5-native-ledger-attest-v1` at `4cc68f9` is an engineering assurance layer, **not** a source receipt issuer, authoritatively recomputed raw→29 features, a new #51 training protocol, a scoring service or a prospective result. #47 retains durable journal/restart/delayed outcome/cohort ownership. Frozen operational C1+B unchanged and no verified trade profitability.
