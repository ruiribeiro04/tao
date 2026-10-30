from __future__ import annotations

import json
import mimetypes
import os
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from filelock import FileLock
from platformdirs import user_cache_path
from pydantic import BaseModel, ConfigDict

from top_anime_openings import __version__
from top_anime_openings.errors import DownloadError, MediaValidationError
from top_anime_openings.ffprobe import FFprobeError, MediaInfo, probe_media
from top_anime_openings.lockfile import read_lockfile, write_lockfile

DEFAULT_USER_AGENT = f"tao/{__version__} (+https://github.com/vde-maga/tao)"
ALLOWED_HOSTS = frozenset({"v.animethemes.moe", "a.animethemes.moe"})
ALLOWED_SCHEMES = frozenset({"https"})
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
CHUNK_SIZE = 65536
VALIDATION_RANGE = "bytes=0-1023"

DownloadKind = Literal["video", "audio"]


class DownloadTarget(BaseModel):
    model_config = ConfigDict(extra="ignore")

    provider: str
    kind: DownloadKind
    media_id: int
    basename: str
    url: str
    size: int | None = None
    mimetype: str | None = None


class DownloadResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    target: DownloadTarget
    path: Path
    size: int
    mimetype: str | None = None
    from_cache: bool
    etag: str | None = None
    last_modified: str | None = None
    downloaded_at: datetime | None = None


def default_media_cache_root(cache_dir: Path | None = None) -> Path:
    if cache_dir is not None:
        return cache_dir.expanduser() / "media"
    return user_cache_path("tao", appauthor=False) / "media"


def _opt_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _clean_mimetype(value: str | None) -> str | None:
    if not value:
        return None
    return value.split(";", 1)[0].strip().lower()


def _ensure_mimetype(target: DownloadTarget, remote_mimetype: str | None) -> str:
    remote = _clean_mimetype(remote_mimetype)
    declared = _clean_mimetype(target.mimetype)
    allowed = "video/" if target.kind == "video" else "audio/"

    if remote is not None:
        if remote.startswith(allowed):
            return remote
        raise MediaValidationError(
            f"unexpected mimetype for {target.kind} {target.media_id}: {remote}"
        )

    if declared is not None and declared.startswith(allowed):
        return declared

    raise MediaValidationError(
        f"unexpected mimetype for {target.kind} {target.media_id}: {declared or 'unknown'}"
    )


def _parse_url(url: str) -> httpx.URL:
    try:
        parsed = httpx.URL(url)
    except Exception as exc:
        raise DownloadError(f"invalid URL: {url}") from exc

    if parsed.scheme not in ALLOWED_SCHEMES:
        raise DownloadError(f"only https URLs are allowed: {url}")

    host = parsed.host or ""
    if host not in ALLOWED_HOSTS:
        raise DownloadError(f"host not allowed: {host}")

    return parsed


def _parse_total_size(
    content_range: str | None,
    content_length: str | None,
    status_code: int,
) -> int | None:
    if content_range:
        match = re.search(r"/(\d+)\s*$", content_range)
        if match:
            return int(match.group(1))

    if status_code == 200 and content_length and content_length.isdigit():
        return int(content_length)

    return None


def _safe_extension(basename: str, mimetype: str | None, kind: DownloadKind) -> str:
    suffix = Path(basename).suffix.lower()
    if suffix and 1 < len(suffix) <= 6 and suffix[1:].isascii() and suffix[1:].isalnum():
        return suffix

    guessed = mimetypes.guess_extension(mimetype or "")
    if guessed:
        return guessed.lower()

    return ".webm" if kind == "video" else ".ogg"


def _metadata_path(directory: Path) -> Path:
    return directory / "metadata.json"


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    return data if isinstance(data, dict) else None


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, sort_keys=True, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _cached_result(target: DownloadTarget, directory: Path, force: bool) -> DownloadResult | None:
    if force:
        return None

    metadata = _read_json(_metadata_path(directory))
    if metadata is None:
        return None

    if metadata.get("url") != target.url:
        return None

    if metadata.get("kind") != target.kind:
        return None

    if metadata.get("media_id") != target.media_id:
        return None

    local_name = _opt_str(metadata.get("local_path"))
    if local_name is None:
        return None

    path = directory / local_name
    if not path.is_file():
        return None

    size = path.stat().st_size
    if target.size is not None and size != target.size:
        return None

    return DownloadResult(
        target=target,
        path=path,
        size=size,
        mimetype=_opt_str(metadata.get("mimetype")) or target.mimetype,
        from_cache=True,
        etag=_opt_str(metadata.get("etag")),
        last_modified=_opt_str(metadata.get("last_modified")),
        downloaded_at=None,
    )


