from __future__ import annotations

from typing import Any


class TaoError(RuntimeError):
    """Base error for tao."""


class RenderError(TaoError):
    """Raised when rendering fails."""


class SourceNotFoundError(TaoError):
    """Raised when a required local source file is missing."""


class ProviderError(TaoError):
    """Raised when an external provider fails."""


class AnimeThemesError(ProviderError):
    """Raised when the AnimeThemes provider fails."""


class AnimeThemesGraphQLError(AnimeThemesError):
    """Raised when the AnimeThemes GraphQL API returns validation/errors."""

    def __init__(self, message: str, errors: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or []


class AnimeThemesHTTPError(AnimeThemesError):
    """Raised when the AnimeThemes API returns a non-success HTTP status."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class DownloadError(TaoError):
    """Raised when media download fails."""


class MediaValidationError(TaoError):
    """Raised when downloaded media fails validation."""


class HighlightError(TaoError):
    """Raised when highlight detection fails."""
