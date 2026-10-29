from __future__ import annotations


class TaoError(RuntimeError):
    """Base error for tao."""


class RenderError(TaoError):
    """Raised when rendering fails."""


class SourceNotFoundError(TaoError):
    """Raised when a required local source file is missing."""
