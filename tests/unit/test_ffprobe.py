from __future__ import annotations

from pathlib import Path

from top_anime_openings.ffprobe import _parse_fps, parse_ffprobe_data


def test_parse_fps_fraction() -> None:
    fps = _parse_fps("30000/1001")
    assert fps is not None
    assert abs(fps - 29.97002997) < 0.01


def test_parse_fps_decimal() -> None:
    fps = _parse_fps("24")
    assert fps == 24.0


def test_parse_fps_invalid() -> None:
    assert _parse_fps("0/0") is None
    assert _parse_fps("") is None
    assert _parse_fps(None) is None


def test_parse_ffprobe_data_extracts_video_and_audio() -> None:
    data = {
        "format": {
            "duration": "90.014",
        },
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "vp9",
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "24000/1001",
            },
            {
                "codec_type": "audio",
                "codec_name": "opus",
                "sample_rate": "48000",
                "channels": 2,
            },
        ],
    }

    info = parse_ffprobe_data(data, Path("dummy.webm"))

    assert info.path == Path("dummy.webm")
    assert info.duration is not None
    assert abs(info.duration - 90.014) < 0.001
    assert info.has_video is True
    assert info.has_audio is True
    assert info.width == 1920
    assert info.height == 1080
    assert info.fps is not None
    assert abs(info.fps - 23.976023976) < 0.01
    assert info.video_codec == "vp9"
    assert info.audio_codec == "opus"
    assert info.sample_rate == 48000
    assert info.channels == 2
