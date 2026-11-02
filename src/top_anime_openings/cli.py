from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console

from top_anime_openings import __version__
from top_anime_openings.animethemes import AnimeThemesClient, resolve_entry
from top_anime_openings.cache import ApiCache
from top_anime_openings.doctor import run_doctor
from top_anime_openings.download import default_media_cache_root, download_lockfile
from top_anime_openings.errors import (
    AnimeThemesError,
    DownloadError,
    HighlightError,
    MediaValidationError,
    RenderError,
    SourceNotFoundError,
)
from top_anime_openings.ffprobe import FFprobeError, probe_media
from top_anime_openings.highlight import detect_highlight
from top_anime_openings.lockfile import (
    Highlight,
    Lockfile,
    ResolvedEntry,
    default_lock_path,
    read_lockfile,
    write_lockfile,
)
from top_anime_openings.make import make_ranking
from top_anime_openings.models import OutputConfig, Ranking
from top_anime_openings.pipeline import render_lockfile, render_ranking
from top_anime_openings.ratelimit import TokenBucketRateLimiter
from top_anime_openings.summary import summarize_lockfile
from top_anime_openings.text import load_ranking_json, parse_ranking_file

app = typer.Typer(
    help="Generate Top Anime Openings compilation videos.",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)
console = Console()

highlight_app = typer.Typer(
    help="Manage opening highlights.",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)
app.add_typer(highlight_app, name="highlight")

VALID_TRANSITION_MODES = {"none", "fade", "crossfade"}


def _version_callback(value: bool) -> None:
    if value:
        console.print(__version__)
        raise typer.Exit()


def _load_ranking(path: Path) -> Ranking:
    if path.suffix.lower() == ".json":
        return load_ranking_json(path)
    return parse_ranking_file(path)


