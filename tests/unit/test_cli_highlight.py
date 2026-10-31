from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from top_anime_openings.cli import app
from top_anime_openings.lockfile import (
    Lockfile,
    ResolvedEntry,
    ResolvedOpening,
    read_lockfile,
    write_lockfile,
)

runner = CliRunner()


def _write_lockfile(path: Path) -> None:
    lockfile = Lockfile(
        entries=[
            ResolvedEntry(
                rank=1,
                title="Gurenge",
                anime="Demon Slayer: Kimetsu no Yaiba",
                resolved=ResolvedOpening(
                    video_id=10628,
                    video_basename="KimetsuNoYaiba-OP1-NCBD1080.webm",
                    video_link="https://v.animethemes.moe/KimetsuNoYaiba-OP1-NCBD1080.webm",
                    local_video_path="/tmp/does-not-need-to-exist.webm",
                ),
            )
        ]
    )
    write_lockfile(lockfile, path)


def test_highlight_set_updates_lockfile(tmp_path: Path) -> None:
    path = tmp_path / "top.lock.json"
    _write_lockfile(path)

    result = runner.invoke(
        app,
        [
            "highlight",
            "set",
            str(path),
            "--rank",
            "1",
            "--start",
            "24.5",
            "--duration",
            "15",
        ],
    )

    assert result.exit_code == 0

    lockfile = read_lockfile(path)
    assert lockfile.entries[0].highlight is not None
    assert lockfile.entries[0].highlight.method == "manual"
    assert lockfile.entries[0].highlight.start == 24.5
    assert lockfile.entries[0].highlight.duration == 15.0


def test_highlight_set_missing_lockfile(tmp_path: Path) -> None:
    path = tmp_path / "missing.lock.json"

    result = runner.invoke(
        app,
        [
            "highlight",
            "set",
            str(path),
            "--rank",
            "1",
            "--start",
            "1",
        ],
    )

    assert result.exit_code == 2
    assert "MISSING" in result.output


def test_highlight_set_missing_rank(tmp_path: Path) -> None:
    path = tmp_path / "top.lock.json"
    _write_lockfile(path)

    result = runner.invoke(
        app,
        [
            "highlight",
            "set",
            str(path),
            "--rank",
            "99",
            "--start",
            "1",
        ],
    )

    assert result.exit_code == 2
    assert "MISSING" in result.output
