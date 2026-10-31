from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from top_anime_openings.ffprobe import probe_media
from top_anime_openings.lockfile import (
    Highlight,
    Lockfile,
    ResolvedEntry,
    ResolvedOpening,
    read_lockfile,
    write_lockfile,
)
from top_anime_openings.models import OutputConfig
from top_anime_openings.pipeline import render_lockfile


def _make_synthetic_media(path: Path, duration: float, frequency: int) -> None:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size=320x240:rate=30:duration={duration}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={frequency}:duration={duration}",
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
def test_render_lockfile_with_manual_highlight(tmp_path: Path) -> None:
    source = tmp_path / "source.mp4"
    _make_synthetic_media(source, duration=2.0, frequency=220)

    lock_path = tmp_path / "top.lock.json"
    lockfile = Lockfile(
        entries=[
            ResolvedEntry(
                rank=1,
                title="Test Opening",
                anime="Test Anime",
                resolved=ResolvedOpening(
                    video_id=1,
                    video_basename="test-op1.webm",
                    video_link="https://v.animethemes.moe/test-op1.webm",
                    local_video_path=str(source),
                ),
                highlight=Highlight(
                    start=0.0,
                    duration=1.0,
                    method="manual",
                    confidence=1.0,
                    warnings=[],
                ),
            )
        ]
    )
    write_lockfile(lockfile, lock_path)

    output = tmp_path / "result.mp4"
    report = render_lockfile(
        lock_path,
        output,
        output_config=OutputConfig(
            width=320,
            height=240,
            fps=30,
            preset="ultrafast",
            crf=28,
            audio_bitrate="128k",
            intro_seconds=1.0,
            overlay_show_anime=True,
        ),
    )

    assert output.exists()
    assert report.entries_total == 1
    assert report.entries_rendered == 1
    assert report.duration_expected == pytest.approx(2.0, abs=0.3)

    info = probe_media(output)
    assert info.has_video is True
    assert info.has_audio is True
    assert info.width == 320
    assert info.height == 240
    assert info.duration is not None
    assert 1.7 < info.duration < 2.4

    segment_clip = report.clips[1]
    assert segment_clip.kind == "segment"
    assert segment_clip.start == 0.0
    assert segment_clip.highlight_method == "manual"


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="ffmpeg and ffprobe are required for this integration test",
)
def test_render_lockfile_auto_detects_short_highlight(tmp_path: Path) -> None:
    source = tmp_path / "short.mp4"
    _make_synthetic_media(source, duration=1.0, frequency=330)

    lock_path = tmp_path / "short.lock.json"
    lockfile = Lockfile(
        entries=[
            ResolvedEntry(
                rank=1,
                title="Short Opening",
                anime="Test Anime",
                resolved=ResolvedOpening(
                    video_id=2,
                    video_basename="short-op1.webm",
                    video_link="https://v.animethemes.moe/short-op1.webm",
                    local_video_path=str(source),
                ),
            )
        ]
    )
    write_lockfile(lockfile, lock_path)

    output = tmp_path / "short-result.mp4"
    render_lockfile(
        lock_path,
        output,
        excerpt_seconds=15.0,
        output_config=OutputConfig(
            width=320,
            height=240,
            fps=30,
            preset="ultrafast",
            crf=28,
            audio_bitrate="128k",
            intro_seconds=1.0,
            overlay_show_anime=True,
        ),
    )

    updated = read_lockfile(lock_path)
    assert updated.entries[0].highlight is not None
    assert updated.entries[0].highlight.method == "full_source"
    assert updated.entries[0].highlight.duration == pytest.approx(1.0, abs=0.1)
