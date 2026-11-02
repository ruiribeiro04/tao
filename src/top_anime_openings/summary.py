from __future__ import annotations

from dataclasses import dataclass

from top_anime_openings.lockfile import Lockfile


@dataclass(frozen=True)
class SummaryRow:
    rank: int
    title: str
    anime: str | None
    status: str
    detail: str


def summarize_lockfile(lockfile: Lockfile) -> tuple[list[SummaryRow], int, int]:
    rows: list[SummaryRow] = []
    resolved_count = 0

    for entry in lockfile.entries:
        resolved = entry.resolved

        if resolved is None:
            rows.append(
                SummaryRow(
                    rank=entry.rank,
                    title=entry.title,
                    anime=entry.anime,
                    status="FAIL",
                    detail=entry.error or "Unresolved entry.",
                )
            )
            continue

        resolved_count += 1

        bits = [
            resolved.video_basename,
            f"score={resolved.score:.2f}",
        ]

        if resolved.song_title:
            bits.append(f"song={resolved.song_title}")

        if resolved.anime_title:
            bits.append(f"anime={resolved.anime_title}")

        if resolved.theme_type:
            bits.append(f"type={resolved.theme_type}")

        rows.append(
            SummaryRow(
                rank=entry.rank,
                title=entry.title,
                anime=entry.anime,
                status="OK",
                detail=" | ".join(bits),
            )
        )

    return rows, resolved_count, len(lockfile.entries)
