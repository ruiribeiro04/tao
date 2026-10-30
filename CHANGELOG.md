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
