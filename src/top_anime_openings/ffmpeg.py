from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

from top_anime_openings.errors import RenderError
from top_anime_openings.models import OutputConfig


def run_ffmpeg(cmd: list[str], *, cwd: Path | None = None) -> None:
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            timeout=1800,
        )
    except FileNotFoundError as exc:
        raise RenderError("ffmpeg not found in PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise RenderError("ffmpeg timed out") from exc

    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip()
        if not detail:
            detail = f"ffmpeg exited with code {proc.returncode}"
        if len(detail) > 4000:
            detail = detail[-4000:]
        raise RenderError(f"ffmpeg failed: {detail}")


def _escape_concat_path(path: Path) -> str:
    return path.as_posix().replace("'", "'\\''")


def write_concat_file(paths: Sequence[Path], concat_path: Path) -> None:
    concat_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [f"file '{_escape_concat_path(path.resolve())}'" for path in paths]
    concat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def render_segment(
    source: Path,
    destination: Path,
    output: OutputConfig,
    duration: float | None = None,
    start: float | None = None,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)

    video_filters = [
        f"scale={output.width}:{output.height}:force_original_aspect_ratio=decrease:flags=lanczos",
        f"pad={output.width}:{output.height}:(ow-iw)/2:(oh-ih)/2:black",
        "setsar=1",
        f"fps={output.fps}",
        f"format={output.pixel_format}",
    ]

    audio_filters = [
        f"aresample={output.sample_rate}",
        "aformat=sample_fmts=fltp:channel_layouts=stereo",
        "loudnorm=I=-14:TP=-1.5:LRA=11",
    ]

    if duration is not None and duration > 0.1:
        fade_out_start = max(0.0, duration - 0.03)
        audio_filters.extend(
            [
                "afade=t=in:st=0:d=0.03",
                f"afade=t=out:st={fade_out_start:.3f}:d=0.03",
            ]
        )

    filter_complex = f"[0:v]{','.join(video_filters)}[v];[0:a]{','.join(audio_filters)}[a]"

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-y",
    ]

    if start is not None and start > 0:
        cmd.extend(["-ss", f"{start:.3f}"])

    cmd.extend(["-i", str(source)])

    if duration is not None and duration > 0:
        cmd.extend(["-t", f"{duration:.3f}"])

    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            output.video_codec,
            "-preset",
            output.preset,
            "-crf",
            str(output.crf),
            "-pix_fmt",
            output.pixel_format,
            "-c:a",
            output.audio_codec,
            "-b:a",
            output.audio_bitrate,
            "-ar",
            str(output.sample_rate),
            "-ac",
            str(output.channels),
            str(destination),
        ]
    )

    run_ffmpeg(cmd)


def render_intro(destination: Path, output: OutputConfig) -> None:
    if output.intro_seconds <= 0:
        raise RenderError("intro_seconds must be positive when rendering intro")

    destination.parent.mkdir(parents=True, exist_ok=True)

    duration = f"{output.intro_seconds:.3f}"

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=black:s={output.width}x{output.height}:r={output.fps}:d={duration}",
        "-f",
        "lavfi",
        "-i",
        f"anullsrc=channel_layout=stereo:sample_rate={output.sample_rate}",
        "-t",
        duration,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        output.video_codec,
        "-preset",
        output.preset,
        "-crf",
        str(output.crf),
        "-pix_fmt",
        output.pixel_format,
        "-c:a",
        output.audio_codec,
        "-b:a",
        output.audio_bitrate,
        "-ar",
        str(output.sample_rate),
        "-ac",
        str(output.channels),
        str(destination),
    ]

    run_ffmpeg(cmd)


def compose_final(
    concat_path: Path,
    overlay_ass: Path,
    destination: Path,
    output: OutputConfig,
    work_dir: Path,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        concat_path.name,
        "-vf",
        f"subtitles={overlay_ass.name}",
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-c:v",
        output.video_codec,
        "-preset",
        output.preset,
        "-crf",
        str(output.crf),
        "-pix_fmt",
        output.pixel_format,
        "-c:a",
        output.audio_codec,
        "-b:a",
        output.audio_bitrate,
        "-ar",
        str(output.sample_rate),
        "-ac",
        str(output.channels),
        "-movflags",
        "+faststart",
        str(destination.resolve()),
    ]

    run_ffmpeg(cmd, cwd=work_dir)
