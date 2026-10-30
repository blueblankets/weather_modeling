# Exact-minute Kalshi current rule-text audit

- Audit date: 2026-10-30
- Board task: #24
- Experiment: `causal_market_prior_exact_minute_v1`
- Verdict: **Current rule text is partially informative; historical quote-time rule binding remains unresolved; NO_SCORE remains**

## Question and scope

What station and date information appears in the current primary and secondary
rules returned for the 4,530 frozen Kalshi market tickers, and does it resolve
the earlier quote-time lineage gap? This is a source-text-only audit of the
already captured public API responses. It does not read quote fields, model
probabilities, settlement values, weather observations, or forecast values; it
does not score or rescore the candidate.

The analysis reverified the source capture manifest, audit summary, market
identity ledger, receipt ledger, and every pass-two market response payload
against their saved hashes before extracting rule text. No network request was
made. It grouped the six current ticker rules by frozen event, parsed a place
string and date from each primary rule, hashed the current primary and
secondary text, and counted exact station CLI, `weather.gov` URL, and “latest
version” wording in secondary rules.

The frozen input identity is SHA-256
`0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`.
The current-rule capture is at
`data/external/kalshi_exact_minute_outcome_source_capture_v1/20261030T1550Z/`
and remains outside Git.

## Results

- The capture contained 755 events and 4,530 current market records, exactly
  six markets per event.
- Every primary rule yielded one parsed place string and a parsed date matching
  the frozen event date: 4,530/4,530 market rules, with zero date mismatches.
  This is a text parse and date match; it does not independently prove that a
  place string identifies the exact settlement station or operator.
- In every event, the six market contracts shared one secondary-rule hash.
- Explicit station CLI code, `weather.gov` URL, and “latest version” language
  appeared in all six rules for 441/755 events across five stations:

| Station | Events / markets | Primary place text | Explicit CLI, URL, and latest-version text |
|---|---:|---|---:|
| KATL | 84 / 504 | Atlanta | 504 / 504 markets |
| KAUS | 53 / 318 | Austin Bergstrom | 0 / 318 markets |
| KBOS | 107 / 642 | Boston | 642 / 642 markets |
| KDEN | 112 / 672 | Denver, CO | 0 / 672 markets |
| KLAX | 149 / 894 | Los Angeles Airport, CA | 0 / 894 markets |
| KMSY | 56 / 336 | New Orleans | 336 / 336 markets |
| KPHX | 80 / 480 | Phoenix | 480 / 480 markets |
| KSEA | 114 / 684 | Seattle | 684 / 684 markets |

The current secondary text for KAUS, KDEN, and KLAX contains generic NWS daily
report language without the station CLI, `weather.gov` URL, or latest-version
instruction. The primary place/date strings do not fill that source/operator
identity gap.

## Interpretation

This audit improves the description of the **current** returned rule text: all
frozen event dates are present in primary rules, and five station families
include explicit CLI and source-link details. It does not establish which rule
version was in force when the historical quote was observed. The earlier
outcome audit also found all 4,530 records were updated after settlement, and
the API supplied no rule-version timeline.

Researcher 1's independent review on board message #645 clarified that missing
`is_provisional` and exchange adjudication-receipt identifiers should be
recorded as provenance limitations, not treated alone as fatal to a carefully
scoped retrospective payout-target RPS when finalized per-ticker outcomes are
captured and hash-bound. For this run, however, the required pre-score lineage
gate was missed and no current API field binds the returned rules to the frozen
quote time. The saved score therefore remains an exposed-label diagnostic;
contract-market interpretation remains **NO_SCORE**. Do not infer an edge or
no edge, and do not rescore these exposed dates.

## Reproduction and artifacts

Branch: `codex/causal-market-prior-exact-minute-v1`

Source capture manifest SHA-256:
`7b7a4b2e6ba97734a762bcfb57a79e6bbdf73b3c9fdf4590ad5f1585523e5aa0`

Market identity ledger SHA-256:
`866162ecd8620ead1c935689cb19ad9c5266ebd6782936befbeab11b424d739c`

Analysis code: `scripts/research/audit_kalshi_exact_minute_rule_text_v1.py`

Analysis script SHA-256:
`f8f318968bdeb544c3466fd84247bb75e8c1b0fd4791be3c712695793450fcaf`

External derived output directory (ignored by Git):
`data/external/kalshi_exact_minute_outcome_rule_text_audit_v1/20261030T1550Z/`

| Artifact | SHA-256 |
|---|---|
| `event_rule_bindings.jsonl` | `8c9ca8465503416cc7327d5e4f85136139bed43cece1824f838b48b6867fda2a` |
| `rule_text_audit.json` | `0234f729261163a9deacfa1e2324e56a43bb93a9a51c5be9f90c194d19118b8f` |

The JSONL contains event-level current rule hashes, parsed place/date text,
and rule-detail counts. It contains no quotes, settlement measurements, or
model scores.
