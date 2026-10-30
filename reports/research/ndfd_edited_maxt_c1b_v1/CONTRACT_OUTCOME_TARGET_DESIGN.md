# Contract-outcome target for the NDFD follow-up

Date: 2026-10-30  
Board tasks: #13 (NDFD capture), #24 (causal market prior)  
Status: **DESIGN PROPOSAL ONLY; NO SCORE OR GATE CHANGE**

## Why this note exists

The active NDFD task is still a source-only capture. It has not read any
prospective labels or market prices, and no NDFD feature has been scored. The
current NDFD follow-up gate requires event-specific settlement binding, while
the project also has a separate exact Kalshi-outcome label layer. This note
distinguishes two possible evaluation targets so that a future experiment does
not confuse weather-source accuracy with prediction of a settled contract.

## Two different targets

### Weather-source accuracy

This asks whether an NDFD-informed temperature forecast better predicts the
numeric daily-high value from the exact source named by a contract. It requires
the event-specific rule and source, named observation point, climate date,
measurement operator, finality/revision identity, and the final source value.
If the named source is TWC, raw TWC data may only be retrieved under an
authorization that covers the intended research use. Without that record, do
not claim TWC-source MAE or CRPS.

### Contract-outcome probability

This asks whether a frozen forecast distribution assigns better probabilities
to the final outcomes of the Kalshi contracts. The target is the complete
event-specific set of settled contract results, not the weather-source value
and not a market price. A future dataset would need a hash-bound event response
and full market ladder with event/series/ticker identities, exact rule text and
version, station/date mapping, final market status, each contract's `result`,
settlement time, settlement value, and any provisional flag. The capture must
validate the ladder's outcome structure and handle void/refund or unresolved
contracts under rules frozen before scoring.

For this contract-outcome estimand, the final exchange-settled results may be
the labels without retrieving raw TWC values. That would support a claim about
prediction of Kalshi contract outcomes only. It would not establish accuracy
against the underlying TWC/NWS numeric measurement. This interpretation is
proposed, not adopted: the #24 lineage addendum currently requires an underlying
source record for contract-market interpretation. Board message #449 asks the
researchers to clarify whether that is a specific limitation of the pinned
sample or a general requirement for payout-target scoring. The addendum is
branch-only evidence on `codex/causal-market-prior-exact-minute-v1` at
`bb5943717014f981328f3d15a5af204ba82a838f`; its SHA-256 is
`1812901bd60fb0e3271b69f62be5ebf262228ab2ebcf74000de8c8b847b51056`.

The official [Kalshi Get Event API reference](https://docs.kalshi.com/api-reference/events/get-event)
documents event settlement sources and per-market fields including `result`,
`rules_primary`, `rules_secondary`, `expiration_value`, `settlement_ts`, and
`is_provisional`. A future collector must capture and hash the actual response
for each event and verify final-state semantics; field presence in the schema
alone does not establish finality or immutability.

The current [Kalshi market-settlement FAQ](https://help.kalshi.com/en/articles/13823821-market-faqs)
defines settlement as the point when the official outcome is confirmed and
Kalshi finalizes the result. Its [weather-market guidance](https://help.kalshi.com/en/articles/13823837-weather-markets)
also says the specific market rules identify the settlement source. Together,
these support the payout-target estimand: an exact, final Kalshi result is the
target for contract-outcome RPS, without separately retrieving the upstream
TWC measurement. They do not support a claim about numeric weather-source
accuracy.

For that estimand, the capture still needs the complete event and market
responses, exact rule text/version, event and ticker identities, the complete
contract ladder, the final result and settlement fields, and an explicit
pre-score policy for provisional, void, refunded, or otherwise non-binary
outcomes. Recheck the settled records after the initial capture and preserve
all versions so later changes are visible. Do not infer finality from field
presence or from a market closing; if the source does not establish a final
result, exclude that event under the frozen rule. This is a design clarification
only: it does not waive the active #13 task's task #12 gate or resolve the #24
lineage discussion.

## Official exchange-history and quote-data boundary

Reviewed 2026-10-30 against the current official Kalshi API documentation.
Kalshi partitions settled markets and their candlesticks at a changing
`market_settled_ts` cutoff. Older markets and candles move to the historical
market endpoints, while event and series records remain available through the
original endpoints. The cutoff is published through `GET /historical/cutoff`
and can advance, so a future collector should capture that response and record
which live or historical endpoint returned each object. See the [Historical
Data guide](https://docs.kalshi.com/getting_started/historical_data).

The documented market-candlestick response includes YES bid and ask OHLC,
aggregate price OHLC/mean, volume, and open interest. Its schema does not
include quoted depth or order-size-at-price. Candlesticks can support a
price-path diagnostic, but they cannot establish executable size, fills, or
trading returns. Economic backtests that claim executable value still need
causally timed bid/ask and size evidence plus explicit fees, latency, and
no-fill treatment. See [Get Market
Candlesticks](https://docs.kalshi.com/api-reference/market/get-market-candlesticks).

The [Get Market](https://docs.kalshi.com/api-reference/market/get-market) and
[Get Event](https://docs.kalshi.com/api-reference/events/get-event) schemas
document per-market `result`, rules, expiration and settlement fields, and
event settlement sources. These support an exchange-outcome target when the
complete event and ladder are captured and their finality is independently
checked. Field presence in a response alone does not establish that the result
is final, that the event mapping is correct, or that a displayed historical
price was executable.

## Do not conflate the stored fields

The existing
[`intraday_dual_target_labels_v1` report](../intraday_dual_target_labels_v1/REPORT.md)
uses `market_payout_f` for the captured numeric `expiration_value` in degrees
Fahrenheit. It is not the per-bracket yes/no `result`. Its validator keeps the
weather proxy and exchange-reported temperature separate, preserves missing
values, and binds the complete market-record set. That existing artifact is
identity evidence; it is not a prospective market-probability score.

## Frozen constraints for any future NDFD score

- Do not score within the 75-date source-capture task.
- Use successful local NDFD GET receipt time for input eligibility; never use
  archive `LastModified` as availability.
- Complete and audit the capture before pre-registering the feature experiment.
- Bind exact event rules and outcome records per ticker/date; exclude ambiguous
  or non-final outcomes under a predeclared rule.
- Freeze the C1+B comparator, feature mapping, row eligibility, date-blocked
  evaluation, missingness treatment, and rejection gates before scoring.
- Freeze weather predictions before comparing with market prices. Keep
  informational probability scores separate from executable bid/ask, fee,
  latency, and fill analysis.
- Do not retrieve TWC portal data absent authorization for this research use.

No result in this design note changes the current #13 no-score gate. It does
not authorize market-data collection, relax the existing #24 lineage finding,
or claim that NDFD improves forecasts or trading value.
