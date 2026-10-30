from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from top_anime_openings.animethemes import AnimeThemesClient
from top_anime_openings.cache import ApiCache
from top_anime_openings.errors import AnimeThemesError, AnimeThemesGraphQLError
from top_anime_openings.ratelimit import TokenBucketRateLimiter

SUCCESS_PAYLOAD: dict[str, Any] = {
    "data": {
        "search": {
            "videos": [
                {
                    "id": 1,
                    "basename": "Test-OP1.webm",
                    "link": "https://v.animethemes.moe/Test-OP1.webm",
                    "mimetype": "video/webm",
                    "resolution": 1080,
                    "size": 123,
                    "source": "BD",
                    "nc": True,
                    "animethemeentries": {
                        "nodes": [
                            {
                                "id": 1,
                                "version": 1,
                                "nsfw": False,
                                "spoiler": False,
                                "animetheme": {
                                    "id": 1,
                                    "type": "OP",
                                    "song": {
                                        "id": 1,
                                        "title": {"romaji": "Test"},
                                        "performances": [],
                                    },
                                    "anime": {
                                        "id": 1,
                                        "slug": "test",
                                        "title": {"romaji": "Test Anime"},
                                    },
                                },
                            }
                        ]
                    },
                }
            ]
        }
    }
}


def test_search_videos_parses_response_and_uses_cache(tmp_path: Path) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=SUCCESS_PAYLOAD)

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport)
    cache = ApiCache(root=tmp_path)
    client = AnimeThemesClient(
        http_client=http,
        cache=cache,
        rate_limiter=TokenBucketRateLimiter(capacity=10, refill_rate=10),
    )

    videos = client.search_videos("Test")
    assert calls == 1
    assert videos[0].basename == "Test-OP1.webm"

    videos_again = client.search_videos("Test")
    assert calls == 1
    assert videos_again[0].basename == "Test-OP1.webm"


def test_graphql_errors_raise_typed_error() -> None:
    payload = {"errors": [{"message": "Validation failed"}]}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    client = AnimeThemesClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        rate_limiter=TokenBucketRateLimiter(capacity=10, refill_rate=10),
    )

    with pytest.raises(AnimeThemesGraphQLError, match="Validation failed"):
        client.search_videos("Test")


def test_http_error_raises_typed_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    client = AnimeThemesClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        rate_limiter=TokenBucketRateLimiter(capacity=10, refill_rate=10),
    )

    with pytest.raises(AnimeThemesError):
        client.search_videos("Test")
