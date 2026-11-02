# tao — Top Anime Openings

`tao` is a CLI tool to generate anime opening compilation videos from a simple user-provided ranking.

The goal is:

> input: a list of anime openings
> output: a single MP4 video with ranked excerpts, minimal overlay, intro, normalized audio, and reproducible cache

## Status

This repository is currently in **M8: one-shot make pipeline**.

Implemented:

- Nix development shell;
- `tao` CLI;
- `doctor` checks for ffmpeg/ffprobe, codecs, filters, fonts, cache and disk;
- TXT and JSON ranking validation;
- local source rendering from JSON with `source` paths;
- intro generation;
- segment normalization;
- audio loudness normalization;
- global ASS overlay with rank, anime title, OP number and song title;
- final MP4 composition;
- JSON render report;
- AnimeThemes GraphQL resolver;
- rate-limited API client;
- API response cache;
- candidate scoring;
- lockfile generation via `tao resolve`;
- robust media downloader via `tao download`;
- local media cache with atomic writes, file locks, resume support and metadata sidecars;
- optional ffprobe validation for downloaded media;
- optional separate audio download via `--include-audio`;
- pure-Python audio heuristic highlight detection;
- highlight cache per video;
- manual highlight override via `tao highlight set`;
- rendering directly from AnimeThemes lockfiles with per-segment highlights;
- render transitions: `none`, `fade`, `crossfade`;
- default transition mode `fade` with 0.5 second duration;
- CFR output enforcement to reduce concat FPS drift;
- one-shot `tao make` command orchestrating resolve, download, highlight and render;
- aggregate make report JSON;
- opt-in AnimeThemes terms acceptance;
- tests with synthetic media, mocked provider/download responses, highlight rendering, transitions and one-shot CLI guards.

Known limitations:

- intro title card is intentionally minimal;
- automatic highlight detection is heuristic-based and may need manual correction;
- crossfade changes total output duration by overlapping clips;
- `tao make` is sequential; render dominates runtime and is not yet parallelized or segment-cached.

Not implemented yet:

- batch hardening for 50-100 openings;
- richer intro motion graphics;
- TUI/wizard;
- community highlight registry;
- local library scanner.

## Requirements

For development:

- Nix with flakes enabled, optional but recommended;
- `uv`;
- Python 3.12+;
- `ffmpeg` and `ffprobe` for future media processing.

## Development

Enter the Nix development shell:

```bash
nix develop
```

Install dependencies:

```bash
uv sync --all-groups
```

Run the CLI:

```bash
uv run tao --help
uv run tao doctor
uv run tao validate examples/top3.txt
```

Run tests:

```bash
uv run pytest
```

Lint/type checks:

Inside the Nix dev shell, `ruff` is provided natively:

```bash
ruff format .
ruff check .
uv run mypy src
```

On non-Nix systems, you can usually use:

```bash
uv run ruff format .
uv run ruff check .
uv run mypy src
```

## Planned user workflow

Eventually, the intended workflow will be:

```bash
tao render minha-lista.txt \
  --accept-animethemes-terms \
  --output top10.mp4
```

Where `minha-lista.txt` can be as simple as:

```text
1. Gurenge - Demon Slayer: Kimetsu no Yaiba
2. unravel - Tokyo Ghoul
3. DREAM SOLISTER - Hibike! Euphonium
```

## Legal notice

This project does **not** host, bundle, or redistribute copyrighted anime audio/video content.

Remote providers are intended to be opt-in and must be used according to their terms. The user is responsible for ensuring they have the right to access, download, process, and use any media obtained through the tool.

See [`DISCLAIMER.md`](DISCLAIMER.md).
