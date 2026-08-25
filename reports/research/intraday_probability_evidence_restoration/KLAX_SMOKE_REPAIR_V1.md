# Five-day KLAX smoke dataset repair

Date: 2026-08-25

## Verdict

The five-day KLAX raw dataset is repaired and independently verifiable under
the reviewed cloud evidence lock. It contains 276 run objects across all four
required families. Every local compressed and decompressed byte stream is
bound to its matching row in a generation-locked terminal ledger.

The rebuilt normalized tables remain valid for bounded source-fidelity tests,
but the old forecast byte pin must not be silently reused. The two historical
hash differences have different causes:

- The observation difference is only a line-ending-sensitive source identity.
  It is exactly reproducible and does not reflect different observation rows.
- The forecast difference is isolated to HRRR supplemental input provenance.
  The old bounded run used KLAX-only supplemental artifacts; the recoverable
  reviewed cloud checkpoint contains 20-station supplemental artifacts. The
  KLAX rows pass independent value validation, but their content-addressed
  source artifact paths and hashes are genuinely different.

## Repaired raw manifest

`gcs_transfer_manifest_partial.json` now contains:

| Family | Bound run objects |
|---|---:|
| `hrrr_v1` | 118 |
| `hrrr_supp_v1` | 118 |
| `gfs_v1` | 20 |
| `gefs_v1` | 20 |
| **Total** | **276** |

Manifest SHA-256: `a03934a0b8e44f368ba60805f31cdf0d6ed46d65335b7c1cd097007dfa81aa6e`.

For every record, the reconstruction and independent validator require:

1. the terminal ledger bytes to match the reviewed evidence lock;
2. the ledger's exact GCS generation and content SHA-256;
3. the local decompressed SHA-256 to equal `run_record_sha256`;
4. the local compressed SHA-256 to equal `stored_object_sha256`;
5. the filename and content-addressed GCS URI to equal `stored_object_path`;
6. exact equality between the manifest cycle set and the locally loaded cycle
   set for all four families.

This prevents the realistic substitution failure: replacing a run object or
rewriting the manifest's local hashes cannot pass without also matching the
immutable reviewed ledger.

The missing HRRR supplemental progress evidence was restored from the exact
locked generation. Its SHA-256 is
`6d831b3de014ec871515de558256fdebd1d1283233ce87c60e1d1a8eafa85586`.

## Observation byte difference: line endings only

| Artifact/input | SHA-256 |
|---|---|
| Old accepted `observation_records.csv.gz` | `1fd69d17b831afa5edabd84ebb47a2e9f67771f83248dc7e4cdf3aecd34b1b9d` |
| Current rebuilt `observation_records.csv.gz` | `53aa1f1818d64c3f6a3032f8e168c53d4275bdb789ef7a8c24d1319ebb8aa7e3` |
| Historical CRLF KLAX ASOS source | `0c9554a5c48bf209da62cff0f7bea68df0b50ffd424dc494bb6eb5eaceaae126` |
| Current LF KLAX ASOS source | `53dc691b02b7b4ab82b306227ea57a5fd705b11523a4f9beac9d49988ce139f2` |

The historical source inventory records 4,022,945 bytes and 154,729 lines.
The current Git-normalized file is 3,868,216 bytes. The 154,729-byte
difference is exactly one removed carriage return per line; the CSV content is
otherwise identical.

The builder embeds the raw source-file SHA-256 in every normalized observation
row. Rebuilding the 6,233 current rows with only that embedded identity changed
back to the historical CRLF hash reproduces the old accepted gzip SHA-256
exactly: `1fd69d17...`. Ordering, values, CSV line endings, and gzip encoding are
therefore ruled out as causes.

## Forecast byte difference: HRRR supplemental provenance

| Artifact | Old accepted | Current rebuild |
|---|---|---|
| Combined forecast | `44358013d595789640cc02cd5e5359182f77c139cf40c071478f3aee2b7ad951` | `438c5f3493f627971c7c500c18c5c0f2fa132b425989ae1586d2dd0c4c49f555` |

A fresh V6 family-sharded rebuild provides a controlled isolation test:

- GEFS reproduces the accepted `2b55c9275be4...` shard exactly (98,431 bytes).
- GFS reproduces the accepted `473e00270a57...` shard exactly (6,746 bytes).
- HRRR temperature reproduces the accepted `5af9ead8f047...` shard exactly
  (45,726 bytes).
- HRRR supplemental alone differs: old `5a81b752eb2c...` / 135,993 bytes versus
  current `70b4bfb90daf...` / 133,234 bytes.

The old accepted supplemental gap inventory pins selected-station identity
`a8e2f177110f8e551e5052428e934e743e50dd39d546ba68bdb2fbda95167d87`.
Independent canonicalization proves that this is the catalog containing KLAX
only. The reviewed recoverable full-history checkpoint pins
`0cae249ed57a088d0843c55af2f6da4dcb21ba06caad117bc30385a22735e4f9`,
which independently reproduces from all 20 configured stations.

That collection-scope change alters each supplemental run record's
content-addressed filename and compressed artifact SHA-256. Those provenance
fields are intentionally embedded in normalized forecast rows. The exact old
KLAX-only run objects, old progress manifest, accepted normalized outputs, and
accepted source manifest are absent from the bucket, local mirror, Git history,
and Git's unreachable blob set. Substituting the 20-station identities for the
old KLAX-only identities would be dishonest even though the independently
validated KLAX weather values and all row counts agree.

## Acceptance and remaining decision

- **PASS:** repaired four-family raw manifest and ledger-bound byte identity.
- **PASS:** bounded V5 source validator, including all 24,500 forecast rows,
  6,233 observation rows, and five labels.
- **PASS:** source-substitution regression rejects a coordinated manifest edit.
- **NO-GO:** claiming byte equality with the legacy combined forecast pin.
- **NO-GO:** rotating downstream panel/model/end-to-end pins automatically.

Any future downstream re-pin should be an explicit acceptance decision for the
stronger, reviewed 20-station supplemental provenance. It is not file recovery
and must not be disguised as restoration of the old KLAX-only bytes.

## Verification

- 8 source-adapter V5 tests passed.
- 42 forecast-adapter V6 tests passed after refreshing the repaired evidence
  bindings.
- 9 full-history launch/package-lock tests passed.
- The repaired manifest regeneration is fail-closed and deterministic.

