"""Frozen representation ablation and one C1 soft-prior tree successor.

Pure feature helpers minimally ported from V1 commit333b7c2; no production edits.
Large rows remain under ignored data/processed, never committed.
"""

from __future__ import annotations
import argparse
import csv
import gzip
import hashlib
import importlib.util
import io
import json
import math
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
import numpy as np
from scipy.special import expit
from sklearn.ensemble import ExtraTreesClassifier

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT.parent.parent
REPORT = ROOT / "reports/research/settlement_distribution_representation_v2"
DATA = ROOT / "data/processed/settlement_distribution_representation_v2"
THRESHOLDS = np.arange(40, 111, dtype=float)
SUPPORT = np.arange(-20, 151, dtype=float)
WIDE_SUPPORT = np.arange(-60, 191, dtype=float)
SEED = 20260912
DRAWS = 20000
ARMS = [
    "C1_CONTINUOUS",
    "ROUNDING_BIN_DISCRETE",
    "FINITE_SUPPORT_UNTILTED",
    "FINITE_SUPPORT_MEAN_TILTED",
    "SUPPORT_SENSITIVITY_UNTILTED",
    "SUPPORT_SENSITIVITY_MEAN_TILTED",
]
INPUTS = {}
OFFSETS = np.arange(-12, 13)
GRID = [(0.0, 0.75)] + [(a, b) for a in [0.33, 0.67, 0.98] for b in [0.75, 1.5, 3.0]]


class HeadError(ValueError):
    pass


TIMEZONES = {
    "KATL": "America/New_York",
    "KAUS": "America/Chicago",
    "KBOS": "America/New_York",
    "KDEN": "America/Denver",
    "KLAX": "America/Los_Angeles",
    "KMSY": "America/Chicago",
    "KPHX": "America/Phoenix",
    "KSEA": "America/Los_Angeles",
}


HASHES = {
    "predictions": "d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053",
    "features": "64e516bd3c8b794c063755e60c59f64012e6957397cb92af171fde49d6f4d9ad",
    "folds": "481c90fac908dec40313777d9b0b47c207bb1c968b268179637ef9aed9e9ddb3",
    "market_rows": "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77",
}


HEAD_FEATURE_NAMES = [
    "c1_center_f",
    "observed_max_f",
    "current_temp_f",
    "c1_minus_observed_max_f",
    "c1_minus_current_f",
    "local_hour",
    "hours_to_19",
    "solar_elevation_deg",
    "positive_solar_elevation_deg",
    "is_afternoon",
    "current_minus_max_f",
    "mins_since_max_temp",
    "near_max_count_1f",
    "near_max_duration_mins",
    "temp_slope_30m",
    "temp_slope_60m",
    "slope_30m_projected_f",
    "slope_60m_projected_f",
    "consensus_minus_max_f",
    "hrrr_minus_max_f",
    "gfs_minus_max_f",
    "gefs_mean_minus_max_f",
    "consensus_minus_current_f",
    "hrrr_minus_current_f",
    "gfs_minus_current_f",
    "gefs_mean_minus_current_f",
    "consensus_minus_c1_f",
    "hrrr_minus_c1_f",
    "gfs_minus_c1_f",
    "gefs_mean_minus_c1_f",
    "gefs_std_max_f",
    "model_disagreement_std_f",
    "available_forecast_range_f",
    "available_forecast_std_f",
    "current_minus_dewpoint_f",
    "wind_speed_ms",
    "cloud_pct",
    "lav_remaining_max_minus_base_f",
    "lav_remaining_max_minus_observed_max_f",
    "lav_remaining_max_minus_current_f",
    "lav_remaining_max_minus_c1_f",
    "lav_first_remaining_minus_current_f",
    "lav_forecast_age_minutes",
    "is_missing_hrrr",
    "is_missing_hrrr_supp",
    "is_missing_gfs",
    "is_missing_gefs",
    "is_missing_lav",
    "solar_heating_opportunity",
]


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def require_hash(path: Path, expected: str) -> None:
    actual = digest(path)
    if actual != expected:
        raise HeadError(f"hash mismatch for {path}: {actual} != {expected}")


def number(row: dict[str, str], name: str) -> float:
    text = row.get(name, "").strip()
    if not text:
        return float("nan")
    value = float(text)
    return value if math.isfinite(value) else float("nan")


def finite_difference(value: float, reference: float) -> float:
    return value - reference if math.isfinite(value) and math.isfinite(reference) else float("nan")


def round_half_up(value: float) -> int:
    return math.floor(value + 0.5)


def derive_head_features(
    raw: dict[str, str], lav: dict[str, str], center: float, timezone_name: str
) -> list[float]:
    maximum = number(raw, "max_temp_so_far_f")
    current = number(raw, "current_temp_f")
    consensus = number(raw, "consensus_remaining_max_f")
    hrrr = number(raw, "hrrr_remaining_max_f")
    gfs = number(raw, "gfs_remaining_max_f")
    gefs = number(raw, "gefs_mean_max_f")
    forecasts = np.asarray(
        [value for value in (consensus, hrrr, gfs, gefs) if math.isfinite(value)]
    )
    local = datetime.fromisoformat(raw["decision_time_utc"].replace("Z", "+00:00")).astimezone(
        ZoneInfo(timezone_name)
    )
    local_hour = local.hour + local.minute / 60.0
    remaining = max(0.0, 19.0 - local_hour)
    solar = number(raw, "solar_elevation_deg")
    slope30, slope60 = number(raw, "temp_slope_30m"), number(raw, "temp_slope_60m")
    dewpoint = number(raw, "hrrr_supp_dewpoint_f")
    u, v = number(raw, "hrrr_supp_u_wind_ms"), number(raw, "hrrr_supp_v_wind_ms")
    lav_remaining = number(lav, "lav_remaining_max_f")
    lav_minus_base = number(lav, "lav_remaining_max_minus_operator_base_f")
    base = max(consensus, maximum)
    values = [
        center,
        maximum,
        current,
        center - maximum,
        center - current,
        local_hour,
        remaining,
        solar,
        max(0.0, solar),
        float(local_hour >= 12.0),
        number(raw, "current_minus_max_f"),
        number(raw, "mins_since_max_temp"),
        number(raw, "near_max_count_1f"),
        number(raw, "near_max_duration_mins"),
        slope30,
        slope60,
        slope30 * remaining if math.isfinite(slope30) else float("nan"),
        slope60 * remaining if math.isfinite(slope60) else float("nan"),
        finite_difference(consensus, maximum),
        finite_difference(hrrr, maximum),
        finite_difference(gfs, maximum),
        finite_difference(gefs, maximum),
        finite_difference(consensus, current),
        finite_difference(hrrr, current),
        finite_difference(gfs, current),
        finite_difference(gefs, current),
        finite_difference(consensus, center),
        finite_difference(hrrr, center),
        finite_difference(gfs, center),
        finite_difference(gefs, center),
        number(raw, "gefs_std_max_f"),
        number(raw, "model_disagreement_std_f"),
        float(np.ptp(forecasts)) if len(forecasts) else float("nan"),
        float(np.std(forecasts)) if len(forecasts) else float("nan"),
        current - dewpoint if math.isfinite(current) and math.isfinite(dewpoint) else float("nan"),
        math.hypot(u, v) if math.isfinite(u) and math.isfinite(v) else float("nan"),
        number(raw, "hrrr_supp_cloud_pct"),
        lav_minus_base,
        finite_difference(lav_remaining, maximum),
        finite_difference(lav_remaining, current),
        finite_difference(lav_remaining, center),
        number(lav, "lav_first_remaining_minus_current_temp_f"),
        number(lav, "forecast_age_minutes"),
        number(raw, "is_missing_hrrr"),
        number(raw, "is_missing_hrrr_supp"),
        number(raw, "is_missing_gfs"),
        number(raw, "is_missing_gefs"),
        number(lav, "is_missing_lav"),
        max(0.0, solar) * remaining if math.isfinite(solar) else float("nan"),
    ]
    if (
        len(values) != len(HEAD_FEATURE_NAMES)
        or not math.isclose(base + lav_minus_base, lav_remaining, abs_tol=2e-5)
        and math.isfinite(lav_minus_base)
    ):
        raise HeadError("head feature construction inconsistency")
    return values


