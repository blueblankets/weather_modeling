from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "scripts/research/gcp_rap_online_grid130_v2_startup.sh"
CONFIG = ROOT / "configs/rap_aws_grid130_every_cycle_v1.json"
SUMMARY = ROOT / "configs/rap_inventory_grid130_v1/inventory_summary_v2.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_recovered_runner_and_inputs_match_latest_cloud_attempt_lock() -> None:
    assert sha256(RUNNER) == (
        "df66ffae140f931e530a01bfa0622b951a67f6fe5553694a7a366fd92ae082a5"
    )
    assert sha256(CONFIG) == (
        "97fbf69548b99108b735df3a89dcea57a6b2883935aaacae2209654b91db15eb"
    )
    assert sha256(SUMMARY) == (
        "7f0a37e3a6066f5800881336a5bbd8f5e1b4f7469588a968295f3ad0b82ba900"
    )
    runner = RUNNER.read_text(encoding="utf-8")
    assert "--inventory-summary" in runner
    assert '"orders_submitted": False' in runner
    assert "Never submits tape" in runner


def test_inventory_summary_is_complete_coherent_and_order_free() -> None:
    summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
    months = summary["months"]
    assert summary["schema_version"] == 2
    assert summary["reproducible"] is True
    assert summary["orders_submitted"] is False
    assert summary["month_count"] == len(months) == 102
    assert len({row["month"] for row in months}) == 102
    assert sum(row["expected_cycle_count"] for row in months) == (
        summary["expected_cycle_count"]
    )
    assert sum(summary["route_cycle_counts"].values()) == (
        summary["expected_cycle_count"]
    )
    assert summary["online_collectable_by_aws"] == 45967
    assert summary["has_tape_pending_count"] == 0
