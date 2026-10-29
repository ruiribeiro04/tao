from __future__ import annotations

import pytest
from pydantic import ValidationError

from top_anime_openings.models import Ranking, RankingEntry


def test_ranking_sorts_entries_by_rank() -> None:
    ranking = Ranking(
        entries=[
            RankingEntry(rank=2, title="B"),
            RankingEntry(rank=1, title="A"),
        ]
    )

    assert [entry.rank for entry in ranking.entries] == [1, 2]
    assert [entry.title for entry in ranking.entries] == ["A", "B"]


def test_ranking_rejects_empty_entries() -> None:
    with pytest.raises(ValidationError, match="at least one entry"):
        Ranking(entries=[])


def test_ranking_rejects_duplicate_ranks() -> None:
    with pytest.raises(ValidationError, match="duplicate rank"):
        Ranking(
            entries=[
                RankingEntry(rank=1, title="A"),
                RankingEntry(rank=1, title="B"),
            ]
        )


def test_entry_strips_whitespace() -> None:
    entry = RankingEntry(rank=1, title="  Gurenge  ", anime="  Demon Slayer  ")

    assert entry.title == "Gurenge"
    assert entry.anime == "Demon Slayer"


def test_entry_empty_anime_becomes_none() -> None:
    entry = RankingEntry(rank=1, title="Gurenge", anime="   ")

    assert entry.anime is None


def test_entry_rejects_empty_title() -> None:
    with pytest.raises(ValidationError, match="title cannot be empty"):
        RankingEntry(rank=1, title="   ")


def test_entry_rejects_non_positive_rank() -> None:
    with pytest.raises(ValidationError, match="rank must be positive"):
        RankingEntry(rank=0, title="Gurenge")
