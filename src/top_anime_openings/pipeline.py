from __future__ import annotations

import tempfile
from pathlib import Path

from top_anime_openings.download import default_media_cache_root
from top_anime_openings.errors import RenderError, SourceNotFoundError
from top_anime_openings.ffmpeg import (
    compose_final,
    render_intro,
    render_segment,
    write_concat_file,
)
from top_anime_openings.ffprobe import probe_media
from top_anime_openings.highlight import detect_highlight
from top_anime_openings.lockfile import Highlight, read_lockfile, write_lockfile
from top_anime_openings.models import OutputConfig, Ranking
from top_anime_openings.overlay import generate_overlay_ass
from top_anime_openings.report import ClipReport, RenderReport
from top_anime_openings.timeline import RenderedClip, build_overlay_clips


def _resolve_source(source: str | None, ranking_path: Path | None, rank: int) -> Path:
    if not source:
        raise SourceNotFoundError(f"rank {rank}: missing source")

    path = Path(source).expanduser()

    if path.exists():
        return path.resolve()

    if ranking_path is not None:
        candidate = (ranking_path.parent / path).resolve()
        if candidate.exists():
            return candidate

    raise SourceNotFoundError(f"rank {rank}: source not found: {source}")


def _clamp_highlight(
    highlight: Highlight,
    duration: float,
    rank: int,
    warnings: list[str],
) -> tuple[Highlight, bool]:
    changed = False

    start = max(0.0, highlight.start)
    if start != highlight.start:
        changed = True
        warnings.append(f"rank {rank}: highlight start clamped to 0.0")

    excerpt = highlight.duration
    if excerpt <= 0:
        raise RenderError(f"rank {rank}: highlight duration must be positive")

    max_start = max(0.0, duration - excerpt)
    if start > max_start:
        start = max_start
        changed = True
        warnings.append(f"rank {rank}: highlight start clamped to {start:.3f}")

    if start + excerpt > duration:
        excerpt = max(0.0, duration - start)
        changed = True
        warnings.append(f"rank {rank}: highlight duration clamped to {excerpt:.3f}")

    if excerpt <= 0:
        raise RenderError(f"rank {rank}: highlight leaves no playable duration")

    if changed:
        return (
            Highlight(
                start=round(start, 3),
                duration=round(excerpt, 3),
                method=highlight.method,
                confidence=highlight.confidence,
                warnings=highlight.warnings,
            ),
            True,
        )

    return highlight, False


def render_ranking(
    ranking: Ranking,
    output_path: Path,
    ranking_path: Path | None = None,
) -> RenderReport:
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    rendered: list[RenderedClip] = []
    warnings: list[str] = []

    with tempfile.TemporaryDirectory(prefix="tao-render-") as tmp:
        work_dir = Path(tmp)

        if ranking.output.intro_seconds > 0:
            intro_path = work_dir / "intro.mp4"
            render_intro(intro_path, ranking.output)
            intro_info = probe_media(intro_path)
            intro_duration = intro_info.duration or ranking.output.intro_seconds

            rendered.append(
                RenderedClip(
                    path=intro_path,
                    duration=intro_duration,
                    kind="intro",
                    title=ranking.title,
                )
            )

        for entry in ranking.entries:
            source = _resolve_source(entry.source, ranking_path, entry.rank)
            source_info = probe_media(source)

            if not source_info.has_video:
                raise RenderError(f"rank {entry.rank}: source has no video stream")

            if not source_info.has_audio:
                raise RenderError(
                    f"rank {entry.rank}: source has no audio stream; M3 requires audio"
                )

            segment_path = work_dir / f"segment_{entry.rank:03d}.mp4"
            render_segment(source, segment_path, ranking.output, source_info.duration)

            segment_info = probe_media(segment_path)
            segment_duration = segment_info.duration or source_info.duration or 0.0

            if segment_duration <= 0:
                raise RenderError(f"rank {entry.rank}: rendered segment has invalid duration")

            rendered.append(
                RenderedClip(
                    path=segment_path,
                    duration=segment_duration,
                    kind="segment",
                    rank=entry.rank,
                    title=entry.title,
                    subtitle=entry.anime,
                )
            )

        if not rendered:
            raise RenderError("nothing to render")

        overlay_clips = build_overlay_clips(rendered, ranking.title)

        ass_path = work_dir / "overlay.ass"
        ass_path.write_text(
            generate_overlay_ass(ranking.output, overlay_clips),
            encoding="utf-8",
        )

        concat_path = work_dir / "concat.txt"
        write_concat_file([clip.path for clip in rendered], concat_path)

        compose_final(concat_path, ass_path, output_path, ranking.output, work_dir)

        output_info = probe_media(output_path)
        expected_duration = sum(clip.duration for clip in rendered)
        actual_duration = output_info.duration

        if actual_duration is not None and abs(actual_duration - expected_duration) > 0.5:
            warnings.append("output duration differs from expected by more than 0.5 seconds")

        entries_rendered = sum(1 for clip in rendered if clip.kind == "segment")

        report = RenderReport(
            title=ranking.title,
            output=output_path,
            duration_expected=expected_duration,
            duration_actual=actual_duration,
            entries_total=len(ranking.entries),
            entries_rendered=entries_rendered,
            clips=[
                ClipReport(kind=clip.kind, rank=clip.rank, duration=clip.duration)
                for clip in rendered
            ],
            warnings=warnings,
        )

    return report


