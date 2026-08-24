# Component 4 — Kalshi KLAX Daily-High Contract/Quote Evaluator V3 — Report

Generated UTC: See `verification_manifest_v3.json`.
Verdict: **GO_FOR_COMPONENT_4_MARKET_PLUMBING_ONLY** (this component proves market plumbing only; it does NOT promote Component 3).

## Purpose and scope

Component 4 is an independently testable Kalshi KLAX daily-high contract and
executable-quote evaluator. It consumes weather probability predictions through
an explicit input contract, maps real Kalshi contracts from captured payload
fields, converts the model's one-degree daily-max distribution to per-contract
YES probabilities under exact inclusive/exclusive bounds, verifies the mapped
markets partition the outcome space, selects causal delayed executable quotes in
the [decision, decision+30-minute] window, prices taker YES/NO sides with a
pinned 0.07 fee schedule, and emits a canonical candidate table with mapping and
quote lineage, delay, and fail-closed exclusion codes.

**The Component 3 model verdict is preserved and never promoted.** The model is
NO-GO_FOR_STATISTICAL_EVALUATION (five-day mechanics smoke); every Component 4
candidate row carries `model_verdict_no_go_preserved=true`. No alpha,
profitability, or statistical significance is claimed. No PnL field is emitted.

## Why V3

`kalshi_klax_evaluator_v1` was rejected via acceptance card t_964646ff (derived
the contractual LTT as 23:59 America/Los_Angeles; every captured KXHIGHLAX
`early_close_condition` states 11:59 PM ET). `kalshi_klax_evaluator_v2_corrected`
carries sound clock/bracket/fee/quote-reselection semantics but does not satisfy
Component 4 scope: it consumes no model distribution, has no explicit model-input
contract, emits no EV/mapping-lineage columns, has no transfer manifest, and its
validator imports evaluator functions. Component 4 therefore builds a clearly
named V3 namespace that carries the sound V2 semantics forward (corrected
11:59 PM ET clock, real captured-field bracket mapping, conflict-free complete-BBO
selection, 0.07 fee) while adding the required model-distribution scope, an
independent validator, a transfer manifest, and focused adversarial tests. V2 is
left untouched.

## Exact commands (requirement 11)

```
# Focused ruff (all Component 4 modules link clean, line-length 100 / py310)
.venv/Scripts/python.exe -m ruff check \
  scripts/research/kalshi_klax_model_contract_evaluator_v3_core.py \
  scripts/research/evaluate_kalshi_klax_model_contract_v3.py \
  scripts/research/smoke_kalshi_klax_model_contract_v3.py \
  scripts/research/validate_kalshi_klax_model_contract_v3.py \
  scripts/research/live_smoke_kalshi_klax_v3.py \
  scripts/research/verify_kalshi_klax_model_contract_v3.py \
  tests/test_kalshi_klax_model_contract_evaluator_v3.py

# Focused pytest (20 adversarial tests)
.venv/Scripts/python.exe -m pytest -q tests/test_kalshi_klax_model_contract_evaluator_v3.py

# Evaluator CLI, canonical mode (Component 3 predictions + captured coverage)
.venv/Scripts/python.exe scripts/research/evaluate_kalshi_klax_model_contract_v3.py --mode canonical

# Fixture-mode positive-path input generator + evaluator CLI
.venv/Scripts/python.exe scripts/research/smoke_kalshi_klax_model_contract_v3.py
.venv/Scripts/python.exe scripts/research/evaluate_kalshi_klax_model_contract_v3.py \
  --mode fixture --predictions reports/research/kalshi_klax_model_contract_evaluator_v3/fixture_mode_input_contract.csv

# Independent validator, both modes (does NOT import evaluator code)
.venv/Scripts/python.exe scripts/research/validate_kalshi_klax_model_contract_v3.py \
  --mode canonical --predictions reports/research/intraday_probability_model_v1/walk_forward_predictions.csv \
  --candidates reports/research/kalshi_klax_model_contract_evaluator_v3/candidate_table_canonical.csv
.venv/Scripts/python.exe scripts/research/validate_kalshi_klax_model_contract_v3.py \
  --mode fixture --predictions reports/research/kalshi_klax_model_contract_evaluator_v3/fixture_mode_input_contract.csv \
  --fixture data/market_candles/geographic_holdout_v3/smoke/klax_2026-04-01.json \
  --candidates reports/research/kalshi_klax_model_contract_evaluator_v3/candidate_table_fixture.csv

# Bounded live integration smoke (read-only, no orders)
.venv/Scripts/python.exe scripts/research/live_smoke_kalshi_klax_v3.py

# Full verification ladder
.venv/Scripts/python.exe scripts/research/verify_kalshi_klax_model_contract_v3.py
```

