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


def effective_fade_duration(requested: float, duration: float | None) -> float:
    if requested <= 0 or duration is None or duration <= 0:
        return 0.0

    return max(0.0, min(requested, duration / 3.0))


def effective_crossfade_duration(requested: float, durations: Sequence[float]) -> float:
    if requested <= 0 or not durations:
        return 0.0

    min_duration = min(durations)

    if min_duration <= 0:
        return 0.0

    return max(0.0, min(requested, min_duration / 2.0))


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
    fade_in: float = 0.0,
    fade_out: float = 0.0,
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

    if fade_in > 0.01:
        video_filters.append(f"fade=t=in:st=0:d={fade_in:.3f}")

    if duration is not None and duration > 0 and fade_out > 0.01:
        fade_out_start = max(0.0, duration - fade_out)
        if fade_out_start > 0.01:
            video_filters.append(f"fade=t=out:st={fade_out_start:.3f}:d={fade_out:.3f}")

    if duration is not None and duration > 0.1:
        audio_fade_in = max(0.03, fade_in)
        audio_fade_out = max(0.03, fade_out)

        if audio_fade_in + audio_fade_out >= duration:
            audio_fade_in = min(audio_fade_in, duration / 3.0)
            audio_fade_out = min(audio_fade_out, duration / 3.0)

        if audio_fade_in > 0.01:
            audio_filters.append(f"afade=t=in:st=0:d={audio_fade_in:.3f}")

        if audio_fade_out > 0.01:
            audio_fade_out_start = max(0.0, duration - audio_fade_out)
            audio_filters.append(
                f"afade=t=out:st={audio_fade_out_start:.3f}:d={audio_fade_out:.3f}"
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
            "-fps_mode",
            "cfr",
            "-r",
            str(output.fps),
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
        "-fps_mode",
        "cfr",
        "-r",
        str(output.fps),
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
        "-fps_mode",
        "cfr",
        "-r",
        str(output.fps),
        "-movflags",
        "+faststart",
        str(destination.resolve()),
    ]

    run_ffmpeg(cmd, cwd=work_dir)


def compose_crossfade(
    clip_paths: Sequence[Path],
    clip_durations: Sequence[float],
    overlay_ass: Path,
    destination: Path,
    output: OutputConfig,
    work_dir: Path,
    transition_duration: float,
) -> None:
    if len(clip_paths) != len(clip_durations):
        raise ValueError("clip_paths and clip_durations must have the same length")

    if not clip_paths:
        raise RenderError("no clips to compose")

    destination.parent.mkdir(parents=True, exist_ok=True)

    if len(clip_paths) == 1 or transition_duration <= 0.01:
        concat_path = work_dir / "concat.txt"
        write_concat_file(clip_paths, concat_path)
        compose_final(concat_path, overlay_ass, destination, output, work_dir)
        return

    parts: list[str] = []

    prev_video = "[0:v]"
    out_duration = clip_durations[0]

    for index in range(1, len(clip_paths)):
        offset = max(0.0, out_duration - transition_duration)
        label = f"[vx{index}]"
        parts.append(
            f"{prev_video}[{index}:v]"
            f"xfade=transition=fade:duration={transition_duration:.3f}:"
            f"offset={offset:.3f}{label}"
        )
        out_duration += clip_durations[index] - transition_duration
        prev_video = label

    final_duration = out_duration
    video_processing = [f"subtitles={overlay_ass.name}"]

    if final_duration > transition_duration + 0.01:
        fade_out_start = max(0.0, final_duration - transition_duration)
        video_processing.append(f"fade=t=out:st={fade_out_start:.3f}:d={transition_duration:.3f}")

    parts.append(f"{prev_video}{','.join(video_processing)}[vout]")

    prev_audio = "[0:a]"

    for index in range(1, len(clip_paths)):
        label = f"[ax{index}]"
        parts.append(
            f"{prev_audio}[{index}:a]acrossfade=d={transition_duration:.3f}:c1=tri:c2=tri{label}"
        )
        prev_audio = label

    audio_processing = [
        f"aresample={output.sample_rate}",
        "aformat=sample_fmts=fltp:channel_layouts=stereo",
    ]

    if final_duration > transition_duration + 0.01:
        fade_out_start = max(0.0, final_duration - transition_duration)
        audio_processing.append(f"afade=t=out:st={fade_out_start:.3f}:d={transition_duration:.3f}")

    parts.append(f"{prev_audio}{','.join(audio_processing)}[aout]")

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-y",
    ]

    for path in clip_paths:
        cmd.extend(["-i", path.name])

    cmd.extend(
        [
            "-filter_complex",
            ";".join(parts),
            "-map",
            "[vout]",
            "-map",
            "[aout]",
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
            "-fps_mode",
            "cfr",
            "-r",
            str(output.fps),
            "-movflags",
            "+faststart",
            str(destination.resolve()),
        ]
    )

    run_ffmpeg(cmd, cwd=work_dir)