def render_lockfile(
    lockfile_path: Path,
    output_path: Path,
    *,
    excerpt_seconds: float = 15.0,
    cache_dir: Path | None = None,
    force_highlight: bool = False,
    output_config: OutputConfig | None = None,
    update_lockfile: bool = True,
) -> RenderReport:
    lockfile = read_lockfile(lockfile_path)
    lockfile.entries = sorted(lockfile.entries, key=lambda item: item.rank)

    output = output_config or OutputConfig()
    cache_root = default_media_cache_root(cache_dir)

    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    rendered: list[RenderedClip] = []
    clip_reports: list[ClipReport] = []
    warnings: list[str] = []
    updated = False

    with tempfile.TemporaryDirectory(prefix="tao-render-lock-") as tmp:
        work_dir = Path(tmp)

        if output.intro_seconds > 0:
            intro_path = work_dir / "intro.mp4"
            render_intro(intro_path, output)
            intro_info = probe_media(intro_path)
            intro_duration = intro_info.duration or output.intro_seconds

            rendered.append(
                RenderedClip(
                    path=intro_path,
                    duration=intro_duration,
                    kind="intro",
                    title=lockfile.entries[0].title if lockfile.entries else "Top Anime Openings",
                )
            )

            clip_reports.append(ClipReport(kind="intro", duration=intro_duration))

        for entry in lockfile.entries:
            resolved = entry.resolved
            if resolved is None:
                raise RenderError(f"rank {entry.rank}: unresolved entry; run tao resolve first")

            if resolved.local_video_path is None:
                raise SourceNotFoundError(
                    f"rank {entry.rank}: missing local_video_path; run tao download first"
                )

            source = Path(resolved.local_video_path).expanduser()
            if not source.exists():
                raise SourceNotFoundError(f"rank {entry.rank}: local source not found: {source}")

            source_info = probe_media(source)
            source_duration = source_info.duration

            if source_duration is None or source_duration <= 0:
                raise RenderError(f"rank {entry.rank}: source has invalid duration")

            if not source_info.has_video:
                raise RenderError(f"rank {entry.rank}: source has no video stream")

            if not source_info.has_audio:
                raise RenderError(f"rank {entry.rank}: source has no audio stream")

            highlight = None if force_highlight else entry.highlight

            if highlight is None:
                highlight = detect_highlight(
                    source,
                    source_duration,
                    excerpt_seconds,
                    cache_root=cache_root,
                    video_id=resolved.video_id,
                    provider=resolved.provider,
                    force=force_highlight,
                )
                entry.highlight = highlight
                updated = True
            else:
                highlight, changed = _clamp_highlight(
                    highlight, source_duration, entry.rank, warnings
                )
                if changed:
                    entry.highlight = highlight
                    updated = True

            segment_path = work_dir / f"segment_{entry.rank:03d}.mp4"
            render_segment(
                source,
                segment_path,
                output,
                duration=highlight.duration,
                start=highlight.start,
            )

            segment_info = probe_media(segment_path)
            segment_duration = segment_info.duration or highlight.duration

            if segment_duration <= 0:
                raise RenderError(f"rank {entry.rank}: rendered segment has invalid duration")

            title = entry.title or resolved.song_title or "Opening"
            subtitle = entry.anime or resolved.anime_title
            op_number = (
                resolved.sequence
                if resolved.sequence is not None and resolved.sequence > 0
                else None
            )

            rendered.append(
                RenderedClip(
                    path=segment_path,
                    duration=segment_duration,
                    kind="segment",
                    rank=entry.rank,
                    title=title,
                    subtitle=subtitle,
                    op_number=op_number,
                )
            )

            clip_reports.append(
                ClipReport(
                    kind="segment",
                    rank=entry.rank,
                    duration=segment_duration,
                    start=highlight.start,
                    highlight_method=highlight.method,
                )
            )

        if not rendered:
            raise RenderError("nothing to render")

        overlay_clips = build_overlay_clips(rendered, "Top Anime Openings")

        ass_path = work_dir / "overlay.ass"
        ass_path.write_text(
            generate_overlay_ass(output, overlay_clips),
            encoding="utf-8",
        )

        concat_path = work_dir / "concat.txt"
        write_concat_file([clip.path for clip in rendered], concat_path)

        compose_final(concat_path, ass_path, output_path, output, work_dir)

        output_info = probe_media(output_path)
        expected_duration = sum(clip.duration for clip in rendered)
        actual_duration = output_info.duration

        if actual_duration is not None and abs(actual_duration - expected_duration) > 0.5:
            warnings.append("output duration differs from expected by more than 0.5 seconds")

        entries_rendered = sum(1 for clip in rendered if clip.kind == "segment")

        report = RenderReport(
            title="Top Anime Openings",
            output=output_path,
            duration_expected=expected_duration,
            duration_actual=actual_duration,
            entries_total=len(lockfile.entries),
            entries_rendered=entries_rendered,
            clips=clip_reports,
            warnings=warnings,
        )

    if updated and update_lockfile:
        write_lockfile(lockfile, lockfile_path)

    return report
