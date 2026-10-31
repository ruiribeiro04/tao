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
def test_render_lockfile_crossfade_reduces_duration(tmp_path: Path) -> None:
    source_one = tmp_path / "source-one.mp4"
    source_two = tmp_path / "source-two.mp4"

    _make_synthetic_media(source_one, 2.0, 220)
    _make_synthetic_media(source_two, 2.0, 330)

    lock_path = tmp_path / "top.lock.json"
    lockfile = Lockfile(
        entries=[
            ResolvedEntry(
                rank=1,
                title="One",
                anime="Alpha",
                resolved=ResolvedOpening(
                    video_id=1,
                    video_basename="one-op1.webm",
                    video_link="https://v.animethemes.moe/one-op1.webm",
                    local_video_path=str(source_one),
                ),
                highlight=Highlight(
                    start=0.0,
                    duration=2.0,
                    method="manual",
                    confidence=1.0,
                    warnings=[],
                ),
            ),
            ResolvedEntry(
                rank=2,
                title="Two",
                anime="Beta",
                resolved=ResolvedOpening(
                    video_id=2,
                    video_basename="two-op1.webm",
                    video_link="https://v.animethemes.moe/two-op1.webm",
                    local_video_path=str(source_two),
                ),
                highlight=Highlight(
                    start=0.0,
                    duration=2.0,
                    method="manual",
                    confidence=1.0,
                    warnings=[],
                ),
            ),
        ]
    )
    write_lockfile(lockfile, lock_path)

    output = tmp_path / "crossfade.mp4"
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
            transition_mode="crossfade",
            transition_duration=0.5,
        ),
    )

    assert output.exists()
    assert report.entries_total == 2
    assert report.entries_rendered == 2

    # intro 1s + two 2s segments - two 0.5s crossfades = 4s expected.
    assert report.duration_expected == pytest.approx(4.0, abs=0.05)

    info = probe_media(output)
    assert info.has_video is True
    assert info.has_audio is True
    assert info.width == 320
    assert info.height == 240
    assert info.duration is not None
    assert 3.6 < info.duration < 4.4

    segment_clips = [clip for clip in report.clips if clip.kind == "segment"]
    assert len(segment_clips) == 2
    assert all(clip.highlight_method == "manual" for clip in segment_clips)