def date_weights(rows: list[dict[str, Any]]) -> np.ndarray:
    counts = Counter(row["date"] for row in rows)
    return np.asarray([1.0 / counts[row["date"]] for row in rows], dtype=float)


def imputation(matrix: np.ndarray) -> np.ndarray:
    return np.asarray(
        [
            np.median(column[np.isfinite(column)]) if np.any(np.isfinite(column)) else 0.0
            for column in matrix.T
        ]
    )


def fill(matrix: np.ndarray, medians: np.ndarray) -> np.ndarray:
    return np.where(np.isfinite(matrix), matrix, medians[None, :])


def local_band(station: str, timestamp: str) -> str:
    local = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(
        ZoneInfo(TIMEZONES[station])
    )
    hour = local.hour + local.minute / 60.0
    if hour < 8:
        return "before_08"
    if hour < 10:
        return "08_to_10"
    if hour < 12:
        return "10_to_12"
    if hour < 14:
        return "12_to_14"
    return "14_or_later"


def calibration_rmse(rows: list[dict[str, Any]], field: str) -> float:
    stations = sorted({row["station"] for row in rows})
    date_counts = {
        station: len({row["date"] for row in rows if row["station"] == station})
        for station in stations
    }
    row_counts = Counter((row["station"], row["date"]) for row in rows)
    bins: list[list[tuple[float, float, float]]] = [[] for _ in range(10)]
    for row in rows:
        weight = (
            1.0
            / len(stations)
            / date_counts[row["station"]]
            / row_counts[(row["station"], row["date"])]
            / 6.0
        )
        probability = row[field]
        for index, value in enumerate(probability):
            bin_index = min(9, int(value * 10))
            bins[bin_index].append((value, float(index == row["winner"]), weight))
    squared = 0.0
    total = 0.0
    for values in bins:
        if not values:
            continue
        weight = sum(item[2] for item in values)
        prediction = sum(item[0] * item[2] for item in values) / weight
        observed = sum(item[1] * item[2] for item in values) / weight
        squared += weight * (prediction - observed) ** 2
        total += weight
    return math.sqrt(squared / total)


def bound(path, expected=None):
    actual = digest(path)
    if expected is not None and actual != expected:
        raise HeadError(f"input changed: {path}")
    INPUTS[str(path.resolve())] = {"bytes": path.stat().st_size, "sha256": actual}
    return path


def json_read(path, expected=None):
    return json.loads(bound(path, expected).read_text(encoding="utf-8-sig"))


