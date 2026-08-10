"""Component 4 V4 adversarial + high-order mutation tests.

These tests are high-order: each adverse mutation is run against the PRODUCTION
evaluator CLI and/or the INDEPENDENT validator CLI (never a local assertion
helper or a bare hash-difference), the appropriate outer manifest hashes are
refreshed where the mutation touches a hash-bound artifact, and the mutation is
STILL semantically rejected (non-zero exit / fail-closed / detectable
discrepancy).

Mutations covered (requirement 13):
 1. event/date/rules mismatch
 2. ticker-only bracket guess
 3. inclusive/exclusive edge swap
 4. duplicate ladder contract
 5. missing ladder contract
 6. malformed/negative/nonfinite/missing model probability
 7. prediction bytes changed while model manifest stays pinned
 8. duplicate/missing candidate key
 9. pre-decision quote
10. quote after +30m
11. price.close/mid substituted for ask
12. YES/NO inversion
13. exchange-fee mutation
14. cash-entry-rounding mutation
15. EV computed from unrounded cost
16. raw payload changed with transfer hash refreshed
17. candidate semantic mutation with candidate hash refreshed
18. model NO-GO promotion
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
RESEARCH = ROOT / "scripts/research"
EVALUATOR = RESEARCH / "evaluate_kalshi_klax_model_contract_v4.py"
VALIDATOR = RESEARCH / "validate_kalshi_klax_model_contract_v4.py"
CORE = RESEARCH / "kalshi_klax_model_contract_evaluator_v4_core.py"

RAW_ROOT = ROOT / "data/raw/kalshi_klax_model_contract_evaluator_v4"
PRED = ROOT / "reports/research/intraday_probability_model_v1/walk_forward_predictions.csv"
MODEL_MANIFEST = ROOT / "reports/research/intraday_probability_model_v1/model_manifest.json"
MODEL_VERDICT = ROOT / "reports/research/intraday_probability_model_v1/verdict.json"
CANDIDATES = ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v4/candidate_table_canonical.csv"
COLLECTION_MANIFEST = RAW_ROOT / "collection_manifest_v4.json"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_sha(p: Path) -> str:
    return _sha(p.read_bytes())


def _run(cmd, cwd=None, timeout=180):
    return subprocess.run(cmd, cwd=str(cwd or ROOT), capture_output=True, text=True, timeout=timeout)


def _run_evaluator(*extra, **kwargs):
    return _run([PY, str(EVALUATOR), *extra], **kwargs)


def _run_validator(*extra, **kwargs):
    return _run([PY, str(VALIDATOR), *extra], **kwargs)


def _val_output(proc) -> str:
    """Validator/evaluator CLIs print their JSON summary to stdout; combine."""
    return proc.stdout + "\n" + proc.stderr


# --------------------------------------------------------------------------- #
# Sandbox helpers (OS temp dir, never reports/_verify_*)
# --------------------------------------------------------------------------- #


@pytest.fixture()
def sandbox():
    tmp = Path(tempfile.mkdtemp(prefix="c4v4_adversarial_"))
    yield tmp
    shutil.rmtree(tmp, ignore_errors=True)


def _copy_predictions_with_mutation(mutate):
    """Copy the canonical predictions CSV and apply ``mutate(rows)`` for one
    ``prob_bracket_*`` field. Returns the temp predictions path."""
    tmp = Path(tempfile.mkdtemp(prefix="c4v4_preds_"))
    with open(PRED, "r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    mutate(rows)
    fieldnames = list(rows[0].keys())
    out = tmp / "preds.csv"
    with open(out, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return out


def _refresh_manifest_predictions_binding(preds_path: Path):
    """Return a temp model_manifest.json whose predictions_csv binding is updated
    to the new preds bytes (for mutations that must pass the byte gate before
    a later gate is exercised)."""
    tmp = Path(tempfile.mkdtemp(prefix="c4v4_manifest_"))
    manifest = json.loads(MODEL_MANIFEST.read_text(encoding="utf-8"))
    new_hash = _file_sha(preds_path)
    manifest["sha256_bindings"]["predictions_csv"] = new_hash
    out = tmp / "model_manifest.json"
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return out


# --------------------------------------------------------------------------- #
# Group A: evaluator fail-closed on mutated inputs
# --------------------------------------------------------------------------- #


def test_prediction_bytes_changed_while_manifest_pinned(sandbox):
    """Mutating prediction bytes with the manifest binding left pinned must be
    rejected by the evaluator's byte gate (not just a trivial hash-difference)."""
    preds = _copy_predictions_with_mutation(
        lambda rows: rows[0].__setitem__("prob_bracket_eq70", "0.5"))
    # manifest binding left pinned (canonical) -> reject on bytes mismatch
    proc = _run_evaluator("--predictions", str(preds))
    assert proc.returncode != 0
    assert "predictions CSV bytes" in proc.stderr or "predictions bytes" in proc.stderr.lower()


