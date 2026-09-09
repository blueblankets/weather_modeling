"""Versioned settlement-day membership, separate from civil decision clocks."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=16)
def _rules(path: str, sha256: str):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError('settlement window rules SHA-256 mismatch')
    doc = json.loads(raw)
    if doc['window_operator'] != 'fixed_local_standard_time':
        raise ValueError('unsupported settlement window operator')
    return doc['rules']


def settlement_zone(config):
    contract = config.get('settlement_window')
    if contract is None:
        # Reproduction of historical frozen contracts only. New corrected
        # configs explicitly bind the fixed-LST rule artifact.
        return ZoneInfo(config['timezone'])
    path = Path(contract['rules_path'])
    if not path.is_absolute():
        path = ROOT / path
    rule = _rules(str(path.resolve()), contract['rules_sha256'])[config['station']]
    if rule['civil_timezone'] != config['timezone']:
        raise ValueError('station civil timezone disagrees with settlement rule')
    return timezone(timedelta(minutes=int(rule['standard_utc_offset_minutes'])))


def settlement_day_bounds(event_date, config):
    start = datetime.fromisoformat(event_date).replace(tzinfo=settlement_zone(config))
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)


def settlement_event_date(timestamp, config):
    if timestamp.tzinfo is None:
        raise ValueError('settlement timestamp must have a timezone')
    return timestamp.astimezone(settlement_zone(config)).date().isoformat()
