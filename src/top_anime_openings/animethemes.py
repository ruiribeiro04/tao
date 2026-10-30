from __future__ import annotations

import difflib
import math
import re
import unicodedata
from pathlib import Path
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field

from top_anime_openings import __version__
from top_anime_openings.cache import ApiCache
from top_anime_openings.errors import (
    AnimeThemesError,
    AnimeThemesGraphQLError,
    AnimeThemesHTTPError,
)
from top_anime_openings.lockfile import ResolvedEntry, ResolvedOpening
from top_anime_openings.models import RankingEntry
from top_anime_openings.ratelimit import TokenBucketRateLimiter

DEFAULT_ENDPOINT = "https://graphql.animethemes.moe/"
DEFAULT_USER_AGENT = f"tao/{__version__} (+https://github.com/vde-maga/tao)"

ResponseT = TypeVar("ResponseT", bound=BaseModel)


class GraphQLErrorLocation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    line: int | None = None
    column: int | None = None


class GraphQLError(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: str
    locations: list[GraphQLErrorLocation] = Field(default_factory=list)
    path: list[Any] | None = None
    extensions: dict[str, Any] | None = None


class Title(BaseModel):
    model_config = ConfigDict(extra="ignore")

    romaji: str | None = None
    native: str | None = None


class ArtistName(BaseModel):
    model_config = ConfigDict(extra="ignore")

    main: str | None = None
    native: str | None = None


class ArtistRef(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    slug: str | None = None
    name: ArtistName | None = None


class PerformanceRef(BaseModel):
    model_config = ConfigDict(extra="ignore")

    artist: ArtistRef | None = None


class SongRef(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    title: Title | None = None
    performances: list[PerformanceRef] = Field(default_factory=list)


class AnimeRef(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    slug: str | None = None
    title: Title | None = None


class AnimeThemeRef(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    type: str | None = None
    sequence: int | None = None
    slug: str | None = None
    song: SongRef | None = None
    anime: AnimeRef | None = None


class AnimeThemeEntryRef(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    version: int | None = None
    nsfw: bool | None = None
    spoiler: bool | None = None
    notes: str | None = None
    animetheme: AnimeThemeRef | None = None


class AnimeThemeEntryConnection(BaseModel):
    model_config = ConfigDict(extra="ignore")

    nodes: list[AnimeThemeEntryRef] = Field(default_factory=list)


class AnimeThemesAudio(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    basename: str | None = None
    filename: str | None = None
    path: str | None = None
    link: str | None = None
    mimetype: str | None = None
    size: int | None = None


class AnimeThemesVideoScript(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    path: str | None = None
    link: str | None = None


class AnimeThemesVideo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int
    basename: str
    filename: str | None = None
    path: str | None = None
    link: str
    mimetype: str | None = None
    resolution: int | None = None
    size: int | None = None
    source: str | None = None
    subbed: bool | None = None
    uncen: bool | None = None
    nc: bool | None = None
    overlap: str | None = None
    lyrics: bool | None = None

    audio: AnimeThemesAudio | None = None
    videoscript: AnimeThemesVideoScript | None = None
    animethemeentries: AnimeThemeEntryConnection | None = None


class SearchPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    videos: list[AnimeThemesVideo] = Field(default_factory=list)


class SearchResponseData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    search: SearchPayload | None = None


class SearchResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    data: SearchResponseData | None = None
    errors: list[GraphQLError] | None = None


class VideoPaginationData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    data: list[AnimeThemesVideo] = Field(default_factory=list)


class VideoPaginationResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    data: VideoPaginationData | None = None
    errors: list[GraphQLError] | None = None


SEARCH_OPENING_CANDIDATES = """
query SearchOpeningCandidates($search: String!, $first: Int = 10) {
  search(search: $search, first: $first) {
    videos {
      id
      basename
      filename
      path
      link
      mimetype
      resolution
      size
      source
      subbed
      uncen
      nc
      overlap
      lyrics

      audio {
        id
        basename
        filename
        path
        link
        mimetype
        size
      }

      videoscript {
        id
        path
        link
      }

      animethemeentries {
        nodes {
          id
          version
          nsfw
          spoiler
          notes

          animetheme {
            id
            type
            sequence
            slug

            song {
              id
              title {
                romaji
                native
              }
              performances {
                artist {
                  id
                  slug
                  name {
                    main
                    native
                  }
                }
              }
            }

            anime {
              id
              slug
              title {
                romaji
                native
              }
            }
          }
        }
      }
    }
  }
}
"""


VIDEO_BY_BASENAME = """
query VideoByBasename($basename: String!, $first: Int = 1) {
  videoPagination(basename: $basename, first: $first) {
    data {
      id
      basename
      filename
      path
      link
      mimetype
      resolution
      size
      source
      subbed
      uncen
      nc
      overlap
      lyrics

      audio {
        id
        basename
        filename
        path
        link
        mimetype
        size
      }

      videoscript {
        id
        path
        link
      }

      animethemeentries {
        nodes {
          id
          version
          nsfw
          spoiler
          notes

          animetheme {
            id
            type
            sequence
            slug

            song {
              id
              title {
                romaji
                native
              }
              performances {
                artist {
                  id
                  slug
                  name {
                    main
                    native
                  }
                }
              }
            }

            anime {
              id
              slug
              title {
                romaji
                native
              }
            }
          }
        }
      }
    }
  }
}
"""


class AnimeThemesClient:
    def __init__(
        self,
        *,
        endpoint: str = DEFAULT_ENDPOINT,
        rate_limiter: TokenBucketRateLimiter | None = None,
        cache: ApiCache | None = None,
        http_client: httpx.Client | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self.endpoint = endpoint
        self.rate_limiter = rate_limiter or TokenBucketRateLimiter()
        self.cache = cache
        self.user_agent = user_agent
        self._http = http_client or httpx.Client(timeout=30.0)
        self._owns_http = http_client is None

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> AnimeThemesClient:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def _post(
        self,
        query: str,
        variables: dict[str, Any],
        response_model: type[ResponseT],
    ) -> ResponseT:
        if self.cache is not None:
            cached = self.cache.get(query, variables)
            if cached is not None:
                return response_model.model_validate(cached)

        self.rate_limiter.acquire()

        try:
            response = self._http.post(
                self.endpoint,
                json={"query": query, "variables": variables},
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/graphql-response+json, application/json",
                    "User-Agent": self.user_agent,
                },
            )
        except httpx.HTTPError as exc:
            raise AnimeThemesError(f"AnimeThemes request failed: {exc}") from exc

        if response.status_code >= 400:
            raise AnimeThemesHTTPError(
                f"AnimeThemes API returned HTTP {response.status_code}",
                response.status_code,
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise AnimeThemesError("AnimeThemes API returned invalid JSON") from exc

        if not isinstance(payload, dict):
            raise AnimeThemesError("AnimeThemes API response was not a JSON object")

        errors = payload.get("errors")
        if isinstance(errors, list) and errors:
            first = errors[0]
            message = first.get("message") if isinstance(first, dict) else str(first)
            error_dicts = [item for item in errors if isinstance(item, dict)]
            raise AnimeThemesGraphQLError(str(message), errors=error_dicts)

        if self.cache is not None:
            self.cache.set(query, variables, payload)

        return response_model.model_validate(payload)

    def search_videos(self, search: str, first: int = 10) -> list[AnimeThemesVideo]:
        response = self._post(
            SEARCH_OPENING_CANDIDATES,
            {"search": search, "first": first},
            SearchResponse,
        )
        if response.data is None or response.data.search is None:
            return []
        return response.data.search.videos

    def video_by_basename(self, basename: str) -> AnimeThemesVideo | None:
        response = self._post(
            VIDEO_BY_BASENAME,
            {"basename": basename, "first": 1},
            VideoPaginationResponse,
        )
        if response.data is None or not response.data.data:
            return None
        return response.data.data[0]


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _normalize_text(value: str | None) -> str:
    if not value:
        return ""

    text = unicodedata.normalize("NFKC", value)
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _similarity(left: str | None, right: str | None) -> float:
    a = _normalize_text(left)
    b = _normalize_text(right)

    if not a or not b:
        return 0.0

    if a == b:
        return 1.0

    ratio = difflib.SequenceMatcher(None, a, b).ratio()

    a_tokens = set(a.split())
    b_tokens = set(b.split())

    if a_tokens and b_tokens:
        intersection = len(a_tokens & b_tokens)
        union = len(a_tokens | b_tokens)
        smallest = min(len(a_tokens), len(b_tokens))

        jaccard = intersection / union if union else 0.0
        containment = intersection / smallest if smallest else 0.0
        token_score = max(jaccard, containment)
    else:
        token_score = 0.0

    return _clamp01(max(ratio, 0.65 * ratio + 0.35 * token_score))


_BASENAME_RE = re.compile(
    r"^(?P<anime>.+?)-(?P<type>OP|ED|IN)(?P<sequence>\d+)?(?:v(?P<version>\d+))?(?:-(?P<flags>[A-Z0-9]+))?$"
)


def _camel_to_words(value: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", " ", value).strip()


def _parse_basename(basename: str) -> dict[str, str | int | None]:
    stem = Path(basename).stem
    match = _BASENAME_RE.match(stem)
    if not match:
        return {}

    sequence = match.group("sequence")
    version = match.group("version")

    return {
        "anime_hint": _camel_to_words(match.group("anime") or ""),
        "type_hint": match.group("type"),
        "sequence_hint": int(sequence) if sequence else None,
        "version_hint": int(version) if version else None,
        "flags_hint": match.group("flags"),
    }


SOURCE_SCORES = {
    "BD": 1.00,
    "RAW": 0.95,
    "WEB": 0.80,
    "DVD": 0.65,
    "LD": 0.55,
    "VHS": 0.40,
}


def _source_score(source: str | None) -> float:
    if not source:
        return 0.50
    return SOURCE_SCORES.get(source.upper(), 0.50)


def _resolution_score(resolution: int | None) -> float:
    if resolution is None:
        return 0.50
    return _clamp01(resolution / 1080.0)


def _nc_score(nc: bool | None) -> float:
    if nc is True:
        return 1.00
    if nc is False:
        return 0.65
    return 0.75


def _version_score(version: int | None) -> float:
    if version is None:
        return 0.80
    if version == 1:
        return 1.00
    if version == 2:
        return 0.95
    if version == 3:
        return 0.90
    return 0.85


def _size_score(size: int | None) -> float:
    if not size or size <= 0:
        return 0.50

    min_log = math.log(10 * 1024 * 1024)
    max_log = math.log(150 * 1024 * 1024)
    value = math.log(size)
    return _clamp01((value - min_log) / (max_log - min_log))


def _metadata_confidence(
    *,
    song_title: str | None,
    anime_title: str | None,
    artist_count: int,
) -> float:
    score = 0.0
    if song_title:
        score += 0.40
    if anime_title:
        score += 0.30
    score += 0.30 * (min(artist_count, 2) / 2)
    return _clamp01(score)


def _score_candidate(
    *,
    input_title: str,
    input_anime: str | None,
    song_title: str | None,
    anime_title: str | None,
    anime_slug: str | None,
    basename: str,
    theme_type: str | None,
    artist_count: int,
    resolution: int | None,
    source: str | None,
    nc: bool | None,
    version: int | None,
    size: int | None,
    subbed: bool | None,
    nsfw: bool | None,
    spoiler: bool | None,
) -> tuple[float, dict[str, float]]:
    hints = _parse_basename(basename)
    anime_hint = hints.get("anime_hint")

    song_similarity = _similarity(input_title, song_title)

    if input_anime:
        anime_candidates = [
            anime_title,
            anime_slug,
            anime_hint if isinstance(anime_hint, str) else None,
        ]
        anime_similarity = max(
            (_similarity(input_anime, candidate) for candidate in anime_candidates if candidate),
            default=0.0,
        )
    else:
        anime_similarity = 0.70

    if theme_type == "OP":
        theme_bonus = 1.00
    elif theme_type is None:
        theme_bonus = 0.50
    else:
        theme_bonus = 0.00

    components = {
        "song": song_similarity,
        "anime": anime_similarity,
        "theme": theme_bonus,
        "resolution": _resolution_score(resolution),
        "source": _source_score(source),
        "nc": _nc_score(nc),
        "version": _version_score(version),
        "metadata": _metadata_confidence(
            song_title=song_title,
            anime_title=anime_title,
            artist_count=artist_count,
        ),
    }

    weights = {
        "song": 0.32,
        "anime": 0.22,
        "theme": 0.10,
        "resolution": 0.12,
        "source": 0.08,
        "nc": 0.05,
        "version": 0.05,
        "metadata": 0.06,
    }

    penalty = 0.0
    if nsfw:
        penalty += 0.20
    if spoiler:
        penalty += 0.05
    if subbed:
        penalty += 0.02

    raw_score = sum(weights[key] * components[key] for key in weights) - penalty
    score = _clamp01(raw_score)

    reasons = {f"weighted.{key}": weights[key] * components[key] for key in weights}
    reasons["penalty"] = penalty
    reasons["raw_score"] = raw_score
    reasons["final_score"] = score

    return score, reasons


def _first_entry(video: AnimeThemesVideo) -> AnimeThemeEntryRef | None:
    if video.animethemeentries and video.animethemeentries.nodes:
        return video.animethemeentries.nodes[0]
    return None


def _artist_names(video: AnimeThemesVideo) -> list[str]:
    entry = _first_entry(video)
    if entry is None or entry.animetheme is None or entry.animetheme.song is None:
        return []

    names: list[str] = []
    seen: set[str] = set()

    for performance in entry.animetheme.song.performances:
        artist = performance.artist
        if artist is None or artist.name is None:
            continue

        name = artist.name.main
        if not name:
            continue

        cleaned = name.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            names.append(cleaned)

    return names


def video_to_resolved(
    video: AnimeThemesVideo,
    input_entry: RankingEntry,
) -> ResolvedOpening | None:
    if not video.link:
        return None

    entry = _first_entry(video)
    theme = entry.animetheme if entry is not None else None
    song = theme.song if theme is not None else None
    anime = theme.anime if theme is not None else None

    hints = _parse_basename(video.basename)

    type_hint = hints.get("type_hint")
    sequence_hint = hints.get("sequence_hint")
    version_hint = hints.get("version_hint")

    theme_type = theme.type if theme is not None and theme.type else None
    if theme_type is None and isinstance(type_hint, str):
        theme_type = type_hint

    # This product is Top Anime Openings. Endings/insert songs are out of scope for M4.
    if theme_type in {"ED", "IN"}:
        return None

    sequence = theme.sequence if theme is not None and theme.sequence is not None else None
    if sequence is None and isinstance(sequence_hint, int):
        sequence = sequence_hint

    version = entry.version if entry is not None and entry.version is not None else None
    if version is None and isinstance(version_hint, int):
        version = version_hint

    song_title = song.title.romaji if song is not None and song.title is not None else None
    song_title_native = song.title.native if song is not None and song.title is not None else None

    anime_title = anime.title.romaji if anime is not None and anime.title is not None else None
    anime_title_native = (
        anime.title.native if anime is not None and anime.title is not None else None
    )
    anime_slug = anime.slug if anime is not None else None

    artist_names = _artist_names(video)

    score, reasons = _score_candidate(
        input_title=input_entry.title,
        input_anime=input_entry.anime,
        song_title=song_title,
        anime_title=anime_title,
        anime_slug=anime_slug,
        basename=video.basename,
        theme_type=theme_type,
        artist_count=len(artist_names),
        resolution=video.resolution,
        source=video.source,
        nc=video.nc,
        version=version,
        size=video.size,
        subbed=video.subbed,
        nsfw=entry.nsfw if entry is not None else None,
        spoiler=entry.spoiler if entry is not None else None,
    )

    return ResolvedOpening(
        video_id=video.id,
        video_basename=video.basename,
        video_link=video.link,
        video_filename=video.filename,
        video_path=video.path,
        video_mimetype=video.mimetype,
        video_size=video.size,
        resolution=video.resolution,
        source=video.source,
        subbed=video.subbed,
        uncen=video.uncen,
        nc=video.nc,
        overlap=video.overlap,
        lyrics=video.lyrics,
        audio_id=video.audio.id if video.audio is not None else None,
        audio_basename=video.audio.basename if video.audio is not None else None,
        audio_link=video.audio.link if video.audio is not None else None,
        audio_mimetype=video.audio.mimetype if video.audio is not None else None,
        audio_size=video.audio.size if video.audio is not None else None,
        videoscript_id=video.videoscript.id if video.videoscript is not None else None,
        videoscript_link=video.videoscript.link if video.videoscript is not None else None,
        song_title=song_title,
        song_title_native=song_title_native,
        anime_title=anime_title,
        anime_title_native=anime_title_native,
        anime_slug=anime_slug,
        artist_names=artist_names,
        theme_type=theme_type,
        sequence=sequence,
        version=version,
        nsfw=entry.nsfw if entry is not None else None,
        spoiler=entry.spoiler if entry is not None else None,
        score=score,
        score_reasons=reasons,
    )


def resolve_entry(
    entry: RankingEntry,
    client: AnimeThemesClient,
    *,
    first: int = 10,
    min_score: float = 0.65,
    ambiguity_delta: float = 0.07,
    best_guess: bool = False,
) -> ResolvedEntry:
    queries: list[str] = []
    if entry.anime:
        queries.append(f"{entry.title} {entry.anime}")
    queries.append(entry.title)

    candidates: list[ResolvedOpening] = []
    seen_basenames: set[str] = set()

    for query in queries:
        videos = client.search_videos(query, first=first)
        for video in videos:
            if video.basename in seen_basenames:
                continue
            seen_basenames.add(video.basename)

            resolved = video_to_resolved(video, entry)
            if resolved is not None:
                candidates.append(resolved)

        if candidates:
            break

    if not candidates:
        return ResolvedEntry(
            rank=entry.rank,
            title=entry.title,
            anime=entry.anime,
            error="No AnimeThemes OP candidates found.",
        )

    candidates.sort(key=lambda item: item.score, reverse=True)
    best = candidates[0]
    warnings: list[str] = []

    if len(candidates) > 1:
        second = candidates[1]
        delta = best.score - second.score
        if best.score < 0.90 and delta < ambiguity_delta:
            message = (
                f"Ambiguous match: best={best.score:.2f}, second={second.score:.2f}. "
                "Add anime to the entry or use --best-guess."
            )
            if not best_guess:
                return ResolvedEntry(
                    rank=entry.rank,
                    title=entry.title,
                    anime=entry.anime,
                    error=message,
                    warnings=[message],
                )
            warnings.append(message)

    if best.score < min_score:
        message = (
            f"Low confidence match: score={best.score:.2f}. Refine the input or use --best-guess."
        )
        if not best_guess:
            return ResolvedEntry(
                rank=entry.rank,
                title=entry.title,
                anime=entry.anime,
                error=message,
                warnings=[message],
            )
        warnings.append(message)

    if best.nsfw:
        warnings.append("Selected candidate is marked NSFW.")
    if best.spoiler:
        warnings.append("Selected candidate is marked spoiler.")

    return ResolvedEntry(
        rank=entry.rank,
        title=entry.title,
        anime=entry.anime,
        resolved=best,
        warnings=warnings,
    )
