from __future__ import annotations

import pytest
from pydantic import ValidationError

from top_anime_openings.text import parse_ranking_text


def test_parse_numbered_dash_entries() -> None:
    ranking = parse_ranking_text(
        "1. Gurenge - Demon Slayer: Kimetsu no Yaiba\n2. unravel - Tokyo Ghoul\n"
    )

    assert [entry.rank for entry in ranking.entries] == [1, 2]
    assert ranking.entries[0].title == "Gurenge"
    assert ranking.entries[0].anime == "Demon Slayer: Kimetsu no Yaiba"
    assert ranking.entries[1].title == "unravel"
    assert ranking.entries[1].anime == "Tokyo Ghoul"


def test_parse_entries_without_rank_assigns_sequence() -> None:
    ranking = parse_ranking_text(
        "Gurenge - Demon Slayer: Kimetsu no Yaiba\nunravel - Tokyo Ghoul\n"
    )

    assert [entry.rank for entry in ranking.entries] == [1, 2]


def test_parse_pipe_separator() -> None:
    ranking = parse_ranking_text("1 | Gurenge | Demon Slayer")

    assert ranking.entries[0].rank == 1
    assert ranking.entries[0].title == "Gurenge"
    assert ranking.entries[0].anime == "Demon Slayer"


def test_parse_semicolon_separator() -> None:
    ranking = parse_ranking_text("2; unravel; Tokyo Ghoul")

    assert ranking.entries[0].rank == 2
    assert ranking.entries[0].title == "unravel"
    assert ranking.entries[0].anime == "Tokyo Ghoul"


def test_parse_title_only_entry() -> None:
    ranking = parse_ranking_text("1. Gurenge")

    assert ranking.entries[0].title == "Gurenge"
    assert ranking.entries[0].anime is None


def test_parse_ignores_comments_and_blank_lines() -> None:
    ranking = parse_ranking_text(
        "# Top 3\n\n1. Gurenge - Demon Slayer\n   \n# comment\n2. unravel - Tokyo Ghoul\n"
    )

    assert len(ranking.entries) == 2
    assert ranking.entries[0].rank == 1
    assert ranking.entries[1].rank == 2


def test_parse_normalizes_unicode_dash() -> None:
    ranking = parse_ranking_text("1. Gurenge \u2013 Demon Slayer")

    assert ranking.entries[0].title == "Gurenge"
    assert ranking.entries[0].anime == "Demon Slayer"


def test_parse_preserves_hyphen_inside_title_when_not_spaced() -> None:
    ranking = parse_ranking_text("1. K-On!")

    assert ranking.entries[0].title == "K-On!"
    assert ranking.entries[0].anime is None


def test_parse_sorts_entries_by_rank() -> None:
    ranking = parse_ranking_text(
        "3. DREAM SOLISTER - Hibike! Euphonium\n"
        "1. Gurenge - Demon Slayer\n"
        "2. unravel - Tokyo Ghoul\n"
    )

    assert [entry.rank for entry in ranking.entries] == [1, 2, 3]


def test_parse_empty_text_raises_validation_error() -> None:
    with pytest.raises(ValidationError, match="at least one entry"):
        parse_ranking_text("")


def test_parse_duplicate_rank_raises_validation_error() -> None:
    with pytest.raises(ValidationError, match="duplicate rank"):
        parse_ranking_text("1. Gurenge\n1. unravel\n")


def test_parse_invalid_line_includes_line_number() -> None:
    with pytest.raises(ValueError, match="line 2: missing title"):
        parse_ranking_text("1. Gurenge\n2.\n")
