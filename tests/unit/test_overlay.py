from __future__ import annotations

from top_anime_openings.models import OutputConfig
from top_anime_openings.overlay import (
    OverlayClip,
    ass_escape,
    ass_time,
    font_sizes,
    generate_overlay_ass,
)


def test_ass_time_formats_centiseconds() -> None:
    assert ass_time(0) == "0:00:00.00"
    assert ass_time(75.5) == "0:01:15.50"


def test_ass_escape_escapes_braces_and_newlines() -> None:
    escaped = ass_escape("line1\nline2 {brace}")
    assert escaped == "line1\\Nline2 \\{brace\\}"


def test_font_sizes_scale_with_height() -> None:
    big = font_sizes(1080)
    small = font_sizes(360)
    assert big[0] > small[0]
    assert big[1] > small[1]
    assert big[2] > small[2]
    assert small[0] < 72


def test_font_sizes_keep_hierarchy() -> None:
    for height in (240, 360, 480, 720, 1080, 1440, 2160):
        center, title, small = font_sizes(height)
        assert small < title < center


def test_overlay_uses_smart_wrap() -> None:
    output = OutputConfig(width=320, height=240)
    ass = generate_overlay_ass(output, [])
    assert "WrapStyle: 0" in ass


def test_generate_overlay_ass_contains_expected_events() -> None:
    output = OutputConfig(width=320, height=240, overlay_show_anime=True)
    clips = [
        OverlayClip(start=0.0, duration=2.0, kind="intro", title="Top Openings"),
        OverlayClip(
            start=2.0,
            duration=5.0,
            kind="segment",
            rank=1,
            title="Song {A}",
            subtitle="Anime B",
        ),
    ]

    ass = generate_overlay_ass(output, clips)

    assert "PlayResX: 320" in ass
    assert "PlayResY: 240" in ass
    assert "Style: Center" in ass
    assert "Style: LowerLeft" in ass
    assert "Dialogue: 0," in ass
    assert "Top Openings" in ass
    assert "#01" in ass
    assert "\\{A\\}" in ass
    assert "Anime B" in ass


def test_generate_overlay_ass_includes_op_number() -> None:
    output = OutputConfig(width=1920, height=1080, overlay_show_anime=True)
    clips = [
        OverlayClip(
            start=0.0,
            duration=15.0,
            kind="segment",
            rank=1,
            title="Gurenge",
            subtitle="Kimetsu no Yaiba",
            op_number=1,
        )
    ]

    ass = generate_overlay_ass(output, clips)

    assert "#01" in ass
    assert "Kimetsu no Yaiba" in ass
    assert "OP1" in ass
    assert "Gurenge" in ass
