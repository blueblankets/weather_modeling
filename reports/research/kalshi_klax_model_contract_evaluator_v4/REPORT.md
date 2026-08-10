# Component 4 — Kalshi KLAX Daily-High Contract/Quote Evaluator V4 — Report

Verdict: **GO_FOR_COMPONENT_4_MARKET_PLUMBING_ONLY** (see
`verification_manifest_v4.json` for the generated UTC). This component proves
market plumbing only; it does **NOT** promote Component 3.

## V3 was rejected; this is the clean V4 namespace

Baseline commit: `55587a1`. V3 (`kalshi_klax_model_contract_evaluator_v3`,
commits `02fdcb4`..`55587a1`) was rejected by the Codex audit because:

- V3 claimed the real Component 3 held-out dates (2026-06-18/19) have **no valid
  captured market payload** and its canonical run failed closed **114/114** with
  `no_captured_market_for_date`. That conclusion is **false**: the public
  GET `/trade-api/v2/events/KXHIGHLAX-26JUN18` and `KXHIGHLAX-26JUN19` each
  return **6 finalized markets**, and the standard series candlestick endpoint
  returns **574+ one-minute candles** for `KXHIGHLAX-26JUN18-B68.5`.
- V3 used a **synthetic April diagnostic distribution** as its only positive
  path; it did not collect/preserve the real June bytes.
- V3 used the wrong current-vs-historical endpoint (the historical endpoint
  returns 404 for these standard-side June markets).
- V3 conflated quote event time with archive retrieval time, did not enforce the
  complete prediction input contract (bracket sum / duplicate-key / finite
  probability gates), and did not fail closed on mapping/quote semantics.

V4 does not retain V3's false conclusion. V4 preserves the real June raw
payloads and the correct 684-row / 670-selected / 14-excluded behavior.

## Purpose and scope

Component 4 V4 is an independently testable Kalshi KLAX daily-high contract and
executable-quote evaluator that: collects and **preserves the real**
KXHIGHLAX June 18/19 event + one-minute candlestick payloads; consumes the
Component 3 model distribution through an explicit input contract; maps real
Kalshi contracts from captured payload fields with cross-validated
event/date/station and exact inclusive/exclusive bracket semantics; selects
causal delayed executable quotes (`quote_event_time` != `archive_retrieved_at`);
prices taker YES/NO with a pinned, independently recomputed one-contract
fee/cash-cost/EV convention backed by **raw official Kalshi fee evidence**; and
emits a canonical **684-key** candidate table with mapping/quote lineage and
fail-closed exclusion codes.

**The Component 3 model verdict is preserved and never promoted.** The model is
NO-GO_FOR_STATISTICAL_EVALUATION; every Component 4 V4 candidate row carries
`model_verdict_no_go_preserved=true` and `trade_action=NO_TRADE_MODEL_NO_GO`.
All **684** rows remain `NO_TRADE_MODEL_NO_GO`. No alpha, profitability, PnL, or
statistical significance is claimed.

## Collection (real June data) — live manifest restored

The collector (`collect_kalshi_klax_model_contract_v4.py`) fetched the real
public payloads for `KXHIGHLAX-26JUN18` and `KXHIGHLAX-26JUN19`. The canonical
`data/raw/kalshi_klax_model_contract_evaluator_v4/collection_manifest_v4.json`
is the **original live 39-attempt manifest** (1 historical-cutoff attempt + 2
event attempts + 36 candle-chunk attempts = **39 attempts**), with every attempt
carrying `url`, `http_status`, `request_params`, `retrieval_utc`,
`response_bytes`, `raw_sha256`, `local_path`, and `endpoint_side`. The real
June raw payload bytes and SHA-256s have been re-verified against the manifest
(0 byte/hash mismatches).

| Artifact | Source endpoint | Raw SHA-256 |
|---|---|---|
| event KXHIGHLAX-26JUN18 | `GET /trade-api/v2/events/KXHIGHLAX-26JUN18` | `370b3e1089…4d1954009` |
| event KXHIGHLAX-26JUN19 | `GET /trade-api/v2/events/KXHIGHLAX-26JUN19` | `b04f265e1f…3fef3caa93b3` |
| 36 candle chunks | standard series candlestick endpoint, `period_interval=1` | per-chunk in `collection_manifest_v4.json` |
| historical cutoff | `GET /trade-api/v2/historical/cutoff` | `a2bbe630b2…556450ac` |
| **collection manifest** | — | **`66f9f6c267518b6f7da0e3eb161f86315266fc42a6e9d8fbb8ff6f8fdc3c126f`** |

