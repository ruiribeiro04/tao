from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from top_anime_openings.highlight import detect_highlight


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="ffmpeg and ffprobe are required for this integration test",
)
def test_detect_highlight_prefers_loud_middle_section(tmp_path: Path) -> None:
    source = tmp_path / "loud-middle.mp4"

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x240:rate=30:duration=12",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=12",
        "-filter_complex",
        "[1:a]volume='if(lt(t,4),0.05,if(gt(t,8),0.05,1))':eval=frame[a]",
        "-map",
        "0:v:0",
        "-map",
        "[a]",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "28",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-shortest",
        str(source),
    ]

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr

    highlight = detect_highlight(
        source,
        duration=12.0,
        excerpt_seconds=3.0,
    )

    assert highlight.duration == 3.0
    assert 2.0 <= highlight.start <= 6.5
    assert highlight.method == "audio_heuristic_v1"
    assert highlight.confidence >= 0.20
