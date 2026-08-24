"""Bounded gzip CSV shard recording.

Writers are kept open only for the CURRENT month partition; the orchestrator
commits (closes + atomically renames + hashes) that month's writers before
advancing to the next month. This bounds the number of simultaneously-open file
descriptors to at most |selected stations| * |models present that month|,
independent of the total number of months -- so a 20-station / multi-year run
cannot exceed file-descriptor limits.

`peak_open_shards` and `peak_in_memory_keys` instrumentation is exposed so the
bounded-resource stress test can assert they stay constant as months grow.
"""

import csv
import gzip
import io
import os

from .schema import FORECAST_FIELDNAMES


class _ShardWriter:
    """A single deterministic gzip CSV shard being streamed to a temp path."""

    def __init__(self, tmp_path: str):
        self.tmp_path = tmp_path
        self.gz = gzip.GzipFile(
            filename=tmp_path, mode="wb", mtime=0, compresslevel=6)
        self.text = io.TextIOWrapper(self.gz, encoding="utf-8", newline="")
        self.writer = csv.DictWriter(self.text, fieldnames=FORECAST_FIELDNAMES)
        self.writer.writeheader()
        self.count = 0

    def write(self, row: dict):
        self.writer.writerow(row)
        self.count += 1

    def close(self):
        self.text.flush()
        self.text.detach()
        self.gz.flush()
        self.gz.close()
        # finalize: rename temp -> final
        final = self.tmp_path[:-len(".tmp")]
        os.replace(self.tmp_path, final)


class MonthRecorder:
    """Streams rows into deterministic gzip CSV shards for a single month.

    Opens at most one writer per (model, station) partition that emits rows
    during the month. commit() closes every writer and atomically renames the
    temp file to its final name atomically-per-shard.
    """

    def __init__(self, out_root: str, month: str):
        self.out_root = out_root
        self.month = month
        self._open = {}
        self._counts = {}
        self.peak_open_shards = 0
        self._emitted_keys_for_stress = 0

    @staticmethod
    def shard_rel(model, station, ym):
        st = station.upper()
        return f"model={model}/station={st}/{ym}/forecast_{ym}.csv.gz"

    def _writer_for(self, model, station):
        key = (model, station.upper())
        w = self._open.get(key)
        if w is None:
            rel = self.shard_rel(model, station, self.month)
            final = os.path.join(self.out_root, *rel.split("/"))
            os.makedirs(os.path.dirname(final), exist_ok=True)
            w = _ShardWriter(final + ".tmp")
            w.__final = final
            w.__rel = rel
            self._open[key] = w
            if len(self._open) > self.peak_open_shards:
                self.peak_open_shards = len(self._open)
        return w, w.__rel, w.__final

    def add(self, model, station, row: dict):
        w, _rel, _final = self._writer_for(model, station)
        w.write(row)
        self._counts[(model, station.upper())] = w.count

    def count_keys(self, n):
        self._emitted_keys_for_stress += n

    def commit(self):
        """Close all writers, atomically finalize each shard, hash them.

        Returns {partition_tuple: (rel, final_path, sha256, rows)}.
        """
        written = {}
        for (model, station), w in list(self._open.items()):
            w.close()
            final = w.__final
            rel = w.__rel
            sha = _file_sha256(final)
            written[(model, station, self.month)] = (rel, final, sha, w.count)
        self._open.clear()
        return written

    def abandon(self):
        """Remove temp files on failure (no partial shards published)."""
        for w in self._open.values():
            try:
                w.text.close()
            except Exception:
                pass
            try:
                w.gz.close()
            except Exception:
                pass
            try:
                os.unlink(w.tmp_path)
            except OSError:
                pass
        self._open.clear()


def _file_sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()
