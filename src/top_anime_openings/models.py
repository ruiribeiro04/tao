from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, field_validator, model_validator


class RankingEntry(BaseModel):
    rank: int
    title: str
    anime: str | None = None

    @field_validator("rank")
    @classmethod
    def _validate_rank(cls, value: int) -> int:
        if value < 1:
            raise ValueError("rank must be positive")
        return value

    @field_validator("title", mode="before")
    @classmethod
    def _validate_title(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("title must be a string")

        text = value.strip()
        if not text:
            raise ValueError("title cannot be empty")

        return text

    @field_validator("anime", mode="before")
    @classmethod
    def _normalize_anime(cls, value: object) -> str | None:
        if value is None:
            return None

        if not isinstance(value, str):
            raise ValueError("anime must be a string or null")

        text = value.strip()
        return text or None


class Ranking(BaseModel):
    version: Literal[1] = 1
    title: str = "Top Anime Openings"
    entries: list[RankingEntry]

    @field_validator("title", mode="before")
    @classmethod
    def _validate_title(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("title must be a string")

        text = value.strip()
        return text or "Top Anime Openings"

    @model_validator(mode="after")
    def _validate_entries(self) -> Self:
        if not self.entries:
            raise ValueError("ranking must contain at least one entry")

        seen: set[int] = set()
        for entry in self.entries:
            if entry.rank in seen:
                raise ValueError(f"duplicate rank: {entry.rank}")
            seen.add(entry.rank)

        self.entries = sorted(self.entries, key=lambda entry: entry.rank)
        return self
