# Kalshi Calendar Coverage Expansion V1 — Handoff

## Branch and scope

- Branch: `codex/kalshi-calendar-coverage-expansion-v1`
- Isolated worktree: `.worktrees/kalshi-calendar-coverage-expansion-v1`
- Base: `a23c989010ebefb68f80a57722b39c015251ee42` (`origin/main` at branch creation)
- Scope: market-data identity, normalization, causal quote availability, settlement provenance, and collection feasibility only. No model fitting or outcome-driven feature/inclusion tuning.
- User clarification incorporated: there is no larger hidden Kalshi archive. The recovered 19-series archive is the complete historical project archive for this audit.

## Checkpoints

The branch intentionally separates inventory, implementation, hardening and final results:

- `708cda8` — initial source-inventory checkpoint before transformation.
- `9372dbb` — deterministic normalizer implementation.
- `233e62e` — vectorized causal/forward quote matching.
- `33a7e0f` — vectorized duplicate/conflict audit.
- `d0cc6de` — full-day causal decision surface plus labeled legacy slice.
- `3dbd69f` — resumable gap-only collector.
- `5be5fbe` — collector runtime/live-source hardening.
- `4d8e235` — exact causal-age / first-later forward-delay persistence.

All checkpoints above were pushed to `origin` before the final immutable-results commit.

## Reproduction commands

Full deterministic normalization/audit:

```text
python scripts/research/kalshi_calendar_coverage_expansion_v1.py --output-dir .local_kalshi_normalized
```

Bounded real-source smoke test:

```text
python scripts/research/collect_missing_kalshi_weather_candles_v1.py --target KXHIGHLAX:2026-07-04 --target KXHIGHLAX:2026-08-01 --target KXHIGHTDC:2026-02-08 --output-dir .local_kalshi_smoke_final --receipt reports/research/kalshi_calendar_coverage_expansion_v1/LIVE_SOURCE_SMOKE_TEST.json --window-start-local 12:00 --window-minutes 240 --chunk-minutes 240 --timeout 20 --retries 5 --delay 0.4
```

Focused validation:

```text
python -m pytest -q tests/test_kalshi_calendar_coverage_expansion_v1.py tests/test_collect_missing_kalshi_weather_candles_v1.py tests/test_kalshi_integer_bracket_mapping.py
python -m py_compile scripts/research/kalshi_calendar_coverage_expansion_v1.py scripts/research/collect_missing_kalshi_weather_candles_v1.py
```

## Frozen findings

- Raw archive: 14,847,431 rows, 19 series, 3,156 station-dates, 184 dates (2026-01-01 through 2026-07-03).
- Six-contract completeness: 3,156 / 3,156 station-dates.
- Settlement-evaluable subset: 3,126 station-dates, 182 dates (through 2026-07-01).
- Excluded from evaluable surface: 30 station-dates: 26 unresolved July 2-3 rows plus four malformed multi-winner result events.
- Exact duplicate rows: 254,466. Conflicting quote records: 0. Contract-definition conflicts: 0.
- Full-day settlement-evaluable causal coverage at <=15 minute maximum per-contract age: 187,740 / 300,096 decision buckets (62.6%). <=30m: 218,827 (72.9%); <=60m: 248,245 (82.7%).
- Legacy 05:00-19:00 evaluable coverage at <=15m: 126,059 / 178,182 (70.7%).
- Forward matching is diagnostic only and retains exact first-later delays in the ignored, hash-bound decision-detail Parquet.
- Power: prior calendar-date-blocked planning sensitivity puts central 182-date MDE at about 12.2% relative RPS. Treat this dataset as suitable for large effects, not dependable confirmation of modest single-digit effects.

## Determinism validation

The completed audit was run twice from the same source archive and implementation. A pre-second-pass register covered **27 generated artifacts**: 19 normalized series Parquets, the exact decision-bucket detail Parquet, and seven generated audit/coverage products. The second pass reproduced all 27 SHA-256 values exactly (`27/27`, zero differences). This validates byte-level idempotence for the materialized artifacts on this environment.

## Bulk artifacts intentionally outside Git

The 19 normalized Parquet partitions total 111,789,088 bytes and remain under `.local_kalshi_normalized/`, ignored by Git. The exact decision-bucket match artifact is `.local_kalshi_normalized/decision_bucket_match_detail.parquet`, 302,976 rows, 815,053 bytes, SHA-256 `4ad394152ff746a855ec5d3b14ac0505ae69d90fc97b4991423ca6c87988e100`. `NORMALIZED_DATASET_MANIFEST.json` binds every bulk artifact to its source hashes and local path.

No GCS upload was performed because this run did not have explicit authorization for a new large-artifact destination. The existing project-approved cloud material was inventoried read-only.

## Collection handoff

The public API can still supply missing **post-archive** history. The live cutoff receipt reports `market_settled_ts=2026-07-14T00:00:00Z`. Pre-cutoff settled events such as KLAX July 4 are served by the historical market/candle endpoints; later finalized events such as KLAX August 1 are served by standard market enumeration plus the series candle endpoint. The collector automatically tries the relevant public read paths, records raw responses/hashes, and is resumable.

Do not backfill a missing minute with the next candle. A successful empty response remains an explicit absence. A target absent from both market enumerators fails closed. KDCA 2026-02-08 demonstrated that terminal case in the smoke test; February 9-10 remain unprobed.

## Merge-ready documentation text

Suggested future project-status text (not applied on this branch):

> Kalshi historical market coverage is now identity-audited. The recovered 19-series one-minute archive contains 3,156 raw station-dates on 184 calendar dates; the prior 3,126/182 figure is the settlement-evaluable subset after excluding 30 unresolved/malformed outcomes, not evidence of a missing larger archive. All raw station-dates have coherent six-contract ladders; duplicate quote rows are exact duplicates with no conflicting quote keys. Causal market state is defined contract-by-contract using only quotes at or before each decision timestamp, with forward first-later matches retained only as diagnostics. A resumable public-API collector is available for demonstrably missing post-archive dates.

Suggested future research-index text (not applied on this branch):

> `kalshi_calendar_coverage_expansion_v1`: complete existing Kalshi one-minute source inventory, deterministic normalized-manifest binding, station/date and local-time quote-age coverage, exact duplicate/conflict audit, strict causal-vs-forward matching separation, and bounded live recovery receipt. No model scoring.
