# NDFD prospective capture continuity audit — 2026-10-31

Experiment: `ndfd_edited_maxt_c1b_v1`

Branch: `codex/ndfd-edited-maxt-c1b-v1`

Status: source integrity and receipt timing only; no forecast or market score.

## Capture gap and date close

The last poll before the UTC date boundary was sequence 244, received at
`2026-10-30T23:01:17Z`. The next listing was sequence 246 at
`2026-10-31T02:46:52Z`, a gap of 225.58 minutes (3 hours 45 minutes 35
seconds). Sequence 245 finalized the October 30 UTC prefix at that time. It
listed 48 product keys: 46 were locally ready and two were recorded as missed
as-of keys:

- `wmo/maxt/2026/10/30/YGUZ98_KWBN_202610302316`
- `wmo/maxt/2026/10/30/YGUZ98_KWBN_202610302347`

These keys were not locally received before the UTC-date close. Their issue
times and S3 `LastModified` values do not establish earlier public or local
availability, so they remain excluded from all earlier decisions.

Poll 246 listed the October 31 prefix and captured five objects, with WMO issue
times from `00:16Z` through `02:16Z`. Their successful local GET receipts were
between `02:46:53Z` and `02:47:00Z`. The ledger therefore preserves their first
observed local availability after the gap; it does not backdate them to issue
or archive modification time.

## Integrity and archive timing

The initial full parser reparse completed at `2026-10-31T02:49:34Z` and passed for 94
unique objects / 296,550,993 bytes on the 252-entry ledger. The ledger tail is
`3d027200184b3766baefb2ef3127133c72a429a64e97f771e3e5ff341b1b3f27`.
Seven missed-as-of keys are now recorded across the two finalized UTC dates:
five from October 29 and two from October 30. The audit artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261031T0247Z.json`
has SHA-256
`3eec47f7304dc1f61c67d2d73756ff3d69044e267909213cacfba15da961475a`.

The 94-object S3 timing snapshot is
`data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261031T0249Z.json`
(SHA-256
`09957fd30f8b2d756e5a1933a8612351cbccec35978c2852f7aa657f68dd22f8`). Its
input ledger SHA-256 is
`402575865ccba710f4745abea69c7d4ce7aa0e9c9ee662398aa05884f2d46ead`. S3
`LastModified` minus WMO issue time ranges from 1.73 to 7.38 minutes (median
4.475 minutes). Local GET receipt minus S3 `LastModified` ranges from 0.02 to
458.97 minutes (median 88.33 minutes). These are archive-storage and local
receipt comparisons, not proof of historical public-read timing.

## Operational status and scope

The ledger has no `SESSION_END`; the 75-event-local-date capture remains
incomplete. The lock file still names PID 5548, started at
`2026-10-29T03:33:04Z`. This shell could not enumerate that process, and the
collector's Windows lock check treats access-denied process inspection as
alive. No lock was cleared and no second collector was launched. Ledger
activity establishes that a writer progressed through poll 246, but its
current process identity was not independently confirmed.

No labels, Kalshi prices, payouts, settled outcomes, or forecast scores were
read. Keep successful local GET receipt times as the as-of cutoff. The exact
settlement/source-version gate and separate preregistration remain required
before any scoring.

## Follow-up poll and refreshed integrity audit — 2026-10-31 02:57Z

Poll 252 completed at `2026-10-31T02:52:01Z`, listed six objects, and captured
`YGUZ98_KWBN_202610310246` (WMO issue `02:46Z`, local GET receipt
`02:52:01Z`, SHA-256
`84cc2e01808a2fb86e308beb7a3eb7df42452f8bb2eb23c72ff50070b6d78bd8`).

A refreshed full parser reparse passed for 95 objects / 299,674,617 bytes on
the 254-entry ledger prefix ending at sequence 253, tail
`047caaeec054040c13c83f1e850c9e437bfb1f2aeeee475bcc971bd72521c0ad`. The
audit artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261031T0256Z.json`
has SHA-256
`1a284b5a60bc8c9fc0babf58f85c7bd1863a01d36a932a3e046211809e56b6b0`.

Poll 254 completed at `2026-10-31T02:57:02Z`, listed six products, and added
no object. It is the final row of the current 255-entry ledger, tail
`9aaf3b175b0bd42957fe335895d8567fe888230ba7561cec8779cda23608882d`; no
`SESSION_END` is present. The 95-object timing snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261031T0257Z.json`
has SHA-256
`5e23d33d73314dfa7c3b7ccefe8bd87e71bab86331dbe2df15a5f0725d21c747` and
binds ledger SHA-256
`058ea026c30af8d9cef10a0c5883ceaf92c64a2329c358bebdd2f67d796c42b7`. For 95
objects, issue-to-`LastModified` median is 4.45 minutes and
`LastModified`-to-local-receipt median is 87.94 minutes (range 0.02–458.97).
Historical public-read timing remains unverified; these storage/receipt
statistics do not authorize backdating or scoring.