def csv_read(path, expected=None):
    with gzip.open(bound(path, expected), "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def archive(path, arrays):
    """Deterministic compressed NPY members, no pickle or wall-clock ZIP stamps."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, value in sorted(arrays.items()):
            output = io.BytesIO()
            np.lib.format.write_array(output, np.asarray(value), allow_pickle=False)
            info = zipfile.ZipInfo(name + ".npy", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, output.getvalue(), compresslevel=6)
    temporary.replace(path)
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "bytes": path.stat().st_size,
        "sha256": digest(path),
    }


def survival(center, scale, threshold):
    return expit((np.asarray(center) - np.asarray(threshold)) / np.asarray(scale))


def integer_pmf(center, scale, support, tilted=False):
    center, scale = np.atleast_1d(center), np.atleast_1d(scale)
    if np.any(scale <= 0) or not np.all(np.isfinite(center)):
        raise HeadError("invalid logistic parameters")
    s = expit(np.clip((center[:, None] - support[None, :]) / scale[:, None], -40, 40))
    pmf = np.empty_like(s)
    pmf[:, 0] = 1 - s[:, 1]
    pmf[:, 1:-1] = s[:, 1:-1] - s[:, 2:]
    pmf[:, -1] = s[:, -1]
    pmf = np.maximum(pmf, 0)
    pmf /= pmf.sum(axis=1)[:, None]
    return tilt_pmf(pmf, center, support) if tilted else pmf


def tilt_pmf(probability, centers, support):
    """Exact V1 positive-mass exponential family and100-step bisection."""
    result = np.empty_like(probability, dtype=float)
    for start in range(0, len(probability), 512):
        p = probability[start : start + 512]
        mu = np.asarray(centers)[start : start + 512]
        if np.any((mu <= support[0]) | (mu >= support[-1])):
            raise HeadError("tilt target outside support")
        lp = np.full_like(p, -np.inf)
        np.log(p, out=lp, where=p > 0)
        delta = support[None, :] - mu[:, None]
        low = np.full(len(p), -40.0)
        high = np.full(len(p), 40.0)

        def evaluate(mult):
            logits = lp + mult[:, None] * delta
            logits -= logits.max(axis=1)[:, None]
            w = np.exp(logits)
            w /= w.sum(axis=1)[:, None]
            return np.sum(w * support[None, :], axis=1), w

        for _ in range(100):
            middle = (low + high) / 2
            moment, _ = evaluate(middle)
            low = np.where(moment < mu, middle, low)
            high = np.where(moment < mu, high, middle)
        moment, w = evaluate((low + high) / 2)
        assert np.max(np.abs(moment - mu)) < 1e-9
        result[start : start + len(p)] = w
    return result


def implied_integer_moments(centers, scales):
    centers, scales = np.atleast_1d(centers), np.atleast_1d(scales)
    means = []
    bounds = []
    for mu, s in zip(centers, scales, strict=True):
        lo = int(math.floor(mu - 50 * s - 10))
        hi = int(math.ceil(mu + 50 * s + 10))
        # Censored mean lo + sum_{k=lo+1}^hi P(K>=k).
        means.append(float(lo + survival(mu, s, np.arange(lo + 1, hi + 1)).sum()))
        bound = (math.exp((lo - mu) / s) + math.exp((mu - hi - 1) / s)) / (1 - math.exp(-1 / s))
        bounds.append(bound)
    return np.asarray(means), np.ceil(centers - 1).astype(float), np.asarray(bounds)


def contracts(row):
    result = []
    for kind, f, c in zip(
        row["contract_strike_types"].split("|"),
        row["contract_floor_strikes"].split("|"),
        row["contract_cap_strikes"].split("|"),
        strict=True,
    ):
        result.append({"kind": kind, "floor": int(f) if f else None, "cap": int(c) if c else None})
    assert len(result) == 6
    return result


def aggregate_pmf(pmf, support, contract):
    masses = []
    coverage = np.zeros(len(support), dtype=int)
    for c in contracts(contract):
        if c["kind"] == "less":
            mask = support < c["cap"]
        elif c["kind"] == "between":
            mask = (support >= c["floor"]) & (support <= c["cap"])
        elif c["kind"] == "greater":
            mask = support > c["floor"]
        else:
            raise HeadError("unknown contract")
        coverage += mask
        masses.append(np.sum(np.asarray(pmf)[..., mask], axis=-1))
    assert np.all(coverage == 1), "nonpartition contract ladder"
    return np.stack(masses, axis=-1)


def canonical_probabilities(center, scale, row):
    from scripts.research.kalshi_integer_bracket_mapping import bracket_probabilities

    return np.asarray(bracket_probabilities(float(center), float(scale), contracts(row)))


def rounded_probabilities(center, scale, row):
    # Full integer sums telescope; unbounded lower and upper tails remain exact.
    result = []
    for c in contracts(row):
        if c["kind"] == "less":
            p = 1 - survival(center, scale, c["cap"])
        elif c["kind"] == "between":
            p = survival(center, scale, c["floor"]) - survival(center, scale, c["cap"] + 1)
        else:
            p = survival(center, scale, c["floor"] + 1)
        result.append(float(p))
    return np.asarray(result)


def rps(prob, winner):
    prob = np.atleast_2d(prob)
    winner = np.atleast_1d(winner)
    return np.mean(
        (np.cumsum(prob, axis=1)[:, :-1] - (winner[:, None] <= np.arange(prob.shape[1] - 1))) ** 2,
        axis=1,
    )


def pmf_survival(pmf, support, thresholds=THRESHOLDS):
    assert thresholds.min() >= support[0] and thresholds.max() <= support[-1]
    return np.cumsum(pmf[:, ::-1], axis=1)[:, ::-1][:, (thresholds - support[0]).astype(int)]


def summarize(rows, values, bootstrap=False):
    values = np.asarray(values, dtype=float)
    if values.ndim == 1:
        values = values[:, None]
    grouped = defaultdict(lambda: defaultdict(list))
    for i, row in enumerate(rows):
        grouped[row["station"]][row["date"]].append(i)
    matrices = []
    for station, dates in sorted(grouped.items()):
        matrices.append(np.stack([values[ix].mean(axis=0) for day, ix in sorted(dates.items())]))
    scores = np.mean([m.mean(axis=0) for m in matrices], axis=0)
    result = {
        "rows": len(rows),
        "station_dates": sum(len(m) for m in matrices),
        "stations": len(matrices),
        "scores": scores.tolist(),
    }
    if bootstrap:
        rng = np.random.default_rng(SEED)
        draws = np.zeros((DRAWS, values.shape[1]))
        for m in matrices:
            # Generate full indices in original stream, aggregate in bounded blocks.
            ix = rng.integers(0, len(m), size=(DRAWS, len(m)))
            for start in range(0, DRAWS, 500):
                draws[start : start + 500] += m[ix[start : start + 500]].mean(axis=1) / len(
                    matrices
                )
        diff = draws - draws[:, [0]]
        result["differences_vs_first"] = [
            {
                "difference": float(scores[j] - scores[0]),
                "ci95": np.quantile(diff[:, j], [0.025, 0.975]).tolist(),
            }
            for j in range(values.shape[1])
        ]
    return result


def slices(rows, values, fields):
    result = {"overall": summarize(rows, values, True)}
    for field in fields:
        result[field] = {}
        for name in sorted({r[field] for r in rows}):
            ix = [i for i, r in enumerate(rows) if r[field] == name]
            result[field][str(name)] = summarize([rows[i] for i in ix], values[ix], True)
    return result


def load_inputs():
    base = SOURCE / ".weather-vs-kalshi-root-cause-audit-v1/reports/research"
    c1 = csv_read(
        base / "lav_native_feature_integration_v1/predictions.csv.gz", HASHES["predictions"]
    )
    c1 = [r for r in c1 if r["availability_lag_minutes"] == "30"]
    c1.sort(key=lambda r: (r["station"], r["decision_time_utc"]))
    market = csv_read(
        base / "weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz",
        HASHES["market_rows"],
    )
    market.sort(key=lambda r: (r["station"], r["decision_time_utc"]))
    assert len(c1) == 44367 and len(market) == 31412
    assert len({(r["station"], r["decision_time_utc"]) for r in c1}) == len(c1)
    lookup = {(r["station"], r["decision_time_utc"]): i for i, r in enumerate(c1)}
    mi = np.asarray([lookup[(r["station"], r["decision_time_utc"])] for r in market])
    for r in c1:
        r["date"] = r["event_local_date"]
        r["local_time_band"] = local_band(r["station"], r["decision_time_utc"])
    for r, i in zip(market, mi, strict=True):
        r["date"] = r["event_local_date"]
        assert r["date"] == c1[i]["date"] and r["fold_id"] == c1[i]["fold_id"]
        assert abs(float(r["c1_location_f"]) - float(c1[i]["c1_location_f"])) < 1e-8
        assert float(r["settlement_temperature_f"]) == float(c1[i]["label_max_temp_f"])
    return c1, market, mi


def stage1():
    assert not (REPORT / "REPRESENTATION_ABLATION.json").exists(), "stage1 already scored"
    protocol = bound(REPORT / "PREDECLARATION_STAGE1.md")
    c1, market, mi = load_inputs()
    mu = np.asarray([float(r["c1_location_f"]) for r in c1])
    scale = np.asarray([float(r["c1_scale_f"]) for r in c1])
    labels = np.asarray([float(r["label_max_temp_f"]) for r in c1])
    true_s = survival(mu[:, None], scale[:, None], THRESHOLDS)
    target = labels[:, None] >= THRESHOLDS
    weather = np.empty((len(c1), len(ARMS)))
    weather[:, 0] = np.sum((true_s - target) ** 2, axis=1)
    assert np.max(abs(weather[:, 0] - np.asarray([float(r["c1_crps_degf"]) for r in c1]))) < 1e-8
    integer_mean, integer_median, error = implied_integer_moments(mu, scale)
    moments = np.zeros((len(c1), len(ARMS), 3))
    moments[:, 0, :] = mu[:, None]
    moments[:, 1, 0] = integer_mean
    moments[:, 1, 1] = integer_median
    moments[:, 1, 2] = mu
    probabilities = np.empty((len(market), len(ARMS), 6))
    pmfs = {}
    maxerr = {}
    checks = {}
    for arm in range(len(ARMS)):
        if arm == 0 or arm == 1:
            weather[:, arm] = weather[:, 0]
            for j, row in enumerate(market):
                i = mi[j]
                probabilities[j, arm] = (
                    canonical_probabilities if arm == 0 else rounded_probabilities
                )(mu[i], scale[i], row)
            continue
        support = SUPPORT if arm < 4 else WIDE_SUPPORT
        pmf = integer_pmf(mu, scale, support, tilted=arm in [3, 5])
        pmfs[ARMS[arm]] = pmf
        s = pmf_survival(pmf, support)
        weather[:, arm] = np.sum((s - target) ** 2, axis=1)
        maxerr[ARMS[arm] + "_weather_survival"] = float(np.max(abs(s - true_s)))
        moments[:, arm, 0] = pmf @ support
        moments[:, arm, 1] = support[np.argmax(np.cumsum(pmf, axis=1) >= 0.5, axis=1)]
        moments[:, arm, 2] = mu
        for j, row in enumerate(market):
            probabilities[j, arm] = aggregate_pmf(pmf[mi[j]], support, row)
        checks[ARMS[arm]] = {
            "normalization_error": float(np.max(abs(pmf.sum(axis=1) - 1))),
            "minimum_mass": float(pmf.min()),
        }
        print("stage1 represented", ARMS[arm], flush=True)
    frozen = np.asarray(
        [[float(v) for v in r["c1_fixed_probabilities"].split("|")] for r in market]
    )
    assert np.max(abs(probabilities[:, 0] - frozen)) < 1e-12
    old = (
        SOURCE
        / ".worktrees/settlement-aware-discrete-head-v1/reports/research/settlement_aware_discrete_head_v1/predictions.csv.gz"
    )
    oldrows = csv_read(old, "192b04fe5827158be1ed1cc43a06cfb49a91ebd1b21a63eed3e94c339a09562d")
    oldmap = {(r["station"], r["decision_time_utc"]): r for r in oldrows}
    v1max = 0.0
    for i, r in enumerate(c1):
        oldpmf = np.fromstring(
            oldmap[(r["station"], r["decision_time_utc"])][
                "discrete_centered_logistic_probabilities"
            ],
            sep="|",
        )
        v1max = max(v1max, float(np.max(abs(oldpmf - pmfs[ARMS[3]][i]))))
    assert v1max <= 1e-10
    winner = np.asarray([int(r["winner_index"]) for r in market])
    scores = np.column_stack([rps(probabilities[:, a], winner) for a in range(len(ARMS))])
    market_metrics = slices(market, scores, ["station", "winner_type", "local_time_band"])
    weather_metrics = slices(c1, weather, ["station", "local_time_band"])
    weather_matched = slices(market, weather[mi], ["winner_type"])
    assert abs(market_metrics["overall"]["scores"][0] - 0.08820384644044978) < 1e-12
    for a in range(1, len(ARMS)):
        maxerr[ARMS[a] + "_brackets"] = float(
            np.max(abs(probabilities[:, a] - probabilities[:, 0]))
        )
    attribution = {}
    for name, ix in [
        ("overall", list(range(len(market)))),
        ("KMSY", [i for i, r in enumerate(market) if r["station"] == "KMSY"]),
        ("tail", [i for i, r in enumerate(market) if r["winner_type"] == "tail"]),
        ("interior", [i for i, r in enumerate(market) if r["winner_type"] == "interior"]),
    ]:
        contributions = np.column_stack(
            [
                np.zeros(len(ix)),
                scores[ix, 1] - scores[ix, 0],
                scores[ix, 2] - scores[ix, 1],
                scores[ix, 3] - scores[ix, 2],
                scores[ix, 5] - scores[ix, 3],
            ]
        )
        attribution[name] = summarize([market[i] for i in ix], contributions, True)
    moment_summary = {}
    for a, name in enumerate(ARMS):
        delta = moments[:, a, :] - mu[:, None]
        moment_summary[name] = {
            "columns": [
                "PMF_mean_minus_C1_location",
                "median_minus_C1_location",
                "latent_survival_location_change",
            ],
            "overall": summarize(c1, delta),
            "min": delta.min(axis=0).tolist(),
            "max": delta.max(axis=0).tolist(),
            "stations": {
                s: summarize(
                    [r for r in c1 if r["station"] == s],
                    delta[[i for i, r in enumerate(c1) if r["station"] == s]],
                )
                for s in sorted(TIMEZONES)
            },
        }
    safe = (
        maxerr["ROUNDING_BIN_DISCRETE_brackets"] <= 1e-10
        and maxerr["FINITE_SUPPORT_UNTILTED_brackets"] <= 1e-10
        and error.max() < 1e-10
        and maxerr["FINITE_SUPPORT_UNTILTED_weather_survival"] <= 1e-10
        and all(abs(attribution[k]["scores"][1]) < 1e-8 for k in ["KMSY", "tail"])
        and np.max(abs(probabilities.sum(axis=2) - 1)) <= 1e-12
        and probabilities.min() >= -1e-15
        and all(
            v["normalization_error"] <= 1e-12 and v["minimum_mass"] >= -1e-15
            for v in checks.values()
        )
    )
    arrays = {
        "station": np.asarray([r["station"] for r in c1]),
        "date": np.asarray([r["date"] for r in c1]),
        "time": np.asarray([r["decision_time_utc"] for r in c1]),
        "center": mu,
        "scale": scale,
        "label": labels,
        "market_index": mi,
        "weather_scores": weather,
        "bracket_probabilities": probabilities,
        "bracket_scores": scores,
        "moments": moments,
        **pmfs,
    }
    artifact = archive(DATA / "stage1_rows.npz", arrays)
    artifact["rows"] = len(c1)
    artifact["market_rows"] = len(market)
    result = {
        "status": "SAFE_REPRESENTATION_IDENTIFIED" if safe else "ROOT_CAUSE_REMAINS_UNRESOLVED",
        "safe_base": "ROUNDING_BIN_DISCRETE" if safe else None,
        "arms": ARMS,
        "weather": weather_metrics,
        "weather_on_market_matched_rows": weather_matched,
        "brackets": market_metrics,
        "attribution_columns": [
            "zero",
            "settlement_bin_conversion",
            "finite_support",
            "mean_tilting",
            "wider_support_effect_after_tilt",
        ],
        "attribution": attribution,
        "moment_changes": moment_summary,
        "max_probability_errors": maxerr,
        "pmf_checks": checks,
        "v1_baseline_max_vector_error": v1max,
        "unbounded_mean_tail_error_bound_max": float(error.max()),
        "inputs": INPUTS,
        "protocol_sha256": digest(protocol),
        "program_sha256": digest(Path(__file__)),
        "artifact": artifact,
        "scope": "exposed retrospective representation attribution; no fitting or price-based selection",
    }
    save(REPORT / "REPRESENTATION_ABLATION.json", result)
    print(result["status"], market_metrics["overall"]["scores"], flush=True)


def bounded_blend(prior_mean, learned_mean, center, nominal, bound_f):
    """Largest permitted mixture weight along the segment toward the tree PMF."""
    prior_mean, learned_mean, center = map(np.asarray, (prior_mean, learned_mean, center))
    assert np.all(abs(prior_mean - center) <= bound_f + 1e-10)
    delta = learned_mean - prior_mean
    allowed = np.full_like(delta, nominal, dtype=float)
    positive, negative = delta > 0, delta < 0
    allowed[positive] = np.minimum(
        nominal, (center[positive] + bound_f - prior_mean[positive]) / delta[positive]
    )
    allowed[negative] = np.minimum(
        nominal, (center[negative] - bound_f - prior_mean[negative]) / delta[negative]
    )
    return np.maximum(0.0, allowed)


def learned_survival(q, atoms, thresholds=THRESHOLDS):
    return np.column_stack([np.sum(q * (atoms >= k), axis=1) for k in thresholds])


def predict_sparse(model, matrix, centers):
    q = np.zeros((len(matrix), len(OFFSETS)))
    q[:, model.classes_.astype(int) - OFFSETS[0]] = model.predict_proba(matrix)
    atoms = np.floor(centers + 0.5).astype(int)[:, None] + OFFSETS
    assert np.max(abs(q.sum(axis=1) - 1)) < 1e-12 and q.min() >= 0
    return q, atoms


def mixture_diagnostics(mu, scale, q, atoms, weight):
    prior_mean, _, mean_error = implied_integer_moments(mu, scale)
    candidate_mean = (1 - weight) * prior_mean + weight * np.sum(q * atoms, axis=1)
    lower = np.minimum(np.floor(mu - 50 * scale - 10), atoms[:, 0] - 1).astype(int)
    upper = np.maximum(np.ceil(mu + 50 * scale + 10), atoms[:, -1] + 1).astype(int)
    while np.any(lower < upper):
        mid = (lower + upper) // 2
        cdf = (1 - weight) * (1 - survival(mu, scale, mid + 1)) + weight * np.sum(
            q * (atoms <= mid[:, None]), axis=1
        )
        upper = np.where(cdf >= 0.5, mid, upper)
        lower = np.where(cdf < 0.5, mid + 1, lower)
    entropy = np.zeros((len(mu), 2))
    entropy_error = np.zeros(len(mu))
    omitted_mass = np.zeros(len(mu))
    for i, (center, s) in enumerate(zip(mu, scale, strict=True)):
        lo = int(min(math.floor(center - 50 * s - 10), atoms[i, 0]))
        hi = int(max(math.ceil(center + 50 * s + 10), atoms[i, -1]))
        k = np.arange(lo, hi + 1)
        z = (center - k) / s
        p = expit(z) * expit(1 / s - z) * (-math.expm1(-1 / s))
        candidate = (1 - weight[i]) * p
        candidate[atoms[i] - lo] += weight[i] * q[i]
        for j, values in enumerate([p, candidate]):
            positive = values > 0
            entropy[i, j] = -np.sum(values[positive] * np.log(values[positive]))
        omitted_mass[i] = float(expit((lo - center) / s) + expit((center - hi - 1) / s))
        ratio = math.exp(-1 / s)
        for c in [math.exp((lo - center) / s), math.exp((center - hi - 1) / s)]:
            if c:
                entropy_error[i] += c * (
                    -math.log(c) / (1 - ratio) + ratio / (s * (1 - ratio) ** 2)
                )
    assert entropy_error.max() < 1e-10
    return prior_mean, candidate_mean, lower, entropy, entropy_error, omitted_mass, mean_error


def training_path(relative):
    for base in [ROOT, SOURCE, SOURCE / ".settlement-window-alignment"]:
        path = base / relative
        if path.exists():
            return path
    raise HeadError(f"missing training view {relative}")


def stage2_fit():
    assert not (REPORT / "FIT_RECEIPT.json").exists(), "candidate already fitted"
    stage1_result = json_read(REPORT / "REPRESENTATION_ABLATION.json")
    assert stage1_result["safe_base"] == "ROUNDING_BIN_DISCRETE"
    protocol = bound(REPORT / "PREDECLARATION_STAGE2.md")
    base = (
        SOURCE
        / ".weather-vs-kalshi-root-cause-audit-v1/reports/research/lav_native_feature_integration_v1"
    )
    c1 = [
        r
        for r in csv_read(base / "predictions.csv.gz", HASHES["predictions"])
        if r["availability_lag_minutes"] == "30"
    ]
    c1.sort(key=lambda r: (r["station"], r["decision_time_utc"]))
    lookup = {(r["station"], r["decision_time_utc"]): i for i, r in enumerate(c1)}
    lav = {
        (r["station"], r["decision_time_utc"]): r
        for r in csv_read(base / "features.csv.gz", HASHES["features"])
        if r["availability_lag_minutes"] == "30"
    }
    folds = [
        f
        for f in json_read(base / "folds.json", HASHES["folds"])
        if int(f["availability_lag_minutes"]) == 30
    ]
    config = json_read(
        ROOT
        / "reports/research/intraday_settlement_window_alignment_v1/model_configs/location.json"
    )
    module_path = bound(
        ROOT / "scripts/research/train_intraday_probability_model_v5_operator_residual.py"
    )
    spec = importlib.util.spec_from_file_location("frozen_v5", module_path)
    v5 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v5)
    count = len(c1)
    mu = np.array([float(r["c1_location_f"]) for r in c1])
    scales = np.array([float(r["c1_scale_f"]) for r in c1])
    labels = np.array([float(r["label_max_temp_f"]) for r in c1])
    q_all = np.full((count, 25), np.nan)
    atoms_all = np.zeros((count, 25), dtype=int)
    effective, nominal, bounds = [np.full(count, np.nan) for _ in range(3)]
    fold_log, assigned = [], set()
    clipped = 0
    for station_index, station in enumerate(sorted(TIMEZONES)):
        contract = config["stations"][station]
        raw_rows = csv_read(training_path(contract["path"]), contract["sha256"])
        by_date = defaultdict(list)
        for raw in raw_rows:
            lf = lav[(station, raw["decision_time_utc"])]
            maximum = number(raw, "max_temp_so_far_f")
            features = [
                *v5.feature_values(raw, contract["timezone"]),
                *[
                    number(lf, n)
                    for n in [
                        "lav_remaining_max_minus_operator_base_f",
                        "lav_first_remaining_minus_current_temp_f",
                        "forecast_age_minutes",
                        "is_missing_lav",
                    ]
                ],
            ]
            by_date[raw["event_local_date"]].append(
                {
                    "date": raw["event_local_date"],
                    "time": raw["decision_time_utc"],
                    "label": number(raw, "label_max_temp_f"),
                    "base": max(number(raw, "consensus_remaining_max_f"), maximum),
                    "maximum": maximum,
                    "c1_features": features,
                    "raw": raw,
                    "lav": lf,
                }
            )
        for fold in [f for f in folds if f["station"] == station]:
            dates = [set(fold[n]) for n in ["train_dates", "calibration_dates", "test_dates"]]
            assert not (dates[0] & dates[1] or dates[0] & dates[2] or dates[1] & dates[2])
            assert max(dates[0]) < min(dates[1]) and max(dates[1]) < min(dates[2])
            parts = [
                [r for d in fold[n] for r in by_date[d]]
                for n in ["train_dates", "calibration_dates", "test_dates"]
            ]
            centers, matrices = [], []
            for part in parts:
                correction = np.clip(
                    v5.predict_ridge(
                        np.asarray([r["c1_features"] for r in part]), fold["ridge_model"]
                    ),
                    -8,
                    8,
                )
                center = v5.candidate_location(
                    {
                        "base": np.array([r["base"] for r in part]),
                        "maximum": np.array([r["maximum"] for r in part]),
                    },
                    correction,
                )
                centers.append(center)
                matrices.append(
                    np.array(
                        [
                            derive_head_features(r["raw"], r["lav"], float(c), contract["timezone"])
                            for r, c in zip(part, center, strict=True)
                        ]
                    )
                )
            medians = imputation(matrices[0])
            matrices = [fill(m, medians) for m in matrices]
            target_raw = np.array([r["label"] for r in parts[0]]).astype(int) - np.floor(
                centers[0] + 0.5
            ).astype(int)
            clipped += int(np.sum((target_raw < -12) | (target_raw > 12)))
            model = ExtraTreesClassifier(
                n_estimators=256,
                max_depth=8,
                min_samples_leaf=20,
                max_features=0.75,
                bootstrap=False,
                n_jobs=-1,
                random_state=20260911 + station_index * 100 + int(fold["fold_id"]),
            )
            model.fit(
                matrices[0], np.clip(target_raw, -12, 12), sample_weight=date_weights(parts[0])
            )
            calq, calatoms = predict_sparse(model, matrices[1], centers[1])
            cal_scale = np.full(len(parts[1]), float(fold["candidate_scale_f"]))
            calmean, _, _ = implied_integer_moments(centers[1], cal_scale)
            prior_s = survival(centers[1][:, None], cal_scale[:, None], THRESHOLDS)
            learned_s = learned_survival(calq, calatoms)
            cal_target = np.array([r["label"] for r in parts[1]])[:, None] >= THRESHOLDS
            selection_rows = [{"station": station, "date": r["date"]} for r in parts[1]]
            grid_results = []
            for alpha, bound_f in GRID:
                w = bounded_blend(
                    calmean, np.sum(calq * calatoms, axis=1), centers[1], alpha, bound_f
                )
                score = np.sum(
                    ((1 - w[:, None]) * prior_s + w[:, None] * learned_s - cal_target) ** 2, axis=1
                )
                grid_results.append(
                    {
                        "weight": alpha,
                        "bound_f": bound_f,
                        "weather_crps": summarize(selection_rows, score)["scores"][0],
                    }
                )
            best = min(grid_results, key=lambda r: (r["weather_crps"], r["weight"], r["bound_f"]))
            q, atoms = predict_sparse(model, matrices[2], centers[2])
            idx = np.array([lookup[(station, r["time"])] for r in parts[2]])
            assert not (set(idx) & assigned)
            assigned.update(idx)
            assert np.max(abs(mu[idx] - centers[2])) < 5e-9
            assert np.max(abs(scales[idx] - float(fold["candidate_scale_f"]))) < 5e-9
            assert np.array_equal(labels[idx], [r["label"] for r in parts[2]])
            assert all(int(c1[i]["fold_id"]) == int(fold["fold_id"]) for i in idx)
            prior_mean, _, _ = implied_integer_moments(mu[idx], scales[idx])
            q_all[idx], atoms_all[idx] = q, atoms
            effective[idx] = bounded_blend(
                prior_mean, np.sum(q * atoms, axis=1), mu[idx], best["weight"], best["bound_f"]
            )
            nominal[idx], bounds[idx] = best["weight"], best["bound_f"]
            fold_log.append(
                {
                    "station": station,
                    "fold_id": int(fold["fold_id"]),
                    "selected": best,
                    "grid": grid_results,
                    "partition_counts": list(map(len, parts)),
                    "partition_dates": [sorted(d) for d in dates],
                    "medians": medians.tolist(),
                    "classes": model.classes_.tolist(),
                }
            )
            print("fitted", station, fold["fold_id"], best, flush=True)
    assert len(assigned) == count == 44367
    assert np.isfinite(q_all).all() and np.isfinite(effective).all()
    diagnostics = mixture_diagnostics(mu, scales, q_all, atoms_all, effective)
    prior_mean, candidate_mean, median, entropy, entropy_error, omitted, mean_error = diagnostics
    assert np.max(abs(candidate_mean - mu) - bounds) < 1e-9
    arrays = {
        "station": np.array([r["station"] for r in c1]),
        "date": np.array([r["event_local_date"] for r in c1]),
        "time": np.array([r["decision_time_utc"] for r in c1]),
        "fold_id": np.array([int(r["fold_id"]) for r in c1]),
        "center": mu,
        "scale": scales,
        "label": labels,
        "learned_probability": q_all,
        "learned_atoms": atoms_all,
        "effective_weight": effective,
        "nominal_weight": nominal,
        "bound_f": bounds,
        "prior_integer_mean": prior_mean,
        "candidate_mean": candidate_mean,
        "candidate_median": median,
        "signed_shift": candidate_mean - mu,
        "absolute_shift": abs(candidate_mean - mu),
        "incremental_shift": candidate_mean - prior_mean,
        "entropy": entropy,
        "entropy_change": entropy[:, 1] - entropy[:, 0],
        "entropy_error_bound": entropy_error,
        "omitted_prior_mass": omitted,
        "mean_error_bound": mean_error,
    }
    artifact = archive(DATA / "stage2_predictions.npz", arrays)
    artifact["rows"] = count
    save(
        REPORT / "FIT_RECEIPT.json",
        {
            "artifact": artifact,
            "protocol_sha256": digest(protocol),
            "script_sha256": digest(Path(__file__)),
            "inputs": INPUTS,
            "folds": fold_log,
            "training_clipped_targets": clipped,
            "features": HEAD_FEATURE_NAMES,
            "market_data_opened": False,
        },
    )
    print("PREDICTIONS_FROZEN", artifact, flush=True)


def center_band(value):
    return (
        "0_to_1" if value < 1 else "1_to_2" if value < 2 else "2_to_4" if value < 4 else "4_or_more"
    )


def reliability(rows, probabilities, winner):
    stations = sorted({r["station"] for r in rows})
    date_counts = Counter(
        {s: len({r["date"] for r in rows if r["station"] == s}) for s in stations}
    )
    row_counts = Counter((r["station"], r["date"]) for r in rows)
    mass, predicted, observed = np.zeros(10), np.zeros(10), np.zeros(10)
    for i, row in enumerate(rows):
        weight = (
            1
            / len(stations)
            / date_counts[row["station"]]
            / row_counts[(row["station"], row["date"])]
            / 6
        )
        for j, p in enumerate(probabilities[i]):
            b = min(9, int(p * 10))
            mass[b] += weight
            predicted[b] += p * weight
            observed[b] += (winner[i] == j) * weight
    pred = np.divide(predicted, mass, out=np.zeros(10), where=mass > 0)
    obs = np.divide(observed, mass, out=np.zeros(10), where=mass > 0)
    return {
        "rmse": float(np.sqrt(np.sum(mass * (pred - obs) ** 2) / mass.sum())),
        "bin_mass": mass.tolist(),
        "prediction": pred.tolist(),
        "observed": obs.tolist(),
        "residual": (pred - obs).tolist(),
    }


def stage2_score():
    receipt = json_read(REPORT / "FIT_RECEIPT.json")
    path = bound(ROOT / receipt["artifact"]["path"], receipt["artifact"]["sha256"])
    with np.load(path, allow_pickle=False) as raw:
        a = {k: raw[k] for k in raw.files}
    c1, market, mi = load_inputs()
    assert np.array_equal(a["time"], [r["decision_time_utc"] for r in c1])
    mu, scale, q, atoms, w = [
        a[k]
        for k in ["center", "scale", "learned_probability", "learned_atoms", "effective_weight"]
    ]
    ps = survival(mu[:, None], scale[:, None], THRESHOLDS)
    cs = (1 - w[:, None]) * ps + w[:, None] * learned_survival(q, atoms)
    weather = np.column_stack(
        [np.sum((v - (a["label"][:, None] >= THRESHOLDS)) ** 2, axis=1) for v in [ps, cs]]
    )
    prob = np.empty((len(market), 2, 6))
    winner = np.array([int(r["winner_index"]) for r in market])
    for j, (row, i) in enumerate(zip(market, mi, strict=True)):
        prob[j, 0] = canonical_probabilities(mu[i], scale[i], row)
        prob[j, 1] = (1 - w[i]) * prob[j, 0] + w[i] * aggregate_pmf(q[i], atoms[i], row)
        row["center_error_band"] = center_band(abs(mu[i] - a["label"][i]))
    for i, r in enumerate(c1):
        r["center_error_band"] = center_band(abs(mu[i] - a["label"][i]))
    scores = np.column_stack([rps(prob[:, k], winner) for k in range(2)])
    weather_metrics = slices(c1, weather, ["station", "local_time_band", "center_error_band"])
    bracket_metrics = slices(
        market,
        scores,
        ["station", "winner_type", "local_time_band", "center_error_band", "match_type"],
    )
    matched_weather = slices(market, weather[mi], ["winner_type", "match_type"])
    calibration = {}
    for name, ix in [
        ("overall", np.arange(len(market))),
        (
            "14_or_later",
            np.array([i for i, r in enumerate(market) if r["local_time_band"] == "14_or_later"]),
        ),
    ]:
        calibration[name] = [
            reliability([market[i] for i in ix], prob[ix, k], winner[ix]) for k in range(2)
        ]

    def comparison(section):
        return section["differences_vs_first"][1]

    wd, bd = comparison(weather_metrics["overall"]), comparison(bracket_metrics["overall"])
    tail = comparison(bracket_metrics["winner_type"]["tail"])
    largew = comparison(weather_metrics["center_error_band"]["4_or_more"])
    largeb = comparison(bracket_metrics["center_error_band"]["4_or_more"])
    stations = bracket_metrics["station"]
    gates = {
        "weather_ci_below_zero": wd["ci95"][1] < 0,
        "bracket_ci_below_zero": bd["ci95"][1] < 0,
        "late_rps_not_worse": comparison(bracket_metrics["local_time_band"]["14_or_later"])[
            "difference"
        ]
        <= 0,
        "late_calibration_not_worse": calibration["14_or_later"][1]["rmse"]
        <= calibration["14_or_later"][0]["rmse"],
        "no_station_ci_wholly_worse": all(comparison(s)["ci95"][0] <= 0 for s in stations.values()),
        "six_station_improvements": sum(comparison(s)["difference"] < 0 for s in stations.values())
        >= 6,
        "tails_not_materially_worse": tail["difference"] <= 0.001 and tail["ci95"][0] <= 0,
        "large_errors_not_materially_worse": largew["difference"] <= 0.01
        and largeb["difference"] <= 0.001
        and largew["ci95"][0] <= 0
        and largeb["ci95"][0] <= 0,
        "normalized_mapping": bool(
            np.max(abs(prob.sum(axis=2) - 1)) <= 1e-12
            and prob.min() >= -1e-15
            and np.max(abs(q.sum(axis=1) - 1)) <= 1e-12
            and q.min() >= 0
        ),
        "center_bounds": bool(np.max(a["absolute_shift"] - a["bound_f"]) <= 1e-9),
    }
    shift_slices = {}
    for field in ["station", "local_time_band"]:
        shift_slices[field] = {}
        for name in sorted({r[field] for r in c1}):
            ix = np.array([i for i, r in enumerate(c1) if r[field] == name])
            shift_slices[field][name] = {
                "equal_station_date_means": summarize(
                    [c1[i] for i in ix],
                    np.column_stack(
                        [
                            a["signed_shift"][ix],
                            a["absolute_shift"][ix],
                            a["incremental_shift"][ix],
                            a["entropy_change"][ix],
                        ]
                    ),
                ),
                "row_quantiles_signed_shift": np.quantile(
                    a["signed_shift"][ix], [0, 0.05, 0.25, 0.5, 0.75, 0.95, 1]
                ).tolist(),
                "row_quantiles_abs_shift": np.quantile(
                    a["absolute_shift"][ix], [0, 0.05, 0.25, 0.5, 0.75, 0.95, 1]
                ).tolist(),
            }
    artifact = archive(
        DATA / "stage2_evaluation.npz",
        {
            "market_index": mi,
            "bracket_probabilities": prob,
            "bracket_scores": scores,
            "weather_scores": weather,
            "winner": winner,
            "winner_type": np.array([r["winner_type"] for r in market]),
            "winning_bracket_probability": prob[
                np.arange(len(market))[:, None], np.arange(2)[None, :], winner[:, None]
            ],
        },
    )
    artifact["rows"], artifact["market_rows"] = len(c1), len(market)
    result = {
        "status": "SOFT_PRIOR_CANDIDATE_PASSES_RETROSPECTIVE_GATES"
        if all(gates.values())
        else "SOFT_PRIOR_CANDIDATE_REJECTED",
        "score_columns": ["C1", "candidate"],
        "gates": gates,
        "independent_reconstruction_pending": True,
        "weather": weather_metrics,
        "brackets": bracket_metrics,
        "matched_weather": matched_weather,
        "calibration": calibration,
        "center_shifts": shift_slices,
        "center_shift_columns": [
            "signed_vs_C1",
            "absolute_vs_C1",
            "incremental_vs_prior",
            "entropy_change",
        ],
        "quantile_levels": [0, 0.05, 0.25, 0.5, 0.75, 0.95, 1],
        "max_shift": float(a["absolute_shift"].max()),
        "max_normalization_error": float(np.max(abs(prob.sum(axis=2) - 1))),
        "max_entropy_error_bound": float(a["entropy_error_bound"].max()),
        "prediction_artifact": receipt["artifact"],
        "evaluation_artifact": artifact,
        "protocol_sha256": digest(REPORT / "PREDECLARATION_STAGE2.md"),
        "fit_receipt_sha256": digest(REPORT / "FIT_RECEIPT.json"),
        "scope": "exposed retrospective development; no production promotion",
    }
    save(REPORT / "METRICS.json", result)
    print(result["status"], gates, flush=True)


def finalize_audit():
    audit = json_read(REPORT / "INDEPENDENT_STAGE2_AUDIT.json")
    metrics_path = REPORT / "METRICS.json"
    metrics = json_read(metrics_path)
    assert audit["status"] == "PASS"
    assert audit["candidate_decision"] == metrics["status"]
    assert audit["gates_recomputed"] == metrics["gates"]
    assert audit["prediction_artifact"] == metrics["prediction_artifact"]
    assert audit["evaluation_artifact"] == metrics["evaluation_artifact"]
    if metrics["independent_reconstruction_pending"]:
        assert digest(metrics_path) == audit["audited_metrics_sha256"]
        metrics["independent_reconstruction_pending"] = False
        metrics["independent_reconstruction_audit"] = {
            "path": "INDEPENDENT_STAGE2_AUDIT.json",
            "status": "PASS",
            "scored_metrics_sha256_before_audit_metadata": audit["audited_metrics_sha256"],
        }
        save(metrics_path, metrics)
    print("INDEPENDENT_RECONSTRUCTION_PASS", metrics["status"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["stage1", "stage2-fit", "stage2-score", "finalize-audit"])
    args = parser.parse_args()
    if args.stage == "stage1":
        stage1()
    elif args.stage == "stage2-fit":
        stage2_fit()
    elif args.stage == "stage2-score":
        stage2_score()
    else:
        finalize_audit()


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    main()