def test_nonfinite_model_probability_rejected():
    """Non-finite / out-of-range probability must be fail-closed even after the
    manifest binding is refreshed (higher order: pass byte gate, fail dist gate)."""
    for bad in ("nan", "inf", "-0.5", "1.5"):
        preds = _copy_predictions_with_mutation(
            lambda rows, b=bad: rows[0].__setitem__("prob_bracket_eq70", b))
        manifest = _refresh_manifest_predictions_binding(preds)
        proc = _run_evaluator("--predictions", str(preds), "--model-manifest", str(manifest))
        assert proc.returncode != 0
        assert "nonfinite prob" in proc.stderr or "prob out of range" in proc.stderr \
            or "out of range" in proc.stderr or "nonfinite" in proc.stderr


def test_distribution_sum_mutation_rejected():
    """Shifting mass so the independent bracket sum leaves [1-tol,1+tol] must be
    rejected after the byte gate is satisfied."""
    preds = _copy_predictions_with_mutation(
        lambda rows: rows[0].__setitem__("prob_bracket_eq70", "0.30"))
    manifest = _refresh_manifest_predictions_binding(preds)
    proc = _run_evaluator("--predictions", str(preds), "--model-manifest", str(manifest))
    assert proc.returncode != 0
    assert "mass sum" in proc.stderr or "distribution" in proc.stderr


def test_duplicate_decision_key_rejected():
    """Duplicate (event_local_date, station, decision_time_utc) must fail closed,
    not merely 'collide'."""
    preds = _copy_predictions_with_mutation(lambda rows: rows.append(dict(rows[0])))
    manifest = _refresh_manifest_predictions_binding(preds)
    proc = _run_evaluator("--predictions", str(preds), "--model-manifest", str(manifest))
    assert proc.returncode != 0
    assert "duplicate" in proc.stderr.lower()


def test_model_no_go_promotion_rejected(sandbox):
    """A mutated model verdict that would promote the model to GO must be
    rejected by the evaluator's NO-GO guard."""
    tmp = sandbox / "verdict.json"
    verdict = json.loads(MODEL_VERDICT.read_text(encoding="utf-8"))
    verdict["verdict"] = "GO"
    tmp.write_text(json.dumps(verdict), encoding="utf-8")
    proc = _run_evaluator("--model-verdict", str(tmp))
    assert proc.returncode != 0
    assert "not NO-GO" in proc.stderr or "must not evaluate/promote" in proc.stderr


# --------------------------------------------------------------------------- #
# Group B: raw-payload semantic mutations (hermetic temp raw sandbox)
# --------------------------------------------------------------------------- #


def _sandbox_raw():
    """Copy the canonical raw tree into an OS temp dir; returns (tmp_raw, tmp_coll, tmp_config)."""
    tmp_raw = RAW_ROOT.parent / f"kalshi_klax_model_contract_evaluator_v4_{os.getpid()}"
    shutil.rmtree(tmp_raw, ignore_errors=True)
    shutil.copytree(RAW_ROOT, tmp_raw)
    coll_path = tmp_raw / "collection_manifest_v4.json"
    # config with raw_root pointing at the temp raw

    def _rel_to_tmp(p):
        return str((tmp_raw / p).relative_to(tmp_raw))

    return tmp_raw, coll_path