- **Attempt distribution:** cutoff=1, event=2, candles=36 (total **39**).
- **Each event returns 6 finalized markets**: T66 (less), B66.5, B68.5, B70.5,
  B72.5 (between), T73 (greater).
- **Current-vs-historical resolver (fail closed):** `/historical/cutoff` reports
  `market_settled_ts = 2026-06-10T00:00:00Z`; every June 18/19 market settles
  after the cutoff, so every market resolves to the **standard** side and the
  standard series candlestick endpoint is used.
- **Read-only offline replay:** `--skip-network` now validates the existing live
  manifest (fails closed if the manifest is absent, `attempt_count != 39`, an
  attempt lacks a required lineage field, or a referenced bytes/SHA-256 no
  longer matches) and **preserves it byte-for-byte**. It never replaces live
  lineage with an offline replay manifest.

All raw payloads are bounded and stored under
`data/raw/kalshi_klax_model_contract_evaluator_v4/`. Derived tables are under
`reports/research/kalshi_klax_model_contract_evaluator_v4/`. Verification and
replay always run from **OS temp directories** (never a `reports/_verify_*`
directory) and never write canonical raw manifests as a side effect.

## Fee evidence — raw official Kalshi sources

The fee authority is **raw official Kalshi evidence**, not a hand-written
paraphrase. The official supply is preserved byte-exact under
`data/raw/kalshi_klax_model_contract_evaluator_v4/`:

| Evidence | Source URL | Preserved file | Bytes | SHA-256 |
|---|---|---|---|---|
| Official fee-schedule PDF | `https://kalshi.com/docs/kalshi-fee-schedule.pdf` | `kalshi_fee_schedule_v4.pdf` | 382507 | `815e2d5127d02d2fb90773d1a3844dc15a987696171eddc4e58de87b59c6124c` |
| Official fee-rounding API doc | `https://docs.kalshi.com/getting_started/fee_rounding` | `fee_rounding_doc_v4.html` | 262485 | `1687dd00caf1f55f34fdbb3bb21a9c5a86cf1e0af8a378abaee2e30cc7f15fab` |

- The preserved PDF is titled **"Fee Schedule for July 2026 - 7.7.26 Update"**,
  effective **July 7, 2026** (the current official fee schedule). Its general
  trading-fee formula is `fees = round up(M x 0.07 x C x P x (1-P))` with
  `P` = contract price in dollars, `C` = number of contracts, `M` = multiplier
  (default 1 for "Most markets"). "round up" rounds such that **fee +
  positionCost is rounded to a centicent**.
- The official fee-rounding API doc confirms the exchange rounds the trade fee
  up to the nearest `$0.0001` (centicent) and restores the user's balance to its
  target precision (cent for non-direct members, `$0.0001` for direct members).
- KXHIGHLAX (Climate/Weather daily-high) is a standard **"Most markets"** fee
  product (multiplier 1).

**Candidate markets use `price_level_structure=linear_cent`.** The **one-contract
cash debit on entry is the executable price plus the trade-fee / rounding
adjustment to a cent-aligned balance**:

```
exchange_fee    = ceil_centicent(0.07 * price * (1 - price))   # 4 decimals
cash_entry_cost = ceil_cent(price + exchange_fee)              # 2 decimals (cent)
rounding_comp   = cash_entry_cost - (price + exchange_fee)
net_ev          = gross_ev - cash_entry_cost
```

This is the **sole** one-contract cash-flow convention used by Component 4 V4,
and the independent validator recomputes it and verifies the fee-evidence file
hashes. `reports/.../fee_schedule_captured.txt` is a clearly-labelled *derived
summary* of the official PDF and is NOT presented as the raw capture.

## Input contract (enforced fail-closed before mapping)

