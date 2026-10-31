from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from top_anime_openings.overlay import OverlayClip


@dataclass(frozen=True)
class RenderedClip:
    path: Path
    duration: float
    kind: Literal["intro", "segment"]
    rank: int | None = None
    title: str = ""
    subtitle: str | None = None
    op_number: int | None = None


def build_overlay_clips(
    clips: Sequence[RenderedClip],
    intro_title: str,
) -> list[OverlayClip]:
    overlay_clips: list[OverlayClip] = []
    cursor = 0.0

    for clip in clips:
        title = intro_title if clip.kind == "intro" else clip.title
        overlay_clips.append(
            OverlayClip(
                start=cursor,
                duration=clip.duration,
                kind=clip.kind,
                rank=clip.rank,
                title=title,
                subtitle=clip.subtitle,
                op_number=clip.op_number,
            )
        )
        cursor += clip.duration

    return overlay_clips