def _format_bytes(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KiB"
    return f"{size / (1024 * 1024):.1f} MiB"


def _read_lockfile_or_exit(path: Path) -> Lockfile:
    if not path.exists():
        console.print(f"[red]MISSING[/] file: {path}")
        raise typer.Exit(code=2)

    if not path.is_file():
        console.print(f"[red]INVALID[/] not a file: {path}")
        raise typer.Exit(code=2)

    try:
        return read_lockfile(path)
    except ValidationError as exc:
        console.print("[red]INVALID[/] lockfile schema. Run tao resolve first.")
        for error in exc.errors():
            loc = ".".join(str(part) for part in error["loc"])
            console.print(f"  {loc}: {error['msg']}")
        raise typer.Exit(code=2) from exc
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        console.print(f"[red]INVALID[/] lockfile: {exc}. Run tao resolve first.")
        raise typer.Exit(code=2) from exc


def _normalize_transition_mode(value: str | None) -> str | None:
    if value is None:
        return None

    normalized = value.strip().lower()

    if normalized not in VALID_TRANSITION_MODES:
        raise typer.BadParameter("transition must be one of: none, fade, crossfade")

    return normalized


def _apply_transition_override(
    output: OutputConfig,
    mode: str | None,
    duration: float | None,
) -> OutputConfig:
    normalized_mode = _normalize_transition_mode(mode)

    if duration is not None and (duration < 0 or duration > 5):
        raise typer.BadParameter("transition-duration must be between 0 and 5 seconds")

    updates: dict[str, object] = {}

    if normalized_mode is not None:
        updates["transition_mode"] = normalized_mode

    if duration is not None:
        updates["transition_duration"] = duration

    if not updates:
        return output

    return output.model_copy(update=updates)


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            help="Print the tao version and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    return None


@app.command()
def doctor() -> None:
    """Check whether required local tools are available."""
    results = run_doctor()
    colors = {
        "OK": "green",
        "WARN": "yellow",
        "FAIL": "red",
    }

    for result in results:
        detail = f" - {result.detail}" if result.detail else ""
        console.print(f"[{colors[result.status]}]{result.status}[/] {result.name}{detail}")

    if any(result.status == "FAIL" for result in results):
        console.print("[red]FAIL[/] doctor")
        raise typer.Exit(code=1)

    console.print("[green]PASS[/] doctor")


@app.command()
def validate(path: Path) -> None:
    """Validate a ranking input file."""
    if not path.exists():
        console.print(f"[red]MISSING[/] file: {path}")
        raise typer.Exit(code=2)

    if not path.is_file():
        console.print(f"[red]INVALID[/] not a file: {path}")
        raise typer.Exit(code=2)

    try:
        ranking = _load_ranking(path)
    except ValidationError as exc:
        console.print("[red]INVALID[/] ranking schema")
        for error in exc.errors():
            loc = ".".join(str(part) for part in error["loc"])
            console.print(f"  {loc}: {error['msg']}")
        raise typer.Exit(code=2) from exc
    except (ValueError, OSError, UnicodeDecodeError) as exc:
        console.print(f"[red]ERROR[/] {exc}")
        raise typer.Exit(code=2) from exc

    console.print(f"[green]OK[/] parsed {len(ranking.entries)} entries")
    console.print(f"[bold]{ranking.title}[/bold]")

    for entry in ranking.entries:
        if entry.anime:
            console.print(f"[cyan]#{entry.rank}[/cyan] {entry.title} \u2014 {entry.anime}")
        else:
            console.print(f"[cyan]#{entry.rank}[/cyan] {entry.title}")


@app.command()
def resolve(
    path: Path,
    accept_animethemes_terms: bool = typer.Option(
        False,
        "--accept-animethemes-terms",
        help="Accept AnimeThemes provider terms for remote metadata resolution.",
    ),
    output: Path | None = typer.Option(
        None,
        "--output",
        "-o",
        help="Lockfile output path. Defaults to <input>.lock.json.",
    ),
    first: int = typer.Option(
        10,
        "--first",
        min=1,
        max=100,
        help="Number of candidates to request per search query.",
    ),
    best_guess: bool = typer.Option(
        False,
        "--best-guess",
        help="Accept ambiguous or low-confidence matches with warnings instead of failing.",
    ),
    allow_partial: bool = typer.Option(
        False,
        "--allow-partial",
        help="Write lockfile and exit successfully even if some entries fail to resolve.",
    ),
    min_score: float = typer.Option(
        0.65,
        "--min-score",
        min=0.0,
        max=1.0,
        help="Minimum automatic acceptance score.",
    ),
    cache_dir: Path | None = typer.Option(
        None,
        "--cache-dir",
        help="Override cache directory root.",
    ),
) -> None:
    """Resolve ranking entries to AnimeThemes candidates and write a lockfile."""
    if not accept_animethemes_terms:
        console.print(
            "[red]TERMS[/] AnimeThemes resolution is opt-in. "
            "Re-run with --accept-animethemes-terms."
        )
        raise typer.Exit(code=3)

    if not path.exists():
        console.print(f"[red]MISSING[/] file: {path}")
        raise typer.Exit(code=2)

    if not path.is_file():
        console.print(f"[red]INVALID[/] not a file: {path}")
        raise typer.Exit(code=2)

    try:
        ranking = _load_ranking(path)
    except ValidationError as exc:
        console.print("[red]INVALID[/] ranking schema")
        for error in exc.errors():
            loc = ".".join(str(part) for part in error["loc"])
            console.print(f"  {loc}: {error['msg']}")
        raise typer.Exit(code=2) from exc
    except (ValueError, OSError, UnicodeDecodeError) as exc:
        console.print(f"[red]ERROR[/] {exc}")
        raise typer.Exit(code=2) from exc

    lock_path = output.expanduser().resolve() if output is not None else default_lock_path(path)

    cache_root = cache_dir.expanduser() / "api" / "animethemes" if cache_dir is not None else None
    client = AnimeThemesClient(
        rate_limiter=TokenBucketRateLimiter(),
        cache=ApiCache(root=cache_root),
    )

    resolved_entries: list[ResolvedEntry] = []

    try:
        with console.status("Resolving entries via AnimeThemes..."):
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
        ranking_file=str(path),
        entries=resolved_entries,
    )

    write_lockfile(lockfile, lock_path)

    resolved_count = sum(1 for item in resolved_entries if item.resolved is not None)
    console.print(f"[green]OK[/] resolved {resolved_count}/{len(resolved_entries)} entries")
    console.print(f"[green]LOCKFILE[/] {lock_path}")

    for item in resolved_entries:
        if item.error:
            console.print(f"[red]#{item.rank}[/] {item.title}: {item.error}")
            continue

        if item.resolved is not None:
            console.print(
                f"[green]#{item.rank}[/] {item.title} -> "
                f"{item.resolved.video_basename} ({item.resolved.score:.2f})"
            )

        for warning in item.warnings:
            console.print(f"[yellow]#{item.rank} WARN[/] {warning}")

    if resolved_count != len(resolved_entries) and (not allow_partial or resolved_count == 0):
        raise typer.Exit(code=3)


