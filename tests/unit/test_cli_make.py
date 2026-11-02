from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from top_anime_openings.cli import app

runner = CliRunner()


def test_make_requires_terms(tmp_path: Path) -> None:
    path = tmp_path / "list.txt"
    path.write_text("1. Test\n", encoding="utf-8")

    result = runner.invoke(app, ["make", str(path)])

    assert result.exit_code == 3
    assert "TERMS" in result.output


def test_make_missing_file_with_terms(tmp_path: Path) -> None:
    path = tmp_path / "missing.txt"

    result = runner.invoke(
        app,
        ["make", str(path), "--accept-animethemes-terms"],
    )

    assert result.exit_code == 2
    assert "MISSING" in result.output
