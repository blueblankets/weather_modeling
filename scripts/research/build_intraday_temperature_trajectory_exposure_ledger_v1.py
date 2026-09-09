"""Build the deterministic exposure ledger for trajectory-state V1."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs/intraday_temperature_trajectory_state_v1.json"
LOCK = ROOT / "reports/research/intraday_temperature_trajectory_state_v1/FROZEN_LOCK.json"
REPORT_ROOT = ROOT / "reports/research/intraday_temperature_trajectory_state_v1"


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def main() -> int:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if digest(CONFIG) != lock["config_sha256"]:
        raise RuntimeError("config identity mismatch")
    corrected = (ROOT / config["corrected_worktree"]).resolve()
    fold_contract = lock["corrected_parent_artifacts"]["location_folds"]
    folds_path = corrected / fold_contract["path"]
    if (
        folds_path.stat().st_size != int(fold_contract["bytes"])
        or digest(folds_path) != fold_contract["sha256"]
    ):
        raise RuntimeError("corrected fold identity mismatch")
    folds = json.loads(folds_path.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    test_station_dates: set[tuple[str, str]] = set()
    for fold in sorted(folds, key=lambda row: (row["station"], int(row["fold_id"]))):
        for source_name, role in (
            ("train_dates", "train"),
            ("calibration_dates", "calibration"),
            ("embargo_dates", "embargo"),
            ("test_dates", "held_out_test"),
        ):
            for event_date in fold[source_name]:
                rows.append(
                    {
                        "station": fold["station"],
                        "fold_id": int(fold["fold_id"]),
                        "event_local_date": event_date,
                        "role": role,
                        "prior_exposure": "already_exposed_v5_development_window",
                        "untouched_confirmation": "false",
                    }
                )
                counts[role] += 1
                if role == "held_out_test":
                    key = (fold["station"], event_date)
                    if key in test_station_dates:
                        raise RuntimeError("held-out station-date repeated across folds")
                    test_station_dates.add(key)
    output = REPORT_ROOT / "EXPOSURE_LEDGER.csv.gz"
    temporary = output.with_name(output.name + ".tmp")
    fields = [
        "station",
        "fold_id",
        "event_local_date",
        "role",
        "prior_exposure",
        "untouched_confirmation",
    ]
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, output)
    summary = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": "PASS",
        "interpretation": "all experiment dates are already exposed retrospective evidence; no row is untouched confirmation",
        "corrected_location_folds_sha256": fold_contract["sha256"],
        "ledger": {
            "path": output.relative_to(ROOT).as_posix(),
            "rows": len(rows),
            "bytes": output.stat().st_size,
            "sha256": digest(output),
            "deterministic_gzip_mtime": 0,
        },
        "role_counts": dict(sorted(counts.items())),
        "unique_held_out_station_dates": len(test_station_dates),
        "untouched_confirmation_station_dates": 0,
        "program_sha256": digest(Path(__file__)),
    }
    (REPORT_ROOT / "EXPOSURE_LEDGER.json").write_bytes(canonical(summary))
    print(
        f"PASS: {len(rows)} fold-date roles; {len(test_station_dates)} held-out station-dates; 0 untouched"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
