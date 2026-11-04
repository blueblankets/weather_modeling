import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from scripts.research.audit_goes18_dsr_csm_overlap_v1 import AuditError, build_audit
from scripts.research.collect_goes18_dsr_prospective_v1 import (
    parse_object_key,
    with_receipt_hash,
)


DSR_KEY = (
    "ABI-L2-DSRF/2026/304/04/"
    "OR_ABI-L2-DSRF-M6_G18_s20263040420000_e20263040430000_c20263040430100.nc"
)
CSM_KEY = (
    "ABI-L2-ACMC/2026/304/04/"
    "OR_ABI-L2-ACMC-M6_G18_s20263040421177_e20263040423552_c20263040424312.nc"
)
SCRIPT_SHA = "1" * 64
RANGE_READER_SHA = "2" * 64
REFERENCE_SHA = "3" * 64


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")


def create_inputs(
    root: Path,
    *,
    csm_start: str = "2026-10-31T04:21:17.700000Z",
    csm_end: str = "2026-10-31T04:23:55.200000Z",
    csm_first_listed: str = "2026-10-31T04:24:00Z",
    csm_retrieved: str = "2026-10-31T04:25:00Z",
    resumed_script_sha: str | None = None,
    register_resume_identity: bool = True,
) -> tuple[Path, Path]:
    dsr_dir = root / "dsr"
    csm_dir = root / "csm"
    dsr_config = {
        "experiment_id": "goes18_dsr_prospective_capture_v1",
        "mode": "prospective",
        "capture_start_utc": "2026-10-31T04:19:32Z",
        "stop_utc": "2026-11-13T08:00:00Z",
        "collector_script_sha256": SCRIPT_SHA,
        "range_reader_sha256": RANGE_READER_SHA,
        "task32_reference_sha256": REFERENCE_SHA,
    }
    write_json(dsr_dir / "run_config.json", dsr_config)
    scan = parse_object_key(DSR_KEY)
    windows = {
        station: {
            "raw_dqf_5x5": [[0] * 5 for _ in range(5)],
            "raw_dsr_5x5": [[100] * 5 for _ in range(5)],
            "decoded_dsr_5x5_w_m2": [[1.0] * 5 for _ in range(5)],
            "dqf_zero_pixels": 25,
            "fill_pixels": 0,
        }
        for station in ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
    }
    receipt = with_receipt_hash(
        {
            "schema_version": 1,
            "experiment_id": "goes18_dsr_prospective_capture_v1",
            "source_mode": "prospective",
            "object_key": DSR_KEY,
            "url": f"https://noaa-goes18.s3.amazonaws.com/{DSR_KEY}",
            "scan": scan,
            "s3_listing": {
                "first_observed_listing_utc": "2026-10-31T04:30:10Z",
                "listed_size_bytes": 100,
                "listed_etag": "etag-dsr",
            },
            "retrieval": {
                "end_utc": "2026-10-31T04:30:15Z",
                "range_payload_bytes_actual": 100,
                "range_receipts": [
                    {
                        "status": 206,
                        "range": "bytes=0-99",
                        "content_range": "bytes 0-99/100",
                        "expected_bytes": 100,
                        "bytes_received": 100,
                        "sha256": "a" * 64,
                        "etag": '"etag-dsr"',
                    }
                ],
            },
            "object_identity": {
                "head_size_bytes": 100,
                "head_etag": "etag-dsr",
            },
            "source_metadata": {"dsr_attributes": {"_FillValue": 65535}},
            "parser": {
                "script_sha256": resumed_script_sha or SCRIPT_SHA,
                "range_reader_sha256": RANGE_READER_SHA,
                "task32_reference_sha256": REFERENCE_SHA,
            },
            "station_windows": windows,
        }
    )
    write_json(dsr_dir / "objects" / "receipt.json", receipt)
    dsr_ledger = dsr_dir / "ledger" / "events_000001.jsonl"
    dsr_ledger.parent.mkdir(parents=True, exist_ok=True)
    dsr_events = []
    if resumed_script_sha and register_resume_identity:
        dsr_events.append(
            {
                "event": "collector_resume_code_identity",
                "original_run_config_script_sha256": SCRIPT_SHA,
                "active_script_sha256": resumed_script_sha,
                "reason": "source-only recovery code",
            }
        )
    dsr_events.append(
        {
            "event": "object_accepted",
            "object_key": DSR_KEY,
            "receipt_sha256": receipt["receipt_sha256"],
        }
    )
    dsr_ledger.write_text(
        "".join(json.dumps(event) + "\n" for event in dsr_events)
    )

    accepted_event = {
        "event_type": "accepted",
        "experiment_id": "goes18-acm-csm-prospective-receipt-v1",
        "status": "accepted",
        "source_key": CSM_KEY,
        "source_url": f"https://noaa-goes18.s3.amazonaws.com/{CSM_KEY}",
        "http_status": 200,
        "s3_etag": '"etag-csm"',
        "response_etag": '"etag-csm"',
        "size_bytes": 200,
        "content_length_header": "200",
        "sha256": "b" * 64,
        "netcdf_identity": {"platform_id": "G18", "scene_id": "CONUS"},
        "scan_start_utc": csm_start,
        "scan_end_utc": csm_end,
        "first_listed_at_local_utc": csm_first_listed,
        "retrieved_at_utc": csm_retrieved,
        "stored_relative_path": f"objects/{CSM_KEY}",
    }
    write_json(
        csm_dir / "capture_manifest.json",
        {
            "experiment_id": "goes18-acm-csm-prospective-receipt-v1",
            "accepted_objects": 1,
            "status": "running",
            "source": {"product_prefix": "ABI-L2-ACMC"},
            "last_poll_finished_at_utc": "2026-10-31T04:25:01Z",
        },
    )
    ledger = csm_dir / "capture_ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(json.dumps(accepted_event) + "\n")
    return dsr_dir, csm_dir


