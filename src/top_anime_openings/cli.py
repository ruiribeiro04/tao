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
from top_anime_openings.download import download_lockfile
from top_anime_openings.errors import (
    AnimeThemesError,
    DownloadError,
    MediaValidationError,
    RenderError,
    SourceNotFoundError,
)
from top_anime_openings.ffprobe import FFprobeError
from top_anime_openings.lockfile import (
    Lockfile,
    ResolvedEntry,
    default_lock_path,
    read_lockfile,
    write_lockfile,
)
from top_anime_openings.models import Ranking
from top_anime_openings.pipeline import render_ranking
from top_anime_openings.ratelimit import TokenBucketRateLimiter
from top_anime_openings.text import load_ranking_json, parse_ranking_file

app = typer.Typer(
    help="Generate Top Anime Openings compilation videos.",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)
console = Console()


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

    if resolved_count != len(resolved_entries):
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

    if not path.exists():
        console.print(f"[red]MISSING[/] file: {path}")
        raise typer.Exit(code=2)

    if not path.is_file():
        console.print(f"[red]INVALID[/] not a file: {path}")
        raise typer.Exit(code=2)

    try:
        read_lockfile(path)
    except ValidationError as exc:
        console.print("[red]INVALID[/] lockfile schema. Run tao resolve first.")
        for error in exc.errors():
            loc = ".".join(str(part) for part in error["loc"])
            console.print(f"  {loc}: {error['msg']}")
        raise typer.Exit(code=2) from exc
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        console.print(f"[red]INVALID[/] lockfile: {exc}. Run tao resolve first.")
        raise typer.Exit(code=2) from exc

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


@app.command()
def render(
    path: Path,
    output: Path = typer.Option(
        Path("output") / "tao.mp4",
        "--output",
        "-o",
        help="Output video path.",
    ),
) -> None:
    """Render the final compilation video from local sources."""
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

    try:
        report = render_ranking(ranking, output_path, ranking_path=path)
    except SourceNotFoundError as exc:
        console.print(f"[red]SOURCE[/] {exc}")
        raise typer.Exit(code=4) from exc
    except (RenderError, FFprobeError, OSError) as exc:
        console.print(f"[red]RENDER[/] {exc}")
        raise typer.Exit(code=5) from exc

    report_path = output_path.parent / f"{output_path.stem}.report.json"
    report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    console.print(f"[green]OK[/] rendered {report.entries_rendered}/{report.entries_total} entries")
    console.print(f"[green]OUTPUT[/] {output_path}")
    console.print(f"[green]REPORT[/] {report_path}")

    for warning in report.warnings:
        console.print(f"[yellow]WARN[/] {warning}")
