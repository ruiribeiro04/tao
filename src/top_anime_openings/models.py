from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator

TransitionMode = Literal["none", "fade", "crossfade"]
ThemeType = Literal["OP", "ED", "IN"]


class OutputConfig(BaseModel):
    width: int = 1920
    height: int = 1080
    fps: int = 30
    video_codec: str = "libx264"
    audio_codec: str = "aac"
    crf: int = 18
    preset: str = "medium"
    audio_bitrate: str = "192k"
    sample_rate: int = 48000
    channels: int = 2
    pixel_format: str = "yuv420p"
    intro_seconds: float = 3.0
    overlay_show_anime: bool = True
    transition_mode: TransitionMode = "fade"
    transition_duration: float = 0.5

    @field_validator("width", "height")
    @classmethod
    def _validate_dimensions(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("width and height must be positive")
        if value % 2 != 0:
            raise ValueError("width and height must be even for yuv420p")
        return value

    @field_validator("fps", "sample_rate", "channels")
    @classmethod
    def _validate_positive_int(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("value must be positive")
        return value

    @field_validator("crf")
    @classmethod
    def _validate_crf(cls, value: int) -> int:
        if value < 0 or value > 51:
            raise ValueError("crf must be between 0 and 51")
        return value

    @field_validator("preset", "video_codec", "audio_codec", "pixel_format")
    @classmethod
    def _validate_non_empty_string(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("value cannot be empty")
        return text

    @field_validator("audio_bitrate")
    @classmethod
    def _validate_audio_bitrate(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("audio_bitrate cannot be empty")
        return text

    @field_validator("intro_seconds")
    @classmethod
    def _validate_intro_seconds(cls, value: float) -> float:
        if value < 0:
            raise ValueError("intro_seconds cannot be negative")
        return value

    @field_validator("transition_duration")
    @classmethod
    def _validate_transition_duration(cls, value: float) -> float:
        if value < 0:
            raise ValueError("transition_duration cannot be negative")
        if value > 5:
            raise ValueError("transition_duration cannot exceed 5 seconds")
        return value


class RankingEntry(BaseModel):
    rank: int
    title: str
    anime: str | None = None
    theme_type: ThemeType | None = None
    sequence: int | None = None
    source: str | None = None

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

    @field_validator("source", mode="before")
    @classmethod
    def _normalize_source(cls, value: object) -> str | None:
        if value is None:
            return None

        if not isinstance(value, str):
            raise ValueError("source must be a string or null")

        text = value.strip()
        return text or None

    @model_validator(mode="after")
    def _validate_theme_fields(self) -> Self:
        if self.theme_type is not None:
            if self.anime is None:
                raise ValueError("theme_type requires anime")
            if self.sequence is None:
                self.sequence = 1

        if self.sequence is not None:
            if self.anime is None:
                raise ValueError("sequence requires anime")
            if self.sequence < 1:
                raise ValueError("sequence must be positive")

        return self


class Ranking(BaseModel):
    version: Literal[1] = 1
    title: str = "Top Anime Openings"
    output: OutputConfig = Field(default_factory=OutputConfig)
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
