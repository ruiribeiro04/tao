from __future__ import annotations

from typing import Any

from top_anime_openings.animethemes import (
    AnimeThemesVideo,
    resolve_entry,
    video_to_resolved,
)
from top_anime_openings.models import RankingEntry


def _video(
    *,
    video_id: int,
    basename: str,
    resolution: int,
    source: str,
    nc: bool,
    version: int,
    song_title: str,
    anime_title: str,
    anime_slug: str,
    theme_type: str = "OP",
) -> AnimeThemesVideo:
    payload: dict[str, Any] = {
        "id": video_id,
        "basename": basename,
        "link": f"https://v.animethemes.moe/{basename}",
        "mimetype": "video/webm",
        "resolution": resolution,
        "size": 50_000_000,
        "source": source,
        "nc": nc,
        "subbed": False,
        "uncen": False,
        "overlap": "NONE",
        "lyrics": False,
        "animethemeentries": {
            "nodes": [
                {
                    "id": video_id + 1000,
                    "version": version,
                    "nsfw": False,
                    "spoiler": False,
                    "notes": None,
                    "animetheme": {
                        "id": video_id,
                        "type": theme_type,
                        "sequence": None,
                        "slug": "OP1",
                        "song": {
                            "id": video_id,
                            "title": {"romaji": song_title, "native": None},
                            "performances": [
                                {
                                    "artist": {
                                        "id": 1,
                                        "slug": "lisa",
                                        "name": {"main": "LiSA", "native": "LiSA"},
                                    }
                                }
                            ],
                        },
                        "anime": {
                            "id": 1,
                            "slug": anime_slug,
                            "title": {"romaji": anime_title, "native": None},
                        },
                    },
                }
            ]
        },
    }
    return AnimeThemesVideo.model_validate(payload)


class FakeClient:
    def __init__(self, videos: list[AnimeThemesVideo]) -> None:
        self.videos = videos

    def search_videos(self, search: str, first: int = 10) -> list[AnimeThemesVideo]:
        return self.videos


def test_video_to_resolved_prefers_nc_bluray_1080p_version_1() -> None:
    entry = RankingEntry(
        rank=1,
        title="Gurenge",
        anime="Demon Slayer: Kimetsu no Yaiba",
    )

    web_v4 = _video(
        video_id=10632,
        basename="KimetsuNoYaiba-OP1v4.webm",
        resolution=720,
        source="WEB",
        nc=False,
        version=4,
        song_title="Gurenge",
        anime_title="Kimetsu no Yaiba",
        anime_slug="kimetsu_no_yaiba",
    )
    bd_nc_v1 = _video(
        video_id=10628,
        basename="KimetsuNoYaiba-OP1-NCBD1080.webm",
        resolution=1080,
        source="BD",
        nc=True,
        version=1,
        song_title="Gurenge",
        anime_title="Kimetsu no Yaiba",
        anime_slug="kimetsu_no_yaiba",
    )

    resolved_web = video_to_resolved(web_v4, entry)
    resolved_bd = video_to_resolved(bd_nc_v1, entry)

    assert resolved_web is not None
    assert resolved_bd is not None
    assert resolved_bd.score > resolved_web.score
    assert resolved_bd.video_basename == "KimetsuNoYaiba-OP1-NCBD1080.webm"


def test_video_to_resolved_excludes_endings() -> None:
    entry = RankingEntry(
        rank=3,
        title="DREAM SOLISTER",
        anime="Hibike! Euphonium",
    )

    ed = _video(
        video_id=6125,
        basename="HibikeEuphonium-ED3.webm",
        resolution=1080,
        source="BD",
        nc=False,
        version=1,
        song_title="DREAM SOLISTER ~Wind Orchestra ver.~",
        anime_title="Hibike! Euphonium",
        anime_slug="hibike_euphonium",
        theme_type="ED",
    )

    assert video_to_resolved(ed, entry) is None


def test_resolve_entry_uses_fake_client_and_selects_best() -> None:
    entry = RankingEntry(
        rank=1,
        title="Gurenge",
        anime="Demon Slayer: Kimetsu no Yaiba",
    )

    videos = [
        _video(
            video_id=10632,
            basename="KimetsuNoYaiba-OP1v4.webm",
            resolution=720,
            source="WEB",
            nc=False,
            version=4,
            song_title="Gurenge",
            anime_title="Kimetsu no Yaiba",
            anime_slug="kimetsu_no_yaiba",
        ),
        _video(
            video_id=10628,
            basename="KimetsuNoYaiba-OP1-NCBD1080.webm",
            resolution=1080,
            source="BD",
            nc=True,
            version=1,
            song_title="Gurenge",
            anime_title="Kimetsu no Yaiba",
            anime_slug="kimetsu_no_yaiba",
        ),
    ]

    resolved = resolve_entry(entry, FakeClient(videos))  # type: ignore[arg-type]

    assert resolved.resolved is not None
    assert resolved.resolved.video_basename == "KimetsuNoYaiba-OP1-NCBD1080.webm"
    assert resolved.error is None
