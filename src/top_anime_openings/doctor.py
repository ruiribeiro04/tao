from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Literal

from platformdirs import user_cache_path

CheckStatus = Literal["OK", "WARN", "FAIL"]


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: CheckStatus
    detail: str | None = None


REQUIRED_BINARIES: tuple[str, ...] = ("ffmpeg", "ffprobe")
REQUIRED_DECODERS: tuple[str, ...] = ("vp9", "opus")
REQUIRED_ENCODERS: tuple[str, ...] = ("libx264", "aac")
REQUIRED_FILTERS: tuple[str, ...] = (
    "scale",
    "pad",
    "setsar",
    "fps",
    "format",
    "aresample",
    "aformat",
    "loudnorm",
    "afade",
)
OPTIONAL_FILTERS: tuple[str, ...] = ("subtitles",)

_MIN_FREE_BYTES = 1024 * 1024 * 1024
_NAME_RE = re.compile(r"^[A-Za-z0-9_@.-]+$")
_TABLE_FLAG_RE = re.compile(r"^[A-Z.]+$")


def _run_capture(cmd: list[str]) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except FileNotFoundError:
        return 127, "", f"{cmd[0]} not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"{cmd[0]} timed out"

    return proc.returncode, proc.stdout, proc.stderr


def parse_ffmpeg_table_names(output: str) -> set[str]:
    """
    Parse names from ffmpeg tables such as -decoders, -encoders and -filters.

    This intentionally avoids relying on exact flag widths because ffmpeg output
    can vary slightly between versions. The important invariant is:

      <flags> <name> <description...>

    where <name> looks like a codec/filter identifier.
    """
    names: set[str] = set()

    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue

        flags, name = parts[0], parts[1]

        if not flags:
            continue

        if not _TABLE_FLAG_RE.fullmatch(flags):
            continue

        if not _NAME_RE.fullmatch(name):
            continue

        names.add(name)

    return names


def check_binaries() -> list[CheckResult]:
    results: list[CheckResult] = []

    for binary in REQUIRED_BINARIES:
        path = shutil.which(binary)
        if path is None:
            results.append(CheckResult(name=binary, status="FAIL", detail="not found in PATH"))
        else:
            results.append(CheckResult(name=binary, status="OK", detail=path))

    return results


def _check_required_names(
    kind: str,
    available: set[str],
    required: tuple[str, ...],
) -> list[CheckResult]:
    results: list[CheckResult] = []

    for item in required:
        results.append(
            CheckResult(
                name=f"{kind} {item}",
                status="OK" if item in available else "FAIL",
            )
        )

    return results


def _check_optional_names(
    kind: str,
    available: set[str],
    optional: tuple[str, ...],
    missing_detail: str,
) -> list[CheckResult]:
    results: list[CheckResult] = []

    for item in optional:
        if item in available:
            results.append(CheckResult(name=f"{kind} {item}", status="OK"))
        else:
            results.append(
                CheckResult(
                    name=f"{kind} {item}",
                    status="WARN",
                    detail=missing_detail,
                )
            )

    return results


def check_ffmpeg_capabilities() -> list[CheckResult]:
    results: list[CheckResult] = []

    rc, stdout, stderr = _run_capture(["ffmpeg", "-hide_banner", "-decoders"])
    if rc != 0:
        results.append(
            CheckResult(
                name="ffmpeg decoders",
                status="FAIL",
                detail=stderr.strip() or "failed to query decoders",
            )
        )
    else:
        decoders = parse_ffmpeg_table_names(stdout)
        results.extend(_check_required_names("decoder", decoders, REQUIRED_DECODERS))

    rc, stdout, stderr = _run_capture(["ffmpeg", "-hide_banner", "-encoders"])
    if rc != 0:
        results.append(
            CheckResult(
                name="ffmpeg encoders",
                status="FAIL",
                detail=stderr.strip() or "failed to query encoders",
            )
        )
    else:
        encoders = parse_ffmpeg_table_names(stdout)
        results.extend(_check_required_names("encoder", encoders, REQUIRED_ENCODERS))

    rc, stdout, stderr = _run_capture(["ffmpeg", "-hide_banner", "-filters"])
    if rc != 0:
        results.append(
            CheckResult(
                name="ffmpeg filters",
                status="FAIL",
                detail=stderr.strip() or "failed to query filters",
            )
        )
    else:
        filters = parse_ffmpeg_table_names(stdout)
        results.extend(_check_required_names("filter", filters, REQUIRED_FILTERS))
        results.extend(
            _check_optional_names(
                "filter",
                filters,
                OPTIONAL_FILTERS,
                missing_detail="needed later for overlay rendering",
            )
        )

    return results


def check_cache() -> list[CheckResult]:
    cache_dir = user_cache_path("tao", appauthor=False)

    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        usage = shutil.disk_usage(cache_dir)
        free_mib = usage.free // (1024 * 1024)
        status: CheckStatus = "OK" if usage.free >= _MIN_FREE_BYTES else "WARN"
        detail = f"{cache_dir} (free: {free_mib} MiB)"
        return [CheckResult(name="cache", status=status, detail=detail)]
    except OSError as exc:
        return [CheckResult(name="cache", status="FAIL", detail=str(exc))]


def check_fonts() -> list[CheckResult]:
    fc_list = shutil.which("fc-list")
    if fc_list is None:
        return [
            CheckResult(
                name="fonts",
                status="WARN",
                detail="fc-list not available; cannot verify fonts",
            )
        ]

    rc, stdout, stderr = _run_capture([fc_list, ":family"])
    if rc != 0:
        return [
            CheckResult(
                name="fonts",
                status="WARN",
                detail=stderr.strip() or "fc-list failed",
            )
        ]

    families = stdout.lower()
    if "dejavu" in families or "noto" in families:
        return [
            CheckResult(
                name="fonts",
                status="OK",
                detail="DejaVu/Noto families visible to fontconfig",
            )
        ]

    return [
        CheckResult(
            name="fonts",
            status="WARN",
            detail="no DejaVu/Noto families found; overlay may need font configuration",
        )
    ]


def run_doctor() -> list[CheckResult]:
    results = check_binaries()
    ffmpeg_missing = any(result.name == "ffmpeg" and result.status == "FAIL" for result in results)

    if ffmpeg_missing:
        results.append(
            CheckResult(
                name="ffmpeg capabilities",
                status="WARN",
                detail="skipped because ffmpeg is missing",
            )
        )
    else:
        results.extend(check_ffmpeg_capabilities())

    results.extend(check_cache())
    results.extend(check_fonts())
    return results
