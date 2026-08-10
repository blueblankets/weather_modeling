# Component 4 — Kalshi KLAX Daily-High Contract/Quote Evaluator V4 — Report

Generated UTC: see `verification_manifest_v4.json`.
Verdict: **GO_FOR_COMPONENT_4_MARKET_PLUMBING_ONLY** (this component proves
market plumbing only; it does NOT promote Component 3).

## V3 was rejected; this is the clean V4 namespace

Baseline commit: `55587a1`. V3 (`kalshi_klax_model_contract_evaluator_v3`,
commits `02fdcb4`..`55587a1`) was rejected by the Codex audit because:

- V3 claimed the real Component 3 held-out dates (2026-06-18/19) have **no
  valid captured market payload** and its canonical run failed closed **114/114**
  with `no_captured_market_for_date`. That conclusion is **false**: the public
  GET `/trade-api/v2/events/KXHIGHLAX-26JUN18` and `KXHIGHLAX-26JUN19` each
  return **6 finalized markets**, and the standard series candlestick endpoint
  returns **574 one-minute candles** for `KXHIGHLAX-26JUN18-B68.5`.
- V3 used a **synthetic April diagnostic distribution** as its only positive
  path; it did not collect/preserve the real June bytes.
- V3 used the wrong current-vs-historical endpoint (the historical endpoint
  returns 404 for these standard-side June markets).
- V3 conflated quote event time with archive retrieval time, did not enforce
  the complete prediction input contract (bracket sum / duplicate-key / finite
  probability gates), and did not fail closed on mapping/quote semantics.

V4 does not retain V3's false conclusion.

## Purpose and scope

Component 4 V4 is an independently testable Kalshi KLAX daily-high contract and
executable-quote evaluator that: collects and **preserves the real**
KXHIGHLAX June 18/19 event + one-minute candlestick payloads; consumes the
Component 3 model distribution through an explicit input contract; maps real
Kalshi contracts from captured payload fields with cross-validated
event/date/station and exact inclusive/exclusive bracket semantics; selects
causal delayed executable quotes (`quote_event_time` != `archive_retrieved_at`);
prices taker YES/NO with a pinned, independently recomputed one-contract
fee/cash-cost/EV convention; and emits a canonical **684-key** candidate table
with mapping/quote lineage and fail-closed exclusion codes.

**The Component 3 model verdict is preserved and never promoted.** The model is
NO-GO_FOR_STATISTICAL_EVALUATION; every Component 4 V4 candidate row carries
`model_verdict_no_go_preserved=true` and `trade_action=NO_TRADE_MODEL_NO_GO`.
No alpha, profitability, PnL, or statistical significance is claimed.

## Collection (real June data)

The collector (`collect_kalshi_klax_model_contract_v4.py`) fetched the real
public payloads for `KXHIGHLAX-26JUN18` and `KXHIGHLAX-26JUN19`:

| Artifact | Source endpoint | Raw SHA-256 |
|---|---|---|
| event KXHIGHLAX-26JUN18 | `GET /trade-api/v2/events/KXHIGHLAX-26JUN18` | `370b3e108986...514d1954009` |
| event KXHIGHLAX-26JUN19 | `GET /trade-api/v2/events/KXHIGHLAX-26JUN19` | `b04f265e1fdb...5fef3caa93b3` |
| 36 candle chunks (6 markets x 2 dates x 3 chunks) | standard series candlestick endpoint, `period_interval=1` | per-chunk in `collection_manifest_v4.json` |
| historical cutoff | `GET /trade-api/v2/historical/cutoff` | in `collection_manifest_v4.json` |

- **Each event returns 6 finalized markets**: T66 (less), B66.5, B68.5, B70.5,
  B72.5 (between), T73 (greater).
- **Candle coverage**: KXHIGHLAX-26JUN18 totals 3,060 one-minute candles across
  its 6 markets; KXHIGHLAX-26JUN19 totals 2,855. The `-26JUN18-B68.5` tape alone
  has **575** candles spanning the full decision window (1781784000–1781834820),
  superset of the task's verified 574 (1781784000–1781836200).