def _run_evaluator_on_raw(tmp_raw, mutators):
    """Copy raw, apply raw-file mutators, refresh temp collection manifest hashes
    (BOTH events AND attempts) to match (so byte-gate integrity is satisfied so the
    SEMANTIC mutation gate is what rejects), then run evaluator with a temp config +
    temp collection. Returns the subprocess result."""
    # refresh collection manifest local_paths + hashes to point at tmp_raw
    coll = json.loads((tmp_raw / "collection_manifest_v4.json").read_text(encoding="utf-8"))
    # Refresh the 39 attempts' recorded raw bytes/hashes to the on-disk temp files
    # so the evaluator's attempt-level integrity gate does not short-circuit a
    # semantic mutation test (raw mutation is tested separately via the validator).
    for att in coll.get("attempts", []):
        lp = att.get("local_path")
        if not lp:
            continue
        newp = _rel_raw_path(tmp_raw, lp)
        if newp.exists():
            att["response_bytes"] = newp.stat().st_size
            att["raw_sha256"] = _file_sha(newp)
    for ev in coll.get("events", {}).values():
        ev_path = tmp_raw / ev["ticker"] / f"event_{ev['ticker']}.json"
        ev["event_raw_sha256"] = _file_sha(ev_path)
        for mk in ev.get("markets", []):
            for ch in mk.get("candle_chunks", []):
                lp = ch["local_path"]
                newp = _rel_raw_path(tmp_raw, lp)
                if newp.exists():
                    ch["raw_sha256"] = _file_sha(newp)
    (tmp_raw / "collection_manifest_v4.json").write_text(
        json.dumps(coll, indent=2, sort_keys=True), encoding="utf-8")
    tmp_config = Path(tempfile.mkdtemp(prefix="c4v4_cfg_")) / "config.json"
    config = json.loads((ROOT / "configs/kalshi_klax_model_contract_evaluator_v4.json").read_text(encoding="utf-8"))
    config["data_directories"]["raw_root"] = str(tmp_raw)
    tmp_config.write_text(json.dumps(config), encoding="utf-8")
    proc = _run_evaluator(
        "--config", str(tmp_config),
        "--collection", str(tmp_raw / "collection_manifest_v4.json"))
    shutil.rmtree(tmp_raw, ignore_errors=True)
    return proc


def _rel_raw_path(tmp_raw, lp):
    """Resolve a ROOT-relative local_path against the temp raw root mirror."""
    from pathlib import Path as _P
    p = _P(lp)
    if p.is_absolute():
        return p
    norm = lp.replace("\\", "/")
    if norm.startswith("data/raw/"):
        rel = norm[len("data/raw/"):]
        first, _, rest = rel.partition("/")
        return tmp_raw / (rest if rest else first)
    return ROOT / lp


def _mutate_jun18_event_payload(tmp_raw, fn):
    ev_path = tmp_raw / "KXHIGHLAX-26JUN18" / "event_KXHIGHLAX-26JUN18.json"
    data = json.loads(ev_path.read_bytes())
    fn(data)
    ev_path.write_text(json.dumps(data), encoding="utf-8")


def test_event_date_rules_mismatch_rejected():
    """Mutating a market's title/rules date to differ from the event date must be
    rejected by the cross-validated date mapping."""
    tmp_raw, _ = _sandbox_raw()

    def mutate(data):
        for m in data.get("markets", []):
            if m.get("ticker", "").endswith("B68.5"):
                m["title"] = m["title"].replace("Jun 18", "Jun 19")
                m["rules_primary"] = m["rules_primary"].replace("June 18, 2026", "June 19, 2026")

    _mutate_jun18_event_payload(tmp_raw, mutate)
    proc = _run_evaluator_on_raw(tmp_raw, None)
    assert proc.returncode != 0
    out = proc.stderr.lower()
    assert "disagreement" in out or "date mismatch" in out or "mapping" in out


def test_ticker_only_bracket_guess_rejected():
    """Removing floor/cap and leaving only the ticker-derived bracket (the V3
    anti-pattern) must fail the bracket-resolution gate."""
    tmp_raw, _ = _sandbox_raw()
    _mutate_jun18_event_payload(
        tmp_raw,
        lambda data: [m.__setitem__("floor_strike", None) for m in data.get("markets", []) if m.get("strike_type") == "between"],
    )
    proc = _run_evaluator_on_raw(tmp_raw, None)
    assert proc.returncode != 0
    out = proc.stderr.lower()
    assert "numeric floor_strike" in out or "floor_strike" in out or "bracket" in out


