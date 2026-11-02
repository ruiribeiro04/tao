from __future__ import annotations

from top_anime_openings.text import parse_ranking_text


def test_parse_anime_first_with_hyphen_theme_suffix() -> None:
    ranking = parse_ranking_text("1. Attack on Titan - OP4")
    entry = ranking.entries[0]

    assert entry.rank == 1
    assert entry.title == "Attack on Titan - OP4"
    assert entry.anime == "Attack on Titan"
    assert entry.theme_type == "OP"
    assert entry.sequence == 4


def test_parse_anime_first_without_hyphen() -> None:
    ranking = parse_ranking_text("1. Attack on Titan OP4")
    entry = ranking.entries[0]

    assert entry.title == "Attack on Titan - OP4"
    assert entry.anime == "Attack on Titan"
    assert entry.theme_type == "OP"
    assert entry.sequence == 4


def test_parse_anime_first_with_space_and_number() -> None:
    ranking = parse_ranking_text("1. Shingeki no Kyojin - OP 1")
    entry = ranking.entries[0]

    assert entry.anime == "Shingeki no Kyojin"
    assert entry.theme_type == "OP"
    assert entry.sequence == 1


def test_parse_anime_first_with_opening_word() -> None:
    ranking = parse_ranking_text("1. Attack on Titan - Opening 4")
    entry = ranking.entries[0]

    assert entry.anime == "Attack on Titan"
    assert entry.theme_type == "OP"
    assert entry.sequence == 4


def test_parse_anime_first_defaults_to_op1() -> None:
    ranking = parse_ranking_text("1. Chainsaw Man - OP")
    entry = ranking.entries[0]

    assert entry.anime == "Chainsaw Man"
    assert entry.theme_type == "OP"
    assert entry.sequence == 1


def test_parse_song_first_remains_compatible() -> None:
    ranking = parse_ranking_text("1. Gurenge - Demon Slayer: Kimetsu no Yaiba")
    entry = ranking.entries[0]

    assert entry.title == "Gurenge"
    assert entry.anime == "Demon Slayer: Kimetsu no Yaiba"
    assert entry.theme_type is None
    assert entry.sequence is None


def test_parse_plain_song_remains_compatible() -> None:
    ranking = parse_ranking_text("1. Gurenge")
    entry = ranking.entries[0]

    assert entry.title == "Gurenge"
    assert entry.anime is None
    assert entry.theme_type is None
    assert entry.sequence is None


def test_parse_ed_theme_is_parsed_but_can_be_rejected_later() -> None:
    ranking = parse_ranking_text("1. Chainsaw Man - ED1")
    entry = ranking.entries[0]

    assert entry.anime == "Chainsaw Man"
    assert entry.theme_type == "ED"
    assert entry.sequence == 1