- **Current-vs-historical resolver (fail closed)**: `/historical/cutoff`
  reports `market_settled_ts = 2026-06-10T00:00:00Z`. Each market's
  `settlement_ts` (2026-06-19/06-25) is **after** the cutoff, so every June
  18/19 market resolves to the **standard** side and the standard series
  candlestick endpoint is used. The historical endpoint returns 404 for these
  markets, confirming the resolution. Every attempted URL, HTTP status, request
  params, retrieval UTC, response bytes, raw SHA-256, and local path is recorded
  in `data/raw/kalshi_klax_model_contract_evaluator_v4/collection_manifest_v4.json`.

All raw payloads are bounded (~2.5 MB total) and stored under
`data/raw/kalshi_klax_model_contract_evaluator_v4/`. Derived tables are under
`reports/research/kalshi_klax_model_contract_evaluator_v4/`. Verification runs
used OS temp directories (never a `reports/_verify_*` directory).

## Input contract (enforced before mapping)

Consumed `reports/research/intraday_probability_model_v1/walk_forward_predictions.csv`
(114 rows) with these fail-closed gates:

- **Bytes gate**: predictions CSV SHA-256 `bf446fd2d357ffc5...7923f635` equals
  `model_manifest.json->sha256_bindings.predictions_csv`.
- **Program hashes bound**: `config_canonical_sha256` and `program_raw_sha256`
  from model_manifest recorded.
- **Distribution gate**: every required bracket column present; every
  probability finite and in [0,1]; independent bracket mass sum == 1 within the
  **pinned tolerance 1e-4** (matching Component 3's own validator `SUM_ABS_TOL`),
  consistent with the model's `bracket_probs_sum`. The model's documented
  6-decimal per-bracket rounding (independent sum ~0.999996) is honored exactly
  as its own validator does; a mutation shifting mass past 1e-4 is rejected.
- **Duplicate-key gate**: duplicate `(event_local_date, station,
  decision_time_utc)` fails before mapping.
- **NO-GO guard**: if the model verdict is not the exact
  NO-GO_FOR_STATISTICAL_EVALUATION, the evaluator fails closed (never promotes).

## Mapping (cross-validated, fail closed)

Event/date/station mapping is cross-validated from the event object (`title`,
`sub_title`, `settlement_sources`), event_ticker, market event_ticker,
`early_close_condition` date, title/rules date, and the KLAX/LAX NWS
Climatological Report settlement description. Ticker parsing alone is
insufficient; disagreements fail closed.

Brackets come from `strike_type`/`floor_strike`/`cap_strike` and are checked
against `title`/`yes_sub_title`/`no_sub_title`/`rules_primary`. Missing required
bounds fail closed (never a ticker-only guess). The 6-contract ladder partitions
the integer temperature space exactly (T<=65, 66-67, 68-69, 70-71, 72-73,
T>=74); the mapped YES probabilities sum to 1 within the pinned tolerance.
Mapping status is separated from settlement lineage: all 12 markets are
`finalized` with `settlement_lineage_available=true`, recorded per row but not
required to map.

## Quote selection and time semantics (requirement 9)

- Quote **event time** is the candle `end_period_ts` (`quote_event_time_utc`).
- **Archive retrieval time** (`archive_retrieved_at_utc`) is the collection
  capture time, separately recorded; it is not "source availability" and is not
  required to precede the historical decision.
- The **first complete, conflict-free BBO** with event time in
  `[decision, decision+1800]` inclusive is selected.
- **Never** uses `price.close` or midpoint as an executable ask; the executable
  ask is `yes_ask.close_dollars` only.

## Fee schedule authority (requirement 7)

Pinned official source: **https://kalshi.com/fee-schedule** (captured live
2026-08-10T06:40:00Z; no upcoming changes). Standard fees: "Most markets" taker
fee multiplier **1**, fee range **$0.07–$1.75 per 100 contracts**; KXHIGHLAX is
not among the non-standard fee series. Captured evidence and hash:
`reports/.../fee_schedule_captured.txt`, SHA-256
`bca345e234489063f1505ff583fe968dcefd4d1d5c3039a0b6713aeda5ecda3a`.

