# Researcher 5 #68 — issued HRRR cloud/moisture future trajectory

**Final registered verdict: REJECT / NO_ADVANCE.** The new same-issued-cycle HRRR supplemental cloud-cover evolution and temperature-minus-dewpoint drying paths improve retrospective weather CRPS but miss the unchanged **−0.010°F** minimum practical gain. Do not weaken the threshold, activate only chosen stations, fit alternative cloud/humidity interactions after observing these folds, or deploy. Frozen operational C1+B and original #51 historical development artifacts remain unchanged. No real source-certified future event or authoritative outcome has been observed.

## Frozen scientific and training protocol

Registry `experiments/registry/researcher5_hrrr_cloud_moist_path_v1.json` SHA-256 **`10a02c0189fa319ff2b0043d1e31dd9ad5befb564105fb412850c3d1dc65259c`**, committed/pushed at **`5920b82`** before any candidate fit or test outcome access. Source-only script was fixed and committed at `6d39594` before building the label-free sidecar; pre-score candidate scorer and seven synthetic tests were committed/pushed at **`482a1a1`**, before the single development score. A second different hourly-temperature-curvature hypothesis #71 was also independently preregistered at **`3f29489` before #68 outcomes**, not chosen from this score.

The fixed four-basis station/fold ridge head uses only the ORIGINAL B **out-of-training calibration** label errors, equal per-distinct-date weights, no intercept, α=25; applies only to original #51 physically anticipated daytime heating gate (original four A forecast path, peak lead 60–480 min and 3h range >=1°F, local civil 07:00–15:00). Predictors `[1, (last cloud−first cloud)/100, (mean cloud−first cloud)/100, Δ(T−dewpoint)/10]` are fixed/clipped and derived from HRRR_supp *issued forecasts* with the SAME exact selected HRRR 2m forecast cycle as original frozen B, using the next three forecast-valid hours. Add `0.5*clip(Xβ,−2,2)°F` to original frozen B location with original max-so-far floor; keep original B logistic scale and all 40–110°F survival probabilities unchanged except center. Unavailable source, mismatched cycles, cloud quality, short forecast path, non-daytime/physical heating gate => **exact B**. One candidate, one original 28-fold score, no station/time tuning.

This new source family differs from #51's coarse HRRR temperature peak/path descriptors, #56 signed global-model-displacement interaction, #63 probability mixture, #64 calibration reliability switch, Researcher 6 B-only prequential residual/tail work, Researcher 4 width, Researcher 2 observed lag-memory/GOES cloud, and Researcher 7 center+width composition. Motivation from HRRR bias verification: cloud erosion, diurnal error, humidity and near-surface temperatures ([Dowell et al. 2022](https://journals.ametsoc.org/view/journals/wefo/37/8/WAF-D-21-0130.1.xml), [Patel et al. 2021](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1029/2021GL095101), [He et al. 2023](https://doi.org/10.1175/JAMC-D-23-0003.1)). External sources provided rationale, not additional weather input.

## Complete original frozen B benchmark

| Statistic | Result |
|---|---:|
| Frozen B equal-station/date weather CRPS | **0.913720244°F** |
| #68 candidate | **0.904740360°F** |
| Paired candidate − B | **−0.008979884°F (−0.98%)** |
| Registered station/date 3,000-bootstrap 95% CI | **[−0.011148654, −0.006894345]°F** |
| Seven-consecutive-observed-date block 3,000-bootstrap 95% CI | **[−0.012040940, −0.006292837]°F** |
| Stations with point gains | **6/8** (required >=6) |
| Test keys / frozen folds / station-dates | **42,657 / 28 / 814**, exact |
| Head-active / exact B fallback | **16,852 / 25,805** (39.51% / 60.49%) |
| Regressing station-folds | **9/28** |
| Original station-safety, tail-safety | PASS |
| **Practical minimum −0.010°F** | **FAIL; mandatory REJECT/NO_ADVANCE** |

The pre-score source proof confirmed exact source hashes for **62,472/62,472** original B calibration/test physical keys, including same issued HRRR cycle and original B HRRR future maximum. New supplemental cloud/dewpoint paths were source-complete on all 62,472 keys, including all **55,673** original B-calibration/test keys needed to fit and score; selected HRRR and HRRR_supp cycles agree under the original forecast-issued historical assumed-availability policy. For B itself, all 28 original ridge models' **42,657** test locations match frozen B to max 2.203e−12°F, CRPS max 1.632e−12°F, labels/scale exactly. The same original 29 features, accepted +30min LAV and scale/floor are preserved.

