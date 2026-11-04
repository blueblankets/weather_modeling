# Source Register

This experiment uses only existing, locally committed or frozen data. No new weather, market, or outcome data are requested or collected.

| Input | Identity | Purpose |
|---|---|---|
| #53 OOF predictions | Commit `ac17457c97db5069acb16c74c2d8aba00fff6a4a`; `reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz`; 7,453,726 bytes; SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`; 42,657 rows | Frozen center, scale, labels, exact decision keys, and unmodified distribution comparator |
| Fixed-LST Stage-1 panel manifest | `data/processed/full_history_causal_training_panel_v1/PANEL_MANIFEST.json`; SHA-256 `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325` | Binds all eight station archives and the 768 panel partitions; scorer verifies every used Feb–Jun 2026 training-view partition against this manifest |
| Observation-quality rule | `configs/intraday_observation_feature_qc_v1.json`; SHA-256 `d0361fd4e529a56b317b27ef576415c800d691ca997ef268b0d14a98302e35fb` | Decision-time causal isolated-spike confirmation policy |
| Observation-selection implementation | `scripts/research/build_intraday_probability_panel_v2.py`; SHA-256 `b35e373e38a290ee4fa9786090e2dd118ff68c9c24dca75aa72720edffbcae90` | Reuses the frozen source parser and quality-policy implementation |
| Corrected market benchmark | Commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`; `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`; 16,518,194 bytes; SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`; 31,412 rows | Frozen six-bracket ACIS-proxy outcomes, corrected C1 vectors, and historical normalized midpoint vectors |

## Prepared station observation archives

All paths are under `data/processed/full_history_causal_training_panel_v1/prepared/<STATION>/observation_records.csv.gz`. Exact identities are independently fixed here and repeated in the scorer.

| Station | Bytes | SHA-256 |
|---|---:|---|
| KATL | 31,742,826 | `3f07cc4aae7bb6d6091866c4cb69f50fad47e1bc9a6db2ef061d67e896f52836` |
| KAUS | 29,227,724 | `80af205ca7785bc7449f3b37ad79e49ea1e631618a4a026a6837e2fa3b080be1` |
| KBOS | 32,253,383 | `0f43772f6a9995e065dde9d24cbc34bf8862888b433957a61b031feed8608ba3` |
| KDEN | 31,875,877 | `3d39906e9fce48443853e90b3853de95ce92da556fa3139a6877fc3fbdd33ea3` |
| KLAX | 30,785,291 | `5320994d6dc2b3e12cca02c001883e12ae10d4736db418ae338ea9bf67126cc2` |
| KMSY | 32,074,546 | `adc6ad97bfe1b886b98617f98ab62abeff5330d51bdff76d2eb7c0b6879f432f` |
| KPHX | 31,457,865 | `910ea199583cdf45c14f80d49aa3f5e62aeb00014cf374d0cd0d17d02c07ba44` |
| KSEA | 31,785,439 | `0c05494d5477dffffb847e2353488ee3361352ce86274c721ec6bb88e590d0d9` |

## Label-free age preflight

Before preregistration scoring, the candidate keys were joined to only the frozen Stage-1 keys and `current_temp_f`, then observation ages were reconstructed from the exact station archives with the frozen 15-minute assumed availability and causal QC policy. No candidate labels, benchmark probabilities, or outcomes were used.

| Station | Candidate keys | Exact current-temperature matches | Missing current temperature |
|---|---:|---:|---:|
| KATL | 4,966 | 4,966 | 0 |
| KAUS | 3,067 | 3,067 | 0 |
| KBOS | 6,077 | 6,077 | 0 |
| KDEN | 6,485 | 6,485 | 0 |
| KLAX | 6,835 | 6,181 | 654 |
| KMSY | 4,577 | 4,577 | 0 |
| KPHX | 4,325 | 4,325 | 0 |
| KSEA | 6,325 | 6,325 | 0 |
| **Total** | **42,657** | **42,003** | **654** |

The selected values reproduce every nonmissing stored `current_temp_f` exactly at the frozen keys. Missing ages fall back to the base #53 forecast. This preflight is feature-source validation only and is not a performance score.
