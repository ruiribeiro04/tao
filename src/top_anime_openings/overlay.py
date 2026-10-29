from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from top_anime_openings.models import OutputConfig


@dataclass(frozen=True)
class OverlayClip:
    start: float
    duration: float
    kind: Literal["intro", "segment"]
    rank: int | None = None
    title: str = ""
    subtitle: str | None = None


def ass_time(seconds: float) -> str:
    total_cs = max(0, round(seconds * 100))
    hours = total_cs // 360000
    remainder = total_cs % 360000
    minutes = remainder // 6000
    remainder %= 6000
    secs = remainder // 100
    centis = remainder % 100
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def ass_escape(text: str) -> str:
    text = text.replace("\\", "\\\\")
    text = text.replace("{", "\\{")
    text = text.replace("}", "\\}")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\n", "\\N")
    return text


def generate_overlay_ass(
    output: OutputConfig,
    clips: Sequence[OverlayClip],
    *,
    fade_ms: int = 250,
    display_inset: float = 0.2,
) -> str:
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {output.width}",
        f"PlayResY: {output.height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        (
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
            "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding"
        ),
        (
            "Style: Center,DejaVu Sans,72,&H00FFFFFF,&H000000FF,&H00000000,"
            "&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,10,10,10,1"
        ),
        (
            "Style: LowerLeft,DejaVu Sans,48,&H00FFFFFF,&H000000FF,&H00000000,"
            "&H64000000,0,0,0,0,100,100,0,0,1,2,1,1,60,60,60,1"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    for clip in clips:
        if clip.duration <= 0:
            continue

        inset = min(display_inset, clip.duration / 3)
        start = clip.start + inset
        end = clip.start + clip.duration - inset

        if end <= start:
            start = clip.start
            end = clip.start + clip.duration

        fade = f"{{\\fad({fade_ms},{fade_ms})}}"

        if clip.kind == "intro":
            style = "Center"
            text = fade + ass_escape(clip.title)
        else:
            style = "LowerLeft"
            small = "{\\fs28}"
            reset = "{\\r}"
            parts = []

            if clip.rank is not None:
                parts.append(small + ass_escape(f"#{clip.rank:02d}") + reset)

            parts.append(ass_escape(clip.title))

            if output.overlay_show_anime and clip.subtitle:
                parts.append(small + ass_escape(clip.subtitle) + reset)

            text = fade + "\\N".join(parts)

        lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{text}")

    return "\n".join(lines) + "\n"
