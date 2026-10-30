from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResolvedOpening(BaseModel):
    model_config = ConfigDict(extra="ignore")

    provider: Literal["animethemes"] = "animethemes"

    video_id: int
    video_basename: str
    video_link: str

    video_filename: str | None = None
    video_path: str | None = None
    video_mimetype: str | None = None
    video_size: int | None = None
    resolution: int | None = None
    source: str | None = None

    subbed: bool | None = None
    uncen: bool | None = None
    nc: bool | None = None
    overlap: str | None = None
    lyrics: bool | None = None

    audio_id: int | None = None
    audio_basename: str | None = None
    audio_link: str | None = None
    audio_mimetype: str | None = None
    audio_size: int | None = None

    videoscript_id: int | None = None
    videoscript_link: str | None = None

    song_title: str | None = None
    song_title_native: str | None = None
    anime_title: str | None = None
    anime_title_native: str | None = None
    anime_slug: str | None = None
    artist_names: list[str] = Field(default_factory=list)

    theme_type: str | None = None
    sequence: int | None = None
    version: int | None = None
    nsfw: bool | None = None
    spoiler: bool | None = None

    score: float = 0.0
    score_reasons: dict[str, float] = Field(default_factory=dict)

    local_video_path: str | None = None
    local_audio_path: str | None = None


class Highlight(BaseModel):
    start: float
    duration: float
    method: str
    confidence: float = 0.0
    warnings: list[str] = Field(default_factory=list)


class ResolvedEntry(BaseModel):
    rank: int
    title: str
    anime: str | None = None
    resolved: ResolvedOpening | None = None
    highlight: Highlight | None = None
    error: str | None = None
    warnings: list[str] = Field(default_factory=list)


class Lockfile(BaseModel):
    version: Literal[1] = 1
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    ranking_file: str | None = None
    entries: list[ResolvedEntry] = Field(default_factory=list)


def default_lock_path(input_path: Path) -> Path:
    return input_path.with_suffix(".lock.json")


def write_lockfile(lockfile: Lockfile, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(lockfile.model_dump_json(indent=2), encoding="utf-8")


def read_lockfile(path: Path) -> Lockfile:
    return Lockfile.model_validate_json(path.read_text(encoding="utf-8"))
