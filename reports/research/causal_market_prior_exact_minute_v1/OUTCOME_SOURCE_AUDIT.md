# Exact-minute Kalshi outcome source audit

Audit date: 2026-10-30  
Board task: #24  
Experiment: `causal_market_prior_exact_minute_v1`  
Verdict: **PARTIAL source identity; contract-market interpretation remains NO_SCORE**

## Question and scope

Can the exact-minute sample's frozen event and contract identities be joined to
current final Kalshi records, with enough source identity to verify the target
used by the earlier exposed diagnostic? This is a source-only audit. It did not
read candidate probability fields, calculate scores, or use market quote fields.
The immutable API response bodies are retained outside Git; the derived
per-ticker ledger contains no quote fields.

The input was
`weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`, SHA-256
`0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`. The
collector read only exact-minute row identities, six contract tickers, decision
and selected quote epochs, and the frozen winner index. It verified 10,652
rows, 755 station-dates, eight stations, 755 events, 4,530 market tickers, and
zero quote-epoch mismatches.

## Collection and integrity

The capture used unauthenticated public GET requests to Kalshi's batched
historical-markets and events endpoints. It made two reads of each frozen
event/market batch, with batches capped at 50 IDs. Each response body was saved
as gzip, with the uncompressed body hash, request URL, retrieval time, IDs,
status, and compressed-payload hash in an append-only receipt ledger. The
collector re-opened and verified all payloads before writing its summary and
manifest. Kalshi documents the historical-market fields and the event source
fields used here in its [historical markets API](https://docs.kalshi.com/api-reference/historical/get-historical-markets)
and [events API](https://docs.kalshi.com/api-reference/events/get-events).
Kalshi's [weather-market guidance](https://help.kalshi.com/en/articles/13823837-weather-markets)
also says daily temperature outcomes use the final NWS Daily Climate Report
and may be delayed when final data differ from preliminary reports.

Capture window: `2026-10-30T15:48:29Z` through `2026-10-30T15:49:50Z`.
All 214 planned batches were accepted across the two passes: 182 market batches
and 32 event batches. The receipt ledger also records 33 HTTP 429 responses and
five DNS failures. Every affected batch later received an accepted response and
passed payload/hash validation. The first collector revision paced retries but
not successful requests; the 429s exposed that defect. Commit `5ef306c` fixes
the pacing for future runs and tests the one-second minimum between every
request start. The 252 attempt receipts contain 24,480,774 bytes of accepted
response bodies; the compressed payloads total 885,526 bytes and the complete
capture directory totals 8,610,418 bytes. The completed capture remains bound
to the original collector commit `baeee7c` and its manifest-recorded SHA-256;
it was not rewritten under the fixed collector.

## Results

- All 4,530 current market records were returned as `finalized`, with a `yes` or
  `no` result, a settlement timestamp, both rule fields, and settlement value
  consistent with the result. There were 755 `yes` and 3,775 `no` records.
- All 755 event records included at least one named settlement source with a
  URL.
- The current market and event stable-record hashes matched across the two
  reads. Mismatch counts were zero for both kinds.
- All 4,530 market outcomes agreed with the six-contract winner labels frozen
  in the input. This verifies label-to-current-result agreement; it is not a
  model evaluation.
- All 4,530 records had `updated_time` later than `settlement_ts`. This does
  not prove the rules changed, but the current record cannot establish which
  rule text was in force at an earlier quote time.

## Gate and interpretation

The source identity audit is **PARTIAL**. It recorded the following limitations:

1. The batched historical-market payload omitted `is_provisional` on all 4,530
   records. A separate single-ticker smoke also omitted it, although the
   documented market schema lists that field. It is recorded as absent, never
   treated as `false`. The records did return `status=finalized`; a later
   independent review clarified that this omission is a provenance limitation,
   not by itself fatal to a carefully scoped payout-target RPS.
2. The returned rule text can be hashed per ticker now, but the API response
   contains no rule-version history tying that text to the frozen quote time.
3. No exchange-side adjudication or settlement receipt ID was returned. Local
   response timestamps and hashes identify our two observations, not an
   exchange receipt. The later review likewise treats the absent exchange
   receipt identifier as a provenance limitation, rather than an independent
   fatal condition when finalized per-ticker outcomes are hash-bound.

A follow-up text-only scan is documented in
[`RULE_TEXT_AUDIT.md`](RULE_TEXT_AUDIT.md). It parsed a place string and the
matching event date in all 4,530 current primary rules, but explicit station
CLI, `weather.gov` URL, and “latest version” wording appeared only for 441
events at five stations. These present-day strings do not provide a
quote-time rule-version history.

The events request used the documented default `with_nested_markets=false`,
which is sufficient for event settlement-source metadata. Kalshi documents
nested markets as an optional response field and notes that archived historical
markets may be omitted from that nested list. The batched historical-market
responses already provide the complete ticker ladder, but they do not resolve
the missing historical version or receipt identity.

An additional, unsaved one-event smoke with `with_nested_markets=true` returned
one nested market object, without status, result, rules, settlement timestamp,
or provisional fields. Because this response was not retained with a body hash,
it is excluded from the audited counts and did not justify a bulk supplement.

The 4,530/4,530 outcome agreement strengthens the evidence that the frozen
winner labels match the current Kalshi results. A payout-target RPS can use
hash-bound finalized per-ticker outcomes without raw upstream TWC values, but
this run missed its required pre-score lineage gate and does not bind the
returned rule text to the historical quote time. That unresolved quote-time
rule identity keeps this run at **NO_SCORE** for contract-market
interpretation. Keep the saved score as an exposed-label diagnostic only. Do
not infer an edge or no edge, and do not rescore the exposed dates from this
capture. The earlier 30-minute LAV availability assumption also remains
uncertified.

## Reproduction and artifacts

Branch: `codex/causal-market-prior-exact-minute-v1`  
Capture code used: `baeee7c` (`0404ea1df14585f11393f3f46373dc21cec8249e73d62dfd2b2967e0ea4941c3`)  
Follow-up request-pacing fix: `5ef306c`  
Input SHA-256: `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`

External capture directory (ignored by Git):
`data/external/kalshi_exact_minute_outcome_source_capture_v1/20261030T1550Z/`

| Artifact | SHA-256 |
|---|---|
| `request_receipts.jsonl` | `036f373be0c4a103acf25ef6796d1a1c3841b4e883e8f9dc2fed8e5851eb5c26` |
| `market_identity_ledger.jsonl` | `866162ecd8620ead1c935689cb19ad9c5266ebd6782936befbeab11b424d739c` |
| `audit_summary.json` | `9507bb7b0254cb270a7af96462324597370bb87a328f98930d7aa70653d2ec00` |
| `source_manifest.json` | `7b7a4b2e6ba97734a762bcfb57a79e6bbdf73b3c9fdf4590ad5f1585523e5aa0` |

Validation on the follow-up code: `python -m py_compile` succeeded;
`python -m pytest -q --basetemp='.pytest-tmp-kalshi-audit-20261030'
tests/test_audit_kalshi_exact_minute_outcomes_v1.py` passed (5 tests);
`git diff --check` passed.
