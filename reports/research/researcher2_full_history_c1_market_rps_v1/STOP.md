# Full-history C1 bracket-RPS v1 — pre-score stop

**Verdict: NO_SCORE.** The protocol stopped at its frozen baseline-parity gate.

The task tested whether the saved full-history C1 model should be translated to the existing six-bracket market benchmark. Its registered precondition required the saved short-history arm to reproduce the benchmark's frozen C1 probability vector exactly on matched decisions, so the treatment comparison would be anchored to the market benchmark's C1 baseline.

The label-free preflight found 29,979 exact key matches and 1,433 benchmark decisions without a candidate row. On matched rows, only 2,830 short-arm D011 probability vectors matched the benchmark C1 vector within 2e-12. The remaining 27,149 failed; mean rowwise maximum absolute probability difference was 0.02208 and the maximum was 0.92520. The precondition therefore failed.

The check loaded only decision keys, saved short/full locations and scales, contract-boundary metadata, and frozen C1 probability vectors. It did not load candidate outcome columns, market midpoint probabilities, winner indices, or RPS columns, and it computed no RPS.

The full-history weather CRPS result remains the separate audited result in full_history_c1_baseline_v1. This pre-score stop neither refutes nor supports market value. A different fixed-output comparison would need its own experiment ID and must directly compare the saved full and short arms without treating the short arm as the benchmark C1 forecast.