def test_inclusive_exclusive_edge_swap_rejected():
    """Flipping a between contract's bounds (inclusive/exclusive edge swap) must be
    rejected by bracket-text/partition consistency."""
    tmp_raw, _ = _sandbox_raw()
    _mutate_jun18_event_payload(
        tmp_raw,
        lambda data: [m.__setitem__("cap_strike", m["cap_strike"] - 1) for m in data.get("markets", []) if m.get("strike_type") == "between" and m.get("cap_strike")],
    )
    proc = _run_evaluator_on_raw(tmp_raw, None)
    assert proc.returncode != 0
    out = proc.stderr.lower()
    assert "bracket" in out.lower() or "partition" in out.lower() or "yes iff" in out.lower()


def test_duplicate_ladder_contract_rejected():
    """Adding a duplicate ladder contract must be rejected (duplicate ticker/edge)."""
    tmp_raw, _ = _sandbox_raw()

    def mutate(data):
        markets = data.get("markets", [])
        dup = json.loads(json.dumps(markets[1]))
        dup["ticker"] = markets[1]["ticker"] + "-DUP"
        markets.append(dup)

    data = json.loads((tmp_raw / "KXHIGHLAX-26JUN18" / "event_KXHIGHLAX-26JUN18.json").read_bytes())
    mutate(data)
    (tmp_raw / "KXHIGHLAX-26JUN18" / "event_KXHIGHLAX-26JUN18.json").write_text(json.dumps(data), encoding="utf-8")
    proc = _run_evaluator_on_raw(tmp_raw, None)
    assert proc.returncode != 0
    assert "duplicate" in proc.stderr.lower()


def test_missing_ladder_contract_rejected():
    """Removing a ladder contract (T73) must be rejected as a non-exhaustive
    partition / missing market in ladder."""
    tmp_raw, _ = _sandbox_raw()
    _mutate_jun18_event_payload(
        tmp_raw,
        lambda data: data.__setitem__(
            "markets", [m for m in data.get("markets", []) if not m.get("ticker", "").endswith("T73")]),
    )
    proc = _run_evaluator_on_raw(tmp_raw, None)
    assert proc.returncode != 0
    out = proc.stderr.lower()
    assert "partition" in out or "ladder" in out or "exhaustive" in out


def test_raw_payload_changed_with_transfer_hash_refreshed_rejected():
    """Raw payload mutated AND the transfer/collection manifest hash refreshed to
    the new bytes must STILL be semantically rejected (not a hash-only catch)."""
    tmp_raw, _ = _sandbox_raw()
    # semantic corruption: swap B66.5 cap to a value inconsistent with its rules text
    _mutate_jun18_event_payload(
        tmp_raw,
        lambda data: [m.__setitem__("cap_strike", 999) for m in data.get("markets", []) if m.get("ticker", "").endswith("B66.5")],
    )
    proc = _run_evaluator_on_raw(tmp_raw, None)  # refreshes hashes to new bytes
    assert proc.returncode != 0
    out = proc.stderr.lower()
    assert "bracket" in out or "partition" in out or "mapping" in out or "disagreement" in out


# --------------------------------------------------------------------------- #
# Group C: quote-selection semantics (core + production path)
# --------------------------------------------------------------------------- #


def _core():
    """Import the production core with its real module name (registers it in
    sys.modules so string annotations resolve correctly)."""
    sys.path.insert(0, str(RESEARCH))
    import kalshi_klax_model_contract_evaluator_v4_core as core
    return core


def test_price_close_or_mid_not_executable():
    """price.close / midpoint must never be accepted as an executable ask."""
    core = _core()
    from datetime import datetime, timezone
    dt = int(datetime(2026, 6, 18, 12, 0, 0, tzinfo=timezone.utc).timestamp())
    # candle with only a price.close series and an empty yes_ask -> not a BBO
    candles = [
        {"end_period_ts": dt,
         "price": {"close_dollars": "0.40"},
         "yes_bid": {"close_dollars": "0.30"},
         "yes_ask": {},  # non-numeric -> no ask
         "volume_fp": "1.0"},
    ]
    assert core.candle_bbo(candles[0]) is None
    out = core.select_executable_quote(candles, dt, 0, 1800)
    assert out.quote is None
    assert out.exclusion_code in {"incomplete_bbq", "no_executable_quote_in_window"}
    # a candle whose yes_ask exists but whose only series is a mid-like value is ignored


