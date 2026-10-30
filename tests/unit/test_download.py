from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from top_anime_openings.download import (
    DownloadResult,
    DownloadTarget,
    download_lockfile,
    download_target,
)
from top_anime_openings.errors import DownloadError, MediaValidationError
from top_anime_openings.lockfile import (
    Lockfile,
    ResolvedEntry,
    ResolvedOpening,
    read_lockfile,
    write_lockfile,
)


def _target(
    *,
    url: str = "https://v.animethemes.moe/Test-OP1.webm",
    size: int | None = 5,
    mimetype: str | None = "video/webm",
    kind: str = "video",
    media_id: int = 1,
    basename: str = "Test-OP1.webm",
) -> DownloadTarget:
    return DownloadTarget(
        provider="animethemes",
        kind=kind,  # type: ignore[arg-type]
        media_id=media_id,
        basename=basename,
        url=url,
        size=size,
        mimetype=mimetype,
    )


def test_download_target_writes_file_and_metadata(tmp_path: Path) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        range_header = request.headers.get("range")

        if range_header == "bytes=0-1023":
            return httpx.Response(
                206,
                headers={
                    "content-type": "video/webm",
                    "content-range": "bytes 0-4/5",
                    "accept-ranges": "bytes",
                    "etag": '"abc"',
                },
                content=b"12345",
            )

        if range_header == "bytes=0-":
            return httpx.Response(
                206,
                headers={
                    "content-type": "video/webm",
                    "content-range": "bytes 0-4/5",
                },
                content=b"12345",
            )

        return httpx.Response(400)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    target = _target()

    result = download_target(
        target,
        tmp_path,
        client=client,
        verify_media=False,
        max_attempts=1,
        sleeper=lambda _seconds: None,
    )

    assert result.path.read_bytes() == b"12345"
    assert result.size == 5
    assert result.from_cache is False
    assert result.etag == '"abc"'

    metadata_path = tmp_path / "animethemes" / "video" / "1" / "metadata.json"
    assert metadata_path.exists()

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert metadata["url"] == target.url
    assert metadata["size"] == 5
    assert metadata["local_path"] == "video.webm"

    assert len(requests) == 2

    requests.clear()
    cached = download_target(
        target,
        tmp_path,
        client=client,
        verify_media=False,
        max_attempts=1,
        sleeper=lambda _seconds: None,
    )

    assert cached.from_cache is True
    assert cached.path == result.path
    assert requests == []


def test_download_target_resumes_partial_file(tmp_path: Path) -> None:
    directory = tmp_path / "animethemes" / "video" / "1"
    directory.mkdir(parents=True)
    (directory / "video.webm.part").write_bytes(b"12")

    def handler(request: httpx.Request) -> httpx.Response:
        range_header = request.headers.get("range")

        if range_header == "bytes=0-1023":
            return httpx.Response(
                206,
                headers={
                    "content-type": "video/webm",
                    "content-range": "bytes 0-4/5",
                    "accept-ranges": "bytes",
                },
                content=b"12345",
            )

        if range_header == "bytes=2-":
            return httpx.Response(
                206,
                headers={
                    "content-type": "video/webm",
                    "content-range": "bytes 2-4/5",
                },
                content=b"345",
            )

        return httpx.Response(400)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = download_target(
        _target(),
        tmp_path,
        client=client,
        verify_media=False,
        max_attempts=1,
        sleeper=lambda _seconds: None,
    )

    assert result.path.read_bytes() == b"12345"
    assert not (directory / "video.webm.part").exists()


def test_download_target_detects_size_mismatch(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        range_header = request.headers.get("range")

        if range_header == "bytes=0-1023":
            return httpx.Response(
                206,
                headers={
                    "content-type": "video/webm",
                    "accept-ranges": "bytes",
                },
                content=b"12345",
            )

        if range_header == "bytes=0-":
            return httpx.Response(
                206,
                headers={"content-type": "video/webm"},
                content=b"12345",
            )

        return httpx.Response(400)

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(DownloadError, match="size mismatch"):
        download_target(
            _target(size=10),
            tmp_path,
            client=client,
            verify_media=False,
            max_attempts=1,
            sleeper=lambda _seconds: None,
        )


def test_download_target_rejects_disallowed_host(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("should not make requests for disallowed host")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(DownloadError, match="host not allowed"):
        download_target(
            _target(url="https://evil.example/Test-OP1.webm"),
            tmp_path,
            client=client,
            verify_media=False,
            max_attempts=1,
            sleeper=lambda _seconds: None,
        )


def test_download_target_rejects_bad_mimetype(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            206,
            headers={
                "content-type": "text/html",
                "content-range": "bytes 0-4/5",
                "accept-ranges": "bytes",
            },
            content=b"<html>",
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(MediaValidationError, match="unexpected mimetype"):
        download_target(
            _target(),
            tmp_path,
            client=client,
            verify_media=False,
            max_attempts=1,
            sleeper=lambda _seconds: None,
        )


def test_download_lockfile_updates_local_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_path = tmp_path / "top.lock.json"

    lockfile = Lockfile(
        entries=[
            ResolvedEntry(
                rank=1,
                title="Test",
                resolved=ResolvedOpening(
                    video_id=1,
                    video_basename="Test-OP1.webm",
                    video_link="https://v.animethemes.moe/Test-OP1.webm",
                    video_size=5,
                    video_mimetype="video/webm",
                ),
            )
        ]
    )

    write_lockfile(lockfile, lock_path)

    def fake_download_target(
        target: DownloadTarget,
        cache_root: Path,
        **kwargs: Any,
    ) -> DownloadResult:
        path = tmp_path / f"{target.kind}-{target.media_id}.webm"
        path.write_bytes(b"12345")
        return DownloadResult(
            target=target,
            path=path,
            size=5,
            mimetype="video/webm",
            from_cache=False,
        )

    monkeypatch.setattr(
        "top_anime_openings.download.download_target",
        fake_download_target,
    )

    results = download_lockfile(
        lock_path,
        cache_dir=tmp_path,
        verify_media=False,
    )

    assert len(results) == 1

    updated = read_lockfile(lock_path)
    assert updated.entries[0].resolved is not None
    assert updated.entries[0].resolved.local_video_path == str(tmp_path / "video-1.webm")
