from __future__ import annotations

from pathlib import Path

from top_anime_openings.cache import ApiCache


def test_api_cache_roundtrip(tmp_path: Path) -> None:
    cache = ApiCache(root=tmp_path)
    payload = {"data": {"ok": True}}

    cache.set("query", {"a": 1, "b": 2}, payload)
    loaded = cache.get("query", {"b": 2, "a": 1})

    assert loaded == payload


def test_api_cache_miss_for_different_variables(tmp_path: Path) -> None:
    cache = ApiCache(root=tmp_path)
    cache.set("query", {"a": 1}, {"data": {}})

    assert cache.get("query", {"a": 2}) is None
