# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Project foundation.
- Nix development shell.
- Python package scaffold.
- Basic `tao` CLI.
- `doctor` command for local tool checks.
- Placeholder `validate`, `resolve`, and `render` commands.
- Example ranking file.
- Legal disclaimer and MIT license.
- Ranking TXT/JSON parser and validation.
- Real `doctor` checks for ffmpeg capabilities, fonts, cache and disk.
- `ffprobe` wrapper and synthetic media integration tests.
- Local render vertical slice: intro, normalized segments, ASS overlay, concat final and JSON report.
- Example local ranking and synthetic media generation script.
- AnimeThemes GraphQL resolver.
- Rate limiter and API response cache.
- Candidate scoring for OP themes.
- Lockfile generation via `tao resolve`.
- Opt-in AnimeThemes terms acceptance.
- Tests for provider client, scoring, cache, rate limiting and lockfiles.
- Robust media downloader via `tao download`.
- Local media cache with atomic writes, file locks, resume support and metadata sidecars.
- Optional ffprobe validation for downloaded media.
- Optional separate audio download via `--include-audio`.
- Lockfile local path tracking for downloaded video/audio.
- Tests for downloader, cache behavior, resume, validation and CLI download guards.
- Pure-Python audio heuristic highlight detection with robust confidence scoring.
- Highlight cache per video and manual override via `tao highlight set`.
- `tao highlight detect` / `show` / `set` commands.
- Rendering directly from AnimeThemes lockfiles with per-segment highlights.
- Richer ASS overlay with rank, anime title, OP number and song title.
- Tests for highlight detection, overlay, CLI highlight commands and lockfile rendering.
- One-shot `tao make` pipeline orchestrating resolve, download, highlight and render.
- Aggregate make report JSON with per-stage timing and status.
- CLI guards for terms and missing input in `tao make`.
- Tests for make report model and CLI make guards.

- Pure-Python audio heuristic highlight detection with robust confidence scoring.
- Highlight cache per video and manual override via `tao highlight set`.
- `tao highlight detect` / `show` / `set` commands.
- Rendering directly from AnimeThemes lockfiles with per-segment highlights.
- Richer ASS overlay with rank, anime title, OP number and song title.
- Render transitions: `none`, `fade`, and `crossfade`.
- Default fade duration of 0.5 seconds.
- Crossfade support using ffmpeg `xfade` and `acrossfade`.
- Overlay timing adjusted for transitions.
- CFR output enforcement to reduce concat FPS drift.
- Tests for highlight detection, overlay, CLI highlight commands, lockfile rendering, transition configuration, overlay transition delay, and crossfade duration math.