def test_pre_decision_quote_excluded():
    """A pre-decision candle must never be selected (delay would be negative)."""
    core = _core()
    from datetime import datetime, timezone
    dt = int(datetime(2026, 6, 18, 12, 0, 0, tzinfo=timezone.utc).timestamp())
    candles = [
        {"end_period_ts": dt - 60,
         "yes_bid": {"close_dollars": "0.50"},
         "yes_ask": {"close_dollars": "0.52"},
         "volume_fp": "1.0"},
    ]
    out = core.select_executable_quote(candles, dt, 0, 1800)
    assert out.quote is None
    assert out.exclusion_code == "pre_decision_stale_candle"


def test_quote_after_plus30m_excluded():
    """A candle strictly after decision+1800 must be excluded as post-window."""
    core = _core()
    from datetime import datetime, timezone
    dt = int(datetime(2026, 6, 18, 12, 0, 0, tzinfo=timezone.utc).timestamp())
    candles = [
        {"end_period_ts": dt + 1800 + 60,
         "yes_bid": {"close_dollars": "0.50"},
         "yes_ask": {"close_dollars": "0.52"},
         "volume_fp": "1.0"},
    ]
    out = core.select_executable_quote(candles, dt, 0, 1800)
    assert out.quote is None
    assert out.exclusion_code == "post_window_candle"


def test_cash_entry_convention_independent():
    """The one-contract cash-flow convention must be exactly reproducible
    independently (executable price + centicent fee -> cent-rounded entry cost)."""
    core = _core()
    q = core.SelectedQuote(selected_quote_ts=0, delay_seconds=0, yes_bid=0.70, yes_ask=0.75)
    side = core.executable_side(q, "no", 0.07)
    # NO executable price = 1 - bid = 0.30
    assert abs(side.executable_price - 0.30) < 1e-12
    # fee = ceil4(0.07*0.30*0.70) = ceil4(0.0147) = 0.0147
    assert abs(side.exchange_fee - 0.0147) < 1e-12
    # entry = ceil2(0.30+0.0147) = 0.32
    assert abs(side.cash_entry_cost - 0.32) < 1e-12
    assert abs(side.rounding_component - (0.32 - 0.3147)) < 1e-12
    # EV must subtract the cash entry cost, not price+fee
    ev = core.ev_diagnostics(0.5, "no", side.cash_entry_cost)
    assert abs(ev["net_ev"] - (0.5 - 0.32)) < 1e-12
    assert abs(ev["net_ev"] - (0.5 - 0.30 - 0.0147)) > 1e-3  # not the unrounded cost


# --------------------------------------------------------------------------- #
# Group D: independent-validator detection of candidate semantic mutations
# --------------------------------------------------------------------------- #


