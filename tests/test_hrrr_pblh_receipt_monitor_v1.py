from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.research.monitor_hrrr_pblh_receipt_v1 import (
    RAW_ROOT,
    atomic_verified_payload,
    exclusive_lock,
    parse_cycle,
    parse_hpbl_index,
    validate_range_response,
)


class HrrrPblhReceiptMonitorTests(unittest.TestCase):
    def test_index_parser_binds_cycle_field_and_exact_range(self) -> None:
        cycle = parse_cycle("2026103100")
        body = (
            b"1:0:d=2026103100:TMP:2 m above ground:1 hour fcst:\n"
            b"2:123:d=2026103100:HPBL:surface:1 hour fcst:\n"
            b"3:4096:d=2026103100:PRES:surface:1 hour fcst:\n"
        )
        result = parse_hpbl_index(body, cycle)
        self.assertEqual(result["line_number"], 2)
        self.assertEqual(result["range_start"], 123)
        self.assertEqual(result["range_end_inclusive"], 4095)
        self.assertEqual(result["range_bytes"], 3973)

    def test_index_parser_rejects_wrong_cycle_and_duplicate_field(self) -> None:
        cycle = parse_cycle("2026103100")
        wrong_cycle = b"2:123:d=2026103000:HPBL:surface:1 hour fcst:\n3:4096:d=2026103100:PRES:surface:1 hour fcst:\n"
        duplicate = b"2:123:d=2026103100:HPBL:surface:1 hour fcst:\n3:4096:d=2026103100:HPBL:surface:1 hour fcst:\n4:8192:d=2026103100:PRES:surface:1 hour fcst:\n"
        with self.assertRaisesRegex(ValueError, "cycle identity"):
            parse_hpbl_index(wrong_cycle, cycle)
        with self.assertRaisesRegex(ValueError, "expected one HPBL"):
            parse_hpbl_index(duplicate, cycle)

    def test_range_validator_requires_exact_206_content_range_and_grib_framing(self) -> None:
        body = b"GRIBpayload7777"
        validate_range_response(206, "bytes 100-114/1000", body, 100, 114)
        with self.assertRaisesRegex(ValueError, "expected 206"):
            validate_range_response(200, "bytes 100-114/1000", body, 100, 114)
        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_range_response(206, "bytes 101-115/1000", body, 100, 114)
        with self.assertRaisesRegex(ValueError, "GRIB message framing"):
            validate_range_response(206, "bytes 100-114/1000", b"BADpayloadx7777", 100, 114)

    def test_verified_payload_is_idempotent_and_never_overwrites_conflicts(self) -> None:
        body = b"GRIBpayload7777"
        digest = hashlib.sha256(body).hexdigest()
        test_root = RAW_ROOT / "test-tmp"
        test_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=test_root) as directory:
            target = Path(directory) / "payload.grib2"
            self.assertEqual(atomic_verified_payload(target, body, digest), "saved")
            self.assertEqual(atomic_verified_payload(target, body, digest), "already_verified")
            target.write_bytes(b"conflicting bytes")
            with self.assertRaisesRegex(ValueError, "conflicts"):
                atomic_verified_payload(target, body, digest)

    def test_capture_lock_rejects_a_second_instance_and_releases_cleanly(self) -> None:
        test_root = RAW_ROOT / "test-tmp"
        test_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=test_root) as directory:
            lock_path = Path(directory) / ".collector.lock"
            with exclusive_lock(lock_path):
                child_code = (
                    "import sys; from pathlib import Path; "
                    "from scripts.research.monitor_hrrr_pblh_receipt_v1 import exclusive_lock; "
                    "p=Path(sys.argv[1]); "
                    "exec('try:\\n with exclusive_lock(p): raise SystemExit(9)\\n'"
                    "+ 'except RuntimeError:\\n raise SystemExit(0)')"
                )
                child = subprocess.run(
                    [sys.executable, "-c", child_code, str(lock_path)],
                    cwd=Path(__file__).resolve().parents[1],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(child.returncode, 0, child.stderr)
            with exclusive_lock(lock_path):
                pass


if __name__ == "__main__":
    unittest.main()
