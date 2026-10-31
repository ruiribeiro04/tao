from __future__ import annotations

from pathlib import Path

from top_anime_openings.highlight import (
    HIGHLIGHT_ALGORITHM_VERSION,
    detect_highlight,
    highlight_cache_path,
    load_cached_highlight,
    save_cached_highlight,
)
from top_anime_openings.lockfile import Highlight


def test_highlight_cache_path_uses_provider_and_video_id(tmp_path: Path) -> None:
    path = highlight_cache_path(123, tmp_path, provider="animethemes")
    assert path == tmp_path / "animethemes" / "video" / "123" / "highlight.json"


def test_highlight_cache_roundtrip(tmp_path: Path) -> None:
    highlight = Highlight(
        start=24.5,
        duration=15.0,
        method=HIGHLIGHT_ALGORITHM_VERSION,
        confidence=0.77,
        warnings=[],
    )

    save_cached_highlight(
        123,
        tmp_path,
        highlight,
        excerpt_seconds=15.0,
        source_duration=90.0,
    )

    loaded = load_cached_highlight(
        123,
        tmp_path,
        excerpt_seconds=15.0,
        source_duration=90.0,
    )

    assert loaded == highlight


def test_highlight_cache_miss_for_different_excerpt(tmp_path: Path) -> None:
    highlight = Highlight(
        start=24.5,
        duration=15.0,
        method=HIGHLIGHT_ALGORITHM_VERSION,
        confidence=0.77,
        warnings=[],
    )

    save_cached_highlight(
        123,
        tmp_path,
        highlight,
        excerpt_seconds=15.0,
        source_duration=90.0,
    )

    loaded = load_cached_highlight(
        123,
        tmp_path,
        excerpt_seconds=10.0,
        source_duration=90.0,
    )

    assert loaded is None


def test_detect_highlight_short_source_returns_full(tmp_path: Path) -> None:
    highlight = detect_highlight(
        tmp_path / "does-not-need-to-exist.webm",
        duration=5.0,
        excerpt_seconds=15.0,
    )

    assert highlight.start == 0.0
    assert highlight.duration == 5.0
    assert highlight.method == "full_source"
    assert highlight.confidence == 1.0
