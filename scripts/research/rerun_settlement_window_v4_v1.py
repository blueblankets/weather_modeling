"""Replay the frozen V4 QC comparator on the corrected derived views."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.research import train_intraday_probability_model_v4_consensus as train  # noqa: E402
from scripts.research import validate_intraday_probability_model_v4_consensus as validate  # noqa: E402
from scripts.research.rerun_settlement_window_residuals_v1 import REPORT, read, save, v5, ROOT  # noqa: E402

cfg = read(ROOT / "configs/intraday_probability_model_v4_consensus_reserved_observation_qc_v1.json")
parent = read(REPORT / "model_configs/location.json")
cfg["model_id"] += "_settlement_lst_v1"
cfg["claim_scope"] = "exposed_retrospective_settlement_window_repair_reserved_QC_station_comparator"
cfg["scope_guardrails"]["only_input_change_is_predeclared_observation_qc"] = False
cfg["scope_guardrails"]["only_new_input_change_is_fixed_LST_window"] = True
cfg["corrected_training_view_index"] = {
    "path": str(REPORT / "corrected_panels/INDEX.json"),
    "sha256": v5.digest(REPORT / "corrected_panels/INDEX.json"),
}
for s, c in cfg["stations"].items():
    c["training_view"] = {
        k: v for k, v in parent["stations"][s].items() if k not in ("timezone", "fold_count")
    }
cfg["outputs"]["directory"] = (REPORT / "v4_reserved_qc").relative_to(ROOT).as_posix()
p = REPORT / "model_configs/v4_reserved_qc.json"
save(p, cfg)
result = train.run(cfg, ROOT / cfg["outputs"]["directory"])
print(result["verdict"], flush=True)
result = validate.validate(cfg, ROOT / cfg["outputs"]["directory"])
save(REPORT / "v4_reserved_qc/validation.json", result)
print(result["verdict"])
