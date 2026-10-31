from __future__ import annotations

import json
import math
import os
import sys
import tempfile
from array import array
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from top_anime_openings.errors import HighlightError
from top_anime_openings.ffmpeg import run_ffmpeg
from top_anime_openings.lockfile import Highlight

HIGHLIGHT_ALGORITHM_VERSION = "audio_heuristic_v1"
DEFAULT_EXCERPT_SECONDS = 15.0

_SAMPLE_RATE = 16000
_WINDOW_SECONDS = 0.25
_STEP_SECONDS = 0.25
_SILENCE_THRESHOLD = 0.05
_CONFIDENCE_THRESHOLD = 0.20
_EPS = 1e-12


class HighlightCache(BaseModel):
    model_config = ConfigDict(extra="ignore")

    video_id: int
    provider: str
    algorithm_version: str
    excerpt_seconds: float
    source_duration: float
    highlight: Highlight


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def highlight_cache_path(
    video_id: int,
    cache_root: Path,
    *,
    provider: str = "animethemes",
) -> Path:
    return cache_root / provider / "video" / str(video_id) / "highlight.json"


def load_cached_highlight(
    video_id: int,
    cache_root: Path,
    *,
    excerpt_seconds: float,
    source_duration: float,
    provider: str = "animethemes",
    algorithm_version: str = HIGHLIGHT_ALGORITHM_VERSION,
) -> Highlight | None:
    path = highlight_cache_path(video_id, cache_root, provider=provider)
    if not path.exists():
        return None

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cache = HighlightCache.model_validate(data)
    except (OSError, json.JSONDecodeError, ValueError):
        return None

    if cache.provider != provider:
        return None

    if cache.algorithm_version != algorithm_version:
        return None

    if abs(cache.excerpt_seconds - excerpt_seconds) > 0.01:
        return None

    if abs(cache.source_duration - source_duration) > 0.1:
        return None

    return cache.highlight