@app.command()
def download(
    path: Path,
    accept_animethemes_terms: bool = typer.Option(
        False,
        "--accept-animethemes-terms",
        help="Accept AnimeThemes provider terms for remote media download.",
    ),
    include_audio: bool = typer.Option(
        False,
        "--include-audio",
        help="Also download separate audio files when available.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Ignore cache and re-download media.",
    ),
    cache_dir: Path | None = typer.Option(
        None,
        "--cache-dir",
        help="Override cache directory root.",
    ),
    no_verify_media: bool = typer.Option(
        False,
        "--no-verify-media",
        help="Skip ffprobe validation after download.",
    ),
) -> None:
    """Download media referenced by a lockfile into local cache."""
    if not accept_animethemes_terms:
        console.print(
            "[red]TERMS[/] AnimeThemes media download is opt-in. "
            "Re-run with --accept-animethemes-terms."
        )
        raise typer.Exit(code=3)

    _read_lockfile_or_exit(path)

    try:
        results = download_lockfile(
            path,
            cache_dir=cache_dir,
            include_audio=include_audio,
            force=force,
            verify_media=not no_verify_media,
        )
    except (DownloadError, MediaValidationError, FFprobeError, OSError) as exc:
        console.print(f"[red]DOWNLOAD[/] {exc}")
        raise typer.Exit(code=4) from exc

    console.print(f"[green]OK[/] prepared {len(results)} media files")

    for result in results:
        status = "CACHED" if result.from_cache else "DOWNLOADED"
        color = "green" if result.from_cache else "cyan"
        console.print(
            f"[{color}]{status}[/] {result.target.kind} {result.target.media_id}: "
            f"{result.path} ({_format_bytes(result.size)})"
        )

    console.print(f"[green]LOCKFILE[/] {path.resolve()}")


@highlight_app.command("detect")
def highlight_detect(
    path: Path,
    excerpt_seconds: float = typer.Option(
        15.0,
        "--excerpt-seconds",
        min=1.0,
        max=90.0,
        help="Target excerpt duration in seconds.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Recompute highlights and overwrite existing manual highlights.",
    ),
    cache_dir: Path | None = typer.Option(
        None,
        "--cache-dir",
        help="Override cache directory root.",
    ),
) -> None:
    """Detect or refresh highlights for a downloaded lockfile."""
    lockfile = _read_lockfile_or_exit(path)
    cache_root = default_media_cache_root(cache_dir)
    updated = False
    errors = 0

    for entry in lockfile.entries:
        resolved = entry.resolved

        if resolved is None:
            console.print(f"[red]#{entry.rank}[/] {entry.title}: unresolved entry")
            errors += 1
            continue

        if entry.highlight is not None and entry.highlight.method == "manual" and not force:
            console.print(f"[yellow]#{entry.rank}[/] {entry.title}: skipping manual highlight")
            continue

        if resolved.local_video_path is None:
            console.print(
                f"[red]#{entry.rank}[/] {entry.title}: missing local_video_path; run tao download"
            )
            errors += 1
            continue

        source = Path(resolved.local_video_path).expanduser()
        if not source.exists():
            console.print(f"[red]#{entry.rank}[/] {entry.title}: local source not found: {source}")
            errors += 1
            continue

        try:
            info = probe_media(source)
        except FFprobeError as exc:
            console.print(f"[red]#{entry.rank}[/] {entry.title}: ffprobe failed: {exc}")
            errors += 1
            continue

        if info.duration is None or info.duration <= 0:
            console.print(f"[red]#{entry.rank}[/] {entry.title}: invalid duration")
            errors += 1
            continue

        highlight = detect_highlight(
            source,
            info.duration,
            excerpt_seconds,
            cache_root=cache_root,
            video_id=resolved.video_id,
            provider=resolved.provider,
            force=force,
        )

        entry.highlight = highlight
        updated = True

        console.print(
            f"[green]#{entry.rank}[/] {entry.title}: "
            f"{highlight.start:.2f}s +{highlight.duration:.2f}s "
            f"({highlight.method}, confidence={highlight.confidence:.2f})"
        )

        for warning in highlight.warnings:
            console.print(f"[yellow]#{entry.rank} WARN[/] {warning}")

    if updated:
        write_lockfile(lockfile, path)
        console.print(f"[green]LOCKFILE[/] {path.resolve()}")

    if errors:
        console.print(f"[red]FAIL[/] highlight detect: {errors} entry errors")
        raise typer.Exit(code=3)

    console.print("[green]PASS[/] highlight detect")


