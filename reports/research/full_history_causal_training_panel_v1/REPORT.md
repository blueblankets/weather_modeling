# Full-History Causal Training Panel V1

## Stage 1 source/coverage checkpoint

This report is a Stage 1 checkpoint only. Model fitting, history-window selection,
and feature ablation remain blocked until the full causal-panel acceptance gate
passes. Kalshi prices and payouts are not inputs to this work.

### Scope and authority

- Branch base: `origin/main` at `a23c989010ebefb68f80a57722b39c015251ee42`.
- Full-history surface: July 2018 through June 2026, 20 standardized forecast / ACIS stations.
- Current corrected C1 settlement-window surface: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.
- Corrected settlement windows use fixed Local Standard Time. Decision timestamps remain local civil time.
- Historical forecast, LAV, and observation availability are assumption-qualified by their frozen publication-delay policies; the archives do not provide certified historical first-receipt timestamps.
- ACIS daily maximum is a weather-training outcome proxy and is not asserted to be authoritative Kalshi settlement.

`SOURCE_COVERAGE.json` contains the full 1,920-row station-month matrix and exact source-evidence hashes.

### Forecast archive

The frozen V6 completion evidence passes for July 2018 through June 2026:

- 15,568 exact-generation objects;
- 3,336,015,348 verified bytes;
- checkpoint SHA-256 `f705931e22c4b44d8424d455821467722b5b89a373dd9c5fa2285822fb7321d9`;
- local exact-generation receipt SHA-256 `a117342f624415c9e58f4f2413dc28efdb1054a224587c8e46c2c25972550636`.

After targeted recovery, 66 explicit source-cycle gaps remain: 18 GEFS, 24 HRRR temperature, and 24 HRRR supplemental. GFS has no remaining terminal source-cycle gaps. These gaps remain explicit rather than imputed. The affected months are:

- GEFS: 2018-10, 2018-12, 2019-02, 2019-08, 2020-01, 2020-09, 2021-02.
- HRRR / HRRR supplemental: 2018-07, 2018-08, 2018-09, 2018-12, 2019-03, 2020-03, 2020-11, 2020-12, 2022-02.

### Intraday observations

The frozen NCEI coverage audit previously content-hash verified 5,532 accepted station/product/month objects (1,685,448,133 stored bytes) out of 5,760 expected keys. It records 228 explicit gaps and no silent station/month substitution. The accepted terminal-ledger SHA-256 is `c386333415bba77472960e45b8d70742adc8221f094e83129d2ac7caf0e9a85c`.

The original archive bound by that ledger is preserved locally under the historical Google Cloud download in `data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/attempts/20260729T085914Z-intraday-data-foundation-v1-1/results/data/ncei_asos`. Its terminal ledger re-hashes to the exact accepted `c386...` identity. The Stage-1 source audit therefore has the original byte-identical observation lineage available locally; no relaxed provenance rule is required. Current NCEI upstream drift remains a diagnostic about re-downloadability, not a loss of the accepted source bytes.

For the eight corrected C1 stations, Page-2 one-minute temperature and the five-minute fallback are both unavailable in nine station-month blocks:

- KATL: 2025-05, 2025-06;
- KDEN: 2019-06, 2019-07, 2025-05;
- KMSY: 2025-06, 2025-07, 2025-08;
- KSEA: 2025-06.

KSEA Page-2 2021-11 is invalid in the frozen audit, but the five-minute source remains available there. Page-1 gaps do not repair temperature coverage because Page-1 is not the temperature source used by the C1 reconstruction.

### LAV

The independently collected LAV archive passes its production validation:

- 2,304 / 2,304 planned hourly `HH30Z` objects accepted;
- 25,317,451,620 raw source bytes;
- full-source plan canonical SHA-256 `b1e939b5328046daebf505a59b059c209b633d2696b8a6df02eef5d81de1290f`;
- serialized plan SHA-256 `fb2923f52316be7bfc7b1c694f636ac65ce0780dbdcd4c9a85182e7a8045217e`;
- 574 explicit missing model-date/object pairs, 20 explicit temperature-missing cells, and 8 retained source anomalies.

The source archive is complete with those explicit source-semantic gaps, but historical publication receipt is not certified. Current C1 semantics use the predeclared +30-minute primary delay assumption, with +45 / +60-minute sensitivity checks.

### Daily outcomes

The ACIS full-history manifest passes with 58,440 expected station-dates, 58,424 valid outcomes, and 16 explicit missing outcomes. A direct read of the local immutable station CSVs reconstructs the same 16 missing dates exactly. No label is imputed, and labels are outcome-only.

### Current Stage 1 gate

The source/coverage inventory now has no missing-local-archive blocker: the forecast archive, preserved NCEI source bytes, ACIS outcomes, and LAV archive are all locally reachable under their frozen identities. Model scoring nevertheless remains prohibited until the materializer itself passes exact corrected-C1 overlap reconstruction, causal cutoff tests, fixed-LST/DST cases, resumability/corruption checks, a real-object smoke test, and an independent direct-source audit.

No Stage 2 or Stage 3 result is claimed in this checkpoint.
