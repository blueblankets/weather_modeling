# LAV collection root metadata cross-check

Observed: **2026-10-30 16:29 UTC**. Scope: read-only filesystem metadata check of the existing `.additional-forecast-collector/data/external/additional_forecast_collection_v1/lamp_lav` root. No files were changed.

| Directory | Files | Bytes |
|---|---:|---:|
| `source/` | 2,304 | 25,317,451,620 |
| `extracted_v2/` | 2,304 | 60,198,036 |
| `extracted/` (legacy) | 311 | 7,191,558 |
| `quarantine/` | 15 | 112,752,465 |

The source and schema-v2 counts and byte totals match the committed production validation artifact on `codex/additional-forecast-collector-v1` at `92973ba`. That artifact SHA-256 is `BD74172E93B2A84EA928602D85AB02A5D9A4D1513F66B313811C7CB228A65276`; it records strict-verifier PASS for 2,304 active objects and no missing, invalid, or temporary-part files.

This cross-check independently confirms current file counts and sizes only; it does not recompute every content hash, reparse each extracted row, or establish historical first-publication times. The collector manifest continues to report `availability_certified=false`. The archive is not a point-in-time or market-edge result.
