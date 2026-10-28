import gzip
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
import collect_nbm_nbp_maxt_v1 as collector  # noqa: E402


def bulletin(issue_date="3/15/2026", *, version="4.3", q=(40, 42, 45, 47, 50)):
    return (
        f" KDEN    NBM V{version} NBP GUIDANCE    {issue_date}  0700 UTC\n"
        " UTC    00  12| 12  00\n"
        " FHR    17  29| 41  53\n"
        f" TXNP1  {q[0]}  38|  40  36\n"
        f" TXNP2  {q[1]}  39|  41  37\n"
        f" TXNP5  {q[2]}  40|  42  38\n"
        f" TXNP7  {q[3]}  41|  43  39\n"
        f" TXNP9  {q[4]}  42|  44  40\n"
    ).encode("ascii")


class FakeResponse:
    def __init__(self, body=b"", *, headers=None, status=200):
        self.body = body
        self.position = 0
        self.headers = headers or {}
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        if size < 0:
            size = len(self.body) - self.position
        start = self.position
        self.position = min(len(self.body), start + size)
        return self.body[start : self.position]


def fixture_inputs(tmp_path, *, last_modified="Sun, 15 Mar 2026 08:00:00 GMT", etag='"fixture"'):
    tmp_path.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "experiment_id": "nbm_qmd_maxt_distribution_v1",
        "row_count": 1,
        "rows": [
            {
                "station": "KDEN",
                "event_local_date": "2026-03-15",
                "decision_epoch": int(datetime(2026, 3, 15, 12, tzinfo=timezone.utc).timestamp()),
            }
        ],
    }
    keys_path = tmp_path / "keys.json"
    keys_path.write_text(json.dumps(payload), encoding="utf-8")
    key_hash = hashlib.sha256(keys_path.read_bytes()).hexdigest()
    config = json.loads((ROOT / "configs/nbm_qmd_maxt_distribution_v1.json").read_text(encoding="utf-8"))
    config["scope"]["key_file_sha256"] = key_hash
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config, sort_keys=True), encoding="utf-8")
    body = bulletin()
    headers = {
        "Last-Modified": last_modified,
        "ETag": etag,
        "Content-Length": str(len(body)),
    }
    return config_path, keys_path, body, headers


def fake_opener(body, headers, *, get_headers=None, calls=None):
    calls = calls if calls is not None else []

    def open_url(url, method, timeout):
        calls.append((url, method, timeout))
        response_headers = headers if method == "HEAD" else (get_headers or headers)
        return FakeResponse(body if method == "GET" else b"", headers=response_headers)

    return open_url


def test_parses_real_station_block_columns_and_version():
    source = ROOT / "data/external/nbm_qmd_maxt_distribution_v1/raw/blend.20260315.07.blend_nbptx.t07z"
    if source.exists():
        values = collector.parse_station_quantiles(
            source.read_bytes(), issue_date="2026-03-15", stations=["KDEN"], fhr=17
        )
        assert values["KDEN"] == {
            "TXNP1": 28.0,
            "TXNP2": 29.0,
            "TXNP5": 32.0,
            "TXNP7": 34.0,
            "TXNP9": 36.0,
        }
    else:
        values = collector.parse_station_quantiles(
            bulletin(), issue_date="2026-03-15", stations=["KDEN"], fhr=17
        )
        assert values["KDEN"]["TXNP5"] == 45.0


def test_parser_fails_closed_on_wrong_version_missing_row_or_crossing():
    with pytest.raises(collector.CollectionError, match="wrong NBP version"):
        collector.parse_station_quantiles(
            bulletin(version="5.0"), issue_date="2026-03-15", stations=["KDEN"]
        )
    with pytest.raises(collector.CollectionError, match="TXNP5 row"):
        collector.parse_station_quantiles(
            bulletin().replace(b" TXNP5  45  40|  42  38\n", b""),
            issue_date="2026-03-15",
            stations=["KDEN"],
        )
    with pytest.raises(collector.CollectionError, match="crossing TXNP"):
        collector.parse_station_quantiles(
            bulletin(q=(45, 42, 45, 47, 50)), issue_date="2026-03-15", stations=["KDEN"]
        )


