# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] - 2026-12-23

First complete version.

### Added

- An app in the browser, in Portuguese and English: write the list, check the matches, watch the finished video. It opens with `tao` or by double-clicking an `Iniciar` file.
- Choosing another opening by hand, using a video from the computer, and picking the moment an excerpt starts.
- Videos designed around the openings: a title over their own pictures, positions cut out of a colour taken from each one, and a countdown that rolls to number one.
- Artist, studio, season and opening number on screen.
- Complete openings, countdown order and 720p.
- English and Japanese song titles are recognised with the help of MusicBrainz.
- `Anime OP4` counts openings across seasons when needed.
- ffmpeg is included.
- Standalone programs for Windows, Mac and Linux.

### Changed

- Captions use the official names instead of what was typed.
- The video keeps the frame rate of most of its openings and is encoded once instead of twice.
- `tao make` takes over from `download`, `highlight`, `render`, `validate` and `summary`; `tao resolve` still writes a file that can be edited. Lockfiles of earlier versions have to be created again.
- The AnimeThemes terms are accepted once.
- `--include-audio` is gone: the separate audio was never used.

### Fixed

- Most openings were not found, because only the names of video files were searched.
- The title of the ranking was ignored in the video.
- Lines starting with `#1` were dropped as comments, and titles such as `86` were read as positions.
- Long videos failed after 30 minutes of rendering.
