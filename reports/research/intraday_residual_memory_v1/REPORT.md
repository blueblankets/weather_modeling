# Causal lagged residual memory — sample gate report

Board task: #49 (`intraday_residual_memory_v1`)  
Owner: Researcher 2  
Branch: `codex/intraday-residual-memory-v1`  
Protocol commit: `6b1c867`  
Evaluator commit: `b49f4f9`  
Frozen-parent path correction: `40505eb`

## Result

The no-fit audit stopped at the predeclared sample gate. The frozen B out-of-fold panel has 42,657 test decisions across 28 station-folds and eight stations, with exact key parity to the canonical Stage-1 test rows. The four-lag feature requires finite current HRRR and GFS residuals plus four exact prior 15-minute residual values for both models on the same station and event date. **Zero** test decisions met that requirement (0.0% coverage), and every local-time bucket from 05:00 to 19:00 had zero eligible test rows. The required minimum was 2,000 decisions and 25 station-dates per station.

No candidate model was fitted or scored. The calibration split also had zero eligible rows in every fold, so there was no valid way to estimate the candidate from this panel. The residual-memory hypothesis is therefore **unevaluated**, not shown to improve or worsen forecast skill. The lag window or eligibility rule was not changed after seeing the coverage result.

## Input and integrity checks

All registered input hashes passed. The Stage-1 manifest is pinned to `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`; the B sidecar to `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375`; frozen B OOF predictions to `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`; and the authoritative B folds to `e3ba376ecdf1ea6fc2fda33615511d61c257c917e942af6ef15deaeabed968ee`. The B scored manifest hash is `b651294a6e1419d5ab540318df4844b778a8b08d30d9e3d0c32178ddcf9fd292`.

The five frozen C1 baseline artifacts are read from their exact hash-matching copies in the existing full-history worktree. The local copies differ in byte count and were not used. This resolved a path-copy mismatch without changing any artifact contents.

The audited eligible test counts were zero at each station:

| Station | OOF test decisions | Eligible lag-history decisions |
|---|---:|---:|
| KATL | 4,966 | 0 |
| KAUS | 3,067 | 0 |
| KBOS | 6,077 | 0 |
| KDEN | 6,485 | 0 |
| KLAX | 6,835 | 0 |
| KMSY | 4,577 | 0 |
| KPHX | 4,325 | 0 |
| KSEA | 6,325 | 0 |
| **Total** | **42,657** | **0** |

The complete machine-readable audit is `PREFLIGHT.json`; its status is `STOP_SAMPLE_GATE_NO_MODEL_FIT`. No network, downloads, collectors, or market data were used.

## Research consequence

Close this registered candidate as a coverage no-go for the frozen exposed OOF period. A future experiment should use a feature family with test and calibration coverage in the existing panel and must have its own predeclaration. This result changes no project default, production model, or market-edge claim.\n