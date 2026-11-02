from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from top_anime_openings.cli import app
from top_anime_openings.lockfile import (
    Lockfile,
    ResolvedEntry,
    ResolvedOpening,
    write_lockfile,
)
from top_anime_openings.summary import summarize_lockfile

runner = CliRunner()


def _lockfile() -> Lockfile:
    return Lockfile(
        entries=[
            ResolvedEntry(
                rank=1,
                title="Good",
                anime="Test Anime",
                resolved=ResolvedOpening(
                    video_id=1,
                    video_basename="Test-OP1.webm",
                    video_link="https://v.animethemes.moe/Test-OP1.webm",
                    song_title="Good",
                    anime_title="Test Anime",
                    theme_type="OP",
                    score=0.91,
                ),
            ),
            ResolvedEntry(
                rank=2,
                title="Bad",
                anime="Missing Anime",
                error="No candidates found.",
            ),
        ]
    )


def test_summarize_lockfile_counts_ok_and_fail() -> None:
    rows, resolved_count, total = summarize_lockfile(_lockfile())

    assert total == 2
    assert resolved_count == 1
    assert rows[0].status == "OK"
    assert "Test-OP1.webm" in rows[0].detail
    assert rows[1].status == "FAIL"
    assert rows[1].detail == "No candidates found."


def test_summary_command_prints_rows(tmp_path: Path) -> None:
    path = tmp_path / "top.lock.json"
    write_lockfile(_lockfile(), path)

    result = runner.invoke(app, ["summary", str(path)])

    assert result.exit_code == 0
    assert "OK" in result.output
    assert "FAIL" in result.output
    assert "resolved 1/2" in result.output


def test_summary_command_fail_on_error(tmp_path: Path) -> None:
    path = tmp_path / "top.lock.json"
    write_lockfile(_lockfile(), path)

    result = runner.invoke(app, ["summary", str(path), "--fail-on-error"])

    assert result.exit_code == 1
    assert "resolved 1/2" in result.output


def test_summary_missing_lockfile(tmp_path: Path) -> None:
    path = tmp_path / "missing.lock.json"

    result = runner.invoke(app, ["summary", str(path)])

    assert result.exit_code == 2
    assert "MISSING" in result.output
