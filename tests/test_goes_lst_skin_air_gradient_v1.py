import datetime as dt
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.research import goes_lst_skin_air_gradient_v1 as goes
from scripts.research import evaluate_goes_lst_skin_air_gradient_v1 as evaluator


class FakeResponse(io.BytesIO):
    def __init__(self, payload: bytes, etag: str):
        super().__init__(payload)
        self.headers = {"ETag": f'"{etag}"', "Content-Length": str(len(payload))}


def workspace_temp():
    root = goes.data_root()
    root.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=root)


class GoesStudyTests(unittest.TestCase):
    def test_market_key_projection_never_indexes_price_or_outcome(self):
        header = ["station", "event_local_date", "decision_time_utc", "market_probabilities", "winner_index"]

        class GuardedRow:
            def __init__(self, values):
                self.values = values

            def __getitem__(self, index):
                if index >= 3:
                    raise AssertionError("market value field was indexed")
                return self.values[index]

        rows = list(goes.projected_csv_rows(
            iter([header, GuardedRow(["KPHX", "2026-05-01", "2026-05-01T16:00:00Z", "0.1|...", "3"])]),
            ["station", "event_local_date", "decision_time_utc"],
        ))
        self.assertEqual(rows[0]["station"], "KPHX")
        self.assertEqual(set(rows[0]), {"station", "event_local_date", "decision_time_utc"})

    def test_nearest_grid_pixel_marks_outside_coordinates_invalid(self):
        ix, iy, distance, inside = goes.nearest_grid_pixel([0.0, 1.0, 2.0], [2.0, 1.0, 0.0], 3.0, 1.0)
        self.assertEqual((ix, iy), (2, 1))
        self.assertAlmostEqual(distance, 1.0)
        self.assertFalse(inside)
        self.assertTrue(goes.nearest_grid_pixel([0.0, 1.0, 2.0], [2.0, 1.0, 0.0], 1.1, 0.9)[3])

    def test_panel_root_resolution_requires_frozen_manifest_hash(self):
        with workspace_temp() as directory:
            repo = Path(directory)
            nested = repo / ".worktrees" / "study"
            nested.mkdir(parents=True)
            panel = repo / "data/processed/full_history_causal_training_panel_v1"
            panel.mkdir(parents=True)
            manifest = panel / "PANEL_MANIFEST.json"
            manifest.write_bytes(b"frozen panel identity")
            expected = hashlib.sha256(manifest.read_bytes()).hexdigest()
            with patch.object(goes, "ROOT", nested), patch.object(goes, "PANEL_SHA", expected):
                self.assertEqual(goes.locate_panel_root(), panel)

    def test_prediction_projection_never_indexes_test_label(self):
        header = ["station", "event_local_date", "decision_time_utc",
                  "candidate_location_f", "candidate_scale_f", "label_max_temp_f"]

        class GuardedRow:
            def __init__(self, values, blocked_index=None):
                self.values = values
                self.blocked_index = blocked_index

            def __getitem__(self, index):
                if index == self.blocked_index:
                    raise AssertionError("held-out label was indexed")
                return self.values[index]

        training = GuardedRow(["KPHX", "2026-04-30", "2026-04-30T16:00:00Z", "75", "2", "80"])
        testing = GuardedRow(["KPHX", "2026-05-01", "2026-05-01T16:00:00Z", "76", "2", "81"], 5)
        train, test = goes.partition_fit_rows(iter([header, training, testing]))
        self.assertEqual(train[0]["label_max_temp_f"], "80")
        self.assertNotIn("label_max_temp_f", test[0])
        self.assertEqual(test[0]["candidate_location_f"], "76")

    def test_scan_end_filename_timestamp(self):
        value = goes.parse_scan_end(
            "ABI-L2-LSTC/2026/135/16/OR_ABI-L2-LSTC-M6_G18_s20261351601177_e20261351603550_c20261351607081.nc"
        )
        self.assertEqual(value, dt.datetime(2026, 5, 15, 16, 3, 55, tzinfo=dt.timezone.utc))

    def test_scan_selection_requires_scan_and_current_object_asof(self):
        decision = dt.datetime(2026, 5, 15, 16, 15, tzinfo=dt.timezone.utc)
        candidates = [
            {"key": "older", "scan_end_utc": "2026-05-15T15:03:55Z",
             "last_modified_utc": "2026-05-15T15:07:15Z"},
            {"key": "best", "scan_end_utc": "2026-05-15T16:03:55Z",
             "last_modified_utc": "2026-05-15T16:07:15Z"},
            {"key": "future-scan", "scan_end_utc": "2026-05-15T17:03:55Z",
             "last_modified_utc": "2026-05-15T17:07:15Z"},
            {"key": "future-reprocess", "scan_end_utc": "2026-05-15T15:04:00Z",
             "last_modified_utc": "2026-05-15T16:16:00Z"},
        ]
        self.assertEqual(goes.choose_asof_scan(decision, candidates)["key"], "best")
    def test_air_pair_obeys_tolerance_and_assumed_availability(self):
        end = dt.datetime(2026, 5, 15, 16, 3, 55, tzinfo=dt.timezone.utc)
        decision = dt.datetime(2026, 5, 15, 16, 15, tzinfo=dt.timezone.utc)
        rows = [
            (dt.datetime(2026, 5, 15, 15, 54, tzinfo=dt.timezone.utc),
             dt.datetime(2026, 5, 15, 16, 9, tzinfo=dt.timezone.utc), 70.0, "assumed", "false"),
            (dt.datetime(2026, 5, 15, 16, 0, tzinfo=dt.timezone.utc),
             dt.datetime(2026, 5, 15, 16, 15, tzinfo=dt.timezone.utc), 71.0, "assumed", "false"),
            (dt.datetime(2026, 5, 15, 16, 4, tzinfo=dt.timezone.utc),
             dt.datetime(2026, 5, 15, 16, 19, tzinfo=dt.timezone.utc), 99.0, "assumed", "false"),
        ]
        result = goes.nearest_air(([row[0] for row in rows], rows), end, decision)
        self.assertEqual(result[2], 71.0)
        earlier_decision = dt.datetime(2026, 5, 15, 16, 14, tzinfo=dt.timezone.utc)
        result = goes.nearest_air(([row[0] for row in rows], rows), end, earlier_decision)
        self.assertEqual(result[2], 70.0)

    def test_station_zenith_is_finite_and_below_cutoff_for_phoenix(self):
        value = goes.view_zenith(33.4342, -112.0116, -137.0, 35786023.0, 6378137.0, 6356752.31414)
        self.assertGreater(value, 0)
        self.assertLess(value, 70)

    def test_weighted_training_fit_is_finite(self):
        rows, features = [], {}
        stations = ["KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KPHX"]
        for station_index, station in enumerate(stations):
            for day_index, day in enumerate(("2026-02-03", "2026-02-04")):
                key = (station, day, f"2026-02-{3 + day_index:02d}T16:00:00Z")
                rows.append({
                    "station": key[0], "event_local_date": key[1],
                    "decision_time_utc": key[2], "candidate_location_f": "75",
                    "label_max_temp_f": str(75 + station_index * 0.3 + day_index),
                })
                features[key] = {"feature_valid": "1", "gradient_degF": str(station_index + day_index)}
        mean, sd, beta, count, station_dates = goes.train_weights(rows, features)
        self.assertAlmostEqual(mean, 3.0)
        self.assertGreater(sd, 0)
        self.assertTrue(-3.0 < beta < 3.0)
        self.assertEqual((count, station_dates), (12, 12))

    def test_candidate_distribution_maps_to_ordered_d011_buckets(self):
        row = {
            "contract_strike_types": "less|between|between|between|between|greater",
            "contract_floor_strikes": "|60|70|80|90|99",
            "contract_cap_strikes": "60|69|79|89|99|",
        }
        probs = evaluator.bracket_probabilities(80.0, 2.0, row)
        self.assertEqual(len(probs), 6)
        self.assertAlmostEqual(sum(probs), 1.0, places=12)
        self.assertTrue(all(value >= 0 for value in probs))
        self.assertGreaterEqual(evaluator.rps(probs, 2), 0)
        self.assertLessEqual(evaluator.rps(probs, 2), 1)

    def test_lst_quality_and_packed_scaling(self):
        import netCDF4
        import numpy as np

        with workspace_temp() as directory:
            path = Path(directory) / "tiny.nc"
            with netCDF4.Dataset(path, "w") as ds:
                ds.createDimension("y", 1)
                ds.createDimension("x", 2)
                lst = ds.createVariable("LST", "u2", ("y", "x"), fill_value=65535)
                lst.scale_factor = 0.0025
                lst.add_offset = 190.0
                lst.valid_range = np.asarray([9200, 61200], dtype="u2")
                lst.set_auto_maskandscale(False)
                lst[:] = np.asarray([[48000, 45000]], dtype="u2")
                dqf = ds.createVariable("DQF", "u1", ("y", "x"))
                dqf[:] = np.asarray([[0, 1]], dtype="u1")
                pqi = ds.createVariable("PQI", "u2", ("y", "x"))
                pqi[:] = np.asarray([[5120, 0]], dtype="u2")
            values = goes.lst_values(path, {
                "KPHX": {"x_index": 0, "y_index": 0},
                "KSEA": {"x_index": 1, "y_index": 0},
            })
        self.assertTrue(values["KPHX"]["valid"])
        self.assertAlmostEqual(values["KPHX"]["kelvin"], 310.0)
        self.assertFalse(values["KSEA"]["valid"])
        self.assertEqual(values["KSEA"]["dqf"], 1)
    def test_download_resume_and_corruption_recovery(self):
        payload = b"small verified GOES payload"
        etag = "stable-etag"
        item = {
            "key": "ABI-L2-LSTC/2026/135/test.nc", "size_bytes": len(payload),
            "etag": etag, "last_modified_utc": "2026-05-15T16:07:15Z",
            "scan_end_utc": "2026-05-15T16:03:55Z",
        }
        with workspace_temp() as directory:
            store = Path(directory) / "raw"
            with patch.object(goes.urllib.request, "urlopen",
                              side_effect=lambda *a, **k: FakeResponse(payload, etag)) as fetch:
                first = goes.download_file(item, store, {"objects": {}})
                self.assertEqual(Path(directory).joinpath("raw", *item["key"].split("/")).read_bytes(), payload)
                second = goes.download_file(item, store, {"objects": {item["key"]: first}})
                self.assertEqual(fetch.call_count, 1)
                target = goes.object_path(store, item["key"])
                target.write_bytes(b"corrupt")
                third = goes.download_file(item, store, {"objects": {item["key"]: second}})
                self.assertEqual(fetch.call_count, 2)
                self.assertEqual(target.read_bytes(), payload)
                self.assertEqual(third["sha256"], first["sha256"])

    def test_object_path_rejects_path_escape(self):
        with workspace_temp() as directory:
            with self.assertRaises(ValueError):
                goes.object_path(Path(directory), "../outside.nc")


if __name__ == "__main__":
    unittest.main()
