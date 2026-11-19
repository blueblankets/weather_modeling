# Fixed-median market shape using earlier quotes

Keep the probability translation from the same-minute experiment exactly as specified. For each original six-contract ladder, use the latest saved closing quote for each contract at or before the decision. Require every close to be no more than 15 minutes old, the historical benchmark's decision interval. Use the original C1 distribution if any contract lacks a valid quote. The cutoff is fixed before scoring. Earlier counts were measured without examining quote forecasts against outcomes.

The eight immutable source files and the census are recorded in `../fixed_center_market_shape_v1/PRIOR_QUOTE_COVERAGE.json`. All 31,412 decisions are scored. Exactly 26,892 are eligible and 4,520 use C1 fallback. The primary comparison retains the original, partly forward-matched, market benchmark for continuity. The secondary comparison uses the aligned as-of midpoint from the identical eligible rows. Both preserve fixed C1 point forecasts. Quote age is candle age. No live receipt, rule lineage, or prospective performance is inferred.

After publication, run `python -m scripts.research.fixed_center_prior_quote_shape <existing benchmark rows> <existing quote archive directory> <new output directory>`. The script saves the local shape predictions, as-of quote vectors and six selected clocks before computing scores.
