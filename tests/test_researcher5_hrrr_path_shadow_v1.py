"""Synthetic interface-only receipt checks, never real weather confirmation."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research"))

import attest_researcher5_hrrr_shadow_v1 as attest
import score_researcher5_hrrr_path_shadow_v1 as shadow


def fixture(tmp_path):
    m, frozen = shadow.load_transfer()
    src_dir = ROOT / "data/interim/researcher5_hrrr_path_gate_shadow_unit_source"
    src_dir.mkdir(parents=True, exist_ok=True)
    receipts = []
    for family in ("station_obs", "hrrr", "gfs", "gefs", "hrrr_supp", "lav"):
        path = src_dir / (family + ".txt")
        path.write_bytes((family + ": synthetic payload\n").encode())
        receipts.append({
            "family": family, "station": "KPHX", "product_id": "SYNTHETIC_TEST_" + family,
            "source_version": "SYNTHETIC_TEST_ONLY",
            "artifact_path": path.relative_to(ROOT).as_posix(),
            "artifact_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            ("observed_at_utc" if family == "station_obs" else "source_cycle_utc"): "2026-11-06T16:00:00Z",
            "first_received_utc": "2026-11-06T16:15:00Z",
            "parsed_ready_utc": "2026-11-06T16:17:00Z",
            "feature_ready_utc": "2026-11-06T16:20:00Z",
        })
    r = {
        "station": "KPHX", "event_local_date": "2026-11-06",
        "decision_time_utc": "2026-11-06T20:00:00Z",
        "max_temp_so_far_f": 74., "consensus_remaining_max_f": 77.,
        "features": {name: 0. for name in m["B_feature_order"]},
        "a_features": dict(zip(m["A_feature_order"], [180., -2., 3., 3.])),
        "a_forecast_cycle_utc": "2026-11-06T16:00:00Z",
        "a_feature_ready_utc": "2026-11-06T16:25:00Z",
        "a_raw_hrrr_sha256": next(p["artifact_sha256"] for p in receipts if p["family"] == "hrrr"),
        "a_feature_extractor_version": "SYNTHETIC_TEST_ONLY",
        "source_receipts": receipts, "missing_sources": {},
    }
    source = tmp_path / "synthetic_accepted_event.jsonl"
    source.write_text(json.dumps(r, sort_keys=True) + "\n", encoding="utf-8")
    return r, source


def test_experimental_transfer_and_code_sha_identity():
    data = attest.create_or_verify()
    assert data["real_source_producer_not_certified"] is True
    freeze, parent = shadow.load_transfer()
    assert len(freeze["stations"]) == 8
    assert len(freeze["B_feature_order"]) == 29
    assert freeze["forward_model_matches_original_OOF_coefficient_training"] is False


def test_predicts_source_verified_b_and_A_but_never_confirmed(tmp_path):
    data, file = fixture(tmp_path)
    out = tmp_path / "forecasts"
    first = shadow.score(file, out)
    second = shadow.score(file, out)
    assert first == second
    assert first["status"] == "SOURCE_INTERFACE_ONLY_NOT_CERTIFIED"
    assert first["row_count"] == 1
    assert first["gate_count"] == 1
    assert first["fit_performed"] is False
    record_path = out / first["input_sha256"][:20] / "predictions.jsonl"
    row = json.loads(record_path.read_text().strip())
    assert row["feature_derivation_independently_certified"] is False
    assert row["is_original_51_OOF_model"] is False
    assert row["b_location_f"] >= data["max_temp_so_far_f"]
    assert row["candidate_location_f"] >= data["max_temp_so_far_f"]
    assert len(row["candidate_survival_40_to_110_f"].split("|")) == 71


def test_missing_A_falls_back_exact_B_and_bad_sources_fail(tmp_path):
    raw, path = fixture(tmp_path)
    raw["a_features"] = {k: None for k in raw["a_features"]}
    raw.pop("a_forecast_cycle_utc")
    raw.pop("a_feature_ready_utc")
    raw.pop("a_raw_hrrr_sha256")
    raw["missing_sources"] = {"hrrr": "missing source"}
    raw["source_receipts"] = [r for r in raw["source_receipts"] if r["family"] != "hrrr"]
    raw["features"]["is_missing_hrrr"] = 1
    path.write_text(json.dumps(raw) + "\n")
    result = shadow.score(path, tmp_path / "missing")
    assert result["gate_count"] == 0
    p = tmp_path / "missing" / result["input_sha256"][:20] / "predictions.jsonl"
    prediction = json.loads(p.read_text().strip())
    assert prediction["candidate_location_f"] == prediction["b_location_f"]
    raw["a_features"]["hrrr_path_peak_lead_minutes"] = 180.
    path.write_text(json.dumps(raw) + "\n")
    with pytest.raises(RuntimeError, match="partial or unavailable HRRR"):
        shadow.score(path, tmp_path / "bad_a")


def test_source_a_cycle_ready_late_rejected(tmp_path):
    raw, path = fixture(tmp_path)
    raw["a_forecast_cycle_utc"] = "2026-11-06T13:00:00Z"
    path.write_text(json.dumps(raw) + "\n")
    with pytest.raises(RuntimeError, match="does not equal"):
        shadow.score(path, tmp_path / "bad_cycle")
    raw["a_forecast_cycle_utc"] = "2026-11-06T16:00:00Z"
    raw["a_feature_ready_utc"] = "2026-11-06T20:01:00Z"
    path.write_text(json.dumps(raw) + "\n")
    with pytest.raises(RuntimeError, match="as-of"):
        shadow.score(path, tmp_path / "late_a")


def test_a_cannot_claim_readiness_before_cited_hrrr_feature_pipeline(tmp_path):
    raw, path = fixture(tmp_path)
    # This timestamp follows raw receipt 16:15 but precedes the HRRR feature
    # completion 16:20. Previous adapter incorrectly allowed this A row.
    raw["a_feature_ready_utc"] = "2026-11-06T16:18:00Z"
    path.write_text(json.dumps(raw) + "\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="as-of"):
        shadow.score(path, tmp_path / "too_early")


def test_present_hrrr_requires_a_missing_reason_not_silent_suppression(tmp_path):
    raw, path = fixture(tmp_path)
    raw["a_features"] = {k: None for k in raw["a_features"]}
    path.write_text(json.dumps(raw) + "\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="explicit missing reason"):
        shadow.score(path, tmp_path / "silent_suppression")
    raw["a_missing_reason"] = "path_not_ready"
    path.write_text(json.dumps(raw) + "\n", encoding="utf-8")
    result = shadow.score(path, tmp_path / "declared_missing")
    assert result["gate_count"] == 0
    row = json.loads((tmp_path / "declared_missing" / result["input_sha256"][:20] / "predictions.jsonl").read_text())
    assert row["candidate_location_f"] == row["b_location_f"]
    assert row["A_missing_reason"] == "path_not_ready"


def test_a_raw_sha_requires_exact_cited_hrrr_receipt(tmp_path):
    raw, path = fixture(tmp_path)
    raw["a_raw_hrrr_sha256"] = "0" * 64
    path.write_text(json.dumps(raw) + "\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="raw source bytes"):
        shadow.score(path, tmp_path / "wrong_lineage")
