# Source parity / market latency audit v1 — architecture trace

Date: 2026-09-09 UTC

## Audit boundary

This trace is frozen before the source-parity predeclaration and before any new
parity comparison. The audit worktree is based on `origin/main` commit
`412e4e8d4c0a1ffa318c352020c6af1b71c7495f` on branch
`codex/source-parity-market-latency-audit-v1`.

The active LAV source worktree was inspected read-only at commit
`92973ba93e99547b6ec042bdeb07cbff7612f7e5` (`data: certify complete LAV
collection`). No file in that worktree was modified by this audit.

`RESEARCH_DIRECTIONS.md` does not exist at the repository root on the audited
base. The archived `docs/archive/RESEARCH_DIRECTIONS_2026-07-26.md` is therefore
not treated as current governance.

## What the LAV backtest path actually is today

The source layer is implemented and complete, but an LAV feature/model consumer
is not yet present in the inspected LAV worktree. A grep of the active LAV branch
finds `noaa_lamp_lav` / `gfs_lamp` only in the collection configs, collector,
summarizer and collector tests. The branch diff versus `origin/main` contains no
downstream LAV feature builder, panel consumer, trainer, or model scorer.

Therefore the presently proven path stops here:

```text
NOAA/MDL monthly LAV archive gzip
  -> HTTP-identity-bound accepted raw gzip
  -> SHA-256-bound schema-v2 parsed station/run records
```

The requested later stages

```text
selected decision-time record -> engineered LAV feature -> model input
```

are not yet implemented in the inspected source branch and are not silently
invented by this audit. This audit is therefore a source-admission gate that can
run before downstream LAV integration.

## Historical LAV identity

- Family: `noaa_lamp_lav`.
- Product: `gfs_lamp_station_alphanumeric_guidance`.
- Historical archive base: `https://lamp.mdl.nws.noaa.gov/lamp/Data/archives`.
- Historical object template: `lmp_lavtxt.{YYYYMM}.{HH}30z.gz`.
- Current source root: `https://nomads.ncep.noaa.gov/pub/data/nccf/com/lmp/prod`.
- Current standard bulletin pattern: `lmp.tHH30z.lavtxt.ascii`.
- Frozen history: 2018-07 through 2026-06, all 24 hourly `HH30Z` source objects.
- Frozen object count: 2,304.
- Frozen source bytes: 25,317,451,620.
- Frozen plan canonical SHA-256:
  `b1e939b5328046daebf505a59b059c209b633d2696b8a6df02eef5d81de1290f`.
- Frozen plan serialized-file SHA-256:
  `fb2923f52316be7bfc7b1c694f636ac65ce0780dbdcd4c9a85182e7a8045217e`.
- Canonical station catalog: 20 stations from
  `configs/intraday_data_foundation_v1_stations.txt`.

The final source-collection verifier on the inspected LAV worktree reports
2,304/2,304 active objects, no missing/invalid/temporary files,
25,317,451,620 accepted source bytes, 60,198,036 schema-v2 extracted bytes,
1,391,080 station-runs and 34,777,000 represented forecast cells. It also records
20 explicit missing TMP cells, 574 whole-model-date omission object/date pairs,
and eight exact source anomalies retained as nulls.

## Historical parser contract

The production parser is `scripts/research/collect_additional_forecast_v1.py` in
the active LAV worktree. It parses the fixed-width station alphanumeric bulletin,
not whitespace-separated tokens. The canonical temperature field is `TMP` /
`temperature_2m`, unit `degF`, with 25 standard hourly horizons. `999` is the
documented three-column missing sentinel; `99` remains a valid Fahrenheit value.

Each schema-v2 parsed record carries at least:

- source family and product;
- station;
- model initialization UTC;
- archive nominal time UTC;
- valid times UTC;
- forecast lead minutes;
- temperature values and explicit missing/anomaly indices;
- source URL/filename/ETag/Last-Modified/Content-Length;
- raw-payload SHA-256 and capture UTC;
- `availability_certified=false`.

The parser fails closed on duplicate station/cycle records, unexpected horizon
counts, unexpected out-of-range values, and partial station TMP-row loss. A
whole-model-date TMP omission for every requested station is preserved explicitly
as a missing model date rather than synthesized values.

## Availability is the unresolved historical gate

The LAV collector deliberately keeps these clocks separate:

1. parsed model initialization;
2. archive nominal time;
3. valid time;
4. archive HTTP `Last-Modified`;
5. local capture time.

The archive `Last-Modified` is source identity metadata only. It is not an
original operational publication or receipt timestamp. The current LAV config,
plan, parsed rows and terminal validation all retain
`availability_certified=false`.

This limitation is consistent with the current canonical forecast adapter for
HRRR/GFS/GEFS: those families use configured publication-delay assumptions and
also state that historical receipt is not certified. The panel builder selects
forecast records with an `assumed_available_at_utc <= decision_time_utc` gate.
Thus an assumed availability field must not be upgraded into first-receipt
evidence for LAV.

## Live LAV evidence that already exists

The existing collector has a real current-source smoke, but it is not a
first-seen receipt ledger. Its retained report captured a current standard LAV
bulletin and parsed all 20 canonical stations. This proves current access and
parser compatibility only. It does not establish first-publication latency,
revision behavior, or historical-to-live parity.

The source-parity audit therefore needs a separate append-only live receipt
ledger that preserves first poll, every relevant response, first observed
availability, payload hashes, download/parse readiness, and subsequent content
changes under the same logical identity.

## Decision-time boundary

The LAV source collection is intentionally not pruned to a single 05:00-local
decision. The reusable source layer retains all hourly cycles. Current checked-in
intraday panel configs use a 05:00-through-19:00 local decision surface at
15-minute spacing, with exact causal selection downstream. The old 05:00-only
collection premise is legacy/testing lineage, not a project-wide acquisition
contract.

## Existing market-timing evidence is not automatically admissible

The repository contains one-minute candles/merged bid-ask-midpoint studies and
some point-in-time order-book captures. Under this audit's contract, candles,
daily summaries, midpoint series, or later reconstructed books cannot by
themselves prove an executable stale-quote interval. Market admission requires
contemporaneous timestamped executable bid/ask, depth when available, trades,
ordering/sequence evidence, receipt time, market status, contract identity and
fees around the same source-arrival event.

The separate market-data audit will classify whether any existing retained data
actually satisfies that stronger synchronized contract.

## Reuse points for the new audit

- Reuse the LAV fixed-width parser semantics and source identity fields; do not
  fork a second scientific decoder unless the current/historical wrapper requires
  format normalization.
- Reuse canonical 20-station identity from
  `configs/intraday_data_foundation_v1_stations.txt`.
- Reuse append-only/atomic/idempotent patterns from the LAV collector, but add
  first-seen and revision semantics required by this audit.
- Reuse downstream decision-time conversion and source-cycle selection concepts,
  but never substitute configured delay assumptions for measured receipts.
- Keep parity, historical-timing, and market-lead conclusions as independent
  gates.

