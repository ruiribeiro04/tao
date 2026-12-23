from __future__ import annotations


class TaoError(RuntimeError):
    """Base error for tao.

    ``code`` is what the web app translates into a plain-language message.
    """

    code = "unknown"


class InputError(TaoError):
    """The ranking the user supplied cannot be used."""

    code = "input"


class ProviderError(TaoError):
    """A metadata provider could not be reached or returned something unusable."""

    code = "provider"


class DownloadError(TaoError):
    """A video could not be downloaded."""

    code = "download"


class MediaError(TaoError):
    """A media file is missing or unusable."""

    code = "media"


class DiskSpaceError(TaoError):
    """There is not enough free disk space."""

    code = "disk"


class RenderError(TaoError):
    """ffmpeg failed."""

    code = "render"


class CancelledError(TaoError):
    """The user cancelled the job."""

    code = "cancelled"
