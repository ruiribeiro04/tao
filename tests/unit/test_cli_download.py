from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from top_anime_openings.cli import app

runner = CliRunner()


def test_download_requires_terms(tmp_path: Path) -> None:
    path = tmp_path / "x.lock.json"

    result = runner.invoke(app, ["download", str(path)])

    assert result.exit_code == 3
    assert "TERMS" in result.output


def test_download_missing_file_with_terms(tmp_path: Path) -> None:
    path = tmp_path / "missing.lock.json"

    result = runner.invoke(
        app,
        ["download", str(path), "--accept-animethemes-terms"],
    )

    assert result.exit_code == 2
    assert "MISSING" in result.output


def test_download_invalid_lockfile_with_terms(tmp_path: Path) -> None:
    path = tmp_path / "bad.lock.json"
    path.write_text("{", encoding="utf-8")

    result = runner.invoke(
        app,
        ["download", str(path), "--accept-animethemes-terms"],
    )

    assert result.exit_code == 2
    assert "INVALID" in result.output
