"""Disk-backed SQLite artifact inventory (range-bounded, no whole-range RAM).

Replaces the former whole-range in-memory `artifacts_by_month` dict. The build
scans the raw root once, classifying each artifact (in-scope / out-of-window /
unscoped / missing-root) and inserting in-scope artifacts into a SQLite spool
keyed by (family, month). Processing then pulls one month at a time via
`SELECT ... WHERE month=?`, so peak RAM for the inventory is independent of the
total number of months.

Lines (lineage) already stream to deterministic JSONL.gz shards and never
accumulate in RAM; this module only replaces the *artifact path* ledger.
"""

import os
import sqlite3
from pathlib import Path


class ArtifactInventory:
    """SQLite-backed per-month artifact spool.

    Columns:
      family   TEXT   source family key
      month    TEXT   'YYYY-MM' partition
      rel      TEXT   raw-root-relative artifact path
      repo_rel TEXT   repo-root-relative (or raw-rel fallback)
      path     TEXT   absolute artifact path
      cycle    TEXT   embedded cycle iso (from filename)
    """

    def __init__(self, db_path):
        self.db_path = str(db_path)
        self._conn = None

    def open(self):
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS artifacts ("
            "family TEXT NOT NULL, month TEXT NOT NULL, rel TEXT NOT NULL,"
            "repo_rel TEXT, path TEXT NOT NULL, cycle TEXT, "
            "PRIMARY KEY (family, rel))")
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_art_month ON artifacts(month)")
        self._conn.commit()
        return self

    def add(self, family, month, rel, repo_rel, path, cycle):
        self._conn.execute(
            "INSERT OR REPLACE INTO artifacts"
            " (family, month, rel, repo_rel, path, cycle)"
            " VALUES (?,?,?,?,?,?)",
            (family, month, rel, repo_rel, str(path), cycle))

    def months(self):
        rows = self._conn.execute(
            "SELECT DISTINCT month FROM artifacts ORDER BY month").fetchall()
        return [r[0] for r in rows]

    def artifacts_for_month(self, month):
        """Yield (family, rel, repo_rel, path, cycle) for one month in
        deterministic (family, rel) order."""
        rows = self._conn.execute(
            "SELECT family, rel, repo_rel, path, cycle FROM artifacts"
            " WHERE month=? ORDER BY family, rel", (month,))
        for fam, rel, repo_rel, path, cycle in rows:
            yield fam, rel, repo_rel, Path(path), cycle

    def families_present(self, month):
        rows = self._conn.execute(
            "SELECT DISTINCT family FROM artifacts WHERE month=?"
            " ORDER BY family", (month,))
        return [r[0] for r in rows]

    def count_months(self):
        return self._conn.execute(
            "SELECT COUNT(DISTINCT month) FROM artifacts").fetchone()[0]

    def total_rows(self):
        return self._conn.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0]

    def commit(self):
        if self._conn:
            self._conn.commit()

    def close(self):
        if self._conn:
            self._conn.commit()
            self._conn.close()
            self._conn = None

    def delete(self):
        self.close()
        try:
            os.unlink(self.db_path)
        except OSError:
            pass
