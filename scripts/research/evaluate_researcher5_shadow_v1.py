"""Coverage-first evaluator for Researcher 5 immutable prospective shadow batches.

Until the accepted #21 producer and exact settlement/label certificate exist,
the only defensible outcome is INSUFFICIENT_COVERAGE. This evaluator never
imputes new dates or silently counts simulated interface rows as confirmation.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from recover_researcher5_frozen_source_v1 import ROOT
from freeze_researcher5_shadow_v1 import MANIFEST as FREEZE_MANIFEST
from score_researcher5_shadow_v1 import parse_utc, validated_source_path


BATCH_ROOT = ROOT / "reports/research/researcher5_nonlinear_c1b_v1/shadow_batches"
TARGET_DATES = 75
MAX_ELAPSED_DAYS = 90
SEED = 20261103
GRID = np.arange(40.0, 111.0)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def inventory(root: Path = BATCH_ROOT) -> dict:
    if not FREEZE_MANIFEST.exists():
        return {"status": "INSUFFICIENT_COVERAGE", "reason": "NO_HASH_FROZEN_MODEL",
                "all_station_eligible_dates": 0, "target_dates": TARGET_DATES,
                "source_certified_rows": 0}
    frozen = json.loads(FREEZE_MANIFEST.read_text())
    if frozen["status"] != "FROZEN_EXPERIMENTAL_NO_PROMOTION":
        raise RuntimeError("invalid nonlinear freeze status")
    by_key = {}
    uncertified_rows = 0
    rows = 0
    manifests = []
    for p in sorted(root.glob("*/MANIFEST.json")):
        contract = json.loads(p.read_text())
        data = p.parent / "predictions.jsonl"
        if not data.is_file() or sha(data) != contract.get("predictions_sha256"):
            raise RuntimeError("prospective batch proof missing or changed")
        if contract.get("nonlinear_freeze_sha256") != sha(FREEZE_MANIFEST):
            raise RuntimeError("prospective predictions use a different model freeze")
        manifests.append(p.name)
        with data.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                x = json.loads(line)
                rows += 1
                key = (x["station"], x["event_local_date"], x["decision_time_utc"])
                if key in by_key:
                    raise RuntimeError("duplicate prediction key across immutable batches")
                by_key[key] = x
                if not x.get("producer_29_feature_derivation_independently_certified", False):
                    uncertified_rows += 1
    accepted = defaultdict(set)
    for (st, day, _), x in by_key.items():
        if x.get("producer_29_feature_derivation_independently_certified") is True and day >= frozen["minimum_new_confirmation_event_date"]:
            accepted[day].add(st)
    all_stations = set(frozen["stations"])
    complete = [d for d in sorted(accepted) if accepted[d] == all_stations]
    reason = "NO_ACCEPTED_EVENT_PRODUCER" if uncertified_rows else "NO_SETTLED_ELIGIBLE_FORECASTS"
    return {
        "status": "INSUFFICIENT_COVERAGE", "reason": reason,
        "frozen_model_sha256": sha(FREEZE_MANIFEST),
        "source_certified_rows": rows - uncertified_rows,
        "uncertified_interface_rows": uncertified_rows,
        "all_station_eligible_dates": len(complete),
        "target_dates": TARGET_DATES, "maximum_elapsed_calendar_dates": MAX_ELAPSED_DAYS,
        "earliest_eligible_event_date": frozen["minimum_new_confirmation_event_date"],
        "historical_2026_development_rows_counted_as_confirmation": 0,
        "batch_manifest_count": len(manifests),
        "production_or_market_edge_certified": False,
    }


def station_dates(rows: list[dict], column: str) -> dict[str, dict[str, float]]:
    groups = defaultdict(lambda: defaultdict(list))
    for r in rows:
        groups[r["station"]][r["event_local_date"]].append(float(r[column]))
    return {st: {day: float(np.mean(v)) for day, v in days.items()} for st, days in groups.items()}


def equal_station_day(rows: list[dict], column: str) -> float:
    groups = station_dates(rows, column)
    return float(np.mean([np.mean(list(x.values())) for x in groups.values()]))


def bootstrap(rows: list[dict], column: str, station: str | None = None) -> list[float]:
    groups = station_dates(rows, column)
    stations = sorted(groups) if station is None else [station]
    rng = np.random.default_rng(SEED if station is None else SEED + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16))
    bootstrap_dates = []
    for st in stations:
        values = np.asarray(list(groups[st].values()))
        idx = rng.integers(0, len(values), size=(3000, len(values)))
        bootstrap_dates.append(values[idx].mean(axis=1))
    return [float(x) for x in np.quantile(np.mean(bootstrap_dates, axis=0), (.025, .975))]


def evaluate_with_independent_certificate(certificate_path: Path, root: Path = BATCH_ROOT) -> dict:
    """Score only externally declared, source-bound future rows, never self-promote.

    This program checks hashes and *consistency* of a supplied independent
    source/outcome certificate. It cannot authenticate who issued that certificate:
    a separate independent audit and source signing infrastructure remain gates.
    """
    freeze = json.loads(FREEZE_MANIFEST.read_text(encoding="utf-8"))
    certificate = json.loads(certificate_path.read_text(encoding="utf-8"))
    if certificate.get("status") != "EXTERNAL_PRODUCER_AND_OUTCOME_CERTIFICATION_DECLARED":
        raise RuntimeError("external source/outcome certification missing")
    if certificate.get("independent_reviewer_is_not_researcher5") is not True:
        raise RuntimeError("self-certified outcomes are prohibited")
    if certificate.get("model_manifest_sha256") != sha(FREEZE_MANIFEST):
        raise RuntimeError("certificate model version mismatch")
    if certificate.get("source_ready_and_raw_to_29_features_reviewed") is not True:
        raise RuntimeError("source-to-29-field feature derivation not certified")
    if certificate.get("authoritative_weather_label_operator_verified") is not True:
        raise RuntimeError("exact weather observation operator not certified")
    if not isinstance(certificate.get("independent_reviewer"), str) or not certificate["independent_reviewer"].strip():
        raise RuntimeError("independent reviewer identity absent")
    if not isinstance(certificate.get("certified_batches"), list) or not certificate["certified_batches"]:
        raise RuntimeError("no externally certified input batches")
    if not certificate.get("outcome_source_version") or not certificate.get("outcome_producer_id"):
        raise RuntimeError("label version/source identity missing")

    labels_path = validated_source_path(certificate["outcome_labels_path"])
    if sha(labels_path) != certificate.get("outcome_labels_sha256"):
        raise RuntimeError("source-bound outcome evidence hash changed")
    labels = {}
    with labels_path.open("rt", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if set(reader.fieldnames or []) != {"station", "event_local_date", "label_max_temp_f", "final_label_available_at_utc"}:
            raise RuntimeError("outcome source schema drift")
        for row in reader:
            key = (row["station"], row["event_local_date"])
            if key in labels:
                raise RuntimeError("duplicate settled outcome station/date")
            label = float(row["label_max_temp_f"])
            if not math.isfinite(label):
                raise RuntimeError("nonfinite settled outcome")
            labels[key] = (label, parse_utc(row["final_label_available_at_utc"]))

    predictions = {}
    for batch in certificate["certified_batches"]:
        inhash = batch.get("input_sha256")
        if not isinstance(inhash, str) or len(inhash) != 64:
            raise RuntimeError("batch input SHA256 missing")
        batch_root = root / inhash[:20]
        manifest_path = batch_root / "MANIFEST.json"
        pred_path = batch_root / "predictions.jsonl"
        if not manifest_path.is_file() or not pred_path.is_file():
            raise RuntimeError("certified batch not present")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("input_sha256") != inhash or manifest.get("predictions_sha256") != sha(pred_path) or manifest.get("nonlinear_freeze_sha256") != sha(FREEZE_MANIFEST):
            raise RuntimeError("immutable candidate batch source/model drift")
        if manifest.get("predictions_sha256") != batch.get("predictions_sha256"):
            raise RuntimeError("certificate is not bound to candidate forecast bytes")
        with pred_path.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                p = json.loads(line)
                key = (p["station"], p["event_local_date"], p["decision_time_utc"])
                if key in predictions:
                    raise RuntimeError("duplicate candidate decision key across certified batches")
                if p.get("source_ready_by_decision_verified") is not True:
                    raise RuntimeError("uncertified forecast source timing")
                predictions[key] = p
    start = date.fromisoformat(freeze["minimum_new_confirmation_event_date"])
    deadline = start + timedelta(days=90)
    all_stations = set(freeze["stations"])
    selected = defaultdict(set)
    eligible_rows = []
    for (st, day, stamp), p in predictions.items():
        target_day = date.fromisoformat(day)
        if target_day < start or target_day >= deadline:
            continue
        if (st, day) not in labels:
            continue
        label, label_received = labels[(st, day)]
        if label_received <= parse_utc(stamp):
            raise RuntimeError("outcome published before frozen forecast decision")
        selected[day].add(st)
        eligible_rows.append((p, label))
    complete = [d for d in sorted(selected) if selected[d] == all_stations]
    if len(complete) < TARGET_DATES:
        return {"status": "INSUFFICIENT_COVERAGE", "reason": "FEWER_THAN_75_CERTIFIED_ALL_STATION_DATES",
                "complete_all_station_dates": len(complete), "target_dates": TARGET_DATES,
                "market_or_production_certified": False,
                "external_certificate_issuer_authenticity_verified_by_this_program": False}
    first = set(complete[:TARGET_DATES])
    results = []
    for p, label in eligible_rows:
        if p["event_local_date"] not in first:
            continue
        parent_survival = np.asarray([float(v) for v in p["b_survival_40_to_110"].split("|")])
        candidate_survival = np.asarray([float(v) for v in p["candidate_survival_40_to_110"].split("|")])
        if parent_survival.shape != GRID.shape or candidate_survival.shape != GRID.shape:
            raise RuntimeError("frozen survival probability grid changed")
        if not (np.all(np.diff(parent_survival) <= 1e-8) and np.all(np.diff(candidate_survival) <= 1e-8)):
            raise RuntimeError("nonmonotone survival forecast")
        observed = (label >= GRID).astype(float)
        bcrps = float(np.sum((parent_survival - observed) ** 2))
        ccrps = float(np.sum((candidate_survival - observed) ** 2))
        results.append({
            "station": p["station"], "event_local_date": p["event_local_date"],
            "b_crps": bcrps, "candidate_crps": ccrps,
            "delta_crps": ccrps - bcrps,
            "b_abs": abs(label - float(p["b_location_f"])),
            "candidate_abs": abs(label - float(p["candidate_location_f"])),
        })
    delta = equal_station_day(results, "delta_crps")
    ci = bootstrap(results, "delta_crps")
    stations = {}
    for st in sorted(all_stations):
        rows = [r for r in results if r["station"] == st]
        point = equal_station_day(rows, "delta_crps")
        interval = bootstrap(rows, "delta_crps", st)
        stations[st] = {"delta_crps_f": point, "bootstrap_95pct_ci": interval,
                        "pass": point <= .02 and interval[0] <= 0}
    b_abs = np.asarray([r["b_abs"] for r in results])
    c_abs = np.asarray([r["candidate_abs"] for r in results])
    b_crps = np.asarray([r["b_crps"] for r in results])
    c_crps = np.asarray([r["candidate_crps"] for r in results])
    tails = {"p95_absolute_error_delta_f": float(np.quantile(c_abs, .95) - np.quantile(b_abs, .95)),
             "ge5f_absolute_error_rate_delta": float(np.mean(c_abs >= 5) - np.mean(b_abs >= 5)),
             "p99_crps_delta_f": float(np.quantile(c_crps, .99) - np.quantile(b_crps, .99))}
    pass_gates = (delta <= -.01 and ci[1] < 0 and sum(x["delta_crps_f"] < 0 for x in stations.values()) >= 6
                  and all(x["pass"] for x in stations.values())
                  and tails["p95_absolute_error_delta_f"] <= .25
                  and tails["ge5f_absolute_error_rate_delta"] <= .01
                  and tails["p99_crps_delta_f"] <= .25)
    return {"status": "EXTERNAL_REVIEW_REQUIRED_AFTER_CERTIFICATE_DECLARATION",
            "registered_weather_development_gates_pass": pass_gates,
            "first_75_complete_dates": complete[:TARGET_DATES],
            "decision_count": len(results), "baseline_crps_f": equal_station_day(results, "b_crps"),
            "candidate_crps_f": equal_station_day(results, "candidate_crps"),
            "candidate_minus_b_crps_f": delta, "bootstrap_95pct_ci": ci,
            "stations": stations, "tails": tails,
            "certificate_sha256": sha(certificate_path),
            "market_or_production_certified": False,
            "external_certificate_issuer_authenticity_verified_by_this_program": False,
            "note": "Independent human review of source receipts, outcome operator, certificate authenticity and unchanged frozen criteria required before any scientific confirmation or deployment decision."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--batches", type=Path, default=BATCH_ROOT)
    p.add_argument("--output", type=Path)
    p.add_argument("--external-certificate", type=Path)
    args = p.parse_args()
    result = (evaluate_with_independent_certificate(args.external_certificate, args.batches)
              if args.external_certificate else inventory(args.batches))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes((json.dumps(result, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
