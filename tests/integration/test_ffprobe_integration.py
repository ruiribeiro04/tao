from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from top_anime_openings.ffprobe import probe_media


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="ffmpeg and ffprobe are required for this integration test",
)
def test_probe_synthetic_media(tmp_path: Path) -> None:
    output = tmp_path / "synthetic.mp4"

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x240:rate=30:duration=1",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=1",
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-shortest",
        str(output),
    ]

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr

    info = probe_media(output)

    assert info.path == output
    assert info.has_video is True
    assert info.has_audio is True
    assert info.width == 320
    assert info.height == 240
    assert info.duration is not None
    assert 0.8 < info.duration < 1.5
    assert info.fps is not None
    assert 29.0 < info.fps < 31.0
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"
    assert info.sample_rate == 48000
    assert info.channels == 2