def test_live_smoke_is_available_when_explicitly_enabled(tmp_path):
    if os.environ.get("NBM_NBP_LIVE_TEST") != "1":
        pytest.skip("set NBM_NBP_LIVE_TEST=1 to exercise the public NOAA source")
    config_path = ROOT / "configs/nbm_qmd_maxt_distribution_v1.json"
    keys_path = ROOT / "reports/research/nbm_qmd_maxt_distribution_v1/evaluation_keys.json"
    result = collector.collect(
        config_path=config_path,
        keys_path=keys_path,
        output_root=tmp_path / "live",
        only_date="2026-03-15",
        request_delay_seconds=0,
    )
    assert result["status"] == "smoke_complete"
    assert result["accepted_new"] == 1
    assert result["failed"] == result["missing"] == 0


def test_collection_resume_idempotence_and_corruption_detection(tmp_path):
    config_path, keys_path, body, headers = fixture_inputs(tmp_path)
    output_root = tmp_path / "collection"
    calls = []
    opener = fake_opener(body, headers, calls=calls)
    first = collector.collect(
        config_path=config_path,
        keys_path=keys_path,
        output_root=output_root,
        request_delay_seconds=0,
        opener=opener,
        sleep=lambda _delay: None,
    )
    assert first["status"] == "complete"
    assert first["accepted_new"] == 1
    raw_path = output_root / "raw/20260315.txt.gz"
    manifest = json.loads((output_root / "manifest.json").read_text(encoding="utf-8"))
    with gzip.open(raw_path, "rb") as handle:
        assert hashlib.sha256(handle.read()).hexdigest() == manifest["objects"]["2026-03-15"]["raw_sha256"]

    def must_not_open(*_args):
        raise AssertionError("verified object should be skipped")

    second = collector.collect(
        config_path=config_path,
        keys_path=keys_path,
        output_root=output_root,
        request_delay_seconds=0,
        opener=must_not_open,
    )
    assert second["verified_skipped"] == 1
    assert len(calls) == 2

    with raw_path.open("ab") as handle:
        handle.write(b"corruption")
    third = collector.collect(
        config_path=config_path,
        keys_path=keys_path,
        output_root=output_root,
        request_delay_seconds=0,
        opener=must_not_open,
    )
    assert third["failed"] == 1
    assert "compressed object hash mismatch" in (output_root / "ledger.jsonl").read_text(encoding="utf-8")


def test_source_timing_and_get_identity_are_fail_closed(tmp_path):
    config_path, keys_path, body, headers = fixture_inputs(tmp_path)
    output_root = tmp_path / "late"
    late = dict(headers, **{"Last-Modified": "Sun, 15 Mar 2026 11:50:00 GMT"})
    calls = []
    result = collector.collect(
        config_path=config_path,
        keys_path=keys_path,
        output_root=output_root,
        request_delay_seconds=0,
        opener=fake_opener(body, late, calls=calls),
    )
    assert result["failed"] == 1
    assert [method for _, method, _ in calls] == ["HEAD"]
    ledger = (output_root / "ledger.jsonl").read_text(encoding="utf-8")
    preflight = next(json.loads(line) for line in ledger.splitlines() if json.loads(line)["status"] == "preflight")
    assert preflight["etag"] == '"fixture"'
    assert preflight["content_length"] == len(body)

    config_path, keys_path, body, headers = fixture_inputs(tmp_path / "identity")
    changed = dict(headers, **{"ETag": '"changed"'})
    calls = []
    result = collector.collect(
        config_path=config_path,
        keys_path=keys_path,
        output_root=tmp_path / "identity-output",
        request_delay_seconds=0,
        opener=fake_opener(body, headers, get_headers=changed, calls=calls),
    )
    assert result["failed"] == 1
    assert "source identity changed" in (tmp_path / "identity-output/ledger.jsonl").read_text(encoding="utf-8")

