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

The follow-up audit is now durable under
`gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/v6-april2025-canary/attempts/followup-audit/`.
The machine-readable audit is
`followup_audit.json` (SHA-256
`9d50d7287e0684e614c1dc3677f11b29d00396d85ce995595be56e0194938463`), and its
evidence manifest is `evidence-sha256.json` (SHA-256
`8de4fcc18b2bdf1721c4d3091e7128bb6d5c4855172907cc93c40378fcd4b662`). The
manifest covers 23 raw-text/JSON objects; `readback_verification.json` (SHA-256
`10d5b7ce9999b8d435e094c0c40e464748e78297da5e575a24b6c37d9bc511ef`)
records `all_match=true` after downloading every object and the manifest.

The durable no-op resume returned `rc=0` with
`artifacts_processed=0`, `shards_rewritten=0`, `bytes_read_payload=0`, and
`bytes_verification=40,634,810`; `CURRENT` remained
`gen_d4ef103b9d_2025-04-01_2025-04-30_20260816T220857Z` before and after every
follow-up command. Its raw stdout is `resume.stdout` (SHA-256
`dca41651978b2ae52d79c02f77626bac414ca091f49c82e1ef11055b304c3533`), with
`resume_summary.json` (SHA-256
`bfa507969bedfec597e6a3235d06ee2e4523be6a742fe974346d0152870423e8`).

The independent validator command was
`--run-resume --run-determinism`; it returned `rc=0`, `status=PASS`, and zero
errors. Its raw stdout is `validator.stdout` (SHA-256
`31afd83452e8a04f29dd2a688de1391a4c298a0338910e01a08846c6f333ef5a`), with
`validator_summary.json` (SHA-256
`fd4eb74e78efd609b38ecad2e9137e98a1277f9978a3dad7de03981b0ebeeb2b`). Two
additional clean April rebuilds independently retained their manifest hash
maps; all 32 canonical shard hashes were equal. Their coverage-manifest
SHA-256 values were `78dcecb9f47b81d4ecb1d9b82ca780a71096e6478ff3e08db10427ce3d4c4f82`
and `47876a8bdf19a9396a36dfe99d123cd521ca17ec520902ea69e4e105bea6742b`.
The complete pair of 32-shard maps is in `determinism_summary.json` (SHA-256
`21db8c38531b12a73a32df34a2dbe49fa1025bb4da19b2cfac0aeb73e3886f4e`).

The fresh derived resource probe used
`fd_measure_output_followup_audit` and did not reuse `fd_measure_output` or
mutate accepted output. It returned `rc=0` with sampled peak open FDs `22`,
sampled peak builder RSS `261,364 KiB`, output bytes `7,908,213`, and
workdir bytes consumed `8,314,880`. Its raw stdout is `resource_probe.stdout`
(SHA-256 `bafe6fe6b957325edd92777d5a91498da83bbf5a631b7615b5d24ded04b1dad8`),
and `resource_summary.json` has SHA-256
`a8f702fadbb682f6d711b15a0dff3f58c16b259c9d8b1eb18de15ba2ba21ef69`.

**Audit verdict: GO.** All three previously non-durable follow-up checks are
uploaded and hash-verified. The checked-in binding index is
`V6_APRIL_2025_FOLLOWUP_EVIDENCE_INDEX.json`.

## Remaining limits

- This GO does not authorize a full-history build. That requires a separately
  approved launch after review of this canary.
- Availability timestamps remain configured delay assumptions, not historical
  receipt certification.
- RAP remains explicitly unsupported and fail-closed.