**One-contract cash-flow convention** (stateful and pinned):
```
exchange_fee    = ceil_centicent(0.07 * price * (1 - price))      # 4 decimals
cash_entry_cost = ceil_cent(price + exchange_fee)                  # 2 decimals (cent)
rounding_comp   = cash_entry_cost - (price + exchange_fee)
net_ev          = gross_ev - cash_entry_cost
```
Net EV subtracts the **actual cent-rounded cash entry cost**, never
`executable_price + an unrounded/centicent fee`. The `rounding_component` is
preserved separately. The independent validator recomputes this identically.
Kalshi's fixed-point representation prices contracts in cents and rounds the
fee to centicents; "round up to the next cent" applies to the total cash entry
cost in cents. This reconciliation is stated here as the sole convention used.

## Candidate table (684-key expectation)

Expected canonical key set: **114 decision rows x 6 contracts per date = 684**
(2 dates x 57 decision times x 6 contracts). Mapped rows from real June data:

| Metric | Count |
|---|---|
| Total candidate rows | **684** |
| Mapped (partition-ok) | **684** |
| Selected with executable quote | **670** |
| Quote-excluded | **14** (13 `no_executable_quote_in_window`, 1 `post_window_candle`) |

Every row carries `trade_action=NO_TRADE_MODEL_NO_GO` and
`model_verdict_no_go_preserved=true`. `diagnostic_best_side`/`diagnostic_net_ev`
are diagnostics only; maker fields are diagnostics and never assume a fill or
maker-fee exemption.

The quote exclusions are honest, data-driven, and causal: T66/B66.5 (June 18)
lost their executable BBO late in the evening (bid/ask collapsed), and the T66
(June 18) 12:00Z decision has no candle before its first trade at 12:38Z.

## Verification evidence (requirement 11/14)

- **Independent validator** (`validate_kalshi_klax_model_contract_v4.py`)
  imports NO evaluator/core code. It re-derives (stdlib only) the
  event/date/station mapping, exact bracket semantics and partition, 684
  canonical keys, first eligible BBO, YES/NO conversion, one-contract
  fee/cash-cost/EV, model NO-GO action, and raw/source/output hashes.
  **PASS with 0 errors** against the canonical 684-row table.
- **23 adversarial/high-order pytest tests** run the production evaluator and
  independent validator and assert semantic rejection (not hash-only) for every
  required mutation.
- **Run-twice determinism**: candidate table and transfer manifest are
  byte-identical across two independent runs in OS temp dirs.
- **Bounded live schema smoke** (`--offline`): replayed 238 captured candles
  through the production core parsers; live bracket/map_status schema verified.
- **Focused ruff** clean on all V4 modules.

Artifact SHA-256:
| Artifact | SHA-256 |
|---|---|
| `candidate_table_canonical.csv` | `688d31a23eb1...4f3214f29dd2` |
| `transfer_manifest_canonical.json` | `89e440d53de4...a898cf7b2` |
| `canonical_key_manifest.json` | `56e8eabf4a46...faab1aa7a` |
| `validator_acceptance_lock.json` | `3ddd2203de6c...f748f2673` |
| `verification_manifest_v4.json` | `8ac81c6efc64...7e344210d` |
| `configs/...v4.json` | `fc144e00c57f...097027de` |

The acceptance lock (`validator_acceptance_lock.json`) binds the hashes of the
validator program, config, test module, evaluator program, and collection
manifest (PASS, 0 errors).

## Limitations and honest caveats

- Component 3 remains **NO-GO_FOR_STATISTICAL_EVALUATION**; Component 4 V4
  validates market plumbing only and reports `diagnostic_net_ev` with
  `trade_action=NO_TRADE_MODEL_NO_GO` on every row. No trading recommendation,
  no PnL, no profitability claim.
- The live candlestick path returns 429/404 for a currently-open KXHIGHLAX
  market; the online smoke records this as a live limitation and the offline
  replay provides the candle-parse evidence. The canonical evaluation uses the
  captured (frozen) June payloads, which is the correct source for a historical
  window.
- Quote exclusions (14 rows) reflect genuine lack of an executable BBO in the
  causal window on those (market, decision) pairs.
- No live orders were placed; no credentials were read or printed; no cloud
  backfill; no successor tasks created.

## Constraints honored

No live orders; no credentials printed; no weather training; no PnL/concept
`forbidden_fields` (`pnl`, `settlement_sample_fit`, `profitability`,
`recommended_side`, `net_payout`) emitted; no cloud backfill; no successor
tasks; Component 3 NO-GO preserved everywhere; commits/pushes scoped to
Component 4 V4 paths.
