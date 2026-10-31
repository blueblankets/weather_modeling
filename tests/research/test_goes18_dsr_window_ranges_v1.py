from __future__ import annotations

import unittest

from scripts.research.audit_goes18_dsr_window_ranges_v1 import (
    HTTPRangeFile,
    RangeReadError,
)


class FakeResponse:
    def __init__(self, status: int, headers: dict[str, str], body: bytes = b"") -> None:
        self.status = status
        self.headers = headers
        self.body = body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            return self.body
        return self.body[:size]


class FakeEndpoint:
    def __init__(self, *, mode: str = "ok") -> None:
        self.data = b"abcdefghij"
        self.mode = mode
        self.range_calls: list[str] = []

    def __call__(self, request, timeout=60) -> FakeResponse:
        if request.get_method() == "HEAD":
            return FakeResponse(
                200,
                {
                    "Content-Length": str(len(self.data)),
                    "ETag": '"test-etag"',
                    "Accept-Ranges": "bytes",
                },
            )
        range_value = request.get_header("Range")
        self.range_calls.append(range_value)
        start, end = (int(value) for value in range_value.removeprefix("bytes=").split("-"))
        body = self.data[start : end + 1]
        content_range = f"bytes {start}-{end}/{len(self.data)}"
        etag = '"test-etag"'
        status = 206
        if self.mode == "status":
            status = 200
        elif self.mode == "content-range":
            content_range = "bytes 0-1/10"
        elif self.mode == "etag":
            etag = '"changed-etag"'
        return FakeResponse(
            status,
            {
                "Content-Length": str(len(body)),
                "Content-Range": content_range,
                "ETag": etag,
            },
            body,
        )


class HTTPRangeFileTests(unittest.TestCase):
    def make_file(
        self, endpoint: FakeEndpoint, *, block_size: int = 4, byte_cap: int = 10
    ) -> HTTPRangeFile:
        return HTTPRangeFile(
            "https://example.test/object",
            block_size=block_size,
            byte_cap=byte_cap,
            urlopen_fn=endpoint,
        )

    def test_read_seek_and_cache(self) -> None:
        endpoint = FakeEndpoint()
        remote = self.make_file(endpoint)
        self.assertEqual(remote.read(3), b"abc")
        self.assertEqual(remote.read(3), b"def")
        remote.seek(2)
        self.assertEqual(remote.read(2), b"cd")
        self.assertEqual(endpoint.range_calls, ["bytes=0-3", "bytes=4-7"])
        self.assertEqual(remote.bytes_transferred, 8)

    def test_reads_final_partial_block_exactly(self) -> None:
        endpoint = FakeEndpoint()
        remote = self.make_file(endpoint)
        self.assertEqual(remote.read(), endpoint.data)
        self.assertEqual(
            endpoint.range_calls,
            ["bytes=0-3", "bytes=4-7", "bytes=8-9"],
        )
        self.assertEqual(remote.bytes_transferred, 10)

    def test_byte_cap_stops_before_request(self) -> None:
        endpoint = FakeEndpoint()
        remote = self.make_file(endpoint, block_size=4, byte_cap=3)
        with self.assertRaisesRegex(RangeReadError, "byte cap"):
            remote.read(1)
        self.assertEqual(endpoint.range_calls, [])
        self.assertEqual(remote.bytes_transferred, 0)

    def test_rejects_server_ignoring_range(self) -> None:
        endpoint = FakeEndpoint(mode="status")
        remote = self.make_file(endpoint)
        with self.assertRaisesRegex(RangeReadError, "HTTP 200"):
            remote.read(1)

    def test_rejects_incorrect_content_range(self) -> None:
        endpoint = FakeEndpoint(mode="content-range")
        remote = self.make_file(endpoint)
        with self.assertRaisesRegex(RangeReadError, "Content-Range"):
            remote.read(1)

    def test_rejects_etag_change(self) -> None:
        endpoint = FakeEndpoint(mode="etag")
        remote = self.make_file(endpoint)
        with self.assertRaisesRegex(RangeReadError, "ETag changed"):
            remote.read(1)


if __name__ == "__main__":
    unittest.main()
