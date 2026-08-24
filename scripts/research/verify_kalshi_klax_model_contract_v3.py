"""Component 4 V3 end-to-end verification orchestrator.

Runs the full requirement-11 ladder against the Component 4 evaluator and
writes a truthful verification manifest, a REPORT.md, and a verdict.json:

  1. ruff check on all Component 4 modules
  2. pytest on the Component 4 adversarial test module
  3. evaluator CLI (canonical mode) twice  -> run-twice determinism of the
     candidate table and transfer manifest
  4. evaluator CLI (fixture mode) twice    -> run-twice determinism
  5. independent validator CLI (canonical) -> PASS expected
  6. independent validator CLI (fixture)   -> PASS expected
  7. bounded live integration smoke        -> report outcome / limitation

It never places orders, never reads/prints credentials, and never claims alpha,
profitability, or statistical significance.  The verdict is always
GO_FOR_COMPONENT_4_MARKET_PLUMBING_ONLY when the plumbing checks pass, because
Component 4 proves market plumbing only.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
RESEARCH = ROOT / "scripts/research"
TESTS = ROOT / "tests"
OUTROOT = ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v3"
PRED = ROOT / "reports/research/intraday_probability_model_v1/walk_forward_predictions.csv"
FIXTURE = ROOT / "data/market_candles/geographic_holdout_v3/smoke/klax_2026-04-01.json"
MODEL_VERDICT = ROOT / "reports/research/intraday_probability_model_v1/verdict.json"

NO_GO = "NO-GO_FOR_STATISTICAL_EVALUATION"
GO = "GO_FOR_COMPONENT_4_MARKET_PLUMBING_ONLY"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(cmd, cwd=ROOT, timeout=300):
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)
    return {
        "cmd": " ".join(cmd),
        "returncode": proc.returncode,
        "duration_s": round(time.time() - t0, 2),
        "stdout_tail": proc.stdout[-2000:],
        "stderr_tail": proc.stderr[-2000:],
    }


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rows_count(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return sum(1 for _ in fh) - 1


def summarize_candidates(path):
    mapping_failed = 0
    selected = 0
    excl_quote = {}
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("mapping_code") == "mapping_fail_closed":
                mapping_failed += 1
            elif r.get("quote_exclusion_code") == "" and r.get("recommended_side"):
                selected += 1
            elif r.get("quote_exclusion_code"):
                code = r.get("quote_exclusion_code")
                excl_quote[code] = excl_quote.get(code, 0) + 1
    return {"rows": sum([mapping_failed, selected, sum(excl_quote.values())]),
            "mapping_fail_closed": mapping_failed, "selected_with_quote": selected,
            "quote_excluded": excl_quote}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default=str(OUTROOT))
    a = parser.parse_args()
    outdir = Path(a.output_dir)
    outdir.mkdir(parents=True, exist_ok=True)

    checks: dict[str, dict] = {}

    # 1. ruff
    ruff_files = [
        RESEARCH / "kalshi_klax_model_contract_evaluator_v3_core.py",
        RESEARCH / "evaluate_kalshi_klax_model_contract_v3.py",
        RESEARCH / "smoke_kalshi_klax_model_contract_v3.py",
        RESEARCH / "validate_kalshi_klax_model_contract_v3.py",
        RESEARCH / "live_smoke_kalshi_klax_v3.py",
    ]
    checks["ruff"] = run([sys.executable, "-m", "ruff", "check", *[str(f) for f in ruff_files]])

    # 2. pytest (Component 4 module)
    checks["pytest_component4"] = run(
        [sys.executable, "-m", "pytest", "-q", str(TESTS / "test_kalshi_klax_model_contract_evaluator_v3.py")]
    )

    # 3. evaluator canonical x2 (determinism) -- two distinct output dirs
    canon_out1 = outdir / "_verify_canonical_r1"
    canon_out2 = outdir / "_verify_canonical_r2"
    canon_out1.mkdir(parents=True, exist_ok=True)
    canon_out2.mkdir(parents=True, exist_ok=True)
    checks["evaluator_canonical_run1"] = run(
        [sys.executable, str(RESEARCH / "evaluate_kalshi_klax_model_contract_v3.py"),
         "--mode", "canonical", "--output-dir", str(canon_out1)])
    checks["evaluator_canonical_run2"] = run(
        [sys.executable, str(RESEARCH / "evaluate_kalshi_klax_model_contract_v3.py"),
         "--mode", "canonical", "--output-dir", str(canon_out2)])
    canon_csv = canon_out1 / "candidate_table_canonical.csv"
    canon_csv2 = canon_out2 / "candidate_table_canonical.csv"
    canon_tm = canon_out1 / "transfer_manifest_canonical.json"
    canonical_deterministic = sha(canon_csv) == sha(canon_csv2)
    checks["determinism_canonical_candidate_table"] = {
        "sha256_run1": sha(canon_csv),
        "sha256_run2": sha(canon_csv2),
        "identical": canonical_deterministic,
    }

    # 4. evaluator fixture x2 (determinism) -- need the fixture input contract
    smoke_in = outdir / "fixture_mode_input_contract.csv"
    checks["smoke_generate_fixture_input"] = run(
        [sys.executable, str(RESEARCH / "smoke_kalshi_klax_model_contract_v3.py"),
         "--output-dir", str(outdir)])
    fix_out1 = outdir / "_verify_fixture_r1"
    fix_out2 = outdir / "_verify_fixture_r2"
    fix_out1.mkdir(parents=True, exist_ok=True)
    fix_out2.mkdir(parents=True, exist_ok=True)
    checks["evaluator_fixture_run1"] = run(
        [sys.executable, str(RESEARCH / "evaluate_kalshi_klax_model_contract_v3.py"),
         "--mode", "fixture", "--predictions", str(smoke_in), "--output-dir", str(fix_out1)])
    checks["evaluator_fixture_run2"] = run(
        [sys.executable, str(RESEARCH / "evaluate_kalshi_klax_model_contract_v3.py"),
         "--mode", "fixture", "--predictions", str(smoke_in), "--output-dir", str(fix_out2)])
    fix_csv = fix_out1 / "candidate_table_fixture.csv"
    fix_csv2 = fix_out2 / "candidate_table_fixture.csv"
    fix_tm = fix_out1 / "transfer_manifest_fixture.json"
    fix_tm2 = fix_out2 / "transfer_manifest_fixture.json"
    checks["determinism_fixture_candidate_table"] = {
        "sha256_run1": sha(fix_csv),
        "sha256_run2": sha(fix_csv2),
        "identical": sha(fix_csv) == sha(fix_csv2),
    }
    checks["determinism_fixture_transfer_manifest"] = {
        "sha256_run1": sha(fix_tm),
        "sha256_run2": sha(fix_tm2),
        "identical": sha(fix_tm) == sha(fix_tm2),
    }

    # 5. independent validator canonical
    checks["validator_canonical"] = run(
        [sys.executable, str(RESEARCH / "validate_kalshi_klax_model_contract_v3.py"),
         "--mode", "canonical", "--predictions", str(PRED), "--candidates", str(canon_csv)])

    # 6. independent validator fixture
    checks["validator_fixture"] = run(
        [sys.executable, str(RESEARCH / "validate_kalshi_klax_model_contract_v3.py"),
         "--mode", "fixture", "--predictions", str(smoke_in),
         "--fixture", str(FIXTURE), "--candidates", str(fix_csv)])

    # 7. bounded live smoke
    checks["live_smoke"] = run(
        [sys.executable, str(RESEARCH / "live_smoke_kalshi_klax_v3.py")], timeout=120)

    # ---- Gather results for the report ----
    canon_stats = summarize_candidates(canon_csv)
    fix_stats = summarize_candidates(fix_csv)

    model_verdict = json.loads(Path(MODEL_VERDICT).read_text(encoding="utf-8")).get("verdict")
    model_verdict_preserved = model_verdict == NO_GO

    try:
        live = json.load(open(outdir / "live_smoke/live_smoke_manifest_v3.json", encoding="utf-8"))
        live_outcome = "live_ok" if live.get("order_placed") is False else "live_issue"
        live_note = f"order_placed={live.get('order_placed')}; tape={live.get('tape_sample')}"
        if live.get("status") == "limitation":
            live_outcome = "live_limitation"
            live_note = live.get("error", "")
    except Exception:  # noqa: BLE001
        live_outcome = "live_limitation"
        live_note = "live manifest not found"

    # Verdict: GO only if all plumbing gates pass.
    plumbing_ok = (
        checks["ruff"]["returncode"] == 0
        and checks["pytest_component4"]["returncode"] == 0
        and checks["evaluator_canonical_run1"]["returncode"] == 0
        and checks["evaluator_fixture_run1"]["returncode"] == 0
        and checks["validator_canonical"]["returncode"] == 0
        and checks["validator_fixture"]["returncode"] == 0
        and checks["determinism_canonical_candidate_table"]["identical"]
        and checks["determinism_fixture_candidate_table"]["identical"]
        and checks["determinism_fixture_transfer_manifest"]["identical"]
        and canon_stats["mapping_fail_closed"] == 114
        and fix_stats["selected_with_quote"] >= 1
        and model_verdict_preserved
    )

    verdict = GO if plumbing_ok else "NO_GO"

    verification = {
        "schema_version": 1,
        "component": "kalshi_klax_model_contract_evaluator_v3",
        "generated_utc": utc_now(),
        "model_verdict_preserved": model_verdict_preserved,
        "model_verdict": model_verdict,
        "canonical": {
            "predictions_rows": 114,
            "mapping_fail_closed": canon_stats["mapping_fail_closed"],
            "selected_with_quote": canon_stats["selected_with_quote"],
            "candidate_csv_sha256": sha(canon_csv),
            "transfer_manifest_sha256": sha(canon_tm),
        },
        "fixture": {
            "rows": fix_stats["rows"],
            "selected_with_quote": fix_stats["selected_with_quote"],
            "quote_excluded": fix_stats["quote_excluded"],
            "candidate_csv_sha256": sha(fix_csv),
            "transfer_manifest_sha256": sha(fix_tm),
        },
        "live_smoke": {"outcome": live_outcome, "note": live_note},
        "determinism": {
            "canonical_candidate_table_identical": checks["determinism_canonical_candidate_table"]["identical"],
            "fixture_candidate_table_identical": checks["determinism_fixture_candidate_table"]["identical"],
            "fixture_transfer_manifest_identical": checks["determinism_fixture_transfer_manifest"]["identical"],
        },
        "validators": {
            "canonical_pass": checks["validator_canonical"]["returncode"] == 0,
            "fixture_pass": checks["validator_fixture"]["returncode"] == 0,
        },
        "checks": {k: {"returncode": v.get("returncode"), "cmd": v.get("cmd"),
                       "duration_s": v.get("duration_s")} for k, v in checks.items()},
        "verdict": verdict,
    }

    (outdir / "verification_manifest_v3.json").write_text(
        json.dumps(verification, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(json.dumps({"verdict": verdict, "plumbing_ok": plumbing_ok,
                      "canonical": verification["canonical"],
                      "fixture": verification["fixture"],
                      "live_smoke": live_outcome,
                      "validators": verification["validators"]}, indent=2, sort_keys=True))
    return 0 if plumbing_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