Consumed `reports/research/intraday_probability_model_v1/walk_forward_predictions.csv`
(114 rows) with these fail-closed gates:

- **Bytes gate:** predictions CSV SHA-256 `bf446fd2d357ffc5…7923f635` equals
  `model_manifest.json->sha256_bindings.predictions_csv`.
- **Verdict bytes + value:** `verdict.json` SHA-256 `d1a8a23e4e…b9b941479` equals
  `model_manifest.json->sha256_bindings.verdict_json`; the verdict **remains
  NO-GO_FOR_STATISTICAL_EVALUATION** (a promotion is a fail-closed error).
- **Program/config bindings match actual files:** `program_raw_sha256`
  `d23ec1843f…c45fc196` equals the raw SHA-256 of
  `scripts/research/train_intraday_probability_model_v1.py`; `config_canonical_sha256`
  `341fa87a23…bb09377` equals the canonical `object_sha256` of
  `configs/intraday_probability_model_v1.json`.
- **Distribution gate:** every required bracket column present; every probability
  finite and in `[0,1]`; independent bracket mass sum == 1 within the pinned
  tolerance `1e-4` (consistent with the model's `bracket_probs_sum`).
- **Duplicate-key gate:** duplicate `(event_local_date, station,
  decision_time_utc)` fails before mapping.
- **NO-GO guard:** if the model verdict is not the exact NO-GO, the evaluator
  fails closed (never promotes).

## Mapping (cross-validated, fail closed)

Event/date/station mapping is cross-validated from the event object (`title`,
`sub_title`, `settlement_sources`), event_ticker, market event_ticker,
`early_close_condition` date, title/rules date, and the KLAX/LAX NWS
Climatological Report settlement description. Brackets come from
`strike_type`/`floor_strike`/`cap_strike` and are checked against
`title`/`yes_sub_title`/`no_sub_title`/`rules_primary`. The 6-contract ladder
partitions the integer temperature space exactly (T<=65, 66-67, 68-69, 70-71,
72-73, T>=74); mapped YES probabilities sum to 1 within the pinned tolerance.
Mapping status is separated from settlement lineage: all 12 markets are
`finalized` with `settlement_lineage_available=true`.

## Quote selection and time semantics

- Quote **event time** is the candle `end_period_ts` (`quote_event_time_utc`).
- **Archive retrieval time** (`archive_retrieved_at_utc`) is the collection
  capture time, recorded separately; it is not "source availability" and is not
  required to precede the historical decision.
- The **first complete, conflict-free BBO** with event time in
  `[decision, decision+1800]` inclusive is selected.
- **Never** uses `price.close` or midpoint as an executable ask; the executable
  ask is `yes_ask.close_dollars` only.

## Transfer manifest (provenance-complete)

`transfer_manifest_canonical.json` is built from the **39 collection attempts**
and carries every unit's `url`, `http_status`, `request_params`, `retrieval_utc`,
`response_bytes`, `raw_sha256`, `local_path`, and `endpoint_side`, plus the
cutoff unit, 2 events, and 36 candle chunks (**39 transfer units**), the exact
bytes/hashes, and a **binding to the collection manifest hash**
(`66f9f6c2…3c126f`).

## Candidate table (684-key expectation)

Expected canonical key set: **114 decision rows x 6 contracts per date = 684**
(2 dates x 57 decision times x 6 contracts).

| Metric | Count |
|---|---|
| Total candidate rows | **684** |
| Mapped (partition-ok) | **684** |
| Selected with executable quote | **670** |
| Quote-excluded | **14** (13 `no_executable_quote_in_window`, 1 `post_window_candle`) |

Every row carries `trade_action=NO_TRADE_MODEL_NO_GO` and
`model_verdict_no_go_preserved=true`. `diagnostic_best_side`/`diagnostic_net_ev`
are diagnostics only; maker fields never assume a fill or maker-fee exemption.

The quote exclusions are honest, data-driven, and causal: T66/B66.5 (June 18)
lost their executable BBO late in the evening (bid/ask collapsed), and the T66
(June 18) 12:00Z decision has no candle before its first trade at 12:38Z.

## Verification evidence

- **Independent validator** (`validate_kalshi_klax_model_contract_v4.py`)
  imports NO evaluator/core code (stdlib only: argparse, csv, hashlib, json,
  math, re, datetime, pathlib, typing). It re-derives, fail-closed:
  - the 39 collection attempts (missing/duplicate attempts, URL/parameter/
    side/status/retrieval/path mismatches, mutated raw bytes);
  - raw payload byte hashes/sizes;
  - a cross-check of collection events/chunks against the attempts;
  - transfer manifest unit count == 39 and every unit matching its attempt
    (including when an outer hash is refreshed);
  - the full Component 3 input contract (predictions/verdict byte bindings,
    NO-GO verdict, probability columns/finite/range/sum, duplicate keys,
    program/config hash bindings vs actual files);
  - the fee-evidence file hashes and the one-contract fee math.
  **PASS with 0 errors** against the canonical 684-row table.
- **43 focused adversarial/high-order pytest tests** run the production evaluator and
  independent validator and assert semantic rejection (not hash-only) for every
  required mutation, including all provenance/transfer gates.
- **Canonical manifest preservation test:** the canonical 39-attempt raw
  manifest is hashed before and after a `--skip-network` replay and proven
  byte-identical (never degraded to an empty-attempts offline manifest).
- **Run-twice determinism:** candidate table and transfer manifest are
  byte-identical across two independent runs from a **copied temp raw tree**.
- **Bounded live schema smoke** (`--offline`, from a copied temp raw tree):
  replayed 238 captured candles through the production core parsers; live
  bracket/map_status schema verified.
- **Focused ruff** clean on all V4 modules and the test module.

### Artifact SHA-256 (exact, final canonical regeneration)

| Artifact | SHA-256 |
|---|---|
| `candidate_table_canonical.csv` | `9671528584e2f2caac50678eec2689e971b7cbdbe902720925eb2cdf780935b3` |
| `transfer_manifest_canonical.json` | `bc55fdd71be5bef70e3046bed656e0dacd3bdf303e5afa80c9e2f2ff86dfad19` |
| `canonical_key_manifest.json` | `56e8eabf4a46a9b06f6b0881553c78834e5436b8019bc583f1edbe7faab1aa7a` |
| `validator_acceptance_lock.json` | `ccb0deec593264cc60fdcf68168dc2c22dfe23d1db628ddbcdff81af1415de85` |
| `verification_manifest_v4.json` | `f8760dcb501776e2e43e758c93ca69c7a9ffca07e60dabfb5983186df8c4ad3f` |
| `configs/...v4.json` | `2af9a5481233493f5a33e2cfd52effc130e01d65fbd4cd9a83cb26c197449245` |
| `collection_manifest_v4.json` | `66f9f6c267518b6f7da0e3eb161f86315266fc42a6e9d8fbb8ff6f8fdc3c126f` |
| official fee PDF | `815e2d5127d02d2fb90773d1a3844dc15a987696171eddc4e58de87b59c6124c` |
| fee-rounding API doc | `1687dd00caf1f55f34fdbb3bb21a9c5a86cf1e0af8a378abaee2e30cc7f15fab` |

The acceptance lock (`validator_acceptance_lock.json`) binds the hashes of the
validator program, config, test module, evaluator program, collector program,
collection manifest, transfer manifest, predictions/model manifest/verdict,
candidate table, and both fee-evidence files, plus the state of the 39-attempt
collection manifest (PASS, 0 errors).

## Limitations and honest caveats

- Component 3 remains **NO-GO_FOR_STATISTICAL_EVALUATION**; Component 4 V4
  validates market plumbing only and reports `diagnostic_net_ev` with
  `trade_action=NO_TRADE_MODEL_NO_GO` on every row. No trading recommendation,
  no PnL, no profitability claim, no alpha claim.
- The live candlestick path can return 429/404 for a currently-open KXHIGHLAX
  market; the online smoke records this as a live limitation and the offline
  replay provides the candle-parse evidence. The canonical evaluation uses the
  captured (frozen) June payloads, which is the correct source for a historical
  window.
- Quote exclusions (14 rows) reflect genuine lack of an executable BBO in the
  causal window on those (market, decision) pairs.
- No live orders were placed; no credentials were read or printed; no cloud
  backfill; no successor tasks created.