class DsrCsmOverlapAuditTests(unittest.TestCase):
    def test_recovery_receipt_hash_is_accepted_when_bound_in_ledger(self) -> None:
        recovery_sha = "4" * 64
        with tempfile.TemporaryDirectory() as temporary:
            dsr_dir, csm_dir = create_inputs(
                Path(temporary), resumed_script_sha=recovery_sha
            )
            result = build_audit(dsr_dir, csm_dir)
            self.assertEqual(result["counts"]["accepted_identity_valid_dsr_receipts"], 1)
            self.assertEqual(result["counts"]["rejected_dsr_receipts"], [])
            self.assertIn(
                recovery_sha,
                result["input_identities"]["dsr_collector_script_sha256_identities"],
            )

    def test_recovery_receipt_hash_without_ledger_identity_is_rejected(self) -> None:
        recovery_sha = "4" * 64
        with tempfile.TemporaryDirectory() as temporary:
            dsr_dir, csm_dir = create_inputs(
                Path(temporary),
                resumed_script_sha=recovery_sha,
                register_resume_identity=False,
            )
            result = build_audit(dsr_dir, csm_dir)
            self.assertEqual(result["counts"]["accepted_identity_valid_dsr_receipts"], 0)
            self.assertIn(
                "not bound by run configuration or recovery ledger",
                result["counts"]["rejected_dsr_receipts"][0]["reason"],
            )

    def test_matches_positive_intersection_and_keeps_dqf_coverage_separate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            dsr_dir, csm_dir = create_inputs(Path(temporary))
            result = build_audit(dsr_dir, csm_dir)
            self.assertEqual(result["status"], "computed_single_receipt")
            self.assertEqual(result["counts"]["unique_overlapping_dsr_csm_pairs"], 1)
            self.assertEqual(result["counts"]["dsr_scans_with_any_csm_overlap"], 1)
            self.assertEqual(result["per_station_dsr_dqf0_coverage"]["KSEA"]["all_dqf0_fraction"], 1.0)
            self.assertFalse(result["method"]["first_publication_time_inferred"])
            self.assertFalse(result["method"]["weather_labels_forecasts_market_prices_scores_used"])

    def test_touching_scan_endpoints_do_not_count_as_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            dsr_dir, csm_dir = create_inputs(
                Path(temporary),
                csm_start="2026-10-31T04:30:00Z",
                csm_end="2026-10-31T04:33:00Z",
                csm_first_listed="2026-10-31T04:33:10Z",
                csm_retrieved="2026-10-31T04:33:15Z",
            )
            result = build_audit(dsr_dir, csm_dir)
            self.assertEqual(result["counts"]["unique_overlapping_dsr_csm_pairs"], 0)
            self.assertEqual(result["counts"]["unmatched_accepted_dsr_scans"], 1)

    def test_rejects_conflicting_csm_response_etag(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            dsr_dir, csm_dir = create_inputs(Path(temporary))
            ledger = csm_dir / "capture_ledger.jsonl"
            event = json.loads(ledger.read_text().strip())
            event["response_etag"] = '"different"'
            ledger.write_text(json.dumps(event) + "\n")
            with self.assertRaises(AuditError):
                build_audit(dsr_dir, csm_dir)

    def test_uncommitted_receipt_does_not_count_as_accepted_and_torn_tail_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            dsr_dir, csm_dir = create_inputs(Path(temporary))
            ledger = dsr_dir / "ledger" / "events_000001.jsonl"
            ledger.write_text(
                '{"event":"poll_complete"}\n{"event":"object_accept'
            )
            result = build_audit(dsr_dir, csm_dir)
            self.assertEqual(result["counts"]["accepted_identity_valid_dsr_receipts"], 0)
            self.assertEqual(result["input_identities"]["dsr_partial_ledger_tails"], ["events_000001.jsonl"])
            self.assertEqual(result["counts"]["rejected_dsr_receipts"][0]["reason"].split(":", 1)[0], "AuditError")

    def test_dqf0_fill_pixels_do_not_count_as_usable_flux(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            dsr_dir, csm_dir = create_inputs(Path(temporary))
            receipt_path = next((dsr_dir / "objects").glob("*.json"))
            receipt = json.loads(receipt_path.read_text())
            for window in receipt["station_windows"].values():
                window["raw_dsr_5x5"] = [[65535] * 5 for _ in range(5)]
                window["decoded_dsr_5x5_w_m2"] = [[None] * 5 for _ in range(5)]
                window["fill_pixels"] = 25
            receipt = with_receipt_hash(receipt)
            write_json(receipt_path, receipt)
            ledger = dsr_dir / "ledger" / "events_000001.jsonl"
            ledger.write_text(
                json.dumps(
                    {
                        "event": "object_accepted",
                        "object_key": DSR_KEY,
                        "receipt_sha256": receipt["receipt_sha256"],
                    }
                )
                + "\n"
            )
            result = build_audit(dsr_dir, csm_dir)
            ksea = result["per_station_dsr_dqf0_coverage"]["KSEA"]
            self.assertEqual(ksea["all_dqf0_fraction"], 1.0)
            self.assertEqual(ksea["all_valid_flux_fraction"], 0.0)

    def test_corrupt_receipt_is_rejected_and_does_not_create_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            dsr_dir, csm_dir = create_inputs(Path(temporary))
            path = next((dsr_dir / "objects").glob("*.json"))
            receipt = json.loads(path.read_text())
            receipt["object_identity"]["head_etag"] = "tampered"
            write_json(path, receipt)
            result = build_audit(dsr_dir, csm_dir)
            self.assertEqual(result["counts"]["accepted_identity_valid_dsr_receipts"], 0)
            self.assertEqual(result["counts"]["rejected_dsr_receipts"][0]["reason"].split(":", 1)[0], "AuditError")
            self.assertEqual(result["counts"]["unique_overlapping_dsr_csm_pairs"], 0)


if __name__ == "__main__":
    unittest.main()

