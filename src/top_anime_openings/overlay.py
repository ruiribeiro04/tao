"""Motion graphics drawn over the video, written as ASS subtitles.

The design is made of the openings themselves. A flat colour taken from the
video fills the screen, the position is cut out of it, and the opening already
plays inside the number until the camera goes through it. Captions look like the
credits of an opening: type straight on the picture, no boxes.

Everything is laid out on a canvas 1080 units high, so the design is the same at
every resolution. ASS can only move things at constant speed, so eased motion is
written out one frame at a time.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from itertools import combinations, pairwise
from pathlib import Path
from typing import Any

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

CANVAS_HEIGHT = 1080
MARGIN = 84
WHITE = "FFFFFF"
BLACK = "000000"

# Seconds. Every duration is a multiple of the same beat.
BEAT = 0.25
CARD_SECONDS = 5 * BEAT
ROLL_SECONDS = 6 * BEAT
# Shorter clips would be mostly card.
MIN_CARD_CLIP_SECONDS = 4.0
# How many positions roll past before number one.
ROLL_LENGTH = 5
DIGIT_HEIGHT = 0.84 * CANVAS_HEIGHT

Point = tuple[float, float]


@dataclass(frozen=True)
class Caption:
    rank: int
    song: str
    anime: str | None = None
    artists: Sequence[str] = ()
    details: Sequence[str] = ()


# --- type -----------------------------------------------------------------


class _OutlinePen(BasePen):  # type: ignore[misc]
    """Collect a glyph as drawing commands. BasePen turns every curve into cubics."""

    def __init__(self, glyphs: Any) -> None:
        super().__init__(glyphs)
        self.commands: list[tuple[str, list[Point]]] = []

    def _moveTo(self, pt: Point) -> None:
        self.commands.append(("m", [pt]))

    def _lineTo(self, pt: Point) -> None:
        self.commands.append(("l", [pt]))

    def _curveToOne(self, pt1: Point, pt2: Point, pt3: Point) -> None:
        self.commands.append(("b", [pt1, pt2, pt3]))


class Typeface:
    """A bundled font, measured so that text can be placed and fitted exactly."""

    def __init__(self, filename: str, family: str, *, bold: bool) -> None:
        self.path = Path(str(files("top_anime_openings") / "assets" / filename))
        self.style = f"\\fn{family}\\b{int(bold)}"
        font = TTFont(self.path, lazy=True)
        self._glyphs = font.getGlyphSet()
        self._names: dict[int, str] = font.getBestCmap()
        self._em = font["head"].unitsPerEm
        self.ascent = font["OS/2"].usWinAscent / self._em
        # libass measures font size from ascent to descent, not by the em square.
        self.line = self.ascent + font["OS/2"].usWinDescent / self._em

    def width(self, text: str, size: float) -> float:
        total = 0.0
        for char in text:
            name = self._names.get(ord(char))
            total += self._glyphs[name].width if name else self._em
        return total * size / self._em

    def outline(self, text: str) -> list[tuple[str, list[Point]]]:
        """Return the shape of the text for a size of 1, with y pointing down."""
        result: list[tuple[str, list[Point]]] = []
        cursor = 0.0
        for char in text:
            glyph = self._glyphs[self._names[ord(char)]]
            pen = _OutlinePen(self._glyphs)
            glyph.draw(pen)
            for command, points in pen.commands:
                moved = [((x + cursor) / self._em, -y / self._em) for x, y in points]
                result.append((command, moved))
            cursor += glyph.width
        return result


@lru_cache(maxsize=1)
def display() -> Typeface:
    return Typeface("DelaGothicOne-Regular.ttf", "Dela Gothic One", bold=False)


@lru_cache(maxsize=1)
def text_face() -> Typeface:
    return Typeface("MPLUS1p-Bold.ttf", "M PLUS 1p", bold=True)


def font_files() -> list[Path]:
    return [display().path, text_face().path]


def fit(
    face: Typeface, text: str, size: float, max_width: float, *, smallest: float = 0.55
) -> tuple[str, float]:
    """Shrink the text until it fits, and shorten it if that is not enough."""
    width = face.width(text, size)
    if width <= max_width:
        return text, size
    size *= max(smallest, max_width / width)
    if face.width(text, size) <= max_width * 1.001:
        return text, size
    while len(text) > 1 and face.width(text + "…", size) > max_width:
        text = text[:-1]
    return text.rstrip() + "…", size


def wrap(face: Typeface, text: str, size: float, max_width: float) -> list[str]:
    """Break text that is too long into two lines of similar length."""
    words = text.split()
    if len(words) < 2 or face.width(text, size) <= max_width:
        return [text]
    pairs = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
    return list(min(pairs, key=lambda pair: max(face.width(line, size) for line in pair)))


def escape(text: str) -> str:
    # ASS has no escape for a backslash, so its full-width twin stands in.
    text = " ".join(text.split()).replace("\\", "\uff3c")
    return text.replace("{", "\\{").replace("}", "\\}")


# --- motion ---------------------------------------------------------------


def _bezier(x1: float, y1: float, x2: float, y2: float) -> Callable[[float], float]:
    """The easing curve CSS calls cubic-bezier()."""

    def ease(progress: float) -> float:
        if progress <= 0 or progress >= 1:
            return min(1.0, max(0.0, progress))
        low, high = 0.0, 1.0
        for _ in range(24):
            t = (low + high) / 2
            x = 3 * (1 - t) ** 2 * t * x1 + 3 * (1 - t) * t**2 * x2 + t**3
            low, high = (t, high) if x < progress else (low, t)
        return 3 * (1 - t) ** 2 * t * y1 + 3 * (1 - t) * t**2 * y2 + t**3

    return ease


# One curve to arrive, one to leave, one for the roll that does both.
ease_out = _bezier(0.16, 1, 0.3, 1)
ease_in = _bezier(0.7, 0, 0.84, 0)
ease_in_out = _bezier(0.76, 0, 0.24, 1)


# --- document -------------------------------------------------------------


def _color(rgb: str, channel: int = 1) -> str:
    return f"\\{channel}c&H{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}&"


def _time(seconds: float) -> str:
    centiseconds = max(0, round(seconds * 100))
    minutes, rest = divmod(centiseconds, 6000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest // 100:02d}.{rest % 100:02d}"


@dataclass
class _Canvas:
    width: float
    fps: float
    lines: list[str] = field(default_factory=list)

    height: float = CANVAS_HEIGHT

    def frame(self, seconds: float) -> int:
        return round(seconds * self.fps)

    def add(self, layer: int, first: int, last: int, tags: str, body: str) -> None:
        """Show something from frame ``first`` up to, but not including, ``last``."""
        if last > first:
            # Changing half a frame early keeps rounding from skipping a frame.
            start, end = (first - 0.5) / self.fps, (last - 0.5) / self.fps
            self.lines.append(
                f"Dialogue: {layer},{_time(start)},{_time(end)},Base,,0,0,0,,{{{tags}}}{body}"
            )

    def progress(self, first: int, last: int) -> Iterator[tuple[int, float]]:
        """Yield each frame of a movement and how much of it is done, ending at 1."""
        for frame in range(first, last):
            yield frame, (frame - first + 1) / (last - first)

    def document(self) -> str:
        return "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                f"PlayResX: {self.width:.0f}",
                f"PlayResY: {self.height:.0f}",
                "WrapStyle: 2",
                "ScaledBorderAndShadow: yes",
                "YCbCr Matrix: TV.709",
                "",
                "[V4+ Styles]",
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
                "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
                "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
                "Style: Base,M PLUS 1p,48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
                "0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
                "",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                *self.lines,
                "",
            ]
        )


def _canvas(width: int, height: int, fps: float) -> _Canvas:
    return _Canvas(width=CANVAS_HEIGHT * width / height, fps=fps)


# --- the number -----------------------------------------------------------


@dataclass(frozen=True)
class _Number:
    """A position as a shape, centred on the screen."""

    contours: list[tuple[str, list[Point]]]
    # The middle of its thickest stroke, where the camera goes through.
    focus: Point
    thickness: float

    def path(self, scale: float = 1.0, shift: float = 0.0) -> str:
        fx, fy = self.focus
        parts = []
        for command, points in self.contours:
            moved = " ".join(
                f"{fx + (x - fx) * scale:.0f} {fy + (y - fy) * scale + shift:.0f}"
                for x, y in points
            )
            parts.append(f"{command} {moved}")
        return " ".join(parts)


def _flatten(contours: Sequence[tuple[str, list[Point]]], steps: int = 8) -> list[list[Point]]:
    polygons: list[list[Point]] = []
    for command, points in contours:
        if command == "m":
            polygons.append([points[0]])
        elif command == "l":
            polygons[-1].append(points[0])
        else:
            a, (b, c, d) = polygons[-1][-1], points
            for step in range(1, steps + 1):
                t = step / steps
                weights = ((1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t**2, t**3)
                polygons[-1].append(
                    (
                        sum(w * p[0] for w, p in zip(weights, (a, b, c, d), strict=True)),
                        sum(w * p[1] for w, p in zip(weights, (a, b, c, d), strict=True)),
                    )
                )
    return polygons


def _inside(point: Point, polygons: Sequence[Sequence[Point]]) -> bool:
    x, y = point
    winding = 0
    for polygon in polygons:
        for (x1, y1), (x2, y2) in zip(polygon, [*polygon[1:], polygon[0]], strict=True):
            if (y1 <= y) != (y2 <= y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                winding += 1 if y2 > y1 else -1
    return winding != 0


def _edge_distance(point: Point, polygons: Sequence[Sequence[Point]]) -> float:
    x, y = point
    nearest = math.inf
    for polygon in polygons:
        for (x1, y1), (x2, y2) in zip(polygon, [*polygon[1:], polygon[0]], strict=True):
            dx, dy = x2 - x1, y2 - y1
            length = dx * dx + dy * dy
            t = min(1.0, max(0.0, ((x - x1) * dx + (y - y1) * dy) / length)) if length else 0.0
            nearest = min(nearest, math.hypot(x - x1 - t * dx, y - y1 - t * dy))
    return nearest


@lru_cache(maxsize=256)
def _number(rank: int, width: float) -> _Number:
    outline = display().outline(str(rank))
    points = [point for _, group in outline for point in group]
    left, right = min(p[0] for p in points), max(p[0] for p in points)
    top, bottom = min(p[1] for p in points), max(p[1] for p in points)
    size = min(DIGIT_HEIGHT / (bottom - top), 0.86 * width / (right - left))
    offset_x = width / 2 - size * (left + right) / 2
    offset_y = CANVAS_HEIGHT / 2 - size * (top + bottom) / 2
    contours = [
        (command, [(x * size + offset_x, y * size + offset_y) for x, y in group])
        for command, group in outline
    ]

    polygons = _flatten(contours)
    columns, rows = 48, 40
    x0, x1 = left * size + offset_x, right * size + offset_x
    y0, y1 = top * size + offset_y, bottom * size + offset_y
    grid = [
        (x0 + (x1 - x0) * (i + 0.5) / columns, y0 + (y1 - y0) * (j + 0.5) / rows)
        for i in range(columns)
        for j in range(rows)
    ]
    thickness, focus = max(
        (_edge_distance(point, polygons), point) for point in grid if _inside(point, polygons)
    )
    return _Number(contours, focus, thickness)


def _card(canvas: _Canvas, rank: int, color: str, roll_from: int | None) -> int:
    """Cover the picture with the position cut out of it. Returns the frame it is gone."""
    number = _number(rank, canvas.width)
    screen = f"m 0 0 l {canvas.width:.0f} 0 {canvas.width:.0f} {canvas.height} 0 {canvas.height}"

    def show(first: int, last: int, hole: str) -> None:
        canvas.add(20, first, last, f"\\an7\\pos(0,0){_color(color)}\\iclip({hole})\\p1", screen)

    landed = 0
    if roll_from is not None:
        # The countdown rolls past like the reels of a counter and lands on this one.
        spacing = canvas.height * 1.02
        ranks = list(range(roll_from, rank - 1, -1))
        landed = canvas.frame(ROLL_SECONDS)
        for frame, done in canvas.progress(0, landed):
            position = ease_in_out(done) * (len(ranks) - 1)
            shapes = [
                _number(value, canvas.width).path(shift=(index - position) * spacing)
                for index, value in enumerate(ranks)
                if abs(index - position) < 1.0
            ]
            show(frame, frame + 1, " ".join(shapes))
    else:
        landed = canvas.frame(BEAT)
        for frame, done in canvas.progress(0, landed):
            show(frame, frame + 1, number.path(1.14 - 0.14 * ease_out(done)))

    leave = landed + canvas.frame(2 * BEAT)
    show(landed, leave, number.path())

    corners = [(x, y) for x in (0.0, canvas.width) for y in (0.0, canvas.height)]
    reach = max(math.dist(number.focus, corner) for corner in corners)
    zoom = math.log(1.15 * reach / number.thickness)
    gone = leave + canvas.frame(2 * BEAT)
    for frame, done in canvas.progress(leave, gone):
        # Growing by a constant factor is what steady forward movement looks like.
        show(frame, frame + 1, number.path(math.exp(zoom * ease_in(done))))
    return gone


# --- captions -------------------------------------------------------------


def _line(
    canvas: _Canvas,
    face: Typeface,
    text: str,
    size: float,
    x: float,
    baseline: float,
    color: str,
    first: int,
    last: int,
    *,
    right: bool = False,
    leave: bool = True,
    outlined: bool = True,
) -> None:
    """A line of type that rises from behind its own baseline."""
    anchor = "\\an9" if right else "\\an7"
    top = baseline - face.ascent * size
    font = f"{anchor}{face.style}\\fs{face.line * size:.1f}"
    look = _color(color)
    if outlined:
        look += f"{_color(BLACK, 3)}\\bord{max(2.0, size * 0.04):.1f}"
    body = escape(text)
    # Room for the outline and for descenders, but not for the hidden line.
    window = (
        f"\\clip(0,{baseline - size * 1.05:.0f},{canvas.width:.0f},{baseline + size * 0.3:.0f})"
    )
    travel = size * 1.3

    enter = canvas.frame(2 * BEAT)
    exit_ = canvas.frame(BEAT) if leave else 0
    settled, leaving = first + enter, last - exit_
    if leaving <= settled:
        settled = leaving = first

    for frame, done in canvas.progress(first, settled):
        y = top + travel * (1 - ease_out(done))
        canvas.add(6, frame, frame + 1, f"{font}\\pos({x:.0f},{y:.1f}){look}{window}", body)
    if outlined:
        # A soft dark halo that follows the letters keeps them readable on white.
        halo = f"{_color(BLACK)}{_color(BLACK, 3)}\\1a&H60&\\3a&H60&\\bord14\\blur16"
        canvas.add(5, settled, leaving, f"{font}\\pos({x:.0f},{top:.1f}){halo}\\fad(200,0)", body)
    canvas.add(6, settled, leaving, f"{font}\\pos({x:.0f},{top:.1f}){look}", body)
    for frame, done in canvas.progress(leaving, last if leaving > first else first):
        y = top + travel * ease_in(done)
        canvas.add(6, frame, frame + 1, f"{font}\\pos({x:.0f},{y:.1f}){look}{window}", body)


def _caption(canvas: _Canvas, caption: Caption, color: str, first: int, last: int) -> None:
    big, plain = display(), text_face()
    # Number one is credited larger than the rest.
    unit = 1.22 if caption.rank == 1 else 1.0
    baseline = canvas.height - MARGIN
    stagger = max(1, canvas.frame(BEAT / 4))

    details = [text for text in caption.details if text]
    details_size = 42.0
    widest = max((plain.width(text, details_size) for text in details), default=0.0)
    details_width = min(widest, canvas.width * 0.22)
    if widest:
        details_size *= details_width / widest

    label = str(caption.rank)
    # The number is as tall as the lines next to it, so its width depends on them.
    three_lines = 104 * unit * 0.74 + 2 * 60 * unit * 1.28
    room = canvas.width - 2 * MARGIN - big.width(label, three_lines / 0.74) - 34 * unit
    if details:
        room -= details_width + 60

    song_size = 104 * unit
    songs = wrap(big, caption.song, song_size, room)
    if len(songs) > 1:
        song_size *= 0.82
    rows: list[tuple[Typeface, str, float, str]] = [(big, line, song_size, WHITE) for line in songs]
    if caption.anime:
        rows.append((plain, caption.anime, 60 * unit, WHITE))
    if caption.artists:
        rows.append((plain, ", ".join(caption.artists), 60 * unit, WHITE))

    gaps = [size * (1.02 if face is big else 1.28) for face, _, size, _ in rows[1:]]
    block = min(three_lines, sum(gaps) + song_size * 0.74)
    number_size = max(block, 104 * unit) / 0.74
    text_x = MARGIN + big.width(label, number_size) + 34 * unit

    _line(canvas, big, label, number_size, MARGIN, baseline, color, first, last)
    y = baseline - sum(gaps)
    for index, (face, text, size, fill) in enumerate(rows):
        shown, fitted = fit(face, text, size, room)
        begin = first + (index + 1) * stagger
        _line(canvas, face, shown, fitted, text_x, y, fill, begin, last)
        if index < len(gaps):
            y += gaps[index]

    step = details_size * 1.28
    y = baseline - step * (len(details) - 1)
    for index, text in enumerate(details):
        begin = first + (len(rows) + 1 + index) * stagger
        _line(
            canvas,
            plain,
            text,
            details_size,
            canvas.width - MARGIN,
            y,
            WHITE,
            begin,
            last,
            right=True,
        )
        y += step


# --- documents ------------------------------------------------------------


def clip_overlay(
    caption: Caption,
    *,
    width: int,
    height: int,
    fps: float,
    duration: float,
    color: str,
    card: bool,
    roll_from: int | None = None,
) -> str:
    """The number card, when wanted, and the credits of one opening."""
    canvas = _canvas(width, height, fps)
    last = canvas.frame(duration)
    first = 0
    if card and duration >= MIN_CARD_CLIP_SECONDS:
        if roll_from is not None and duration < MIN_CARD_CLIP_SECONDS + ROLL_SECONDS:
            roll_from = None
        first = _card(canvas, caption.rank, color, roll_from)
    _caption(canvas, caption, color, first, last)
    return canvas.document()


def _poster_lines(title: str, width: float, height: float) -> list[tuple[str, float]]:
    """Break the title so that, with every line filling the width, it covers most."""
    face = display()
    words = title.split()[:14]
    best: tuple[float, list[tuple[str, float]]] = (-1.0, [])
    for count in range(1, min(4, len(words)) + 1):
        for cuts in combinations(range(1, len(words)), count - 1):
            edges = [0, *cuts, len(words)]
            lines = [" ".join(words[a:b]) for a, b in pairwise(edges)]
            sizes = [min(height * 0.62, width / face.width(line, 1.0)) for line in lines]
            shrink = min(1.0, height / (sum(sizes) * 0.98))
            sizes = [size * shrink for size in sizes]
            area = sum(
                size * face.width(line, size) for line, size in zip(lines, sizes, strict=True)
            )
            # One tiny line next to a giant one reads as a mistake.
            score = area * min(1.0, 0.55 + min(sizes) / max(sizes))
            if score > best[0]:
                best = (score, list(zip(lines, sizes, strict=True)))
    return best[1]


def intro_overlay(title: str, *, width: int, height: int, fps: float, duration: float) -> str:
    """The title as a poster, set over the pictures of the openings."""
    canvas = _canvas(width, height, fps)
    last = canvas.frame(duration)
    lines = _poster_lines(title, canvas.width - 2 * MARGIN, canvas.height - 2 * MARGIN)
    total = sum(size * 0.98 for _, size in lines)
    y = (canvas.height - total) / 2
    for index, (text, size) in enumerate(lines):
        baseline = y + size * 0.86
        begin = min(last - 1, 2 + index * max(1, canvas.frame(BEAT / 3)))
        _line(
            canvas, display(), text, size, MARGIN, baseline, WHITE, begin, last,
            leave=False, outlined=False,
        )  # fmt: skip
        y += size * 0.98
    return canvas.document()