@highlight_app.command("set")
def highlight_set(
    path: Path,
    rank: int = typer.Option(..., "--rank", "-r", min=1, help="Entry rank to update."),
    start: float = typer.Option(..., "--start", "-s", min=0.0, help="Highlight start in seconds."),
    duration: float = typer.Option(
        15.0,
        "--duration",
        "-d",
        min=0.1,
        help="Highlight duration in seconds.",
    ),
) -> None:
    """Set a manual highlight for one lockfile entry."""
    lockfile = _read_lockfile_or_exit(path)

    for entry in lockfile.entries:
        if entry.rank != rank:
            continue

        entry.highlight = Highlight(
            start=round(start, 3),
            duration=round(duration, 3),
            method="manual",
            confidence=1.0,
            warnings=[],
        )

        write_lockfile(lockfile, path)
        console.print(
            f"[green]OK[/] #{rank} {entry.title}: manual highlight {start:.2f}s +{duration:.2f}s"
        )
        console.print(f"[green]LOCKFILE[/] {path.resolve()}")
        return

    console.print(f"[red]MISSING[/] rank {rank} not found in lockfile")
    raise typer.Exit(code=2)


@highlight_app.command("show")
def highlight_show(path: Path) -> None:
    """Show highlights stored in a lockfile."""
    lockfile = _read_lockfile_or_exit(path)

    for entry in lockfile.entries:
        highlight = entry.highlight

        if highlight is None:
            console.print(f"[yellow]#{entry.rank}[/] {entry.title}: no highlight")
            continue

        console.print(
            f"[cyan]#{entry.rank}[/] {entry.title}: "
            f"{highlight.start:.2f}s +{highlight.duration:.2f}s "
            f"({highlight.method}, confidence={highlight.confidence:.2f})"
        )

        for warning in highlight.warnings:
            console.print(f"[yellow]#{entry.rank} WARN[/] {warning}")