## Input contract (requirement 1)

Consumed from `reports/research/intraday_probability_model_v1/walk_forward_predictions.csv`
(114 rows; fold_id, station=KLAX, event_local_date, decision_time_utc at 15-min
granularity, the 71 bracket probabilities, bracket_probs_sum). The source
predictions hash, model manifest, and verdict are bound:
- predictions source hash bound: from `model_manifest.json -> sha256_bindings.predictions_csv`.
- model verdict: **NO-GO_FOR_STATISTICAL_EVALUATION** (preserved on every row).

Each candidate row preserves fold_id, station, event_local_date, and
decision_time_utc.

## Real payload coverage (requirements 2, 3, 7, 10)

Two sources of real captured/live Kalshi payloads were used:

1. **Captured byte-for-byte fixture** `data/market_candles/geographic_holdout_v3/smoke/klax_2026-04-01.json`
   — a real KLAX daily-high event with 6 realized markets (T65 less, four
   between B65.5/B67.5/B69.5/B71.5, T72 greater), finalized settlements
   (result/expiration_value), real early_close_condition (11:59 PM ET), and real
   one-minute candle tapes per market (34-39 candles each, spanning
   06:57Z-07:35Z). Fixture SHA-256 `039df977e3b78447114466c3935a743fb7407a6351ffe5b56b2db1199b45d0ba`.
2. **Live Kalshi trade-api/v2** (bounded read-only smoke): `/series/KXHIGHLAX`,
   `/markets?series_ticker=KXHIGHLAX&limit=5&status=open`, and
   `/historical/markets/KXHIGHLAX-26APR01-B67.5/candlesticks`. 5 live open KLAX
   markets parsed with all 14 required fields present (`parse_issue=null`);
   256/256 live one-minute candles parsed as complete BBO. `order_placed=false`.

The transfer manifests (`transfer_manifest_canonical.json`,
`transfer_manifest_fixture.json`) list every source unit with source endpoint,
request params, retrieval time (from the capture, never invented), immutable
payload SHA-256, event body bytes, and the local file SHA-256.

## Selected / excluded counts

**Canonical mode** (`candidate_table_canonical.csv`, 114 rows — the Component 3
held-out predictions for 2026-06-18/19):
- mapping_fail_closed: **114** (`no_captured_market_for_date:contract_or_settlement_invalid`)
- selected_with_quote: 0
- The captured KLAX coverage inventory records 2026-06-18/19 as
  `contract_or_settlement_invalid`; no valid captured market payload exists for
  those exact dates, so the evaluator fails closed rather than fabricate a
  mapping. This is the honest requirement-2 fail-closed path on the real model
  output and the real capture inventory.

**Fixture mode** (`candidate_table_fixture.csv`, 30 rows — 5 decision times x 6
markets on the real captured Apr 1 fixture, using a documented fixture decision
grid and a synthetic diagnostic distribution):
- selected_with_quote: **24** (real captured BBO + pinned fees + EV)
- quote_excluded: `pre_decision_stale_candle`: 6 (decision after the tape's end;
  the only captured candles are pre-decision)

