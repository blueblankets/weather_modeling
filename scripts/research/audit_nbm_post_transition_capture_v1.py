"""Capture one post-transition NBM QMD field and bind its source metadata."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from audit_nbm_qmd_quantile_index_v1 import inspect_index
from audit_nbm_qmd_target_overlap_v1 import interval_relationship, read_pdt410_header

EXPERIMENT_ID = "nbm_post_rrfs_transition_source_feasibility_v1"
BOARD_TASK_ID = 23
FIELD_LINE_RE = re.compile(
    r"^(?P<message>\d+):(?P<offset>\d+):d=(?P<reference>\d+):"
    r"TMP:2 m above ground:0-18 hour max fcst:50% level$"
)
OFFSET_RE = re.compile(r"^\d+:(?P<offset>\d+):")
CONTENT_RANGE_RE = re.compile(r"^bytes (?P<start>\d+)-(?P<end>\d+)/(?P<size>\d+)$")
HEADERS_TO_KEEP = ("Content-Length", "Content-Range", "ETag", "Last-Modified", "Accept-Ranges")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def parse_cycle(value: str) -> datetime:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    cycle = datetime.fromisoformat(normalized)
    if cycle.tzinfo is None:
        raise ValueError("cycle must include a UTC timezone")
    cycle = cycle.astimezone(timezone.utc)
    if cycle.hour not in (0, 6, 12, 18) or cycle.minute or cycle.second or cycle.microsecond:
        raise ValueError("this bounded audit supports synoptic cycles at 00/06/12/18 UTC")
    if cycle < datetime(2026, 11, 3, 12, tzinfo=timezone.utc):
        raise ValueError("post-transition capture must be on or after 2026-11-03 12Z")
    return cycle


def source_urls(cycle: datetime, lead_hours: int = 18) -> dict[str, dict[str, str]]:
    if cycle.tzinfo is None or cycle.utcoffset() != timedelta(0):
        raise ValueError("cycle must be timezone-aware UTC")
    if lead_hours != 18:
        raise ValueError("the registered source check is bounded to QMD f018")
    date = cycle.strftime("%Y%m%d")
    hour = cycle.strftime("%H")
    folder = f"blend.{date}/{hour}/qmd/"
    filename = f"blend.t{hour}z.qmd.f{lead_hours:03d}.co.grib2"
    relative = folder + filename
    nomads_root = "https://nomads.ncep.noaa.gov/pub/data/nccf/com/blend/prod/"
    s3_root = "https://noaa-nbm-grib2-pds.s3.amazonaws.com/"
    result = {}
    for endpoint, root in (("nomads", nomads_root), ("s3", s3_root)):
        grib = root + relative
        result[endpoint] = {"grib": grib, "index": grib + ".idx"}
    return result


def request_once(url: str, method: str = "GET", headers: dict[str, str] | None = None) -> dict:
    started = utc_now()
    request = Request(url, method=method, headers=headers or {})
    try:
        with urlopen(request, timeout=45) as response:
            body = response.read()
            status = response.status
            response_headers = response.headers
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} for {method} {url}") from exc
    except URLError as exc:
        raise RuntimeError(f"request failed for {method} {url}: {exc.reason}") from exc
    completed = utc_now()
    return {
        "url": url,
        "method": method,
        "request_started_utc": started,
        "response_completed_utc": completed,
        "http_status": status,
        "response_bytes": len(body),
        "response_sha256": hashlib.sha256(body).hexdigest(),
        "headers": {name: response_headers.get(name, "") for name in HEADERS_TO_KEEP},
        "body": body,
    }


def indexed_p50_range(index_bytes: bytes, cycle: datetime, object_size: int) -> dict:
    text = index_bytes.decode("utf-8")
    lines = text.splitlines()
    matches = [
        (i, FIELD_LINE_RE.fullmatch(line))
        for i, line in enumerate(lines)
        if FIELD_LINE_RE.fullmatch(line)
    ]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one QMD f018 50th-percentile maximum, found {len(matches)}")
    line_index, match = matches[0]
    expected_reference = cycle.strftime("%Y%m%d%H")
    if match.group("reference") != expected_reference:
        raise ValueError("index reference time differs from selected cycle")
    offset = int(match.group("offset"))
    next_offset = None
    for line in lines[line_index + 1:]:
        next_match = OFFSET_RE.match(line)
        if next_match:
            next_offset = int(next_match.group("offset"))
            break
    end = (next_offset - 1) if next_offset is not None else (object_size - 1)
    if offset < 0 or end < offset or end >= object_size:
        raise ValueError("indexed p50 range is outside the GRIB object")
    return {
        "field_line": lines[line_index],
        "index_line_number": line_index + 1,
        "message_number": int(match.group("message")),
        "start_byte": offset,
        "end_byte_inclusive": end,
        "bytes": end - offset + 1,
        "next_message_start_byte": next_offset,
    }


def retained_headers(headers: dict[str, str]) -> dict[str, str]:
    return {name: headers.get(name, "") for name in HEADERS_TO_KEEP}


def capture_endpoint(endpoint: str, urls: dict[str, str], cycle: datetime) -> tuple[dict, bytes, bytes]:
    head = request_once(urls["grib"], method="HEAD")
    if head["http_status"] != 200:
        raise RuntimeError(f"{endpoint} object HEAD returned HTTP {head['http_status']}")
    object_size_text = head["headers"].get("Content-Length", "")
    if not object_size_text.isdigit():
        raise ValueError(f"{endpoint} object HEAD did not provide a valid Content-Length")
    object_size = int(object_size_text)

    index = request_once(urls["index"])
    if index["http_status"] != 200:
        raise RuntimeError(f"{endpoint} index GET returned HTTP {index['http_status']}")
    index["headers"] = retained_headers(index["headers"])
    selected = indexed_p50_range(index["body"], cycle, object_size)
    first = selected["start_byte"]
    last = selected["end_byte_inclusive"]
    ranged = request_once(urls["grib"], headers={"Range": f"bytes={first}-{last}"})
    if ranged["http_status"] != 206:
        raise RuntimeError(f"{endpoint} range GET returned HTTP {ranged['http_status']}, expected 206")
    match = CONTENT_RANGE_RE.fullmatch(ranged["headers"].get("Content-Range", ""))
    if not match or tuple(map(int, match.groups())) != (first, last, object_size):
        raise ValueError(f"{endpoint} Content-Range does not match exact indexed range")
    if len(ranged["body"]) != selected["bytes"]:
        raise ValueError(f"{endpoint} returned a truncated or oversized range")
    ranged["headers"] = retained_headers(ranged["headers"])

    record = {
        "endpoint": endpoint,
        "head": {k: v for k, v in head.items() if k != "body"},
        "index": {k: v for k, v in index.items() if k != "body"},
        "selected_range": selected,
        "range": {k: v for k, v in ranged.items() if k != "body"},
    }
    return record, ranged["body"], index["body"]


def decode_metadata(raw_path: Path) -> dict:
    header = read_pdt410_header(raw_path)
    try:
        from eccodes import (  # type: ignore[import-not-found]
            codes_get,
            codes_grib_new_from_file,
            codes_is_defined,
            codes_release,
            codes_get_api_version,
        )
    except ImportError as exc:
        raise RuntimeError("ecCodes is required for the bounded GRIB identity audit") from exc

    with raw_path.open("rb") as stream:
        gid = codes_grib_new_from_file(stream)
        if gid is None:
            raise ValueError("ecCodes could not read the captured GRIB message")
        keys = (
            "shortName", "name", "typeOfLevel", "level", "units", "stepType",
            "startStep", "endStep", "stepRange", "percentileValue", "dataDate",
            "dataTime", "validityDate", "validityTime", "gridType", "Ni", "Nj",
            "numberOfDataPoints", "DxInMetres", "DyInMetres", "LaDInDegrees",
            "LoVInDegrees", "Latin1InDegrees", "Latin2InDegrees",
        )
        metadata = {key: codes_get(gid, key) for key in keys if codes_is_defined(gid, key)}
        codes_release(gid)
    metadata["ecCodes_api_version"] = codes_get_api_version()
    metadata["pdt410_header_only"] = header
    return metadata


def fetch_dashboard_context(url: str, cycle: datetime) -> dict:
    response = request_once(url)
    if response["http_status"] != 200:
        raise RuntimeError(f"MDL dashboard GET returned HTTP {response['http_status']}")
    body = response["body"].decode("utf-8", errors="replace")
    match = re.search(r"NBM v(?P<version>[0-9.]+)\s*-\s*Reference Time\s+(?P<reference>\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC)", body)
    reference = None
    version = None
    if match:
        version = match.group("version")
        reference = match.group("reference")
    expected_reference = cycle.strftime("%Y-%m-%d %H:%M UTC")
    return {
        "url": url,
        "request_started_utc": response["request_started_utc"],
        "response_completed_utc": response["response_completed_utc"],
        "http_status": response["http_status"],
        "response_bytes": response["response_bytes"],
        "response_sha256": response["response_sha256"],
        "displayed_version": version,
        "displayed_reference_time": reference,
        "matches_target_cycle": reference == expected_reference,
        "content_role": "supplementary contributor dashboard; not an official NWS product",
    }


def write_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)
    tmp_path.replace(path)


def target_windows(root: Path, cycle: datetime, source_start: datetime, source_end: datetime) -> dict:
    rules_path = root / "configs/intraday_settlement_window_rules_v1.json"
    raw = rules_path.read_bytes()
    config = json.loads(raw)
    if config["window_operator"] != "fixed_local_standard_time":
        raise ValueError("unexpected settlement-window operator")
    event_day = cycle.date()
    stations = {}
    for station, rule in sorted(config["rules"].items()):
        offset_minutes = int(rule["standard_utc_offset_minutes"])
        start = datetime(event_day.year, event_day.month, event_day.day, tzinfo=timezone.utc) - timedelta(minutes=offset_minutes)
        end = start + timedelta(hours=24)
        stations[station] = {
            "series_ticker": rule["series_ticker"],
            "standard_utc_offset_minutes": offset_minutes,
            **interval_relationship(start, end, source_start, source_end),
        }
    return {
        "event_date": event_day.isoformat(),
        "settlement_rules_path": rules_path.relative_to(root).as_posix(),
        "settlement_rules_sha256": hashlib.sha256(raw).hexdigest(),
        "station_windows": stations,
    }


def run(root: Path, cycle: datetime) -> dict:
    endpoints = source_urls(cycle)
    captured = {}
    payloads = {}
    index_bytes_by_endpoint = {}
    for endpoint, urls in endpoints.items():
        record, payload, index_bytes = capture_endpoint(endpoint, urls, cycle)
        captured[endpoint] = record
        payloads[endpoint] = payload
        index_bytes_by_endpoint[endpoint] = index_bytes

    index_hashes = {
        endpoint: hashlib.sha256(index_bytes).hexdigest()
        for endpoint, index_bytes in index_bytes_by_endpoint.items()
    }
    index_texts = {
        endpoint: data.decode("utf-8")
        for endpoint, data in index_bytes_by_endpoint.items()
    }
    index_parsed = {
        endpoint: inspect_index(text)
        for endpoint, text in index_texts.items()
    }
    selected_lines = {
        endpoint: captured[endpoint]["selected_range"]["field_line"]
        for endpoint in captured
    }
    if len(set(selected_lines.values())) != 1:
        raise ValueError("NOMADS and S3 indexes identify different p50 messages")

    hashes = {endpoint: hashlib.sha256(payload).hexdigest() for endpoint, payload in payloads.items()}
    parity = len(set(hashes.values())) == 1
    chosen_endpoint = "nomads"
    raw_path = root / "data/external" / EXPERIMENT_ID / f"qmd_{cycle:%Y%m%dT%H}Z_f018_p50.grib2"
    write_atomic(raw_path, payloads[chosen_endpoint])
    decoded = decode_metadata(raw_path)
    source_start = datetime.fromisoformat(decoded["pdt410_header_only"]["interval_start_utc"].replace("Z", "+00:00"))
    source_end = datetime.fromisoformat(decoded["pdt410_header_only"]["interval_end_utc"].replace("Z", "+00:00"))
    overlap = target_windows(root, cycle, source_start, source_end)
    expected_valid = cycle + timedelta(hours=18)
    if decoded.get("shortName") != "max_2t" or decoded.get("percentileValue") != 50:
        raise ValueError("decoded field is not QMD p50 maximum 2-m temperature")
    if decoded.get("dataDate") != int(cycle.strftime("%Y%m%d")) or decoded.get("dataTime") != int(cycle.strftime("%H%M")):
        raise ValueError("decoded GRIB reference time differs from selected cycle")
    if decoded.get("validityDate") != int(expected_valid.strftime("%Y%m%d")) or decoded.get("validityTime") != int(expected_valid.strftime("%H%M")):
        raise ValueError("decoded GRIB valid time differs from cycle plus 18 hours")
    if decoded.get("gridType") != "lambert" or decoded.get("Ni") != 2345 or decoded.get("Nj") != 1597:
        raise ValueError("post-transition QMD grid differs from the frozen mapping grid")
    if decoded["pdt410_header_only"]["section7_forecast_values_read"]:
        raise ValueError("header-only parser unexpectedly read forecast values")

    dashboard_url = "https://blend.mdl.nws.noaa.gov/nbm/html/Max_Temperature_12.html"
    dashboard = fetch_dashboard_context(dashboard_url, cycle)
    parsed_index = index_parsed["nomads"]
    script_path = Path("scripts/research/audit_nbm_post_transition_capture_v1.py")
    script_sha = hashlib.sha256((root / script_path).read_bytes()).hexdigest()
    return {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "board_task_id": BOARD_TASK_ID,
        "researcher": "Researcher 3",
        "branch": "codex/nbm-post-rrfs-transition-source-v1",
        "source_regime": "post-scheduled-transition run; exact per-run contributors not verified",
        "cycle_utc": cycle.isoformat().replace("+00:00", "Z"),
        "lead_hours": 18,
        "valid_time_utc": expected_valid.isoformat().replace("+00:00", "Z"),
        "product": "NBM QMD CONUS",
        "selected_field": "TMP:2 m above ground:0-18 hour max fcst:50% level",
        "endpoints": captured,
        "index_identity": {
            "bytes_by_endpoint": {
                endpoint: len(data) for endpoint, data in index_bytes_by_endpoint.items()
            },
            "sha256_by_endpoint": index_hashes,
            "indexes_byte_identical": len(set(index_hashes.values())) == 1,
            "matching_message_count": parsed_index["matching_message_count"],
            "quantile_percentile_levels": parsed_index["quantile_percentile_levels"],
            "expected_0_to_100_by_5_ladder": parsed_index["expected_0_to_100_by_5_ladder"],
            "threshold_probability_message_count": parsed_index["threshold_probability_message_count"],
            "selected_message": captured["nomads"]["selected_range"],
        },
        "range_payload_sha256_by_endpoint": hashes,
        "range_payloads_byte_identical": parity,
        "raw_payload_path_ignored": raw_path.relative_to(root).as_posix(),
        "decoded_metadata": decoded,
        "dashboard_context": dashboard,
        "transition_context": {
            "official_transition_notice": "https://www.weather.gov/media/notification/pdf_2026/scn26-89_RRFS_Downstream.pdf",
            "official_notice_says_nbm_core_and_qmd_use_rrfs_and_refs_beginning_2026-11-03T12:00:00Z": True,
            "official_mdl_documentation_says_nbm_v5_1_current_from_2026-11-03": True,
            "specific_rrfs_refs_contributors_proven_by_grib_object": False,
            "specific_run_dashboard_matches_cycle": dashboard["matches_target_cycle"],
            "dashboard_observation_is_supplementary_only": True,
        },
        "interval_limits": {
            "encoded_start_utc": decoded["pdt410_header_only"]["interval_start_utc"],
            "encoded_end_utc": decoded["pdt410_header_only"]["interval_end_utc"],
            "duration_hours": decoded["pdt410_header_only"]["nominal_interval_duration_hours"],
            "event_date_overlap": overlap,
            "full_fixed_lst_24_hour_target_covered": False,
            "exact_endpoint_inclusion_equivalent_to_settlement_proven": False,
        },
        "source_availability": {
            "local_get_receipts_recorded": True,
            "cycle_to_first_index_request_minutes": round((datetime.fromisoformat(captured["nomads"]["index"]["request_started_utc"].replace("Z", "+00:00")) - cycle).total_seconds() / 60, 3),
            "cycle_to_exact_range_completion_minutes": round((datetime.fromisoformat(captured["nomads"]["range"]["response_completed_utc"].replace("Z", "+00:00")) - cycle).total_seconds() / 60, 3),
            "range_completion_to_valid_time_minutes": round((expected_valid - datetime.fromisoformat(captured["nomads"]["range"]["response_completed_utc"].replace("Z", "+00:00"))).total_seconds() / 60, 3),
            "first_public_time_established": False,
            "downstream_accepted_input_time_established": False,
            "last_modified_is_first_public_evidence": False,
        },
        "forecast_grid_values_read": False,
        "targets_or_labels_read": False,
        "market_data_or_quotes_read": False,
        "predictions_or_scores_produced": False,
        "audit_script_path": script_path.as_posix(),
        "audit_script_sha256": script_sha,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--cycle-utc", default="2026-11-03T12:00:00Z")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    root = args.root.resolve()
    cycle = parse_cycle(args.cycle_utc)
    result = run(root, cycle)
    output = args.output.resolve() if args.output else root / "reports/research" / EXPERIMENT_ID / f"POST_TRANSITION_CAPTURE_{cycle:%Y%m%dT%H}Z.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": output.as_posix(),
        "cycle_utc": result["cycle_utc"],
        "field": result["selected_field"],
        "range_bytes": result["endpoints"]["nomads"]["selected_range"]["bytes"],
        "payload_sha256": result["range_payload_sha256_by_endpoint"]["nomads"],
        "range_payloads_byte_identical": result["range_payloads_byte_identical"],
        "dashboard_matches_cycle": result["dashboard_context"]["matches_target_cycle"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
