from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console

from top_anime_openings import __version__
from top_anime_openings.doctor import run_doctor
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
        if path.suffix.lower() == ".json":
            ranking = load_ranking_json(path)
        else:
            ranking = parse_ranking_file(path)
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
def resolve(path: Path) -> None:
    """Resolve ranking entries to concrete media sources."""
    console.print(f"[yellow]WARN[/] resolve is not implemented yet. Target: {path}")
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
    console.print(f"[yellow]WARN[/] render is not implemented yet. Input: {path}, output: {output}")
    raise typer.Exit(code=1)
