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
    op_number: int | None = None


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


def font_sizes(height: int) -> tuple[int, int, int]:
    """Return (center, title, small) font sizes scaled to the render height.

    The previous values were readable but visually small on 1080p outputs.
    These factors keep a clear hierarchy while making the lower-left overlay
    more prominent without overflowing typical opening titles.
    """
    center = max(24, round(height * 0.075))
    title = max(18, min(round(height * 0.056), center - 4))
    small = max(14, min(round(height * 0.034), title - 2))
    return center, title, small


def _left_margin(height: int) -> int:
    return max(16, round(height * 0.037))


def _center_margin(height: int) -> int:
    return max(24, round(height * 0.055))


def _meta_line(clip: OverlayClip) -> str:
    parts: list[str] = []

    if clip.rank is not None:
        parts.append(f"#{clip.rank:02d}")

    if clip.subtitle:
        parts.append(clip.subtitle)

    if clip.op_number is not None and clip.op_number > 0:
        parts.append(f"OP{clip.op_number}")

    return " - ".join(parts)


def generate_overlay_ass(
    output: OutputConfig,
    clips: Sequence[OverlayClip],
    *,
    fade_ms: int = 250,
    display_inset: float = 0.12,
) -> str:
    center_font, title_font, small_font = font_sizes(output.height)
    left_margin = _left_margin(output.height)
    center_margin = _center_margin(output.height)

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {output.width}",
        f"PlayResY: {output.height}",
        "WrapStyle: 0",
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
            f"Style: Center,DejaVu Sans,{center_font},&H00FFFFFF,&H000000FF,&H00000000,"
            f"&H64000000,0,0,0,0,100,100,0,0,1,2,1,5,{center_margin},{center_margin},"
            f"{center_margin},1"
        ),
        (
            f"Style: LowerLeft,DejaVu Sans,{title_font},&H00FFFFFF,&H000000FF,&H00000000,"
            f"&H64000000,0,0,0,0,100,100,0,0,1,2,1,1,{left_margin},{left_margin},"
            f"{left_margin},1"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    small_tag = f"{{\\fs{small_font}}}"
    reset_tag = "{\\r}"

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
            parts = []

            meta = _meta_line(clip)
            if meta:
                parts.append(small_tag + ass_escape(meta) + reset_tag)

            parts.append(ass_escape(clip.title))

            text = fade + "\\N".join(parts)

        lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{text}")

    return "\n".join(lines) + "\n"