@app.command()
def make(
    path: Path,
    accept_animethemes_terms: bool = typer.Option(
        False,
        "--accept-animethemes-terms",
        help="Accept AnimeThemes provider terms for one-shot resolution and download.",
    ),
    output: Path = typer.Option(
        Path("output") / "tao.mp4",
        "--output",
        "-o",
        help="Output video path.",
    ),
    lockfile: Path | None = typer.Option(
        None,
        "--lockfile",
        "-l",
        help="Lockfile path. Defaults to <output-stem>.lock.json beside the output.",
    ),
    first: int = typer.Option(
        10,
        "--first",
        min=1,
        max=100,
        help="Number of candidates to request per search query.",
    ),
    best_guess: bool = typer.Option(
        False,
        "--best-guess",
        help="Accept ambiguous or low-confidence matches with warnings instead of failing.",
    ),
    min_score: float = typer.Option(
        0.65,
        "--min-score",
        min=0.0,
        max=1.0,
        help="Minimum automatic acceptance score.",
    ),
    include_audio: bool = typer.Option(
        False,
        "--include-audio",
        help="Also download separate audio files when available.",
    ),
    force_download: bool = typer.Option(
        False,
        "--force-download",
        help="Ignore media cache and re-download media.",
    ),
    force_highlight: bool = typer.Option(
        False,
        "--force-highlight",
        help="Recompute highlights even if cached/manual highlights exist.",
    ),
    excerpt_seconds: float = typer.Option(
        15.0,
        "--excerpt-seconds",
        min=1.0,
        max=90.0,
        help="Excerpt duration for highlight detection.",
    ),
    cache_dir: Path | None = typer.Option(
        None,
        "--cache-dir",
        help="Override cache directory root.",
    ),
    no_verify_media: bool = typer.Option(
        False,
        "--no-verify-media",
        help="Skip ffprobe validation after download.",
    ),
    transition: Annotated[
        str | None,
        typer.Option(
            "--transition",
            help="Transition mode: none, fade, crossfade. Default: fade.",
        ),
    ] = None,
    transition_duration: Annotated[
        float | None,
        typer.Option(
            "--transition-duration",
            help="Transition duration in seconds. Default: 0.5.",
        ),
    ] = None,
) -> None:
    """Resolve, download, highlight and render a ranking in one command."""
    if not accept_animethemes_terms:
        console.print(
            "[red]TERMS[/] AnimeThemes one-shot make is opt-in. "
            "Re-run with --accept-animethemes-terms."
        )
        raise typer.Exit(code=3)

    if not path.exists():
        console.print(f"[red]MISSING[/] file: {path}")
        raise typer.Exit(code=2)

    if not path.is_file():
        console.print(f"[red]INVALID[/] not a file: {path}")
        raise typer.Exit(code=2)

    try:
        ranking = _load_ranking(path)
    except ValidationError as exc:
        console.print("[red]INVALID[/] ranking schema")
        for error in exc.errors():
            loc = ".".join(str(part) for part in error["loc"])
            console.print(f"  {loc}: {error['msg']}")
        raise typer.Exit(code=2) from exc
    except (ValueError, OSError, UnicodeDecodeError) as exc:
        console.print(f"[red]ERROR[/] {exc}")
        raise typer.Exit(code=2) from exc

    output_path = output.expanduser().resolve()

    ranking = ranking.model_copy(
        update={
            "output": _apply_transition_override(
                ranking.output,
                transition,
                transition_duration,
            )
        }
    )

    try:
        report = make_ranking(
            ranking,
            output_path,
            ranking_path=path,
            lockfile_path=lockfile,
            first=first,
            best_guess=best_guess,
            min_score=min_score,
            include_audio=include_audio,
            force_download=force_download,
            force_highlight=force_highlight,
            excerpt_seconds=excerpt_seconds,
            cache_dir=cache_dir,
            verify_media=not no_verify_media,
        )
    except AnimeThemesError as exc:
        console.print(f"[red]PROVIDER[/] {exc}")
        raise typer.Exit(code=3) from exc
    except SourceNotFoundError as exc:
        console.print(f"[red]SOURCE[/] {exc}")
        raise typer.Exit(code=4) from exc
    except HighlightError as exc:
        console.print(f"[red]HIGHLIGHT[/] {exc}")
        raise typer.Exit(code=5) from exc
    except (DownloadError, MediaValidationError, FFprobeError, OSError) as exc:
        console.print(f"[red]DOWNLOAD[/] {exc}")
        raise typer.Exit(code=4) from exc
    except RenderError as exc:
        console.print(f"[red]RENDER[/] {exc}")
        raise typer.Exit(code=5) from exc
    except (ValueError, UnicodeDecodeError) as exc:
        console.print(f"[red]ERROR[/] {exc}")
        raise typer.Exit(code=2) from exc

    report_path = output_path.parent / f"{output_path.stem}.make-report.json"
    report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    for stage in report.stages:
        colors = {
            "ok": "green",
            "failed": "red",
            "skipped": "yellow",
        }
        detail = f" - {stage.detail}" if stage.detail else ""
        duration = f" ({stage.duration_seconds:.2f}s)" if stage.duration_seconds is not None else ""
        console.print(
            f"[{colors[stage.status]}]{stage.status.upper()}[/] {stage.name}{detail}{duration}"
        )

    failed_resolve = next(
        (stage for stage in report.stages if stage.name == "resolve" and stage.status == "failed"),
        None,
    )

    if failed_resolve is not None:
        console.print(f"[red]RESOLVE[/] {failed_resolve.detail}")
        console.print(f"[red]REPORT[/] {report_path}")
        raise typer.Exit(code=3)

    console.print(f"[green]OK[/] made {report.entries_rendered}/{report.resolved_total} entries")
    console.print(f"[green]OUTPUT[/] {report.output_path}")
    console.print(f"[green]LOCKFILE[/] {report.lockfile_path}")
    console.print(f"[green]REPORT[/] {report_path}")

    if report.render_report is not None:
        for warning in report.render_report.warnings:
            console.print(f"[yellow]WARN[/] {warning}")

    for warning in report.warnings:
        if report.render_report is not None and warning in report.render_report.warnings:
            continue
        console.print(f"[yellow]WARN[/] {warning}")


