from __future__ import annotations

from pathlib import Path

from top_anime_openings.lockfile import (
    Lockfile,
    ResolvedEntry,
    ResolvedOpening,
    default_lock_path,
    read_lockfile,
    write_lockfile,
)


def test_default_lock_path_for_txt(tmp_path: Path) -> None:
    path = tmp_path / "top3.txt"
    assert default_lock_path(path) == tmp_path / "top3.lock.json"


def test_default_lock_path_for_tao_json(tmp_path: Path) -> None:
    path = tmp_path / "top3.tao.json"
    assert default_lock_path(path) == tmp_path / "top3.tao.lock.json"


def test_lockfile_roundtrip(tmp_path: Path) -> None:
    lock_path = tmp_path / "top3.lock.json"

    lockfile = Lockfile(
        ranking_file="top3.txt",
        entries=[
            ResolvedEntry(
                rank=1,
                title="Gurenge",
                anime="Demon Slayer: Kimetsu no Yaiba",
                resolved=ResolvedOpening(
                    video_id=10628,
                    video_basename="KimetsuNoYaiba-OP1-NCBD1080.webm",
                    video_link="https://v.animethemes.moe/KimetsuNoYaiba-OP1-NCBD1080.webm",
                    song_title="Gurenge",
                    anime_title="Kimetsu no Yaiba",
                    artist_names=["LiSA"],
                    theme_type="OP",
                    score=0.94,
                ),
            )
        ],
    )

    write_lockfile(lockfile, lock_path)
    loaded = read_lockfile(lock_path)

    assert loaded.entries[0].resolved is not None
    assert loaded.entries[0].resolved.video_basename == "KimetsuNoYaiba-OP1-NCBD1080.webm"
    assert loaded.entries[0].resolved.score == 0.94
