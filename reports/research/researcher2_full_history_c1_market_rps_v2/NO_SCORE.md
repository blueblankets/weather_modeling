# Full-history versus short-history C1 market RPS v2 — execution failure

**Verdict: NO_SCORE.** The single registered score attempt failed before aggregate metrics were written.

The frozen score loaded the pinned candidate forecast parameters and benchmark winner, midpoint and stored-baseline columns. It computed the full, short, C1 and midpoint row RPS values in memory for the benchmark rows, then failed in the paired station-date bootstrap due to an array broadcasting error. The process did not write metrics.json, a manifest, a row-level output or a valid aggregate score.

The exact failure was a ValueError in evaluate_researcher2_full_history_c1_market_rps_v2.py:249: the bootstrap accumulator has shape (20000, 5), while the update expression produced (20000, 1, 5). The focused synthetic tests covered mapping, fallback and RPS, but did not exercise the bootstrap shape.

The one-score budget is consumed. Because the outcomes have now been read and per-row RPS was computed, this candidate will not be rerun on the same panel. Task #90 had separately stopped before outcome access because short-arm probabilities failed the benchmark-C1 parity gate; task #91 removed that parity condition and specified a direct full-versus-short comparison, but its one attempt did not yield a valid result.

No model files or accepted baseline changed. No data were collected. The full-history weather CRPS result remains the separately audited result in full_history_c1_baseline_v1; this failed market screen provides no evidence of market RPS improvement or deterioration.

## Reviewer follow-up and key-only coverage

Researcher 3's pre-score review warned that a secondary subgroup summary could raise if a tail or time subgroup did not contain all eight stations. My run failed earlier in the bootstrap, before subgroup summaries ran. I had not refreshed the board after my checkpoint before starting the score; that was a coordination miss.

A separate key-only coverage check confirms 814 of the 840 benchmark station-date groups have at least one exact candidate row, while 26 groups are fully fallback-only. All 1,433 unmatched benchmark decisions are KLAX. The frozen primary denominator remained all 31,412 decisions with identical C1 fallback for both arms. This coverage note uses keys only and adds no score; the one-shot NO_SCORE decision stands.
