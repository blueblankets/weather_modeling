# V6 Restricted-IAM Cloud Canary

Status date: 2026-08-28.

## Verdict

The bounded April 2025 V6 canary passed on Google Compute Engine using the
dedicated runtime identity
`v6-full-history-runtime@kalshi-weather-research.iam.gserviceaccount.com`.
The canary read the historical source namespace through a read-only `gcsfuse`
mount, created output only in the dedicated derived namespace, independently
validated all output rows, proved failed-build atomicity, and shut itself down.

This result verifies the IAM and runtime pattern. It does not authorize or
start the full-history materialization.

## Successful attempt

- VM: `v6-canary-iam-v3-20260828`, `e2-standard-4`, `us-central1-a`
- Source image: Debian 12 Bookworm, exact public image
  `debian-12-bookworm-v20260826`
- Output prefix:
  `gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/v6-full-history-forecast-v1/canaries/20260828T205031Z-iam-v3-final/output/`
- Attempt ID: `20260828T205128Z-v6-canary-iam-v3-20260828`
- Bundle generation: `1787949872949913`
- Bundle SHA-256:
  `28425e63d61cd54c8c2fcf1eb1dc5d44e7bf898c8a5a7565b9de8bdd46c6fa54`
- Runner SHA-256 after the metadata service's CRLF-to-LF normalization:
  `b1bbe6138d4920a65cebc0e95defc3110620587102825d9f286d309a600a53a6`

## Acceptance results

| Check | Result |
|---|---:|
| Process outcome | complete, exit 0 |
| Independent validator | PASS, 0 errors |
| Output rows | 592,320 |
| GEFS rows | 252,960 |
| GFS rows | 8,160 |
| HRRR temperature rows | 66,240 |
| HRRR supplemental rows | 264,960 |
| Build runtime | 224.641 seconds |
| Payload bytes read | 39,571,163 |
| Output bytes written | 7,633,287 |
| Peak resident memory | 261,892 KiB |
| Published forecast shards | 32 |
| Failed-build probe | nonzero exit, no generation published |

## IAM verification

The runtime service account has no project-level roles. Its bucket permissions
are limited to bucket metadata/list access, object reads under
`intraday-data-foundation-v1/`, and object creation under
`intraday-data-foundation-v1/v6-full-history-forecast-v1/`. It has no object
delete or update permission.

The live canary attempted to create a unique object outside the derived
namespace. The request returned nonzero and a separate owner-authenticated
lookup confirmed the object does not exist (`404`). A create inside the canary
output prefix succeeded. A later attempt to overwrite an existing probe was
also denied because the identity has `storage.objectCreator`, not update or
delete access.

The bucket-wide list permission is intentional. Cloud Storage IAM conditions
cannot restrict `storage.objects.list` by object name because list requests are
authorized against the bucket resource. Object reads and creates remain
prefix-conditioned.

## Immutable runtime image

The successful, stopped canary disk was frozen into this reviewed image:

`https://www.googleapis.com/compute/v1/projects/kalshi-weather-research/global/images/v6-full-history-runtime-debian12-gcsfuse-20260828`

The image is `READY`, has a 20 GB source disk, and an archived size of
788,823,168 bytes. It contains the runtime dependencies exercised by the
canary, including `gcsfuse 3.11.3`, so the production startup does not need an
unpinned dependency installation. Full-history VMs may create an 80 GB boot
disk from this image.

## Time and cost projection

The full-history preflight estimates 287,176,480 rows. Scaling the successful
224.641-second canary linearly by row count gives 30.25 hours. Scaling the
older 290.639-second reference canary gives 39.14 hours, so the operational
planning range remains approximately 30-40 hours on one `e2-standard-4`.

At the 2026-08-28 Iowa on-demand rates used for planning:

- `e2-standard-4`: $0.13402284/hour
- 80 GB balanced persistent disk: $0.01095888/hour
- ephemeral external IPv4 while running: $0.005/hour

The corresponding compute/disk/IP estimate is $4.54-$5.87. Allowing for small
Cloud Storage operations, output storage, and runtime variance, use a practical
budget of $6-$8 and a hard review threshold of $10.

## Audit note

Two superseded setup attempts failed before acceptance: the first archive used
Windows path separators; a later operator-issued duplicate restart interrupted
a healthy build and the next attempt correctly refused to overwrite its
create-only probe. Both attempts used isolated canary prefixes, published no
canonical full-history generation, and did not mutate source data.

## Evidence

Small audit artifacts are committed under `gcp_canary_20260828/`. The bulk
shards and run log remain in the versioned cloud prefix above.

- `run-status.json`: complete process and pinned bundle/runner identity
- `iam-verification.json`: denied raw-area write and allowed derived create
- `forbidden_probe_absence.json`: independent 404 verification
- `project_role_check.json`: no broad project role for the runtime identity
- `bucket_iam_policy.json`: exact bucket bindings and conditions
- `runtime_image.json`: exact immutable image descriptor
- `metrics.json`, `coverage_manifest.json`, and
  `validation_result_april2025.json`: output counts, hashes, lineage, and PASS
- `failed_atomicity_probe.json`: intentional failure published no generation

## Remaining gate

After the launch config and package lock are rotated to these audited IAM and
image identities, the only intended blocker should be the separate explicit
execution-authorization artifact. The full-history job must remain `NO-GO`
until that artifact is supplied and verified.