def save_cached_highlight(
    video_id: int,
    cache_root: Path,
    highlight: Highlight,
    *,
    excerpt_seconds: float,
    source_duration: float,
    provider: str = "animethemes",
    algorithm_version: str = HIGHLIGHT_ALGORITHM_VERSION,
) -> None:
    path = highlight_cache_path(video_id, cache_root, provider=provider)
    path.parent.mkdir(parents=True, exist_ok=True)

    cache = HighlightCache(
        video_id=video_id,
        provider=provider,
        algorithm_version=algorithm_version,
        excerpt_seconds=excerpt_seconds,
        source_duration=source_duration,
        highlight=highlight,
    )

    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(cache.model_dump_json(indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _extract_audio_pcm(video_path: Path, pcm_path: Path) -> None:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(_SAMPLE_RATE),
        "-f",
        "s16le",
        str(pcm_path),
    ]

    run_ffmpeg(cmd)


def _read_pcm(pcm_path: Path) -> array[int]:
    data = pcm_path.read_bytes()

    if len(data) % 2:
        data = data[:-1]

    samples = array("h")
    samples.frombytes(data)

    if sys.byteorder != "little":
        samples.byteswap()

    return samples


def _rms_windows(samples: array[int]) -> list[float]:
    window = max(1, round(_SAMPLE_RATE * _WINDOW_SECONDS))

    if not samples:
        return []

    rms: list[float] = []

    for start in range(0, len(samples), window):
        end = min(start + window, len(samples))

        if start >= end:
            rms.append(0.0)
            continue

        total = 0

        for index in range(start, end):
            value = samples[index]
            total += value * value

        rms.append(math.sqrt(total / (end - start)) / 32768.0)

    return rms


def _normalize_values(values: list[float]) -> list[float]:
    if not values:
        return []

    max_value = max(values)

    if max_value <= _EPS:
        return [0.0 for _ in values]

    return [value / max_value for value in values]


def _onset_values(values: list[float]) -> list[float]:
    if not values:
        return []

    onsets = [0.0]
    previous = values[0]

    for value in values[1:]:
        onsets.append(max(0.0, value - previous))
        previous = value

    return onsets


def _search_bounds(duration: float, excerpt_seconds: float) -> tuple[float, float, bool]:
    if duration <= excerpt_seconds:
        return 0.0, duration, True

    min_start = min(8.0, max(0.0, duration * 0.05))
    max_start = max(min_start, duration - excerpt_seconds - 5.0)

    if max_start < min_start:
        max_start = min_start

    return min_start, max_start, False


def _fallback_highlight(
    duration: float,
    excerpt_seconds: float,
    min_start: float,
    max_start: float,
    warnings: list[str],
) -> Highlight:
    start = min(max(duration * 0.30, min_start), max_start)

    return Highlight(
        start=round(start, 3),
        duration=round(excerpt_seconds, 3),
        method="fallback_center",
        confidence=0.0,
        warnings=list(warnings),
    )


def _prefix_sums(values: list[float]) -> list[float]:
    prefix = [0.0]
    total = 0.0

    for value in values:
        total += value
        prefix.append(total)

    return prefix


def _prefix_mean(prefix: list[float], start: int, end: int) -> float:
    count = max(1, end - start)
    return (prefix[end] - prefix[start]) / count


def _score_windows(
    energy_norm: list[float],
    onset_norm: list[float],
    silence_ratio: float,
    duration: float,
    excerpt_seconds: float,
    min_start: float,
    max_start: float,
) -> list[tuple[float, float]]:
    window_frames = max(1, round(excerpt_seconds / _WINDOW_SECONDS))
    step_frames = max(1, round(_STEP_SECONDS / _WINDOW_SECONDS))

    if len(energy_norm) < window_frames:
        return []

    max_start_frame = len(energy_norm) - window_frames
    min_frame = max(0, math.ceil(min_start / _WINDOW_SECONDS))
    max_frame = min(max_start_frame, math.floor(max_start / _WINDOW_SECONDS))

    if max_frame < min_frame:
        return []

    energy_prefix = _prefix_sums(energy_norm)
    onset_prefix = _prefix_sums(onset_norm)

    preferred = duration * 0.45
    range_span = max(1.0, max_start - min_start)

    results: list[tuple[float, float]] = []

    for frame_index in range(min_frame, max_frame + 1, step_frames):
        start = frame_index * _WINDOW_SECONDS
        end_frame = frame_index + window_frames

        mean_energy = _prefix_mean(energy_prefix, frame_index, end_frame)
        mean_onset = _prefix_mean(onset_prefix, frame_index, end_frame)

        edge_distance = max(0.0, min(start - min_start, max_start - start))
        edge_penalty = max(0.0, (2.0 - edge_distance) / 2.0) if edge_distance < 2.0 else 0.0

        early_limit = duration * 0.25
        early_penalty = 0.0

        if early_limit > 0 and start < early_limit:
            early_penalty = max(0.0, (early_limit - start) / early_limit)

        position_penalty = abs(start - preferred) / range_span

        score = (
            0.55 * mean_energy
            + 0.25 * mean_onset
            - 0.10 * silence_ratio
            - 0.05 * edge_penalty
            - 0.05 * early_penalty
            - 0.03 * position_penalty
        )

        results.append((start, score))

    return results


def detect_highlight(
    video_path: Path,
    duration: float,
    excerpt_seconds: float = DEFAULT_EXCERPT_SECONDS,
    *,
    cache_root: Path | None = None,
    video_id: int | None = None,
    provider: str = "animethemes",
    force: bool = False,
    algorithm_version: str = HIGHLIGHT_ALGORITHM_VERSION,
) -> Highlight:
    if excerpt_seconds <= 0:
        raise ValueError("excerpt_seconds must be positive")

    if duration <= 0:
        raise HighlightError("cannot detect highlight for media with non-positive duration")

    if duration <= excerpt_seconds:
        return Highlight(
            start=0.0,
            duration=round(duration, 3),
            method="full_source",
            confidence=1.0,
            warnings=[],
        )

    if cache_root is not None and video_id is not None and not force:
        cached = load_cached_highlight(
            video_id,
            cache_root,
            excerpt_seconds=excerpt_seconds,
            source_duration=duration,
            provider=provider,
            algorithm_version=algorithm_version,
        )
        if cached is not None:
            return cached

    min_start, max_start, is_full = _search_bounds(duration, excerpt_seconds)

    if is_full:
        return Highlight(
            start=0.0,
            duration=round(duration, 3),
            method="full_source",
            confidence=1.0,
            warnings=[],
        )

    warnings: list[str] = []
    extraction_ok = False

    with tempfile.TemporaryDirectory(prefix="tao-highlight-") as tmp:
        pcm_path = Path(tmp) / "audio.pcm"

        try:
            _extract_audio_pcm(video_path, pcm_path)
            extraction_ok = True
        except Exception as exc:
            warnings.append(f"audio extraction failed: {exc}")
            return _fallback_highlight(
                duration,
                excerpt_seconds,
                min_start,
                max_start,
                warnings,
            )

        if not pcm_path.exists() or pcm_path.stat().st_size == 0:
            warnings.append("audio extraction produced empty output")
            return _fallback_highlight(
                duration,
                excerpt_seconds,
                min_start,
                max_start,
                warnings,
            )

        samples = _read_pcm(pcm_path)

    rms = _rms_windows(samples)

    if not rms:
        warnings.append("no audio frames were analyzed")
        return _fallback_highlight(
            duration,
            excerpt_seconds,
            min_start,
            max_start,
            warnings,
        )

    energy_norm = _normalize_values(rms)
    onset_norm = _normalize_values(_onset_values(rms))

    max_rms = max(rms)

    if max_rms <= _EPS:
        silence_ratio = 1.0
    else:
        threshold = _SILENCE_THRESHOLD * max_rms
        silence_ratio = sum(1 for value in rms if value < threshold) / len(rms)

    scored = _score_windows(
        energy_norm,
        onset_norm,
        silence_ratio,
        duration,
        excerpt_seconds,
        min_start,
        max_start,
    )

    if not scored:
        warnings.append("no viable highlight windows found")
        highlight = _fallback_highlight(
            duration,
            excerpt_seconds,
            min_start,
            max_start,
            warnings,
        )
    else:
        scored.sort(key=lambda item: item[1], reverse=True)
        best_start, best_score = scored[0]

        if len(scored) > 1:
            scores = [score for _, score in scored]
            mean_score = sum(scores) / len(scores)
            if mean_score <= _EPS:
                confidence = 0.0
            else:
                lift = (best_score - mean_score) / mean_score
                confidence = clamp01(lift / 0.40)
        else:
            confidence = 0.5

        if confidence < _CONFIDENCE_THRESHOLD:
            warnings.append(
                f"low highlight confidence: {confidence:.2f}; using deterministic fallback"
            )
            highlight = _fallback_highlight(
                duration,
                excerpt_seconds,
                min_start,
                max_start,
                warnings,
            )
        else:
            highlight = Highlight(
                start=round(best_start, 3),
                duration=round(excerpt_seconds, 3),
                method=algorithm_version,
                confidence=round(confidence, 3),
                warnings=list(warnings),
            )

    if extraction_ok and cache_root is not None and video_id is not None:
        save_cached_highlight(
            video_id,
            cache_root,
            highlight,
            excerpt_seconds=excerpt_seconds,
            source_duration=duration,
            provider=provider,
            algorithm_version=algorithm_version,
        )

    return highlight
