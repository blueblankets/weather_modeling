# April 2025 Multi-Station Canary - V6 Forecast Adapter

**Verdict: GO for the bounded four-station V6 forecast canary.** This is a
real read-only cloud build, not a fixture test or a full-history launch. It
does not certify all-history coverage, forecast quality, alpha, or RAP.

## Scope and immutable inputs

- Attempt: `20260816T220332Z-v6-april2025-canary-1`; completed
  `2026-08-16T22:11:19Z` on `v6-april2025-canary-1` (`e2-standard-4`, Debian
  12, `us-east1-b`).
- Local dates: 2025-04-01 through 2025-04-30; stations: KLAX, KNYC, KATL,
  KDEN. The source scope included the necessary 2025-05-01 UTC partition.
- Raw data was accessed only through
  `gcsfuse -o ro --implicit-dirs --only-dir intraday-data-foundation-v1` at
  `/mnt/v6canary`. No raw objects were copied, relabeled, or written.
- The separate canary config binds the four exact checkpoint roots in
  `configs/intraday_probability_forecast_adapter_v6_april2025_canary.json`.
  The VM pinned bundle generation `1786917768466298`, bundle SHA-256
  `193744f4e3fc70361cb51f4034dd27d9bd48ab0fa25f42782aa15b549cfaa28c`,
  raw config SHA-256
  `4a6206469a422bcf4d961d476f27526020893e2ad9c5b40c70a68b2f0f9a4531`,
  and station catalog SHA-256
  `2776d218f2a38f320be170746d990ecb887164ae642495810290a806bf80417d`.

## Partition and input accounting

- Every family recorded only `runs/2025/04/01` through `runs/2025/04/30` plus
  `runs/2025/05/01`; no partitioned source used a whole-history `rglob`.
- Independent GCS metadata sums for the four April partitions total
  **39,300,745 bytes**, matching the prior April-only figure. The four full
  May 1 partitions total **1,334,065 bytes**, so all 31 requested day
  partitions total **40,634,810 bytes**.
- The build enumerated 1,736 objects, excluded 48 out-of-window artifacts,
  and accepted **1,688 input payload objects / 39,571,163 bytes**. The
  difference from the full May 1 listing is expected: the requested local-date
  intervals end at different UTC instants by station.
- There were no accepted gaps, rejected artifacts, duplicate canonical keys,
  or GEFS member normalization. The independent validator verified 121 GEFS
  cycles with the recorded `gefs_v12` members (`c00`, `p01` through `p30`).

## Build and validator result

| Metric | Result |
|---|---:|
| Published generation | `gen_d4ef103b9d_2025-04-01_2025-04-30_20260816T220857Z` |
| Output shards / rows / shard bytes | 32 / 592,320 / 7,633,287 |
| Rows by model | HRRR 66,240; HRRR supplemental 264,960; GFS 8,160; GEFS 252,960 |
| Rows by month | 2025-04: 586,960; 2025-05 boundary: 5,360 |
| Build runtime | 290.639 s (`/usr/bin/time`: 4:50.80) |
| Peak RSS | 264,828 KiB (`time -v`); independent sampled builder peak: 261,376 KiB |
| Peak open descriptors | 22 (sampled every 0.1 s during a fresh bounded build) |
| Peak open shard handles | 16 |
| Fresh-build workdir consumption | 8,310,784 bytes (original run: 8,536,064 bytes) |

The generic independent validator passed with zero errors over all 592,320
rows. It independently derived cadence/date/station completeness, rehashed
source lineage, checked values/times/ranges/keys, verified shard hashes and
gzip determinism, and enforced GEFS membership.

## Immutability, determinism, and atomicity

- A subsequent real `--resume` was a true no-op: `artifacts_processed=0`,
  `shards_rewritten=0`, `bytes_read_payload=0`,
  `bytes_verification=40,634,810`, and the CURRENT generation remained
  `gen_d4ef103b9d_2025-04-01_2025-04-30_20260816T220857Z`.
- The independent validator's `--run-determinism` mode passed after two clean
  temporary builds against the same read-only mount; all 32 shard SHA-256
  values matched the published generation. The published lineage shard SHA-256
  is `4199ff7f274e1e523aaae4e412e8d592c728250d3535b32909ccc9675146ef51`.
- A fresh-output failed-build probe redirected HRRR to a deliberately absent
  immutable root. It returned 1, published no `CURRENT`, and recorded
  `atomic=true`.

## Durable cloud evidence

The completed attempt uploaded only canonical output and evidence under
`gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/v6-april2025-canary/attempts/`:
`run-status.json`, `metrics.json`, `exact-commands.txt`,
`validation_result_april2025.json`, `failed_atomicity_probe.json`, the active
coverage/source manifests, lineage shard, and the 32 canonical output shards.
The VM was stopped after the upload; it was briefly started later only with a
no-op startup hook to inspect retained evidence and run the bounded independent
resume/determinism/resource checks. It is not deleted.

The initial recursive upload also left a redundant nested mirror under
`generation/shards/shards/`. The canonical object set is the 32 objects under
`generation/shards/model=...`; the nested mirror is not referenced by any
manifest or validator. The runner now uploads the source `shards` directory to
`generation/`, which preserves exactly one `generation/shards/model=...` tree
on future attempts. Existing redundant derived objects were not deleted during
this audit.

The original build, validator, atomicity, manifests, and hashes above are backed
by raw GCS artifacts. The later no-op resume, two-build determinism check, and
sampled FD/RSS probe were run against the retained VM disk, but their raw stdout
was not uploaded; only this report and the committed reproducible probe preserve
those follow-up results. Therefore those three follow-up claims are useful
operational evidence, but not independently durable cloud evidence yet.

## Remaining limits

- This GO does not authorize a full-history build. That requires a separately
  approved launch after review of this canary and durable capture of the
  follow-up resume/determinism/resource outputs.
- Availability timestamps remain configured delay assumptions, not historical
  receipt certification.
- RAP remains explicitly unsupported and fail-closed.
