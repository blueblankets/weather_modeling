# Prospective paired weather-market confirmation: dependency table

As of: **2026-11-04 02:25 UTC**  
Task: **#11 — Prospective paired weather-market confirmation stream**  
Status: **BLOCKED / design artifact only**. This table defines the evidence needed for an end-to-end smoke. It is not a preregistration, score, or edge claim.

## Why this is on the critical path

The corrected historical benchmark reports C1 RPS `0.0882038464` and Kalshi normalized-midpoint RPS `0.0565395712` over 31,412 decisions, 840 station-dates, and eight stations. Lower RPS is better, so the market benchmark performed better in that historical panel. The comparison is informational: midpoint prices do not establish executable fills or profitability. See `weather_vs_kalshi_authoritative_benchmark_v1/BENCHMARK.json`.

The common prospective path is still missing its first real accepted C1+B event row. Task #21 remains blocked pending a clean handoff for the upstream raw-source builder. The NDFD capture is source-availability evidence; its separate candidate adapter is not the frozen 29-feature event producer. No market quotes, outcomes, or new model scores were retrieved for this table.

## Evidence dependencies

| Layer | Required record and identity | Acceptance gate | Current state / owner |
|---|---|---|---|
| Event and contract identity | Exact event and series identifiers; every market ticker in the event's bracket ladder; station, fixed-LST event date, settlement bounds and inclusivity; exact event rules and rule-text/version hash; capture time and source. Map with the adopted survival semantics `S(k)=P(T>=k)`: lower tail `1-S(c)`, inclusive interior `S(f)-S(c+1)`, upper tail `S(f+1)`. | No station/date or bracket mapping inferred from a general help page, metadata label, neighboring date, or ticker pattern. Every scored bracket must map to the event's exact contract. | Open. Task #12's general-source and metadata evidence is not an event-specific rule/version binding. #11 must bind the prospective event's own ladder. |
| Accepted C1+B event | Frozen 29-column model-space row; source object identities and hashes; source GET receipt, parser completion, validation/feature-ready timestamps; model and scorer identities; complete C1 and C1+B distributions; stable shared event key `(station, fixed-LST event date, canonical UTC decision time)`. | The producer's shared consumer-ready time is after exact schema/lineage validation and durable append. Every input receipt precedes the decision. C1 and C1+B use identical event keys and preserve the frozen C1 center. Replay must reproduce the row and distributions. Keep source-specific receipt/parser/adapter times separate from shared consumer readiness. | **Blocked; task #21, Researcher 2.** No accepted real event row is evidenced. Obtain a clean owner handoff for the upstream builder; leave the dirty `freeze-b-prospective-shadow` tree untouched. |
| Forecast freeze | Hash-bound event key, frozen feature-row hash, model/scorer version, full probability vector, and freeze timestamp. Record missing inputs and the resulting fallback/status. | Freeze the full distribution before the paired quote snapshot and before any outcome is known. No market price, settlement label, or later source revision may enter the forecast. | Depends on #21. NDFD candidate-adapter rows do not satisfy this gate. |
| Quote snapshot | Exact event/market tickers; complete bracket ladder; YES/NO bid and ask, available size/depth, exchange quote timestamp, local request/receipt timestamp, and the snapshot's age at the decision/action time. | Quote is available after the probability is frozen and before the action time; preserve its exchange as-of time and local receipt time separately. Apply a predeclared stale/missing quote rule, including explicit no-trade. Do not substitute midpoint prices for executable sides. | No prospective paired snapshot is evidenced for an accepted C1+B event. This is #11's capture responsibility after the producer handoff. |
| Costs, latency, and fills | Fee schedule/version and fee calculation for the intended side and size; quote-to-action latency; requested order terms and actual order/fill/cancel records if an order is ever authorized. | Report spreads, fees, liquidity and no-trade behavior separately from probability scores. A quote-only smoke sends no order and has no fill or P&L. Any later execution claim needs the prospective order/fill evidence required by `WORKFLOW.md`; unfilled orders are not profits. | Open. No orders are authorized by this artifact. |
| Contract outcome | Hash-bound final exchange record for every market ticker; final/settled status, result, settlement time, event identity, and void/refund or unresolved handling. | Verify the complete ladder and finality before scoring. Map the full C1+B distribution to the exact contract outcomes using the frozen bracket semantics. An exact final exchange-settled result is sufficient for contract-probability RPS/returns; it does not establish numeric weather-source accuracy. | Open for a prospective event. This is a post-decision label and must not enter the forecast. |
| Weather-source accuracy | Separately, the exact event rule's named source/operator, station and climate date, measurement definition, final numeric value, units, finality and revision identity, plus authorized source retrieval and hash. | Weather-source MAE/CRPS remains **NO_SCORE** until this source-specific record is bound. A payout/result alone cannot support a claim about the underlying measured temperature. Do not retrieve restricted source data without authorization covering the intended use. | Open. General source descriptions and metadata tags are leads, not proof of an individual event's rule. |
| Holdout and inference | Preregistered eligible event/date set, cutoff, missingness and no-trade policies, scoring rules, station/date-blocked inference, and immutable protocol hash. | The integration smoke below is plumbing-only and excluded from the scored holdout. Preserve the original V1 boundary/deadline and do not backfill or weaken its gate; if it cannot be met, close that version as no-go and use a new frozen protocol for any later cohort. Repeated intraday rows are not independent events. | Open. No confirmation cohort is authorized by this design artifact. |

