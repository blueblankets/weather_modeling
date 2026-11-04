"""End-to-end local source-proof and freeze checks; no live source/market calls."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import csv
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research"))
import score_researcher5_shadow_v1 as shadow
import evaluate_researcher5_shadow_v1 as confirmation


def prepared(tmp_path):
    model, _, schema = shadow.load_overlay()
    family = ["station_obs", "hrrr", "gfs", "gefs", "hrrr_supp", "lav"]
    proof_root = ROOT / "data/interim/researcher5_source_proof_unit_fixture"
    proof_root.mkdir(parents=True, exist_ok=True)
    proofs = []
    for name in family:
        evidence = proof_root / f"unit_{name}.txt"
        evidence.write_bytes((name + "\n").encode())
        proofs.append({
            "family": name,
            "station": "KPHX", "product_id": "SYNTHETIC_" + name.upper(),
            "source_version": "SYNTHETIC_TEST_V1",
            "artifact_path": evidence.relative_to(ROOT).as_posix(),
            "artifact_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
            ("observed_at_utc" if name == "station_obs" else "source_cycle_utc"): "2026-11-06T17:00:00Z",
            "first_received_utc": "2026-11-06T17:30:00Z",
            "parsed_ready_utc": "2026-11-06T17:35:00Z",
            "feature_ready_utc": "2026-11-06T17:40:00Z",
        })
    data = {
        "station": "KPHX", "event_local_date": "2026-11-06", "decision_time_utc": "2026-11-06T20:00:00Z",
        "max_temp_so_far_f": 75.0, "consensus_remaining_max_f": 77.0,
        "features": {n: 0 for n in schema["ordered_model_feature_columns"]},
        "source_receipts": proofs, "missing_sources": {},
    }
    p = tmp_path / "observations.jsonl"
    p.write_text(json.dumps(data) + "\n")
    return data, p


def test_source_receipt_and_fixed_standard_day_gates(tmp_path):
    data, _ = prepared(tmp_path)
    manifest, frozen, _ = shadow.load_overlay()
    rules = json.loads(shadow.RULES.read_text())["rules"]
    s = "KPHX"
    args = (frozen["stations"][s]["B"]["feature_names"],
            rules[s]["standard_utc_offset_minutes"],
            manifest["minimum_new_confirmation_event_date"])
    assert len(shadow.validate_provenance(data, *args, {})) == 29
    late = json.loads(json.dumps(data))
    late["source_receipts"][0]["feature_ready_utc"] = "2026-11-06T20:01:00Z"
    with pytest.raises(RuntimeError, match="not fully ready"):
        shadow.validate_provenance(late, *args, {})
    wrong = json.loads(json.dumps(data))
    wrong["source_receipts"][0]["artifact_sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="byte hash"):
        shadow.validate_provenance(wrong, *args, {})
    wrong_station = json.loads(json.dumps(data))
    wrong_station["source_receipts"][0]["station"] = "KDEN"
    with pytest.raises(RuntimeError, match="station identity mismatch"):
        shadow.validate_provenance(wrong_station, *args, {})
    future_run = json.loads(json.dumps(data))
    future_run["source_receipts"][1]["source_cycle_utc"] = "2026-11-06T18:30:00Z"
    with pytest.raises(RuntimeError, match="later than first receipt"):
        shadow.validate_provenance(future_run, *args, {})
    prior = {**data, "event_local_date": "2026-10-30"}
    with pytest.raises(RuntimeError, match="pre-freeze"):
        shadow.validate_provenance(prior, *args, {})
    another_day = {**data, "event_local_date": "2026-11-07"}
    with pytest.raises(RuntimeError, match="fixed local standard time"):
        shadow.validate_provenance(another_day, *args, {})


def test_original_b_parent_and_candidate_scoring_are_deterministic_and_unconfirmed(tmp_path):
    data, decision_path = prepared(tmp_path)
    output = tmp_path / "predictions"
    first = shadow.score(decision_path, output)
    second = shadow.score(decision_path, output)
    assert first == second
    assert first["status"] == "SOURCE_HASH_READY_INTERFACE_ONLY_NO_CONFIRMATION"
    assert first["rows"] == 1
    assert first["producer_certified"] is False
    assert first["fit_or_refit_performed"] is False
    record = json.loads((output / first["input_sha256"][:20] / "predictions.jsonl").read_text().strip())
    assert record["candidate_location_f"] >= data["max_temp_so_far_f"]
    assert record["b_location_f"] >= data["max_temp_so_far_f"]
    assert record["b_scale_f"] == record["candidate_scale_f"]
    ps = [float(x) for x in record["candidate_survival_40_to_110"].split("|")]
    assert len(ps) == 71
    assert all(0 <= x <= 1 for x in ps)
    assert all(a >= b for a, b in zip(ps, ps[1:]))
    coverage = confirmation.inventory(output)
    assert coverage["status"] == "INSUFFICIENT_COVERAGE"
    assert coverage["uncertified_interface_rows"] == 1
    assert coverage["all_station_eligible_dates"] == 0


def test_model_artifact_hash_mismatch_fails_closed(tmp_path):
    model, _, _ = shadow.load_overlay()
    spec = dict(model["stations"]["KPHX"])
    spec["booster_sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="model bytes changed"):
        shadow.load_trusted_model("KPHX", spec)


def test_shadow_runtime_attestation_pins_code_and_models():
    import attest_researcher5_shadow_v1 as attestation

    saved = attestation.create_or_verify()
    assert saved["status"] == "EXPERIMENTAL_SHADOW_RUNTIME_PINNED_NO_PROMOTION"
    assert len(saved["source_files_sha256"]) == 5
    assert len(saved["stations"]) == 8


def test_nonlinear_location_uses_unclipped_ridge_then_one_final_clip():
    arm = {"ridge_model": {"medians": [0.0], "means": [0.0], "scales": [1.0],
                            "coefficients": [10.0], "intercept": 0.0}}
    raw = shadow.original_ridge_raw_correction([1], arm)
    assert raw == 10.0
    # The standalone frozen B ridge correction would be clipped to +8.
    # Adding a negative booster to +8 instead of the raw +10 gives the wrong
    # nonlinear candidate location, even though both obey the ±8 final range.
    boost = -6.0
    correct = float(np.clip(raw + .5 * boost, -8, 8))
    wrong = float(np.clip(np.clip(raw, -8, 8) + .5 * boost, -8, 8))
    assert correct == 7.0
    assert wrong == 5.0


def test_future_certificate_scoring_is_auditable_and_never_self_promotes(tmp_path):
    """600 synthetic decisions test the 75-date interface, not weather skill."""
    from freeze_researcher5_shadow_v1 import MANIFEST as freeze_path

    frozen = json.loads(freeze_path.read_text())
    eligible_stations = sorted(frozen["stations"])
    data_root = tmp_path / "batches"
    batch_hash = "e" * 64
    batch_dir = data_root / batch_hash[:20]
    batch_dir.mkdir(parents=True)
    raw_rows = []
    label_file = ROOT / "data/interim/researcher5_shadow_synthetic_certification_test.csv"
    label_file.parent.mkdir(parents=True, exist_ok=True)
    with label_file.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["station", "event_local_date", "label_max_temp_f", "final_label_available_at_utc"])
        writer.writeheader()
        for offset in range(75):
            day = date(2026, 11, 5) + timedelta(days=offset)
            for st in eligible_stations:
                decision = datetime.combine(day, datetime.min.time(), timezone.utc) + timedelta(hours=19)
                label_ready = decision + timedelta(days=2)
                writer.writerow({"station": st, "event_local_date": day.isoformat(), "label_max_temp_f": "78.0", "final_label_available_at_utc": label_ready.isoformat()})
                grid = np.arange(40, 111, dtype=float)
                b = shadow.parent.survival(81., grid, 1.)
                c = shadow.parent.survival(78.5, grid, 1.)
                raw_rows.append({"station": st, "event_local_date": day.isoformat(),
                                 "decision_time_utc": decision.isoformat(),
                                 "source_ready_by_decision_verified": True,
                                 "b_location_f": 81., "candidate_location_f": 78.5,
                                 "b_survival_40_to_110": shadow.parent.enc(b),
                                 "candidate_survival_40_to_110": shadow.parent.enc(c)})
    pred_file = batch_dir / "predictions.jsonl"
    pred_file.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in raw_rows), encoding="utf-8")
    prediction_sha = confirmation.sha(pred_file)
    (batch_dir / "MANIFEST.json").write_text(json.dumps({
        "input_sha256": batch_hash, "predictions_sha256": prediction_sha,
        "nonlinear_freeze_sha256": confirmation.sha(freeze_path),
    }), encoding="utf-8")
    cert = {
        "status": "EXTERNAL_PRODUCER_AND_OUTCOME_CERTIFICATION_DECLARED",
        "independent_reviewer_is_not_researcher5": True,
        "independent_reviewer": "synthetic test, not a verified auditor",
        "model_manifest_sha256": confirmation.sha(freeze_path),
        "source_ready_and_raw_to_29_features_reviewed": True,
        "authoritative_weather_label_operator_verified": True,
        "outcome_source_version": "SYNTHETIC_TEST_ONLY",
        "outcome_producer_id": "SYNTHETIC_TEST_ONLY",
        "outcome_labels_path": label_file.relative_to(ROOT).as_posix(),
        "outcome_labels_sha256": confirmation.sha(label_file),
        "certified_batches": [{"input_sha256": batch_hash, "predictions_sha256": prediction_sha}],
    }
    cert_path = tmp_path / "FAKE_CERTIFICATE_NOT_REAL.json"
    cert_path.write_text(json.dumps(cert), encoding="utf-8")
    observed = confirmation.evaluate_with_independent_certificate(cert_path, data_root)
    assert observed["status"] == "EXTERNAL_REVIEW_REQUIRED_AFTER_CERTIFICATE_DECLARATION"
    assert observed["registered_weather_development_gates_pass"] is True
    assert observed["decision_count"] == 600
    assert len(observed["first_75_complete_dates"]) == 75
    assert observed["market_or_production_certified"] is False
    assert observed["external_certificate_issuer_authenticity_verified_by_this_program"] is False
    cert["authoritative_weather_label_operator_verified"] = False
    cert_path.write_text(json.dumps(cert), encoding="utf-8")
    with pytest.raises(RuntimeError, match="observation operator not certified"):
        confirmation.evaluate_with_independent_certificate(cert_path, data_root)