@app.command()
def render(
    path: Path,
    output: Path = typer.Option(
        Path("output") / "tao.mp4",
        "--output",
        "-o",
        help="Output video path.",
    ),
    from_lockfile: bool = typer.Option(
        False,
        "--lockfile",
        help="Treat input path as a lockfile even if the filename does not end in .lock.json.",
    ),
    excerpt_seconds: float = typer.Option(
        15.0,
        "--excerpt-seconds",
        min=1.0,
        max=90.0,
        help="Excerpt duration when auto-detecting highlights from a lockfile.",
    ),
    force_highlight: bool = typer.Option(
        False,
        "--force-highlight",
        help="Recompute highlights even if cached/manual highlights exist.",
    ),
    cache_dir: Path | None = typer.Option(
        None,
        "--cache-dir",
        help="Override cache directory root.",
    ),
    transition: Annotated[
        str | None,
        typer.Option(
            "--transition",
            help="Transition mode: none, fade, crossfade. Default: fade.",
        ),
    ] = None,
    transition_duration: Annotated[
        float | None,
        typer.Option(
            "--transition-duration",
            help="Transition duration in seconds. Default: 0.5.",
        ),
    ] = None,
) -> None:
    """Render the final compilation video from local sources or a lockfile."""
    if not path.exists():
        console.print(f"[red]MISSING[/] file: {path}")
        raise typer.Exit(code=2)

    if not path.is_file():
        console.print(f"[red]INVALID[/] not a file: {path}")
        raise typer.Exit(code=2)

    output_path = output.expanduser().resolve()
    use_lockfile = from_lockfile or path.name.endswith(".lock.json")

    try:
        if use_lockfile:
            _read_lockfile_or_exit(path)
            output_config = _apply_transition_override(
                OutputConfig(),
                transition,
                transition_duration,
            )
            report = render_lockfile(
                path,
                output_path,
                excerpt_seconds=excerpt_seconds,
                cache_dir=cache_dir,
                force_highlight=force_highlight,
                output_config=output_config,
            )
        else:
            ranking = _load_ranking(path)
            ranking = ranking.model_copy(
                update={
                    "output": _apply_transition_override(
                        ranking.output,
                        transition,
                        transition_duration,
                    )
                }
            )
            report = render_ranking(ranking, output_path, ranking_path=path)
    except ValidationError as exc:
        console.print("[red]INVALID[/] input schema")
        for error in exc.errors():
            loc = ".".join(str(part) for part in error["loc"])
            console.print(f"  {loc}: {error['msg']}")
        raise typer.Exit(code=2) from exc
    except SourceNotFoundError as exc:
        console.print(f"[red]SOURCE[/] {exc}")
        raise typer.Exit(code=4) from exc
    except (RenderError, FFprobeError, OSError) as exc:
        console.print(f"[red]RENDER[/] {exc}")
        raise typer.Exit(code=5) from exc
    except (ValueError, UnicodeDecodeError) as exc:
        console.print(f"[red]ERROR[/] {exc}")
        raise typer.Exit(code=2) from exc

    report_path = output_path.parent / f"{output_path.stem}.report.json"
    report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    console.print(f"[green]OK[/] rendered {report.entries_rendered}/{report.entries_total} entries")
    console.print(f"[green]OUTPUT[/] {output_path}")
    console.print(f"[green]REPORT[/] {report_path}")

    for warning in report.warnings:
        console.print(f"[yellow]WARN[/] {warning}")


@app.command()
def summary(
    path: Path,
    fail_on_error: bool = typer.Option(
        False,
        "--fail-on-error",
        help="Exit with code 1 if any lockfile entry is unresolved or failed.",
    ),
) -> None:
    """Summarize resolution results from a lockfile."""
    lockfile = _read_lockfile_or_exit(path)
    rows, resolved_count, total = summarize_lockfile(lockfile)

    for row in rows:
        color = "green" if row.status == "OK" else "red"
        anime = f" | input_anime={row.anime}" if row.anime else ""
        console.print(f"[{color}]{row.status}[/] #{row.rank} {row.title}{anime} -> {row.detail}")

    console.print(f"[bold]resolved[/bold] {resolved_count}/{total}")

    if fail_on_error and resolved_count != total:
        raise typer.Exit(code=1)
