"""Probe GEFS archive generations and print decoded TMP:2m grid metadata."""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

import numpy as np
import requests
import xarray as xr


SAMPLES = {
    "legacy_flat": (
        "https://noaa-gefs-pds.s3.amazonaws.com/"
        "gefs.20180101/00/gep01.t00z.pgrb2af024"
    ),
    "legacy_folder": (
        "https://noaa-gefs-pds.s3.amazonaws.com/"
        "gefs.20190101/00/pgrb2a/gep01.t00z.pgrb2af24"
    ),
    "gefs_v12": (
        "https://noaa-gefs-pds.s3.amazonaws.com/"
        "gefs.20250101/00/atmos/pgrb2ap5/"
        "gep01.t00z.pgrb2a.0p50.f024"
    ),
}


def tmp2m_range(index_text: str, total_length: int) -> tuple[int, int]:
    lines = [line for line in index_text.splitlines() if line]
    offsets = [int(line.split(":")[1]) for line in lines]
    matches: list[tuple[int, int]] = []
    for position, line in enumerate(lines):
        fields = line.split(":")
        if (
            len(fields) >= 5
            and fields[3] == "TMP"
            and fields[4] == "2 m above ground"
        ):
            end = (
                offsets[position + 1] - 1
                if position + 1 < len(offsets)
                else total_length - 1
            )
            matches.append((offsets[position], end))
    if len(matches) != 1:
        raise ValueError(f"expected one TMP:2m entry, found {len(matches)}")
    return matches[0]


def probe(label: str, url: str) -> dict:
    with requests.Session() as session:
        index = session.get(f"{url}.idx", timeout=60)
        index.raise_for_status()
        head = session.head(url, timeout=60)
        head.raise_for_status()
        start, end = tmp2m_range(index.text, int(head.headers["Content-Length"]))
        response = session.get(
            url,
            headers={
                "Range": f"bytes={start}-{end}",
                "If-Match": str(head.headers["ETag"]),
                "Accept-Encoding": "identity",
            },
            timeout=90,
        )
        if response.status_code != 206:
            raise ValueError(f"range request returned {response.status_code}")
    with tempfile.TemporaryDirectory(prefix="gefs_grid_probe_") as temp_dir:
        path = Path(temp_dir) / "tmp2m.grib2"
        path.write_bytes(response.content)
        dataset = xr.open_dataset(
            path, engine="cfgrib", backend_kwargs={"indexpath": ""}
        )
        try:
            variable = next(iter(dataset.data_vars))
            values = np.asarray(dataset[variable].values).squeeze()
            latitudes = np.asarray(dataset["latitude"].values)
            longitudes = np.asarray(dataset["longitude"].values)
            return {
                "archive_generation": label,
                "source_url": url,
                "source_etag": str(head.headers["ETag"]),
                "source_last_modified": str(
                    head.headers["Last-Modified"]
                ),
                "source_byte_range": f"{start}-{end}",
                "source_range_sha256": hashlib.sha256(
                    response.content
                ).hexdigest(),
                "variable": variable,
                "values_shape": list(values.shape),
                "latitude_shape": list(latitudes.shape),
                "longitude_shape": list(longitudes.shape),
                "latitude_min": float(np.nanmin(latitudes)),
                "latitude_max": float(np.nanmax(latitudes)),
                "longitude_min": float(np.nanmin(longitudes)),
                "longitude_max": float(np.nanmax(longitudes)),
                "latitude_first_values": [
                    float(value)
                    for value in latitudes.reshape(-1)[:4]
                ],
                "longitude_first_values": [
                    float(value)
                    for value in longitudes.reshape(-1)[:4]
                ],
            }
        finally:
            dataset.close()


def main() -> int:
    print(
        json.dumps(
            [probe(label, url) for label, url in SAMPLES.items()],
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