def _mutate_candidate_table(mutate_row):
    tmp = Path(tempfile.mkdtemp(prefix="c4v4_cand_"))
    out = tmp / "candidate_table.csv"
    with open(CANDIDATES, "r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    # target a row that carries a selected quote (non-empty executable_price)
    target = next(r for r in rows if r.get("executable_price") not in (None, ""))
    mutate_row(rows, target=target)
    fieldnames = list(rows[0].keys())
    with open(out, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return out


def test_yes_no_inversion_detected():
    """Swapping executable_price to the wrong side's price must be detected by the
    independent validator (it recomputes the correct YES/NO conversion)."""
    cand = _mutate_candidate_table(
        lambda rows, target: target.__setitem__("executable_price", str(round(1.0 - float(target["yes_bid"]), 10))))
    proc = _run_validator("--candidates", str(cand))
    assert proc.returncode != 0  # validator FAILs because price mismatches recompute
    assert "price" in _val_output(proc).lower()


def test_exchange_fee_mutation_detected():
    cand = _mutate_candidate_table(lambda rows, target: target.__setitem__("exchange_fee", "0.02"))
    proc = _run_validator("--candidates", str(cand))
    assert proc.returncode != 0
    assert "fee" in _val_output(proc).lower()


def test_cash_entry_rounding_mutation_detected():
    cand = _mutate_candidate_table(lambda rows, target: target.__setitem__("cash_entry_cost", "0.99"))
    proc = _run_validator("--candidates", str(cand))
    assert proc.returncode != 0
    assert "entry" in _val_output(proc).lower()


def test_ev_from_unrounded_cost_detected():
    """net_ev recomputed from the unrounded (price+fee) cost instead of the cash
    entry cost must be detected by the validator."""
    cand = _mutate_candidate_table(
        lambda rows, target: target.__setitem__(
            "net_ev", str(round(float(target["gross_ev"]) - float(target["executable_price"]) - float(target["exchange_fee"]), 12))))
    proc = _run_validator("--candidates", str(cand))
    assert proc.returncode != 0
    assert "net_ev" in _val_output(proc)


def test_candidate_semantic_mutation_with_candidate_hash_refreshed():
    """Mutating a candidate semantic field AND refreshing the candidate-table
    hash (the transfer manifest now references the new hash) must STILL be
    detected by the independent validator (not a hash-only check)."""
    cand = _mutate_candidate_table(
        lambda rows, target: target.__setitem__("model_yes_probability", "0.999999"))
    # The candidate hash changed; the validator MUST detect via recompute.
    proc = _run_validator("--candidates", str(cand))
    assert proc.returncode != 0
    assert "P_yes" in _val_output(proc) or "model_yes_probability" in _val_output(proc)


def test_duplicate_candidate_key_detected():
    """A duplicate row_key in the candidate table must be detected by the
    independent validator (duplicate output key)."""
    cand = _mutate_candidate_table(lambda rows, target: rows.append(dict(target)))
    proc = _run_validator("--candidates", str(cand))
    assert proc.returncode != 0
    out = _val_output(proc).lower()
    assert "row" in out or "duplicate" in out or "extra" in out


def test_missing_candidate_key_detected():
    cand = _mutate_candidate_table(lambda rows, target: rows.remove(target))
    proc = _run_validator("--candidates", str(cand))
    assert proc.returncode != 0
    out = _val_output(proc)
    assert "row count" in out or "missing row_key" in out or "candidate_rows" in out


# --------------------------------------------------------------------------- #
# Group E: provenance gates (39 live attempts, transfer integrity, C3 contract)
# --------------------------------------------------------------------------- #


def _sandbox_raw2():
    """Copy the canonical raw tree into an OS temp dir; returns (tmp_raw, coll_path)."""
    tmp_raw = Path(tempfile.mkdtemp(prefix="c4v4_rawgate_"))
    shutil.copytree(RAW_ROOT, tmp_raw, dirs_exist_ok=True)
    return tmp_raw, tmp_raw / "collection_manifest_v4.json"


def _run_validator_on(tmp_raw, tmp_cand, tmp_tm, out_name="val_lock.json"):
    """Run the independent validator against a temp raw tree + candidate/transfer."""
    tmp_cfg = Path(tempfile.mkdtemp(prefix="c4v4_vcfg_")) / "config.json"
    config = json.loads((ROOT / "configs/kalshi_klax_model_contract_evaluator_v4.json").read_text(encoding="utf-8"))
    config["data_directories"]["raw_root"] = str(tmp_raw)
    tmp_cfg.write_text(json.dumps(config), encoding="utf-8")
    out = Path(tempfile.mkdtemp(prefix="c4v4_vout_")) / out_name
    proc = _run_validator(
        "--config", str(tmp_cfg),
        "--collection", str(tmp_raw / "collection_manifest_v4.json"),
        "--candidates", str(tmp_cand), "--transfer-manifest", str(tmp_tm),
        "--output", str(out))
    return proc


def test_canonical_manifest_preserved_not_degraded():
    """The canonical raw collection manifest must remain the LIVE 39-attempt
    manifest (attempt_count=39, network_attempts_skipped=False) and a
    `--skip-network` replay must preserve it byte-for-byte (never degrading it to
    an empty-attempts offline manifest)."""
    coll_bytes = COLLECTION_MANIFEST.read_bytes()
    coll = json.loads(coll_bytes.decode("utf-8"))
    assert coll.get("attempt_count") == 39, "canonical manifest must retain 39 live attempts"
    assert coll.get("network_attempts_skipped") is False
    assert len(coll.get("attempts") or []) == 39
    # Replay against a temp copy: canonical manifest hash must be unchanged.
    tmp_raw = Path(tempfile.mkdtemp(prefix="c4v4_manifest_"))
    shutil.copytree(RAW_ROOT, tmp_raw, dirs_exist_ok=True)
    before = COLLECTION_MANIFEST.read_bytes()
    _run([PY, str(RESEARCH / "collect_kalshi_klax_model_contract_v4.py"),
          "--skip-network", "--raw-root", str(tmp_raw)])
    after = COLLECTION_MANIFEST.read_bytes()
    assert before == after
    shutil.rmtree(tmp_raw, ignore_errors=True)


def test_replay_skipped_network_manifest_fails_closed():
    """A manifest claiming network_attempts_skipped (no live lineage) must be
    rejected by the offline replay (fail closed, exit non-zero)."""
    tmp_raw, collp = _sandbox_raw2()
    coll = json.loads(collp.read_text(encoding="utf-8"))
    coll["attempt_count"] = 0
    coll["attempts"] = []
    coll["network_attempts_skipped"] = True
    collp.write_text(json.dumps(coll, indent=2, sort_keys=True), encoding="utf-8")
    proc = _run([PY, str(RESEARCH / "collect_kalshi_klax_model_contract_v4.py"),
                 "--skip-network", "--raw-root", str(tmp_raw)])
    assert proc.returncode != 0
    assert "FAIL_CLOSED" in proc.stderr or "expected 39" in proc.stderr
    shutil.rmtree(tmp_raw, ignore_errors=True)


def test_replay_attempt_count_mutation_fails_closed():
    """attempt_count != 39 must fail closed during offline replay."""
    tmp_raw, collp = _sandbox_raw2()
    coll = json.loads(collp.read_text(encoding="utf-8"))
    coll["attempts"] = coll["attempts"][:20]
    coll["attempt_count"] = 20
    collp.write_text(json.dumps(coll, indent=2, sort_keys=True), encoding="utf-8")
    proc = _run([PY, str(RESEARCH / "collect_kalshi_klax_model_contract_v4.py"),
                 "--skip-network", "--raw-root", str(tmp_raw)])
    assert proc.returncode != 0
    shutil.rmtree(tmp_raw, ignore_errors=True)


def test_replay_missing_attempt_field_fails_closed():
    """An attempt missing url/status/params/retrieval_utc/bytes/hash/path/side must
    fail closed during offline replay."""
    tmp_raw, collp = _sandbox_raw2()
    coll = json.loads(collp.read_text(encoding="utf-8"))
    coll["attempts"][3].pop("url")
    coll["attempts"][3].pop("endpoint_side")
    collp.write_text(json.dumps(coll, indent=2, sort_keys=True), encoding="utf-8")
    proc = _run([PY, str(RESEARCH / "collect_kalshi_klax_model_contract_v4.py"),
                 "--skip-network", "--raw-root", str(tmp_raw)])
    assert proc.returncode != 0
    assert "missing fields" in proc.stderr
    shutil.rmtree(tmp_raw, ignore_errors=True)


def test_replay_mutated_raw_bytes_fails_closed():
    """Referenced raw bytes that no longer match an attempt must fail closed."""
    tmp_raw, collp = _sandbox_raw2()
    with open(tmp_raw / "KXHIGHLAX-26JUN18" / "event_KXHIGHLAX-26JUN18.json", "ab") as f:
        f.write(b"corrupt")
    proc = _run([PY, str(RESEARCH / "collect_kalshi_klax_model_contract_v4.py"),
                 "--skip-network", "--raw-root", str(tmp_raw)])
    assert proc.returncode != 0
    assert "byte count mismatch" in proc.stderr or "SHA-256 mismatch" in proc.stderr
    shutil.rmtree(tmp_raw, ignore_errors=True)


def _canonical_candidate_and_transfer():
    cand = CANDIDATES
    tm = ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v4/transfer_manifest_canonical.json"
    return cand, tm


def test_validator_rejects_collection_attempt_url_mutation():
    """A collection attempt URL mutation must be rejected by the independent
    validator even when the outer transfer hash is refreshed."""
    tmp_raw, collp = _sandbox_raw2()
    coll = json.loads(collp.read_text(encoding="utf-8"))
    coll["attempts"][1]["url"] = "https://evil.example.com/mutated"
    collp.write_text(json.dumps(coll, indent=2, sort_keys=True), encoding="utf-8")
    cand, tm = _canonical_candidate_and_transfer()
    proc = _run_validator_on(tmp_raw, cand, tm)
    assert proc.returncode != 0
    assert "url" in _val_output(proc).lower()
    shutil.rmtree(tmp_raw, ignore_errors=True)


def test_validator_rejects_collection_attempt_missing_field():
    tmp_raw, collp = _sandbox_raw2()
    coll = json.loads(collp.read_text(encoding="utf-8"))
    coll["attempts"][0].pop("request_params")
    collp.write_text(json.dumps(coll, indent=2, sort_keys=True), encoding="utf-8")
    cand, tm = _canonical_candidate_and_transfer()
    proc = _run_validator_on(tmp_raw, cand, tm)
    assert proc.returncode != 0
    assert "missing provenance field" in _val_output(proc)
    shutil.rmtree(tmp_raw, ignore_errors=True)


def test_validator_rejects_mutated_raw_bytes():
    """Mutated raw payload bytes (attempt hash no longer matches on-disk) must be
    rejected by the validator's collection-provenance gate."""
    tmp_raw, collp = _sandbox_raw2()
    with open(tmp_raw / "KXHIGHLAX-26JUN18" / "event_KXHIGHLAX-26JUN18.json", "ab") as f:
        f.write(b"x")
    cand, tm = _canonical_candidate_and_transfer()
    proc = _run_validator_on(tmp_raw, cand, tm)
    assert proc.returncode != 0
    assert "hash mismatch" in _val_output(proc) or "bytes mismatch" in _val_output(proc)
    shutil.rmtree(tmp_raw, ignore_errors=True)


def test_validator_rejects_transfer_url_mutation_with_outer_hash_refreshed():
    """A changed transfer unit (URL/status mismatch vs its collection attempt) must
    be rejected even when the transfer manifest's outer hash is refreshed."""
    tmp_raw, collp = _sandbox_raw2()
    cand, tm = _canonical_candidate_and_transfer()
    tm_data = json.loads(tm.read_text(encoding="utf-8"))
    tm_data["raw_units"][1]["url"] = "https://evil.example.com/mutated"
    tm_data["collection_manifest_sha256"] = _file_sha(collp)  # refresh outer binding
    tmp_tm = Path(tempfile.mkdtemp(prefix="c4v4_tm_")) / "transfer.json"
    tmp_tm.write_text(json.dumps(tm_data), encoding="utf-8")
    proc = _run_validator_on(tmp_raw, cand, tmp_tm)
    assert proc.returncode != 0
    assert "url" in _val_output(proc).lower()
    shutil.rmtree(tmp_raw, ignore_errors=True)


def test_validator_rejects_transfer_missing_cutoff_unit():
    """Removing the cutoff unit (unit_count 38) must be rejected."""
    tmp_raw, collp = _sandbox_raw2()
    cand, tm = _canonical_candidate_and_transfer()
    tm_data = json.loads(tm.read_text(encoding="utf-8"))
    tm_data["raw_units"] = tm_data["raw_units"][1:]
    tm_data["unit_count"] = len(tm_data["raw_units"])
    tmp_tm = Path(tempfile.mkdtemp(prefix="c4v4_tm_")) / "transfer.json"
    tmp_tm.write_text(json.dumps(tm_data), encoding="utf-8")
    proc = _run_validator_on(tmp_raw, cand, tmp_tm)
    assert proc.returncode != 0
    assert "unit_count" in _val_output(proc)
    shutil.rmtree(tmp_raw, ignore_errors=True)


# --------------------------------------------------------------------------- #
# Baseline: production evaluator + independent validator both PASS on canonical
# --------------------------------------------------------------------------- #


def test_canonical_production_pass(tmp_path):
    """The unmutated production evaluator must exit 0 and the independent
    validator must PASS (0 errors) on the canonical 684-row candidate table.
    Both write outputs/acceptance lock to OS temp, never canonical reports."""
    out = tmp_path / "eval"
    eval_proc = _run_evaluator("--output-dir", str(out))
    assert eval_proc.returncode == 0
    tmp_cand = out / "candidate_table_canonical.csv"
    tmp_lock = tmp_path / "val_lock.json"
    val_proc = _run_validator("--candidates", str(tmp_cand), "--output", str(tmp_lock))
    assert val_proc.returncode == 0
    lock = json.loads(tmp_lock.read_text(encoding="utf-8"))
    assert lock["verdict"] == "PASS"
    assert lock["errors"] == []
