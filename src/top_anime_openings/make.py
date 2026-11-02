from __future__ import annotations

import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from top_anime_openings.animethemes import AnimeThemesClient, resolve_entry
from top_anime_openings.cache import ApiCache
from top_anime_openings.download import default_media_cache_root, download_lockfile
from top_anime_openings.errors import AnimeThemesError, HighlightError, SourceNotFoundError
from top_anime_openings.ffprobe import probe_media
from top_anime_openings.highlight import detect_highlight
from top_anime_openings.lockfile import (
    Lockfile,
    ResolvedEntry,
    read_lockfile,
    write_lockfile,
)
from top_anime_openings.models import Ranking
from top_anime_openings.pipeline import render_lockfile
from top_anime_openings.ratelimit import TokenBucketRateLimiter
from top_anime_openings.report import RenderReport


class StageReport(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    status: Literal["ok", "failed", "skipped"]
    detail: str | None = None
    duration_seconds: float | None = None


class MakeReport(BaseModel):
    model_config = ConfigDict(extra="ignore")

    input_path: Path | None = None
    output_path: Path
    lockfile_path: Path
    stages: list[StageReport] = Field(default_factory=list)
    resolved_total: int = 0
    resolved_ok: int = 0
    downloaded_total: int = 0
    highlighted_total: int = 0
    entries_rendered: int = 0
    render_report: RenderReport | None = None
    warnings: list[str] = Field(default_factory=list)


def default_make_lockfile_path(output_path: Path) -> Path:
    return output_path.parent / f"{output_path.stem}.lock.json"


def _stage(
    name: str,
    status: Literal["ok", "failed", "skipped"],
    started: float,
    detail: str | None = None,
) -> StageReport:
    return StageReport(
        name=name,
        status=status,
        detail=detail,
        duration_seconds=round(time.perf_counter() - started, 3),
    )


def make_ranking(
    ranking: Ranking,
    output_path: Path,
    *,
    ranking_path: Path | None = None,
    lockfile_path: Path | None = None,
    first: int = 10,
    best_guess: bool = False,
    min_score: float = 0.65,
    include_audio: bool = False,
    force_download: bool = False,
    force_highlight: bool = False,
    excerpt_seconds: float = 15.0,
    cache_dir: Path | None = None,
    verify_media: bool = True,
) -> MakeReport:
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if lockfile_path is None:
        resolved_lockfile_path = default_make_lockfile_path(output_path)
    else:
        resolved_lockfile_path = lockfile_path

    resolved_lockfile_path = resolved_lockfile_path.expanduser().resolve()

    report = MakeReport(
        input_path=ranking_path.expanduser().resolve() if ranking_path is not None else None,
        output_path=output_path,
        lockfile_path=resolved_lockfile_path,
    )

    # ---------------------------------------------------------------------
    # Stage 1: resolve
    # ---------------------------------------------------------------------
    started = time.perf_counter()

    api_cache_root = (
        cache_dir.expanduser() / "api" / "animethemes" if cache_dir is not None else None
    )

    client = AnimeThemesClient(
        rate_limiter=TokenBucketRateLimiter(),
        cache=ApiCache(root=api_cache_root),
    )

    resolved_entries: list[ResolvedEntry] = []

    try:
        for entry in ranking.entries:
            try:
                resolved_entry = resolve_entry(
                    entry,
                    client,
                    first=first,
                    min_score=min_score,
                    best_guess=best_guess,
                )
            except AnimeThemesError as exc:
                resolved_entry = ResolvedEntry(
                    rank=entry.rank,
                    title=entry.title,
                    anime=entry.anime,
                    error=str(exc),
                )

            resolved_entries.append(resolved_entry)
    finally:
        client.close()

    lockfile = Lockfile(
        generated_at=datetime.now(UTC),
        ranking_file=str(ranking_path) if ranking_path is not None else None,
        entries=resolved_entries,
    )

    write_lockfile(lockfile, resolved_lockfile_path)

    resolved_ok = sum(1 for item in resolved_entries if item.resolved is not None)
    report.resolved_total = len(resolved_entries)
    report.resolved_ok = resolved_ok

    if resolved_ok != len(resolved_entries):
        messages = [
            f"#{item.rank} {item.title}: {item.error}"
            for item in resolved_entries
            if item.error is not None
        ]
        detail = "; ".join(messages)
        if len(detail) > 2000:
            detail = detail[:1997] + "..."

        report.stages.append(
            _stage(
                "resolve",
                "failed",
                started,
                detail,
            )
        )
        return report

    report.stages.append(
        _stage(
            "resolve",
            "ok",
            started,
            f"{resolved_ok}/{len(resolved_entries)} entries resolved",
        )
    )

    # ---------------------------------------------------------------------
    # Stage 2: download
    # ---------------------------------------------------------------------
    started = time.perf_counter()

    download_results = download_lockfile(
        resolved_lockfile_path,
        cache_dir=cache_dir,
        include_audio=include_audio,
        force=force_download,
        verify_media=verify_media,
    )

    report.downloaded_total = len(download_results)
    report.stages.append(
        _stage(
            "download",
            "ok",
            started,
            f"{len(download_results)} media files prepared",
        )
    )

    # ---------------------------------------------------------------------
    # Stage 3: highlight
    # ---------------------------------------------------------------------
    started = time.perf_counter()

    lockfile = read_lockfile(resolved_lockfile_path)
    media_cache_root = default_media_cache_root(cache_dir)
    updated = False

    for lock_entry in lockfile.entries:
        resolved = lock_entry.resolved

        if resolved is None:
            raise AnimeThemesError(
                f"rank {lock_entry.rank}: resolved entry missing before highlight detection"
            )

        if resolved.local_video_path is None:
            raise SourceNotFoundError(
                f"rank {lock_entry.rank}: missing local_video_path after download"
            )

        source = Path(resolved.local_video_path).expanduser()

        if not source.exists():
            raise SourceNotFoundError(f"rank {lock_entry.rank}: local source not found: {source}")

        info = probe_media(source)
        source_duration = info.duration

        if source_duration is None or source_duration <= 0:
            raise HighlightError(
                f"rank {lock_entry.rank}: source has invalid duration for highlight detection"
            )

        if lock_entry.highlight is None or force_highlight:
            lock_entry.highlight = detect_highlight(
                source,
                source_duration,
                excerpt_seconds,
                cache_root=media_cache_root,
                video_id=resolved.video_id,
                provider=resolved.provider,
                force=force_highlight,
            )
            updated = True

    if updated:
        write_lockfile(lockfile, resolved_lockfile_path)

    report.highlighted_total = sum(
        1 for lock_entry in lockfile.entries if lock_entry.highlight is not None
    )

    report.stages.append(
        _stage(
            "highlight",
            "ok",
            started,
            f"{report.highlighted_total} highlights available",
        )
    )

    # ---------------------------------------------------------------------
    # Stage 4: render
    # ---------------------------------------------------------------------
    started = time.perf_counter()

    render_report = render_lockfile(
        resolved_lockfile_path,
        output_path,
        excerpt_seconds=excerpt_seconds,
        cache_dir=cache_dir,
        force_highlight=False,
        output_config=ranking.output,
        update_lockfile=True,
    )

    report.entries_rendered = render_report.entries_rendered
    report.render_report = render_report
    report.warnings.extend(render_report.warnings)

    report.stages.append(
        _stage(
            "render",
            "ok",
            started,
            f"{render_report.entries_rendered}/{render_report.entries_total} entries rendered",
        )
    )

    return report
