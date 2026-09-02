# KLAX Causal Panel V2 Pilot

Date: 2026-09-01

Status: **PASS FOR BOUNDED PANEL MECHANICS; OBSERVATION FALLBACK REQUIRED BEFORE TRAINING CLAIMS**

## Result

The first real V2 decision-time panel now joins the completed V6 forecast
layer, normalized NCEI observations, and ACIS research-proxy outcomes without
recollecting or regenerating the expensive forecast history.

- Event dates: 2025-09-01 through 2026-06-29 (302 dates)
- Decision times: 57 per date, every 15 minutes from 05:00 through 19:00 local
- Thresholds: 65, 70, and 75 degrees F
- Rows: 51,642
- Output: 1,451,260 deterministic gzip bytes
- SHA-256: `3ec16abd99830fd1df1110898c83385bff1501334d023e742855aed2e20b0c08`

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

The identity-preserving Page-2 -> five-minute observation table leaves 5,110
of 17,214 decision states without a fresh observation. Fifty-four dates have
no eligible observation at any decision, 127 dates have partial gaps, and 121
dates have no decision-time observation gap. These rows retain explicit
missingness; no value was invented or borrowed from another station. The
fallback recovered 117 decisions relative to Page-2 alone.

GEFS is unavailable at 16 decision states and GFS at 14 under the declared
availability/staleness policy. HRRR temperature and HRRR supplemental have no
missing decision states in this bounded panel.

This observation missingness is too large to ignore before statistical model
claims. Page-1 cannot fill it because the official DSI-6405 contract has no
temperature element. The next gate is another recorded temperature source or
an explicit complete-decision-group training policy.

## Claim boundary

This pilot certifies panel mechanics only. The ACIS outcome remains a
non-authoritative Kalshi-settlement proxy, and this ten-month single-station
surface does not support profitability or full-history generalization claims.
