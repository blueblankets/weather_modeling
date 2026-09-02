# KLAX Causal Panel V2 Pilot

Date: 2026-09-02

Status: **PASS FOR BOUNDED PANEL MECHANICS; COMPLETE-GROUP TRAINING VIEW REQUIRED**

## Result

The first real V2 decision-time panel now joins the completed V6 forecast
layer, normalized NCEI observations, and ACIS research-proxy outcomes without
recollecting or regenerating the expensive forecast history.

- Event dates: 2025-09-01 through 2026-06-29 (302 dates)
- Decision times: 57 per date, every 15 minutes from 05:00 through 19:00 local
- Thresholds: 65, 70, and 75 degrees F
- Rows: 51,642
- Output: 1,600,768 deterministic gzip bytes
- SHA-256: `37cc50aba1abfa6ce0f6ea8ca43f6dcb49ba8b7ca9a9fc17aaf3065a8fe95848`

Two complete real builds produced the same compressed bytes.

## Causality and identity

The builder fails closed unless all three input files and all three producer
manifests match the exact configured sizes and SHA-256 values. Forecasts are
selected only when their assumed availability is at or before the decision
and their cycles remain inside model-specific staleness limits. Observations
must both occur and be assumed available by the decision.

The independent validator reconstructed the complete key surface and checked
all 51,642 rows against the upstream forecast-cycle, observation, and outcome
catalogs. It confirmed:

- exact date/decision/threshold ordering with no duplicate or missing keys;
- latest eligible forecast-cycle selection and grid identity for every model;
- latest eligible observation, its source product, and artifact identity;
- same-day maximum using only observations available by the decision;
- threshold-label recomputation; and
- zero decisions at which the daily outcome was already available.

## Explicit coverage caveat

The identity-preserving Page-2 -> five-minute -> exact-station LCD observation
table leaves 34 of 17,214 decision states without a fresh observation. Those
states occur on only four dates: 2025-09-01 (1), 2025-09-02 (28), 2026-02-24
(4), and 2026-02-25 (1). They retain explicit missingness; no value was
invented or borrowed from another station. The LCD layer recovered 5,076
decisions relative to the Page-2/five-minute generation.

GEFS is unavailable at 16 decision states and GFS at 14 under the declared
availability/staleness policy. HRRR temperature and HRRR supplemental have no
missing decision states in this bounded panel.

LCD availability uses an explicit conservative 60-minute assumption because
the historical files lack receipt timestamps; these rows remain marked as not
causally certified. Page-1 cannot fill temperature gaps because the official
DSI-6405 contract has no temperature element. The next gate is an explicit
complete-decision-group training view, excluding the remaining 34 states rather
than silently filling them.

## Claim boundary

This pilot certifies panel mechanics only. The ACIS outcome remains a
non-authoritative Kalshi-settlement proxy, and this ten-month single-station
surface does not support profitability or full-history generalization claims.