def _validate_remote(
    client: httpx.Client,
    target: DownloadTarget,
    user_agent: str,
) -> dict[str, Any]:
    _parse_url(target.url)

    headers = {
        "Range": VALIDATION_RANGE,
        "User-Agent": user_agent,
    }

    with client.stream("GET", target.url, headers=headers) as response:
        if response.status_code in REDIRECT_STATUSES:
            raise DownloadError(f"redirects are not allowed: {target.url}")

        if response.status_code not in (200, 206):
            raise DownloadError(f"validation failed for {target.url}: HTTP {response.status_code}")

        mimetype = _ensure_mimetype(target, response.headers.get("content-type"))

        for _ in response.iter_bytes(chunk_size=1024):
            break

        total_size = _parse_total_size(
            response.headers.get("content-range"),
            response.headers.get("content-length"),
            response.status_code,
        )

        return {
            "mimetype": mimetype,
            "etag": response.headers.get("etag"),
            "last_modified": response.headers.get("last-modified"),
            "accept_ranges": response.headers.get("accept-ranges"),
            "total_size": total_size,
        }


def _verify_media_info(target: DownloadTarget, info: MediaInfo) -> None:
    if info.duration is None or info.duration <= 0:
        raise MediaValidationError(f"media has invalid duration: {target.url}")

    if target.kind == "video" and not info.has_video:
        raise MediaValidationError(f"video media has no video stream: {target.url}")

    if target.kind == "audio" and not info.has_audio:
        raise MediaValidationError(f"audio media has no audio stream: {target.url}")


def download_target(
    target: DownloadTarget,
    cache_root: Path,
    *,
    client: httpx.Client | None = None,
    force: bool = False,
    verify_media: bool = True,
    max_attempts: int = 3,
    sleeper: Callable[[float], None] = time.sleep,
    user_agent: str = DEFAULT_USER_AGENT,
) -> DownloadResult:
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")

    _parse_url(target.url)

    directory = cache_root / target.provider / target.kind / str(target.media_id)
    directory.mkdir(parents=True, exist_ok=True)

    lock = FileLock(str(directory / ".download.lock"))

    with lock:
        ext = _safe_extension(target.basename, target.mimetype, target.kind)
        final_path = directory / f"{target.kind}{ext}"
        part_path = final_path.with_name(final_path.name + ".part")

        if force:
            part_path.unlink(missing_ok=True)

        cached = _cached_result(target, directory, force=force)
        if cached is not None:
            return cached

        owns_client = client is None
        http = client or httpx.Client(
            timeout=httpx.Timeout(30.0, connect=10.0),
            headers={"User-Agent": user_agent},
        )

        try:
            last_exc: Exception | None = None

            for attempt in range(max_attempts):
                try:
                    remote = _validate_remote(http, target, user_agent)

                    accept_ranges = (_opt_str(remote.get("accept_ranges")) or "").lower()
                    supports_resume = accept_ranges == "bytes"

                    raw_total = remote.get("total_size")
                    expected_size = raw_total if isinstance(raw_total, int) else target.size

                    existing_size = part_path.stat().st_size if part_path.exists() else 0

                    if expected_size is not None and existing_size >= expected_size:
                        part_path.unlink(missing_ok=True)
                        existing_size = 0

                    headers = {"User-Agent": user_agent}
                    resume = False

                    if supports_resume:
                        if existing_size > 0:
                            headers["Range"] = f"bytes={existing_size}-"
                            resume = True
                        else:
                            headers["Range"] = "bytes=0-"

                    with http.stream("GET", target.url, headers=headers) as response:
                        if response.status_code in REDIRECT_STATUSES:
                            raise DownloadError(f"redirects are not allowed: {target.url}")

                        if response.status_code not in (200, 206):
                            raise DownloadError(
                                f"download failed for {target.url}: HTTP {response.status_code}"
                            )

                        mimetype = _ensure_mimetype(
                            target,
                            response.headers.get("content-type"),
                        )

                        mode = "ab" if resume and response.status_code == 206 else "wb"

                        with part_path.open(mode) as f:
                            for chunk in response.iter_bytes(chunk_size=CHUNK_SIZE):
                                f.write(chunk)

                    final_size = part_path.stat().st_size

                    if expected_size is not None and final_size != expected_size:
                        raise DownloadError(
                            f"size mismatch for {target.url}: "
                            f"expected {expected_size}, got {final_size}"
                        )

                    os.replace(part_path, final_path)

                    if verify_media:
                        try:
                            info = probe_media(final_path)
                            _verify_media_info(target, info)
                            (directory / "probe.json").write_text(
                                info.model_dump_json(indent=2),
                                encoding="utf-8",
                            )
                        except Exception:
                            final_path.unlink(missing_ok=True)
                            raise

                    downloaded_at = datetime.now(UTC)

                    metadata = {
                        "provider": target.provider,
                        "kind": target.kind,
                        "media_id": target.media_id,
                        "basename": target.basename,
                        "url": target.url,
                        "size": final_size,
                        "mimetype": mimetype,
                        "etag": _opt_str(remote.get("etag")),
                        "last_modified": _opt_str(remote.get("last_modified")),
                        "downloaded_at": downloaded_at.isoformat(),
                        "local_path": final_path.name,
                        "verified": verify_media,
                    }

                    _write_json(_metadata_path(directory), metadata)

                    return DownloadResult(
                        target=target,
                        path=final_path,
                        size=final_size,
                        mimetype=mimetype,
                        from_cache=False,
                        etag=_opt_str(remote.get("etag")),
                        last_modified=_opt_str(remote.get("last_modified")),
                        downloaded_at=downloaded_at,
                    )

                except (
                    httpx.HTTPError,
                    DownloadError,
                    MediaValidationError,
                    FFprobeError,
                    OSError,
                ) as exc:
                    last_exc = exc

                    if isinstance(exc, DownloadError) and "size mismatch" in str(exc):
                        part_path.unlink(missing_ok=True)

                    if attempt + 1 < max_attempts:
                        sleeper(float(2**attempt) * 0.5)
                        continue

            if last_exc is not None:
                raise last_exc

            raise DownloadError("download failed")

        finally:
            if owns_client:
                http.close()


