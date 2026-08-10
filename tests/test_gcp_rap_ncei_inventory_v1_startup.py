from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RUNNER = (
    ROOT / "scripts" / "research" /
    "gcp_rap_ncei_inventory_v1_startup.sh"
)


def test_runner_is_pinned_resumable_and_non_ordering() -> None:
    text = RUNNER.read_text(encoding="ascii")
    assert "RAP_BUNDLE_GENERATION" in text
    assert "RAP_BUNDLE_SHA256" in text
    assert "RAP_RUNNER_SHA256" in text
    assert "RAP_CONFIG_FILE_SHA256" in text
    assert "RAP_COLLECTOR_CONFIG_FILE_SHA256" in text
    assert "RAP_STATION_FILE_SHA256" in text
    assert 'requests==2.34.2' in text
    assert 'cfgrib==0.9.15.1' in text
    assert 'eccodes==2.47.0' in text
    assert 'gcloud storage rsync --recursive "$STATE_DIR"' in text
    assert "orders_submitted" in text
    assert "HAS.FileSelect" not in text
    assert "collect_rap_aws_grid130_every_cycle_v1.py" in text


def test_runner_checks_exact_bundle_generation_and_hash() -> None:
    text = RUNNER.read_text(encoding="ascii")
    assert "?alt=media&generation={generation}" in text
    assert 'digest.hexdigest() != os.environ["BUNDLE_SHA256"]' in text
    assert 'SELF_SHA256="$(sha256sum "$0"' in text
