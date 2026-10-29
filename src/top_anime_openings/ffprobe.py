from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from pydantic import BaseModel


class FFprobeError(RuntimeError):
    """Raised when ffprobe cannot inspect a media file."""


class MediaInfo(BaseModel):
    path: Path
    duration: float | None = None
    has_video: bool = False
    has_audio: bool = False
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    sample_rate: int | None = None
    channels: int | None = None


def _to_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None

    if isinstance(value, (int, float)):
        try:
            return float(value)
        except (OverflowError, ValueError):
            return None

    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None

    return None


def _to_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None

    if isinstance(value, int):
        return value

    if isinstance(value, float):
        try:
            return int(value)
        except (ValueError, OverflowError):
            return None

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None

        try:
            return int(text)
        except ValueError:
            try:
                return int(float(text))
            except (ValueError, OverflowError):
                return None

    return None


def _to_str(value: object) -> str | None:
    if value is None:
        return None
    return str(value)


def _parse_fps(value: object) -> float | None:
    if isinstance(value, bool):
        return None

    if isinstance(value, (int, float)):
        number = _to_float(value)
        return number if number is not None and number > 0 else None

    if not isinstance(value, str):
        return None

    text = value.strip()
    if not text or text == "0/0":
        return None

    if "/" in text:
        numerator, denominator = text.split("/", 1)
        num = _to_float(numerator)
        den = _to_float(denominator)

        if num is None or den is None or den == 0:
            return None

        fps = num / den
        return fps if fps > 0 else None

    number = _to_float(text)
    return number if number is not None and number > 0 else None


def parse_ffprobe_data(data: dict[str, Any], path: Path) -> MediaInfo:
    streams_raw = data.get("streams")
    streams: list[Any] = streams_raw if isinstance(streams_raw, list) else []

    format_raw = data.get("format")
    fmt: dict[str, Any] = format_raw if isinstance(format_raw, dict) else {}

    duration = _to_float(fmt.get("duration"))

    video = next(
        (
            stream
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == "video"
        ),
        None,
    )
    audio = next(
        (
            stream
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == "audio"
        ),
        None,
    )

    if duration is None:
        for stream in (video, audio):
            if isinstance(stream, dict):
                duration = _to_float(stream.get("duration"))
                if duration is not None:
                    break

    fps: float | None = None
    if isinstance(video, dict):
        fps = _parse_fps(video.get("avg_frame_rate")) or _parse_fps(video.get("r_frame_rate"))

    width: int | None = None
    height: int | None = None
    video_codec: str | None = None
    if isinstance(video, dict):
        width = _to_int(video.get("width"))
        height = _to_int(video.get("height"))
        video_codec = _to_str(video.get("codec_name"))

    sample_rate: int | None = None
    channels: int | None = None
    audio_codec: str | None = None
    if isinstance(audio, dict):
        sample_rate = _to_int(audio.get("sample_rate"))
        channels = _to_int(audio.get("channels"))
        audio_codec = _to_str(audio.get("codec_name"))

    return MediaInfo(
        path=path,
        duration=duration,
        has_video=video is not None,
        has_audio=audio is not None,
        width=width,
        height=height,
        fps=fps,
        video_codec=video_codec,
        audio_codec=audio_codec,
        sample_rate=sample_rate,
        channels=channels,
    )


def probe_media(path: Path) -> MediaInfo:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except FileNotFoundError as exc:
        raise FFprobeError("ffprobe not found in PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise FFprobeError(f"ffprobe timed out for {path}") from exc

    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"ffprobe exited with code {proc.returncode}"
        raise FFprobeError(f"ffprobe failed for {path}: {detail}")

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise FFprobeError(f"ffprobe returned invalid JSON for {path}") from exc

    if not isinstance(data, dict):
        raise FFprobeError(f"ffprobe returned unexpected top-level JSON for {path}")

    return parse_ffprobe_data(data, path)