Because the captured Apr 1 candle tapes were queried under the old 23:59
station-local clock, the corrected (11:59 PM ET) decision is ~3h earlier than the
tapes, so the fixture positive-path decision grid is explicitly placed at the
tape window to prove causal in-window selection on the real bytes. The canonical
run (real model dates) fails closed because those dates have no valid captured
payloads. Both are truthful.

## Verification evidence (hashes)

| Artifact | SHA-256 |
|---|---|
| candidate_table_canonical.csv | `a1a2441bcdf61bcd4f22b5428a85f40c68ef0dd3440539a0a3bbc57afc748f3a` |
| candidate_table_fixture.csv | `9c2e20542bf019c1be05d9dd8e9f2511456e64fae1d140d6e6668a5330ada08e` |
| transfer_manifest_canonical.json | `9ea4f6982c81c42c350e870be31adbc92c390937cb6ff5d14b3e326c0d2695dd` |
| transfer_manifest_fixture.json | `945814a16428f1646cf481ca9d95903aaa40af4185d8e81b8291af888c880cf7` |
| live_smoke_manifest_v3.json | `415e8cf649269a95...` (see live_smoke/) |

Run-twice determinism (requirement 11): candidate tables and transfer manifests
are byte-identical across two independent runs in both modes. The only
non-signed field is `generated_utc` in the candidate manifest (a documented run
timestamp, not a content-signed artifact).

## Independent validator (requirement 8)

`validate_kalshi_klax_model_contract_v3.py` does NOT import any evaluator
function. It independently re-derives (using only Python stdlib) the
event-date/contract/bracket mapping, model->contract YES probability,
partition verification, causal quote-window selection, YES/NO side conversion,
the 0.07 fee schedule, gross/net EV, candidate row keys, exclusions, outer
hashes, and the preserved model NO-GO verdict, and compares against the
evaluator's candidate tables. PASS on canonical (114/114 fail-closed) and
fixture (30/30) modes.

## Adversarial tests (requirement 9)

20 focused high-order tests execute production paths and reject: wrong
date/event mapping; ticker-only bracket assumption; inclusive/exclusive boundary
error; duplicate/missing market; pre-decision quote; quote after +30m;
close/midpoint substituted for executable ask; YES/NO side inversion; fee
mutation; refreshed outer hash with semantic corruption; duplicate output key;
source hash mismatch; and accidental promotion of the Component 3 NO-GO.

## Live integration smoke (requirement 10)

A bounded read-only smoke against the real Kalshi trade-api/v2 schema was run
using python-dotenv internally (credential PRESENCE recorded as booleans only;
no secret read/printed; no order placed). The production evaluator's
`candle_complete_bbo`, `bracket_spec`, and `parse_early_close_condition` parsed
all live market and candle payloads without error, matching the captured schema.

## Limitations

- The Component 3 held-out dates 2026-06-18/19 have no valid captured KLAX
  market payload (inventory: `contract_or_settlement_invalid`), so the canonical
  run fails closed for all 114 rows; no positive-path candidate table exists for
  those exact dates. This is the authoritative registry state, not a defect.
- The fixture positive path uses a synthetic diagnostic distribution and a
  documented fixture decision grid; it proves plumbing on real captured bytes
  and is NOT a Component 3 model output and never presented as one.
- The captured Apr 1 candle tapes were fetched under the old clock and do not
  reach the corrected (11:59 PM ET) decision window; the positive-path grid is
  tape-aligned to prove in-window selection.
- No trade-execution or settlement sample is evaluated; PnL is intentionally
  absent. This report makes no profitability claim.

## Constraints honored

No live orders; no credentials printed; no weather training; no PnL field; no
cloud backfill; no successor tasks created; Component 3 NO-GO preserved
everywhere; commit/push only of Component 4 paths.
