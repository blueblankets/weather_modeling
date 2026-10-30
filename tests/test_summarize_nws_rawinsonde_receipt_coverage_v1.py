from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
import summarize_nws_rawinsonde_receipt_coverage_v1 as coverage  # noqa: E402
from capture_nws_rawinsonde_receipts_v1 import exclusive_run_lock  # noqa: E402


def header(wmo: str = "72215", icao: str = "KFFC") -> dict[str, str]:
    return {
        "report_type": "TTAA",
        "time_group_yyggi": "29121",
        "wmo": wmo,
        "icao": icao,
        "site_name": "Peachtree City",
    }


def accepted_snapshot(name: str, received: str, headers: list[dict[str, str]]) -> dict[str, object]:
    body = f"metadata for {name}".encode()
    return {
        "capture_id": "capture-test",
        "snapshot_name": name,
        "status": "accepted",
        "url": f"https://tgftp.nws.noaa.gov/{name}",
        "body_bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "get_started_utc": received,
        "body_received_utc": received,
        "index_time_utc": received,
        "last_modified": received,
        "matching_report_headers": headers,
    }


class ReceiptCoverageSummaryTests(unittest.TestCase):
    def make_inputs(self, root: Path) -> tuple[Path, Path]:
        capture_dir = root / "capture"
        capture_dir.mkdir()
        source_sample = root / "source_sample.json"
        source_sample.write_text(
            json.dumps(
                {
                    "coverage_scope": {
                        "target_distances": {
                            "KATL": {
                                "nearest_candidates": [
                                    {
                                        "icao": "KFFC",
                                        "wmo": "72215",
                                        "site_name": "Peachtree City",
                                        "distance_km": 33.1,
                                    }
                                ]
                            },
                            "KMSY": {
                                "nearest_candidates": [
                                    {
                                        "icao": "KLIX",
                                        "wmo": "72233",
                                        "site_name": "Slidell",
                                        "distance_km": 58.2,
                                    }
                                ]
                            },
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        (capture_dir / "run.json").write_text(
            json.dumps(
                {
                    "run_id": "capture-test",
                    "planned_end_utc": "2026-10-30T13:00:00Z",
                    "profile_values_persisted": False,
                }
            ),
            encoding="utf-8",
        )
        (capture_dir / "complete.json").write_text(
            json.dumps(
                {
                    "status": "completed",
                    "stopped_utc": "2026-10-30T13:00:01Z",
                    "profile_values_persisted": False,
                }
            ),
            encoding="utf-8",
        )
        rows = [
            accepted_snapshot(
                "sn.0001.txt",
                "2026-10-30T12:40:00Z",
                [header(), header()],
            ),
            accepted_snapshot(
                "sn.0002.txt",
                "2026-10-30T12:45:00Z",
                [header()],
            ),
        ]
        (capture_dir / "snapshot_receipts.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
        )
        (capture_dir / "poll_receipts.jsonl").write_text("", encoding="utf-8")
        (capture_dir / "session_receipts.jsonl").write_text("", encoding="utf-8")
        (capture_dir / "state.json").write_text(
            json.dumps({"seen_snapshot_names": ["sn.0001.txt", "sn.0002.txt"], "terminal_snapshot_names": []}),
            encoding="utf-8",
        )
        return capture_dir, source_sample

    def test_summarizes_nearest_site_receipts_and_deduplicates_headers(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            capture_dir, source_sample = self.make_inputs(Path(temp))
            summary = coverage.build_coverage_summary(capture_dir, source_sample)

            self.assertEqual(summary["coverage"]["unique_report_identity_count"], 1)
            self.assertEqual(summary["coverage"]["duplicate_header_occurrences_within_snapshot"], 1)
            self.assertEqual(summary["target_nearest_site_coverage"]["KATL"]["unique_report_identity_count"], 1)
            self.assertEqual(
                summary["target_nearest_site_coverage"]["KATL"]["first_capture_receipt_utc"],
                "2026-10-30T12:40:00Z",
            )
            self.assertTrue(summary["target_nearest_site_coverage"]["KATL"]["any_report_header_seen"])
            self.assertFalse(summary["target_nearest_site_coverage"]["KMSY"]["any_report_header_seen"])
            self.assertFalse(summary["profile_values_persisted"])
            self.assertIn("not the source first-public time", summary["receipt_semantics"]["first_capture_receipt_utc"])

    def test_writes_deterministically_and_refuses_output_inside_capture(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            capture_dir, source_sample = self.make_inputs(Path(temp))
            output = Path(temp) / 'coverage_summary.json'
            first = coverage.write_coverage_summary(capture_dir, source_sample, output)
            first_bytes = output.read_bytes()
            second = coverage.write_coverage_summary(capture_dir, source_sample, output)

            self.assertEqual(first, second)
            self.assertEqual(output.read_bytes(), first_bytes)
            self.assertFalse(list(Path(temp).glob('coverage_summary.json.*.tmp')))
            with self.assertRaisesRegex(coverage.CoverageSummaryError, 'beside the capture'):
                coverage.write_coverage_summary(capture_dir, source_sample, capture_dir / 'coverage_summary.json')

    def test_refuses_incomplete_or_value_bearing_capture(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            capture_dir, source_sample = self.make_inputs(Path(temp))
            (capture_dir / "complete.json").unlink()
            with self.assertRaisesRegex(coverage.CoverageSummaryError, "terminal integrity audit"):
                coverage.build_coverage_summary(capture_dir, source_sample)

            (capture_dir / "complete.json").write_text(
                json.dumps({"status": "completed", "stopped_utc": "2026-10-30T13:00:01Z", "profile_values_persisted": False}),
                encoding="utf-8",
            )
            rows, _ = __import__("capture_nws_rawinsonde_receipts_v1").read_jsonl(
                capture_dir / "snapshot_receipts.jsonl"
            )
            rows[0]["matching_report_headers"][0]["temperature"] = 83.0
            (capture_dir / "snapshot_receipts.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
            )
            with self.assertRaisesRegex(coverage.CoverageSummaryError, "terminal integrity audit"):
                coverage.build_coverage_summary(capture_dir, source_sample)

    def test_refuses_to_race_an_active_collector(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            capture_dir, source_sample = self.make_inputs(Path(temp))
            with exclusive_run_lock(capture_dir / ".collector.lock"):
                with self.assertRaisesRegex(RuntimeError, "another collector"):
                    coverage.build_coverage_summary(capture_dir, source_sample)


if __name__ == "__main__":
    unittest.main()
