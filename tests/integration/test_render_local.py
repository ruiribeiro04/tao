from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from top_anime_openings.ffprobe import probe_media
from top_anime_openings.models import OutputConfig, Ranking, RankingEntry
from top_anime_openings.pipeline import render_ranking


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="ffmpeg and ffprobe are required for this integration test",
)
def _make_synthetic_media(path: Path, frequency: int) -> None:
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
        f"sine=frequency={frequency}:duration=1",
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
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
        str(path),
    ]

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="ffmpeg and ffprobe are required for this integration test",
)
def test_render_local_synthetic(tmp_path: Path) -> None:
    source_one = tmp_path / "source-one.mp4"
    source_two = tmp_path / "source-two.mp4"

    _make_synthetic_media(source_one, 220)
    _make_synthetic_media(source_two, 330)

    output = OutputConfig(
        width=320,
        height=240,
        fps=30,
        preset="ultrafast",
        crf=28,
        audio_bitrate="128k",
        intro_seconds=1.0,
        overlay_show_anime=True,
    )

    ranking = Ranking(
        title="Test Ranking",
        output=output,
        entries=[
            RankingEntry(
                rank=1,
                title="One",
                anime="Alpha",
                source=str(source_one),
            ),
            RankingEntry(
                rank=2,
                title="Two {Beta}",
                anime="Bravo",
                source=str(source_two),
            ),
        ],
    )

    result = tmp_path / "result.mp4"
    report = render_ranking(ranking, result)

    assert result.exists()
    assert report.entries_total == 2
    assert report.entries_rendered == 2
    assert report.duration_expected == pytest.approx(3.0, abs=0.3)

    info = probe_media(result)

    assert info.has_video is True
    assert info.has_audio is True
    assert info.width == 320
    assert info.height == 240
    assert info.duration is not None
    assert 2.5 < info.duration < 4.0
    assert info.fps is not None
    assert 29.0 < info.fps < 31.0
    assert info.sample_rate == 48000
    assert info.channels == 2