def download_lockfile(
    lockfile_path: Path,
    *,
    cache_dir: Path | None = None,
    include_audio: bool = False,
    force: bool = False,
    verify_media: bool = True,
    client: httpx.Client | None = None,
    sleeper: Callable[[float], None] = time.sleep,
) -> list[DownloadResult]:
    lockfile = read_lockfile(lockfile_path)
    root = default_media_cache_root(cache_dir)

    results: list[DownloadResult] = []

    owns_client = client is None
    http = client or httpx.Client(
        timeout=httpx.Timeout(30.0, connect=10.0),
        headers={"User-Agent": DEFAULT_USER_AGENT},
    )

    try:
        for entry in lockfile.entries:
            resolved = entry.resolved
            if resolved is None:
                continue

            video_target = DownloadTarget(
                provider=resolved.provider,
                kind="video",
                media_id=resolved.video_id,
                basename=resolved.video_basename,
                url=resolved.video_link,
                size=resolved.video_size,
                mimetype=resolved.video_mimetype,
            )

            video_result = download_target(
                video_target,
                root,
                client=http,
                force=force,
                verify_media=verify_media,
                sleeper=sleeper,
            )

            resolved.local_video_path = str(video_result.path)
            resolved.video_size = video_result.size
            if video_result.mimetype:
                resolved.video_mimetype = video_result.mimetype
            results.append(video_result)

            if include_audio and resolved.audio_link is not None:
                audio_media_id = (
                    resolved.audio_id if resolved.audio_id is not None else resolved.video_id
                )

                audio_target = DownloadTarget(
                    provider=resolved.provider,
                    kind="audio",
                    media_id=audio_media_id,
                    basename=resolved.audio_basename or f"audio-{audio_media_id}",
                    url=resolved.audio_link,
                    size=resolved.audio_size,
                    mimetype=resolved.audio_mimetype,
                )

                audio_result = download_target(
                    audio_target,
                    root,
                    client=http,
                    force=force,
                    verify_media=verify_media,
                    sleeper=sleeper,
                )

                resolved.local_audio_path = str(audio_result.path)
                resolved.audio_size = audio_result.size
                if audio_result.mimetype:
                    resolved.audio_mimetype = audio_result.mimetype
                results.append(audio_result)

        write_lockfile(lockfile, lockfile_path)

    finally:
        if owns_client:
            http.close()

    return results
