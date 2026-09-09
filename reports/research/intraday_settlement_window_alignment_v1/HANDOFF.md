# Settlement-window repair handoff

Status: production repair and corrected eight-station base/model evaluations are
complete and audited. Full NBM and residual-innovation V2 evaluations remain
source-coverage NO-GO; the completed available-source diagnostics do not close
those gaps. One legacy fixture test fails at both base and repaired code.

Worktree: `.settlement-window-alignment`; branch `codex/settlement-window-alignment-v1`.
Base: `9001c3accdb3a83b9beff04f779f7f88e0caf635`.
The original checkout is read-only evidence and contains unrelated worker changes.
Do not copy these edits over it, reset it, or overwrite earlier frozen outputs.

Read `REPORT.md` for the results and limitations, `CONSUMERS.md` for migration
scope, `FINAL_ACCEPTANCE.json` for validation, and `ARTIFACTS.json` for exact output
paths, byte counts, row counts, hashes and code/config bindings.

## Corrected parent dependency

Use `corrected_panels/INDEX.json`, not the old V5 QC index. Corrected data live at
`data/processed/intraday_settlement_window_alignment_v1/STATION/panel.csv.gz` and
`training_view.csv.gz`. Bulk panel files remain local/ignored; the report manifests
and model artifacts are committed. This checkout and its read-only source mirror
are required to reproduce the local build. Moving to another machine requires
copying the identity-bound source/data artifacts; a Git clone alone is insufficient.

Retain fixed LST membership, civil decision time, source cycles, availability
gates, labels, QC, fold dates, fit grids, station/date weighting and test keys.
Every new corrected config must bind the rules path and SHA explicitly. Frozen
configs without `settlement_window` intentionally preserve civil reproduction.
Do not change ACIS daily values or claim an absorbing floor.

## Existing deterministic commands

Run from this worktree with `../.venv/Scripts/python.exe`:

- `scripts/research/verify_settlement_window_diagnostic_v1.py`: independently
  verifies original source identities, source-LST dates and diagnostic counts.
- `scripts/research/rebuild_settlement_window_panels_v1.py`: resumes accepted
  station receipts; do not force overwrite prior accepted data.
- `scripts/research/rerun_settlement_window_v5_v1.py prepare location` then
  `run location`; similarly `prepare width` and `run width`. Completed manifests
  deliberately prevent a second fit in the same output version.
- Existing independent V5 validators accept `--config` with
  `model_configs/location.json` and `model_configs/width.json` respectively.
- `scripts/research/compare_settlement_window_models_v1.py`: paired old/new
  score, MAE, time-band, station, coverage and influence calculations.
- `scripts/research/rerun_settlement_window_residuals_v1.py residual_v1` and
  `innovation_v2`: versioned replay wrappers; completed output guards prevent
  repeated fitting/rebuilding in the same version.
- `scripts/research/audit_settlement_window_residual_scores_v1.py residual_v1`
  or `innovation_v2`: independent probability/score audit and exact original
  bootstrap stream. V1 `AUDIT.json` supersedes the provisional CI in `metrics.json`.
- `scripts/research/rerun_settlement_window_secondary_v1.py` and
  `rerun_settlement_window_v4_v1.py`: frozen secondary protocols. Preserve existing
  results; rebind a new output version before another execution.
- `scripts/research/rerun_settlement_window_nbm_v1.py`: original certificates and
  policy with corrected schedule. Rebind a new version before another execution.

## Exact remaining dependencies

1. **Innovation V2:** the full 393-row ledger has one unscored row, KDEN
   2026-07-16 at 05:00 civil time. Required cycle is 2026-07-16 06:00 UTC,
   lead 24 (valid 2026-07-17 06:00 UTC): GFS plus GEFS c00 and p01–p30.
   All 32 request IDs are in `innovation_v2/SOURCE_WINDOW_AUDIT.json` and the
   exact row is in `ROW_LEDGER.json`. Local raw/external search found only unrelated
   synthetic test fixtures for that date, which were not used. Recover genuine
   source-bound data in a new immutable collection/version if available; validate
   cycle, valid time, grid/member, source lineage and hashes, then rerun all 393
   original keys under the already-fixed method. Do not retune against July–August.
   The 392-row matched diagnostic is not fresh confirmation and the full gate is
   NO-GO regardless of its subset gate labels.
2. **NBM:** old collection was civil-window limited. Missing required LST hours
   and the retained source-certificate failures are listed in `nbm_corrected/`.
   A complete versioned source repair is needed before the original coverage gate
   can be reconsidered. Its nine-row ridge score/bootstrap must not be promoted.
3. **Legacy five-day test fixture:** expected forecast SHA
   `44358013d595789640cc02cd5e5359182f77c139cf40c071478f3aee2b7ad951`, expected
   observation SHA `1fd69d17b831afa5edabd84ebb47a2e9f67771f83248dc7e4cdf3aecd34b1b9d`.
   Available local copies differ. Recover the accepted bytes; do not change pins.
   `TEST_STATUS.json` proves identical rejection at the base commit.
4. Keep the ASOS five-minute operator, historical availability assumptions,
   Geographic V2 LST completeness, and KAUS/KDEN/KLAX revision semantics separate.
   No corrected exposed result supplies a new confirmation set.

Raw V6 data was not regenerated or recollected. No cloud job, main merge or main
push occurred. No active worker's checkout was changed.

## Key artifact identities

- `corrected_panels/INDEX.json`: `c4cf423c73a67d3cb27277984a06a185ab091545da7beb9ce1c5a0c6b5126182`
- `v5_location/predictions.csv.gz`: `a0e5e848edac84920aac91ffd8a0ebe2ac0fefa3741d0e44bca95e61a62ebb77`
- `v5_width/predictions.csv.gz`: `9a0e176779a40b77d02457773879eb2554a7599f9dbd33a758e9741f7252e3da`
- `residual_v1/AUDIT.json`: `cc3bb2d68eb019cce305b0ed0839960ebacc526d564d7b7f2f9fd6c9bf80ff1c`
- `innovation_v2/AUDIT.json`: `64329c7b574275411eaee7f9e410b41b1fd392d45da0ab6981644767125cfde6`
- `FINAL_ACCEPTANCE.json`: `2d615b39b40e6ab7b120d22ebe6aac4cfcab4c7429c5a8f2a8b26fd7c5c3461a`

## Implementation and results commits

```text
08ae5c697d6e2bb36976cc7d73ee1f7a5c866bb6 audit: verify resumed settlement-window diagnostic and boundaries
08b9f7d7aed653c5ab1cee939a3ffa67ccb2d8b2 fix: centralize fixed-LST settlement windows and freeze derived rerun
885b14e096ae37f0aeba8577890b6ab806a0c90e data: bind validated fixed-LST panels and freeze corrected V5 rerun
6f8f629bad149dc58eab230ff9f04c89db1120e1 research: freeze retained-source NBM fixed-LST rerun
da2acae33d98c6c8c971ece11b9e3c3c35c69afb research: record corrected V5 location and NBM source-limited rerun
1d4bf10c67da1beba6d6d346f10069d6f8cc54c0 research: validate corrected width and freeze downstream reruns
cbafeb863170fb539bac221029b08a1aa4524635 research: audit paired model changes and replay downstream comparators
47afdc9f2bd7945f86fc5fe17193460052173af9 research: audit innovation replay and preserve source coverage blocker
```

The documentation commit carrying this handoff follows those checkpoints; use
`git log` for that commit and the final response for the verified pushed HEAD.
