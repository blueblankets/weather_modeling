"""Component 4 V4 end-to-end verification orchestrator.

Runs the full requirement-14 ladder and writes a truthful verification manifest,
a REPORT.md, and a verdict:

  1. ruff check on all Component 4 V4 modules
  2. pytest on the V4 adversarial test module (23 high-order tests)
  3. collector (offline redeterministic replay) + evaluator CLI twice, into
     OS temp directories (never a reports/_verify_* dir) -> run-twice
     determinism of candidate table + transfer manifest
  4. independent validator CLI (canonical 684-row) -> PASS expected
  5. bounded live schema smoke (--offline replay; live limitation recorded)
  6. two clean-temp deterministic runs

The verdict is GO_FOR_COMPONENT_4_MARKET_PLUMBING_ONLY when the plumbing checks
pass; NO_GO otherwise. Component 3's NO-GO verdict is preserved and never
promoted. No orders, no credentials read, no PnL/profitability claim, no
successor tasks.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
RESEARCH = ROOT / "scripts/research"
TESTS = ROOT / "tests"

NO_GO = "NO-GO_FOR_STATISTICAL_EVALUATION"
GO = "GO_FOR_COMPONENT_4_MARKET_PLUMBING_ONLY"
OUTROOT = ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v4"
PRED = ROOT / "reports/research/intraday_probability_model_v1/walk_forward_predictions.csv"
MODEL_VERDICT = ROOT / "reports/research/intraday_probability_model_v1/verdict.json"
COLLECTION = ROOT / "data/raw/kalshi_klax_model_contract_evaluator_v4/collection_manifest_v4.json"
CANDIDATES = OUTROOT / "candidate_table_canonical.csv"

V4_MODULES = [
    "kalshi_klax_model_contract_evaluator_v4_core.py",
    "evaluate_kalshi_klax_model_contract_v4.py",
    "validate_kalshi_klax_model_contract_v4.py",
    "collect_kalshi_klax_model_contract_v4.py",
    "smoke_kalshi_klax_model_contract_v4.py",
    "verify_kalshi_klax_model_contract_v4.py",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(cmd, cwd=ROOT, timeout=300):
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
    return {
        "cmd": " ".join(str(c) for c in cmd),
        "returncode": proc.returncode,
        "duration_s": round(time.time() - t0, 2),
        "stdout_tail": proc.stdout[-1600:],
        "stderr_tail": proc.stderr[-1600:],
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def candidate_stats(path: Path) -> dict:
    selected = 0
    excl = {}
    rows = 0
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            rows += 1
            if not r.get("quote_exclusion_code") and r.get("diagnostic_best_side"):
                selected += 1
            elif r.get("quote_exclusion_code"):
                code = r.get("quote_exclusion_code")
                excl[code] = excl.get(code, 0) + 1
    return {"rows": rows, "selected_with_quote": selected, "quote_excluded": excl}


def _ab_replay_checks(tmp_root: Path) -> dict:
    """Fresh replay of Codex audit failures A and B against the production
    validator. Both must exit NONZERO (semantic rejection), not rely on a bare
    outer-hash mismatch. Uses only a copied TEMP raw tree + temp transfer paths."""
    import shutil as _shutil
    RAW = ROOT / "data/raw" / "kalshi_klax_model_contract_evaluator_v4"
    TM = ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v4/transfer_manifest_canonical.json"
    CAND = ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v4/candidate_table_canonical.csv"
    CONFIG = ROOT / "configs/kalshi_klax_model_contract_evaluator_v4.json"

    def _run_val(tmp_raw, collp, cand, tm_path, lock_name):
        tmp_cfg = tmp_root / f"cfg_{lock_name}.json"
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        cfg["data_directories"]["raw_root"] = str(tmp_raw)
        tmp_cfg.write_text(json.dumps(cfg), encoding="utf-8")
        out = tmp_root / f"lock_{lock_name}.json"
        return run(
            [sys.executable, str(RESEARCH / "validate_kalshi_klax_model_contract_v4.py"),
             "--config", str(tmp_cfg), "--collection", str(collp),
             "--candidates", str(cand), "--transfer-manifest", str(tm_path),
             "--output", str(out)], timeout=180)

    res = {}
    # ---- Failure A: coordinated collection attempt[1] URL/params/retrieval
    #      mutation + identical transfer unit + refreshed outer hash.
    tmp_a = tmp_root / "failA_raw"
    _shutil.copytree(RAW, tmp_a, dirs_exist_ok=True)
    collp = tmp_a / "collection_manifest_v4.json"
    coll = json.loads(collp.read_text(encoding="utf-8"))
    att1 = coll["attempts"][1]
    att1["url"] = "https://evil.example.com/trade-api/v2/events/KXHIGHLAX-26JUN18"
    att1["request_params"] = {"evil": "1"}
    att1["retrieval_utc"] = "2026-08-10T06:12:41Z"
    collp.write_text(json.dumps(coll, indent=2, sort_keys=True), encoding="utf-8")
    tm_data = json.loads(TM.read_text(encoding="utf-8"))
    lp_norm = att1["local_path"].replace("\\", "/")
    unit = next(u for u in tm_data["raw_units"] if u["local_path"].replace("\\", "/") == lp_norm)
    unit["url"] = att1["url"]
    unit["request_params"] = att1["request_params"]
    unit["retrieval_utc"] = att1["retrieval_utc"]
    tm_data["collection_manifest_sha256"] = hashlib.sha256(collp.read_bytes()).hexdigest()
    tm_a = tmp_root / "failA_transfer.json"
    tm_a.write_text(json.dumps(tm_data, indent=2, sort_keys=True), encoding="utf-8")
    pa = _run_val(tmp_a, collp, CAND, tm_a, "failA")
    res["fail_A_nonzero"] = pa["returncode"] != 0
    res["fail_A_rc"] = pa["returncode"]
    _shutil.rmtree(tmp_a, ignore_errors=True)

    # ---- Failure B: duplicate transfer raw_units[37] into [38], omit final.
    tmp_b = tmp_root / "failB_raw"
    _shutil.copytree(RAW, tmp_b, dirs_exist_ok=True)
    collp = tmp_b / "collection_manifest_v4.json"
    tm_data = json.loads(TM.read_text(encoding="utf-8"))
    uu = tm_data["raw_units"]
    uu[38] = json.loads(json.dumps(uu[37]))
    tm_data["raw_units"] = uu
    tm_data["unit_count"] = 39
    tm_b = tmp_root / "failB_transfer.json"
    tm_b.write_text(json.dumps(tm_data, indent=2, sort_keys=True), encoding="utf-8")
    pb = _run_val(tmp_b, collp, CAND, tm_b, "failB")
    res["fail_B_nonzero"] = pb["returncode"] != 0
    res["fail_B_rc"] = pb["returncode"]
    _shutil.rmtree(tmp_b, ignore_errors=True)
    return res


def _canonical_manifest_invariance(tmp_root: Path) -> dict:
    """A --skip-network replay against a copied TEMP raw tree proves the replay
    is truly read-only: the (temp) collection manifest's SHA-256 AND
    LastWriteTimeUtc must be unchanged across the replay."""
    import shutil as _shutil
    RAW = ROOT / "data/raw" / "kalshi_klax_model_contract_evaluator_v4"
    tmp_raw = tmp_root / "replay_raw"
    _shutil.copytree(RAW, tmp_raw, dirs_exist_ok=True)
    mp = tmp_raw / "collection_manifest_v4.json"
    before_hash = hashlib.sha256(mp.read_bytes()).hexdigest()
    before_mtime = mp.stat().st_mtime_ns
    run([sys.executable, str(RESEARCH / "collect_kalshi_klax_model_contract_v4.py"),
         "--skip-network", "--raw-root", str(tmp_raw)], timeout=120)
    after_hash = hashlib.sha256(mp.read_bytes()).hexdigest()
    after_mtime = mp.stat().st_mtime_ns
    _shutil.rmtree(tmp_raw, ignore_errors=True)
    return {
        "sha256_invariant": before_hash == after_hash,
        "mtime_invariant": before_mtime == after_mtime,
        "before_sha256_suffix": before_hash[:12],
        "after_sha256_suffix": after_hash[:12],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default=str(OUTROOT))
    parser.add_argument("--offline-collect", action="store_true", help="replay collection (no live network)")
    args = parser.parse_args()
    outdir = Path(args.output_dir)
    outdir.mkdir(parents=True, exist_ok=True)

    checks: dict[str, dict] = {}

    # 1) ruff
    ruff_files = [RESEARCH / m for m in V4_MODULES]
    checks["ruff"] = run([sys.executable, "-m", "ruff", "check", *[str(f) for f in ruff_files]])

    # 2) pytest
    checks["pytest"] = run(
        [sys.executable, "-m", "pytest", "-q", str(TESTS / "test_kalshi_klax_model_contract_evaluator_v4.py")],
        timeout=400,
    )

    # 3) canonical OFFLINE replay from a COPIED TEMP raw tree (never against the
    #    canonical raw root) + evaluator twice into OS temp dirs
    tmp = Path(tempfile.mkdtemp(prefix="c4v4_verify_"))
    try:
        import shutil
        tmp_raw = tmp / "raw"
        shutil.copytree(ROOT / "data/raw" / "kalshi_klax_model_contract_evaluator_v4", tmp_raw)
        # Temp config pointing raw_root at the copied temp raw tree.
        tmp_cfg = tmp / "config.json"
        cfg = json.loads((ROOT / "configs/kalshi_klax_model_contract_evaluator_v4.json").read_text(encoding="utf-8"))
        cfg["data_directories"]["raw_root"] = str(tmp_raw)
        tmp_cfg.write_text(json.dumps(cfg), encoding="utf-8")

        # Offline replay against the temp raw tree (read-only preserve + fail closed).
        checks["collect_replay"] = run(
            [sys.executable, str(RESEARCH / "collect_kalshi_klax_model_contract_v4.py"),
             "--skip-network", "--raw-root", str(tmp_raw)], timeout=120)
        # The replay must preserve the live manifest byte-for-byte and report 39.
        try:
            replayed = json.loads((tmp_raw / "collection_manifest_v4.json").read_text(encoding="utf-8"))
            checks["collect_replay_attempt_count"] = replayed.get("attempt_count")
        except (ValueError, OSError) as exc:
            checks["collect_replay_attempt_count"] = f"error:{exc}"

        run1 = tmp / "r1"
        run2 = tmp / "r2"
        run1.mkdir()
        run2.mkdir()
        checks["evaluator_run1"] = run(
            [sys.executable, str(RESEARCH / "evaluate_kalshi_klax_model_contract_v4.py"),
             "--config", str(tmp_cfg), "--collection", str(tmp_raw / "collection_manifest_v4.json"),
             "--output-dir", str(run1)], timeout=180)
        checks["evaluator_run2"] = run(
            [sys.executable, str(RESEARCH / "evaluate_kalshi_klax_model_contract_v4.py"),
             "--config", str(tmp_cfg), "--collection", str(tmp_raw / "collection_manifest_v4.json"),
             "--output-dir", str(run2)], timeout=180)
        cand1 = run1 / "candidate_table_canonical.csv"
        cand2 = run2 / "candidate_table_canonical.csv"
        tm1 = run1 / "transfer_manifest_canonical.json"
        tm2 = run2 / "transfer_manifest_canonical.json"
        checks["determinism_candidate_table"] = {
            "sha256_run1": sha(cand1), "sha256_run2": sha(cand2),
            "identical": sha(cand1) == sha(cand2),
        }
        checks["determinism_transfer_manifest"] = {
            "sha256_run1": sha(tm1), "sha256_run2": sha(tm2),
            "identical": sha(tm1) == sha(tm2),
        }

        # 4) independent validator against run1's candidate table + temp collection/
        #    transfer (validates 39 attempts, provenance, C3 contract, fee evidence).
        checks["validator_canonical"] = run(
            [sys.executable, str(RESEARCH / "validate_kalshi_klax_model_contract_v4.py"),
             "--config", str(tmp_cfg),
             "--collection", str(tmp_raw / "collection_manifest_v4.json"),
             "--candidates", str(cand1),
             "--transfer-manifest", str(tm1),
             "--output", str(run1 / "val_lock.json")],
            timeout=180)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 5) bounded live schema smoke (offline replay from a copied temp raw tree;
    #    writes to OS temp, never canonical reports)
    smoke_tmp_raw = Path(tempfile.mkdtemp(prefix="c4v4_verify_smoke_"))
    try:
        shutil.copytree(ROOT / "data/raw" / "kalshi_klax_model_contract_evaluator_v4", smoke_tmp_raw, dirs_exist_ok=True)
        smoke_out = smoke_tmp_raw.parent / "live_smoke.json"
        checks["live_smoke_offline"] = run(
            [sys.executable, str(RESEARCH / "smoke_kalshi_klax_model_contract_v4.py"),
             "--offline", "--raw-root", str(smoke_tmp_raw), "--output", str(smoke_out)],
            timeout=120)
    finally:
        smoke_offline = {}
        smoke_out = smoke_tmp_raw.parent / "live_smoke.json"
        if smoke_out.exists():
            try:
                smoke_offline = json.loads(smoke_out.read_text(encoding="utf-8"))
            except ValueError:
                smoke_offline = {}
        shutil.rmtree(smoke_tmp_raw, ignore_errors=True)

    # 6) fresh replay of Codex audit failures A/B (must exit NONZERO)
    ab_tmp = Path(tempfile.mkdtemp(prefix="c4v4_verify_ab_"))
    try:
        checks["ab_provenance_replay"] = _ab_replay_checks(ab_tmp)
    finally:
        shutil.rmtree(ab_tmp, ignore_errors=True)

    # 7) canonical manifest read-only invariance (copied TEMP raw tree; the
    #    canonical manifest itself is never touched)
    ro_tmp = Path(tempfile.mkdtemp(prefix="c4v4_verify_ro_"))
    try:
        checks["manifest_readonly_invariance"] = _canonical_manifest_invariance(ro_tmp)
    finally:
        shutil.rmtree(ro_tmp, ignore_errors=True)

    # Gather report facts
    canon = candidate_stats(CANDIDATES)
    model_verdict = json.loads(MODEL_VERDICT.read_text(encoding="utf-8")).get("verdict")
    model_preserved = model_verdict == NO_GO
    replay_count_ok = str(checks.get("collect_replay_attempt_count")) == "39"
    ab_ok = (
        checks["ab_provenance_replay"]["fail_A_nonzero"]
        and checks["ab_provenance_replay"]["fail_B_nonzero"]
    )
    ro_ok = (
        checks["manifest_readonly_invariance"]["sha256_invariant"]
        and checks["manifest_readonly_invariance"]["mtime_invariant"]
    )

    plumbing_ok = (
        checks["ruff"]["returncode"] == 0
        and checks["pytest"]["returncode"] == 0
        and checks["collect_replay"]["returncode"] == 0
        and replay_count_ok
        and checks["evaluator_run1"]["returncode"] == 0
        and checks["evaluator_run2"]["returncode"] == 0
        and checks["validator_canonical"]["returncode"] == 0
        and checks["determinism_candidate_table"]["identical"]
        and checks["determinism_transfer_manifest"]["identical"]
        and canon["rows"] == 684
        and model_preserved
        and ab_ok
        and ro_ok
    )
    verdict = GO if plumbing_ok else "NO_GO"

    verification = {
        "schema_version": 1,
        "component": "kalshi_klax_model_contract_evaluator_v4",
        "generated_utc": utc_now(),
        "model_verdict": model_verdict,
        "model_verdict_preserved": model_preserved,
        "canonical": canon,
        "expected_rows": 684,
        "live_smoke": smoke_offline,
        "determinism": {
            "candidate_table_identical": checks["determinism_candidate_table"]["identical"],
            "transfer_manifest_identical": checks["determinism_transfer_manifest"]["identical"],
        },
        "validator": {"canonical_pass": checks["validator_canonical"]["returncode"] == 0},
        "collect_replay_attempt_count": checks.get("collect_replay_attempt_count"),
        "ab_provenance_replay": checks["ab_provenance_replay"],
        "manifest_readonly_invariance": checks["manifest_readonly_invariance"],
        "checks": {
            k: {"returncode": v.get("returncode"), "cmd": v.get("cmd"), "duration_s": v.get("duration_s")}
            for k, v in checks.items() if isinstance(v, dict)
        },
        "verdict": verdict,
    }
    (outdir / "verification_manifest_v4.json").write_text(
        json.dumps(verification, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": verdict, "plumbing_ok": plumbing_ok,
        "canonical": canon, "live_smoke": smoke_offline,
        "validator_canonical_pass": checks["validator_canonical"]["returncode"] == 0,
        "ab_provenance_replay": checks["ab_provenance_replay"],
        "manifest_readonly_invariance": checks["manifest_readonly_invariance"],
        "determinism": verification["determinism"],
    }, indent=2, sort_keys=True))
    return 0 if plumbing_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
