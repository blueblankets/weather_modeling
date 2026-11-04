"""Independent output-level check: hash, key, parent parity and primary metric.

Reads scored prediction artifacts only. Does not load training data, rerun the
candidate model or read an external source.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports/research/time_gated_residual_interactions_v1/scored"
BASE = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run() -> dict:
    manifest = json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    for filename, expected in manifest["output"].items():
        actual = OUT / filename
        assert actual.is_file(), actual
        assert actual.stat().st_size == expected["bytes"], actual
        assert sha(actual) == expected["sha256"], actual
    assert manifest["parents_reproduced"] == 28
    assert not manifest["downloaded_data"] and not manifest["market_used"]
    assert sha(BASE) == manifest["parent_predictions_sha256"]
    with gzip.open(BASE,"rt", encoding="utf-8",newline="") as f:
        reference = {(r["station"], r["fold_id"], r["event_local_date"], r["decision_time_utc"]): r
                     for r in csv.DictReader(f)}
    dates = defaultdict(lambda: defaultdict(list))
    keys = set()
    rows = 0
    with gzip.open(OUT/"predictions.csv.gz", "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            key = r["station"], r["fold_id"], r["event_local_date"], r["decision_time_utc"]
            assert key not in keys and key in reference, key
            keys.add(key)
            old = reference[key]
            assert abs(float(r["b_location_f"])-float(old["candidate_location_f"])) < 1e-8, key
            assert abs(float(r["b_crps_f"])-float(old["candidate_crps_degf"])) < 1e-8, key
            diff = float(r["candidate_crps_f"])-float(r["b_crps_f"])
            assert abs(diff-float(r["candidate_minus_b_crps_f"])) < 1e-12
            dates[r["station"]][r["event_local_date"]].append(diff)
            rows += 1
    assert keys == set(reference) and rows == 42657
    assert len(dates) == 8
    means = {st:sum(sum(xs)/len(xs) for xs in ds.values())/len(ds) for st,ds in dates.items()}
    primary = sum(means.values())/len(means)
    metric = json.loads((OUT/"metrics.json").read_text(encoding="utf-8"))
    assert abs(primary-metric["candidate_minus_b_equal_station_date_crps_f"]) < 1e-11
    for st,m in means.items():
        assert abs(m-metric["stations"][st]["delta_crps_f"]) < 1e-11
    assert metric["verdict"] == manifest["verdict"] == "REJECT_NO_PROMOTION"
    assert metric["advance_gate_pass"] is False
    return {"verdict": "PASS", "rows": rows, "stations": len(dates),
            "parent_keys_reproduced": len(keys), "primary_crps_delta_f": primary,
            "source_downloaded": False}


if __name__ == "__main__":
    print(json.dumps(run(),sort_keys=True,indent=2))
