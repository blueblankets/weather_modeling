import json
from pathlib import Path

from scripts.research.validate_expanded_kalshi_weather_archive_v1 import (
    bool_csv,
    sha256_file,
    validate_source_chain,
)


def test_bool_csv_parses_normalizer_boolean_output():
    assert bool_csv("True") is True
    assert bool_csv("false") is False
    assert bool_csv(1) is True
    assert bool_csv(0) is False


def _write_valid_source_chain(tmp_path):
    source_dir = tmp_path / "expanded" / "kalshi_1min"
    report_dir = tmp_path / "report"
    source_dir.mkdir(parents=True)
    report_dir.mkdir(parents=True)
    series_items = []
    partitions = []
    for index in range(19):
        series = f"KXHIGHTEST{index:02d}"
        path = source_dir / f"{series}_1min_2026.csv"
        path.write_text(f"series,row\n{series},{index}\n", encoding="utf-8")
        digest = sha256_file(path)
        series_items.append(
            {
                "series_ticker": series,
                "output_path": str(path.resolve()),
                "output_rows": 1,
                "output_bytes": path.stat().st_size,
                "output_sha256": digest,
            }
        )
        partitions.append(
            {
                "series_ticker": series,
                "source_file": str(path.resolve()),
                "source_sha256": digest,
                "row_count": 1,
            }
        )
    source_manifest = tmp_path / "expanded" / "EXPANDED_SOURCE_MANIFEST.json"
    source_manifest.write_text(
        json.dumps({"output_dir": str(source_dir.resolve()), "series": series_items}),
        encoding="utf-8",
    )
    manifest_sha = sha256_file(source_manifest)
    (report_dir / "NORMALIZED_DATASET_MANIFEST.json").write_text(
        json.dumps(
            {
                "source_manifest_sha256": manifest_sha,
                "normalized_partitions": partitions,
            }
        ),
        encoding="utf-8",
    )
    (report_dir / "SOURCE_INVENTORY.json").write_text(
        json.dumps(
            {
                "sources": {
                    "active_source_manifest": {
                        "sha256": manifest_sha,
                        "binding": {"verified": True},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    return source_manifest, report_dir, series_items


def test_source_chain_rejects_mutated_active_csv(tmp_path):
    source_manifest, report_dir, series_items = _write_valid_source_chain(tmp_path)
    errors, evidence = validate_source_chain(source_manifest, report_dir)
    assert errors == []
    assert evidence["expanded_source_series_count"] == 19

    victim = series_items[0]
    path = Path(victim["output_path"])
    path.write_text("mutated\n", encoding="utf-8")
    errors, _ = validate_source_chain(source_manifest, report_dir)
    assert any(error["type"] == "expanded_source_sha256_mismatch" for error in errors)


def test_source_chain_rejects_wrong_normalized_manifest_binding(tmp_path):
    source_manifest, report_dir, _ = _write_valid_source_chain(tmp_path)
    path = report_dir / "NORMALIZED_DATASET_MANIFEST.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["source_manifest_sha256"] = "0" * 64
    path.write_text(json.dumps(payload), encoding="utf-8")
    errors, _ = validate_source_chain(source_manifest, report_dir)
    assert any(error["type"] == "normalized_manifest_source_manifest_hash_mismatch" for error in errors)
