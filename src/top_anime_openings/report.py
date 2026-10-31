from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel


class ClipReport(BaseModel):
    kind: str
    rank: int | None = None
    duration: float
    start: float | None = None
    highlight_method: str | None = None


class RenderReport(BaseModel):
    title: str
    output: Path
    duration_expected: float
    duration_actual: float | None = None
    entries_total: int
    entries_rendered: int
    clips: list[ClipReport]
    warnings: list[str] = []
