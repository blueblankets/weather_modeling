#!/usr/bin/env python3
"""Read-only identity and chronology audit of Researcher 6's frozen #48 result."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import re
import subprocess
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

RESULT_COMMIT = "3831ebbe930b09eff41782b0124396f9751513d6"
REGISTRY_FREEZE = "bf94cba63ee4b69fcc721ceaad6ac7ad1ba12291"
SCORER_FREEZE = "42fb35c1c663b897afa2cc2642294ad1f5455551"
R5_COMMIT = "3b63cf6"
EXPERIMENT_ID = "researcher6_prequential_residual_v1"
REGISTRY_PATH = "experiments/registry/researcher6_prequential_residual_v1.json"
SCORER_PATH = "scripts/research/score_researcher6_prequential_residual_v1.py"
SOURCE_ADAPTER_PATH = "scripts/research/audit_researcher6_r5_clean_source_v1.py"
MANIFEST_PATH = "reports/research/researcher6_prequential_residual_v1/scored/manifest.json"
FOLDS_PATH = "reports/research/researcher6_prequential_residual_v1/scored/folds.json"
METRICS_PATH = "reports/research/researcher6_prequential_residual_v1/scored/metrics.json"
SAVED_AUDIT_PATH = "reports/research/researcher6_prequential_residual_v1/scored/SAVED_OUTPUT_AUDIT.json"
CANDIDATE_PATH = "reports/research/researcher6_prequential_residual_v1/scored/predictions.csv.gz"
B_PRED_PATH = "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
B_SIDECAR_PATH = "reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"
B_MANIFEST_PATH = "reports/research/full_history_feature_mechanisms_v1/sidecars/B.MANIFEST.json"
R5_SCORER_PATH = "scripts/research/score_researcher5_nonlinear_c1b_v1.py"
R5_SCORER_SHA256 = "7577a4e3a183793895c5428163d9ecc012b4cfb4eca72fe1413add110b8b4495"
R6_REGISTRY_SHA256 = "2f38ccf2ef3d9661e6d51693f1965f9ea9e714989eef7aa742d7052397c2fe0a"
R6_SCORER_SHA256 = "3bae90513f7cbd7427dcd8987c541d66ba3e9cf4376dfc34418e9e8e648fd2c5"
PREDICTIONS_SHA256 = "2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0"
B_PREDICTIONS_SHA256 = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
B_SIDECAR_SHA256 = "4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375"
B_MANIFEST_SHA256 = "22a2a90c45738f6bfbe978b853e1c0a9231c5fff0eb63c704c6bff045f91ad62"
STAGE1_MANIFEST_SHA256 = "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325"
EXPECTED_KEYS = 42_657
EXPECTED_FOLDS = 28
STATIONS = {"KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA"}
KEY_COLUMNS = ("station", "fold_id", "event_local_date", "decision_time_utc")


def git_blob(root: Path, revision: str, path: str) -> bytes:
    return subprocess.run(["git", "show", f"{revision}:{path}"], cwd=root,
                          check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_blob(root: Path, revision: str, path: str, expected_sha: str,
               expected_bytes: int | None = None) -> bytes:
    data = git_blob(root, revision, path)
    if sha256(data) != expected_sha:
        raise ValueError(f"Git object hash mismatch for {revision}:{path}")
    if expected_bytes is not None and len(data) != expected_bytes:
        raise ValueError(f"Git object size mismatch for {revision}:{path}")
    return data


def read_csv_fields(data: bytes, required: tuple[str, ...]) -> tuple[list[dict[str, str]], list[str]]:
    with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as gz:
        reader = csv.reader(io.TextIOWrapper(gz, encoding="utf-8", newline=""))
        header = next(reader)
        index = {name: pos for pos, name in enumerate(header)}
        missing = set(required) - set(index)
        if missing:
            raise ValueError(f"prediction file lacks fields {sorted(missing)}")
        selected = []
        for row in reader:
            if len(row) != len(header):
                raise ValueError("prediction CSV row width changed")
            selected.append({name: row[index[name]] for name in required})
    return selected, header


def prediction_key(row: dict[str, str]) -> tuple[str, int, str, str]:
    return (row["station"], int(row["fold_id"]), row["event_local_date"],
            row["decision_time_utc"])


def lf_to_crlf(raw: bytes) -> bytes:
    if b"\r\n" in raw:
        raise ValueError("expected LF-normalized Git blob before CRLF checkout transform")
    return raw.replace(b"\n", b"\r\n")


def audit(root: Path) -> dict[str, Any]:
    registry_frozen = check_blob(root, REGISTRY_FREEZE, REGISTRY_PATH, R6_REGISTRY_SHA256)
    registry_result = check_blob(root, RESULT_COMMIT, REGISTRY_PATH, R6_REGISTRY_SHA256)
    scorer_frozen = check_blob(root, SCORER_FREEZE, SCORER_PATH, R6_SCORER_SHA256)
    scorer_result = check_blob(root, RESULT_COMMIT, SCORER_PATH, R6_SCORER_SHA256)
    if registry_frozen != registry_result or scorer_frozen != scorer_result:
        raise ValueError("pre-score registry/scorer bytes changed in the result commit")
    registry = json.loads(registry_frozen)
    if registry.get("experiment_id") != EXPERIMENT_ID or registry.get("search_limit") != 1:
        raise ValueError("registry identity or one-candidate limit differs")

    candidate_blob = check_blob(root, RESULT_COMMIT, CANDIDATE_PATH, PREDICTIONS_SHA256,
                                1_963_980)
    baseline_blob = check_blob(root, RESULT_COMMIT, B_PRED_PATH, B_PREDICTIONS_SHA256)
    sidecar_blob = check_blob(root, RESULT_COMMIT, B_SIDECAR_PATH, B_SIDECAR_SHA256)
    b_manifest_blob = git_blob(root, RESULT_COMMIT, B_MANIFEST_PATH)
    r5_scorer = check_blob(root, R5_COMMIT, R5_SCORER_PATH, R5_SCORER_SHA256)
    source_adapter = git_blob(root, RESULT_COMMIT, SOURCE_ADAPTER_PATH)
    scorer_text = scorer_frozen.decode("utf-8")
    source_text = source_adapter.decode("utf-8")

    manifest = json.loads(git_blob(root, RESULT_COMMIT, MANIFEST_PATH))
    artifact_ids = manifest["artifacts"]
    folds_blob = git_blob(root, RESULT_COMMIT, FOLDS_PATH)
    metrics_blob = git_blob(root, RESULT_COMMIT, METRICS_PATH)
    attrs = git_blob(root, RESULT_COMMIT, ".gitattributes").decode("utf-8")
    folds_rule = re.search(r"(?m)^reports/research/researcher6_prequential_residual_v1/scored/folds\.json text eol=crlf$", attrs)
    metrics_rule = re.search(r"(?m)^reports/research/researcher6_prequential_residual_v1/scored/metrics\.json text eol=crlf$", attrs)
    b_manifest_rule = re.search(r"(?m)^reports/research/full_history_feature_mechanisms_v1/sidecars/B\.MANIFEST\.json text eol=crlf$", attrs)
    if not folds_rule or not metrics_rule or not b_manifest_rule:
        raise ValueError("recorded CRLF checkout rules for frozen JSON artifacts are missing")
    restored_folds = lf_to_crlf(folds_blob)
    restored_metrics = lf_to_crlf(metrics_blob)
    restored_b_manifest = lf_to_crlf(b_manifest_blob)
    for name, raw, restored in (("folds.json", folds_blob, restored_folds),
                                ("metrics.json", metrics_blob, restored_metrics),
                                ("B.MANIFEST.json", b_manifest_blob, restored_b_manifest)):
        expected_sha = (artifact_ids[name]["sha256"] if name in artifact_ids
                        else B_MANIFEST_SHA256)
        expected_bytes = (int(artifact_ids[name]["bytes"]) if name in artifact_ids
                          else len(restored_b_manifest))
        if len(restored) != expected_bytes or sha256(restored) != expected_sha:
            raise ValueError(f"checkout-normalized {name} identity differs from the manifest")

    folds = json.loads(folds_blob)
    metrics = json.loads(metrics_blob)
    saved_audit = json.loads(git_blob(root, RESULT_COMMIT, SAVED_AUDIT_PATH))
    b_feature_manifest = json.loads(b_manifest_blob)
    b_output_manifest = b_feature_manifest.get("output", {})
    expected_B_features = [
        "hrrr_obs_residual_f",
        "hrrr_obs_residual_innovation_f",
        "gfs_obs_residual_f",
        "gfs_obs_residual_innovation_f",
    ]
    if (b_feature_manifest.get("feature_columns") != expected_B_features or
            b_output_manifest.get("sha256") != B_SIDECAR_SHA256 or
            int(b_output_manifest.get("bytes", -1)) != len(sidecar_blob) or
            b_output_manifest.get("fields", []) != [
                *b_feature_manifest.get("key_columns", []),
                *expected_B_features,
                "forecast_source_sha256",
                "observation_source_sha256",
                "stage1_panel_manifest_sha256",
                "missing_reason",
            ] or
            b_feature_manifest.get("stage1_panel_manifest", {}).get("sha256") != STAGE1_MANIFEST_SHA256 or
            b_feature_manifest.get("labels_or_outcomes_read") is not False or
            b_feature_manifest.get("market_or_outcome_data_read") is not False):
        raise ValueError("frozen B sidecar manifest does not bind the expected source-only artifact")
    if len(folds) != EXPECTED_FOLDS:
        raise ValueError("fold metadata count differs from the frozen 28-fold design")
    if manifest.get("registration_sha256") != R6_REGISTRY_SHA256:
        raise ValueError("result manifest does not bind the pre-score registry")
    if manifest.get("r5_original_scorer_sha256") != R5_SCORER_SHA256:
        raise ValueError("result manifest does not bind the pinned R5 scorer")
    if manifest.get("frozen_B_sha256") != B_PREDICTIONS_SHA256:
        raise ValueError("result manifest does not bind frozen B predictions")
    if manifest.get("clean_B_sidecar_sha256") != B_SIDECAR_SHA256:
        raise ValueError("result manifest does not bind the local B feature sidecar")
    if manifest.get("canonical_stage1_manifest_sha256") != STAGE1_MANIFEST_SHA256:
        raise ValueError("result manifest does not bind canonical Stage-1 identity")
    if manifest.get("clean_source_redirection", {}).get("opened_unhanded_source_path") is not False:
        raise ValueError("manifest does not attest clean local source redirection")
    if metrics.get("forecast_source_arrival_verified") is not False:
        raise ValueError("source-arrival limitation is absent from scored metadata")
    if metrics.get("exact_Kalshi_settlement_label_bound") is not False:
        raise ValueError("settlement-label limitation is absent from scored metadata")
    if saved_audit.get("result") != "INDEPENDENT_SAVED_OUTPUT_RECONSTRUCTION_PASS":
        raise ValueError("owner's saved-output audit is not marked passed")

    candidate_rows, candidate_header = read_csv_fields(candidate_blob, KEY_COLUMNS + ("selected_blend",))
    baseline_rows, baseline_header = read_csv_fields(baseline_blob, KEY_COLUMNS)
    candidate_keys = [prediction_key(r) for r in candidate_rows]
    baseline_keys = [prediction_key(r) for r in baseline_rows]
    if len(candidate_rows) != EXPECTED_KEYS or len(baseline_rows) != EXPECTED_KEYS:
        raise ValueError("candidate or frozen B prediction row count differs")
    if len(set(candidate_keys)) != EXPECTED_KEYS or len(set(baseline_keys)) != EXPECTED_KEYS:
        raise ValueError("duplicate candidate or frozen B test key")
    if set(candidate_keys) != set(baseline_keys):
        raise ValueError("candidate keys do not match frozen B decision keys exactly")
    if {key[0] for key in candidate_keys} != STATIONS:
        raise ValueError("candidate station set differs from the frozen eight-station population")

    fold_by_key = {(item["station"], int(item["fold_id"])): item for item in folds}
    if len(fold_by_key) != EXPECTED_FOLDS:
        raise ValueError("duplicate station/fold metadata")
    station_folds = Counter(item["station"] for item in folds)
    if set(station_folds) != STATIONS:
        raise ValueError("fold metadata station set differs")
    candidate_fold_rows: Counter[tuple[str, int]] = Counter()
    candidate_blends: dict[tuple[str, int], set[float]] = defaultdict(set)
    for row in candidate_rows:
        key = (row["station"], int(row["fold_id"]))
        candidate_fold_rows[key] += 1
        candidate_blends[key].add(float(row["selected_blend"]))

    chronological_folds = []
    min_complete_days = 10**9
    max_complete_days = 0
    total_oof_dates = 0
    total_oof_rows = 0
    for fold in folds:
        station, fold_id = fold["station"], int(fold["fold_id"])
        key = (station, fold_id)
        oof = fold["oof"]
        blocks = oof["blocks"]
        if len(blocks) != 4 or float(oof["fixed_inner_ridge_alpha"]) != 10.0:
            raise ValueError(f"registered OOF block or ridge-alpha mismatch for {key}")
        first = date.fromisoformat(blocks[0]["target_first_date"])
        calibration_start = first + timedelta(days=91)
        expected = []
        for n in range(4):
            start = calibration_start - timedelta(days=91 - n * 21)
            end = start + timedelta(days=21)
            latest_train = start - timedelta(days=7)
            expected.append((start, end, latest_train))
        block_dates = set()
        target_date_sum = 0
        target_row_sum = 0
        block_audit = []
        for observed, (start, end, latest_train) in zip(blocks, expected, strict=True):
            actual = (date.fromisoformat(observed["target_first_date"]),
                      date.fromisoformat(observed["target_end_exclusive"]),
                      date.fromisoformat(observed["latest_allowed_ridge_train_date"]))
            actual_train = date.fromisoformat(observed["actual_last_ridge_train_date"])
            if actual != (start, end, latest_train) or actual_train > latest_train:
                raise ValueError(f"OOF target/training boundary mismatch for {key}")
            if observed["target_first_date"] >= observed["target_end_exclusive"]:
                raise ValueError(f"empty OOF target range for {key}")
            if (end - start).days != 21 or (start - actual_train).days < 7:
                raise ValueError(f"OOF target length or 7-day gap fails for {key}")
            if start < calibration_start - timedelta(days=91) or end > calibration_start - timedelta(days=7):
                raise ValueError(f"OOF target reaches too near calibration for {key}")
            if start in block_dates:
                raise ValueError(f"OOF blocks overlap for {key}")
            block_dates.update(start + timedelta(days=i) for i in range(21))
            if int(observed["target_dates"]) < 1 or int(observed["target_dates"]) > 21:
                raise ValueError(f"invalid represented OOF days for {key}")
            target_date_sum += int(observed["target_dates"])
            target_row_sum += int(observed["target_rows"])
            block_audit.append({
                "target_start": start.isoformat(),
                "target_end_exclusive": end.isoformat(),
                "latest_allowed_training_date": latest_train.isoformat(),
                "observed_last_training_date": actual_train.isoformat(),
                "target_dates": int(observed["target_dates"]),
                "target_rows": int(observed["target_rows"]),
            })
        complete_days = int(oof["oof_complete_B_dates"])
        min_complete_days = min(min_complete_days, complete_days)
        max_complete_days = max(max_complete_days, complete_days)
        total_oof_dates += target_date_sum
        total_oof_rows += target_row_sum
        if (oof.get("oof_row_disjoint") is not True or
                oof.get("disabled_no_B_support") is not False or
                target_date_sum != int(oof["oof_target_dates"]) or
                target_row_sum != int(oof["oof_target_rows"]) or
                complete_days < 40):
            raise ValueError(f"OOF disjointness, support, or totals mismatch for {key}")
        calibration_scores = {float(k): float(v) for k, v in fold["calibration_crps_by_blend"].items()}
        if set(calibration_scores) != {0.0, 0.25, 0.5} or any(not math.isfinite(v) for v in calibration_scores.values()):
            raise ValueError(f"registered calibration blend set differs for {key}")
        selected = min(calibration_scores, key=lambda b: (calibration_scores[b], b))
        recorded = float(fold["chosen_calibration_blend"])
        if selected != recorded or candidate_blends[key] != {recorded}:
            raise ValueError(f"calibration-selected blend differs in saved output for {key}")
        if candidate_fold_rows[key] != int(fold["test_rows"]):
            raise ValueError(f"candidate test row count differs from fold metadata for {key}")
        chronological_folds.append({
            "station": station, "fold_id": fold_id,
            "inner_oof_blocks": block_audit,
            "oof_target_dates": target_date_sum,
            "oof_target_rows": target_row_sum,
            "complete_B_target_dates": complete_days,
            "selected_calibration_blend": recorded,
            "calibration_blend_selection_matches_saved_rows": True,
            "test_rows_match_saved_candidate": True,
        })

    required_source_claims = (
        "def windows(calibration_start: date)",
        "training = np.flatnonzero(dates <= last_train.isoformat())",
        "if any(s >= calibration_start.isoformat() for s in d)",
        'full = [r for r in rows[st] if r["date"] < cal_start.isoformat()]',
        'and max(r["date"] for r in cal) < min(r["date"] for r in test)',
        'blend = min(BLENDS, key=lambda b: (cal_scores[str(b)], b))',
        'candidate_crps = v5.crps_rows(v5.target_survival(te["labels"], GRID), prob)',
    )
    if not all(snippet in scorer_text for snippet in required_source_claims):
        raise ValueError("scorer's registered chronology guards differ from the reviewed code")
    if "Never traverses or opens the unhanded full-history builder worktree." not in source_text:
        raise ValueError("clean source adapter no longer documents its isolation boundary")
    if "foreign_source_path_opened" not in source_text or "actual_read_relative_path" not in source_text:
        raise ValueError("source adapter does not record path redirection")
    if ("point-in-time decision availability" not in registry["causal_availability_rules"] or
            "source receipt/consumer-ready times" not in registry["causal_availability_rules"] or
            "remain unverified" not in registry["causal_availability_rules"]):
        raise ValueError("registry no longer states source-time and settlement limitations")

    with gzip.GzipFile(fileobj=io.BytesIO(sidecar_blob), mode="rb") as gz:
        sidecar_header = next(csv.reader(io.TextIOWrapper(gz, encoding="utf-8", newline="")))
    time_provenance_columns = [name for name in sidecar_header
                               if any(token in name.lower() for token in
                                      ("available", "published", "receipt", "parse_ready", "consumer_ready"))]
    manifest_fields = (list(b_feature_manifest.get("feature_columns", [])) +
                       list(b_output_manifest.get("fields", [])))
    manifest_time_provenance_columns = sorted({
        name for name in manifest_fields
        if any(token in name.lower() for token in
               ("available", "published", "receipt", "parse_ready", "consumer_ready"))
    })
    return {
        "schema_version": 1,
        "audit_id": "researcher3_r6_prequential_audit_v1",
        "status": "CHRONOLOGY_AND_IDENTITY_AUDIT_PASS_WITH_SOURCE_ASOF_LIMITATION",
        "scope": "read-only source, chronology, and training review of exposed #48 output; no refit, rescore, or collection",
        "identities": {
            "result_commit": RESULT_COMMIT,
            "pre_score_registry_commit": REGISTRY_FREEZE,
            "pre_score_scorer_commit": SCORER_FREEZE,
            "registry_sha256_frozen_and_result": sha256(registry_frozen),
            "scorer_sha256_prescore_and_result": sha256(scorer_frozen),
            "candidate_predictions": {"path": CANDIDATE_PATH, "bytes": len(candidate_blob),
                                      "sha256": sha256(candidate_blob)},
            "frozen_B_predictions": {"path": B_PRED_PATH, "bytes": len(baseline_blob),
                                     "sha256": sha256(baseline_blob)},
            "B_sidecar": {"path": B_SIDECAR_PATH, "bytes": len(sidecar_blob),
                          "sha256": sha256(sidecar_blob)},
            "B_sidecar_manifest": {
                "path": B_MANIFEST_PATH,
                "git_blob_bytes": len(b_manifest_blob),
                "git_blob_sha256": sha256(b_manifest_blob),
                "crlf_checkout_bytes": len(restored_b_manifest),
                "crlf_checkout_sha256": sha256(restored_b_manifest),
                "feature_columns": b_feature_manifest["feature_columns"],
                "output_fields": b_output_manifest["fields"],
                "source_time_provenance_fields": manifest_time_provenance_columns,
                "output_binds_B_sidecar_sha256_and_size": True,
                "output_binds_Stage1_manifest_sha256": True,
            },
            "pinned_R5_scorer": {"commit": R5_COMMIT, "bytes": len(r5_scorer),
                                 "sha256": sha256(r5_scorer)},
            "stage1_manifest_sha256_claim_in_result_manifest": STAGE1_MANIFEST_SHA256,
            "folds_json_git_blob": {"bytes": len(folds_blob), "sha256": sha256(folds_blob),
                                    "crlf_checkout_bytes": len(restored_folds),
                                    "crlf_checkout_sha256": sha256(restored_folds)},
            "metrics_json_git_blob": {"bytes": len(metrics_blob), "sha256": sha256(metrics_blob),
                                      "crlf_checkout_bytes": len(restored_metrics),
                                      "crlf_checkout_sha256": sha256(restored_metrics)},
            "feature_time_provenance_columns_in_B_sidecar_header": time_provenance_columns,
            "feature_time_provenance_fields_in_B_manifest": manifest_time_provenance_columns,
        },
        "row_key_audit": {
            "candidate_rows": len(candidate_rows),
            "frozen_B_rows": len(baseline_rows),
            "candidate_unique_keys": len(set(candidate_keys)),
            "frozen_B_unique_keys": len(set(baseline_keys)),
            "exact_key_match": set(candidate_keys) == set(baseline_keys),
            "candidate_key_fields_read": list(KEY_COLUMNS) + ["selected_blend"],
            "candidate_label_values_or_crps_rows_read": False,
            "fold_test_row_counts_match_saved_candidate": True,
            "stations": sorted(STATIONS),
            "candidate_fold_count": len(candidate_fold_rows),
            "fold_rows_total": sum(candidate_fold_rows.values()),
        },
        "chronology_audit": {
            "frozen_fold_count": len(folds),
            "four_registered_21_day_blocks_per_fold": True,
            "verified_inner_OOF_target_block_count": sum(len(f["oof"]["blocks"]) for f in folds),
            "total_OOF_target_dates_across_station_folds": total_oof_dates,
            "total_OOF_target_rows_across_station_folds": total_oof_rows,
            "OOF_target_windows_end_at_least_7_days_before_calibration": True,
            "inner_ridge_training_ends_at_least_7_days_before_each_target": True,
            "all_recorded_training_dates_are_within_allowed_cutoff": True,
            "OOF_target_dates_and_rows_match_fold_totals": True,
            "minimum_and_maximum_complete_B_target_dates": [min_complete_days, max_complete_days],
            "all_folds_meet_40_complete_day_fail_safe": True,
            "single_calibration_selected_blend_matches_prediction_rows": True,
            "folds": chronological_folds,
            "reviewed_source_guards": list(required_source_claims),
        },
        "source_and_settlement_limits": {
            "source_adapter_pins_R5_code_and_redirects_B_sidecar_to_local_hash": True,
            "source_adapter_claims_unhanded_builder_not_opened": True,
            "forecast_source_arrival_verified": False,
            "consumer_ready_time_verified": False,
            "B_sidecar_or_manifest_has_feature_arrival_receipts": bool(
                time_provenance_columns or manifest_time_provenance_columns
            ),
            "B_sidecar_and_manifest_time_provenance_fields": {
                "sidecar_header": time_provenance_columns,
                "manifest_output": manifest_time_provenance_columns,
            },
            "ACIS_vs_exchange_settlement_label_bound": False,
            "owner_manifest_clean_source_redirection_attests_no_foreign_path": True,
            "consequence": "The internal training chronology is mechanically valid, but causal availability of the 29-feature inputs and exact settlement label is not established; the reported improvement remains exposed retrospective development evidence.",
        },
        "result_context_not_recomputed": {
            "recorded_owner_parent_parity_verdict": metrics["baseline_parent_parity"]["verdict"],
            "recorded_owner_saved_output_audit": saved_audit["result"],
            "candidate_training_or_model_scoring_repeated": False,
            "market_RPS_or_execution_evaluated": False,
        },
        "verdict": "No material chronology/identity defect found in the frozen implementation; source-time and settlement gates remain open, so no causal, fresh-confirmation, market-edge, or production claim follows.",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--output", type=Path,
                        default=Path(__file__).with_name("INDEPENDENT_AUDIT.json"))
    args = parser.parse_args()
    result = audit(args.root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "output": str(args.output),
                      "identities": result["identities"],
                      "rows": result["row_key_audit"],
                      "chronology": result["chronology_audit"],
                      "limits": result["source_and_settlement_limits"]}, indent=2))


if __name__ == "__main__":
    main()
