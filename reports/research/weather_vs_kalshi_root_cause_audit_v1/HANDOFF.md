# Handoff — weather-versus-Kalshi root-cause audit V1

## Scope and branch

- Branch: `codex/weather-vs-kalshi-root-cause-audit-v1`
- Base benchmark commit: `4d4e985`
- Worktree: `.weather-vs-kalshi-root-cause-audit-v1`
- Verdict: `BENCHMARK_DEFECT_FOUND`
- Narrow repair: weather-to-contract mapping only; no production model code was
  changed.

## Frozen population and primary inputs

The exact population is the 31,412 lag-30 V2 rows with
`primary_15m_eligible=1`, representing 840 station-dates and eight stations.

| Input | Bytes | SHA-256 |
|---|---:|---|
| `lav_vs_kalshi_benchmark_v2/paired_scores_v2.csv.gz` | 63,686,127 | `5577a4760ce455f42a2bcd4344449febbe46e53b0465ce910e707b59885c9b88` |
| `lav_native_feature_integration_v1/predictions.csv.gz` | 10,438,405 | `d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053` |
| `lav_native_feature_integration_v1/features.csv.gz` | 4,700,081 | `64e516bd3c8b794c063755e60c59f64012e6957397cb92af171fde49d6f4d9ad` |
| `lav_native_feature_integration_v1/folds.json` | 457,313 | `481c90fac908dec40313777d9b0b47c207bb1c968b268179637ef9aed9e9ddb3` |

The eight raw recovered candle hashes and eight corrected fixed-LST training
view hashes are recorded in `BENCHMARK_AUDIT.json` and `DECOMPOSITION.json`.
Training views resolve under the sibling `.settlement-window-alignment`
worktree and are checked against the frozen location config before fitting.
`all_weather_data.zip` is excluded as a duplicate container.

## Commands

From the audit worktree, using the project virtual environment:

```powershell
& '..\.venv\Scripts\python.exe' -m pytest tests\test_weather_vs_kalshi_root_cause_audit_v1.py tests\test_benchmark_lav_vs_kalshi_v2.py -q
& '..\.venv\Scripts\python.exe' scripts\research\weather_vs_kalshi_root_cause_audit_v1.py --repo .
& '..\.venv\Scripts\python.exe' scripts\research\audit_weather_vs_kalshi_root_cause_v1.py --repo .
```

Observed focused result: `11 passed`. The primary script emitted
`PASS_AFTER_NARROW_MAPPING_REPAIR`; the independent script emitted `PASS` on
31,412 rows.

## Results

- Legacy shifted C1 RPS: `0.0959237`.
- Corrected C1 RPS: `0.0882038`.
- Market RPS: `0.0565396`.
- Corrected gap: `0.0316643`, 95% interval `[0.0278736, 0.0356032]`.
- Mapping repair removes 19.6% of the original gap.
- Oracle-center/fixed-scale recovery: 165.2%.
- Fixed-center/oracle-scale recovery: 89.5%.
- Joint-oracle recovery: 211.6%.
- OOF empirical-residual recovery: 2.3%, interval crosses zero.
- OOF conditional-scale recovery: 4.3%.
- Late-day center and scale oracle recoveries: 58.7% and 65.1%; joint 100.5%.
- Kalshi exceeds the C1 fixed-head winning-bracket ceiling on 41.1% of all rows
  and 48.6% of interior-winner rows.

## Output identities at audited result checkpoint

| Artifact | SHA-256 |
|---|---|
| `BENCHMARK_AUDIT.json` | `50eea77e99dd050d96c573c2f0e107d30b9de83a1ffe73200d8444b8fa96f3b6` |
| `DECOMPOSITION.json` | `9ebbf389d0e4887dfd310cf97f561fc91072e19735187d6b2a5ed88673ea6a29` |
| `SCALE_AUDIT.json` | `9ccf23e4b0917a42a0ce1a3c6923a5c4f803ce6890f7f47f148765b0b437decb` |
| `decomposition_rows.csv.gz` | `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77` |
| `FINAL_AUDIT.json` after final-candle sensitivity | `5fa7a4a20ca7a7451ba5187bb76cbc23dd7261b2d3ca70ecf9798cf4d003c555` |

## Commit ledger

| Commit | Checkpoint |
|---|---|
| `1879d4eadfdc2dc69152d2c986c19594c9f71349` | frozen research brief, sources, manifest, and protocol |
| `512c03d69e9a94894adcb7dfb3a7116e600b20f5` | pre-score conditional-scale calibration binding |
| `97dfbfccf00c3ab823d2f8ac8a259fea6b7eb746` | deterministic decomposition and focused tests |
| `d687065dc4a202388c9dedbd0d71cbe908aa2697` | hash-bound generated training-view resolution |
| `0e2ad4b487eeff8d2c1eaf28b9bb555dd254af5f` | strengthened timestamp, contract, isolation, and diagnostic evidence |
| `488f5e7f659a839a9dff00ae8e1d92ce44128b87` | decomposition artifacts and independent reviewer |
| `eb8b6fb36bd0abcb7970bfe3e5c5258f979d1110` | final report, handoff, independent final-candle sensitivity, and living-document updates |

The final ledger-only synchronization commit follows this table and is
identifiable as the branch head; a commit cannot contain its own Git hash.

## Limitations and unresolved questions

- Oracle center and scale arms use the outcome and are noncausal, interacting
  upper bounds. Their recovery fractions are not additive.
- The empirical and conditional-scale diagnostics use only frozen weather/LAV
  inputs, but they do not exhaust every possible distributional representation.
  This audit deliberately does not turn that fact into a new modeling proposal.
- Eight contract selections, affecting six rows, occur at the last raw candle
  and lack a later-candle witness. All are on the event local date, none is
  after the final raw record, and excluding the six rows leaves the gap at
  `0.0316633`.
- Historical LAV first-receipt timing remains assumed, not certified.
- Candle BBO midpoints do not establish depth, queue position, fees, slippage,
  fills, profitability, or market inefficiency.
- The audit can prove that current observation/state inputs cannot affect C1
  uncertainty. It cannot identify which private/public information caused each
  market update.
