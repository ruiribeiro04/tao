from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from top_anime_openings.models import Ranking, RankingEntry

_RANK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*(\d+)\s*[.):]\s*(.+)$"),
    re.compile(r"^\s*(\d+)\s*([|;])\s*(.+)$"),
    re.compile(r"^\s*(\d+)\s+(.+)$"),
)

_RANK_ONLY = re.compile(r"^\s*\d+\s*[.):|;]?\s*$")
_SEPARATOR_ONLY = re.compile(r"^[\s\-|;:.()]+$")
_ENTRY_SEPARATOR = re.compile(r"\s*(?:\||;)\s*|\s+-\s+")


def _normalize_line(raw: str) -> str:
    line = unicodedata.normalize("NFKC", raw)
    line = line.replace("\u2013", "-").replace("\u2014", "-")
    line = re.sub(r"\s+", " ", line).strip()
    return line


def _extract_rank(line: str) -> tuple[int | None, str]:
    for pattern in _RANK_PATTERNS:
        match = pattern.match(line)
        if match is None:
            continue

        groups = match.groups()
        if len(groups) == 3:
            return int(groups[0]), groups[2].strip()

        return int(groups[0]), groups[1].strip()

    return None, line


def _parse_line(line: str, fallback_rank: int) -> RankingEntry | None:
    normalized = _normalize_line(line)

    if not normalized or normalized.startswith("#"):
        return None

    if _RANK_ONLY.match(normalized):
        raise ValueError("missing title")

    rank, remainder = _extract_rank(normalized)

    if not remainder or _SEPARATOR_ONLY.match(remainder):
        raise ValueError("missing title")

    parts = _ENTRY_SEPARATOR.split(remainder, maxsplit=1)
    title = parts[0].strip()
    anime = parts[1].strip() if len(parts) > 1 else None

    if not title:
        raise ValueError("missing title")

    return RankingEntry(
        rank=rank if rank is not None else fallback_rank,
        title=title,
        anime=anime,
    )


def parse_ranking_text(text: str) -> Ranking:
    entries: list[RankingEntry] = []

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        try:
            entry = _parse_line(raw_line, fallback_rank=len(entries) + 1)
        except ValueError as exc:
            raise ValueError(f"line {line_number}: {exc}") from exc

        if entry is not None:
            entries.append(entry)

    return Ranking(entries=entries)


def parse_ranking_file(path: Path) -> Ranking:
    return parse_ranking_text(path.read_text(encoding="utf-8"))


def load_ranking_json(path: Path) -> Ranking:
    return Ranking.model_validate_json(path.read_text(encoding="utf-8"))
