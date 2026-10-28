"""Freeze the key-only 05:00-local population for NBM QMD MaxT v1.

Only benchmark identity fields are read. Outcome, contract, quote, and market
probability columns are intentionally ignored by this preparation step.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


STATIONS = {
    "KATL": "America/New_York",
    "KAUS": "America/Chicago",
    "KBOS": "America/New_York",
    "KDEN": "America/Denver",
    "KLAX": "America/Los_Angeles",
    "KMSY": "America/Chicago",
    "KPHX": "America/Phoenix",
    "KSEA": "America/Los_Angeles",
}
START_DATE = "2026-01-31"
END_DATE = "2026-03-31"
EXPERIMENT_ID = "nbm_qmd_maxt_distribution_v1"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def make_keys(source: Path, expected_sha256: str) -> dict[str, object]:
    actual_sha256 = sha256_file(source)
    if actual_sha256 != expected_sha256:
        raise ValueError(f"benchmark source hash mismatch: {actual_sha256}")

    keys: list[dict[str, object]] = []
    seen: set[tuple[str, str, int]] = set()
    with gzip.open(source, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"station", "event_local_date", "decision_epoch"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("benchmark source lacks required identity columns")
        for raw in reader:
            station = raw["station"]
            date = raw["event_local_date"]
            if station not in STATIONS or not START_DATE <= date <= END_DATE:
                continue
            try:
                epoch = int(raw["decision_epoch"])
            except (TypeError, ValueError) as exc:
                raise ValueError("invalid benchmark decision epoch") from exc
            decision_utc = datetime.fromtimestamp(epoch, timezone.utc)
            decision_local = decision_utc.astimezone(ZoneInfo(STATIONS[station]))
            if decision_local.date().isoformat() != date:
                raise ValueError("benchmark event date differs from station-local date")
            if decision_local.strftime("%H:%M") != "05:00":
                continue
            identity = (station, date, epoch)
            if identity in seen:
                raise ValueError("duplicate 05:00 benchmark key")
            seen.add(identity)
            keys.append(
                {
                    "station": station,
                    "event_local_date": date,
                    "decision_epoch": epoch,
                    "decision_time_utc": decision_utc.isoformat().replace("+00:00", "Z"),
                    "local_time": "05:00",
                }
            )

    keys.sort(key=lambda row: (row["event_local_date"], row["station"], row["decision_epoch"]))
    if not keys:
        raise ValueError("no benchmark rows matched the frozen scope")
    return {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "source_artifact_sha256": actual_sha256,
        "selection": {
            "start_event_local_date": START_DATE,
            "end_event_local_date": END_DATE,
            "stations": STATIONS,
            "local_time": "05:00",
            "columns_read": ["station", "event_local_date", "decision_epoch"],
        },
        "row_count": len(keys),
        "unique_event_dates": len({row["event_local_date"] for row in keys}),
        "rows": keys,
    }


def atomic_write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".partial", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = make_keys(args.source, args.expected_sha256)
    atomic_write_json(args.output, payload)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "sha256": sha256_file(args.output),
                "row_count": payload["row_count"],
                "unique_event_dates": payload["unique_event_dates"],
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
