"""Replay post-freeze payout and descriptive legacy comparators with new bindings."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.rerun_settlement_window_residuals_v1 import (  # noqa: E402
    REPORT,
    SOURCE,
    read,
    save,
    bound,
    v5,
    INPUTS,
)
from scripts.research import evaluate_intraday_probability_model_v5_payout_sensitivity as payout  # noqa: E402
from scripts.research import evaluate_intraday_probability_v5_vs_legacy_rolling_ridge as legacy  # noqa: E402


def rebind(contract, name, path):
    bound(path)
    contract[name + "_path"] = str(path.resolve())
    contract[name + "_bytes"] = path.stat().st_size
    contract[name + "_sha256"] = v5.digest(path)


def preserve(contract):
    for key, value in list(contract.items()):
        if key.endswith("_path"):
            p = ROOT / value
            if not p.exists():
                p = SOURCE / value
            bound(p, contract.get(key[:-5] + "_sha256"))
            contract[key] = str(p.resolve())


def main():
    a = read(ROOT / "configs/intraday_probability_model_v5_payout_sensitivity.json")
    b = read(ROOT / "configs/intraday_probability_v5_vs_legacy_rolling_ridge.json")
    for cfg, name, arm in [(a, "model", "location"), (b, "current_model", "width")]:
        contract = cfg[name]
        for field in ["config", "manifest", "predictions"] + (["folds"] if arm == "width" else []):
            p = (
                REPORT / "model_configs" / f"{arm}.json"
                if field == "config"
                else REPORT
                / f"v5_{arm}"
                / (
                    {
                        "manifest": "model_manifest.json",
                        "predictions": "predictions.csv.gz",
                        "folds": "folds.json",
                    }[field]
                )
            )
            rebind(contract, field, p)
    preserve(a["dual_target_layer"])
    preserve(b["legacy_rolling_ridge"])
    a["diagnostic_id"] += "_settlement_lst_v1"
    a["claim_scope"] += "; exposed retrospective corrected-window replay"
    a["output_path"] = str(REPORT / "payout_sensitivity/metrics.json")
    b["comparison_id"] += "_settlement_lst_v1"
    b["outputs"]["directory"] = str(REPORT / "legacy_comparison")
    ap, bp = REPORT / "model_configs/payout.json", REPORT / "model_configs/legacy.json"
    save(ap, a)
    save(bp, b)
    payout.run(a, ap)
    legacy.run(bp)
    save(REPORT / "secondary_comparison_inputs.json", INPUTS)
    print("Payout and descriptive legacy replays complete")


if __name__ == "__main__":
    main()
