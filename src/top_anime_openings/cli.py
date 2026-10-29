from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console

from top_anime_openings import __version__
from top_anime_openings.doctor import run_doctor
from top_anime_openings.errors import RenderError, SourceNotFoundError
from top_anime_openings.ffprobe import FFprobeError
from top_anime_openings.models import Ranking
from top_anime_openings.pipeline import render_ranking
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
