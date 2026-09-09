"""Independent replay score audit with the original grouped bootstrap stream."""

from __future__ import annotations
import argparse
import hashlib
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.rerun_settlement_window_residuals_v1 import (  # noqa: E402
    REPORT,
    SOURCE,
    read,
    rows,
    save,
    write_rows,
    key,
    v5,
    module,
    comparison,
    INPUTS,
)
from scripts.research.compare_settlement_window_models_v1 import mean_grouped  # noqa: E402


def paired(values, a, b, seed):
    result = comparison(values, a, b, seed=seed)
    original = module("train_intraday_probability_current_run_residual_augmentation_v1")
    differences = {
        s: [float(r[b]) - float(r[a]) for r in values if r["station"] == s]
        for s in sorted({r["station"] for r in values})
    }
    result["ci95"] = original._bootstrap_pooled(differences, seed, 10000)
    for s, ds in differences.items():
        result["stations"][s]["ci95"] = v5.bootstrap(
            ds, seed + int(hashlib.sha256(s.encode()).hexdigest()[:8], 16), 10000
        )
    improvements = sum(x["difference"] < 0 for x in result["stations"].values())
    degradations = sum(x["difference"] > 0 for x in result["stations"].values())
    no_bad = all(x["ci95"][0] <= 0 for x in result["stations"].values())
    result["gate"] = (
        "ADVANCE_ENGINEERING_CANDIDATE"
        if result["ci95"][1] < 0 and improvements >= 6 and no_bad
        else ("REJECT_CANDIDATE" if result["ci95"][0] >= 0 or degradations >= 3 else "INCONCLUSIVE")
    )
    result["station_improvements"] = improvements
    return result


def main(arm, output_dir=None):
    dest = output_dir.resolve() if output_dir else REPORT / arm
    output = []
    if arm == "residual_v1":
        original_contract = read(
            SOURCE / "configs/intraday_probability_residual_innovation_v2.json"
        )["second_stage_training_predictions"]
        original_rows = rows(SOURCE / original_contract["path"], original_contract["sha256"])
        corrected = rows(dest / "predictions.csv.gz")
        oldmap = {key(r): r for r in original_rows}
        assert set(oldmap) == {key(r) for r in corrected}
        seed = 20260905
        arms = ["c0", "c1"]
        for r in corrected:
            out = dict(r)
            y = float(r["label_max_temp_f"])
            for model in arms:
                location, scale = float(r[model + "_location_f"]), float(r[model + "_scale_f"])
                prob = 1 / (1 + np.exp((np.arange(40, 111) - location) / scale))
                vector = np.fromstring(r[model + "_probabilistic_survival"], sep="|")
                assert np.max(abs(prob - vector)) < 1e-8
                score = float(np.sum((prob - (y >= np.arange(40, 111))) ** 2))
                assert abs(score - float(r[model + "_crps"])) < 1e-8
                out[model + "_crps"] = score
                out["old_" + model + "_crps"] = float(oldmap[key(r)][model + "_bounded_grid_crps"])
                out[model + "_coverage50"] = float(abs(location - y) <= scale * np.log(3))
                out[model + "_coverage90"] = float(abs(location - y) <= scale * np.log(19))
            output.append(out)
    else:
        original_manifest = read(
            SOURCE
            / "reports/research/intraday_probability_residual_innovation_v2/fresh_scored_outputs/manifest.json"
        )
        originals = rows(
            SOURCE
            / "reports/research/intraday_probability_residual_innovation_v2/fresh_scored_outputs/fresh_scored_predictions.csv.gz",
            original_manifest["predictions_sha256"],
        )
        original_surface_contract = read(
            SOURCE
            / "reports/research/intraday_probability_residual_innovation_v2/FRESH_LABEL_BLIND_SURFACE.json"
        )["output"]
        original_surface = {
            key(r): r
            for r in rows(
                SOURCE / original_surface_contract["path"], original_surface_contract["sha256"]
            )
        }
        manifest = read(dest / "manifest.json")
        assert manifest["verdict"] in {
            "PASS_LOCAL_CORRECTED_FEATURE_REPLAY",
            "NO_GO_SOURCE_COVERAGE_PARTIAL_REPLAY",
        }
        corrected = rows(
            dest / "predictions.csv.gz", manifest["artifacts"]["predictions.csv.gz"]["sha256"]
        )
        oldmap = {key(r): r for r in originals}
        ledger = read(dest / "ROW_LEDGER.json")
        assert set(oldmap) == {key(r) for r in ledger["rows"]}
        assert {key(r) for r in corrected} == {key(r) for r in ledger["rows"] if r["computed"]}
        seed = 20260907
        arms = ["c0", "h", "g", "hg"]
        for r in corrected:
            old = oldmap[key(r)]
            y = float(old["label_max_temp_f"])
            out = {k: r[k] for k in ["station", "event_local_date", "decision_time_utc"]}
            out["label_max_temp_f"] = y
            for model in arms:
                location, scale = float(r[model + "_location_f"]), float(r["c0_scale_f"])
                prob = 1 / (1 + np.exp((np.arange(40, 111) - location) / scale))
                score = float(np.sum((prob - (y >= np.arange(40, 111))) ** 2))
                out[model + "_crps"] = score
                out[model + "_mae"] = abs(location - y)
                out[model + "_coverage50"] = float(abs(location - y) <= scale * np.log(3))
                out[model + "_coverage90"] = float(abs(location - y) <= scale * np.log(19))
                out["old_" + model + "_crps"] = float(old[model + "_crps"])
                oldprob = 1 / (
                    1
                    + np.exp(
                        (np.arange(40, 111) - float(old[model + "_location_f"]))
                        / float(original_surface[key(r)]["c0_scale_f"])
                    )
                )
                assert (
                    abs(
                        float(np.sum((oldprob - (y >= np.arange(40, 111))) ** 2))
                        - float(old[model + "_crps"])
                    )
                    < 1e-8
                )
            output.append(out)
    fields = [a + "_" + f for a in arms for f in ("crps", "mae", "coverage50", "coverage90")]
    for r in output:
        for f in fields:
            r[f] = float(r[f])
    complete_innovation = arm == "innovation_v2" and len(output) == 393
    results = {
        "verdict": "PASS_PROBABILITY_SCORE_AND_BOOTSTRAP_AUDIT",
        "scope": (
            "complete frozen 393-row corrected fixed-LST Innovation V2 evaluation; "
            "reused exposed dates, no fresh confirmation or retuning"
            if complete_innovation
            else "reused exposed dates; no fresh confirmation or promotion; "
            "innovation V2 full evaluation NO_GO with one missing source row"
        ),
        "rows": len(output),
        "summary": mean_grouped(output, fields),
        "corrected_comparisons": {
            a: paired(output, "c0_crps", a + "_crps", seed) for a in arms[1:]
        },
        "old_comparisons": {
            a: paired(output, "old_c0_crps", "old_" + a + "_crps", seed) for a in arms[1:]
        },
        "corrected_minus_old": {
            a: paired(output, "old_" + a + "_crps", a + "_crps", seed) for a in arms
        },
        "inputs": INPUTS,
        "validator_program_sha256": v5.digest(Path(__file__)),
    }
    write_rows(dest / "audited_scores.csv.gz", output)
    save(dest / "AUDIT.json", results)
    print(
        arm,
        {
            a: (x["difference"], x["ci95"], x["gate"])
            for a, x in results["corrected_comparisons"].items()
        },
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["residual_v1", "innovation_v2"])
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    main(args.arm, args.output_dir)
