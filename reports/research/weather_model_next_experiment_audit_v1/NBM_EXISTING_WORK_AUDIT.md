# NBM v4.1 existing-work audit

## Scope

This is an audit and repair recommendation for the already-collected NBM v4.1
panel. No source recollection and no new NBM model fit were run.

## Locked design facts

- Design: `reports/research/nbm_native_feature/RESEARCH_DESIGN.md`.
- Config SHA-256: `84882a46c356303a68c79de9b78acb0ca736d36c3342e981cf491ae2f90cb9f7`.
- Three stations: KATL, KDEN, KLAX.
- Scheduled dates: February 2023 through January 2024, three dates per month
  (`02, 05, 08, ... 28`), 120 scheduled dates.
- NBM regime: v4.1 only; v4.1 starts 2023-01-17 12Z and v4.2 begins 2024-05-15.
- Locked source record: deterministic `TMP:2 m above ground:XXX hour fcst:`;
  probabilistic/`ens std dev` records are forbidden.
- Locked target: NOAA/NCEI LCD daily maximum, not ACIS.
- Locked comparison: fixed screen `0.5 H + 0.5 G`, candidate
  `B + 0.25(N-B)`, and a 60-most-recent-eligible-date rolling Ridge with
  minimum 40 observations and alpha 1.

## Retained payload and recheck evidence

The latest retained attempt is
`data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/nbm-native-feature-v1/attempts/20260730T072608Z-nbm-native-feature-v1-1/results`.

- `nbm-native-feature-v1.merged.jsonl`: 8,643 rows, all status `ok`, 2,881
  rows per station.
- `noaa-native-comparators.terminal.jsonl`: 17,286 rows, 17,204 OK rows.
- Source recheck manifest: complete, no errors/conflicts, 19,394 checked
  unique URLs, 9,697 GRIB/IDX source pairs.
- NBM merge manifest: complete, 8,643 rows; merged SHA-256
  `a93c85337f525c8b43ca5836006deeac0eb3510a24d35953ef3a9dcbd686a001`.
- The retained rows include GRIB/IDX ETags, lengths, Last-Modified times,
  exact byte ranges/Content-Range, index record text, and payload hashes.

## Failure cause

The latest run status is `outcome=infrastructure_failure`,
`failed_stage=evaluation`, `process_status=1`. The evaluator raised:

`EvaluationError: source recheck inputs do not exactly match evaluation forecasts`

The failure occurs in `validate_source_recheck_manifest()` before
`assemble_rows()`, `walk_forward_ridge()`, or either scoring path. The
function compares the two manifest input identities (canonical absolute path
plus SHA-256) with the forecast identities loaded by the evaluator. The
recheck manifest points to the VM state paths, while the evaluation invocation
used different materialized result paths/identities. Therefore this is an
identity-binding failure, not evidence that the NBM values or labels are bad.

## Repair recommendation

1. Bind the evaluator and recheck manifest to the same immutable materialized
   forecast files, using canonical paths and the already-recorded SHA-256s.
2. Re-run the existing evaluator with the same config, station set, dates,
   source gates, target collector, and model specification.
3. Require the evaluator to reach `assemble_rows()` and emit exclusion counts,
   paired rows, metrics, and gate outcomes before interpreting skill.
4. If the identity repair exposes a genuine source mismatch, stop; do not
   recollect or silently substitute another product/version.

No NBM probabilistic MaxT/PMaxT, GFS MOS, LAMP, or NDFD result is present in
this audit. The locked deterministic collector does not retain those products.
