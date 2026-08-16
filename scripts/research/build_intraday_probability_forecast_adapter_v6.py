"""Scalable canonical FORECAST source adapter V6 -- CLI entry point.

Thin wrapper over the forecast_adapter_v6 builder package. Provides the
`build_all` API used by tests and the fail-closed CLI: on any V6BuildError the
run exits nonzero, removes staging, never publishes final manifests, and writes
a separate machine-readable failure_report.json.

Owned namespace: configs/intraday_probability_forecast_adapter_v6.json,
scripts/research/forecast_adapter_v6/, this file, the validator, the test suite,
and the V6 report/output namespace.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

DEFAULT_CONFIG = ROOT / "configs/intraday_probability_forecast_adapter_v6.json"
DEFAULT_RAW_ROOT = (
    ROOT / "data/raw/intraday_probability_source_adapter_v4/integration_smoke"
)
DEFAULT_OUTPUT = (
    ROOT / "data/processed/intraday_probability_forecast_adapter_v6"
)

from forecast_adapter_v6.builder import V6BuildError, build_all  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build scalable canonical forecast adapter V6")
    parser.add_argument("--config", type=str, default=str(DEFAULT_CONFIG))
    parser.add_argument("--raw-root", type=str, default=str(DEFAULT_RAW_ROOT))
    parser.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT))
    parser.add_argument(
        "--stations", type=str, default="KLAX",
        help="Comma-separated station IDs (default: KLAX).")
    parser.add_argument(
        "--start-local-date", type=str, default=None,
        help="Start local date YYYY-MM-DD (defaults to config date_bounds).")
    parser.add_argument(
        "--end-local-date", type=str, default=None,
        help="End local date YYYY-MM-DD (defaults to config date_bounds).")
    parser.add_argument("--resume", action="store_true",
                        help="Resume an existing build; verify lineage and "
                             "zero-payload zero-shard no-op.")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    with open(args.config, "r", encoding="utf-8") as f:
        config = json.load(f)

    stations = [s.strip().upper() for s in args.stations.split(",")
                if s.strip()]
    start_local_date = args.start_local_date or config["date_bounds"][
        "start_local_date"]
    end_local_date = args.end_local_date or config["date_bounds"][
        "end_local_date"]

    try:
        cov = build_all(args.config, args.raw_root, args.output, stations,
                        start_local_date, end_local_date, args.resume,
                        args.verbose)
    except (V6BuildError, ValueError) as e:
        # Fail closed: never publish. Write a separate machine-readable report.
        out_root = Path(args.output)
        report = {
            "schema_version": 6,
            "status": "FAIL",
            "error_type": type(e).__name__,
            "error": str(e),
            "config_path": args.config,
            "raw_root": args.raw_root,
            "output": args.output,
            "stations": stations,
            "start_local_date": start_local_date,
            "end_local_date": end_local_date,
            "resume": args.resume,
            "published": False,
        }
        try:
            out_root.mkdir(parents=True, exist_ok=True)
            fail_path = out_root / "failure_report.json"
            fail_path.write_text(json.dumps(report, indent=2) + "\n",
                                 encoding="utf-8")
            print(f"FAIL-CLOSED: {e}", file=sys.stderr)
            print(f"Failure report: {fail_path}", file=sys.stderr)
        except Exception as write_err:
            print(f"FAIL-CLOSED: {e}; additionally failed to write failure "
                  f"report: {write_err}", file=sys.stderr)
        return 1

    print(json.dumps(cov, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