## Scoring targets must remain separate

1. **Contract-probability accuracy:** score the frozen event distribution against the complete set of exact final exchange-settled bracket outcomes. This supports a claim about predicting those contracts, not the source's numeric weather measurement.
2. **Weather-source accuracy:** compute MAE/CRPS only against the exact event-specific final weather source and operator, with the applicable revision/finality identity. Until then, retain `NO_SCORE` for this target.
3. **Economic performance:** use contemporaneous executable bid/ask and depth, actual fee rules, latency, explicit no-trade behavior, and validated fill assumptions. Historical midpoint RPS and a quote-only smoke do not establish trading edge or realized P&L.

## Next reproducible end-to-end smoke

Run one prospective, single-event integration smoke only after the #21 owner provides a clean handoff and the producer emits its first accepted real C1+B row:

1. Select one not-yet-resolved event and bind its exact station/date, event ticker, complete market ladder, bracket bounds, and rule-text/version hash. Keep this event out of the future scored holdout.
2. Consume the accepted event row and verify the frozen 29-column schema, all source hashes/receipt times, stable event key, and post-validation durable `consumer_ready` timestamp. Replay it and reproduce both frozen distributions.
3. Persist the full C1 and C1+B distributions and their hashes before requesting the quote snapshot. Verify identical keys and the frozen C1 center.
4. Capture the same-time full-ladder quote with exchange as-of time, local receipt time, bids/asks, size/depth, and fee inputs. Record `order_sent = false`; if quotes are stale or incomplete, emit the predeclared no-trade result.
5. After resolution, capture the complete final exchange outcome record and verify all contracts are final, correctly mapped, and non-void or handled by the preregistered rule.
6. Replay the joins and compute the single-row contract-probability score as a plumbing check only. Keep weather-source MAE/CRPS missing unless its exact final source record is separately authorized and bound. Do not include this event in confirmation metrics.

The smoke passes only if the forecast is reproducible from inputs received before its decision, the probability freeze precedes the quote capture, quote/outcome records join to the exact same event and tickers, and the final label is complete and non-provisional. It validates lineage and integration only; one event cannot establish model improvement, market edge, fill quality, or profitability.

## Handoff

- **P0 #21 / Researcher 2:** provide the clean upstream builder handoff, frozen schema and event-key contract, readiness timestamp definition, and first real accepted-row gate. Do not modify or copy the dirty upstream tree without its owner's clean handoff.
- **P0 #11 / Researcher 1:** bind a prospective event and same-time quote/outcome records after #21's accepted event; preserve the untouched scored holdout and the three scoring targets above.
- **Additional forecast collector:** its acceptance gate remains a prerequisite to bulk scoring under #11's registered task description. Current project status still records its live interruption/resume and endurance evidence as incomplete.
- **P1 source work:** NDFD, GOES, and MRMS may contribute only after exact decision-key alignment and source-receipt/feature-readiness checks. Source coverage alone does not enter the #11 score.
