from __future__ import annotations

import shutil
from pathlib import Path
from typing import Annotated

import typer
from platformdirs import user_cache_path
from pydantic import ValidationError
from rich.console import Console

from top_anime_openings import __version__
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
    ok = True

    for binary in ("ffmpeg", "ffprobe"):
        path = shutil.which(binary)
        if path is None:
            console.print(f"[red]MISSING[/red] {binary}")
            ok = False
        else:
            console.print(f"[green]OK[/green] {binary}: {path}")

    cache_dir = user_cache_path("tao", appauthor=False)
    console.print(f"[cyan]CACHE[/cyan] {cache_dir}")

    if not ok:
        console.print("[red]FAIL[/red] doctor: missing required binaries")
        raise typer.Exit(code=1)

    console.print("[green]PASS[/green] doctor")


@app.command()
def validate(path: Path) -> None:
    """Validate a ranking input file."""
    if not path.exists():
        console.print(f"[red]MISSING[/red] file: {path}")
        raise typer.Exit(code=2)

    if not path.is_file():
        console.print(f"[red]INVALID[/red] not a file: {path}")
        raise typer.Exit(code=2)

    try:
        if path.suffix.lower() == ".json":
            ranking = load_ranking_json(path)
        else:
            ranking = parse_ranking_file(path)
    except ValidationError as exc:
        console.print("[red]INVALID[/red] ranking schema")
        for error in exc.errors():
            loc = ".".join(str(part) for part in error["loc"])
            console.print(f"  {loc}: {error['msg']}")
        raise typer.Exit(code=2) from exc
    except (ValueError, OSError, UnicodeDecodeError) as exc:
        console.print(f"[red]ERROR[/red] {exc}")
        raise typer.Exit(code=2) from exc

    console.print(f"[green]OK[/green] parsed {len(ranking.entries)} entries")
    console.print(f"[bold]{ranking.title}[/bold]")

    for entry in ranking.entries:
        if entry.anime:
            console.print(f"[cyan]#{entry.rank}[/cyan] {entry.title} — {entry.anime}")
        else:
            console.print(f"[cyan]#{entry.rank}[/cyan] {entry.title}")


@app.command()
def resolve(path: Path) -> None:
    """Resolve ranking entries to concrete media sources."""
    console.print(f"[yellow]WARN[/yellow] resolve is not implemented yet. Target: {path}")
    raise typer.Exit(code=1)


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
    """Render the final compilation video."""
    console.print(
        f"[yellow]WARN[/yellow] render is not implemented yet. Input: {path}, output: {output}"
    )
    raise typer.Exit(code=1)
