from __future__ import annotations

import tempfile
from pathlib import Path

from top_anime_openings.errors import RenderError, SourceNotFoundError
from top_anime_openings.ffmpeg import (
    compose_final,
    render_intro,
    render_segment,
    write_concat_file,
)
from top_anime_openings.ffprobe import probe_media
from top_anime_openings.models import Ranking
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
