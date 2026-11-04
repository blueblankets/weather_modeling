# Source register

| Input | Identity | Use and timing limits |
|---|---|---|
| Frozen R7 #53 predictions | `.worktrees/researcher7-prequential-width-v1/reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz`; source commit `ac17457c97db5069acb16c74c2d8aba00fff6a4a`; SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`; 42,657 unique keys | Supplies frozen OOF keys, station folds, local time, baseline center/scale, and composite survival distribution. Test-label and saved-CRPS columns are opened only after the candidate file is frozen. This artifact is an exposed development comparator, not a fresh holdout. |
| Full-history Stage-1 causal training panel | `data/processed/full_history_causal_training_panel_v1/`; manifest SHA-256 `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`; 768 partitions and 1,332,318 rows | Supplies point-in-time maximum, remaining-high consensus, historical daily-high label, event date, and decision time. All partition sizes and hashes are frozen in `PREFLIGHT.json`; read inventory SHA-256 `74167d3b8a79eb71fa22374cd671ea8d8370a669a2d3e5398c58133b656773be`. Historical labels are used as analog residuals only after the event-date embargo. The panel's archive does not certify label publication times. |
| Frozen C1+B input schema | `reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json`; SHA-256 `b856bd4b2471bc9a563bee04567d1cefb8b43a9d9204953a8791dc3812c4ec8c` | Provides canonical station time zones for conversion of UTC decision times into civil-local slots. |
| Input-only preflight | `reports/research/researcher2_remaining_maximum_analog_v1/PREFLIGHT.json`; 198,027 bytes; SHA-256 `d92c23b56d0943c8b88d2d396a4043d641276cf16649d96975c8bc51233bed17` | Checks exact key coverage, local-slot agreement, feature completeness, panel identity and partition hashes without loading outcomes or market-price fields. |

## Frozen evaluation population

The baseline has 42,657 unique `(station, event_local_date, decision_time_utc)` keys, 814 station-dates, all eight stations, and 28 station-fold groups. The panel contains one million-plus point-in-time rows; the feature-only preflight found complete maximum and consensus features on every baseline key and more than 50 pre-embargo feature analogs for each. Final support is re-counted after requiring finite historical labels and one row per station-date.

## Causal interpretation and prohibited claims

Forecast-time feature availability is inherited from the frozen Stage-1 panel contract; this experiment does not independently verify the source receipt time of the consensus forecast. The strict event-date embargo is the frozen historical-label availability assumption, not proof of archive publication timing. The target is an ACIS proxy and may differ from Kalshi's station-specific settlement observation. No Kalshi prices, market outcomes, executable quotes, costs, or fill assumptions are read by this experiment. No external data is acquired.