## Station/fold, calibration and tails

| Station | Candidate − B CRPS (°F) | Station/date 95% CI (°F) |
|---|---:|---:|
| KATL | −0.013438 | [−0.021229,−0.006325] |
| KAUS | −0.016935 | [−0.025125,−0.008112] |
| KBOS | −0.001963 | [−0.004260,+0.000215] |
| KDEN | **+0.000339** | [−0.004788,+0.005080] |
| KLAX | −0.010753 | [−0.013951,−0.007471] |
| KMSY | −0.017587 | [−0.026135,−0.008378] |
| KPHX | −0.014396 | [−0.020363,−0.008496] |
| KSEA | **+0.002894** | [−0.000507,+0.006474] |

Nine folds regress, notably KSEA4 **+0.017208°F**, KDEN1 **+0.009014°F**, KLAX1 **+0.004634°F**, KSEA3 **+0.003613°F**; others are small. Both KDEN and KSEA aggregate regressions remain materially relevant, though registered station safety passes because their CIs include zero and point deltas are <+0.020°F. Do not turn them off based on held-out outcomes. Time-band deltas are 05–09 **−0.011293°F**, 10–13 **−0.016874°F**, 14–19 **−0.001199°F**; this reflects the fixed daytime gate, not an independently supported new cutoff. Fixed-threshold 65/75/85/95°F Brier improves slightly relative to B. Tail safeguards pass: p95 absolute center error **−0.022589°F**, fraction abs error >=5°F **−0.00007033**, p99 per-decision CRPS **+0.028503°F** (slightly worse). All remain exposed-data descriptive.

## Source and reproducibility integrity

`lineage/HRRR_SUPP_ISSUED_PATH.csv.gz` SHA-256 `dfdbf5efabb82583d2f39b639c7e04d170526841004e8dcb6c433d973a8fd4f6`; its manifest SHA-256 `a3f9152609bd150d6983baef47dced9ec7d2ce84b7af097bdd41f1f2199dc90e`. No-label extractor and station/month canonical source hashes are recorded in that manifest. Original Stage1 SHA `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`, original independent A/B same-HRRR-cycle proof SHA `f265ae3c227d9a2cd4e56bbb7c796a13cd83865f2f7ad5c92e7da380825ec420`, original B prediction SHA `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.

`scored/manifest.json` binds original frozen B parity, registry, prescore scorer code and all candidate result hashes. **The only completed development evaluation was not rerun.** The scorer finished all 28 test folds and wrote `scored_rows.csv.gz`, `metrics.json`, and `manifest.json`, then its *final diagnostic print statement* raised `KeyError: 'A_test_gate_fraction'` because that old key had been renamed for the supplemental head. This is an **after-artifact terminal reporting defect**, not a change to fitted coefficients, candidate outputs, original B benchmark or gates. The original scorer code SHA remains exact and untouched in the manifest. All 42,657 candidate survival/CRPS rows were verified instead by separate no-fit `audit_researcher5_hrrr_cloud_moist_v1.py`: maximum candidate CRPS arithmetic discrepancy **0.0**, exact original B fallback on 25,805 rows, source/hash/registration identities PASS, and the separate 7-observed-date bootstrap reproduced. Seven prescore synthetic tests passed. These are not independent source-receipt or model-training audits.

The original Stage1 issue+configured-delay timestamps are **assumed**—not actual collector first receipt, parser/feature ready, original raw→29/supp feature derivation, or exact authoritative NWS CLI/TWC settlement. Historical outcome values are ACIS daily-high proxy, the frozen `max_temp_so_far_f` location floor is not a mathematically established final-settlement lower bound, and no genuine prospective B+A+supp or authoritative outcome is currently available. No download, source collection, live order or market economics claim occurred.

**Decision:** #68 rejected, preserve all artifacts without repair-driven model reruns. #51's original −0.015949°F development gain remains stronger and eligible only for independent future confirmation, not promotion. #71 hourly HRRR temperature curvature was registered **before** #68's result and may be tested as a separate hypothesis without altering #68 or using these exposed outcomes for gate/formula selection. Operational frozen C1+B remains unchanged.
