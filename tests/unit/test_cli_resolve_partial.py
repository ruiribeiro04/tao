from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from top_anime_openings.cli import app
from top_anime_openings.lockfile import ResolvedEntry, ResolvedOpening, read_lockfile

runner = CliRunner()


class DummyClient:
    def close(self) -> None:
        return None


def _fake_resolve_entry(entry, client, **kwargs):
    if entry.title == "Good":
        return ResolvedEntry(
            rank=entry.rank,
            title=entry.title,
            anime=entry.anime,
            resolved=ResolvedOpening(
                video_id=1,
                video_basename="Test-OP1.webm",
                video_link="https://v.animethemes.moe/Test-OP1.webm",
                song_title="Good",
                anime_title="Test Anime",
                theme_type="OP",
                score=0.91,
            ),
        )

    return ResolvedEntry(
        rank=entry.rank,
        title=entry.title,
        anime=entry.anime,
        error="No candidates found.",
    )


def test_resolve_strict_fails_on_partial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "list.txt"
    path.write_text("1. Bad\n2. Good\n", encoding="utf-8")

    monkeypatch.setattr(
        "top_anime_openings.cli.AnimeThemesClient",
        lambda **_kwargs: DummyClient(),
    )
    monkeypatch.setattr(
        "top_anime_openings.cli.resolve_entry",
        _fake_resolve_entry,
    )

    result = runner.invoke(
        app,
        [
            "resolve",
            str(path),
            "--accept-animethemes-terms",
            "-o",
            str(tmp_path / "out.lock.json"),
        ],
    )

    assert result.exit_code == 3
    assert "resolved 1/2" in result.output


def test_resolve_allow_partial_succeeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "list.txt"
    path.write_text("1. Bad\n2. Good\n", encoding="utf-8")
    lock_path = tmp_path / "out.lock.json"

    monkeypatch.setattr(
        "top_anime_openings.cli.AnimeThemesClient",
        lambda **_kwargs: DummyClient(),
    )
    monkeypatch.setattr(
        "top_anime_openings.cli.resolve_entry",
        _fake_resolve_entry,
    )

    result = runner.invoke(
        app,
        [
            "resolve",
            str(path),
            "--accept-animethemes-terms",
            "--allow-partial",
            "-o",
            str(lock_path),
        ],
    )

    assert result.exit_code == 0
    assert "resolved 1/2" in result.output

    lockfile = read_lockfile(lock_path)
    assert lockfile.entries[0].error == "No candidates found."
    assert lockfile.entries[1].resolved is not None
    assert lockfile.entries[1].resolved.video_basename == "Test-OP1.webm"


def test_resolve_allow_partial_still_fails_when_none_resolve(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "list.txt"
    path.write_text("1. Bad\n2. Worse\n", encoding="utf-8")

    monkeypatch.setattr(
        "top_anime_openings.cli.AnimeThemesClient",
        lambda **_kwargs: DummyClient(),
    )
    monkeypatch.setattr(
        "top_anime_openings.cli.resolve_entry",
        _fake_resolve_entry,
    )

    result = runner.invoke(
        app,
        [
            "resolve",
            str(path),
            "--accept-animethemes-terms",
            "--allow-partial",
            "-o",
            str(tmp_path / "out.lock.json"),
        ],
    )

    assert result.exit_code == 3
    assert "resolved 0/2" in result.output
