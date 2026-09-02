# KLAX Daily Outcome Normalization Pilot V1

Status: **PASS FOR BOUNDED WEATHER-MODEL LABEL USE**

## Result

- Station: KLAX
- Event dates: 2025-09-01 through 2026-06-30
- Complete daily outcomes: 303 / 303
- Source bytes: 5,775
- Source SHA-256: `f19b9161b80271bdc66d62c4ab66d68419183bbda28c0a75c8ffbce197013379`
- Deterministic output bytes: 2,489
- Output SHA-256: `337ec765036b61dfbeb40e195464d985b1f1e88e43154c70d06768daf137bc76`

The ignored derived output is
`data/processed/intraday_probability_panel_v2_pilot/daily_labels_KLAX_2025-09-01_2026-06-30.csv.gz`.

## Identity and causality

The recovered source CSV matches the exact size and SHA-256 in the evidence
restoration map. Normalization refuses changed bytes, unexpected columns,
station substitution, duplicate dates, missing dates, extra dates, nonnumeric
values, and implausible temperatures.

Label publication is conservatively modeled as 24 hours after the end of the
station's local event day. The calculation uses `America/Los_Angeles`, so UTC
availability changes correctly across daylight-saving transitions.

## Scope guardrail

These are ACIS daily maxima suitable as research labels for the bounded
weather-model pilot. They are explicitly marked:

- `authoritative_for_kalshi=false`
- `proxy_reason=acis_rcc_proxy_unverified_against_exact_nws_cli_settlement`

They cannot certify historical Kalshi contract settlement. Exact NWS/CLI and
market settlement comparison remains required before market or PnL claims.

## Verification

- Four focused tests pass.
- Tests cover changed source bytes, station substitution, missing coverage,
  duplicate dates, deterministic gzip, and daylight-saving availability.
- Two clean real-data builds produced identical output SHA-256.
- Ruff and `git diff --check` pass.

## Next step

Join these 303 labels and the accepted 267,498 observation rows to the
immutable V6 forecast shards, then build and validate the first V2
decision-time feature panel without modifying any V1 accepted artifact.
